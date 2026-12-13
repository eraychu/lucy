"""PostureMachine — Lucy'nin alt vücut duruşunun (BasePosture) TEK otoritesi.

Saf Python; Qt/ağ/disk bağımlılığı yok. Her poz isteği bir `source` ile gelir ve
öncelik + kurallara göre kabul/ret kararı verilir:

    user (5) > physical (4) > rule (3) > self (2) > auto (1) > speech (0)

`self` = Lucy's own decision (an explicit choice of hers: her reply tag, her life-loop `git`, a request she accepted;
never automatic code, which asks as `auto` and cannot leave a seat). `entered_source` remembers which source put her into
the current posture, as a fact (the decision's reason names it); it no longer bars her: a state she is in is hers to
leave whoever put her there (ADR-072; E1 relaxed 2026-12-12 - Eray's words reach her as a hold she decides on, not as a
seat she is locked in), and she changes between sitting and lying as Eray can (sleeping / sulking are left by standing); only the pose lock (C5 K3) and the
physical flow still refuse. Sulking/sleeping are held poses like any other (a pose
with no exit is a latched state, 2026-11-29). A seat-to-seat change keeps the stronger owner, and a physical re-assert
never claims a seat (the owner stays a recorded fact).

Temel kurallar:
  * Konuşma/jest (speech) BasePosture'u ASLA değiştirmez; yalnız UpperOverlay'i.
  * Kenarda otururken (ledge_sitting) yalnız kullanıcı ve fiziksel olay
    (tutulma, düşme) kalkışa yol açar. Kural/otomatik "sitting" kenarı düşürmez
    (zaten oturuyor), "standing/walking" reddedilir.
  * Poz kilidi (kullanıcı kuralı) varken otomatik istekler reddedilir.
  * Fiziksel akış (grabbed -> falling -> landing -> standing) her zaman geçer;
    `landing` LANDING_SEC sonra kendiliğinden `standing` olur.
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

# Only membership and order are used (no stored numbers); renumbering is safe.
PRIORITY = {"speech": 0, "auto": 1, "self": 2, "rule": 3, "physical": 4, "user": 5}

SEATED = frozenset({"sitting", "ledge_sitting", "lying_side", "sleeping", "sulking"})

# Aslında DURUŞ değiştiren aksiyonlar: klip olarak değil, duruş isteği olarak işlenir.
POSTURE_ACTIONS = {
    "sit": "sitting", "stand_to_sit": "sitting", "sit_to_stand": "standing",
    "lie_down": "lying_side", "sulk": "sulking", "stand": "standing",
}
PHYSICAL_FLOW = frozenset({"grabbed", "falling", "landing"})
# Seats Lucy may leave by her own explicit decision, whichever source put her there (E1 relaxed, ADR-072). A held pose
# with no exit is a latched state (sulking ran 73 min, 2026-11-29): every held pose is hers to leave.
SELF_LEAVABLE = frozenset({"sitting", "lying_side", "ledge_sitting", "sulking", "sleeping"})
LANDING_SEC = 0.9


@dataclass(frozen=True)
class Decision:
    accepted: bool
    old: str
    new: str            # kabul edildiyse hedef, reddedildiyse mevcut duruş
    requested: str
    source: str
    reason: str

    @property
    def changed(self) -> bool:
        return self.accepted and self.new != self.old


@dataclass
class PostureMachine:
    base: str = "standing"
    overlay: str = "idle"
    locked: bool = False
    entered_source: str = "auto"   # source that put her into `base` (boot: auto)
    entered_at: float = field(default_factory=time.monotonic)
    history: list = field(default_factory=list)
    clock: object = field(default=time.monotonic, repr=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    # ---- karar (yan etkisiz) ----
    def decide(self, pose: str, source: str, reason: str = "") -> Decision:
        with self._lock:
            self._settle()
            return self._decide(str(pose or "").strip().lower(),
                                source if source in PRIORITY else "auto")

    def _decide(self, req: str, src: str) -> Decision:
        cur = self.base

        def out(ok: bool, why: str) -> Decision:
            return Decision(ok, cur, req if ok else cur, req, src, why)

        if req not in BASE_POSTURES:
            return out(False, f"geçersiz poz {req!r}")
        if src == "speech":
            return out(False, "konuşma/jest alt vücudu değiştiremez")
        if req == cur:
            return out(True, "zaten bu duruşta")
        if src == "physical":
            return out(True, "fiziksel olay")
        if cur in PHYSICAL_FLOW and src != "user":
            return out(False, f"{cur} sürerken {src} isteği uygulanmaz")
        if src == "self":
            return self._decide_self(cur, req, out)
        if cur == "ledge_sitting":
            if req == "sitting":
                return out(False, "kenarda zaten oturuyor")
            if src == "user":
                return out(True, "kullanıcı kenardan kaldırdı")
            return out(False, f"kenarda otururken {src} {req} reddedildi")
        if self.locked and src == "auto":
            return out(False, "poz kilitli (kullanıcı kuralı)")
        if cur in SEATED and src == "auto" and req in ("standing", "walking"):
            return out(False, f"otururken otomatik {req} reddedildi")
        return out(True, f"{src} isteği kabul")

    def _decide_self(self, cur: str, req: str, out) -> Decision:
        """Lucy's own posture choice (C5 K3). Only reached for a real change outside the physical flow."""
        if self.locked:
            return out(False, "poz kilitli (Eray'ın kuralı)")
        if req not in ("standing", "walking", "sitting", "ledge_sitting", "lying_side"):
            return out(False, f"kendiliğinden {req} yok")
        if cur in ("standing", "walking"):
            return out(True, "kendi kararı")   # ledge_sitting: the shell checks the geometry
        if cur in SELF_LEAVABLE and req in ("standing", "walking"):
            # Her own explicit decision leaves a seat of any source; the reason records whose seat it was.
            return out(True, f"kendi kalkıyor ({self.entered_source} oturuşu)")
        if cur in ("sitting", "lying_side", "ledge_sitting") and req in ("sitting", "lying_side"):
            # A seat-to-seat change is hers as it is Eray's (the shell draws the same direct pose switch for both; a
            # ledge seat is left first by the shell). Nothing in the body bars it: no refusal stricter than physics.
            # The mood's held poses (sleeping / sulking) are left by standing only, as before.
            if cur == "ledge_sitting" and req == "sitting":
                return out(False, "kenarda zaten oturuyor")   # the same fact the user path gives
            return out(True, f"kendi kararı ({cur} -> {req}, {self.entered_source} oturuşu)")
        return out(False, f"{cur} iken kendiliğinden {req} yok")

    def _claims_seat(self, d: Decision) -> bool:
        """A stronger source re-asserting the posture she is already in takes ownership of it
        (Eray says 'otur' while she sits by herself, also on a ledge: the seat becomes his)."""
        # Physical events never take ownership: a re-assert of the same seat must not unlock a self stand (E1).
        if d.source in ("speech", "physical") or PRIORITY.get(d.source, 0) <= PRIORITY.get(self.entered_source, 0):
            return False
        if d.accepted:
            return d.new == d.old
        return d.old == "ledge_sitting" and d.requested == "sitting"

    # ---- uygulama ----
    def request(self, pose: str, source: str, reason: str = "") -> Decision:
        with self._lock:
            self._settle()
            d = self._decide(str(pose or "").strip().lower(),
                             source if source in PRIORITY else "auto")
            if d.changed:
                owner = d.source
                if d.old in SEATED and d.new in SEATED and                         PRIORITY.get(self.entered_source, 0) > PRIORITY.get(owner, 0):
                    owner = self.entered_source   # E1: a seat-to-seat change keeps the stronger owner (no laundering)
                self.base = d.new
                self.entered_source = owner
                self.entered_at = self.clock()
            elif self._claims_seat(d):
                self.entered_source = d.source
            self._remember(d, reason)
            return d

    def set_overlay(self, overlay: str) -> str:
        with self._lock:
            ov = str(overlay or "idle").lower()
            self.overlay = ov if ov in OVERLAYS else "idle"
            return self.overlay

    def set_locked(self, locked: bool) -> None:
        with self._lock:
            self.locked = bool(locked)

    def current(self) -> str:
        with self._lock:
            self._settle()
            return self.base

    def snapshot(self) -> dict:
        with self._lock:
            self._settle()
            return {"base": self.base, "overlay": self.overlay, "locked": self.locked,
                    "seated": self.base in SEATED, "entered_source": self.entered_source}

    def recent(self, n: int = 15) -> list:
        with self._lock:
            return list(self.history[-max(1, int(n)):])

    def _settle(self) -> None:
        if self.base == "landing" and self.clock() - self.entered_at >= LANDING_SEC:
            self.base = "standing"
            self.entered_source = "physical"
            self.entered_at = self.clock()

    def _remember(self, d: Decision, reason: str) -> None:
        if d.accepted and not d.changed:
            return  # no-op istekleri geçmişi doldurmasın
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
