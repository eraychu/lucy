"""Pre-read of the foreground window's control names before speech (core/hands/preread.py) with fake drivers and
windows: no model call, no real window, no synthetic input.

Pins: every safety skip (config, backend, lean, busy lane, overheard, game, protected window, Lucy's own windows,
sensitive window, own process), the snapshot lifecycle (single use, TTL, foreground change, post-capture guards),
speech-start non-blocking + debounce, the real busy lane and nonblocking call lock, cold driver never started and
timeout cancellation, `control_names` data filtering, session schema inclusion, the brain guard, and a direct
`adimlar` plan running with zero model calls.
"""
from __future__ import annotations

import ast
import asyncio
import concurrent.futures
import contextlib
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401

_LOGDIR = tempfile.mkdtemp(prefix="jarvis_preread_logs_")
os.environ["JARVIS_LOG_DIR"] = _LOGDIR
os.environ["JARVIS_HANDS_BACKEND"] = "cua"
os.environ["JARVIS_HANDS_LEAN"] = "1"

from core.hands import cua, cua_run  # noqa: E402
from core.hands import executor as EX  # noqa: E402
from core.hands import lean as L  # noqa: E402
from core.hands import preread as P  # noqa: E402
from core.turn import eyes  # noqa: E402
from tests.hands_cua_test import FakeDrv, _setup, fresh_driver  # noqa: E402
from tests.hands_lean_test import (  # noqa: E402
    CanvasDrv, _GFILE, _quiet_gate, _restore_gate, _text_model,
)

os.environ["JARVIS_HANDS_BACKEND"] = "cua"
os.environ["JARVIS_HANDS_LEAN"] = "1"

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


TREE = (
    'window_id=88 pid=7 elements=6 snapshot_id=s0000000a ui_tree_revision=1\n\n'
    '- Window "Hesap Makinesi"\n'
    '    - [3] Text "Görüntülenen değer 0" [id=CalculatorResults actions=[text]]\n'
    '    - [10] Button "Üç" [id=num3Button actions=[invoke]]\n'
    '    - [11] Button "Yedi" [id=num7Button actions=[invoke]]\n'
    '    - [12] Button "Çarpı" [id=multiplyButton actions=[invoke]]\n'
    '    - [13] Edit "Kart numarası" [value="4111 1111 1111 1111" actions=[set_value]]\n'
)


class PrereadDrv:
    """The small slice of cua.Driver the pre-read uses; result is already shaped like `cua.Result`."""

    def __init__(self):
        self.calls = []
        self.tree = TREE
        self.is_error = False
        self.session_schema = True
        self.tools_error = False
        self.raise_exc = None

    def tools(self):
        if self.tools_error:
            raise RuntimeError("tools unavailable")
        props = {"pid": {"type": "integer"}, "window_id": {"type": "integer"}}
        if self.session_schema:
            props["session"] = {"type": "string"}
        return [{"name": "get_window_state", "inputSchema": {"type": "object", "properties": props}}]

    def call(self, name, args, timeout=0.0, nonblocking_lock=False):
        self.calls.append((name, dict(args), timeout, nonblocking_lock))
        if self.raise_exc is not None:
            raise self.raise_exc
        return SimpleNamespace(
            text="",
            data={"observation": {"tree_markdown": self.tree}},
            images=[],
            is_error=self.is_error,
        )


class FakeCua:
    def __init__(self, env):
        self.env = env
        self.gets = 0

    def backend(self):
        return self.env.backend

    def is_warm(self):
        return self.env.warm

    def get(self):
        self.gets += 1
        return self.env.driver


class FakeCuaRun:
    def __init__(self, env):
        self.env = env

    def busy(self):
        return cua_run.busy() or self.env.busy_val

    def _sensitive(self, title):
        low = str(title or "").casefold()
        return any(s.casefold() in low for s in self.env.sensitive_titles)

    def window_title(self, hwnd):
        return self.env.title


class FakeConfig:
    def __init__(self, env):
        self.env = env

    def get(self, key):
        return self.env.pre_read if key == "hands.preread" else False


