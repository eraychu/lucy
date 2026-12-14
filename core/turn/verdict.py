"""One turn, one verdict of the understanding (lean slice 4, `.superpowers/sdd/2026-12-14-lean-context/DESIGN.md` §5).

Before: the understanding box was awaited separately by the lane gate (`core/turn/lane.LaneGate`, 3 s), the dialog loop's
`_gate` (3 s more), the end-of-stream `settle`, `chat_escape.verdict`, `not_for_her(wait=...)` and her hold check
(8 s each, every wait starting from "now"), and `turn_decision["late"]` / `LaneGate._late` were two flags of the same
fact. A hung understanding therefore stacked waits (up to ~30 s), and each reader could decide the same question
differently (lessons #1 / #5 in `docs/LESSONS.md`: one authority per fact).

Now (under `prompt.lean`; the box carries no verdict otherwise and every reader keeps its old wait):
- ONE clock: both horizons are anchored at the turn's start (`_start_understanding`), so a wait that comes later waits only
  for what is left of the horizon, never for a fresh timer. `speak_deadline` = how long the first sentence holds for the
  verdict; `settle_deadline` = how long the end of the turn / her hand / hold checks may still wait for it.
- ONE decided kind: `kind()` is `decide_turn(anlam)` read once (it has side effects, e.g. the sleep reason).
- ONE late flag: `late` = the speak horizon passed (or the first decision was forced) with no understanding; the chat line
  then went on provisionally. The lane gate, the loop's `_gate`, `_late_verdict` and `_late_unclear` all read it.

Also here: the structural rule for a LATE (or any) verdict that wants the tool lane while she is already answering inline:
`needs_hands`. The verdict only moves a turn that is already answering (a sentence handed to the speaker, or a look-up
running) when the request needs a hand the chat lane cannot offer inline (an action with an effect). A recall question is
hers: she looks it up in the stream (`core/turn/pull`) and answers; throwing that answer away and redoing it in the tool
lane was the bug of the slice-2 live smoke.

Code here senses and keeps one fact; what she does with it is hers (ADR-073).
"""
from __future__ import annotations

import threading
import time


class TurnVerdict:
    """The turn's single reading of the understanding box (`{"ev": Event, "anlam": Anlam|None, ...}`)."""

    def __init__(self, box: dict, t0: float | None = None, speak_wait: float | None = None,
                 settle_wait: float | None = None):
        from core.turn import lane   # the two horizons are the lane gate's own constants (one place to tune)

        speak_wait = lane.SPEAK_WAIT_SEC if speak_wait is None else speak_wait
        settle_wait = lane.SETTLE_WAIT_SEC if settle_wait is None else settle_wait
        self._box = box
        self.t0 = time.monotonic() if t0 is None else float(t0)
        self.speak_deadline = self.t0 + float(speak_wait)
        self.settle_deadline = self.t0 + max(float(settle_wait), float(speak_wait))
        self._lock = threading.Lock()
        self._kind: str | None = None
        self._late = False

    # ------------------------------------------------------------------ the fact
    @property
    def arrived(self) -> bool:
        return self._box["ev"].is_set()

    @property
    def anlam(self):
        """The understanding, or None (not arrived yet, or it failed)."""
        return self._box.get("anlam") if self.arrived else None

    @property
    def late(self) -> bool:
        """The first decision was made without the understanding (chat went on provisionally)."""
        return self._late

    def note_late(self) -> None:
        """The speak horizon passed with no understanding (the lane gate says so when it lets the chat line start)."""
        self._late = True

    def kind(self) -> str | None:
        """`decide_turn(anlam)`, decided ONCE. None while the understanding has not arrived (a failed understanding is
        `decide_turn(None)` = "cevap": the brain understands)."""
        if self._kind is not None:
            return self._kind
        if not self.arrived:
            return None
        from core.understanding.turn import decide_turn

        with self._lock:
            if self._kind is None:
                self._kind = decide_turn(self._box.get("anlam"))
        return self._kind

    # ------------------------------------------------------------------ the waiting
    def _wait_until(self, deadline: float, cap: float | None) -> bool:
        ev = self._box["ev"]
        if ev.is_set():
            return True
        left = max(0.0, deadline - time.monotonic())
        if cap is not None:
            left = min(left, max(0.0, float(cap)))
        if left > 0:
            ev.wait(left)
        return ev.is_set()

    def wait_speak(self, cap: float | None = None) -> bool:
        """Wait for the understanding until the speak deadline (never longer; `cap`: and at most this many seconds, 0 =
        look only). True = it has arrived."""
        return self._wait_until(self.speak_deadline, cap)

    def wait_settle(self, cap: float | None = None) -> bool:
        """The end-of-turn wait (lane settle, hand verdict, addressee / hold checks): until the settle deadline, which is
        counted from the turn's start, so the second and third such wait find it already spent."""
        return self._wait_until(self.settle_deadline, cap)

    def decide(self, cap: float | None = None) -> str:
        """The spoken turn's first decision (the loop's `_gate`): wait up to the speak deadline (and `cap`), then the
        decided kind; no understanding in time -> provisional "cevap" and `late` (a later arrival may still say "unclear" or
        "sleep": `_late_unclear` / `_late_verdict`)."""
        if self.wait_speak(cap):
            return self.kind() or "cevap"
        self._late = True
        return "cevap"


