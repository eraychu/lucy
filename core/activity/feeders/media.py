"""Medya kanıt besleyicisi — "Eray (ve Lucy) video izliyor" (ADR-017, Faz D).

Önceden `watching` yalnız `tools/video.start_listening` ile başlıyordu; Omni-Watch açıkken o yol hiç
çalışmıyordu → Lucy YouTube açıkken "sana bakıyorum" diyordu (canlı test 2026-11-18).

Kanıt = sistem sesi GERÇEKTEN çalıyor (Omni'nin paylaşılan ses kaydedicisi) VE ön plandaki ya da az önce
görülen pencere bir medya penceresi (YouTube, Netflix, VLC…). İkisi birden yoksa başlamaz (ilke 12).
Kayıt kanıtı kaynağına yeniden sorar (`is_playing`); ses 20 sn susarsa etkinlik kendiliğinden biter.
`tools/video` kendi dinleme oturumunu yürütüyorsa (anahtar "video") ikinci kayıt açılmaz.

Windows medya oturumu (SMTC) kanıtı ileride eklenebilir (`winsdk` kurulumu Eray onayına bağlı).
"""
from __future__ import annotations

import threading
import time

KEY = "media"
AUDIO_ON = 0.002
AUDIO_EVIDENCE_SEC = 20.0
TITLE_MEMORY_SEC = 60.0

_LOCK = threading.Lock()
_S: dict[str, float] = {"audio_at": 0.0, "media_title_at": 0.0}
_TITLE: dict[str, str] = {"media": ""}


def _media_re():
    from core.mind.initiative import ACTIVITY_PATTERNS

    return dict(ACTIVITY_PATTERNS)["izliyor"]


def is_media_title(title: str) -> bool:
    return bool(title) and bool(_media_re().search(title))


def is_playing(now: float | None = None) -> bool:
    t = time.monotonic() if now is None else now
    with _LOCK:
        return (t - _S["audio_at"]) < AUDIO_EVIDENCE_SEC and (t - _S["media_title_at"]) < TITLE_MEMORY_SEC


def _label(title: str) -> str:
    return "YouTube videosu izliyorum." if "youtube" in (title or "").lower() else "Bir video izliyorum."


def observe(level: float, title: str, now: float | None = None) -> str:
    """Omni döngüsünden kanıt. Döndürür: "started" | "touched" | "" (kanıt yok)."""
    t = time.monotonic() if now is None else now
    with _LOCK:
        if is_media_title(title):
            _TITLE["media"], _S["media_title_at"] = title, t
        if float(level or 0.0) >= AUDIO_ON:
            _S["audio_at"] = t
        title_seen = _TITLE["media"]
    if not is_playing(t):
        return ""
    from core import activity

    if activity.is_active("video"):          # tools/video kendi oturumunu yürütüyor
        return ""
    if activity.touch(KEY):
        return "touched"
    d = activity.start("watching", key=KEY, origin="self", evidence_source="omni.media",
                       evidence_detail=f"sistem sesi çalıyor + medya penceresi ({title_seen[:50]})",
                       goal="ekranda oynayan videoyu Eray'la izlemek",
                       why="medya penceresinde ses çalıyor", label=_label(title_seen), probe=is_playing)
    return "started" if getattr(d, "accepted", False) else ""


def reset_for_tests() -> None:
    with _LOCK:
        _S.update(audio_at=0.0, media_title_at=0.0)
        _TITLE["media"] = ""