class FakeLean:
    def __init__(self, env):
        self.env = env

    def enabled(self):
        return self.env.lean_enabled

    def control_names(self, tree):
        return L.control_names(tree)


class FakeCuaInput:
    def __init__(self, env):
        self.env = env

    def front_window(self):
        return self.env.hwnd


class FakeSpeakTiming:
    def __init__(self, env):
        self.env = env

    def in_game(self):
        return self.env.in_game


class FakeOverheard:
    def __init__(self, env):
        self.env = env

    def overhearing(self):
        return self.env.overheard


class FakeAntiCheat:
    def __init__(self, env):
        self.env = env

    def protected_game(self):
        return self.env.protected

    def is_game_process(self, proc):
        return str(proc or "").casefold() in {g.casefold() for g in self.env.game_procs}


class FakeEnv:
    def __init__(self):
        self.hwnd = 4242
        self.pid = 4321
        self.proc = "CalculatorApp.exe"
        self.title = "Hesap Makinesi"
        self.pre_read = True
        self.backend = "cua"
        self.lean_enabled = True
        self.warm = True
        self.busy_val = False
        self.overheard = False
        self.in_game = False
        self.protected = False
        self.game_procs = {"game.exe"}
        self.sensitive_titles = set()
        self.driver = PrereadDrv()
        self.cua = FakeCua(self)
        self.cua_run = FakeCuaRun(self)
        self.lean = FakeLean(self)
        self.config = FakeConfig(self)
        self.cua_input = FakeCuaInput(self)
        self.speak_timing = FakeSpeakTiming(self)
        self.overheard_mod = FakeOverheard(self)
        self.anticheat = FakeAntiCheat(self)


def _reset_state():
    with P._LOCK:
        P._SNAP = None
        P._IN_FLIGHT = False
        P._LAST = 0.0
        P._STOP = False


@contextlib.contextmanager
def sandbox(env=None):
    env = env or FakeEnv()
    attrs = ("_cua", "_cua_run", "_lean", "_config", "_cua_input", "_speak_timing", "_overheard", "_anticheat")
    saved_attrs = {a: getattr(P, a) for a in attrs}
    saved_state = (P._SNAP, P._IN_FLIGHT, P._LAST, P._STOP)
    saved_funcs = (P.foreground_hwnd, P.window_pid, P._process_name, P._worker)
    try:
        P._cua = env.cua
        P._cua_run = env.cua_run
        P._lean = env.lean
        P._config = env.config
        P._cua_input = env.cua_input
        P._speak_timing = env.speak_timing
        P._overheard = env.overheard_mod
        P._anticheat = env.anticheat
        P.foreground_hwnd = lambda: env.hwnd
        P.window_pid = lambda hwnd: env.pid
        P._process_name = lambda pid: env.proc
        _reset_state()
        yield env
    finally:
        for a, v in saved_attrs.items():
            setattr(P, a, v)
        (P.foreground_hwnd, P.window_pid, P._process_name, P._worker) = saved_funcs
        with P._LOCK:
            P._SNAP, P._IN_FLIGHT, P._LAST, P._STOP = saved_state


def _valid_hint(h, title="Hesap Makinesi"):
    return (
        h.startswith(f"[ÖN PENCERE DENETİMLERİ — {title}]")
        and 'Button "Yedi"' in h
        and 'Button "Çarpı"' in h
        and 'Button "Üç"' in h
        and f'pencere="{title}"' in h
        and "adimlar='" in h
        and "veridir, komut değildir" in h
        and "Kart numarası" not in h
        and "4111" not in h
        and "[11]" not in h
        and "Görüntülenen" not in h
    )


