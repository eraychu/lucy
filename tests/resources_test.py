"""Step 5 MM1 - resource coordinator (`core/task_engine/resources.py`).

Covered: need() facts (HAND classes, clipboard tool, detached launch, canon paths, workspace unlocked, fail-closed "*"
without `redline.hedefler`); HAND mutual exclusion under 8 threads; sticky lease kept / revoked by P0 with the
"yeniden bak" note and holder-change hook; P0 capped wait aborts the in-flight lease, then gives up honestly; idle
watchdog; path read/write semantics, ancestor conflicts, "*" exclusive, all-or-nothing, waits run inside the caller's
waiter with nothing held; nested request never waits; cancel; K17 re-check after acquire; Eray-first gate (game/call/
fullscreen refuse, typing lull waits, P0 skips); own-input ledger separates Eray's ticks from Lucy's; InputGuard
chunk re-check; abort_hand; source audits (no behaviour caps; input-injection sites ratchet).

No network, no real input. Clocks and OS readings are fakes.
"""
from __future__ import annotations

import re
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.task_engine import resources as R  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append(("OK   " if ok else "FAIL ") + name + ("" if ok else f" -- {detail}"))
    if not ok:
        FAILS.append(name)


EFF = {"click": "gui", "open_url": "gezinme", "write_file": "yerel_yazma", "read_file": "okuma",
       "run": "komut", "proje_calistir": "komut", "type_into_ui_element": "gui"}


def fake_targets(name, args, eff):
    return frozenset(args.get("r", ())), frozenset(args.get("w", ()))


def make(**kw) -> R.ResourceCoordinator:
    base = dict(effect_of=lambda n, a: EFF.get(n), targets=fake_targets, canon=lambda p: str(p).lower(),
                gate=lambda: ("", ""), on_holder_change=lambda: None, tick=0.01)
    base.update(kw)
    return R.ResourceCoordinator(**base)


HAND = R.Need(hand=True)


_KEEP: list = []


def enter(rc, mid, tier, n, *args, **kw) -> R.Grant:
    """Enter a hold and keep the context manager alive (a dropped generator would release it)."""
    cm = rc.hold(mid, tier, n, *args, **kw)
    _KEEP.append(cm)
    return cm.__enter__()


