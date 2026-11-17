"""Poke / headpat / grab / drop olaylarına canlı iç ses tepkisi.

Artık statik replik havuzu YOK. `react()` yalnızca anlık duygu/ifade
koordinatını döndürür; sesli metin `brain.inner_voice` üzerinden arka planda
LLM'den üretilir. 7 sn spam kapısı burada; tekrar yasağı core.mind'da (VoiceGate).
"""
from __future__ import annotations


import threading
import time
from collections import deque

from core import state_manager

_LOCK = threading.Lock()
_INFLIGHT_LOCK = threading.Lock()
_inflight = False
_last_spoken_at = 0.0
_last_kind = ""
_last_region = ""
_spoken_lines: deque[str] = deque(maxlen=12)
_brain = None
_speaking_fn = None
_user_speaking_fn = None

PROACTIVE_KINDS = frozenset({"jealousy", "spontaneous", "neglect"})
MIN_SPEAK_GAP = 7.0       # sn: aynı/farklı temasta sesli tepki aralığı
SAME_REGION_GAP = 12.0    # sn: aynı bölgeye tekrar temasta ek koruma


def _mood_label() -> str:
    try:
        from soul import mood
        return mood.label()
    except Exception:
        return "neutral"


def _emotion_for(kind: str) -> str:
    label = _mood_label()
    k = str(kind or "").strip().lower()
    if label in ("angry", "sulk"):
        return "angry" if k == "poke" else "smug"
    if label == "playful":
        return "smug"
    if label == "shy":
        return "shy"
    if k == "headpat":
        return "shy"
    if k in ("grab", "drop"):
        return "surprised"
    if k in ("sit", "action"):
        return "relaxed"
    return "surprised"


def set_busy_fns(speaking_fn=None, user_speaking_fn=None) -> None:
    global _speaking_fn, _user_speaking_fn
    _speaking_fn = speaking_fn
    _user_speaking_fn = user_speaking_fn


def set_brain(brain) -> None:
    global _brain
    _brain = brain


def _busy() -> bool:
    for fn in (_speaking_fn, _user_speaking_fn):
        if not callable(fn):
            continue
        try:
            if fn():
                return True
        except Exception:
            continue
    return False


def can_speak(kind: str, region: str = "") -> bool:
    """7 sn spam + aynı bölge + konuşma/LLM tek uçuş koruması."""
    k = str(kind or "").strip().lower()
    r = str(region or "").strip().lower()
    if k.endswith("_end"):
        return False
    if _inflight or _busy():
        return False
    now = time.monotonic()
    with _LOCK:
        if now - float(_last_spoken_at or 0.0) < MIN_SPEAK_GAP:
            return False
        if k == _last_kind and r == _last_region and (now - float(_last_spoken_at or 0.0)) < SAME_REGION_GAP:
            return False
    return True


def _generate(kind: str, region: str, intensity: float, avoid: str = "") -> str:
    if _brain is None:
        return ""  # brain bağlı değilse statik cümle yok; sus
    try:
        return str(_brain.inner_voice(kind, region, intensity, avoid=avoid) or "")
    except Exception:
        return ""


def _say(kind: str, region: str, intensity: float, deliver) -> str:
    """Üret -> tekrar yasağı (gerekirse bir kez yeniden) -> teslim. Hepsi core.mind'da."""
    global _last_spoken_at, _last_kind, _last_region
    from core import mind

    spoken: list[str] = []

    def _deliver(text: str):
        spoken.append(text)
        if callable(deliver):
            return deliver(text)
        return True

    # Dokunma/aksiyon kullanıcı başlatır: kendiliğinden-konuşma kısıtı (rica/etkinlik) uygulanmaz.
    # Kıskançlık/kendiliğinden olaylar ise Lucy'nin inisiyatifidir → kısıta tabi.
    proactive = str(kind or "").lower() in PROACTIVE_KINDS
    res = mind.say("jealousy" if proactive else f"interaction:{kind}",
                   lambda avoid: _generate(kind, region, intensity, avoid), _deliver,
                   reactive=not proactive)
    if not res.spoken:
        return ""
    with _LOCK:
        _spoken_lines.append(res.text)
        _last_spoken_at = time.monotonic()
        _last_kind = str(kind or "").strip().lower()
        _last_region = str(region or "").strip().lower()
    return res.text


def spawn_line(kind: str, region: str = "", intensity: float = 0.5, deliver=None) -> bool:
    """LLM'i arka planda üret; metin gelince `deliver(text)` çağır."""
    global _inflight
    if not can_speak(kind, region):
        return False
    with _INFLIGHT_LOCK:
        if _inflight:
            return False
        _inflight = True

    def _run():
        global _inflight
        try:
            _say(kind, region, float(intensity or 0.5), deliver)
        finally:
            with _INFLIGHT_LOCK:
                _inflight = False

    threading.Thread(target=_run, daemon=True).start()
    return True


def react(kind: str, region: str = "", intensity: float = 0.5) -> dict:
    """Dönen: {kind, text: "", emotion, pose?}. Sesli metin ayrı üretilir."""
    k = str(kind or "").strip().lower()
    r = str(region or "?").strip().lower()
    try:
        from core import posture
        pose = posture.current()
    except Exception:
        pose = "standing"
    return {
        "kind": f"{k}_ack" if k else "interaction_ack",
        "text": "",
        "emotion": _emotion_for(k),
        "region": r,
        "intensity": round(float(intensity or 0.0), 2),
        "pose": pose,
    }


def status() -> dict:
    with _LOCK:
        return {
            "last_spoken_at": round(float(_last_spoken_at or 0.0), 3),
            "last_kind": _last_kind,
            "last_region": _last_region,
            "lines": list(_spoken_lines),
            "inflight": bool(_inflight),
            "busy": _busy(),
        }


# ---- Modül sözleşmesi + olay abonelikleri (Faz 3) ----
from core import bus as _bus  # noqa: E402
from core import modules as _modules  # noqa: E402

MANIFEST = _modules.register(_modules.Manifest(
    name="interaction_react",
    summary="Dokunma/okşama/aksiyon sonrası kısa iç ses tepkisi",
    reads=("mood", "posture", "consciousness"),
    writes=("voice", "interaction_lines"),
    subscribes=(_bus.PHYSICAL_CONTACT,),
    publishes=(),
    flag="JARVIS_MODULE_INTERACTION_REACT",
))


def _on_contact(kind="", region="", intensity=0.5, deliver=None, **_p) -> None:
    if MANIFEST.enabled():
        spawn_line(kind, region, intensity, deliver)


_bus.subscribe(_bus.PHYSICAL_CONTACT, _on_contact, module="interaction_react")
