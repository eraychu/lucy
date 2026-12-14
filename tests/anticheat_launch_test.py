"""The anti-cheat SENSE beyond the input senders, after the limit was lifted (Eray 2026-12-15; senders:
`tests/anticheat_senders_test.py`).

While a kernel-anti-cheat-protected game is reported running:
1. `run_powershell` / `proc_handles.start`: every script runs, including ones that send input (no refusal).
2. Launches (`tools/local.py` `_startfile` / `_launch_browser` / `_open_file_in_browser`, `tools/apps.py` `launch_verified`)
   stay polite: WITHOUT activation (`os.startfile(show_cmd=SW_SHOWNOACTIVATE)`, STARTUPINFO wShowWindow), never fronted, and
   the result says honestly what could not be confirmed and what happened to the foreground (a courtesy, not a refusal).
3. `tools/desk_control.py` `WinOps.show` sends every command unchanged and the game's own window is handled like any other;
   `tools/close_app.py` closes it and presses a confirm dialog's default button; `tools/computer_eval.py` runs.

Fakes only: a fake Service Control Manager / process snapshot drive the real sensor (`perception/anticheat.py`); fake
`os.startfile`, `subprocess.Popen`, `user32` and window layers take the place of the desktop. Nothing is launched, run or sent.
"""
from __future__ import annotations

import os
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")

from core import proc_handles  # noqa: E402
from perception import anticheat as ac  # noqa: E402
from tools import apps, close_app, computer_eval, desk_control as dc, local  # noqa: E402

FAILS: list[str] = []
GAME_PROC = "VALORANT-Win64-Shipping.exe"


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


class World:
    """Drives the real sensor: `protected` = the always-on `vgc` service is up AND a guarded game process runs."""

    def __init__(self, protected: bool):
        self.protected = protected

    def __enter__(self):
        self._saved = (ac._scm_reader, ac._proc_reader, ac._clock)
        ac._scm_reader = lambda names: {n: (ac.RUNNING if (self.protected and n == "vgc") else ac.ABSENT) for n in names}
        ac._proc_reader = lambda: ["explorer.exe", GAME_PROC] if self.protected else ["explorer.exe"]
        ac._clock = lambda: 0.0
        ac.reset()
        return self

    def __exit__(self, *exc):
        ac._scm_reader, ac._proc_reader, ac._clock = self._saved
        ac.reset()
        return False


REFUSED_MARK = "çekirdek hile korumalı"   # the old refusal text: must never appear again


# ----------------------------------------------------------------------------- 1. scripts
def script_checks() -> None:
    print("sense: is_game_process; the script scan is gone")
    check("the script refusal API is gone", not hasattr(ac, "script_refusal") and not hasattr(ac, "script_input_marker"))
    with World(True):
        check("is_game_process: the guarded game process", ac.is_game_process(GAME_PROC) and ac.is_game_process(GAME_PROC.upper()))
        check("is_game_process: a prefix of the guarded game (another process of it)", ac.is_game_process("VALORANT.exe"))
        check("is_game_process: notepad is not the game", not ac.is_game_process("notepad.exe") and not ac.is_game_process(""))
    with World(False):
        check("clear: nothing is a game process", not ac.is_game_process(GAME_PROC))


def run_powershell_checks() -> None:
    print("tools/local.py run_powershell + core/proc_handles.py start")
    calls: list = []

    def fake_handoff(argv, **k):
        calls.append(argv)
        job = types.SimpleNamespace(state=proc_handles.FINISHED, code=0, id="P1", pid=1, reason="")
        job.head = lambda stream, n: "OK" if stream == "out" else ""
        job.tail = lambda stream, n: ""
        return job

    with patch.object(proc_handles, "run_handoff", fake_handoff):
        for protected in (True, False):
            calls.clear()
            with World(protected):
                r = local.run_powershell("[System.Windows.Forms.SendKeys]::SendWait('{ENTER}')")
                check(f"protected={protected}: a SendKeys script runs", "OK" in r and len(calls) == 1 and REFUSED_MARK not in r,
                      f"{r!r} {calls}")
                r = local.run_powershell("Set-Cursor; [Windows.Forms.Cursor]::Position = $p")
                check(f"protected={protected}: a cursor-moving script runs", REFUSED_MARK not in r and len(calls) == 2, r)

    # the job layer: the process is created
    made: list = []

    def fake_popen(*a, **k):
        made.append(a)
        raise OSError("stop here")   # the start path reports FAILED with the OS reason, not a game refusal

    with patch.object(proc_handles.subprocess, "Popen", fake_popen), World(True):
        job = proc_handles.start(["powershell", "-Command", "$w.SendKeys('a')"], cwd=str(ROOT), label="t")
        check("protected: proc_handles.start tries to start a SendKeys command (no game refusal)",
              len(made) == 1 and REFUSED_MARK not in str(job.reason), f"{made} {job.state} {job.reason}")


