"""open_target on a local file (2026-11-29 evening, seen live): ShellExecute blocked behind Windows' own "choose an
app" dialog and the tool call never returned, hanging the whole turn; and a browser named for a local file was ignored.

- `_startfile` is bounded: a call that does not return is an honest DOĞRULANAMADI, never a hang.
- a named browser opens the file by file URI and does not touch Eray's browser preference.
No real program is started: `os.startfile` and `subprocess.Popen` are patched.
"""
from __future__ import annotations

import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# the real anti-cheat sensor must not leak into this test (a game running on the machine would change the paths under test)
from perception import anticheat as _ac  # noqa: E402

_ac._scm_reader = lambda names: {n: _ac.ABSENT for n in names}
_ac._proc_reader = lambda: []
_ac.reset()

from tools import local  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


def test_blocked_startfile_is_bounded() -> None:
    gate = threading.Event()
    with patch.object(local, "STARTFILE_WAIT_SEC", 0.3), patch.object(local.os, "startfile", lambda _t: gate.wait(20),
                                                                     create=True):
        t0 = time.monotonic()
        out = local._startfile("x.html", "Dosya açıldı: x.html")
        took = time.monotonic() - t0
    gate.set()
    check("a ShellExecute that never returns is reported, not waited for", took < 3.0, f"{took:.1f}s")
    check("…as unverified, with no 'opened' claim", out.startswith("DOĞRULANAMADI") and "Dosya açıldı" not in out, out)


def test_normal_and_failing_startfile() -> None:
    seen: list = []
    with patch.object(local.os, "startfile", seen.append, create=True):
        out = local._startfile("a.txt", "Dosya açıldı: a.txt")
    check("a returning call gives the done text", out == "Dosya açıldı: a.txt" and seen == ["a.txt"], out)

    def boom(_t):
        raise OSError("no handler")

    with patch.object(local.os, "startfile", boom, create=True):
        out = local._startfile("a.txt", "Dosya açıldı: a.txt")
    check("an OS error is an honest failure", out.startswith("AÇMA HATASI") and "no handler" in out, out)


def test_named_browser_opens_the_file() -> None:
    d = Path(tempfile.mkdtemp(prefix="lucy_open_file_"))
    f = d / "sayfa.html"
    f.write_text("<html></html>", encoding="utf-8")
    popened: list = []
    started: list = []
    noted: list = []
    from core import preferences

    with patch.object(local, "browser_exe", lambda name: "C:/fake/edge.exe" if name else ""), \
            patch.object(local.subprocess, "Popen", lambda args, **k: popened.append(args)), \
            patch.object(local.os, "startfile", started.append, create=True), \
            patch.object(preferences, "note_explicit_browser", lambda n: noted.append(n) or ""), \
            patch.object(preferences, "remember_browser", lambda n: noted.append(n) or ""), \
            patch.object(local, "_is_protected_path", lambda p: False), \
            patch.object(local, "_note_own_open", lambda p: None):
        out = local.open_target(str(f), browser="edge")
        check("the named browser gets the file URI", len(popened) == 1 and popened[0][1] == f.resolve().as_uri()
              or (len(popened) == 1 and str(popened[0][1]).startswith("file:")), f"{popened}")
        check("the OS default handler is not asked", started == [], f"{started}")
        check("Eray's browser preference is not touched", noted == [], f"{noted}")
        check("the result names the file", "sayfa.html" in out and "açıldı" in out, out)
        popened.clear()
        out = local.open_target(str(f))
        check("no browser named: the OS default handler, as before", started == [str(f.resolve())] or len(started) == 1
              and not popened, f"{started} {popened}")
    with patch.object(local, "browser_exe", lambda name: ""), \
            patch.object(local.os, "startfile", started.append, create=True), \
            patch.object(local, "_is_protected_path", lambda p: False), \
            patch.object(local, "_note_own_open", lambda p: None):
        n = len(started)
        local.open_target(str(f), browser="edge")
        check("named browser not installed: falls back to the OS handler", len(started) == n + 1, f"{started}")


if __name__ == "__main__":
    for fn in (test_blocked_startfile_is_bounded, test_normal_and_failing_startfile, test_named_browser_opens_the_file):
        fn()
    if FAILS:
        print(f"OPEN FILE BOUNDED TEST FAILED: {FAILS}")
        sys.exit(1)
    print("OPEN FILE BOUNDED TEST PASSED")
