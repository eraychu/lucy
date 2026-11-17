"""VoiceGate — Lucy'nin kendiliğinden konuşmasının TEK kapısı.

    from core.mind import voice_gate
    res = voice_gate.say(
        intent="watch",                       # kim/ne için konuşuyor
        produce=lambda avoid: llm_line(avoid), # avoid: yasak açılış/cümle ipucu ("" ilk denemede)
        deliver=lambda text: speak(text),      # True dönerse konuşuldu sayılır
    )

Sıra: sessiz mod kapısı -> üretim -> RepeatGuard -> (tekrar ise) yasak listesiyle
BİR kez yeniden üretim -> teslim -> hafızaya yaz + LUCY_SPOKE olayı.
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


def _proactive_allowed(intent: str) -> tuple[bool, str]:
    """Kendiliğinden konuşmaya şu an izin var mı? Karar core.mind.initiative'de."""
    try:
        from core.mind import initiative

        return initiative.allows_speech(intent)
    except Exception:
        return True, ""


def _log(intent: str, res: SayResult) -> SayResult:
    with _LOCK:
        _LOG.append({"ts": time.time(), "intent": intent, "spoken": res.spoken,
                     "text": res.text, "reason": res.reason, "attempts": res.attempts})
    return res


def say(intent: str, produce: Callable[[str], str], deliver: Callable[[str], object], *,
        reactive: bool = False) -> SayResult:
    """`reactive=True`: kullanıcı başlattı (dokunma/aksiyon) → kendiliğinden-konuşma kısıtı uygulanmaz.
    `reactive=False`: Lucy kendiliğinden konuşuyor → inisiyatif kararına tabi."""
    if not reactive:
        allowed, why = _proactive_allowed(intent)
        if not allowed:
            return _log(intent, SayResult(False, reason=why))
    g = guard()
    attempts = 0
    text, reason = "", ""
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
        return _log(intent, SayResult(False, text=text, reason=reason, attempts=attempts))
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
