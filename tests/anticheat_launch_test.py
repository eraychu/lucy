"""The anti-cheat HARD LIMIT beyond the input senders (PLAY_LOOP_DESIGN AM-1; senders: `tests/anticheat_senders_test.py`).

While a kernel-anti-cheat-protected game runs:
1. `run_powershell` / `proc_handles.start`: a script that would send synthetic input, move or clip the cursor or force the
   foreground is refused (the anticheat fact line + the reason); every other script runs as before.
2. Launches (`tools/local.py` `_startfile` / `_launch_browser` / `_open_file_in_browser`, `tools/apps.py` `launch_verified`)
   still launch, but WITHOUT activation (`os.startfile(show_cmd=SW_SHOWNOACTIVATE)`, STARTUPINFO wShowWindow), are never
   fronted, and the result says honestly what could not be confirmed and what happened to the foreground.
3. `tools/desk_control.py` `WinOps.show` sends no activating ShowWindow command (restore / show -> NOACTIVATE, minimize ->
   MINNOACTIVE, maximize not sent); the game's own window is never closed / moved / minimized; `tools/close_app.py` never
   closes or kills the game's window nor presses a confirm dialog's default button (a key message); `tools/computer_eval.py`
   does not run.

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


NAME = GAME_PROC
LINE = ac.refusal_line(NAME)


# ----------------------------------------------------------------------------- 1. scripts
def script_checks() -> None:
    print("scripts: perception/anticheat.py script_input_marker / script_refusal")
    bad = {
        "SendKeys": "[void][System.Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms'); "
                    "[System.Windows.Forms.SendKeys]::SendWait('a')",
        "WScript SendKeys": "$w = New-Object -ComObject WScript.Shell; $w.SendKeys('{ENTER}')",
        "AppActivate": "(New-Object -ComObject WScript.Shell).AppActivate('Notepad')",
        "Add-Type SetCursorPos": 'Add-Type -MemberDefinition \'[DllImport("user32.dll")] public static extern bool '
                                 'SetCursorPos(int x,int y);\' -Name W -Namespace N; [N.W]::SetCursorPos(5,5)',
        "mouse_event": "[N.W]::mouse_event(2,0,0,0,0)",
        "keybd_event": "[N.W]::keybd_event(0x41,0,0,0)",
        "SendInput": "[N.W]::SendInput(1, $i, 28)",
        "Cursor position": "[System.Windows.Forms.Cursor]::Position = New-Object System.Drawing.Point(10,10)",
        "Cursor via Windows.Forms": "[Windows.Forms.Cursor]::Clip = $r",
        "SetForegroundWindow": "[N.W]::SetForegroundWindow((Get-Process notepad).MainWindowHandle)",
        "split string": "$m = 'Send'+'Keys'; [System.Windows.Forms.$m]::SendWait('a')",
        "backtick": "[System.Windows.Forms.S`endKeys]::SendWait('a')",
        "spaced": "[System.Windows.Forms. Send Keys]::SendWait('a')",
        "nircmd": "nircmd.exe sendkeypress ctrl+v",
        "autohotkey": "Start-Process AutoHotkey.exe script.ahk",
        "pyautogui": "python -c \"import pyautogui; pyautogui.click(1,1)\"",
        "PostMessage WM_KEYDOWN": "[N.W]::PostMessage($h, 0x100, 0x41, 0)",
        "SendMessage WM_CHAR": "[N.W]::SendMessage($h, WM_CHAR, 65, 0)",
        "encoded command": "powershell -enc " + "QQBBAEEAQQBBAEEAQQBBAEEAQQBBAEEAQQBBAEEAQQBB",
        "decode + iex": "iex ([System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($s)))",
    }
    for label, text in bad.items():
        check(f"marker found: {label}", bool(ac.script_input_marker(text)), text)
    good = {
        "process list": "Get-Process | Sort-Object CPU -Descending | Select-Object -First 5",
        "dir": "Get-ChildItem C:\\Users -Recurse -Filter *.txt",
        "start notepad": "Start-Process notepad.exe",
        "encoding switch is not -enc": "Get-Content a.txt | Set-Content b.txt -Encoding UTF8",
        "shortcut via WScript.Shell": "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('a.lnk'); $s.Save()",
        "SendMessage without a key kind": "[N.W]::SendMessage(0xFFFF, 0x0112, 0xF170, 2)",
        "text with a number": "Write-Output 'index 256'",
        "empty": "   ",
    }
    for label, text in good.items():
        check(f"no marker: {label}", ac.script_input_marker(text) == "", ac.script_input_marker(text))

    with World(True):
        r = ac.script_refusal("[System.Windows.Forms.SendKeys]::SendWait('a')")
        check("protected: a SendKeys script gets the fact line + the reason", r.startswith(LINE) and "sendkeys" in r.lower(), r)
        check("protected: a harmless script is not refused", ac.script_refusal("Get-Date") == "")
    with World(False):
        check("clear: a SendKeys script is not refused here", ac.script_refusal("[System.Windows.Forms.SendKeys]::SendWait('a')") == "")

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
        with World(True):
            r = local.run_powershell("[System.Windows.Forms.SendKeys]::SendWait('{ENTER}')")
            check("protected: a SendKeys script returns the refusal and is never started", r.startswith(LINE) and calls == [], f"{r!r} {calls}")
            r = local.run_powershell("Set-Cursor; [Windows.Forms.Cursor]::Position = $p")
            check("protected: a cursor-moving script is refused", r.startswith(LINE) and calls == [], r)
            r = local.run_powershell("Get-Date")
            check("protected: a script without markers still runs", "OK" in r and len(calls) == 1, f"{r!r} {calls}")
        calls.clear()
        with World(False):
            r = local.run_powershell("[System.Windows.Forms.SendKeys]::SendWait('{ENTER}')")
            check("clear: the same script runs as before", "OK" in r and len(calls) == 1, f"{r!r} {calls}")

    # the job layer is a second net (every caller of `proc_handles.start`): no process is created
    def no_popen(*a, **k):
        raise AssertionError("a process was created")

    with patch.object(proc_handles.subprocess, "Popen", no_popen), World(True):
        job = proc_handles.start(["powershell", "-Command", "$w.SendKeys('a')"], cwd=str(ROOT), label="t")
        check("protected: proc_handles.start does not start a SendKeys command (FAILED + the refusal)",
              job.state == proc_handles.FAILED and job.reason.startswith(LINE), f"{job.state} {job.reason}")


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
    with World(True):
        res = [ops.show(1, 9), ops.show(1, 1), ops.show(1, 5), ops.show(1, 10), ops.show(1, 6), ops.show(1, 7), ops.show(1, 3)]
        check("protected: restore / shownormal / show / default -> SHOWNOACTIVATE; minimize -> MINNOACTIVE; MINNOACTIVE kept",
              ops.u.shown == [(1, 4), (1, 4), (1, 4), (1, 4), (1, 7), (1, 7)], str(ops.u.shown))
        check("protected: maximize is NOT sent and the answer is the refusal with the reason",
              (1, 3) not in ops.u.shown and res[6].startswith(LINE) and "etkinleştirir" in res[6] and res[:6] == [""] * 6, str(res))
    ops.u.shown.clear()
    with World(False):
        for c in (9, 3, 6, 1):
            check(f"clear: ShowWindow {c} is sent unchanged", ops.show(2, c) == "" and ops.u.shown[-1] == (2, c), str(ops.u.shown))

    # a window of the game is never touched by the hands
    game = types.SimpleNamespace(hwnd=0x10, title="VALORANT", pid=9, proc=GAME_PROC)
    other = types.SimpleNamespace(hwnd=0x11, title="Notepad", pid=10, proc="notepad.exe")
    with World(True), patch.object(dc, "_is_own", lambda w: False):
        check("protected: _refused(game window) says why and names the process", "korumalı oyunun penceresi" in dc._refused(game)
              and GAME_PROC in dc._refused(game), dc._refused(game))
        check("protected: _refused(notepad) is empty", dc._refused(other) == "")

        class Boom:
            def __getattr__(self, n):
                raise AssertionError(f"the game window was touched ({n})")

        saved = dc.CLOSE_IMPL
        dc.CLOSE_IMPL = Boom()
        try:
            with patch.object(dc, "_resolve", lambda a: dc._Target(game)):
                r = dc._close({}, "close")
                r2 = dc._change_state({}, 6, ("minimized",), "KÜÇÜLTÜLMÜŞ", "KÜÇÜLTÜLDÜ", "minimize")
        finally:
            dc.CLOSE_IMPL = saved
        check("protected: window_control close on the game window is refused, nothing posted", r.startswith("YAPILMADI") and "korumalı oyun" in r, r)
        check("protected: window_control minimize on the game window is refused", r2.startswith("YAPILMADI"), r2)
        wins = [game, other]
        with patch.object(dc, "_real_windows", lambda: wins), patch.object(dc.OPS, "state", lambda h: "normal", create=True), \
                patch.object(dc.OPS, "show", lambda h, c: (shown_log.append((h, c)) or ""), create=True), \
                patch("time.sleep"):
            shown_log: list = []
            dc._show_desktop({})
            check("protected: show_desktop leaves the game window alone", [h for h, _c in shown_log] == [0x11], str(shown_log))
    with World(False), patch.object(dc, "_is_own", lambda w: False):
        check("clear: nothing is refused", dc._refused(game) == "")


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
    with World(True), patch("time.sleep"), patch.object(close_app, "_own_hwnds", lambda: set()):
        o = FakeOS()
        r = close_app.close_app("x", os_impl=o)
        check("protected: the game's window is not closed; the other window is",
              o.posted == [11] and 10 in o.wins, f"{o.posted} {r}")
        check("protected: the result names what was left alone", "Korumalı oyunun penceresine" in r and "x match" in r, r)
        o = FakeOS()
        del o.wins[11]
        r = close_app.close_app("x", force=True, os_impl=o)
        check("protected: only the game window matches -> refusal, nothing posted, nothing killed",
              r.startswith("YAPILMADI") and "korumalı oyunun penceresi" in r and o.posted == [], r)
    with World(False), patch("time.sleep"), patch.object(close_app, "_own_hwnds", lambda: set()):
        o = FakeOS()
        r = close_app.close_app("x", os_impl=o)
        check("clear: both windows are closed as before, no game note", sorted(o.posted) == [10, 11] and "Korumalı" not in r, f"{o.posted} {r}")

    # confirm dialog: the default button (a key message) is not pressed while the game runs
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

        def press_default(self, h):
            self.presses.append(h)

    with World(True), patch("time.sleep"), patch.object(close_app, "_own_hwnds", lambda: set()), patch.object(close_app, "VERIFY_SEC", 0.2):
        d = Dlg()
        r = close_app.close_app("opera", os_impl=d)
        check("protected: no default-button key message is posted to a browser's confirm dialog",
              d.presses == [] and "tuş iletisi göndermedim" in r and r.startswith("DOĞRULANAMADI"), f"{d.presses} {r}")
    with World(False), patch("time.sleep"), patch.object(close_app, "_own_hwnds", lambda: set()), patch.object(close_app, "VERIFY_SEC", 0.2):
        d = Dlg()
        close_app.close_app("opera", os_impl=d)
        check("clear: the default button is pressed as before", d.presses == [21], str(d.presses))

    with World(True), patch("builtins.print") as pr:
        rc = computer_eval.run([], save=False)
        printed = str(pr.call_args_list)
    check("protected: computer_eval.run does not run (returns 2 with the refusal)", rc == 2 and LINE in printed, printed)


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