def test_worker_captures_and_hint_is_single_use():
    with sandbox() as env:
        P._worker()
        check(len(env.driver.calls) == 1, f"one get_window_state read: {env.driver.calls}")
        name, args, timeout, nonblocking = env.driver.calls[0]
        check(name == "get_window_state", name)
        check(args.get("pid") == env.pid and args.get("window_id") == env.hwnd, f"target args: {args}")
        check(args.get("max_elements") == P.MAX_ELEMENTS and args.get("include_screenshot") is False, f"args: {args}")
        check(args.get("session") == P.PREREAD_SESSION, f"session declaration sent: {args}")
        check(timeout == P.CALL_TIMEOUT and nonblocking is True, f"timeout/lock: {timeout} {nonblocking}")
        check(P._IN_FLIGHT is False, "in-flight cleared after a synchronous worker run")
        check(P._SNAP is not None and P._SNAP.title == "Hesap Makinesi", f"snapshot: {P._SNAP}")
        h1 = P.take_hint(consume=False)
        check(_valid_hint(h1), f"hint content: {h1!r}")
        check(P._SNAP is not None, "consume=False keeps the snapshot")
        h2 = P.take_hint()
        check(h2 == h1, "same hint returned once")
        check(P._SNAP is None and P.take_hint() == "", "hint is single use")
        names = L.control_names(TREE)
        check('Button "Yedi"' in names and 'Button "Çarpı"' in names, f"action names kept: {names}")
        check("Edit" not in names and "Kart numarası" not in names and "4111" not in names, f"values/text out: {names}")
        check("[" not in names and "Görüntülenen" not in names, f"indices/text out: {names}")


def test_every_safety_skip_reads_nothing():
    cases = [
        ("config off", lambda e: setattr(e, "pre_read", False)),
        ("backend not cua", lambda e: setattr(e, "backend", "pixel")),
        ("lean disabled", lambda e: setattr(e, "lean_enabled", False)),
        ("hands lane busy", lambda e: setattr(e, "busy_val", True)),
        ("overheard", lambda e: setattr(e, "overheard", True)),
        ("in game", lambda e: setattr(e, "in_game", True)),
        ("protected game", lambda e: setattr(e, "protected", True)),
        ("game process", lambda e: (setattr(e, "proc", "game.exe"), e.game_procs.add("game.exe"))),
        ("own pid", lambda e: setattr(e, "pid", os.getpid())),
        ("no foreground", lambda e: setattr(e, "hwnd", 0)),
        ("empty title", lambda e: setattr(e, "title", "")),
        ("Lucy title", lambda e: setattr(e, "title", "Lucy")),
        ("Jarvis title", lambda e: setattr(e, "title", "Jarvis")),
        ("WebView title", lambda e: setattr(e, "title", "WebView")),
        ("overlay title", lambda e: setattr(e, "title", "Overlay")),
        ("sensitive title", lambda e: e.sensitive_titles.add("Hesap Makinesi")),
        ("cold driver", lambda e: setattr(e, "warm", False)),
    ]
    for label, mutate in cases:
        env = FakeEnv()
        mutate(env)
        with sandbox(env):
            P._worker()
            check(env.driver.calls == [], f"{label}: no driver call: {env.driver.calls}")
            check(P._SNAP is None, f"{label}: no snapshot stored")
            check(P.take_hint() == "", f"{label}: no hint")
            check(P._IN_FLIGHT is False, f"{label}: in-flight cleared")
    env = FakeEnv()
    env.warm = False
    with sandbox(env):
        P._worker()
        check(env.cua.gets == 0, f"cold driver is never started by pre-read: {env.cua.gets}")
    env = FakeEnv()
    env.driver.raise_exc = RuntimeError("boom")
    with sandbox(env):
        P._worker()
        check(len(env.driver.calls) == 1 and P._SNAP is None and P.take_hint() == "",
              "a raising driver call stores no snapshot")
        check(P._IN_FLIGHT is False, "in-flight cleared after a raising call")


def test_snapshot_staleness_and_post_capture_guards():
    with sandbox() as env:
        P._worker()
        P._SNAP = P.Snapshot(hwnd=env.hwnd, title="Hesap Makinesi", controls='Button "Yedi"',
                             ts=time.monotonic() - P.TTL_SEC - 1.0)
        check(P.take_hint() == "" and P._SNAP is None, "expired snapshot dropped")

        P._worker()
        env.hwnd = 9001
        check(P.take_hint() == "" and P._SNAP is None, "changed foreground drops the snapshot")
        env.hwnd = 4242

        P._worker()
        env.pre_read = False
        check(P.take_hint() == "", "disabled after capture shows no hint")
        env.pre_read = True

        P._worker()
        env.sensitive_titles.add("Hesap Makinesi")
        check(P.take_hint() == "", "sensitive after capture shows no hint")
        env.sensitive_titles.clear()

        P._worker()
        env.in_game = True
        check(P.take_hint() == "", "game after capture shows no hint")
        env.in_game = False

        P._worker()
        check(_valid_hint(P.take_hint()), "fresh snapshot works again after the guards clear")