# ----------------------------------------------------------------------------- 2. launches
def launch_checks() -> None:
    print("launches: tools/local.py and tools/apps.py")
    sl: list = []

    def fake_startfile(target, **kw):
        sl.append((target, kw))

    fg = {"title": "VALORANT  "}
    with patch.object(local.os, "startfile", fake_startfile, create=True), patch("time.sleep"), \
            patch("tools.window_state.foreground_title", lambda: fg["title"]):
        with World(True):
            r = local._startfile("C:\\x\\a.mp4", "Dosya açıldı: a.mp4")
            check("protected: startfile asks for SW_SHOWNOACTIVATE (show_cmd=4)", sl == [("C:\\x\\a.mp4", {"show_cmd": 4})], str(sl))
            check("protected: the result does not claim a window appeared and says the command was given",
                  "Açma komutu verildi" in r and "doğrulanmadı" in r and "Dosya açıldı" not in r, r)
            check("protected: the foreground read back unchanged is told as verified", "değişmedi (doğrulandı)" in r, r)
            sl.clear()
            real = iter(["VALORANT  ", "Spotify"])
            with patch("tools.window_state.foreground_title", lambda: next(real)):
                r = local._startfile("C:\\x\\b.mp4", "Dosya açıldı: b.mp4")
            check("protected: a stolen foreground is told (ODAK DEĞİŞTİ) and not hidden", "ODAK DEĞİŞTİ" in r and "Spotify" in r, r)
            with patch("tools.window_state.foreground_title", lambda: ""):
                r = local._startfile("C:\\x\\c.mp4", "Dosya açıldı: c.mp4")
            check("protected: an unreadable foreground is DOĞRULANAMADI, not 'game kept focus'", "DOĞRULANAMADI" in r, r)
        sl.clear()
        with World(False):
            r = local._startfile("C:\\x\\a.mp4", "Dosya açıldı: a.mp4")
            check("clear: startfile is called exactly as before (no extra argument), same result",
                  sl == [("C:\\x\\a.mp4", {})] and r == "Dosya açıldı: a.mp4", f"{sl} {r}")

    # browser Popen
    pops: list = []

    def fake_popen(argv, **kw):
        pops.append((argv, kw))
        return types.SimpleNamespace(pid=1)

    from core import preferences

    with patch.object(local.subprocess, "Popen", fake_popen), patch.object(local, "browser_exe", lambda n: "C:\\b\\opera.exe"), \
            patch.object(preferences, "remember_browser", lambda n: ""), patch.object(preferences, "note_explicit_browser", lambda n: ""), \
            patch("time.sleep"), patch("tools.window_state.foreground_title", lambda: "VALORANT  "):
        with World(True):
            r = local._launch_browser("opera-gx", "https://example.com/v")
            si = pops[0][1].get("startupinfo")
            check("protected: the browser starts with STARTUPINFO wShowWindow=SW_SHOWNOACTIVATE",
                  si is not None and si.wShowWindow == 4 and (si.dwFlags & 1), str(pops))
            check("protected: the browser result does not say 'açıldı' and says the window is unverified",
                  "açma komutu verildi" in r and "göründüğü doğrulanmadı" in r and "açıldı" not in r, r)
            pops.clear()
            r = local._open_file_in_browser(Path(__file__), "opera-gx")
            check("protected: a file opened in a browser is quiet too", pops and pops[0][1].get("startupinfo") is not None
                  and "göründüğü doğrulanmadı" in r, f"{pops} {r}")
        pops.clear()
        with World(False):
            r = local._launch_browser("opera-gx", "https://example.com/v")
            check("clear: the browser Popen has no extra arguments and the old text", pops[0][1] == {"close_fds": True}
                  and r.endswith("açıldı: https://example.com/v"), f"{pops} {r}")

    # apps.launch_verified
    started: list = []
    fronted: list = []
    cand = apps.Aday("Spotify", "baslat", "Spotify.App")
    state = {"w": {}, "fg": "VALORANT  "}

    def starter(a):
        started.append(a.ad)
        state["w"] = {77: "Spotify Premium"}

    def fake_front(h, t):
        fronted.append((h, t))
        return " ÖNE GETİRİLDİ"

    with patch.object(apps, "_windows", lambda: dict(state["w"])), patch.object(apps, "_foreground", lambda: state["fg"]), \
            patch.object(apps, "_pids", lambda: set()), patch.object(apps, "_front", fake_front), \
            patch.object(apps, "_home", lambda h: " [MON2]"), patch("time.sleep"), \
            patch("tools.window_state.foreground_title", lambda: state["fg"]):
        with World(True):
            r = apps.launch_verified(cand, starter=starter)
            check("protected: the new window is verified, NOT fronted, and the result says so",
                  fronted == [] and "Uygulama açıldı (doğrulandı" in r and "Öne getirmedim" in r, r)
            check("protected: it is still placed on the home monitor", "[MON2]" in r, r)
            check("protected: the foreground read back is told", "değişmedi (doğrulandı)" in r, r)
            state["w"] = {}
            state["fg"] = "VALORANT  "

            def starter_steals(a):
                state["w"] = {78: "Spotify Premium"}
                state["fg"] = "Spotify Premium"

            r = apps.launch_verified(cand, starter=starter_steals)
            check("protected: when the new window took the foreground the result says ODAK DEĞİŞTİ", "ODAK DEĞİŞTİ" in r and fronted == [], r)
        state["w"], state["fg"] = {}, "VALORANT  "
        with World(False):
            r = apps.launch_verified(cand, starter=starter)
            check("clear: the new window is fronted as before and no game note is added",
                  fronted == [(77, "Spotify Premium")] and "ÖNE GETİRİLDİ" in r and "Korumalı" not in r and "ODAK" not in r, r)

    # the default starter
    sl.clear()
    with patch.object(apps.os, "startfile", fake_startfile, create=True):
        with World(True):
            apps._start(cand)
            apps._start(apps.Aday("x", "path", "C:\\x.exe"))
            check("protected: apps._start passes show_cmd=4 for both an AppsFolder id and a path",
                  sl == [("shell:AppsFolder\\Spotify.App", {"show_cmd": 4}), ("C:\\x.exe", {"show_cmd": 4})], str(sl))
        sl.clear()
        with World(False):
            apps._start(cand)
            check("clear: apps._start has no extra argument", sl == [("shell:AppsFolder\\Spotify.App", {})], str(sl))

    # a real Popen/startfile signature check (no launch): the keyword exists on this Python
    import inspect
    import subprocess

    check("this Python's subprocess has STARTUPINFO / STARTF_USESHOWWINDOW (Windows)",
          sys.platform != "win32" or (hasattr(subprocess, "STARTUPINFO") and hasattr(subprocess, "STARTF_USESHOWWINDOW")))
    check("os.startfile takes show_cmd on this Python", sys.platform != "win32" or "show_cmd" in (os.startfile.__doc__ or "")
          or sys.version_info >= (3, 10))
    _ = inspect


# ----------------------------------------------------------------------------- 3. windows
class FakeU:
    def __init__(self):
        self.shown: list = []

    def ShowWindowAsync(self, h, c):
        self.shown.append((h, c))


def winops_checks() -> None:
    print("tools/desk_control.py WinOps.show / game window")
    ops = object.__new__(dc.WinOps)
    ops.u = FakeU()
    for protected in (True, False):
        with World(protected):
            for c in (9, 1, 5, 10, 6, 7, 3):
                check(f"protected={protected}: ShowWindow {c} is sent unchanged",
                      ops.show(2, c) == "" and ops.u.shown[-1] == (2, c), str(ops.u.shown))

    # a window of the game is handled like any other window
    game = types.SimpleNamespace(hwnd=0x10, title="VALORANT", pid=9, proc=GAME_PROC)
    other = types.SimpleNamespace(hwnd=0x11, title="Notepad", pid=10, proc="notepad.exe")
    with World(True), patch.object(dc, "_is_own", lambda w: False):
        check("protected: _refused(game window) is empty", dc._refused(game) == "" and dc._refused(other) == "")
        wins = [game, other]
        shown_log: list = []
        with patch.object(dc, "_real_windows", lambda: wins), patch.object(dc.OPS, "state", lambda h: "normal", create=True), \
                patch.object(dc.OPS, "show", lambda h, c: (shown_log.append((h, c)) or ""), create=True), \
                patch("time.sleep"):
            dc._show_desktop({})
            check("protected: show_desktop treats the game window like the others",
                  sorted(h for h, _c in shown_log) == [0x10, 0x11], str(shown_log))


