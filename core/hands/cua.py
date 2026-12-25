"""Cua Driver adapter: the fast hands of the executor (docs/HANDS_V2_DESIGN.md "Cua backend").

trycua `cua-driver` (MIT, pip `cua-driver`) drives Windows apps through UI Automation in the BACKGROUND: it does not take
Eray's mouse or focus, reads a window as a compact element tree (`get_window_state`), and runs a whole list of actions in
ONE call (`run_steps`, stops at the first failure, `observe` returns what changed) or a JS flow in one call (`run_script`).
That turns a 10-18 call screenshot loop into one model call that writes the job and one driver call that runs it.

This module is only the plumbing:
- one long-lived embedded driver on a private asyncio loop thread behind a sync facade (`Driver.call`), lazy, with a health
  check; absence (no package, no Windows, init failure) is a normal state: `available()` is False and the executor falls
  back to the old pixel loop;
- the driver's OWN tool schemas (`list_tools_json`) for a curated subset, compacted, as OpenAI function tools
  (`declarations`) - the model sees exactly what the driver accepts;
- a small book of element names per window read (`NameBook`): the red line judges a batch by what its steps TOUCH, and a
  step names an element by token/index only.

Nothing here decides anything (ADR-043/044/073): the red-line gate is `core/arac/cua.py` + `core/redline/cua.py`.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import concurrent.futures
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from core.jarvis_log import swallowed as _swallowed

# What the executor model may call. Not here on purpose: kill_app, browser_download, clipboard_write, set_config, recording.
CURATED = ("list_windows", "list_apps", "launch_app", "get_window_state", "run_steps", "run_script", "invoke_menu",
           "set_value", "click", "type_text", "press_key", "hotkey", "verify_state", "zoom", "get_desktop_state", "drag",
           "scroll", "clipboard_read", "bring_to_front")
# What the model is SHOWN as function tools. The action tools (click, type_text, press_key, hotkey, set_value, drag, scroll)
# run inside `run_steps` (the system prompt carries their argument forms); declaring them again would double the schema
# the model reads on every call. A direct call of one still executes (same gate).
MODEL_TOOLS = ("list_windows", "list_apps", "launch_app", "get_window_state", "run_steps", "run_script", "invoke_menu",
               "verify_state", "zoom", "get_desktop_state", "clipboard_read")
READ_ONLY = frozenset({"list_windows", "list_apps", "get_window_state", "verify_state", "zoom", "get_desktop_state",
                       "clipboard_read", "get_screen_size", "get_cursor_position", "get_guide", "get_config",
                       "health_report", "get_accessibility_tree"})
# Tools that act on a window (the red line reads their targets); the rest of CURATED only read or open.
ACTIONS = frozenset({"click", "double_click", "right_click", "set_value", "type_text", "press_key", "hotkey", "scroll",
                     "drag", "move_cursor"})
STEP_TOOLS = ACTIONS | {"invoke_menu"}
CALL_TIMEOUT = 60.0
INIT_TIMEOUT = 30.0
RETRY_COOLDOWN = 1.0
POLL_SEC = 0.05
DESC_CHARS = 300          # engineering: a tool description's share of every executor request (the schema carries the rest)
PROP_DESC_CHARS = 60
FULL_DESC = frozenset({"run_script"})   # its description IS the script API (the model has no other source for it)

_STOPPED = object()
_STOPPED_TEXT = (
    "{why}; çalışan çağrının durdurulması istendi. Fiziksel veya kısmi etki belirsiz olabilir; "
    "tekrar etmeden önce pencerenin/ekranın durumunu kontrol et."
)
_DRAINING_TEXT = (
    "sürücü hâlâ önceki iptal/timeout çağrısını boşaltıyor; bu çağrı gönderilmedi. "
    "Önceki çağrının fiziksel veya kısmi etkisi belirsiz olabilir; sürücü boşaldıktan sonra durumu kontrol edip yeniden dene."
)


class _CallStopped(Exception):
    """A started call was interrupted (cancel/timeout); `future` is done only when the coroutine really ends."""

    def __init__(self, future: concurrent.futures.Future, timed_out: bool):
        super().__init__("timeout" if timed_out else "cancelled")
        self.future = future
        self.timed_out = timed_out


@dataclass
class Result:
    text: str = ""
    data: dict = field(default_factory=dict)
    images: list = field(default_factory=list)      # [{"b64", "mime"}]
    is_error: bool = False


class Driver:
    """The embedded driver behind a sync facade. `factory` (tests) returns an object with async `call_tool(name, json)` and
    `list_tools_json()`; the default creates the real `CuaDriver`."""

    def __init__(self, factory: Callable[[], Any] | None = None):
        self._factory = factory
        self._drv: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._call_lock = threading.Lock()
        self._draining: concurrent.futures.Future | None = None
        self._tools: list | None = None
        self._ensure_fail_at = 0.0
        self._tools_fail_at = 0.0
        self.error = ""

    # ------------------------------------------------------------------ lifecycle
    def _start_loop(self) -> asyncio.AbstractEventLoop:
        if self._loop is not None and self._loop.is_running():
            return self._loop
        loop = asyncio.new_event_loop()
        ready = threading.Event()

        def run() -> None:
            asyncio.set_event_loop(loop)
            loop.call_soon(ready.set)
            loop.run_forever()

        self._thread = threading.Thread(target=run, name="cua-driver-loop", daemon=True)
        self._thread.start()
        ready.wait(5.0)
        self._loop = loop
        return loop

    def _run(self, coro, timeout: float, cancel_event=None, for_call: bool = False):
        loop = self._start_loop()
        done: concurrent.futures.Future = concurrent.futures.Future()
        state: dict[str, Any] = {"task": None, "cancelled": False}
        guard = threading.Lock()

        async def tracked():
            return await coro

        def finish(task: asyncio.Task) -> None:
            if done.done():
                return
            if task.cancelled():
                done.set_result(_STOPPED)
                return
            exc = task.exception()
            if exc is not None:
                done.set_exception(exc)
            else:
                done.set_result(task.result())

        def start() -> None:
            task = loop.create_task(tracked())
            with guard:
                state["task"] = task
                cancelled_now = state["cancelled"]
            task.add_done_callback(finish)
            if cancelled_now:
                task.cancel()

        def request_cancel() -> None:
            with guard:
                state["cancelled"] = True
                task = state["task"]
            if task is not None:
                try:
                    loop.call_soon_threadsafe(task.cancel)
                except RuntimeError:
                    _swallowed()

        def interrupted(timed_out: bool):
            request_cancel()
            try:
                settled = done.result(timeout=0)
            except concurrent.futures.TimeoutError:
                if for_call:
                    raise _CallStopped(done, timed_out) from None
                raise
            if settled is _STOPPED:
                if for_call:
                    raise _CallStopped(done, timed_out)
                raise concurrent.futures.TimeoutError()
            return settled

        try:
            loop.call_soon_threadsafe(start)
        except RuntimeError:
            coro.close()
            raise
        from core.hands import cua_input

        deadline = time.monotonic() + timeout
        while True:
            try:
                settled = done.result(timeout=0)
            except concurrent.futures.TimeoutError:
                pass
            else:
                if settled is _STOPPED:
                    if for_call:
                        raise _CallStopped(done, False)
                    raise concurrent.futures.TimeoutError()
                return settled
            if cua_input.is_cancelled(cancel_event):
                return interrupted(False)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return interrupted(True)
            try:
                settled = done.result(timeout=min(POLL_SEC, remaining))
            except concurrent.futures.TimeoutError:
                continue
            if settled is _STOPPED:
                if for_call:
                    raise _CallStopped(done, False)
                raise concurrent.futures.TimeoutError()
            return settled

    async def _create(self):
        if self._factory is not None:
            return self._factory()
        from cua_driver import CuaDriver

        return CuaDriver.create(embedded=True)

    def ensure(self) -> bool:
        """Create the driver once (lazy). False = unavailable (the reason is in `error`)."""
        with self._lock:
            if self._drv is not None:
                return True
            if self._ensure_fail_at and time.monotonic() - self._ensure_fail_at < RETRY_COOLDOWN:
                return False
            try:
                self._drv = self._run(self._create(), INIT_TIMEOUT)
                self.error = ""
                self._ensure_fail_at = 0.0
            except Exception as exc:  # noqa: BLE001 - absence is a normal state
                _swallowed()
                self._drv = None
                self.error = f"{type(exc).__name__}: {exc}"[:200]
                self._ensure_fail_at = time.monotonic()
            return self._drv is not None

    def tools(self) -> list:
        """The driver's own tool list (`name`, `description`, `inputSchema`, ...); [] when unavailable."""
        with self._lock:
            if self._tools is not None:
                return self._tools
            if self._tools_fail_at and time.monotonic() - self._tools_fail_at < RETRY_COOLDOWN:
                return []
            if not self.ensure():
                return []
            try:
                raw = self._run(self._drv.list_tools_json(), CALL_TIMEOUT)
                data = json.loads(raw) if isinstance(raw, str) else raw
                tools = data.get("tools") if isinstance(data, dict) else data
                self._tools = [t for t in (tools or []) if isinstance(t, dict) and t.get("name")]
            except Exception:  # noqa: BLE001
                _swallowed()
                self._tools_fail_at = time.monotonic()
                return []
            return self._tools

    def healthy(self) -> bool:
        return bool(self.tools())

    # ------------------------------------------------------------------ calls
    def call(self, name: str, args: dict | None = None, timeout: float = CALL_TIMEOUT,
             nonblocking_lock: bool = False, cancel_event=None) -> Result:
        """One driver call, serialized per driver. `nonblocking_lock` lets a background read skip a busy driver."""
        from core.hands import cua_input

        if cua_input.is_cancelled(cancel_event):
            return Result(text=cua_input.CANCELLED, is_error=True)
        if nonblocking_lock:
            if not self._call_lock.acquire(blocking=False):
                return Result(text=f"cua {name}: sürücü meşgul, çağrı atlandı", is_error=True)
        elif cancel_event is None:
            self._call_lock.acquire()
        else:
            while not self._call_lock.acquire(timeout=POLL_SEC):
                if cua_input.is_cancelled(cancel_event):
                    return Result(text=cua_input.CANCELLED, is_error=True)
        try:
            if cua_input.is_cancelled(cancel_event):
                return Result(text=cua_input.CANCELLED, is_error=True)
            if self._draining is not None:
                if self._draining.done():
                    self._draining = None
                else:
                    return Result(text=f"cua {name}: {_DRAINING_TEXT}", is_error=True)
            return self._call_impl(name, args, timeout, cancel_event)
        finally:
            self._call_lock.release()

    def _call_impl(self, name: str, args: dict | None = None, timeout: float = CALL_TIMEOUT,
                   cancel_event=None) -> Result:
        """One driver call. Never raises: a failure is `Result(is_error=True)` with the reason as text."""
        from core.hands import cua_input      # the input gate: real input allowed, never into Eray's moving hands

        if cua_input.is_cancelled(cancel_event):
            return Result(text=cua_input.CANCELLED, is_error=True)
        from core.hands import screen

        monitor = screen.capture_monitor()
        window_id = None
        if monitor is not None:
            from core.hands.cua_run import target_window

            if name in ("get_desktop_state", "run_script"):
                return Result(text="Bu oturum yalnız izin verilen monitördeki bir pencereyi yakalayabilir.", is_error=True)
            window_id = target_window(name, args or {})
            if name in ("get_window_state", "zoom") and not screen.window_on_monitor(window_id, monitor):
                return Result(text="Hedef pencere izin verilen monitörün dışında.", is_error=True)
        if not self.ensure():
            return Result(text=f"cua sürücüsü yok ({self.error or 'başlatılamadı'})", is_error=True)

        plan = cua_input.before(name, args, cancel_event)
        if plan.refusal:
            return Result(text=plan.refusal, is_error=True)
        if cua_input.is_cancelled(cancel_event):
            return Result(text=cua_input.CANCELLED, is_error=True)
        try:
            r = self._run(self._drv.call_tool(name, json.dumps(plan.args, ensure_ascii=False)), timeout,
                          cancel_event=cancel_event, for_call=True)
        except _CallStopped as stop:
            _swallowed()
            self._draining = stop.future
            cua_input.after(plan, name, "")
            why = "cua çağrısı zaman aşımına uğradı" if stop.timed_out else "iş durduruldu"
            return Result(text=_STOPPED_TEXT.format(why=why), is_error=True)
        except Exception as exc:  # noqa: BLE001
            _swallowed()
            cua_input.after(plan, name, "")
            return Result(text=f"cua {name}: {type(exc).__name__}: {exc}"[:400], is_error=True)
        res = _result(r)
        hint = cua_input.after(plan, name, res.text)
        if monitor is not None and res.images and not screen.window_on_monitor(window_id, monitor):
            return Result(text="Görüntünün izin verilen monitöre ait olduğu doğrulanamadı.", is_error=True)
        if res.images and os.getenv("LUCY_HANDS_TRACE"):
            from core import agent_events

            agent_events.emit("window_capture", count=len(res.images), tool=name)
        if hint:
            res.text = f"{res.text}{hint}"
        return res

    def close(self) -> None:
        with self._lock:
            loop, self._loop = self._loop, None
            self._drv = None
        if loop is not None:
            try:
                loop.call_soon_threadsafe(loop.stop)
            except RuntimeError:
                _swallowed()


