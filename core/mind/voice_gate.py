"""VoiceGate — Lucy'nin kendiliğinden konuşmasının TEK kapısı.

    from core.mind import voice_gate
    res = voice_gate.say(
        intent="watch",                       # kim/ne için konuşuyor
        produce=lambda avoid: llm_line(avoid), # avoid: yasak açılış/cümle ipucu ("" ilk denemede)
        deliver=lambda text: speak(text),      # True dönerse konuşuldu sayılır
    )

Sıra: sessiz mod kapısı -> zeminin atomik talebi -> üretim -> RepeatGuard -> (tekrar ise) yasak
listesiyle BİR kez yeniden üretim -> tazelik (ekran değiştiyse bayat söz atılır; ADR-043 A4) -> zemin hâlâ Lucy'de mi
(Eray araya girdiyse söz başlamaz) -> teslim -> hafızaya yaz + LUCY_SPOKE olayı. Talep her yolda (söz, [SESSIZ],
bloklanma, hata) bırakılır ve sonuç dürtüye bildirilir.
Modüller kendi zamanlama/meşguliyet kurallarını (aralık, sohbet kilidi) korur;
VoiceGate ortak olanı yapar: sessizlik, tekrar yasağı, kayıt.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

from core import observation_log as _observation_log
from core.mind.repeat_guard import clean, guard

_SILENT_RE = re.compile(r"\[\s*sess[İIiıi]z\s*\]", re.IGNORECASE)
_LOG: deque[dict] = deque(maxlen=60)
_LOCK = threading.Lock()


@dataclass(frozen=True)
class SayResult:
    spoken: bool
    text: str = ""
    reason: str = ""
    attempts: int = 0
    matched: str = ""          # a repeat refusal: the earlier line of hers it was too like ...
    matched_at: float = 0.0    # ... and when she said it (epoch, 0 = unknown)


def _proactive_allowed(intent: str) -> tuple[bool, str]:
    """Kendiliğinden konuşmaya şu an izin var mı? Karar core.mind.initiative'de."""
    try:
        from core.mind import initiative

        return initiative.allows_speech(intent)
    except Exception:
        return True, ""


def _claim(intent: str) -> str:
    """Zemini atomik al (core.mind.initiative → urges). "" = zemin dolu; diğer = talep jetonu."""
    from core.mind import initiative

    return initiative.claim_floor(intent)


def _floor_still_mine(token: str | None) -> bool:
    from core.mind import initiative

    return initiative.floor_still_mine(token)


def _release(token: str | None, intent: str, outcome: str) -> None:
    if token is None:
        return
    try:
        from core.mind import initiative

        initiative.release_floor(token, intent, outcome)
    except (ImportError, ValueError, RuntimeError):
        _swallowed()


def _outcome(res: SayResult) -> str:
    """Sözün dürtüye sonucu. `blocked` (harcamaz, istek hazır kalır) YALNIZ zemin söz başlatmaya izin vermediyse;
    üretimden sonraki her ret (tekrar, bayat, teslim edilmedi/hatası, üretim hatası, [SESSIZ]) kısmen harcar —
    yoksa aynı hazır istek her tick'te modeli yeniden çağırırdı."""
    if res.spoken:
        return "spoke"
    return "blocked" if res.reason.startswith("zemin") else "silent"


def _log(intent: str, res: SayResult) -> SayResult:
    with _LOCK:
        _LOG.append({"ts": time.time(), "intent": intent, "spoken": res.spoken,
                     "text": res.text, "reason": res.reason, "attempts": res.attempts})
    if res.attempts > 0:   # C6 T0: persisted outcome off the lock; pre-production rejects (floor, permission) skipped
        _observation_log.note_say(intent, res.spoken, res.reason, res.attempts)
    return res


def _stale(screen_version: int | None) -> bool:
    """Söz, dayandığı ekran sürümünden sonra sayfa/başlık değiştiyse bayattır (perception/screen_state)."""
    if screen_version is None:
        return False
    try:
        from perception import screen_state

        return screen_state.stale(screen_version)
    except ImportError:
        return False


def say(intent: str, produce: Callable[[str], str], deliver: Callable[[str], object], *,
        reactive: bool = False, screen_version: int | None = None) -> SayResult:
    """`reactive=True`: kullanıcı başlattı (dokunma/aksiyon) → kendiliğinden-konuşma kısıtı uygulanmaz.
    `reactive=False`: Lucy kendiliğinden konuşuyor → inisiyatif kararına tabi.
    `screen_version`: sözün dayandığı ekran sayfa sürümü; teslimden hemen önce sayfa değiştiyse söz atılır
    (canlı test 2026-11-19: video açıldıktan sonra "hâlâ ana sayfadasın" denmişti)."""
    token = None
    if not reactive:
        allowed, why = _proactive_allowed(intent)
        if not allowed:
            return _log(intent, SayResult(False, reason=why))
        try:
            token = _claim(intent)
        except (ImportError, ValueError, RuntimeError):
            _swallowed()
            token = ""   # talep alınamadıysa söz başlamaz
        if token == "":
            return _log(intent, SayResult(False, reason="zemin dolu"))
    res = SayResult(False, reason="teslim edilmedi")
    try:
        res = _say_claimed(intent, produce, deliver, screen_version, token)
        return res
    finally:
        _release(token, intent, _outcome(res))


def _say_claimed(intent: str, produce: Callable[[str], str], deliver: Callable[[str], object],
                 screen_version: int | None, token: str | None) -> SayResult:
    g = guard()
    attempts = 0
    text, reason = "", ""
    v = None
    for avoid in ("", None):
        attempts += 1
        hint = "" if avoid == "" else g.avoid_hint([text] if text else None)
        try:
            raw = str(produce(hint) or "")
        except Exception as exc:
            return _log(intent, SayResult(False, reason=f"üretim hatası: {type(exc).__name__}", attempts=attempts))
        if not raw.strip() or _SILENT_RE.search(raw):
            return _log(intent, SayResult(False, reason="sessiz/boş", attempts=attempts))
        text = clean(raw)
        v = g.check(text)
        if v.ok:
            reason = ""
            break
        reason = f"tekrar: {v.reason}"
    else:
        return _log(intent, SayResult(False, text=text, reason=reason, attempts=attempts,
                                      matched=v.matched if v else "", matched_at=v.matched_at if v else 0.0))
    if _stale(screen_version):
        return _log(intent, SayResult(False, text=text, reason="bayat: ekran değişti", attempts=attempts))
    if not _floor_still_mine(token):
        return _log(intent, SayResult(False, text=text, reason="zemin: söz sırası başkasına geçti", attempts=attempts))
    try:
        delivered = deliver(text)
    except Exception as exc:
        return _log(intent, SayResult(False, text=text, reason=f"teslim hatası: {type(exc).__name__}", attempts=attempts))
    if delivered is False:
        return _log(intent, SayResult(False, text=text, reason="teslim edilmedi", attempts=attempts))
    remember(text, intent)
    return _log(intent, SayResult(True, text=text, attempts=attempts))


def remember(text: str, source: str = "chat") -> None:
    """Lucy'nin söylediği her cümle (sohbet cevabı dahil) buradan hafızaya girer."""
    t = clean(text)
    if not t:
        return
    guard().remember(t, source)
    try:
        from core import bus

        bus.publish(bus.LUCY_SPOKE, text=t, source=source)
    except Exception:
        _swallowed()


def recent_log(n: int = 15) -> list[dict]:
    with _LOCK:
        return list(_LOG)[-max(1, int(n)):]
