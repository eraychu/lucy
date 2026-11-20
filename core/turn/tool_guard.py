"""Turun onay kanalı (tur 12 R12-1, tur 13 R13-2/R13-3; ADR-049). Durum yazmaz.

1) Dış içerik koruması (tur 12 R12-2 / tur 13 R13-1; eskiden burada iş parçacığına bağlı boolean "kirli tur" kutusu)
   Adım 4'te `core/turn/provenance.py`'ye taşındı: tur/görev başına YETKİ (eray_istegi | lucy_hedefi) + okunan içeriğin
   İZİ. Tur başı, kurtarma turu, paralel havuz (`carry`/`adopt`), arka plan görevi ve zamanlanmış işin devralması
   oradadır. Burada yalnız geçici `begin_turn` köprüsü kalır (aşağıda).
2) Onay kanalı: turun onay kanalı (`on_approval`) yoksa RET — konsol `input()`'una düşülmez (G-SEC (b) ile aynı
   güvenli varsayılan; Qt penceresi arkasında görünmez soru / yazılı modda tek okuyucu yarışı). Onay beklenirken iş
   durdurulduysa geç gelen "evet" aracı çalıştırmaz. Tur 13: aynı turun onayları TEK TEK sorulur (paralel araç grubu;
   R13-2 — her cevap kendi sorusuna); iş durduysa ya da acil durdurma (Ctrl+Alt+Space) basıldıysa sıradaki onay hiç
   sorulmaz, bekleyen/geç "evet" RET sayılır (R13-3).
"""
from __future__ import annotations

import threading

from core.turn import provenance


def begin_turn() -> None:
    """Yeni kullanıcı turu: turu başlatanın hazırladığı yetkiyle (`provenance.staged`; yoksa kökensiz) temiz köken
    kutusu. Düzeltme (iç) turu bunu ÇAĞIRMAZ — aynı turun parçasıdır."""
    # geçici: brain.py C3 sonrası doğrudan provenance.begin_turn(yetki) çağıracak — sonra silinir
    provenance.begin_turn(provenance.take_staged())


class _Refused:
    """Ret sonucu: bool gibi False + `note` (araç sonucuna; `brain_exec` okur)."""
    __slots__ = ("note",)

    def __init__(self, note: str):
        self.note = note

    def __bool__(self) -> bool:
        return False


def _no_channel(_name, _args):
    return _Refused("(Onay soracak kanal yoktu; Eray'a sorulamadı, güvenli tarafta kalındı.)")


def _killed_since(gen0: int) -> bool:
    """Acil durdurma şu an açık mı ya da soru sorulduğundan beri basıldı mı (arada yeni tur sıfırlamış olsa da)."""
    from soul import safety_shield
    return safety_shield.is_killed() or safety_shield.kill_generation() != gen0


def approval_channel(on_approval, cancel_event=None):
    """Turun onay kanalı: kanal yoksa RET. Onaylar tek tek sorulur (aynı kanalın sarmalayıcıları kilidi paylaşır;
    düzeltme turu yeniden sarar → `RLock`). Sormadan önce iş durduysa / acil durdurma açıksa sorulmaz; cevaptan sonra
    iş durdurulduysa ya da acil durdurma basıldıysa "evet" RET."""
    if on_approval is None:
        return _no_channel
    from soul import safety_shield
    lock = getattr(on_approval, "_one_at_a_time", None) or threading.RLock()

    def ask(name, args):
        with lock:   # paralel araç grubunda ikinci soru birincinin cevabını bekler (R13-2)
            if cancel_event is not None and cancel_event.is_set():
                return _Refused("(İş durduruldu; bu onay hiç sorulmadı, işlem yapılmadı.)")
            if safety_shield.is_killed():
                return _Refused("(Acil durdurma açık; bu onay hiç sorulmadı, işlem yapılmadı.)")
            gen0 = safety_shield.kill_generation()
            res = on_approval(name, args)
        if res and _killed_since(gen0):
            return _Refused("(Acil durdurma; onay geç geldi, işlem yapılmadı.)")
        if res and cancel_event is not None and cancel_event.is_set():
            return _Refused("(İş durduruldu; onay geç geldi, işlem yapılmadı.)")
        return res
    ask._one_at_a_time = lock
    return ask
