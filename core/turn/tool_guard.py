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

import contextvars
import threading
import time
from collections import deque
from contextlib import contextmanager, nullcontext
from typing import Any

from core.turn import provenance


class OnayIstegi(dict):
    """`kirmizi_cizgi.v1` açıkken onay kanalına giden argümanlar: aracın argümanlarının kopyası (sözlük gibi davranır;
    kuyruklardan — sesli/yazılı döngü, arka plan onayı — aynı nesne geçer) + kararın kendisi (`karar`, `core.redline.
    Karar`). Soru, gerekçe ve betim YALNIZ `Karar.ne` / `Karar.neden`'den (`mind/approval`); `Karar.kanit` soruya girmez.
    Kanal imzası değişmez: `on_approval(name, args)`. `kanal` (6j): "telefon" = Eray bilgisayarın başında değil ama
    telefondan ulaşılıyor — soru telefona gider (`mind/approval.converse`); boş = eskisi gibi (masaüstü)."""
    __slots__ = ("karar", "kanal")

    def __init__(self, args, karar, kanal: str = ""):
        super().__init__(args if isinstance(args, dict) else {})
        self.karar = karar
        self.kanal = str(kanal or "")


# `ertele` (Eray yokken çizgi işi): kalıcı kayıt Görev 11'in yokluk günlüğündedir (`core/presence/absence`,
# `tur="onay_bekliyor"`; Eray dönünce her zaman söylenir, iş kendiliğinden yeniden başlamaz — K18). Bu RAM listesi sürecin
# kendi görünümüdür (teşhis/test). Sınır mühendisliktir: kayıt şişmesin.
_ONAY_BEKLIYOR_SINIRI = 200
_ONAY_BEKLIYOR: deque = deque(maxlen=_ONAY_BEKLIYOR_SINIRI)
_OB_LOCK = threading.Lock()


def onay_bekliyor_kaydet(tool: str, karar, yetki=None) -> dict:
    """Eray dönünce sorulacak iş (araç ÇALIŞMADI). Ham argüman/komut kaydedilmez: yalnız aracın adı + kararın insan
    dilindeki hali (`ne`, `neden`) + yetkinin kaynağı/isteği."""
    kayit: dict[str, Any] = {
             "tur": "onay_bekliyor", "arac": str(tool or ""), "ne": str(getattr(karar, "ne", "") or ""),
             "neden": str(getattr(karar, "neden", "") or ""), "cizgi": getattr(karar, "cizgi", None),
             "kaynak": str(getattr(yetki, "kaynak", "") or ""), "istek": str(getattr(yetki, "istek", "") or "")[:200],
             "zaman": time.time()}
    with _OB_LOCK:
        _ONAY_BEKLIYOR.append(kayit)
    try:
        from core.system_log import system_log
        system_log("info", "onay", f"onay bekliyor (Eray yok, ertelendi): {kayit['ne'][:120]}", echo_console=False)
    except (ImportError, OSError):
        from core.jarvis_log import swallowed
        swallowed()
    _yokluk_gunlugune(kayit, yetki)
    return dict(kayit)


def _yokluk_gunlugune(kayit: dict, yetki) -> None:
    """Görev 11 (S4.4): ertelenen çizgi işi yokluk günlüğüne `onay_bekliyor` olarak yazılır — "Eray dönünce sorulacak"
    sözü buradan gerçek olur (beyin ve görev motoru aynı tek yoldan; `brain_exec._yapilmadi`). Ham argüman yok: kararın
    insan dilindeki hali + gerekçe + isteğin kaynağı. Bayrak `donus_raporu.v1` kapalıyken yalnız RAM kaydı (eski yol)."""
    from core.jarvis_log import swallowed

    try:
        from core import config

        if not config.get("donus_raporu.v1"):
            return
        from core.presence import absence

        kanit = [f"neden: {kayit['neden']}"] if kayit["neden"] else []
        if kayit["istek"]:
            kim = {"eray_istegi": "Eray'ın isteği", "lucy_hedefi": "senin hedefin"}.get(kayit["kaynak"], "istek")
            kanit.append(f"{kim}: {kayit['istek']}")
        absence.record("onay_bekliyor", kayit["ne"] or f"{kayit['arac']} işi", kanit=kanit,
                       ref=str(getattr(yetki, "ref", "") or ""))
    except (ImportError, KeyError, OSError, ValueError, TypeError):
        swallowed()


