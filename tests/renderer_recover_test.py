"""Renderer crash recovery (body/renderer_guard.py): the Guard state machine on an injected clock with a fake `act`,
the Driver's pid cache and re-push with a fake window, and the fact she gets. No WebEngine, no Qt, no real process
(the real-WebEngine sequence was probed separately).

A crash is a fact for her, not a line to say; nothing here decides her behaviour.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from body import renderer_guard as RG  # noqa: E402
from core.mind import action_ledger as L  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class Act:
    """Fake window side of the guard; counts what the guard asked for."""

    def __init__(self, pending=0, killable=True):
        self.shown = True
        self.pending = pending
        self.killable = killable
        self.reloads = self.probes = self.kills = self.repushes = 0
        self.failed_with = []
        self.events = []

    def reload(self):
        self.reloads += 1

    def probe(self):
        self.probes += 1

    def kill(self):
        self.kills += 1
        return self.killable

    def active(self):
        return self.shown

    def repush(self):
        self.repushes += 1

    def fail_pending(self, reason):
        self.failed_with.append(reason)
        n, self.pending = self.pending, 0
        return n

    def record(self, ev):
        self.events.append(dict(ev))


READY = {"ready": True, "rs": "complete", "gl": ""}


def _up(act=None):
    """A guard whose page has been seen ready (the normal running state), at t=100."""
    act = act or Act()
    g = RG.Guard(act, clock=lambda: 0.0, wall=lambda: 1_000_000.0)
    g.last_tick = 100.0
    g.on_probe_reply(READY, now=100.0)
    return g, act


def _run(g, start, end, step=1.0, ready_from=None):
    """Tick once per `step` seconds; once `now >= ready_from` the page answers every probe as ready."""
    t = start
    while t <= end:
        g.tick(t)
        if ready_from is not None and t >= ready_from and g.act.probes and g.state == "loading":
            g.on_probe_reply(READY, now=t)
        t += step
    return t


def crash_reload_ready_repush_fact():
    g, act = _up(Act(pending=2))
    check(g.ever_ready and g.state == "ok", "page seen ready")
    g.on_terminated("crashed", 15, now=200.0)
    check(g.state == "waiting" and g.incident is not None, "crash opens one incident")
    check(act.failed_with == [RG.PENDING_REASON] and RG.PENDING_REASON == "beden yeniden başladı",
          "pending body actions failed with the honest reason")
    check(act.events[0]["durum"] == "coktu" and act.events[0]["bekleyen"] == 2, "crash recorded with the pending count")
    fact = RG.fact_for(g.snapshot(), now=1_000_100.0)
    check("çöktü" in fact and "geri getirmeye çalışıyorum" in fact, "while recovering she has the fact: it is back-coming")
    g.tick(200.5)
    check(act.reloads == 0, "no reload before the backoff gap")
    g.tick(201.0)
    check(act.reloads == 1 and g.state == "loading", "reload requested after the first gap")
    g.tick(202.0)
    check(act.probes >= 1 and act.repushes == 0, "while loading it only probes; state is not pushed into a dead page")
    g.on_probe_reply({"ready": False, "rs": "loading", "gl": ""}, now=202.0)
    check(act.repushes == 0 and g.state == "loading", "page up but body not drawn yet: nothing pushed")
    g.on_probe_reply(READY, now=203.0)
    check(g.state == "ok" and act.repushes == 1, "body ready -> authoritative state re-pushed once")
    g.on_probe_reply(READY, now=204.0)
    g.tick(205.0)
    check(act.repushes == 1, "later probes do not push again")
    check(act.events[-1]["durum"] == "geri_geldi" and act.events[-1]["deneme"] == 1, "recovery recorded")
    fact = RG.fact_for(g.snapshot(), now=1_000_100.0)
    check("kendiliğinden geri geldi" in fact and "2 hareketin yapılmadı" in fact, "after recovery: came back + lost actions")
    check(RG.fact_for(g.snapshot(), now=1_000_000.0 + RG.FACT_FRESH_S + 10) == "", "a recovered crash stops being a fact later")


def pending_actions_fail_in_the_ledger():
    L.reset()
    L.pending("move_to", {"x": 1})
    L.pending("gesture", {})
    d = RG.Driver.__new__(RG.Driver)   # the act methods need no Qt
    check(RG.Driver.fail_pending(d, RG.PENDING_REASON) == 2, "both pending actions failed")
    snap = L.snapshot()
    check(not snap["pending"], "nothing is left pending")
    check(all("beden yeniden başladı" in f for f in snap["failed"]) and len(snap["failed"]) == 2, "reason is in the ledger")
    check(L.outcome("move_to", 0.0) == ("failed", "beden yeniden başladı"), "the ledger outcome says failed, not done")
    L.reset()


def hung_page_by_injected_clock():
    g, act = _up()
    _run(g, 101.0, 100.0 + RG.HUNG_AFTER_S - 1)   # silent, but not long enough
    check(act.kills == 0 and g.state == "ok", "silence below the limit is not a hang")
    g.tick(100.0 + RG.HUNG_AFTER_S + 2)
    check(act.kills == 1 and g.kill_at is not None, "a page silent past the limit is killed once")
    t = 100.0 + RG.HUNG_AFTER_S + 2
    g.tick(t + 1)
    check(act.kills == 1, "no second kill while waiting for the terminated signal")
    g.on_terminated("killed", 1, now=t + 2)
    check(g.incident and "donmuştu" in g.incident["reason"], "the reason names the hang, not the kill code")
    check(g.state == "waiting", "hung page enters the normal recovery")
    # no terminated signal ever comes: synthesized after the wait
    g2, a2 = _up()
    t0 = 100.0 + RG.HUNG_AFTER_S + 2
    _run(g2, 101.0, t0 - 1)
    g2.tick(t0)
    check(a2.kills == 1 and g2.state == "ok", "kill requested")
    _run(g2, t0 + 1, t0 + RG.KILL_WAIT_S + 0.5)
    check(g2.incident is not None and a2.reloads == 1, "no signal after the kill wait: recovered as if it ended")
    # nothing to kill (no pid): recovers immediately
    g3, a3 = _up(Act(killable=False))
    _run(g3, 101.0, 100.0 + RG.HUNG_AFTER_S + 1)
    g3.tick(100.0 + RG.HUNG_AFTER_S + 2)
    check(g3.incident is not None and g3.state in ("waiting", "loading"), "a hung page without a pid still goes into recovery")


def backoff_then_give_up():
    g, act = _up(Act(pending=1))
    g.on_terminated("crashed", 5, now=200.0)
    t = 200.0
    reload_times = []
    last = 0
    while t < 400.0:
        t += 0.5
        g.tick(t)   # the page never answers ready
        if act.reloads != last:
            reload_times.append(t)
            last = act.reloads
    check(act.reloads == RG.MAX_TRIES, "bounded tries, then it stops")
    check(g.state == "gave_up", "gives up")
    gaps = [reload_times[0] - 200.0] + [b - a for a, b in zip(reload_times, reload_times[1:])]
    check(gaps[0] >= RG.BACKOFF_S[0] and gaps[1] >= RG.BACKOFF_S[1] + RG.READY_WAIT_S, "gaps grow (backoff + ready wait)")
    check(act.events[-1]["durum"] == "gelmedi", "the give-up is recorded")
    fact = RG.fact_for(g.snapshot(), now=1_000_000.0 + 10 * 3600)
    check("geri gelmedi" in fact and "masaüstünde çizilmiyorsun" in fact, "she knows it did not come back (stays a fact)")
    n = act.reloads
    _run(g, t, t + 600.0, step=5.0)
    g.on_terminated("crashed", 5, now=t + 700.0)
    check(act.reloads == n and g.state == "gave_up", "no reload storm after giving up")
    check(sum(1 for e in act.events if e["durum"] == "gelmedi") == 1, "one give-up event only")


def second_crash_while_loading_is_one_incident():
    g, act = _up(Act(pending=1))
    g.on_terminated("crashed", 5, now=200.0)
    g.tick(201.0)
    check(g.state == "loading", "reloading")
    act.pending = 1
    g.on_terminated("crashed", 5, now=202.0)
    check(g.state == "waiting" and sum(1 for e in act.events if e["durum"] == "coktu") == 1, "same incident, one crash event")
    check(g.incident["pending"] == 2, "pending counts add up")


def no_reload_storm_after_unstable_recovery():
    g, act = _up()
    g.on_terminated("crashed", 5, now=200.0)
    g.tick(201.0)
    g.on_probe_reply(READY, now=202.0)
    check(g.state == "ok" and g.tries == 1, "recovered after one try")
    g.on_terminated("crashed", 5, now=210.0)   # dies again right away
    check(g.tries == 1, "the try counter is not reset by a short-lived recovery")
    g.tick(214.0)
    check(g.state == "loading" and act.reloads == 2, "second try, with the longer gap")
    g.on_probe_reply(READY, now=215.0)
    # stays up long enough: the counter clears
    t = 216.0
    while t < 216.0 + RG.STABLE_S + 6:
        g.tick(t)
        g.on_probe_reply(READY, now=t)
        t += 2.0
    check(g.tries == 0, "a stable page clears the try counter")


def nothing_on_deliberate_reload_shutdown_or_body_off():
    # the page's own reload (avatar.js location.reload, shell load): loading, not a hang
    g, act = _up()
    g.on_load_started(now=150.0)
    _run(g, 151.0, 150.0 + RG.LOAD_PAUSE_MAX_S - 5)
    check(act.kills == 0 and g.state == "ok" and g.incident is None, "a loading page is not judged a hang")
    g.on_load_finished(True, now=150.0 + RG.LOAD_PAUSE_MAX_S - 4)
    check(g.loading_since is None, "load finished clears the pause")
    # a load that never finishes is eventually judged
    g, act = _up()
    g.on_load_started(now=150.0)
    _run(g, 151.0, 150.0 + RG.LOAD_PAUSE_MAX_S + RG.HUNG_AFTER_S + 5)
    check(act.kills == 1, "a load stuck for good is still caught")
    # normal exit / shutdown
    g, act = _up()
    g.on_terminated("normal", 0, now=200.0)
    check(g.state == "ok" and g.incident is None and not act.events, "normal termination is deliberate: nothing happens")
    g.shutdown()
    g.on_terminated("crashed", 1, now=201.0)
    g.tick(400.0)
    check(g.incident is None and act.reloads == 0 and act.kills == 0 and not act.events, "nothing during shutdown")
    # body off (hidden window): no probes, no kill, no reload
    g, act = _up()
    act.shown = False
    _run(g, 101.0, 400.0, step=5.0)
    check(act.probes == 0 and act.kills == 0 and g.state == "ok", "a hidden body is not probed or judged")
    g.on_terminated("crashed", 5, now=401.0)
    _run(g, 402.0, 460.0)
    check(act.reloads == 0 and g.state == "waiting", "a hidden body is not reloaded; it is when shown again")
    act.shown = True
    g.tick(461.0)
    check(act.reloads == 1, "shown again: the reload happens")
    # sleep / resume: a long tick gap is not a hang
    g, act = _up()
    g.tick(100.0 + 3600.0)
    check(act.kills == 0 and g.state == "ok", "a suspended PC does not make the page 'hung'")


def webgl_loss_breadcrumb():
    g, act = _up(Act(pending=1))
    g.on_probe_reply({"ready": True, "rs": "complete", "gl": '{"t":1,"n":1}'}, now=110.0)
    check(g.state == "ok" and act.events and act.events[-1]["durum"] == "geri_geldi", "context loss: recorded as recovered")
    check("WebGL" in act.events[-1]["neden"] and act.failed_with == [RG.PENDING_REASON], "named, and pending actions failed")
    check(act.repushes == 0, "the page reloaded itself: nothing for the shell to re-push here (its own load pass ran)")
    g.on_probe_reply(READY, now=111.0)
    check(len([e for e in act.events if e["durum"] == "geri_geldi"]) == 1, "the breadcrumb is read once")


def fact_edge_cases():
    check(RG.fact_for({"state": "ok", "incident": None, "last": None}) == "", "no incident, no fact")
    check(RG.fact_line() == "" or RG.CURRENT is not None, "no driver installed: empty fact")
    check(RG.describe("crashed", 15).startswith("çöktü") and "0x0000000F" in RG.describe("crashed", 15), "reason text")


class _Page:
    def __init__(self):
        self.pid = 0

    def renderProcessPid(self):
        return self.pid


class _Sig:
    def __init__(self):
        self.fns = []

    def connect(self, fn):
        self.fns.append(fn)


class _View:
    def __init__(self):
        self.p = _Page()

    def page(self):
        return self.p


class _Pet:
    def __init__(self):
        self.view = _View()
        self.calls = []
        self._cursor_sent = "x"

    def _push_session(self):
        self.calls.append("push_session")

    def _on_load_finished(self, ok):
        self.calls.append(("load_finished", ok))


def driver_pid_cache_and_repush():
    d = RG.Driver.__new__(RG.Driver)
    d.pet = _Pet()
    d.pid = 0
    d.guard = RG.Guard(d)
    d._refresh_pid()
    check(d.pid == 0, "pid unknown at construction: 0, not a crash")
    d.pet.view.p.pid = 4321
    d._on_load_finished(True)   # load finished: the pid is read from the page
    check(d.pid == 4321, "the pid cache is refreshed when the page finishes loading")
    d.pet.view.p.pid = 5555
    d._refresh_pid()
    check(d.pid == 5555, "and on every tick (a reload may start a new process)")
    d._on_terminated(2, 15)
    check(d.pid == 0, "a terminated process clears the cache")
    d.repush()
    check(d.pet.calls == ["push_session", ("load_finished", True)] and d.pet._cursor_sent is None,
          "repush = the shell's own initial-state pass, once, plus the session key and cursor reset")
    check(d.kill() is False, "no pid, nothing to kill (and no exception)")
    d.pet.view.p.pid = 0
    d2 = RG.Driver.__new__(RG.Driver)
    d2.pet, d2.pid, d2.guard = _Pet(), 0, None
    d2.pet.view.p.pid = os.getpid()
    check(d2.kill() is False, "never kills a process that is not our own QtWebEngine child")


def dev_probe_is_gated():
    old = os.environ.pop("JARVIS_DEV_API", None)
    try:
        check(RG.dev_kill()["ok"] is False and "JARVIS_DEV_API" in RG.dev_kill()["detail"], "dev kill needs the dev API")
        os.environ["JARVIS_DEV_API"] = "1"
        saved, RG.CURRENT = RG.CURRENT, None
        check(RG.dev_kill()["ok"] is False and RG.dev_state()["ok"] is False, "no driver installed: refused, no crash")
        RG.CURRENT = saved
    finally:
        os.environ.pop("JARVIS_DEV_API", None)
        if old is not None:
            os.environ["JARVIS_DEV_API"] = old


def her_fact_reaches_self_knowledge():
    from core import self_knowledge

    d = RG.Driver.__new__(RG.Driver)
    d.pet, d.pid = _Pet(), 0
    act = Act(pending=1)
    d.guard = RG.Guard(act, clock=lambda: 0.0)
    d.guard.last_tick = 100.0
    d.guard.on_probe_reply(READY, now=100.0)
    d.guard.on_terminated("crashed", 15, now=200.0)
    saved, RG.CURRENT = RG.CURRENT, d
    try:
        check("Bedenin" in RG.fact_line(), "fact_line reads the installed guard")
        facts = self_knowledge.facts()
        text = "\n".join(facts) if isinstance(facts, (list, tuple)) else str(facts)
        check("Bedenin" in text and "çöktü" in text, "self_knowledge.facts carries it as a fact")
    finally:
        RG.CURRENT = saved


def main():
    crash_reload_ready_repush_fact()
    pending_actions_fail_in_the_ledger()
    hung_page_by_injected_clock()
    backoff_then_give_up()
    second_crash_while_loading_is_one_incident()
    no_reload_storm_after_unstable_recovery()
    nothing_on_deliberate_reload_shutdown_or_body_off()
    webgl_loss_breadcrumb()
    fact_edge_cases()
    driver_pid_cache_and_repush()
    dev_probe_is_gated()
    her_fact_reaches_self_knowledge()
    print(f"RENDERER RECOVER TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
