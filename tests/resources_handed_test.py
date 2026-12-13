"""`ResourceCoordinator.hold(..., handed=True)` (play session, PLAY_LOOP_DESIGN step 3).

Covered: `handed` skips only the "Eray is in a game / fullscreen / typing" gate (activity and lull); a non-handed P1 is
still refused by the same gate; P0 still preempts a handed lease (idle: revoked at once, in flight: abort then take);
tiers and FIFO are unchanged for a handed waiter; path-only work and the K17 recheck behave as before.

No network, no real input. Activity, idle time and clocks are fakes.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.task_engine import resources as R  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []
HAND = R.Need(hand=True)


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append(("OK   " if ok else "FAIL ") + name + ("" if ok else f" -- {detail}"))
    if not ok:
        FAILS.append(name)


def make(activity=("oyun", False), idle: float = 99.0, **kw) -> R.ResourceCoordinator:
    """A coordinator with the REAL gate function over a fake activity / idle reading."""
    state = {"act": activity, "idle": idle}

    def gate():
        return R.eray_gate(away=lambda: False, activity=lambda: state["act"], idle=lambda: state["idle"])

    base = dict(effect_of=lambda n, a: "gui", targets=lambda n, a, e: (frozenset(), frozenset()),
                canon=lambda p: str(p).lower(), gate=gate, on_holder_change=lambda: None, tick=0.01)
    base.update(kw)
    rc = R.ResourceCoordinator(**base)
    rc._state = state   # tests flip the fake reading
    return rc


def run_thread(fn) -> threading.Thread:
    t = threading.Thread(target=fn, daemon=True)
    t.start()
    return t


def test_game_gate() -> None:
    rc = make(("oyun", False))
    with rc.hold("A", R.P1, HAND) as g:
        check("non-handed P1 refused while Eray is in a game", not g.ok and g.wait == "etkinlik", str(g))
    check("refused hold leaves no lease", rc.snapshot()["hand"] is None, str(rc.snapshot()))
    with rc.hold("play", R.P1, HAND, handed=True) as g:
        check("handed P1 passes while Eray is in a game", g.ok and g.wait == "", str(g))
    rc.drop("play")
    rc = make(("izliyor", True))
    with rc.hold("A", R.P1, HAND) as g:
        check("non-handed refused on fullscreen", not g.ok and g.wait == "etkinlik", str(g))
    with rc.hold("play", R.P1, HAND, handed=True) as g:
        check("handed passes on fullscreen", g.ok, str(g))
    rc.drop("play")
    rc = make(("görüşme", False))
    with rc.hold("play", R.P1, HAND, handed=True) as g:
        check("handed passes in a call too (only the gate is skipped)", g.ok, str(g))


def test_lull() -> None:
    rc = make(("", False), idle=0.0)   # Eray typing right now
    t0 = time.monotonic()
    with rc.hold("play", R.P1, HAND, handed=True) as g:
        check("handed does not wait for a typing lull", g.ok and time.monotonic() - t0 < 0.5, str(g))
    rc.drop("play")
    got = []

    def waiter_thread() -> None:
        with rc.hold("B", R.P2, HAND, cancel_event=cancel) as g:
            got.append(g.ok)

    cancel = threading.Event()
    t = run_thread(waiter_thread)
    time.sleep(0.15)
    check("non-handed still waits for the typing lull", not got)
    cancel.set()
    t.join(2)
    check("non-handed wait ends on cancel", got == [False], str(got))


def test_tiers_and_p0() -> None:
    rc = make(("oyun", False))
    with rc.hold("play", R.P1, HAND, handed=True):
        pass
    check("sticky lease kept after a handed step", rc.snapshot()["hand"] == {"mid": "play", "tier": R.P1,
          "inflight": False}, str(rc.snapshot()))
    with rc.hold(R.TUR, R.P0, HAND) as g:
        check("P0 revokes the idle handed lease at once", g.ok)
    with rc.hold("play", R.P1, HAND, handed=True) as g:
        check("handed holder told to look again after revoke", g.ok and g.note == R.YENIDEN_BAK, g.note)
    rc.drop("play")

    # lower tier waits for a handed P1 sticky lease (tiers unchanged)
    rc = make(("", False))
    with rc.hold("play", R.P1, HAND, handed=True):
        pass
    got = []
    t = run_thread(lambda: got.append(rc.hold("B", R.P3, HAND).__enter__().ok))
    time.sleep(0.1)
    check("lower tier waits behind a handed P1 lease", not got)
    rc.drop("play")
    t.join(2)
    check("lower tier gets HAND after the handed holder drops", got == [True], str(got))

    # P0 aborts an in-flight handed step, then gives up honestly if it is stuck
    rc = make(("oyun", False), p0_wait=0.1)
    started = threading.Event()
    seen = []

    def play() -> None:
        with rc.hold("play", R.P1, HAND, handed=True) as g:
            started.set()
            seen.append(g.abort.wait(3))

    tp = run_thread(play)
    started.wait(2)
    with rc.hold(R.TUR, R.P0, HAND) as g:
        check("P0 gets HAND after aborting the in-flight handed step", g.ok, g.note)
    tp.join(2)
    check("handed holder saw the abort", seen == [True], str(seen))

    rc = make(("oyun", False), p0_wait=0.05)
    started = threading.Event()
    done = threading.Event()

    def stuck() -> None:
        with rc.hold("play", R.P1, HAND, handed=True):
            started.set()
            done.wait(3)

    ts = run_thread(stuck)
    started.wait(2)
    with rc.hold(R.TUR, R.P0, HAND) as g:
        check("P0 gives up honestly on a stuck handed step", not g.ok and g.wait == "mesgul", str(g))
    done.set()
    ts.join(2)


def test_other_checks_unchanged() -> None:
    rc = make(("oyun", False))
    with rc.hold("play", R.P1, HAND, handed=True, k17=lambda: "K17 refuses") as g:
        check("K17 recheck still applies to a handed hold", not g.ok and g.wait == "k17", str(g))
    check("K17 refusal gives HAND back", rc.snapshot()["hand"] is None, str(rc.snapshot()))
    cancel = threading.Event()
    cancel.set()
    with rc.hold("play", R.P1, HAND, cancel_event=cancel, handed=True) as g:
        check("cancel still wins for a handed hold", not g.ok and g.wait == "iptal", str(g))
    # nested request of the same holder never waits (unchanged)
    with rc.hold("play", R.P1, HAND, handed=True) as g1:
        with rc.hold("play", R.P1, HAND, handed=True) as g2:
            check("same holder nests", g1.ok and g2.ok)
    rc.drop("play")
    # path-only work with handed is a no-op flag
    with rc.hold("play", R.P1, R.Need(writes=frozenset({"c:/f"})), handed=True) as g:
        check("path-only need with handed works", g.ok)


def main() -> int:
    for fn in (test_game_gate, test_lull, test_tiers_and_p0, test_other_checks_unchanged):
        try:
            fn()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, IndexError, RuntimeError,
                AssertionError) as exc:
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} crashed", False, f"{type(exc).__name__}: {exc}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