def onay_bekleyenler() -> list[dict]:
    with _OB_LOCK:
        return [dict(k) for k in _ONAY_BEKLIYOR]


def _reset_onay_bekliyor_for_tests() -> None:
    with _OB_LOCK:
        _ONAY_BEKLIYOR.clear()


def begin_turn() -> None:
    """Yeni kullanıcı turu: turu başlatanın hazırladığı yetkiyle (`provenance.staged`; yoksa kökensiz) temiz köken
    kutusu. Düzeltme (iç) turu bunu ÇAĞIRMAZ — aynı turun parçasıdır."""
    # geçici: brain.py C3 sonrası doğrudan provenance.begin_turn(yetki) çağıracak — sonra silinir
    provenance.begin_turn(provenance.take_staged())


# A1 (R14-1): ONE kill-switch generation snapshot per tool call. `brain_exec._execute_tool_inner` takes it at entry
# and publishes it here for the duration of the call (`call_generation`); the channel compares with THAT snapshot,
# not one taken after waiting on the lock. Kill pressed after entry and reset by a new turn before the question ->
# the question is never asked (it could never run: brain_exec drops a late "evet" against the same snapshot).
# A ContextVar is per thread here (no `copy_context` hand-off): each call of a parallel tool group sets its own in
# its pool thread, which is also the thread that calls the channel. Without a published snapshot (task engine,
# direct callers) the channel takes its own at ask entry, before the lock wait.
_CALL_GEN: contextvars.ContextVar = contextvars.ContextVar("lucy_tool_call_kill_gen", default=None)


@contextmanager
def call_generation(gen: int):
    """Publish the tool call's entry kill generation to the approval channel for the duration of the call."""
    tok = _CALL_GEN.set(int(gen))
    try:
        yield
    finally:
        _CALL_GEN.reset(tok)


# A2 (R14-2): refusal kinds. `SORULMADI` = Eray was never asked (cancel, kill switch on/pressed, no channel); `GEC` =
# he said yes but the kill switch / a stop came in between. A falsy answer without a kind is Eray's own no.
SORULMADI, GEC = "sorulmadi", "gec"
REDDEDILDI = "Kullanıcı onay vermedi. İşlem gerçekleştirilmedi."
_KILL_ACIK = "ACİL KILL-SWITCH: Onay sorulmadı — acil durdurma açık; Eray'a hiç sorulmadı, işlem yapılmadı."
KILL_SORULMADI = ("ACİL KILL-SWITCH: Onay sorulmadı — bu işlem başladıktan sonra acil durdurma basıldı; Eray'a hiç "
                  "sorulmadı, işlem yapılmadı.")
KILL_GEC = "ACİL KILL-SWITCH: Acil durdurma basıldı; onay geç geldi, işlem yapılmadı."
_IPTAL_SORULMADI = "YAPILMADI — Onay sorulmadı: iş durduruldu; Eray'a hiç sorulmadı, işlem yapılmadı."
_IPTAL_GEC = "YAPILMADI — İş durduruldu; onay geç geldi, işlem yapılmadı."
_KANAL_YOK = ("YAPILMADI — Onay sorulmadı: onay soracak kanal yoktu; Eray'a sorulamadı, güvenli tarafta kalındı.")


class _Refused:
    """Ret sonucu: bool gibi False + `note` (araç sonucuna; `brain_exec` okur) + `kind` (A2: `SORULMADI` / `GEC`;
    boş = gerekçesi `note`'ta olan ret)."""
    __slots__ = ("note", "kind")

    def __init__(self, note: str, kind: str = ""):
        self.note = note
        self.kind = kind

    def __bool__(self) -> bool:
        return False