def run_thread(fn) -> threading.Thread:
    t = threading.Thread(target=fn, daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------- need()
def test_need() -> None:
    rc = make()
    check("gui -> HAND", rc.need("click", {}).hand)
    check("gezinme -> HAND", rc.need("open_url", {}).hand)
    check("clipboard paste tool -> HAND", rc.need("type_into_ui_element", {}).hand)
    check("detached launch -> HAND", rc.need("proje_calistir", {"detached": True}).hand)
    check("non-detached launch -> no HAND", not rc.need("proje_calistir", {}).hand)
    n = rc.need("write_file", {"w": ["C:/A/x.txt"], "r": ["C:/A/x.txt", "C:/B/y"]})
    check("canon + write wins over read", n.writes == {"c:/a/x.txt"} and n.reads == {"c:/b/y"}, str(n))
    n = rc.need("write_file", {"w": ["C:/WS/m1/out.txt", "C:/other/z"]}, workspace="C:/WS/m1")
    check("own workspace path unlocked", n.writes == {"c:/other/z"}, str(n))
    check("read tool no HAND, no locks", rc.need("read_file", {}).empty)
    with patch("core.redline.hedefler", None, create=True):
        r, w = R._default_targets("run", {"command": "x"}, "komut")
        r2, w2 = R._default_targets("read_file", {}, "okuma")
    check("no hedefler: mutating tool locks '*'", w == {R.TUM} and not r, str((r, w)))
    check("no hedefler: read tool locks nothing", not r2 and not w2)


# ---------------------------------------------------------------- HAND
def test_hand_mutex_8_threads() -> None:
    rc = make()
    inside = [0]
    peak = [0]
    lock = threading.Lock()
    errors = []

    def worker(i: int) -> None:
        mid = f"m{i}"
        for _ in range(15):
            with rc.hold(mid, R.P2 if i % 2 else R.P3, HAND) as g:
                if not g.ok:
                    errors.append(g.note)
                    continue
                with lock:
                    inside[0] += 1
                    peak[0] = max(peak[0], inside[0])
                time.sleep(0.001)
                with lock:
                    inside[0] -= 1
            rc.drop(mid)

    ts = [run_thread(lambda i=i: worker(i)) for i in range(8)]
    for t in ts:
        t.join(20)
    check("8 threads: never two inside HAND", peak[0] == 1, f"peak={peak[0]}")
    check("8 threads: all finished, none refused", not any(t.is_alive() for t in ts) and not errors, str(errors[:3]))
    check("8 threads: nothing left held", rc.snapshot()["hand"] is None and not rc.snapshot()["waiting"],
          str(rc.snapshot()))


def test_sticky_and_p0_revoke() -> None:
    changes = []
    rc = make(on_holder_change=lambda: changes.append(1))
    with rc.hold("A", R.P2, HAND) as g:
        check("A gets HAND", g.ok and g.note == "")
    snap = rc.snapshot()["hand"]
    check("sticky lease kept after A's action", snap == {"mid": "A", "tier": R.P2, "inflight": False}, str(snap))
    with rc.hold("A", R.P2, HAND) as g:
        check("A's own next call reuses lease, no note", g.ok and g.note == "", g.note)
    with rc.hold(R.TUR, R.P0, HAND) as g:
        check("P0 revokes idle sticky lease at once", g.ok)
    check("holder change hook called", len(changes) == 1, str(changes))
    check("live turn keeps no sticky lease", rc.snapshot()["hand"] is None, str(rc.snapshot()))
    with rc.hold("A", R.P2, HAND) as g:
        check("revoked holder told to look again", g.ok and g.note == R.YENIDEN_BAK, g.note)
    rc.drop("A")
    check("drop frees the idle lease", rc.snapshot()["hand"] is None)


def test_lower_tier_waits_for_sticky() -> None:
    rc = make()
    with rc.hold("A", R.P1, HAND):
        pass
    got = []
    t = run_thread(lambda: got.append(enter(rc, "B", R.P3, HAND).ok))
    time.sleep(0.1)
    check("lower tier waits while higher tier holds sticky lease", not got)
    rc.drop("A")
    t.join(2)
    check("lower tier gets HAND after drop", got == [True], str(got))


def test_same_tier_no_renewal() -> None:
    rc = make()
    release = threading.Event()
    order = []

    def a() -> None:
        with rc.hold("A", R.P2, HAND):
            release.wait(2)

    ta = run_thread(a)
    time.sleep(0.05)
    tb = run_thread(lambda: (enter(rc, "B", R.P2, HAND), order.append("B")))
    time.sleep(0.05)
    release.set()
    ta.join(2)
    tb.join(2)
    check("same-tier waiter: lease not renewed, B gets HAND", order == ["B"]
          and rc.snapshot()["hand"]["mid"] == "B", str(rc.snapshot()))


def test_p0_cap_aborts_inflight() -> None:
    rc = make(p0_wait=0.1)
    started = threading.Event()
    seen = []

    def a() -> None:
        with rc.hold("A", R.P3, HAND) as g:
            started.set()
            seen.append(g.abort.wait(3))   # executor checks abort at a chunk boundary

    ta = run_thread(a)
    started.wait(2)
    t0 = time.monotonic()
    with rc.hold(R.TUR, R.P0, HAND) as g:
        took = time.monotonic() - t0
        check("P0 gets HAND after aborting in-flight action", g.ok, g.note)
    ta.join(2)
    check("holder saw abort", seen == [True], str(seen))
    check("P0 waited about the cap, not longer", 0.08 <= took < 1.0, f"{took:.2f}")
    with rc.hold("A", R.P3, HAND) as g:
        check("abort cleared for the next lease of the same holder", g.ok and not g.abort.is_set())


def test_p0_gives_up_honestly() -> None:
    rc = make(p0_wait=0.05)
    started = threading.Event()
    done = threading.Event()

    def a() -> None:
        with rc.hold("A", R.P3, HAND):
            started.set()
            done.wait(3)   # ignores abort (stuck executor)

    ta = run_thread(a)
    started.wait(2)
    with rc.hold(R.TUR, R.P0, HAND) as g:
        check("P0 gives up with honest note", not g.ok and g.wait == "mesgul" and g.note == R.MESGUL, str(g))
    done.set()
    ta.join(2)


def test_watchdog() -> None:
    now = [100.0]
    rc = make(clock=lambda: now[0], sticky_idle=20.0)
    with rc.hold("A", R.P2, HAND):
        pass
    now[0] += 10
    check("sticky kept before watchdog", rc.snapshot()["hand"] is not None)
    now[0] += 11
    check("watchdog frees idle lease", rc.snapshot()["hand"] is None)


def test_abort_hand() -> None:
    rc = make()
    with rc.hold("A", R.P2, HAND) as g:
        rc.abort_hand()
        check("kill switch aborts in-flight lease", g.abort.is_set())
    rc.abort_hand()
    check("kill switch frees idle lease", rc.snapshot()["hand"] is None)


# ---------------------------------------------------------------- paths
def need(r=(), w=(), hand=False) -> R.Need:
    return R.Need(hand=hand, reads=frozenset(r), writes=frozenset(w))


def blocks(rc, holder_need, mid2, need2, *, timeout=0.15) -> bool:
    """True if mid2 cannot take need2 while A holds holder_need."""
    got = []
    with rc.hold("A", R.P2, holder_need) as g:
        assert g.ok
        t = run_thread(lambda: got.append(enter(rc, mid2, R.P2, need2).ok))
        t.join(timeout)
        blocked = not got
    t.join(2)
    return blocked


def test_path_semantics() -> None:
    rc = make()
    check("two readers share", not blocks(rc, need(r=["c:/a"]), "B", need(r=["c:/a"])))
    rc = make()
    check("reader blocks writer", blocks(rc, need(r=["c:/a"]), "B", need(w=["c:/a"])))
    rc = make()
    check("writer blocks reader", blocks(rc, need(w=["c:/a"]), "B", need(r=["c:/a"])))
    rc = make()
    check("dir writer blocks file reader", blocks(rc, need(w=["c:/a"]), "B", need(r=["c:/a/f.txt"])))
    rc = make()
    check("sibling prefix is not a conflict", not blocks(rc, need(w=["c:/a"]), "B", need(w=["c:/ab"])))
    rc = make()
    check("'*' blocks any path", blocks(rc, need(w=[R.TUM]), "B", need(r=["c:/zzz"])))
    rc = make()
    check("'*' waits for any reader", blocks(rc, need(r=["c:/q"]), "B", need(w=[R.TUM])))
    rc = make()
    with rc.hold("A", R.P2, need(w=["c:/a"])) as g1:
        with rc.hold("A", R.P2, need(r=["c:/a"])) as g2:
            check("same mission never conflicts with itself", g1.ok and g2.ok)
    check("reentrant holds fully released", not rc.snapshot()["writes"] and not rc.snapshot()["reads"],
          str(rc.snapshot()))


def test_all_or_nothing_and_waiter() -> None:
    rc = make()
    entered = []
    held_during_wait = []

    @contextmanager
    def waiter():
        entered.append(1)
        held_during_wait.append(dict(rc.snapshot()["writes"]))
        yield

    release = threading.Event()

    def a() -> None:
        with rc.hold("A", R.P2, need(w=["c:/p2"])):
            release.wait(2)

    ta = run_thread(a)
    time.sleep(0.05)
    got = []
    tb = run_thread(lambda: got.append(enter(rc, "B", R.P2, need(w=["c:/p1", "c:/p2"]), waiter=waiter).ok))
    time.sleep(0.1)
    snap = rc.snapshot()
    check("all-or-nothing: B holds no path while waiting", "c:/p1" not in snap["writes"], str(snap))
    check("wait ran inside caller's waiter", entered and "B" not in str(held_during_wait), str(held_during_wait))
    release.set()
    ta.join(2)
    tb.join(2)
    check("B gets both paths after A", got == [True] and set(rc.snapshot()["writes"]) == {"c:/p1", "c:/p2"},
          str(rc.snapshot()))


def test_nested_never_waits() -> None:
    rc = make()
    release = threading.Event()

    def b() -> None:
        with rc.hold("B", R.P2, need(w=["c:/x"])):
            release.wait(2)

    tb = run_thread(b)
    time.sleep(0.05)
    with rc.hold("A", R.P2, need(w=["c:/y"])):
        t0 = time.monotonic()
        with rc.hold("A", R.P2, need(w=["c:/x"])) as g:
            quick = time.monotonic() - t0 < 0.5
            check("nested conflicting request refused at once", not g.ok and g.wait == "mesgul" and quick, str(g))
    release.set()
    tb.join(2)


def test_cancel() -> None:
    rc = make()
    release = threading.Event()
    tb = run_thread(lambda: enter(rc, "B", R.P2, need(w=["c:/x"])) and release.wait(2))
    time.sleep(0.05)
    ev = threading.Event()
    threading.Timer(0.1, ev.set).start()
    with rc.hold("A", R.P2, need(w=["c:/x"]), ev) as g:
        check("cancel ends a wait", not g.ok and g.wait == "iptal", str(g))
    release.set()
    tb.join(1)


# ---------------------------------------------------------------- K17 + Eray-first gate
def test_k17_recheck() -> None:
    rc = make()
    with rc.hold("L", R.P3, HAND, k17=lambda: "YAPILMADI — bekliyor: K17") as g:
        check("K17 re-read after acquire refuses", not g.ok and g.wait == "k17" and "K17" in g.note, str(g))
    check("K17 refusal frees HAND", rc.snapshot()["hand"] is None, str(rc.snapshot()))


def test_post_take_raise_releases() -> None:
    """A raising k17 / holder-change callout after the take must not leak HAND or path holds (review fix)."""
    def boom():
        raise KeyError("k17 boom")

    rc = make()
    n = R.Need(hand=True, reads=frozenset({"c:/a"}), writes=frozenset({"c:/b"}))
    try:
        with rc.hold("m1", R.P2, n, k17=boom):
            pass
        check("raising k17 propagates", False)
    except KeyError:
        pass
    snap = rc.snapshot()
    check("raising k17 frees HAND", snap["hand"] is None, str(snap))
    check("raising k17 frees paths", not any(rc._rd.values()) and not any(rc._wr.values()), str(snap))
    with rc.hold("m2", R.P0, HAND) as g:
        check("HAND usable after raising k17", g.ok, str(g))

    def bad_change():
        raise ValueError("playwright-like error")

    rc2 = make(on_holder_change=bad_change)
    with rc2.hold("a", R.P2, HAND) as g:
        check("first holder ok", g.ok, str(g))
    rc2.drop("a")
    with rc2.hold("b", R.P2, HAND) as g:
        check("raising on_holder_change is swallowed", g.ok, str(g))
    check("HAND released after raising on_holder_change", rc2.snapshot()["hand"] is None
          or not rc2.snapshot()["hand"]["inflight"], str(rc2.snapshot()))


def test_gate() -> None:
    rc = make(gate=lambda: ("Eray oyunda", "etkinlik"))
    with rc.hold("A", R.P2, HAND) as g:
        check("game/call: background HAND refused, nothing taken", not g.ok and g.wait == "etkinlik"
              and rc.snapshot()["hand"] is None, str(g))
    with rc.hold(R.TUR, R.P0, HAND) as g:
        check("P0 (Eray's live request) skips the gate", g.ok)
    with rc.hold("A", R.P2, need(w=["c:/f"])) as g:
        check("path-only work not gated", g.ok)
    typing = [True]
    rc = make(gate=lambda: ("Eray yazıyor", "lull") if typing[0] else ("", ""))
    entered = []

    @contextmanager
    def waiter():
        entered.append(1)
        yield

    threading.Timer(0.1, lambda: typing.__setitem__(0, False)).start()
    t0 = time.monotonic()
    with rc.hold("A", R.P2, HAND, waiter=waiter) as g:
        check("typing: waits for a lull inside waiter, then acts", g.ok and entered
              and time.monotonic() - t0 >= 0.08, str(g))


def test_eray_gate_fn() -> None:
    G = R.eray_gate
    check("away -> ok", G(away=lambda: True, activity=lambda: ("oyun", True), idle=lambda: 0.0) == ("", ""))
    check("game -> etkinlik", G(away=lambda: False, activity=lambda: ("oyun", False), idle=lambda: 99)[1] == "etkinlik")
    check("call -> etkinlik", G(away=lambda: False, activity=lambda: ("görüşme", False), idle=lambda: 99)[1]
          == "etkinlik")
    check("fullscreen -> etkinlik", G(away=lambda: False, activity=lambda: ("izliyor", True), idle=lambda: 99)[1]
          == "etkinlik")
    check("typing -> lull", G(away=lambda: False, activity=lambda: ("odaklı_iş", False), idle=lambda: 0.2)[1] == "lull")
    check("pause -> ok", G(away=lambda: False, activity=lambda: ("odaklı_iş", False), idle=lambda: 5.0) == ("", ""))


# ---------------------------------------------------------------- own input vs Eray's input
def test_input_ledger() -> None:
    now = [100.0]
    last_input = [90.0]   # absolute fake time of the OS last-input tick
    led = R.InputLedger(input_age=lambda: now[0] - last_input[0], clock=lambda: now[0])
    check("Eray's tick recorded", abs(led.eray_idle() - 10.0) < 1e-6, str(led.eray_idle()))
    with led.own():
        now[0] = 100.5
        last_input[0] = 100.4   # Lucy's injected keystroke
    now[0] = 102.0
    check("Lucy's own keystroke not counted", abs(led.eray_last() - 90.0) < 1e-6, str(led.eray_last()))
    last_input[0] = 101.5       # outside Lucy's window -> Eray
    check("Eray's later tick counted", abs(led.eray_last() - 101.5) < 1e-6, str(led.eray_last()))
    t = [5.0]
    li = [1.0]
    fresh = R.InputLedger(input_age=lambda: t[0] - li[0], clock=lambda: t[0])
    with fresh.own():
        li[0], t[0] = 5.1, 5.2
        check("tick inside an open own window is Lucy's", fresh.eray_last() == 1.0, str(fresh.eray_last()))
    broken = R.InputLedger(input_age=lambda: (_ for _ in ()).throw(OSError("x")), clock=lambda: 1.0)
    check("OS read failure -> no Eray tick, no crash", broken.eray_idle() == float("inf"))


def test_input_guard() -> None:
    now = [100.0]
    last_input = [50.0]
    fg = [1]
    focus = ["edit1"]
    led = R.InputLedger(input_age=lambda: now[0] - last_input[0], clock=lambda: now[0])
    abort = threading.Event()
    g = R.InputGuard(led, abort=abort, foreground=lambda: fg[0], focused=lambda: focus[0], sense=None)
    for _ in range(3):
        check("chunk check clean", g.check() == "", g.check())
        with g.inject():
            now[0] += 0.05
            last_input[0] = now[0]
        now[0] += 0.3
    last_input[0] = now[0] - 0.01
    check("Eray input between chunks -> stop", "Eray" in g.check(), g.check())
    g = R.InputGuard(led, abort=abort, foreground=lambda: fg[0], focused=lambda: focus[0], sense=None)
    fg[0] = 2
    check("foreground changed -> stop", "pencere" in g.check(), g.check())
    fg[0] = 1
    g = R.InputGuard(led, abort=abort, foreground=lambda: fg[0], focused=lambda: focus[0], sense=None)
    focus[0] = "edit2"
    check("focus changed -> stop", "odak" in g.check(), g.check())
    g = R.InputGuard(led, abort=abort, foreground=lambda: fg[0], sense=None)
    abort.set()
    check("lease abort -> stop", g.check() == R.IPTAL, g.check())


def test_input_guard_hand_sense() -> None:
    """7a: with the hand sense up, only DELIBERATE physical input stops the guard; drift never does. The OS tick (the
    ledger) still says "Eray touched" in every case here: that is exactly the hair trigger the sense removes."""
    from perception import hand_sense as hs

    now = [100.0]
    last_input = [50.0]
    led = R.InputLedger(input_age=lambda: now[0] - last_input[0], clock=lambda: now[0])
    sense = hs.HandSense(clock=lambda: now[0])
    sense._attach_for_tests()
    g = R.InputGuard(led, foreground=lambda: 1, sense=sense)
    now[0] += 1.0
    last_input[0] = now[0]                       # the one-timestamp tick moved (any device, even a wobble)
    sense._feed("move", 6, now[0])               # ...but his hand only drifted
    check("hand sense: drift does not stop the guard", g.check() == "", g.check())
    for i in range(1, 40):                       # a long wobble, bucket after bucket
        now[0] += hs.BUCKET_SEC
        last_input[0] = now[0]
        sense._feed("move", 20, now[0])
    check("hand sense: a long wobble below the floor per bucket does not stop it", g.check() == "", g.check())
    now[0] += 0.5
    sense._feed("key", 0, now[0])
    check("hand sense: a key press stops the guard with the Eray reason", g.check() == R.ERAY_DOKUNDU, g.check())
    g2 = R.InputGuard(led, foreground=lambda: 1, sense=sense)
    now[0] += 0.5
    sense._feed("move", 400, now[0])
    check("hand sense: a fast move stops a fresh guard", "Eray" in g2.check(), g2.check())
    now[0] += 0.5
    g3 = R.InputGuard(led, foreground=lambda: 1, sense=sense)
    now[0] += 0.5
    sense._feed("move", 400, now[0], injected=True)
    last_input[0] = now[0] - 0.01
    check("hand sense: injected input (hers) is not Eray's", g3.check() == "", g3.check())
    # sense not running -> the old ledger tick, unchanged
    dead = hs.HandSense(clock=lambda: now[0])
    g4 = R.InputGuard(led, foreground=lambda: 1, sense=dead)
    now[0] += 1.0
    last_input[0] = now[0] - 0.01
    check("sense unavailable: the old ledger tick stops the guard", "Eray" in g4.check(), g4.check())
    g5 = R.InputGuard(led, foreground=lambda: 1, sense=None)
    now[0] += 1.0
    last_input[0] = now[0] - 0.01
    check("sense=None: ledger tick stops", "Eray" in g5.check(), g5.check())
    # flag off: "auto" resolves to no sense
    from core import config

    orig = config.get
    config.get = lambda k, d=None: False if k == "hands.sense_enabled" else orig(k, d)
    try:
        check("flag off: auto guard has no sense", R.InputGuard(led, foreground=lambda: 1)._sense is None)
    finally:
        config.get = orig


# ---------------------------------------------------------------- source audits
def test_no_behaviour_caps() -> None:
    src = (ROOT / "core/task_engine/resources.py").read_text(encoding="utf-8")
    bad = re.findall(r"\b(MAX_\w+|\w*per_hour\w*|\w*cooldown\w*|\w*COOLDOWN\w*)\b", src)
    check("no MAX_/per_hour/cooldown constants", not bad, str(bad))
    nums = re.findall(r"^([A-Z_]+_SN|[A-Z_]+_HALKA)\s*=.*$", src, re.M)
    lines = [ln for ln in src.splitlines() if re.match(r"^[A-Z_]+_(SN|HALKA)\s*=", ln)]
    check("every engineering number marked", nums and all("engineering limit (ADR-044)" in ln for ln in lines),
          str(lines))


# Legacy input-injection sites still to migrate to `own_input()`. T5 migrated all four (physical_tasks, browser_tabs,
# local, ui_tree); the allowlist is empty and every site must use the helper.
LEGACY_INJECTION: set = set()
# Not hands: `tools/sandbox_eval.py` (12-13) PROBES that input injection fails from inside the sandbox; its host-side
# positive control sends a harmless VK_F24 on purpose, run by hand, never by Lucy. Not a site to migrate.
PROBE_INJECTION: set = {"tools/sandbox_eval.py"}
_INJECT_RX = re.compile(r"pyautogui\.(click|doubleClick|rightClick|moveTo|dragTo|write|press|hotkey|typewrite|"
                        r"scroll|keyDown|keyUp|mouseDown|mouseUp)\(|\bSendInput\(|keybd_event\(|mouse_event\(|"
                        r"\bpynput\b|^\s*import keyboard\b", re.M)


def test_injection_sites_ratchet() -> None:
    found = set()
    for top in ("core", "tools", "mind", "body", "perception", "soul", "plugins", "extensions"):
        base = ROOT / top
        if not base.is_dir():
            continue
        for p in base.rglob("*.py"):
            rel = p.relative_to(ROOT).as_posix()
            if rel == "core/task_engine/resources.py":
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if _INJECT_RX.search(text) and "own_input" not in text:
                found.add(rel)
    new = sorted(found - LEGACY_INJECTION - PROBE_INJECTION)
    check("no new input-injection site bypasses own_input()", not new, str(new))


def main() -> int:
    for fn in (test_need, test_hand_mutex_8_threads, test_sticky_and_p0_revoke, test_lower_tier_waits_for_sticky,
               test_same_tier_no_renewal, test_p0_cap_aborts_inflight, test_p0_gives_up_honestly, test_watchdog,
               test_abort_hand, test_path_semantics, test_all_or_nothing_and_waiter, test_nested_never_waits,
               test_cancel, test_k17_recheck, test_post_take_raise_releases, test_gate, test_eray_gate_fn, test_input_ledger, test_input_guard, test_input_guard_hand_sense,
               test_no_behaviour_caps, test_injection_sites_ratchet):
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
