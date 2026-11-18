"""Anlatım otoritesi — birlikte izleme yorumu / "devamlı anlat" kipi AÇIK mı, nasıl durur (canlı test 3b).

Kök neden (2026-11-19 logları): Eray "anlatmayı bırak", "anlatma artık", "neden hâlâ anlatıyorsun" dedi; model
durdurma aracını HİÇ çağırmadı, yine de "Kestim, susuyorum" / "Tamam, sustum" dedi; zamanlanmış anlatım işleri
~40 sn'de bir sürdü; sonunda Lucy "son iki mesaj senin anlat demenden önceydi" diye inkâr etti. "Sus" da yalnız
kendiliğinden konuşmayı kısıyordu (karar 7: "sus artık" konuşmayı VE paylaşımı susturur).

Bu modül:
- `active()` — tek doğru kaynak: zamanlayıcıda bekleyen ya da çalışan "Video yorumu" işi var mı.
- `stop()` — modele bırakılmadan, garantili durdurur (zamanlı işler + çalışan görevler) ve zamanı not eder:
  durdurmadan ÖNCE başlamış bir yorum sonradan biterse söylenmez (`stopped_after`).
- `handle(metin)` — anlatım açıkken kısa durdurma isteği ("anlatma", "bırak", "yeter", "sus", "kes") → `stop()`.
- `prompt_line()` — bilinç bloğu için gerçek durum (Lucy açık anlatımı "kapattım" diyemesin).
"""
from __future__ import annotations

import re
import time
from typing import Any

TITLE = "Video yorumu"
_STATE: dict[str, Any] = {"jarvis": None, "stopped_at": 0.0, "interval_sec": 0}

_STOP_RE = re.compile(
    r"(?<![a-zçğıöşü])(anlatma(?:y[ıi]\s+(?:b[ıi]rak|kes|durdur|kapat))?|anlatmas[ıi]n|anlatm[ıi]yor|"
    r"yorum(?:u|lar[ıi])?\s+(?:kes|durdur|b[ıi]rak|kapat|yapma)|yorumlama|yeter|sus(?:sana|un|ar\s+m[ıi]s[ıi]n)?|"
    r"kes(?:\s+art[ıi]k)?|"
    r"b[ıi]rak(?:\s+art[ıi]k)?|kapat\s+(?:anlat|yorum)\w*|dur\b|durdur)(?![a-zçğıöşü])", re.I)
MAX_WORDS = 10


def bind(jarvis: Any) -> None:
    _STATE["jarvis"] = jarvis


def _j():
    return _STATE.get("jarvis")


def active() -> bool:
    j = _j()
    if j is None:
        return False
    try:
        if any(str(job.get("title") or "").startswith(TITLE) for job in j.scheduler.list_jobs(limit=100)):
            return True
        return any((t.title or "").startswith(TITLE) and t.status in ("running", "waiting_approval")
                   for t in j.tasks.list_tasks())
    except (AttributeError, RuntimeError):
        return False


def note_started(interval_sec: int) -> None:
    _STATE["interval_sec"] = int(interval_sec)
    _STATE["stopped_at"] = 0.0


def stop(reason: str = "") -> dict:
    """Garantili durdurma. Dönen: {"jobs": iptal edilen zamanlı iş, "tasks": durdurulan çalışan görev}."""
    j = _j()
    out = {"jobs": 0, "tasks": 0}
    _STATE["stopped_at"] = time.time()
    if j is None:
        return out
    try:
        out["jobs"] = int(j.scheduler.cancel_matching(TITLE) or 0)
        for t in j.tasks.list_tasks():
            if (t.title or "").startswith(TITLE) and j.tasks.cancel(t.id):
                out["tasks"] += 1
    except (AttributeError, RuntimeError):
        return out
    try:
        from core.system_log import system_log

        system_log("info", "narration", f"anlatım durduruldu ({reason or '-'}): {out}")
    except ImportError:
        return out
    return out


def stopped_after(created_at: float | None) -> bool:
    """Bu yorum işi durdurmadan önce mi başladı? (Öyleyse sonucu söylenmez.)"""
    at = float(_STATE.get("stopped_at") or 0.0)
    return bool(at) and float(created_at or 0.0) <= at


def is_stop_request(text: str) -> bool:
    t = " ".join(str(text or "").replace("İ", "i").replace("I", "ı").casefold().split())
    return bool(t) and len(t.split()) <= MAX_WORDS and bool(_STOP_RE.search(t))


def handle(text: str) -> dict | None:
    """Anlatım açıkken kısa durdurma isteği → garantili durdur. Uygulandıysa sonuç, değilse None."""
    if not is_stop_request(text) or not active():
        return None
    return stop(f"Eray: {str(text)[:40]}")


def prompt_line() -> str:
    if not active():
        return ""
    every = int(_STATE.get("interval_sec") or 0)
    return (f"- Anlatım kipi AÇIK (her ~{every} sn'de bir kısa anlatım). Eray 'anlatma/bırak/yeter' derse sistem "
            "durdurur; kapanmadan 'kapattım/sustum' deme." if every else
            "- Anlatım kipi AÇIK. Kapanmadan 'kapattım/sustum' deme.")