def of(box) -> TurnVerdict | None:
    """The verdict a lean turn's box carries, or None (switch off: every reader keeps its own wait)."""
    return box.get("verdict") if isinstance(box, dict) else None


def wait_settle(box, seconds: float | None = None) -> bool:
    """`box["ev"].wait(...)` for the end-of-turn readers (`chat_escape`): with a verdict, bounded by the turn's one
    settle deadline; without one, the old wait of `seconds` (None = `lane.SETTLE_WAIT_SEC`). True = arrived."""
    v = of(box)
    if v is not None:
        return v.wait_settle(seconds)
    if not box["ev"].is_set():
        if seconds is None:
            from core.turn import lane

            seconds = lane.SETTLE_WAIT_SEC
        box["ev"].wait(max(0.0, float(seconds)))
    return box["ev"].is_set()


# ---------------------------------------------------------------------- does the verdict need real hands?
def pull_served(family: str) -> bool:
    """Is this capability family one whose reading hands the chat lane already carries inline (`core/turn/pull.PULL`)?
    From the registries, no word: any of the family's tools is a pull hand. Unknown family: False (fail closed)."""
    try:
        from core.arac import kayit
        from core.turn import pull
        from core.understanding.capabilities import CATALOG

        fam = CATALOG.get(family)
        if fam is None or fam.araclar is None:   # None = every tool: no inline-only family
            return False
        tools = set(fam.araclar) | set(kayit.aile_araclari(family))
        return bool(tools & set(pull.PULL))
    except Exception:  # noqa: BLE001 - unreadable registry: the turn is escalated as before
        from core.jarvis_log import swallowed

        swallowed()
        return False


def needs_hands(plan, answering: bool) -> bool:
    """May a verdict whose lane is not chat take over a turn that started in the chat lane?
    - a plan of an open job (`continuing`), or any family whose hands are not inline pulls: True (an action with an effect,
      the tool lane's task engine, the ledger);
    - a plan whose families are ALL served by inline look-ups (memory recall): True only while nothing is in flight, so
      the escalation costs nothing; once she has spoken a sentence or a look-up is running (`answering`), the turn stays hers
      (she has `need_hands` if the request really is a write)."""
    if plan is None or getattr(plan, "continuing", False):
        return True
    families = tuple(getattr(plan, "families", ()) or ())
    if not families or not all(pull_served(f) for f in families):
        return True
    return not answering
