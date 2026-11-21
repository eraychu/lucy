"""Ek kutusu — koşan kullanıcı turuna araya giren ek söz (CT1 B5, 2026-11-20; ADR-049: yeni hedef ≠ eskiyi iptal).

Canlı test 1 (20:07): "ekran kartı fiyatlarını araştırır mısın?" + ARA "Not al sonra bunu." → araştırma öldü. Doğrusu:
ek söz koşan işe EKLENİR. Döngü (ses ve yazılı yol, `mind/turn_control._add_to_turn`; tek yazar) sözü kesilen
kullanıcı turunun kimliğiyle (`lane.turn_task(worker)`) kutuya koyar; beyin her ajan turunun başında kendi turunun
kutusunu boşaltır (`drain_messages`: aynı `lane.turn_task`, beynin iş parçacığından) ve sözü modele verir. Beyin son
cevabını verdikten sonra gelen ek kaybolmaz: döngü turu kapatırken tüketilmeyeni alır (`leftover`), sonraki tur yapar.
Defterdeki karşılığı `commitments.extend`. Yalnız RAM; karar vermez (ek mi, vazgeç mi: Anlama → `decide_interruption`).
"""
from __future__ import annotations

import sqlite3
import threading
import time
from typing import Callable

KAYNAKLAR = ("ara", "onay")   # ara: iş sürerken araya giren söz; onay: onay cevabındaki ek hedef (Task 5)
_PREFIX = {"ara": "(Eray sen çalışırken ekledi)",
           # CT1 final: onay cevabının tamamı ek olur; model onu onaylanan işin tekrarı sanıp işi ikiletmesin.
           # Ret + ek ("Hayır, yazma. Opera'yı kapat."): onay kararı beyne ayrıca gider; ek, reddedilen işi yaptırmaz.
           "onay": "(Eray onay cevabında ekledi — onay sorduğun işin kendisi değil; onun kararı sana ayrıca iletildi, "
                   "reddettiyse o işi yeniden deneme. Burada ondan FARKLI yeni bir istek varsa yalnız onu yap)"}

_LOCK = threading.Lock()
_BOXES: dict[str, list[dict]] = {}


def push(turn_task: str, text: str, kaynak: str = "ara", aileler=None) -> None:
    """Kesilen kullanıcı turunun (`lane.turn_task(worker)`) kutusuna ek söz. Kimliksiz tur ya da boş söz girmez.
    `aileler` (Adım 4 Görev 8, isteğe bağlı): sözün anlaşılan yetenek aileleri — verilirse turun kapsamına eklenir;
    verilmezse kapsam bilinmez olur (`provenance.extend`)."""
    if kaynak not in KAYNAKLAR:
        raise ValueError(f"bilinmeyen ek kaynağı: {kaynak}")
    key, said = str(turn_task or ""), " ".join(str(text or "").split())
    if not key or not said:
        return
    e = {"text": said, "kaynak": kaynak, "t": time.time()}
    if aileler:
        e["aileler"] = tuple(str(a) for a in aileler)
    with _LOCK:
        _BOXES.setdefault(key, []).append(e)


def drain(turn_task: str) -> list[dict]:
    """Turun kutusundaki ekler (geliş sırasıyla) — okunanlar kutudan çıkar."""
    with _LOCK:
        return _BOXES.pop(str(turn_task or ""), [])


def leftover(turn_task: str) -> list[dict]:
    """Tur bitti: beynin tüketmediği ekler (kutu temizlenir). Döngü bunları sonraki tur yapar."""
    return drain(turn_task)


def drain_messages(save: Callable[[str, str], object] | None = None) -> list[dict]:
    """Beyin: bu iş parçacığının kullanıcı turunun ekleri model mesajı olarak (ajan turu başında; tur yoksa boş).
    `save`: beynin geçmiş kaydı (`save_message`) — beynin OKUDUĞU ek Eray'ın sözü olarak konuşma geçmişine bir kez
    yazılır (sonraki turda "notu aldın mı?" bağlamı kaybolmaz). Okunmayan ek burada yazılmaz: sonraki tur olur ve o
    tur kendini yazar; birleşik tur tam metni yazar (çift kayıt yok).
    Adım 4 Görev 8: okunan ek Eray'ın isteğidir — turun yetkisine eklenir (`provenance.extend`; beynin, yani turun iş
    parçacığında): türeme denetimi ek sözü de Eray'ın sözü sayar, anlaşılan aileler kapsama girer."""
    from core.turn import lane, provenance

    out = []
    for e in drain(lane.turn_task(threading.current_thread())):
        provenance.extend(e["text"], e.get("aileler"))
        if save is not None:
            try:
                save("user", e["text"])
            except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error):
                from core.jarvis_log import swallowed

                swallowed()   # geçmiş yazılamadı: ek yine bu turda modele gider
        out.append({"role": "user", "content": f"{_PREFIX[e['kaynak']]} {e['text']}"})
    return out


ARKA_PLAN_ONEKI = "arka_plan:"


def bg_key(task_id: str) -> str:
    """Arka plan görevinin ek kutusu (Görev 7, CT1 (d)): görevin iş parçacığının adı da budur (`core/tasks`). Arka plan
    onayının cevabındaki ek (`ApprovalResult.extra`) buraya konur (`mind/bg_events`); görevin iş parçacığı onay
    sonucuyla birlikte okur (`core/brain_exec`). Kimliksiz görev → ""."""
    return f"{ARKA_PLAN_ONEKI}{task_id}" if str(task_id or "").strip() else ""


def as_text(e: dict) -> str:
    """Kutudaki bir ekin modele giden metni (önek + söz)."""
    return f"{_PREFIX.get(str(e.get('kaynak') or ''), _PREFIX['ara'])} {e.get('text', '')}"


def reset_for_tests() -> None:
    with _LOCK:
        _BOXES.clear()