def _result(r: Any) -> Result:
    data: Any = getattr(r, "structured_json", None) or {}
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            data = {}
    images = []
    for im in getattr(r, "images", None) or ():
        b64 = getattr(im, "data_base64", None) or (im.get("data_base64") if isinstance(im, dict) else None)
        if b64:
            images.append({"b64": b64, "mime": str(getattr(im, "mime_type", None) or "image/png")})
    return Result(text=str(getattr(r, "text", "") or ""), data=data if isinstance(data, dict) else {}, images=images,
                  is_error=bool(getattr(r, "is_error", False)))


_DRIVER: Driver | None = None
_DLOCK = threading.Lock()


def get() -> Driver:
    """THE process-wide driver (created on first use)."""
    global _DRIVER
    with _DLOCK:
        if _DRIVER is None:
            _DRIVER = Driver()
        return _DRIVER


def set_driver(d: Driver | None) -> Driver | None:
    """Tests: replace the process-wide driver; returns the old one."""
    global _DRIVER
    with _DLOCK:
        old, _DRIVER = _DRIVER, d
        return old


def available() -> bool:
    """Can the executor use the cua backend now (package importable, driver alive)?"""
    try:
        import importlib.util

        if importlib.util.find_spec("cua_driver") is None and _DRIVER is None:
            return False
    except (ImportError, ValueError):
        return False
    return get().healthy()