def refusal_text(approved) -> str:
    """A2: the model-facing result of a refused approval leads with the TRUE reason. Never asked / late yes -> the
    channel's own sentence (`_Refused.kind`); "Kullanıcı onay vermedi" only for Eray's real no (his words and their
    meaning stay in the note — ADR-043)."""
    note = str(getattr(approved, "note", "") or "")
    if getattr(approved, "kind", "") in (SORULMADI, GEC) and note:
        return note
    return REDDEDILDI + (f" {note}" if note else "")


def _no_channel(_name, _args):
    return _Refused(_KANAL_YOK, SORULMADI)


def _killed_since(gen0: int) -> bool:
    """Acil durdurma şu an açık mı ya da soru sorulduğundan beri basıldı mı (arada yeni tur sıfırlamış olsa da)."""
    from soul import safety_shield
    return safety_shield.is_killed() or safety_shield.kill_generation() != gen0


# Step 5 MM5 (design F3): mission approval questions are ordered by the task engine's ApprovalBroker (one open question
# per channel, job named); a question of the LIVE user turn (P0) takes the channel while it is asked: the broker's open
# mission question is withdrawn and asked again afterwards. The owner (`ApprovalBroker.supersede` over every channel)
# is registered by `core/task_engine/hooks`; none registered (engine off) = nothing to take.
_KANAL_SAHIBI: list = [None]


def set_channel_owner(fn):
    """`fn()` -> context manager that holds every approval channel for the foreground turn (None clears). Returns
    the previous owner."""
    prev, _KANAL_SAHIBI[0] = _KANAL_SAHIBI[0], fn
    return prev


def channel_lock():
    """Context manager: the live turn's question holds the approval channel (P0) against mission questions."""
    fn = _KANAL_SAHIBI[0]
    if fn is None:
        return nullcontext()
    try:
        return fn()
    except Exception:  # noqa: BLE001 — a broken owner must not block the foreground question
        from core.jarvis_log import swallowed
        swallowed()
        return nullcontext()


def _foreground() -> bool:
    """This thread runs Eray's live user turn (lane state, not words). Mission / background threads do not take the
    channel from the broker: their questions are queued by it."""
    try:
        from core.turn import lane
        return lane.in_user_turn()
    except ImportError:
        return False


def approval_channel(on_approval, cancel_event=None):
    """Turun onay kanalı: kanal yoksa RET. Onaylar tek tek sorulur (aynı kanalın sarmalayıcıları kilidi paylaşır;
    düzeltme turu yeniden sarar → `RLock`). Sormadan önce iş durduysa / acil durdurma açıksa sorulmaz; cevaptan sonra
    iş durdurulduysa ya da acil durdurma basıldıysa "evet" RET. MM5: canlı turun sorusu soruluyken kanal turundur
    (`channel_lock`; görev sorusu geri çekilir, sonra yeniden sorulur)."""
    if on_approval is None:
        return _no_channel
    from soul import safety_shield
    lock = getattr(on_approval, "_one_at_a_time", None) or threading.RLock()

    def ask(name, args):
        gen0 = _CALL_GEN.get()   # A1: the tool call's entry snapshot; none published -> this ask's entry
        if gen0 is None:
            gen0 = safety_shield.kill_generation()
        with lock:   # paralel araç grubunda ikinci soru birincinin cevabını bekler (R13-2)
            if cancel_event is not None and cancel_event.is_set():
                return _Refused(_IPTAL_SORULMADI, SORULMADI)
            if safety_shield.is_killed():
                return _Refused(_KILL_ACIK, SORULMADI)
            if safety_shield.kill_generation() != gen0:   # pressed (and reset) since the call began: can never run
                return _Refused(KILL_SORULMADI, SORULMADI)
            with (channel_lock() if _foreground() else nullcontext()):
                res = on_approval(name, args)
        if res and _killed_since(gen0):
            return _Refused(KILL_GEC, GEC)
        if res and cancel_event is not None and cancel_event.is_set():
            return _Refused(_IPTAL_GEC, GEC)
        return res
    ask._one_at_a_time = lock
    return ask