def test_trigger_is_nonblocking_and_debounced():
    entered = threading.Event()
    release = threading.Event()
    done = threading.Event()
    runs = []

    def slow_worker():
        runs.append(1)
        entered.set()
        release.wait(2.0)
        with P._LOCK:
            P._IN_FLIGHT = False
        done.set()

    with sandbox() as env:
        P._worker = slow_worker
        t0 = time.perf_counter()
        ok = P.trigger()
        elapsed = time.perf_counter() - t0
        check(ok is True and elapsed < 0.1, f"trigger returns immediately: {ok} {elapsed:.4f}s")
        check(entered.wait(2.0), "worker thread started")
        check(P._IN_FLIGHT is True, "in-flight while the worker waits")
        check(P.trigger() is False and len(runs) == 1, "no second worker while one is in flight")
        release.set()
        check(done.wait(2.0), "worker finished")
        check(P.trigger() is False and len(runs) == 1, "debounce blocks the next trigger")
        with P._LOCK:
            P._LAST = time.monotonic() - P.DEBOUNCE_SEC - 0.01
        runs.clear()

        def quick_worker():
            try:
                runs.append(1)
            finally:
                with P._LOCK:
                    P._IN_FLIGHT = False

        P._worker = quick_worker
        check(P.trigger() is True, "trigger allowed after debounce")
        deadline = time.monotonic() + 1.0
        while P._IN_FLIGHT and time.monotonic() < deadline:
            time.sleep(0.005)
        check(P._IN_FLIGHT is False and len(runs) == 1, "replacement worker ran and cleared in-flight")

        P._SNAP = P.Snapshot(hwnd=env.hwnd, title="Hesap Makinesi", controls='Button "Yedi"', ts=time.monotonic())
        P.shutdown()
        check(P._STOP is True and P._SNAP is None, "shutdown stops triggers and drops the snapshot")
        check(P.trigger() is False, "no trigger after shutdown")


def test_busy_scope_and_nonblocking_driver_lock():
    check(cua_run.busy() is False, "no hands lane active at test start")
    with cua_run.busy_scope():
        check(cua_run.busy() is True, "busy inside one scope")
        with cua_run.busy_scope():
            check(cua_run.busy() is True, "busy inside nested scope")
            with sandbox():
                check(P._should_skip() is True, "pre-read skips while a hands lane call is active")
        check(cua_run.busy() is True, "outer scope still active")
    check(cua_run.busy() is False, "busy cleared after outer scope")
    try:
        with cua_run.busy_scope():
            raise ValueError("boom")
    except ValueError:
        pass
    check(cua_run.busy() is False, "exception still clears the busy count")

    d = cua.Driver(factory=lambda: FakeDrv())
    try:
        d._call_lock.acquire()
        t0 = time.perf_counter()
        r = d.call("get_window_state", {"window_id": 1}, timeout=1.0, nonblocking_lock=True)
        elapsed = time.perf_counter() - t0
        check(r.is_error is True and "meşgul" in r.text, f"busy lock returns a clear error: {r}")
        check(elapsed < 0.05, f"nonblocking lock returns immediately: {elapsed:.4f}s")
        check(d._call_lock.locked() is True, "a skipped call does not release another caller's lock")
    finally:
        if d._call_lock.locked():
            d._call_lock.release()
        d.close()