def is_warm() -> bool:
    """Is the process-wide driver already created and initialized? Never starts it."""
    d = _DRIVER
    return bool(d is not None and getattr(d, "_drv", None) is not None)


def backend() -> str:
    """`hands.backend`: "cua" (default) or "pixel" (the old screenshot loop)."""
    try:
        from core import config

        v = str(config.get("hands.backend") or "cua").strip().lower()
    except Exception:  # noqa: BLE001
        _swallowed()
        v = "pixel"
    return v if v in ("cua", "pixel") else "cua"


# ---------------------------------------------------------------------- schemas for the model
def _shorten(text: Any, n: int) -> str:
    s = " ".join(str(text or "").split())
    if len(s) <= n:
        return s
    cut = s[:n]
    dot = cut.rfind(". ")
    return (cut[:dot + 1] if dot > n // 2 else cut.rstrip()) + "…"


def _compact(node: Any, depth: int = 0) -> Any:
    """The driver's schema without the prose: property descriptions shortened (dropped below the top level), `$schema` and
    `additionalProperties` gone. Types, enums, required and structure stay exactly the driver's."""
    if isinstance(node, list):
        return [_compact(x, depth) for x in node]
    if not isinstance(node, dict):
        return node
    out: dict = {}
    for k, v in node.items():
        if k in ("$schema", "additionalProperties", "examples", "title"):
            continue
        if k == "description":
            if depth <= 2:
                out[k] = _shorten(v, PROP_DESC_CHARS)
            continue
        if k == "properties" and isinstance(v, dict):
            out[k] = {pk: _compact(pv, depth + 1) for pk, pv in v.items()}
            continue
        out[k] = _compact(v, depth + 1 if k in ("items", "oneOf", "anyOf", "allOf") else depth)
    return out


def declarations(drv: Driver | None = None, names: tuple = MODEL_TOOLS) -> list:
    """OpenAI function tools for the curated driver tools, from the driver's own schemas. [] when the driver is down."""
    from core.hands import screen

    if screen.capture_monitor() is not None:
        names = tuple(name for name in names if name not in ("get_desktop_state", "run_script"))
    drv = drv or get()
    by = {t["name"]: t for t in drv.tools()}
    out = []
    for n in names:
        t = by.get(n)
        if t is None:
            continue
        schema = _compact(t.get("inputSchema") or {"type": "object", "properties": {}})
        schema.setdefault("type", "object")
        out.append({"type": "function", "function": {"name": n, "description": (" ".join(str(t.get("description") or "").split()) if n in FULL_DESC
                                                                   else _shorten(t.get("description"), DESC_CHARS)),
                                                      "parameters": schema}})
    return out


# ---------------------------------------------------------------------- what a window read says
_ROW = re.compile(r'^\s*-\s*\[(\d+)\]\s+(\S+)(?:\s+"((?:[^"\\]|\\.)*)")?')


def parse_rows(text: str) -> dict[int, tuple[str, str]]:
    """`get_window_state` markdown rows -> {index: (role, name)}."""
    rows: dict[int, tuple[str, str]] = {}
    for line in str(text or "").splitlines():
        m = _ROW.match(line)
        if m:
            rows[int(m.group(1))] = (m.group(2), (m.group(3) or "").replace('\\"', '"'))
    return rows


class NameBook:
    """Element names of the last reads, per window: the red line names what a step touches (`element_token` "s0001:14" or
    `element_index` 14 -> role + name). Bounded; a miss is simply unknown."""

    def __init__(self, keep: int = 24):
        self._keep = keep
        self._by_window: dict[int, dict[str, dict[int, tuple[str, str]]]] = {}
        self._last: dict[int, str] = {}
        self._lock = threading.Lock()

    def note(self, text: str, data: dict | None) -> None:
        d = data or {}
        snap = str(d.get("snapshot_id") or "")
        wid = d.get("window_id")
        if not snap:
            m = re.search(r"window_id=(\d+).*?snapshot_id=(\w+)", str(text or ""))
            if m:
                wid, snap = int(m.group(1)), m.group(2)
        try:
            wid = int(wid)
        except (TypeError, ValueError):
            return
        if not snap:
            return
        rows = parse_rows(text)
        if not rows:
            return
        with self._lock:
            snaps = self._by_window.setdefault(wid, {})
            snaps.setdefault(snap, {}).update(rows)
            self._last[wid] = snap
            while len(snaps) > self._keep:
                snaps.pop(next(iter(snaps)))

    def lookup(self, window_id: Any, token: Any = None, index: Any = None) -> tuple[str, str] | None:
        try:
            wid = int(window_id)
        except (TypeError, ValueError):
            return None
        with self._lock:
            snaps = self._by_window.get(wid) or {}
            if token is not None and ":" in str(token):
                snap, _, n = str(token).partition(":")
                try:
                    return (snaps.get(snap) or {}).get(int(n))
                except ValueError:
                    return None
            if index is not None:
                try:
                    return (snaps.get(self._last.get(wid, "")) or {}).get(int(index))
                except (TypeError, ValueError):
                    return None
        return None

    def clear(self) -> None:
        with self._lock:
            self._by_window.clear()
            self._last.clear()


BOOK = NameBook()
