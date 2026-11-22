"""Lucy duruş otoritesi — alt vücut pozuna giden TEK kapı.

Kullanım (kabuk dışındaki herkes):

    from core import posture
    posture.request("sitting", "user", "kullanıcı 'otur' dedi")
    posture.current()            # -> "ledge_sitting" ...

Kaynaklar: user > physical > rule > self > auto > speech (bkz. machine.py; `self` = Lucy's own choice).

Akış:
  * Masaüstü kabuğu (run_jarvis3d) `register_applier` ile kayıtlıysa istek onun
    Qt kuyruğuna gider; kabuk `gate()` ile makineye sorar, kabul edilirse
    kinematiği (kenardan inme vb.) uygular ve frontend'e çizdirir.
  * Kabuk yoksa (yalnız sunucu / test) karar burada verilir ve kabul edilen
    duruş `{type: "posture"}` olayıyla frontend'e yayınlanır.
Frontend hiçbir poz kararı vermez; yalnız bu olayları/komutları çizer.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

from typing import Callable

from core.posture.machine import (
    BASE_POSTURES,
    POSTURE_ACTIONS,
    PRIORITY,
    SEATED,
    Decision,
    PostureMachine,
    get_machine,
    reset_machine,
)

__all__ = [
    "BASE_POSTURES", "PRIORITY", "SEATED", "Decision", "PostureMachine",
    "get_machine", "reset_machine", "request", "gate", "current", "snapshot",
    "set_locked", "register_applier", "register_broadcaster", "source_from_tag",
    "POSTURE_ACTIONS", "posture_for_action", "set_overlay",
]

_applier: Callable[[dict], object] | None = None
_broadcaster: Callable[[dict], object] | None = None


def register_applier(fn: Callable[[dict], object] | None) -> None:
    """Masaüstü kabuğu poz komut kuyruğunu kaydeder (None = kaldır)."""
    global _applier
    _applier = fn


def register_broadcaster(fn: Callable[[dict], object] | None) -> None:
    """Kabuk yokken kabul edilen duruşu frontend'e yayınlayan fonksiyon."""
    global _broadcaster
    _broadcaster = fn


def _trace(d: Decision, origin: str, reason: str) -> None:
    try:
        from core import pose_trace

        pose_trace.trace(f"{origin}:{d.source}", d.old, d.requested, d.reason if not reason else
                         f"{reason} ({d.reason})", ignored=not d.accepted)
    except Exception:
        _swallowed()


def gate(pose: str, source: str, reason: str = "") -> Decision:
    """Kararı ver ve makineyi güncelle. Kabuk bunu poz uygulamadan önce çağırır."""
    d = get_machine().request(pose, source, reason)
    if d.changed or not d.accepted:
        _trace(d, "posture", reason)
    if d.changed:
        try:
            from core import bus

            bus.publish(bus.POSTURE_CHANGED, old=d.old, new=d.new, source=d.source)
        except Exception:
            _swallowed()
    return d


def request(pose: str, source: str, reason: str = "") -> Decision | None:
    """Poz isteğinin TEK giriş noktası (kabuk dışı çağıranlar için).

    Kabuk kayıtlıysa istek onun kuyruğuna gider ve karar orada verilir (None döner).
    Değilse karar burada verilir ve kabul edilirse yayınlanır.
    """
    pose = str(pose or "").strip().lower()
    src = source if source in PRIORITY else "auto"
    if _applier is not None:
        try:
            _applier({"op": "pose", "pose": pose, "source": src, "reason": str(reason or "")})
            return None
        except Exception:
            _swallowed()
    d = gate(pose, src, reason)
    if d.changed and _broadcaster is not None:
        try:
            _broadcaster({"type": "posture", "base": d.new, "source": src})
        except Exception:
            _swallowed()
    return d


def posture_for_action(action_id: str) -> str | None:
    """Aksiyon bir duruş değişimiyse hedef duruşu döndür (`sit` -> `sitting`)."""
    return POSTURE_ACTIONS.get(str(action_id or "").strip().lower())


def set_overlay(overlay: str) -> str:
    """Üst vücut durumu (konuşma/aksiyon/dinleme). Alt vücudu ASLA değiştirmez."""
    return get_machine().set_overlay(overlay)


def _read(fn):
    """Okuma sırasında landing→standing kendiliğinden geçtiyse bunu da yayınla (eskiden sessizdi)."""
    m = get_machine()
    before = m.base
    out = fn(m)
    if before == "landing" and m.base != "landing":
        from core import bus  # publish: dinleyici hataları bus içinde yalıtılır

        bus.publish(bus.POSTURE_CHANGED, old=before, new=m.base, source="physical")
    return out


def current() -> str:
    return _read(lambda m: m.current())


def snapshot() -> dict:
    return _read(lambda m: m.snapshot())


def set_locked(locked: bool) -> None:
    get_machine().set_locked(bool(locked))


def source_from_tag(tag: str) -> str:
    """Kabuk etiketini (`cmd:user`, `_sit_on_ledge`...) makine kaynağına çevir."""
    t = str(tag or "").strip()
    if t.startswith("cmd:"):
        name = t[4:]
        if name in PRIORITY:
            return name
        return {"stand": "user", "grab": "physical"}.get(name, "auto")
    return "physical"  # kabuğun kendi fizik/kenar akışı
