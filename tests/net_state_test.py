"""Network reachability as a fact (core/net_state.py, slice 6h): no model call, no cost, no flapping.

Pins: any reachable endpoint = online; two failed checks in a row = offline (one lost packet is not an outage), logged once and
written to the daily record; the fact joins her snapshot only while offline; the probe interval is slow when all is well, quick
after a first failure and backs off while the network stays down (no tight loop for hours); the return is noticed by one
success; the day record names the outage. Fake sockets; nothing leaves the machine."""
import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
LOGS = tempfile.mkdtemp(prefix="net_state_logs_")
os.environ.setdefault("JARVIS_LOG_DIR", LOGS)

from core import net_state as ns  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Sock:
    def close(self):
        pass


def test_probe_any_endpoint_counts():
    tried = []

    def connect(addr, timeout=None):
        tried.append(addr)
        if addr == ns.PROBES[1]:
            return _Sock()
        raise OSError("unreachable")

    check(ns.probe(connect) is True and tried == [ns.PROBES[0], ns.PROBES[1]], f"stops at the first that answers: {tried}")
    check(ns.probe(lambda a, timeout=None: (_ for _ in ()).throw(OSError("down"))) is False, "none answers: offline")
    src = (ROOT / "core" / "net_state.py").read_text(encoding="utf-8")
    check("send(" not in src and "sendall" not in src and "llm_gateway" not in src, "no data sent, no model involved")


def test_two_failures_make_offline_and_one_success_online_with_one_log_each():
    ns.reset_for_tests()
    seq = iter([True, False, False, False, True])
    ns._PROBE = lambda: next(seq)
    notes = []
    from core import state_periods
    real = state_periods.note
    state_periods.note = lambda kind, on, now=None, **kw: notes.append((kind, on))
    try:
        ns.check(now=1000.0)
        check(ns.offline() is False and ns.fact_line(1000.0) == "", "online: no fact")
        ns.check(now=1100.0)
        check(ns.offline() is False and ns.state()["fails"] == 1, "one failed check is not an outage")
        check(ns.interval_sec() == ns.OFFLINE_FIRST_SEC, "but it is re-checked quickly")
        ns.check(now=1130.0)
        check(ns.offline() is True and ns.state()["since"] == 1130.0, "two in a row: offline")
        ns.check(now=1160.0)
        check(notes == [("net", True)], f"the change is recorded once, not per check: {notes}")
        line = ns.fact_line(now=1130.0 + 3 * 3600)
        check("İnternete ulaşamıyorsun" in line and "3 saattir" in line and "yerel işler çalışır" in line, line)
        ns.check(now=1200.0)
        check(ns.offline() is False and ns.fact_line() == "", "one success: online again")
        check(notes == [("net", True), ("net", False)], f"and the return is recorded: {notes}")
    finally:
        state_periods.note = real
        ns.reset_for_tests()


def test_back_off_while_down():
    ns.reset_for_tests()
    ns._PROBE = lambda: False
    waits = []
    for i in range(12):
        ns.check(now=1000.0 + i)
        waits.append(ns.interval_sec())
    check(waits[0] == ns.OFFLINE_FIRST_SEC and waits[-1] == ns.OFFLINE_MAX_SEC, f"quick first, then backs off: {waits}")
    check(max(waits) <= ns.OFFLINE_MAX_SEC, "never slower than the cap (she notices the return within minutes)")
    per_day = 86400 / ns.OFFLINE_MAX_SEC
    check(per_day <= 300, f"a day offline is at most {per_day:.0f} cheap TCP checks, not a tight loop")
    ns._PROBE = lambda: True
    ns.check(now=5000.0)
    check(ns.interval_sec() == ns.ONLINE_EVERY_SEC, "back to the slow cadence")
    ns.reset_for_tests()


def test_wired_into_her_snapshot_the_day_record_and_the_start():
    sk = (ROOT / "core" / "self_knowledge.py").read_text(encoding="utf-8")
    check("net_state.fact_line(t)" in sk, "her self-knowledge carries the fact")
    rj = (ROOT / "run_jarvis3d.py").read_text(encoding="utf-8")
    check("_net_state.start()" in rj, "started with the process")
    from tools import day_digest
    import json
    import time
    root = Path(tempfile.mkdtemp(prefix="nd_root_"))
    (root / "logs").mkdir()
    (root / "data").mkdir()
    t0 = time.mktime((2026, 11, 30, 14, 0, 0, 0, 0, -1))
    rows = [{"t": t0, "kind": "net", "on": True}, {"t": t0 + 1800, "kind": "net", "on": False},
            {"t": t0 + 5000, "kind": "mic_device", "on": True}, {"t": t0 + 5300, "kind": "mic_device", "on": False}]
    (root / "logs" / "state_periods.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    d = day_digest.build_digest("2026-11-30", root=root, now=t0 + 8 * 3600, own_root=root / "own")
    md = day_digest.render_markdown(d)
    check("no internet" in md and "microphone device gave no sound" in md and "not switched off by Eray" in md,
          f"the day record names both: {md[-500:]}")


def test_gateway_short_circuits_while_offline_and_resumes_when_back():
    """The gateway does not walk the provider chain (or log per provider) while she is confirmed offline."""
    from types import SimpleNamespace
    from unittest.mock import patch
    from core import llm_gateway as gw

    picked, logged = [], []

    class _Completions:
        def create(self, **kw):
            return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])

    slot = SimpleNamespace(client=SimpleNamespace(chat=SimpleNamespace(completions=_Completions())), provider="deepseek", key_id="k")

    def pick(provider):
        picked.append(provider)
        return slot

    ns.reset_for_tests()
    gw.reset_for_tests()
    with patch.object(gw, "build_chain", lambda purpose, model=None: [("deepseek", "m1"), ("openrouter", "m2")]), \
            patch.object(gw, "_healthy_first", lambda c: c), patch.object(gw, "_all_cooling", lambda p: False), \
            patch.object(gw, "_pick", pick), patch.object(gw, "_record", lambda *a, **k: None), \
            patch.object(gw, "_note_served", lambda *a, **k: None), patch.object(gw, "budget_gate", lambda p: None), \
            patch.object(gw.log, "warning", lambda m, *a, **k: logged.append(m)):
        ns._PROBE = lambda: False
        ns.check(now=1000.0)
        ns.check(now=1030.0)
        check(ns.offline() is True, "confirmed offline")
        for stream in (False, True):
            try:
                gw.create("chat", messages=[], model=None, stream=stream)
                check(False, "an offline call must fail at once")
            except gw.Offline as exc:
                check(isinstance(exc, ConnectionError) and "internet yok" in str(exc), f"one clear connection error: {exc}")
        check(picked == [] and logged == [], f"no provider touched, no per-provider log lines: {picked} {logged}")
        ns._PROBE = lambda: True
        ns.check(now=1100.0)
        check(ns.offline() is False, "network back")
        resp = gw.create("chat", messages=[])
        check(resp.choices[0].message.content == "ok" and picked == ["deepseek"], f"calls proceed normally again: {picked}")
    ns.reset_for_tests()
    gw.reset_for_tests()


def main():
    tests =[v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = []
    for fn in tests:
        try:
            fn()
            print(f"  ok  {fn.__name__}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            print(f"  FAIL {fn.__name__}: {type(exc).__name__}: {exc}")
            failed.append(fn.__name__)
    if failed:
        print(f"AG DURUMU TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"AG DURUMU TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
