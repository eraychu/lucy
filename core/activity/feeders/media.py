"""Medya kanıt besleyicisi — "Eray (ve Lucy) video izliyor" (ADR-017, Faz D).

Önceden `watching` yalnız `tools/video.start_listening` ile başlıyordu; Omni-Watch açıkken o yol hiç
çalışmıyordu → Lucy YouTube açıkken "sana bakıyorum" diyordu (canlı test 2026-11-18).

Kanıt = sistem sesi GERÇEKTEN çalıyor (Omni'nin paylaşılan ses kaydedicisi) VE ön plandaki ya da az önce
görülen pencere bir medya penceresi (YouTube, Netflix, VLC…). İkisi birden yoksa başlamaz (ilke 12).
Kayıt kanıtı kaynağına yeniden sorar (`evidence`); ses 20 sn susarsa etkinlik kendiliğinden biter.

Tek kayıt, tek sahip (stab1 2026-11-23): `watching` yalnız bu modülün `KEY` kaydıdır. `tools/video`'nun dinleme
oturumu ayrı bir kayıt AÇMAZ; duyduğu sesi `note_listening` ile aynı kayda kanıt olarak verir. Eskiden iki kayıt
("media" + "video") yan yana açılıyor, biri kanıtını kaybedince "izleme bitti/başladı" diye çırpınıyordu (E1
01:16–01:21: 4 dk'da 5 kez). Kaydın sorgusu iki kaynaktan birinin hâlâ doğrulamasıdır.

Windows medya oturumu (SMTC, `winsdk`) "oynuyor" diyorsa o da ses kanıtı sayılır; medya penceresi iki monitörde de
aranır (Ekran Durumu, ADR-043 A4).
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


def observe(level: float, title: str, now: float | None = None, smtc_playing: bool = False) -> str:
    """Omni döngüsünden kanıt. Döndürür: "started" | "touched" | "" (kanıt yok)."""
    t = time.monotonic() if now is None else now
    with _LOCK:
        if is_media_title(title):
            _TITLE["media"], _S["media_title_at"] = title, t
        if float(level or 0.0) >= AUDIO_ON or smtc_playing:
            _S["audio_at"] = t
        title_seen = _TITLE["media"]
    if not is_playing(t):
        return ""
    from core import activity

    if activity.touch(KEY):
        return "touched"
    d = activity.start("watching", key=KEY, origin="self", evidence_source="omni.media",
                       evidence_detail=f"sistem sesi çalıyor + medya penceresi ({title_seen[:50]})",
                       goal="ekranda oynayan videoyu Eray'la izlemek",
                       why="medya penceresinde ses çalıyor", label=_label(title_seen), probe=evidence)
    return "started" if getattr(d, "accepted", False) else ""


def _listening_playing() -> bool:
    try:
        from tools import video

        return bool(video.is_playing())
    except ImportError:
        return False


def evidence() -> bool:
    """Kaydın sorgusu: Omni medya kanıtı ya da video dinleme oturumunun gerçek sesi (biri yeter)."""
    return is_playing() or _listening_playing()


def note_listening(level: float, *, user_asked: bool, label: str, why: str, detail: str = "") -> str:
    """`tools/video` dinleme oturumu sistem sesini gerçekten duydu: aynı `watching` kaydını başlat/tazele.
    Döndürür: "started" | "touched" | ""."""
    from core import activity

    if activity.touch(KEY):
        return "touched"
    d = activity.start("watching", key=KEY, origin="user" if user_asked else "self", evidence_source="tools.video",
                       evidence_detail=detail or f"sistem sesi çalıyor (seviye {float(level or 0.0):.3f})",
                       goal="ekranda oynayan videoyu izlemek", why=why, label=label, probe=evidence)
    return "started" if getattr(d, "accepted", False) else ""


def listening_stopped(outcome: str = "video dinleme durdu") -> None:
    """Dinleme oturumu kapandı: Omni hâlâ oynayan bir medya görmüyorsa izleme biter (görüyorsa sürer)."""
    if is_playing():
        return
    from core import activity

    activity.end(KEY, outcome=outcome)


def reset_for_tests() -> None:
    with _LOCK:
        _S.update(audio_at=0.0, media_title_at=0.0)
        _TITLE["media"] = ""


# ---------------------------------------------------------------- dürüst içerik bilgisi (canlı test 3)
import re as _re

WATCH_QUESTION_RE = _re.compile(
    r"(?<![a-zçğıöşü])(videoda|ekranda|izledi[gğ]in|izliyorsun|ne oluyor|neler oluyor|ne yap[ıi]yor(?:lar)?|"
    r"kim bu|kimler|ne var|anlat|anlatsana|anlat[ıi]r m[ıi]s[ıi]n|yorumla|devam[l]?[ıi]|s[üu]rekli)",
    _re.IGNORECASE)
NARRATE_RE = _re.compile(r"(?<![a-zçğıöşü])(devaml[ıi]|s[üu]rekli|durmadan|soluksuz|hep)\b.*(anlat|yorumla|konu[şs])|"
                         r"(anlat|yorumla)\w*\s+(devaml[ıi]|s[üu]rekli|durmadan)", _re.IGNORECASE)


def watching_now() -> bool:
    """Lucy'nin kayıtlı bir izleme etkinliği var mı (odakta ya da sohbet yüzünden duraklatılmış)?"""
    try:
        from core import activity

        return any(getattr(a, "kind", "") == "watching" for a in activity.get_machine().items.values())
    except (ImportError, AttributeError):
        return False


def knowledge_line() -> str:
    """İzlerken içerik hakkında GERÇEKTEN ne bildiğini söyleyen bilinç satırı (uydurma sahne olmasın)."""
    if not watching_now():
        return ""
    with _LOCK:
        title = _TITLE["media"]
    heard = False
    try:
        from tools import video

        heard = bool(video.is_listening())
    except ImportError:
        heard = False
    known = "ses dökümü var (`watch_context`)" if heard else f"YALNIZ başlık: \"{title[:70]}\""
    return (f"- İzlediğin içerik hakkında bildiğin: {known}. Sahneyi görmedin; ne olduğu sorulursa UYDURMA — "
            "ekrana bak (`see_screen` / `watch_context`) ya da göremediğini söyle.")
