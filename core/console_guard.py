"""The console window as a way to end her (first-minute S2, 2026-12-13).

Evidence (`.superpowers/sdd/2026-12-11-limit-run/FIRST_MINUTE_DESIGN.md` R1): since 11-30 no real session ended through
her own quit path; closing the console is how Eray quits her. Windows then sends `CTRL_CLOSE_EVENT`; with no handler the
process ends at once and every shutdown hook (mood flush, state backup stop snapshot, `self_knowledge.end`, module
shutdown, MCP close) is skipped, the launcher bat dies with the console (no `launcher.jsonl` line), and the run stays
"kesildi" forever.

`install()` registers a console control handler (`SetConsoleCtrlHandler`):
- Ctrl+C / Ctrl+Break (0, 1): `False` is returned, so Python's own SIGINT path runs as before (`lifecycle.on_interrupt`,
  one press copies, two quit).
- console closed (2), logoff (5), shutdown (6): the quit marker (`logs/last_quit.json`) and the run record's end reason
  are written FIRST and synchronously, then `lifecycle.shutdown(timeout=3.0)` runs her own hooks (Windows allows about
  5 s), then `True` is returned. (On current Windows an interactive console process gets 2 for logoff / shutdown too;
  5 and 6 are handled for completeness.)

Engineering only: no behaviour of hers depends on it. The handler runs on a thread Windows creates, not on Qt's.
A non-console start (pythonw, tests, a non-Windows host) makes `install()` a no-op.

`QUICK_EDIT_OFF` (R2b): clearing the console's QuickEdit mode would stop a mouse selection from freezing the console, but
it also takes away Eray's mouse-copy from her console (live test 3b: he copies text there). The console-writer thread
(`core/jarvis_log`, R2a) already keeps her logging alive during a selection, so it stays off unless Eray wants it.
"""
from __future__ import annotations

import sys
import threading

from core.jarvis_log import swallowed as _swallowed

SHUTDOWN_SEC = 3.0            # engineering: Windows ends the process about 5 s after a console close
QUICK_EDIT_OFF = False        # see the module docstring: redundant with the console-writer thread, costs mouse-copy

# console control event -> (run record end reason, quit marker text)
_ENDS = {2: ("konsol_kapatildi", "konsol kapatıldı"),
         5: ("oturum_kapandi", "oturum kapandı"),
         6: ("windows_kapaniyor", "Windows kapanıyor")}

_LOCK = threading.Lock()
_STATE: dict = {"handled": False, "installed": False}
_KEEP: list = []              # the ctypes callback must outlive the call: a module-level reference


def handle(event: int) -> bool:
    """The handler body (a plain function: tests call it directly). True = the event was handled here."""
    spec = _ENDS.get(int(event))
    if spec is None:
        return False   # Ctrl+C / Ctrl+Break and anything unknown: the next handler (Python's SIGINT) decides
    key, why = spec
    with _LOCK:
        if _STATE["handled"]:
            return True   # a second close event while the first is still shutting down
        _STATE["handled"] = True
    try:   # who ended her, written before anything slow can run (same rule as `lifecycle.request_quit`)
        from core.data_paths import real_data

        if real_data():
            from tools import launch_guard

            launch_guard.write_quit_marker(why)
    except Exception:  # noqa: BLE001 - a marker never blocks the shutdown
        _swallowed()
    try:
        from core import self_knowledge

        self_knowledge.end_reason(key)
    except Exception:  # noqa: BLE001
        _swallowed()
    try:
        from core.system_log import system_log

        system_log("info", "console_guard", f"{why}: kapanış kancaları çalışıyor")
    except Exception:  # noqa: BLE001
        _swallowed()
    try:
        from core import lifecycle

        lifecycle.shutdown(timeout=SHUTDOWN_SEC)
    except Exception:  # noqa: BLE001 - the process ends right after this anyway
        _swallowed()
    return True


def _quick_edit_off(k32) -> bool:
    """Clear QuickEdit on the console input handle (this console session only; no registry change)."""
    import ctypes
    from ctypes import wintypes

    h = k32.GetStdHandle(-10)   # STD_INPUT_HANDLE
    mode = wintypes.DWORD(0)
    if not h or not k32.GetConsoleMode(h, ctypes.byref(mode)):
        return False
    new = (mode.value | 0x80) & ~0x40   # ENABLE_EXTENDED_FLAGS on, ENABLE_QUICK_EDIT_MODE off
    return bool(k32.SetConsoleMode(h, new))


def install(kernel32=None) -> bool:
    """Register the handler. False (nothing done) without a console or off Windows. `kernel32` is for tests."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        k32 = kernel32 if kernel32 is not None else ctypes.WinDLL("kernel32", use_last_error=True)
        if not k32.GetConsoleWindow():
            return False   # pythonw / a service / a test without a console
        routine = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
        if kernel32 is None:
            k32.SetConsoleCtrlHandler.argtypes = [routine, wintypes.BOOL]
            k32.SetConsoleCtrlHandler.restype = wintypes.BOOL
        cb = routine(lambda event: handle(event))
        if not k32.SetConsoleCtrlHandler(cb, True):
            return False
        _KEEP.append(cb)
        _STATE["installed"] = True
        if QUICK_EDIT_OFF:
            _quick_edit_off(k32)
        return True
    except Exception:  # noqa: BLE001 - a guard that cannot install leaves her exactly as she was
        _swallowed()
        return False


def _reset_for_tests() -> None:
    _STATE.update(handled=False, installed=False)
    _KEEP.clear()