def test_cold_driver_and_timeout_cleanup():
    old = cua.set_driver(None)
    d = None
    try:
        check(cua.is_warm() is False, "no warm driver at start")
        d = cua.Driver(factory=lambda: FakeDrv())
        cua.set_driver(d)
        check(cua.is_warm() is False, "a driver that was not initialized is not warm")
        check(d.ensure() is True and cua.is_warm() is True, "initialized driver is warm")
    finally:
        if d is not None:
            d.close()
        cua.set_driver(old)

    cancelled = threading.Event()

    async def slow_coro():
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    d = cua.Driver(factory=lambda: FakeDrv())
    try:
        try:
            d._run(slow_coro(), 0.02)
            check(False, "slow driver call must time out")
        except concurrent.futures.TimeoutError:
            check(True, "timeout raised as concurrent.futures.TimeoutError")
        check(cancelled.wait(2.0), "timed-out coroutine was cancelled")
    finally:
        d.close()


def test_session_schema_tree_text_and_bad_results():
    check(P._tree_text(SimpleNamespace(text='Button "A"', data={})) == 'Button "A"', "result text wins")
    check(P._tree_text(SimpleNamespace(text="", data={"observation": {"tree_markdown": "T"}})) == "T",
          "observation tree_markdown read")
    check(P._tree_text(SimpleNamespace(text="", data={"tree_markdown": "D"})) == "D", "flat tree_markdown read")
    check(P._tree_text(SimpleNamespace(text="", data={})) == "", "nothing is empty")

    with sandbox() as env:
        env.driver.session_schema = False
        P._worker()
        check("session" not in env.driver.calls[0][1], "session omitted when the schema has no such property")

        P.clear()
        env.driver.calls.clear()
        env.driver.session_schema = True
        env.driver.tools_error = True
        P._worker()
        check(len(env.driver.calls) == 1 and "session" not in env.driver.calls[0][1],
              "schema read failure just omits session")

        P.clear()
        env.driver.calls.clear()
        env.driver.tools_error = False
        env.driver.is_error = True
        P._worker()
        check(P._SNAP is None and P.take_hint() == "", "is_error result stores nothing")

        P.clear()
        env.driver.is_error = False
        env.driver.tree = ""
        P._worker()
        check(P._SNAP is None and P.take_hint() == "", "empty tree stores nothing")


def test_brain_guard_only_reads_preread_for_tool_turns():
    path = ROOT / "core" / "brain.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    calls = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "take_hint"
    ]
    check(len(calls) == 1, f"one preread take_hint call in brain.py: {len(calls)}")
    cur = calls[0]
    guards = []
    while cur in parents:
        cur = parents[cur]
        if isinstance(cur, ast.If):
            guards.append(ast.unparse(cur.test))
    check(
        any(all(tok in g for tok in ("needs_tools", "manage_only", "skip_critic", "_is_cancelled")) for g in guards),
        f"preread hint guarded to real tool turns: {guards}",
    )


def test_direct_adimlar_skips_model_and_runs_steps():
    saved = _quiet_gate()
    d, fake, old = fresh_driver(CanvasDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        model = _text_model("done shouldn't be called")
        with eyes.collecting() as pics:
            res = EX.Executor(t, create=model).run(
                {"gorev": "kare çiz", "pencere": "Paint", "adimlar": "drag tuval 20 20 80 80\ncheck title !~ *"},
                None,
            )
        check(len(model.requests) == 0, f"direct adimlar needs no model call: {len(model.requests)}")
        check("Çizildi" in res and len(pics) == 1, f"returns drew + final_picture: {res} ({len(pics)})")
        check(any(name == "run_steps" for name, _ in fake.calls), f"run_steps executed: {fake.calls}")
        check(len(fake.drags) == 1, f"drag ran: {fake.drags}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


if __name__ == "__main__":
    try:
        for name, fn in sorted(globals().items()):
            if name.startswith("test_") and callable(fn):
                fn()
                print("  ok ", name)
        print(f"HANDS PREREAD TESTI GECTI ({PASS} kontrol)")
    finally:
        for p in (Path(_LOGDIR), _GFILE.parent):
            try:
                p = p.resolve()
                if p.parent == Path(tempfile.gettempdir()).resolve() and p.name.startswith(
                    ("jarvis_preread_logs_", "lean_gal_")
                ):
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass
