"""Ambiguous windows in the hands layer (`tools/hands.py` resolve_window / aim / focus / windows, `tools/ui_tree.py`).

Seen live 2026-11-29: an app with TWO top-level windows of the same title (the real window plus an empty frame). The
helper MCP refused the title, the first-match lookup could pick the empty frame, a pid given to `focus` was taken for
a window handle, and a refused focus did not say who held it.

Fake Win32/UIA backend; no real window, no desktop access, no MCP process.
1. the on-screen window with content is chosen over an empty frame / a tool frame / a hidden twin / a minimised twin;
2. two equally real windows are listed (handle, pid, size, content hint), nothing is guessed, the helper is not called;
3. the helper gets an unambiguous pid (never the ambiguous title); a shared pid fronts the chosen window instead;
4. helper error text reaches the model whole (no .NET wrapper), with the matching windows listed;
5. `focus` by pid resolves the pid's real window; a refused focus names who holds the foreground;
6. `windows` gives the handles; the wrong-window typing guard is unchanged; the sibling ui_tree tools take `window`.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401

_TMP = Path(tempfile.mkdtemp(prefix="jarvis_test_hands_resolve_"))
os.environ["JARVIS_LOG_DIR"] = str(_TMP / "logs")
os.environ["JARVIS_USAGE_FILE"] = str(_TMP / "usage.json")

from tools import hands  # noqa: E402

hands._anticheat_refusal = lambda: ""   # never read the real machine's anti-cheat state (a running game would refuse input)
hands._anticheat_refusal_cached = lambda: ""   # the same for the reading INSIDE a running call (ui_tree chunks)

RESULTS: list[str] = []
FAILS: list[str] = []

TOOL = 0x80            # WS_EX_TOOLWINDOW
NOACT = 0x08000000     # WS_EX_NOACTIVATE


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class FakeBackend:
    """hwnd -> dict(title, pid, proc, rect, cls, visible, cloaked, iconic, owner, exstyle, content). z-order = dict order."""

    def __init__(self, wins, fg=None, refuse_focus=False):
        self.wins = wins
        self.fg = fg if fg is not None else next(iter(wins))
        self.refuse = refuse_focus
        self.activated: list = []
        self.content_calls: list = []

    def foreground(self): return self.fg
    def is_window(self, h): return h in self.wins
    def title(self, h): return self.wins[h]["title"] if h in self.wins else ""
    def pid(self, h): return self.wins[h]["pid"]
    def proc(self, pid): return next(w["proc"] for w in self.wins.values() if w["pid"] == pid)
    def rect(self, h): return self.wins[h]["rect"]
    def iconic(self, h): return self.wins[h].get("iconic", False)
    def top_windows(self): return list(self.wins)
    def root_of(self, h): return h
    def monitors(self): return [(0, 0, 1920, 1080, True)]
    def sleep(self, s): pass
    def focused(self, timeout=2.0): return ("", "", "")
    def window_at(self, x, y): return self.fg

    def facts(self, h):
        w = self.wins[h]
        return {"cls": w.get("cls", ""), "visible": w.get("visible", True), "cloaked": w.get("cloaked", False),
                "owner": w.get("owner", 0), "exstyle": w.get("exstyle", 0)}

    def content(self, h, timeout=1.5):
        self.content_calls.append(h)
        n = self.wins[h].get("content", 10)
        return (n, "WindowControl" if n >= 0 else "")

    def pid_windows(self, pid):
        return [h for h, w in self.wins.items() if w["pid"] == pid and w.get("visible", True)]

    def activate(self, h, aggressive=False):
        self.activated.append((h, aggressive))
        if not self.refuse:
            self.fg = h


def W(title, pid, proc="app.exe", rect=(100, 100, 1100, 800), **kw) -> dict:
    return {"title": title, "pid": pid, "proc": proc, "rect": rect, **kw}


def _raw_ok(calls, text="OK"):
    def raw(name, args):
        calls.append((name, dict(args)))
        return {"content": [{"type": "text", "text": text}], "isError": False}
    return raw


def _raw_err(calls, text):
    def raw(name, args):
        calls.append((name, dict(args)))
        return {"content": [{"type": "text", "text": text}], "isError": True}
    return raw


def _text(r) -> str:
    return r["content"][0]["text"]


# ----------------------------------------------------------------------------------------------- 1. real vs frame
def test_chooses_the_real_window() -> None:
    cases = {
        "empty frame (no UI content)": ({0x1: W("WhatsApp", 11, content=0), 0x2: W("WhatsApp", 22, content=19)}, 0x2),
        "tool/no-activate frame": ({0x1: W("WhatsApp", 11, content=9, exstyle=TOOL | NOACT),
                                    0x2: W("WhatsApp", 22, content=19)}, 0x2),
        "owned window": ({0x1: W("WhatsApp", 11, content=9, owner=0x99), 0x2: W("WhatsApp", 22, content=19)}, 0x2),
        "hidden twin": ({0x1: W("WhatsApp", 11, content=19, visible=False), 0x2: W("WhatsApp", 22, content=19)}, 0x2),
        "cloaked twin": ({0x1: W("WhatsApp", 11, content=19, cloaked=True), 0x2: W("WhatsApp", 22, content=19)}, 0x2),
        "zero-area twin": ({0x1: W("WhatsApp", 11, rect=(0, 0, 0, 0), content=19), 0x2: W("WhatsApp", 22, content=19)}, 0x2),
        "minimised twin": ({0x1: W("WhatsApp", 11, content=19, iconic=True, rect=(-32000, -32000, -31840, -31972)),
                            0x2: W("WhatsApp", 22, content=19)}, 0x2),
        "chosen even when the frame is in front": ({0x1: W("WhatsApp", 11, content=0), 0x2: W("WhatsApp", 22, content=19)}, 0x2),
    }
    for label, (wins, want) in cases.items():
        fb = FakeBackend(wins, fg=0x1)
        with patch.object(hands, "BACKEND", fb):
            res = hands.resolve_window("WhatsApp")
        check(f"resolve: {label} -> the real window", res.win is not None and res.win.hwnd == want and not res.ambiguous,
              str(res.win))
        check(f"resolve: {label} -> both candidates seen", len(res.cands) == 2)

    # an exact title beats substring matches; one match is not probed (no UIA walk for a unique window)
    fb = FakeBackend({0x1: W("(127) WhatsApp", 11, content=19), 0x2: W("WhatsApp", 22, content=19)})
    with patch.object(hands, "BACKEND", fb):
        res = hands.resolve_window("whatsapp")
    check("resolve: an exact title beats a substring match", res.win and res.win.hwnd == 0x2)
    fb = FakeBackend({0x1: W("Notepad", 11)})
    with patch.object(hands, "BACKEND", fb):
        res = hands.resolve_window("note")
    check("resolve: a unique match is not UIA-probed", res.win and not fb.content_calls)
    # handles and pids
    fb = FakeBackend({0x1: W("A", 11, content=0), 0x2: W("B", 11, content=5), 0x3: W("C", 33)})
    with patch.object(hands, "BACKEND", fb):
        by_handle = hands.resolve_window("0x3")
        by_int = hands.resolve_window(0x3)
        by_pid = hands.resolve_window(pid=11)
        none = hands.resolve_window("zzz")
    check("resolve: 0x handle and int handle", by_handle.win.hwnd == 0x3 and by_int.win.hwnd == 0x3)
    check("resolve: a pid with an empty and a real window -> the real one", by_pid.win and by_pid.win.hwnd == 0x2)
    check("resolve: no match is None, not a guess", none.win is None and not none.ambiguous)


# ----------------------------------------------------------------------------------------------- 2. tie is listed
def test_tie_is_listed() -> None:
    wins = {0x10: W("Untitled - Notepad", 100, "notepad.exe", content=12),
            0x20: W("Untitled - Notepad", 200, "notepad.exe", rect=(300, 300, 900, 700), content=12)}
    fb, calls = FakeBackend(wins, fg=0x10), []
    with patch.object(hands, "BACKEND", fb):
        res = hands.resolve_window("Notepad")
        check("tie: two equally real windows -> nothing chosen", res.win is None and res.ambiguous and len(res.tied) == 2)
        r = hands.run("ui_tree", {"window": "Notepad"}, _raw_ok(calls), available={"click", "ui_tree", "focus"})
        t = _text(r)
        check("tie: ui_tree is a failure that lists both with handle, pid, size and content",
              r["isError"] and "0x10" in t.lower() and "0x20" in t.lower() and "pid 100" in t and "pid 200" in t
              and "1000x700" in t and "600x400" in t and "12 öğe" in t, t)
        check("tie: the foreground one is marked", "önde" in t)
        check("tie: tells how to pick (handle) and says nothing was guessed", "window=0x" in t and "tahmin etmedim" in t, t)
        check("tie: the helper was NOT called", not calls, str(calls))
        for tool, a in (("find", {"text": "x", "window": "Notepad"}), ("tap", {"text": "x", "window": "Notepad"}),
                        ("focus", {"window": "Notepad"}), ("type", {"text": "a", "window": "Notepad"})):
            calls.clear()
            r = hands.run(tool, a, _raw_ok(calls))
            check(f"tie: {tool} lists, does not act", r["isError"] and "0x20" in _text(r).lower() and not calls, _text(r))
        # picking by handle resolves it
        calls.clear()
        r = hands.run("ui_tree", {"window": "0x20"}, _raw_ok(calls))
        check("tie: the handle picked from the list reaches the helper as its pid",
              not r["isError"] and calls and calls[0][1].get("pid") == 200 and "window" not in calls[0][1], str(calls))


# ----------------------------------------------------------------------------------------------- 3. helper address
def test_helper_gets_an_unambiguous_target() -> None:
    wins = {0x1: W("WhatsApp", 11, content=0, exstyle=TOOL | NOACT), 0x2: W("WhatsApp", 22, "wa.exe", content=19)}
    fb, calls = FakeBackend(wins, fg=0x1), []
    with patch.object(hands, "BACKEND", fb):
        r = hands.run("ui_tree", {"window": "WhatsApp", "depth": 8}, _raw_ok(calls, "TREE WhatsApp (19 elements)"))
    t = _text(r)
    check("aim: ui_tree gets pid of the real window, no title", calls[0][1] == {"pid": 22, "depth": 8}, str(calls))
    check("aim: the model is told which window was chosen among how many",
          "2 pencere eşleşti" in t and "0x2" in t and "0x1" in t and "TREE WhatsApp" in t and not r["isError"], t)
    for tool, a in (("find", {"text": "Ara", "window": "WhatsApp"}), ("tap", {"text": "Ara", "window": "WhatsApp"}),
                    ("wait", {"seconds": 2, "text": "Ara", "window": "WhatsApp"})):
        calls.clear()
        with patch.object(hands, "BACKEND", fb):
            hands.run(tool, dict(a), _raw_ok(calls))
        check(f"aim: {tool} gets the pid, text and other fields stay",
              calls and calls[0][1].get("pid") == 22 and "window" not in calls[0][1] and calls[0][1]["text"] == "Ara",
              str(calls))
    # by pid: a pid with two windows -> the real one's pid is handed over (same pid), unique -> unchanged
    calls.clear()
    with patch.object(hands, "BACKEND", fb):
        hands.run("ui_tree", {"pid": 22}, _raw_ok(calls))
    check("aim: a given pid stays that pid", calls and calls[0][1] == {"pid": 22}, str(calls))
    # no target / both given / blank wait: untouched
    calls.clear()
    with patch.object(hands, "BACKEND", fb):
        hands.run("ui_tree", {"depth": 3}, _raw_ok(calls))
        hands.run("wait", {"seconds": 1}, _raw_ok(calls))
        hands.run("ui_tree", {"window": "WhatsApp", "pid": 22}, _raw_ok(calls))
    check("aim: no target / plain wait / both given are forwarded unchanged",
          calls[0][1] == {"depth": 3} and calls[1][1] == {"seconds": 1} and calls[2][1] == {"window": "WhatsApp", "pid": 22},
          str(calls))
    # unknown title -> the helper is still asked (it may know it); its failure then lists the open windows
    calls.clear()
    with patch.object(hands, "BACKEND", fb):
        r = hands.run("ui_tree", {"window": "Yok Böyle"}, _raw_err(calls, "ERROR no window title contains Yok Böyle"))
    check("aim: unknown title is forwarded and the failure lists the open windows",
          calls and calls[0][1] == {"window": "Yok Böyle"} and r["isError"] and "[pencereler]" in _text(r)
          and "0x2" in _text(r).lower(), _text(r))

    # shared pid: the chosen window is not the one a by-pid lookup lands on -> front it, helper reads the foreground
    wins = {0x1: W("Docs", 50, content=0, exstyle=NOACT), 0x2: W("Docs", 50, content=19)}
    fb, calls = FakeBackend(wins, fg=0x1), []
    with patch.object(hands, "BACKEND", fb):
        r = hands.run("ui_tree", {"window": "Docs"}, _raw_ok(calls))
    check("shared pid: the chosen window is fronted, verified, and no target is passed on",
          fb.fg == 0x2 and calls and calls[0][1] == {} and "öne alındı" in _text(r), f"{calls} {_text(r)}")
    fb = FakeBackend(wins, fg=0x1, refuse_focus=True)
    calls.clear()
    with patch.object(hands, "BACKEND", fb):
        r = hands.run("ui_tree", {"window": "Docs"}, _raw_ok(calls))
    check("shared pid + focus refused: a failure naming the holder, helper not called",
          r["isError"] and not calls and "önde hâlâ" in _text(r), _text(r))


# ----------------------------------------------------------------------------------------------- 4. error text
def test_helper_errors_pass_whole() -> None:
    long_msg = ('ERROR Exception calling "ForTitle" with "1" argument(s): "multiple windows match the title; '
                'use a pid or a more specific title"')
    wins = {0x1: W("Docs", 50, content=19), 0x7: W("Notes", 70, content=9)}
    fb, calls = FakeBackend(wins), []
    with patch.object(hands, "BACKEND", fb):
        r = hands.run("find", {"text": "x"}, _raw_err(calls, long_msg), available={"find", "click"})
        t = _text(r)
        check("error: the whole message is there, after the colon too",
              "multiple windows match the title; use a pid or a more specific title" in t, t)
        check("error: the .NET call wrapper and the quotes are gone",
              'Exception calling' not in t and 'title"' not in t, t)
        check("error: still an error with the alternatives", r["isError"] and "[seçenekler]" in t)
        r = hands.run("ui_tree", {"window": "Nothing"}, _raw_err(calls, "ERROR no window title contains Nothing"))
        check("error: a failed by-window call lists the open windows with handles",
              "[pencereler]" in _text(r) and "0x1" in _text(r).lower() and "0x7" in _text(r).lower(), _text(r))
    check("clean_error: plain text unchanged", hands.clean_error("ERROR no control is named like \"x\"")
          == "ERROR no control is named like \"x\"")
    check("clean_error: multi-line message keeps every line",
          hands.clean_error('ERROR Exception calling "A" with "2" argument(s): "a\nb\nc"').endswith("a\nb\nc"))


# ----------------------------------------------------------------------------------------------- 5. focus
def test_focus() -> None:
    search = W("Arama", 900, "SearchHost.exe", rect=(300, 100, 1100, 900), cls="Windows.UI.Core.CoreWindow", content=30)
    wins = {0x5: search, 0x1: W("WhatsApp", 11, "wa.exe", content=0, exstyle=TOOL | NOACT),
            0x2: W("WhatsApp", 22, "wa.exe", content=19)}
    fb, calls = FakeBackend(wins, fg=0x5, refuse_focus=True), []
    with patch.object(hands, "BACKEND", fb):
        r = hands.run("focus", {"pid": 11}, _raw_ok(calls), available={"focus", "click"})
        t = _text(r)
        check("focus by pid is resolved here (a pid is not a handle), the helper is not asked", not calls, t)
        check("focus refused: names the window that holds the foreground (title, process, pid, class)",
              r["isError"] and "«Arama»" in t and "SearchHost.exe" in t and "pid 900" in t
              and "Windows.UI.Core.CoreWindow" in t, t)
        check("focus refused on a frame: says the target cannot take activation", "çerçeve/araç penceresi" in t, t)
        check("focus refused: the aggressive path was tried", any(a for _, a in fb.activated))
        calls.clear()
        r = hands.run("focus", {"window": "WhatsApp"}, _raw_ok(calls))
        t = _text(r)
        check("focus by title: the real window is the one tried, the blocker named",
              fb.activated[-1][0] == 0x2 and "SearchHost.exe" in t and r["isError"], f"{fb.activated} {t}")
    fb = FakeBackend(wins, fg=0x5)
    with patch.object(hands, "BACKEND", fb):
        hands.remember(None)
        r = hands.run("focus", {"window": "WhatsApp"}, _raw_ok(calls))
        check("focus by title succeeds on the real window", not r["isError"] and fb.fg == 0x2 and "FOCUSED" in _text(r), _text(r))
        fb.fg = 0x5
        r = hands.run("focus", {"pid": 22}, _raw_ok(calls))
        check("focus by pid succeeds on that pid's window", not r["isError"] and fb.fg == 0x2, _text(r))
        r = hands.run("focus", {}, _raw_ok(calls))
        check("focus without target: a structured failure", r["isError"] and "window veya pid" in _text(r))
        calls.clear()
        r = hands.run("focus", {"pid": 4242}, _raw_err(calls, "ERROR process 4242 has no window"))
        check("focus of an unknown pid is still left to the helper", calls and calls[0][1] == {"pid": 4242}, str(calls))


# ----------------------------------------------------------------------------------------------- 6. rest
def test_windows_listing_guard_schema() -> None:
    wins = {0x10: W("Claude", 100, "claude.exe"), 0x20: W("Notepad", 200, "notepad.exe"), 0x30: W("Notepad", 300, "notepad.exe")}
    fb, calls = FakeBackend(wins, fg=0x10), []
    with patch.object(hands, "BACKEND", fb):
        r = hands.run("windows", {}, _raw_ok(calls, '[{"pid":100,"title":"Claude"}]'))
        t = _text(r)
        check("windows: the helper's list is kept and every window gains its handle",
              '"pid":100' in t and "0x10" in t.lower() and "0x20" in t.lower() and "0x30" in t.lower(), t)
        check("windows: same-title windows are flagged", t.count("aynı başlıkta 2 pencere") == 2, t)
        check("windows: no UIA walk for a plain listing", not fb.content_calls)
        r = hands.run("windows", {}, _raw_err(calls, "ERROR backend failed"))
        check("windows: a helper failure still gives the handles", r["isError"] and "0x20" in _text(r).lower())

        # the wrong-window typing guard (it protected Eray's input) is unchanged
        hands.remember(hands.win_of(0x20))
        fb.fg = 0x10
        calls.clear()
        r = hands.run("type", {"text": "x"}, _raw_ok(calls))
        check("guard: typing into a foreign foreground window is still refused", r["isError"] and not calls
              and "klavye girdisi yanlış pencereye" in _text(r), _text(r))
        r = hands.run("type", {"text": "x", "window": "0x20"}, _raw_ok(calls))
        check("guard: with `window=<handle>` the same typing goes through and fronts it",
              not r["isError"] and fb.fg == 0x20 and calls and "window" not in calls[0][1], _text(r))
        r = hands.run("type", {"text": "x", "window": "Notepad"}, _raw_ok(calls))
        check("guard: an ambiguous `window` title refuses the typing and lists the windows",
              r["isError"] and "YAPILMADI" in _text(r) and "0x30" in _text(r).lower(), _text(r))
        hands.remember(None)
        # read_text window= with a tie
        r = hands.run("read_text", {"window": "Notepad"}, _raw_ok(calls))
        check("read_text: an ambiguous window title lists instead of reading the first", r["isError"] and "0x30" in _text(r).lower())

    sch = hands.schema_with_window([
        {"name": "ui_tree", "inputSchema": {"type": "object", "properties": {"window": {"type": "string"}, "pid": {"type": "integer"}}}},
        {"name": "focus", "inputSchema": {"type": "object", "properties": {"window": {"type": "string"}}}}])
    check("schema: ui_tree / focus `window` says title or 0x handle",
          all("0x handle" in s["inputSchema"]["properties"]["window"]["description"] for s in sch)
          and "pid" in sch[0]["inputSchema"]["properties"])


def test_sibling_ui_tree_tools() -> None:
    from tools import ui_tree

    class FakeCtl:
        def __init__(self, h): self.h = h

    class FakeAuto:
        def __init__(self): self.handles = []
        def GetForegroundControl(self): return FakeCtl(-1)
        def ControlFromHandle(self, h):
            self.handles.append(h)
            return FakeCtl(h)

    wins = {0x1: W("WhatsApp", 11, content=0, exstyle=TOOL | NOACT), 0x2: W("WhatsApp", 22, content=19),
            0x3: W("Notes", 33, content=5), 0x4: W("Notes", 34, content=5)}
    fb, fa = FakeBackend(wins, fg=0x3), FakeAuto()
    with patch.object(hands, "BACKEND", fb), patch.object(ui_tree, "auto", fa):
        ctl, err = ui_tree._root_control("WhatsApp")
        check("ui_tree tools: `window` resolves to the real window's control", ctl.h == 0x2 and not err and fb.fg == 0x3,
              f"{ctl and ctl.h} {err}")
        ctl, err = ui_tree._root_control("")
        check("ui_tree tools: no window = the foreground control (unchanged)", ctl.h == -1 and not err)
        ctl, err = ui_tree._root_control("Notes")
        check("ui_tree tools: an ambiguous window is listed, no control returned",
              ctl is None and "0x3" in err.lower() and "0x4" in err.lower(), err)
        ctl, err = ui_tree._root_control("yok")
        check("ui_tree tools: an unknown window says so and lists the open ones", ctl is None and "bulunamadı" in err and "[pencereler]" in err)
        ctl, err = ui_tree._root_control("WhatsApp", need_front=True)
        check("ui_tree tools: a window that gets input is fronted and verified first", ctl.h == 0x2 and fb.fg == 0x2, err)
        fb.fg, fb.refuse = 0x3, True
        ctl, err = ui_tree._root_control("WhatsApp", need_front=True)
        check("ui_tree tools: focus refused -> nothing is typed or clicked, the holder is named",
              ctl is None and "YAPILMADI" in err and "önde hâlâ" in err, err)
        out = ui_tree.type_into_ui_element("Ara", "merhaba", window="WhatsApp")
        check("type_into_ui_element: stops with the same refusal", out.startswith("YAPILMADI") or "YAPILMADI" in out, out)
        out = ui_tree.click_ui_element("Ara", window="Notes")
        check("click_ui_element: an ambiguous window is listed, no click", "0x4" in out.lower() and "tahmin etmedim" in out, out)
        out = ui_tree.inspect_ui_tree(window="Notes")
        check("inspect_ui_tree: an ambiguous window is listed", "0x3" in out.lower() and "tahmin etmedim" in out, out)


def test_ui_tree_tools_expose_window() -> None:
    """2026-12-05: `window=` reaches the model (schema) and reaches the implementation (pass-through)."""
    from types import SimpleNamespace

    from core import brain_exec
    from core.arac import kayit
    from tools import ui_tree

    for name in ("inspect_ui_tree", "click_ui_element", "type_into_ui_element"):
        props = kayit.get(name).sema["properties"]
        check(f"{name}: schema exposes an optional `window` (never required)",
              props.get("window", {}).get("type") == "string"
              and "window" not in (kayit.get(name).sema.get("required") or []), str(list(props)))
    seen = {}
    fakes = {"inspect_ui_tree": lambda **kw: seen.setdefault("inspect", kw) and "ok",
             "click_ui_element": lambda **kw: seen.setdefault("click", kw) and "ok",
             "type_into_ui_element": lambda **kw: seen.setdefault("type", kw) and "ok"}
    run = brain_exec.ToolExecutorMixin._dispatch_legacy
    with patch.object(ui_tree, "inspect_ui_tree", fakes["inspect_ui_tree"]),             patch.object(ui_tree, "click_ui_element", fakes["click_ui_element"]),             patch.object(ui_tree, "type_into_ui_element", fakes["type_into_ui_element"]):
        run(SimpleNamespace(), "inspect_ui_tree", {"max_items": 9, "window": "0x2A"})
        run(SimpleNamespace(), "click_ui_element", {"target_name": "Ara", "window": "WhatsApp"})
        run(SimpleNamespace(), "type_into_ui_element", {"target_name": "Ara", "text": "x", "window": "WhatsApp"})
        run(SimpleNamespace(), "click_ui_element", {"target_name": "Ara"})
    check("pass-through: inspect_ui_tree gets the window", seen.get("inspect", {}).get("window") == "0x2A", str(seen))
    check("pass-through: click / type get the window", seen["click"]["window"] in ("WhatsApp", "")
          and seen["type"]["window"] == "WhatsApp", str(seen))


def main() -> int:
    for fn in (test_chooses_the_real_window, test_tie_is_listed, test_helper_gets_an_unambiguous_target,
               test_helper_errors_pass_whole, test_focus, test_windows_listing_guard_schema, test_sibling_ui_tree_tools,
               test_ui_tree_tools_expose_window):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} ran without raising", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
