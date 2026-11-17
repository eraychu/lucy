"""PostureMachine — Lucy'nin alt vücut duruşunun (BasePosture) TEK otoritesi.

Saf Python; Qt/ağ/disk bağımlılığı yok. Her poz isteği bir `source` ile gelir ve
öncelik + kurallara göre kabul/ret kararı verilir:

    user (4) > physical (3) > rule (2) > auto (1) > speech (0)

Temel kurallar:
  * Konuşma/jest (speech) BasePosture'u ASLA değiştirmez; yalnız UpperOverlay'i.
  * Kenarda otururken (ledge_sitting) yalnız kullanıcı ve fiziksel olay
    (tutulma, düşme) kalkışa yol açar. Kural/otomatik "sitting" kenarı düşürmez
    (zaten oturuyor), "standing/walking" reddedilir.
  * Poz kilidi (kullanıcı kuralı) varken otomatik istekler reddedilir.
  * Fiziksel akış (grabbed -> falling -> landing -> standing) her zaman geçer.

Faz 1 başlangıcı: gölge mod. Makine karar vermez; `core/posture/shadow.py`
gerçek frontend geçişlerini makinenin kararıyla karşılaştırıp sapmaları loglar.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

BASE_POSTURES = (
    "standing", "walking", "sitting", "ledge_sitting", "lying_side",
    "sleeping", "sulking", "grabbed", "falling", "landing",
)
OVERLAYS = ("idle", "listening", "thinking", "speaking", "acting", "gesturing", "headpat")

PRIORITY = {"speech": 0, "auto": 1, "rule": 2, "physical": 3, "user": 4}

SEATED = frozenset({"sitting", "ledge_sitting", "lying_side", "sleeping", "sulking"})
PHYSICAL_FLOW = frozenset({"grabbed", "falling", "landing"})


@dataclass(frozen=True)
class Decision:
    accepted: bool
    old: str
    new: str            # kabul edildiyse hedef, reddedildiyse mevcut duruş
    requested: str
    source: str
    reason: str


@dataclass
class PostureMachine:
    base: str = "standing"
    overlay: str = "idle"
    locked: bool = False
    history: list = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    # ---- karar (yan etkisiz) ----
    def decide(self, pose: str, source: str, reason: str = "") -> Decision:
        req = str(pose or "").strip().lower()
        src = source if source in PRIORITY else "auto"
        cur = self.base

        def out(ok: bool, why: str) -> Decision:
            return Decision(ok, cur, req if ok else cur, req, src, why)

        if req not in BASE_POSTURES:
            return out(False, f"geçersiz poz {req!r}")
        if src == "speech":
            return out(False, "konuşma/jest alt vücudu değiştiremez")
        if req == cur:
            return out(True, "zaten bu duruşta")

        # Fiziksel akış her şeyi ezer (tutulma, düşme, iniş).
        if src == "physical":
            return out(True, "fiziksel olay")
        if cur in PHYSICAL_FLOW and src != "user":
            # Havada/tutulurken yalnız fiziksel akış ilerletebilir.
            return out(False, f"{cur} sürerken {src} isteği bekletilmez")

        if cur == "ledge_sitting":
            if src == "user":
                return out(True, "kullanıcı kenardan kaldırdı")
            if req == "sitting":
                return out(False, "kenarda zaten oturuyor (sitting ≠ kenardan in)")
            return out(False, f"kenarda otururken {src} {req} reddedildi")

        if self.locked and src == "auto":
            return out(False, "poz kilitli (kullanıcı kuralı)")

        if cur in SEATED and src == "auto" and req in ("standing", "walking"):
            return out(False, f"otururken otomatik {req} reddedildi")

        return out(True, f"{src} isteği kabul")

    # ---- uygulama ----
    def request(self, pose: str, source: str, reason: str = "") -> Decision:
        with self._lock:
            d = self.decide(pose, source, reason)
            if d.accepted:
                self.base = d.new
            self._remember(d, reason)
            return d

    def force(self, pose: str, note: str = "") -> None:
        """Gölge modda makineyi gerçek duruma hizalar (karar vermeden)."""
        with self._lock:
            if pose in BASE_POSTURES:
                self.base = pose

    def set_overlay(self, overlay: str) -> str:
        with self._lock:
            ov = str(overlay or "idle").lower()
            self.overlay = ov if ov in OVERLAYS else "idle"
            return self.overlay

    def set_locked(self, locked: bool) -> None:
        with self._lock:
            self.locked = bool(locked)

    def snapshot(self) -> dict:
        with self._lock:
            return {"base": self.base, "overlay": self.overlay, "locked": self.locked}

    def _remember(self, d: Decision, reason: str) -> None:
        self.history.append({"ts": time.time(), "source": d.source, "old": d.old,
                             "requested": d.requested, "accepted": d.accepted,
                             "why": d.reason, "reason": str(reason or "")[:120]})
        if len(self.history) > 100:
            del self.history[:-100]


_MACHINE: PostureMachine | None = None
_GLOBAL_LOCK = threading.Lock()


def get_machine() -> PostureMachine:
    global _MACHINE
    with _GLOBAL_LOCK:
        if _MACHINE is None:
            _MACHINE = PostureMachine()
        return _MACHINE


def reset_machine() -> PostureMachine:
    """Testler için temiz makine."""
    global _MACHINE
    with _GLOBAL_LOCK:
        _MACHINE = PostureMachine()
        return _MACHINE
