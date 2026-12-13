"""One owner thread for the Windows COM objects Lucy's hands use (Core Audio today: volume, mute, output device).

Why (crash 2026-12-13, `.superpowers/sdd/2026-12-11-limit-run/COM_CRASH_RC.md`): a comtypes pointer releases its COM
reference in `__del__`, i.e. whenever Python frees it, on whatever thread runs garbage collection at that moment. A
pointer that outlived its call (a reference cycle, an exception traceback holding the frame) was released on the voice
thread after the creating thread had already left COM (`CoUninitialize`) -> Windows access violation, process gone.

Rule: such COM objects are created, used and released on this one thread. A caller hands over a function and gets plain
values back (`run`). The thread joins the multithreaded apartment once and never leaves it, so even a pointer that
escapes into a cycle finds COM alive when it is finally released. Engineering only: no behaviour, no decision here.
"""
from __future__ import annotations

import queue
import sys
import threading

CALL_TIMEOUT_SEC = 10.0   # engineering: a Core Audio call takes milliseconds; a hung driver must not hang the caller

_lock = threading.Lock()
_jobs: queue.SimpleQueue = queue.SimpleQueue()
_thread: threading.Thread | None = None


def _drop_frames(exc: BaseException) -> BaseException:
    """The traceback holds the worker frames and so their COM locals: cut it here, so they are released on this thread.
    The exception (type, message, HRESULT args) still reaches the caller."""
    seen = set()
    e: BaseException | None = exc
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        e.__traceback__ = None
        e = e.__cause__ or e.__context__
    return exc


def _loop() -> None:
    if sys.platform == "win32":
        try:
            import comtypes

            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)   # never uninitialized: COM lives as long as Lucy
        except (ImportError, OSError):
            pass   # no comtypes / apartment already set: the job itself reports what it cannot do
    while True:
        fn, box, done = _jobs.get()
        try:
            box.append((True, fn()))
        except BaseException as exc:  # noqa: BLE001 — every failure is handed back to the caller unchanged
            box.append((False, _drop_frames(exc)))
        finally:
            fn = None   # the job's closure (and anything it holds) dies here, on this thread
            done.set()


def _owner() -> threading.Thread:
    global _thread
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, name="com-owner", daemon=True)
            _thread.start()
        return _thread


def run(fn, timeout: float = CALL_TIMEOUT_SEC):
    """Run `fn()` on the COM owner thread and return its result (plain values only: never return a COM pointer).
    An exception raised by `fn` is raised here; a call that does not finish in `timeout` raises TimeoutError (the job
    still finishes on the owner thread)."""
    t = _owner()
    if threading.current_thread() is t:
        return fn()
    box: list = []
    done = threading.Event()
    _jobs.put((fn, box, done))
    fn = None
    if not done.wait(timeout):
        raise TimeoutError("COM iş parçacığı zamanında yanıt vermedi")
    ok, val = box[0]
    if ok:
        return val
    raise val
