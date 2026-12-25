"""Hands that report what they did (`tools/hands.py`, apps open hook, observer notes, is_error, metrics split).

Fake Win32/UIA backend; no real window, no desktop access, no MCP process.
1. open: the new window is fronted and VERIFIED, refusal is told; 2. type with/without a target window;
3. wrong foreground detected; 4. second-monitor pointer math; 5. structured failure; 6. is_error in the adapter;
7. observer note on the next tool result; 8. metrics split (uncached / cache read / cache write / output / $).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401

_TMP = Path(tempfile.mkdtemp(prefix="jarvis_test_hands_"))
os.environ["JARVIS_LOG_DIR"] = str(_TMP / "logs")
os.environ["JARVIS_USAGE_FILE"] = str(_TMP / "usage.json")

from tools import hands  # noqa: E402


RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class FakeBackend:
    """Two monitors: primary 1920x1032 at the origin, a second one LEFT of it (negative x), like the live desk."""

    def __init__(self, refuse_focus=False):
        self.wins = {0x10: ("Claude", 100, "claude.exe", (100, 100, 900, 700)),
                     0x20: ("Adsız - Not Defteri", 200, "notepad.exe", (-1000, -400, -100, 400))}
        self.fg = 0x10
        self.refuse = refuse_focus
        self.activated: list = []
        self.cursor = (0, 0)
        self.mouse_calls: list = []
        self.value = ""
        self.focus_info = ("Metin düzenleyici", "DocumentControl")
        self.log: list = []

    def foreground(self): return self.fg
    def is_window(self, h): return h in self.wins
    def title(self, h): return self.wins[h][0] if h in self.wins else ""
    def pid(self, h): return self.wins[h][1]
    def proc(self, pid): return next(w[2] for w in self.wins.values() if w[1] == pid)
    def rect(self, h): return self.wins[h][3]
    def iconic(self, h): return False
    def top_windows(self): return list(self.wins)
    def root_of(self, h): return h
    def window_at(self, x, y): return 0x20 if x < 0 else 0x10
    def sleep(self, s): pass

    def monitors(self):
        return [(0, 0, 1920, 1032, True), (-1080, -545, 0, 1327, False)]

    def activate(self, h, aggressive=False):
        self.activated.append((h, aggressive))
        self.log.append(("activate", h))
        if not self.refuse:
            self.fg = h

    def focused(self, timeout=2.0):
        return (self.focus_info[0], self.focus_info[1], self.value)

    def set_cursor(self, x, y):
        self.cursor = (x, y)
        return self.cursor

    def mouse(self, flags, data=0):
        self.mouse_calls.append((flags, data))


def _raw_ok(calls, text="TYPED 14 chars"):
    def raw(name, args):
        calls.append((name, dict(args)))
        return {"content": [{"type": "text", "text": text}], "isError": False}
    return raw


def test_open_front() -> None:
    from tools import apps
    from tools.apps import Aday

    for refuse in (False, True):
        fb = FakeBackend(refuse_focus=refuse)
        w = {0x10: "Claude"}
        after = {0x10: "Claude", 0x20: "Adsız - Not Defteri"}
        seq = iter([dict(w)] + [dict(after)] * 50)
        with patch.object(hands, "BACKEND", fb), \
                patch.object(apps, "_windows", lambda: next(seq)), patch.object(apps, "_pids", lambda: set()), \
                patch.object(apps, "_foreground", lambda: fb.title(fb.fg)), \
                patch.object(apps, "VERIFY_SEC", 0.3), patch.object(apps, "_POLL_SEC", 0.01):
            r = apps.launch_verified(Aday("Not Defteri", "baslat", "Notepad!App"), starter=lambda a: None)
        if not refuse:
            check("open: new window is in front, verified, with monitor + handle",
                  "doğrulandı: yeni pencere" in r and "önde: «Adsız - Not Defteri» (notepad.exe, 0x20, monitör 1)" in r, r)
            check("open: foreground really is the new window", fb.fg == 0x20)
        else:
            check("open: refused focus is told plainly, with who kept it",
                  "ÖNE GETİRİLEMEDİ" in r and "önde hâlâ «Claude»" in r, r)
            check("open: refusal retried with the aggressive path", any(a for _, a in fb.activated))


def test_type_reports_window() -> None:
    fb, calls = FakeBackend(), []
    hands.remember(None)
    fb.value = "Lucy buradaydı"
    with patch.object(hands, "BACKEND", fb):
        hands.remember(None)
        r = hands.run("type", {"text": "Lucy buradaydı"}, _raw_ok(calls))
        t = r["content"][0]["text"]
        check("type without target: says which window it acted on", "önde: «Claude» (claude.exe, 0x10, monitör 0)" in t, t)
        check("type: reads the value back and says the text is in it", "değer: «Lucy buradaydı»" in t and "değerde: evet" in t, t)
        check("type: result not an error", r["isError"] is False)

        calls.clear()
        fb.fg = 0x10
        r = hands.run("type", {"text": "Lucy buradaydı", "window": "Not Defteri"}, _raw_ok(calls))
        t = r["content"][0]["text"]
        check("type with target: focused first, verified, then typed", fb.log[-1] == ("activate", 0x20) and fb.fg == 0x20)
        check("type with target: `window` is not forwarded to the MCP", calls and "window" not in calls[0][1], str(calls))
        check("type with target: result names the target window", "önde: «Adsız - Not Defteri» (notepad.exe, 0x20, monitör 1)" in t, t)

        calls.clear()
        fb.refuse = True
        fb.fg = 0x10
        r = hands.run("type", {"text": "x", "window": "Not Defteri"}, _raw_ok(calls), available={"tap", "find", "focus", "click"})
        t = r["content"][0]["text"]
        check("type, focus refused: nothing typed, error flagged", not calls and r["isError"] is True, t)
        check("failure states what failed + the current state", "YAPILMADI" in t and "önde: «Claude»" in t, t)
        check("failure lists the other tool families that exist",
              "[seçenekler]" in t and "tap/find" in t and "focus" in t, t)
        check("failure does not advise the failed family", "type/press:" not in t.split("[seçenekler]")[1], t)


def test_wrong_foreground() -> None:
    fb, calls = FakeBackend(), []
    with patch.object(hands, "BACKEND", fb):
        hands.remember(hands.win_of(0x20))      # the previous step opened Notepad ...
        fb.fg = 0x10                              # ... but Claude kept focus
        r = hands.run("press", {"keys": "ctrl+a"}, _raw_ok(calls, "PRESSED ctrl+a"))
        t = r["content"][0]["text"]
        check("wrong foreground is stated plainly", "DİKKAT: önceki adımın penceresi «Adsız - Not Defteri» önde değil" in t, t)
        check("keyboard without window into a foreign foreground: refused, nothing sent, both windows named",
              r["isError"] is True and not calls and "YAPILMADI" in t and "önde «Claude»" in t
              and "«Adsız - Not Defteri»" in t and "window=" in t, t)
        r = hands.run("type", {"text": "x"}, _raw_ok(calls))
        check("type is guarded the same way", r["isError"] is True and not calls)
        r = hands.run("click", {"x": 500, "y": 100}, _raw_ok(calls, "CLICKED"))
        check("click is unaffected (it names its point)", r["isError"] is False and calls and calls[0][0] == "click")
        calls.clear()
        r = hands.run("press", {"keys": "ctrl+a", "window": "Not Defteri"}, _raw_ok(calls, "PRESSED ctrl+a"))
        check("explicit window overrides the guard", r["isError"] is False and calls)
        calls.clear()
        fb.fg = 0x10
        hands.remember(None)
        r = hands.run("press", {"keys": "ctrl+a"}, _raw_ok(calls, "PRESSED ctrl+a"))
        check("no previous window: unchanged", r["isError"] is False and calls)
        hands.remember(hands.win_of(0x20))
        fb.fg = 0x20
        r = hands.run("press", {"keys": "ctrl+a"}, _raw_ok(calls, "PRESSED ctrl+a"))
        check("no warning when the remembered window is in front", "DİKKAT" not in r["content"][0]["text"])
        # target given, focus drifts during the action
        class Drift(FakeBackend):
            def focused(self, timeout=2.0):
                self.fg = 0x10
                return ("", "", "")
        d = Drift()
        with patch.object(hands, "BACKEND", d):
            r = hands.run("press", {"keys": "Enter", "window": "Not Defteri"}, _raw_ok([], "PRESSED Enter"))
        check("focus drifting away from the target during the action is reported",
              "DİKKAT: eylem sırasında odak hedef pencereden" in r["content"][0]["text"], r["content"][0]["text"])
    hands.remember(None)


def test_second_monitor() -> None:
    fb, calls = FakeBackend(), []
    with patch.object(hands, "BACKEND", fb):
        check("point on the left monitor is off-primary", hands.off_primary({"x": -500, "y": 100}))
        check("point on primary is not", not hands.off_primary({"x": 500, "y": 100}))
        check("drag end off-primary counts", hands.off_primary({"x": 5, "y": 5, "to_x": -10, "to_y": 5}))
        r = hands.run("click", {"x": -500, "y": 100}, _raw_ok(calls, "x"))
        t = r["content"][0]["text"]
        check("negative-x click done locally at the exact virtual-desktop point",
              fb.cursor == (-500, 100) and (0x0002, 0) in fb.mouse_calls and (0x0004, 0) in fb.mouse_calls and not calls, t)
        check("click result says what is under the point", "noktanın altındaki pencere: «Adsız - Not Defteri»" in t, t)
        calls.clear()
        r = hands.run("click", {"x": 500, "y": 100}, _raw_ok(calls, "CLICKED"))
        check("primary click still goes to the MCP", calls and calls[0][0] == "click")
        r = hands.run("click", {"x": -5000, "y": 100}, _raw_ok(calls, "x"))
        check("point on no monitor is a structured failure listing the monitors",
              r["isError"] and "hiçbir monitörde değil" in r["content"][0]["text"] and "(-1080,-545)" in r["content"][0]["text"])
        fb.mouse_calls.clear()
        hands.run("click", {"x": -500, "y": 100, "button": "double"}, _raw_ok(calls, "x"))
        check("double click = two down/up pairs", fb.mouse_calls.count((0x0002, 0)) == 2)
        hands.run("scroll", {"notches": -3, "x": -500, "y": 100}, _raw_ok(calls, "x"))
        check("scroll wheel delta = notches * 120", (0x0800, -360) in fb.mouse_calls)


def test_failure_structure() -> None:
    fb = FakeBackend()
    with patch.object(hands, "BACKEND", fb):
        def boom(name, args):
            raise TimeoutError("MCP yanıt vermedi")
        r = hands.run("click", {"x": 5, "y": 5}, boom, available={"click", "tap", "type", "focus"})
        t = r["content"][0]["text"]
        check("transport failure → isError + state + alternatives",
              r["isError"] and "TimeoutError" in t and "önde:" in t and "tap" in t, t)
        r = hands.run("click", {"x": 5, "y": 5}, lambda n, a: {"content": [{"type": "text", "text": "REFUSED"}], "isError": True},
                      available={"click", "tap"})
        check("MCP isError result keeps the flag and gains the alternatives",
              r["isError"] and "REFUSED" in r["content"][0]["text"] and "[seçenekler]" in r["content"][0]["text"])
    sch = hands.schema_with_window([{"name": "type", "inputSchema": {"type": "object", "properties": {"text": {}}}},
                                    {"name": "find", "inputSchema": {"type": "object", "properties": {}}}])
    check("`window` is added to input tools only", "window" in sch[0]["inputSchema"]["properties"]
          and "window" not in sch[1]["inputSchema"]["properties"])


def test_is_error_adapter() -> None:
    from core.llm.providers.anthropic_provider import _tool_result

    bad = _tool_result({"role": "tool", "tool_call_id": "a", "content": "ARAÇ HATASI:\nclick başarısız"})
    ok = _tool_result({"role": "tool", "tool_call_id": "b", "content": "CLICKED left at (1, 2)"})
    blocked = _tool_result({"role": "tool", "tool_call_id": "c", "content": "YAPILMADI — x"})
    unv = _tool_result({"role": "tool", "tool_call_id": "d", "content": "DOĞRULANAMADI: x"})
    exp = _tool_result({"role": "tool", "tool_call_id": "e", "content": "fine", "is_error": True})
    check("failed text → is_error true", bad.get("is_error") is True, str(bad))
    check("success text → no is_error", "is_error" not in ok, str(ok))
    check("YAPILMADI → is_error", blocked.get("is_error") is True)
    check("DOĞRULANAMADI (unverified, not failed) → no is_error", "is_error" not in unv)
    check("explicit is_error wins", exp.get("is_error") is True)


def test_observer_note() -> None:
    from core import agent_events
    from core.agents import observer
    from core.brain_exec import ToolExecutorMixin

    tid = "hands-test-task"
    for _ in range(2):
        observer.on_event({"task_id": tid, "kind": "tool_started", "name": "click", "args": "{\"x\":1}"})
    first = observer.take_notes(tid)
    check("observer: repeat_loop reaches the model as a factual note", first.startswith("[gözlem:") and "repeat_loop" in first, first)
    check("observer: each anomaly delivered once", observer.take_notes(tid) == "")

    class Fake:
        _agent_task_id = tid2 = "hands-test-task-2"

        def _execute_tool_inner(self, *a, **k):
            return "CLICKED"

    for _ in range(2):
        observer.on_event({"task_id": Fake._agent_task_id, "kind": "tool_started", "name": "type", "args": "t"})
    out = ToolExecutorMixin._execute_tool(Fake(), "type", {"text": "t"})
    check("brain_exec appends the note to the tool result", out.startswith("CLICKED\n[gözlem:") and "repeat_loop" in out, out)
    _ = agent_events


def test_metrics_split() -> None:
    from core import metrics

    metrics.USAGE_PATH = _TMP / "usage.json"
    metrics.TURN_LOG = _TMP / "logs" / "metrics.jsonl"
    metrics.LOG_DIR = _TMP / "logs"
    metrics._usage = {"days": {}}
    metrics.begin_turn("test turn")
    usage = {"prompt_tokens": 1000, "completion_tokens": 50, "prompt_cache_hit_tokens": 700,
             "cache_write_5m_tokens": 200, "cache_write_1h_tokens": 0}
    metrics.record_llm("anthropic", "chat", usage)
    metrics.record_cost("claude-sonnet-5-5", 0.0123)
    metrics.record_llm("anthropic", "chat", {"prompt_tokens": 500, "completion_tokens": 10, "prompt_cache_hit_tokens": 500})
    metrics.record_cost("claude-sonnet-5-5", 0.001)
    metrics.end_turn()
    row = json.loads((_TMP / "logs" / "metrics.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    check("turn split sums uncached / read / write / out",
          row["token_ayrim"] == {"uncached": 100, "cache_read": 1200, "cache_write": 200, "out": 60}, str(row["token_ayrim"]))
    check("turn $ recorded", abs(row["usd"] - 0.0133) < 1e-9, str(row["usd"]))
    check("per-call rows carry their own split and $",
          len(row["çağrılar"]) == 2 and row["çağrılar"][0]["usd"] == 0.0123 and row["çağrılar"][0]["cache_write"] == 200)
    check("old totals unchanged (token = prompt + out)", row["token"] == 1000 + 50 + 500 + 10)
    day = metrics._day()
    check("per-purpose split in usage.json", day["amaç_ayrım"]["chat"]["cache_read"] == 1200 and day["amaç_ayrım"]["chat"]["n"] == 2)
    check("old fields intact: maliyet.toplam_usd + amaç", abs(day["maliyet"]["toplam_usd"] - 0.0133) < 1e-9 and day["amaç"]["chat"] == 1560)
    check("provider cache_write counted", day["anthropic"]["cache_write"] == 200 and day["anthropic"]["cached"] == 1200)


def test_type_before_after() -> None:
    """Dirty field: the result shows the value before -> after, so a replaced / appended / garbled field is one line."""
    class Typing(FakeBackend):
        def __init__(self, before, after):
            super().__init__()
            self.fg = 0x20
            self.value = before
            self.after = after

    for before, after, typed, want in (
        ("", "Lucy buradaydı", "Lucy buradaydı", None),
        ("eski metin", "eski metinLucy buradaydı", "Lucy buradaydı", "önceki içerik korundu, yazılan eklendi; değer yalnız yazılan metin: hayır"),
        ("eski metin", "Lucy buradaydı", "Lucy buradaydı", "önceki içerik yerine geçti; değer yalnız yazılan metin: evet"),
        ("eski", "Lucy buradaşı", "Lucy buradaydı", "önceki içerik değişti"),
    ):
        fb = Typing(before, after)
        calls: list = []

        def raw(name, args, fb=fb, after=after):
            calls.append(name)
            fb.value = after
            return {"content": [{"type": "text", "text": "TYPED"}], "isError": False}

        with patch.object(hands, "BACKEND", fb):
            hands.remember(None)
            t = hands.run("type", {"text": typed}, raw)["content"][0]["text"]
        if want is None:
            check("type into an empty field: no 'non-empty' note", "alan boş değildi" not in t, t)
        else:
            check(f"type into a non-empty field says so: {want[:30]}", "alan boş değildi (önceki" in t and want in t, t)


def test_content_note_on_open() -> None:
    class Snap(FakeBackend):
        def snapshot(self, hwnd):
            return {"docs": [("Metin düzenleyici", "DocumentControl", "eski metin")], "tabs": ["a", "b"], "texts": []}

    fb = Snap()
    fb.wins[0x30] = ("*Lucy buradaydı - Not Defteri", 300, "notepad.exe", (-900, -300, -200, 300))
    with patch.object(hands, "BACKEND", fb):
        note = hands.content_note(hands.win_of(0x20))
    check("open note: existing text length + head", "pencerede zaten metin var (10 kar.): «eski metin»" in note, note)
    check("open note: tabs", "2 sekme açık" in note, note)
    check("open note: other windows of the same app", "aynı uygulamanın 1 başka penceresi zaten açık: «*Lucy buradaydı" in note, note)

    class Empty(FakeBackend):
        n = 0

        def snapshot(self, hwnd):
            Empty.n += 1
            return {"docs": [("Metin düzenleyici", "DocumentControl", "" if Empty.n < 2 else "yüklendi")]}

    with patch.object(hands, "BACKEND", Empty()):
        note = hands.content_note(hands.win_of(0x20))
    check("open note: a session restored a moment later is picked up", "yüklendi" in note and "açıldıktan sonra yüklendi" in note, note)


def test_capture_any_monitor() -> None:
    from core.hands import screen as hands_screen
    from tools import screen_text

    class Snap(FakeBackend):
        def snapshot(self, hwnd):
            return {"docs": [("Metin düzenleyici", "DocumentControl", "Lucy buradaydı")], "tabs": [], "texts": []}

    fb, calls = Snap(), []
    avail = {"read_text", "see_screen", "find"}
    with patch.object(hands_screen.Env, "foreground_capture_exclusion", return_value=False):
        with patch.object(hands, "BACKEND", fb):
            r = hands.run("read_text", {"window": "Not Defteri"}, _raw_ok(calls, "OCR"), avail)
            t = r["content"][0]["text"]
            check("read_text window= on the second monitor: UIA text, no MCP call, no OCR",
                  not calls and "UIA belge/metin alanı değeri" in t and "Lucy buradaydı" in t and r["isError"] is False, t)
            ocr_args: list = []

            def fake_ocr(x, y, w, h, lang="", timeout=20.0):
                ocr_args.append((x, y, w, h))
                return {"lines": [{"text": "satır", "x": -500, "y": 10}], "lang": "tr", "box": (x, y, w, h), "zoom": 1}

            with patch.object(screen_text, "ocr_region", fake_ocr):
                r = hands.run("read_text", {"x": -900, "y": -300, "width": 400, "height": 200},
                              _raw_ok(calls, "OCR"), avail)
                t = r["content"][0]["text"]
                check("read_text on a negative-x region: local OCR at the exact virtual-desktop box, MCP not called",
                      ocr_args == [(-900, -300, 400, 200)] and not calls and "satır [-500,10]" in t
                      and r["isError"] is False, t)
                fb.fg = 0x20
                fb.wins[0x20] = ("Adsız - Not Defteri", 200, "notepad.exe", (-1000, -400, -100, 400))

            class NoText(Snap):
                def snapshot(self, hwnd):
                    return {"docs": [], "tabs": [], "texts": []}

            nt = NoText()
            nt.fg = 0x20
            with patch.object(hands, "BACKEND", nt), patch.object(screen_text, "ocr_region", fake_ocr):
                ocr_args.clear()
                hands.run("read_text", {"window": "Not Defteri"}, _raw_ok(calls, "OCR"), avail)
                check("no UIA text: the window rectangle is OCRed (clipped to the virtual desktop)",
                      len(ocr_args) == 1 and ocr_args[0][0] == -1000 and ocr_args[0][1] == -400, str(ocr_args))
            calls.clear()
            r = hands.run("read_text", {"x": 10, "y": 10, "width": 300, "height": 100},
                          _raw_ok(calls, "READ 2 lines"), avail)
            check("a primary-screen region goes to the MCP unchanged",
                  calls and calls[0][0] == "read_text" and calls[0][1]["x"] == 10
                  and "READ 2 lines" in r["content"][0]["text"])
            r = hands.run("screenshot", {"window": "Not Defteri"}, _raw_ok(calls, "PNG"), avail)
            t = r["content"][0]["text"]
            check("screenshot off the primary screen: an honest failure that names the tools that can",
                  r["isError"] is True and "yalnız ana monitörü" in t and "see_screen" in t, t)
            r = hands.run("read_text", {"window": "yok boyle pencere"}, _raw_ok(calls, "x"), avail)
            check("unknown window: structured failure",
                  r["isError"] is True and "pencere bulunamadı" in r["content"][0]["text"])
            fb.fg = 0x20
            calls.clear()
            r = hands.run("read_text", {}, _raw_ok(calls, "READ 1 lines"), avail)
            check("no region while the foreground window is on another monitor: says only the primary screen was read",
                  "yalnız ana monitör okundu" in r["content"][0]["text"], r["content"][0]["text"])


def test_capture_exclusion_gate() -> None:
    """Foreground capture-exclusion gate: True/None refuse on-primary raw MCP and off-primary OCR before any pixel;
    UIA text still answers read_text; False keeps the old raw/OCR paths; measurement errors fail closed."""
    from core.hands import screen as hands_screen
    from tools import screen_text

    class Snap(FakeBackend):
        def snapshot(self, hwnd):
            return {"docs": [("Metin düzenleyici", "DocumentControl", "Lucy buradaydı")], "tabs": [], "texts": []}

    fb = Snap()
    avail = {"read_text", "see_screen", "find"}
    raw_ok = _raw_ok

    for gate in (True, None):
        raw_calls: list = []
        ocr_calls: list = []

        def fake_ocr(x, y, w, h, lang="", timeout=20.0):
            ocr_calls.append((x, y, w, h))
            return {"lines": [], "lang": "tr", "box": (x, y, w, h), "zoom": 1}

        with patch.object(hands, "BACKEND", fb), \
                patch.object(hands_screen.Env, "foreground_capture_exclusion", return_value=gate), \
                patch.object(screen_text, "ocr_region", fake_ocr):
            for name in ("read_text", "screenshot", "see"):
                r = hands.run(name, {"x": 10, "y": 10, "width": 300, "height": 100},
                              raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
                t = r["content"][0]["text"]
                check(f"gate {gate!r}: on-primary {name} refused before raw MCP",
                      r["isError"] is True and not raw_calls and "EKRAN YAKALAMA HATASI" in t
                      and "[seçenekler]" in t, t)
            r = hands.run("read_text", {"x": -900, "y": -300, "width": 400, "height": 200},
                          raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
            t = r["content"][0]["text"]
            check(f"gate {gate!r}: off-primary read_text refused before OCR",
                  r["isError"] is True and not ocr_calls and not raw_calls
                  and "EKRAN YAKALAMA HATASI" in t, t)
            r = hands.run("screenshot", {"window": "Not Defteri"}, raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
            t = r["content"][0]["text"]
            check(f"gate {gate!r}: off-primary screenshot still fails honestly without pixels",
                  r["isError"] is True and not raw_calls and "yalnız ana monitörü" in t, t)
            r = hands.run("read_text", {"window": "Not Defteri"}, raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
            t = r["content"][0]["text"]
            check(f"gate {gate!r}: UIA text read_text succeeds without pixels",
                  r["isError"] is False and not raw_calls and not ocr_calls and "Lucy buradaydı" in t, t)

    raw_calls, ocr_calls = [], []

    def fake_ocr_ok(x, y, w, h, lang="", timeout=20.0):
        ocr_calls.append((x, y, w, h))
        return {"lines": [{"text": "satır", "x": -500, "y": 10}], "lang": "tr", "box": (x, y, w, h), "zoom": 1}

    with patch.object(hands, "BACKEND", fb), \
            patch.object(hands_screen.Env, "foreground_capture_exclusion", return_value=False), \
            patch.object(screen_text, "ocr_region", fake_ocr_ok):
        r = hands.run("read_text", {"x": 10, "y": 10, "width": 300, "height": 100},
                      raw_ok(raw_calls, "READ"), avail)
        check("gate False: on-primary read_text still calls raw MCP",
              r["isError"] is False and len(raw_calls) == 1 and raw_calls[0][0] == "read_text"
              and "READ" in r["content"][0]["text"], r["content"][0]["text"])
        r = hands.run("screenshot", {"x": 10, "y": 10, "width": 300, "height": 100},
                      raw_ok(raw_calls, "PNG"), avail)
        check("gate False: on-primary screenshot still calls raw MCP",
              r["isError"] is False and len(raw_calls) == 2 and raw_calls[1][0] == "screenshot",
              r["content"][0]["text"])
        r = hands.run("read_text", {"x": -900, "y": -300, "width": 400, "height": 200},
                      raw_ok(raw_calls, "READ"), avail)
        check("gate False: off-primary read_text still OCRs the region",
              r["isError"] is False and ocr_calls == [(-900, -300, 400, 200)]
              and "satır [-500,10]" in r["content"][0]["text"], r["content"][0]["text"])

    for label, gate_ctx in (
        ("Win32 error", patch.object(hands_screen.Env, "foreground_capture_exclusion",
                                     side_effect=RuntimeError("win32 yok"))),
        ("import error", patch.dict(sys.modules, {"core.hands.screen": None})),
    ):
        raw_calls, ocr_calls = [], []
        with patch.object(hands, "BACKEND", fb), gate_ctx, patch.object(screen_text, "ocr_region", fake_ocr_ok):
            r = hands.run("read_text", {"x": 10, "y": 10, "width": 300, "height": 100},
                          raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
            t = r["content"][0]["text"]
            check(f"gate {label}: on-primary raw refused fail-closed",
                  r["isError"] is True and not raw_calls and "doğrulanamadı" in t, t)
            r = hands.run("read_text", {"x": -900, "y": -300, "width": 400, "height": 200},
                          raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
            check(f"gate {label}: off-primary OCR refused fail-closed",
                  r["isError"] is True and not ocr_calls and not raw_calls,
                  r["content"][0]["text"])


def test_capture_target_foreground_gate() -> None:
    """Window-targeted OCR/raw fallback only when the target HWND is really foreground; a mismatch or foreground
    measurement error is refused before any OCR/raw call; UIA text bypasses the foreground check."""
    from core.hands import screen as hands_screen
    from tools import screen_text

    class NoText(FakeBackend):
        def snapshot(self, hwnd):
            return {"docs": [], "tabs": [], "texts": []}

    fb = NoText()
    fb.wins[0x30] = ("Rapor - Birincil", 200, "notepad.exe", (200, 150, 800, 600))
    avail = {"read_text", "see_screen", "find"}
    raw_calls, ocr_calls = [], []

    def fake_ocr(x, y, w, h, lang="", timeout=20.0):
        ocr_calls.append((x, y, w, h))
        return {"lines": [{"text": "satır", "x": -500, "y": 10}], "lang": "tr", "box": (x, y, w, h), "zoom": 1}

    with patch.object(hands, "BACKEND", fb), \
            patch.object(hands_screen.Env, "foreground_capture_exclusion", return_value=False), \
            patch.object(screen_text, "ocr_region", fake_ocr):
        fb.fg = 0x10
        r = hands.run("read_text", {"window": "Not Defteri"}, _raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
        t = r["content"][0]["text"]
        check("background window OCR fallback refused before OCR/raw",
              r["isError"] is True and not ocr_calls and not raw_calls
              and "EKRAN YAKALAMA HATASI" in t and "önde değil" in t, t)
        r = hands.run("screenshot", {"window": "Rapor - Birincil"}, _raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
        t = r["content"][0]["text"]
        check("background on-primary screenshot refused before raw",
              r["isError"] is True and not raw_calls and "EKRAN YAKALAMA HATASI" in t and "önde değil" in t, t)
        r = hands.run("read_text", {"window": "Rapor - Birincil"}, _raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
        t = r["content"][0]["text"]
        check("background on-primary read_text raw fallback refused before raw",
              r["isError"] is True and not raw_calls and not ocr_calls and "EKRAN YAKALAMA HATASI" in t, t)
        fb.fg = 0x20
        r = hands.run("read_text", {"window": "Not Defteri"}, _raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
        t = r["content"][0]["text"]
        check("matching foreground window: OCR fallback is allowed",
              r["isError"] is False and len(ocr_calls) == 1 and not raw_calls and "satır" in t, t)
        fb.fg = 0x30
        r = hands.run("screenshot", {"window": "Rapor - Birincil"}, _raw_ok(raw_calls, "PNG"), avail)
        t = r["content"][0]["text"]
        check("matching foreground window: on-primary raw fallback is allowed",
              r["isError"] is False and len(raw_calls) == 1 and raw_calls[0][0] == "screenshot"
              and raw_calls[0][1].get("x") == 200 and raw_calls[0][1].get("y") == 150
              and raw_calls[0][1].get("width") == 600 and raw_calls[0][1].get("height") == 450, t)

    class FgError(NoText):
        def foreground(self):
            raise RuntimeError("ön plan okunamadı")

    err = FgError()
    err.wins[0x30] = ("Rapor - Birincil", 200, "notepad.exe", (200, 150, 800, 600))
    raw_calls, ocr_calls = [], []
    with patch.object(hands, "BACKEND", err), \
            patch.object(hands_screen.Env, "foreground_capture_exclusion", return_value=False), \
            patch.object(screen_text, "ocr_region", fake_ocr):
        r = hands.run("read_text", {"window": "0x20"}, _raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
        t = r["content"][0]["text"]
        check("foreground measurement error: off-primary OCR refused fail-closed",
              r["isError"] is True and not ocr_calls and not raw_calls
              and "EKRAN YAKALAMA HATASI" in t and "doğrulanamadı" in t, t)
        r = hands.run("screenshot", {"window": "0x30"}, _raw_ok(raw_calls, "SHOULD NOT RUN"), avail)
        t = r["content"][0]["text"]
        check("foreground measurement error: on-primary raw refused fail-closed",
              r["isError"] is True and not raw_calls and not ocr_calls
              and "EKRAN YAKALAMA HATASI" in t and "doğrulanamadı" in t, t)


def main() -> int:
    for fn in (test_open_front, test_type_reports_window, test_wrong_foreground, test_second_monitor,
               test_failure_structure, test_is_error_adapter, test_observer_note, test_metrics_split,
               test_type_before_after, test_content_note_on_open, test_capture_any_monitor,
               test_capture_exclusion_gate, test_capture_target_foreground_gate):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