class FakeOS:
    def __init__(self):
        self.wins = {
            10: {"title": "x match", "pid": 100, "proc": GAME_PROC},
            11: {"title": "x notes", "pid": 101, "proc": "notepad.exe"},
        }
        self.posted: list = []
        self.presses: list = []

    def windows(self):
        return {h: w["title"] for h, w in self.wins.items()}

    def pid_of(self, h):
        return self.wins.get(h, {}).get("pid", 0)

    def proc_name(self, h):
        return self.wins.get(h, {}).get("proc", "")

    def title_of(self, h):
        return self.wins.get(h, {}).get("title", "")

    def is_enabled(self, h):
        return True

    def alive(self, h):
        return h in self.wins

    def owner_of(self, h):
        return 0

    def popup_of(self, h):
        return 0

    def post_close(self, h):
        self.posted.append(h)
        self.wins.pop(h, None)

    def press_default(self, h):
        self.presses.append(h)


def close_checks() -> None:
    print("tools/close_app.py + tools/computer_eval.py")
    for protected in (True, False):
        with World(protected), patch("time.sleep"), patch.object(close_app, "_own_hwnds", lambda: set()):
            o = FakeOS()
            r = close_app.close_app("x", os_impl=o)
            check(f"protected={protected}: both windows are closed, no game note", sorted(o.posted) == [10, 11]
                  and "Korumalı" not in r, f"{o.posted} {r}")

    class Dlg(FakeOS):
        def __init__(self):
            super().__init__()
            self.wins = {20: {"title": "Sayfa - Opera", "pid": 200, "proc": "opera.exe", "enabled": True}}

        def is_enabled(self, h):
            return self.wins.get(h, {}).get("enabled", True)

        def post_close(self, h):
            self.posted.append(h)
            self.wins[20]["enabled"] = False
            self.wins[21] = {"title": "Sekmeler kapatılsın mı?", "pid": 200, "proc": "opera.exe", "enabled": True, "owner": 20}

        def owner_of(self, h):
            return self.wins.get(h, {}).get("owner", 0)

        def popup_of(self, h):
            return next((k for k, w in self.wins.items() if w.get("owner") == h and w.get("enabled", True)), 0)

    for protected in (True, False):
        with World(protected), patch("time.sleep"), patch.object(close_app, "_own_hwnds", lambda: set()), \
                patch.object(close_app, "VERIFY_SEC", 0.2):
            d = Dlg()
            close_app.close_app("opera", os_impl=d)
            check(f"protected={protected}: the confirm dialog's default button is pressed", d.presses == [21], str(d.presses))

    check("computer_eval.run has no game refusal", "anticheat" not in Path(computer_eval.__file__).read_text(encoding="utf-8"))


def main() -> int:
    script_checks()
    run_powershell_checks()
    launch_checks()
    winops_checks()
    close_checks()
    print(f"\n{len(FAILS)} FAIL" if FAILS else "\nall ok")
    for f in FAILS:
        print("  FAIL:", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
