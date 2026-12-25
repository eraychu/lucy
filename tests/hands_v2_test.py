"""Hands v2 (docs/HANDS_V2_DESIGN.md): the native computer tool on Lucy's existing hands.

No paid model call, no real desktop input, no real capture: the screen, the hands and the brain executor are fakes.
Covered: canvas limits, canvas<->desktop mapping (negative origins, vertical monitor letterbox), key mapping, the
declaration per brain model, the beta decided on the FINAL tool list (closing requests too), gateway stripping for
non-Claude providers, action -> existing tool mapping, physical-only Escape, loop-fuse progress on a changed screen,
picture history in batches, the per-request tool diet (the shared list never changes), prompt rewrite, look-ahead.
"""
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="hands_v2_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))

from PIL import Image  # noqa: E402

from core.hands import computer_tool as CT  # noqa: E402
from core.hands import screen as S  # noqa: E402
from core.turn import eyes  # noqa: E402

# This file pins the direct computer-tool path (`hands.executor` off, the rollback); the executor: hands_executor_test.
CT._executor_on = lambda: False

PASS = 0
MODEL = "eu.anthropic.claude-sonnet-4-6"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# ---------------------------------------------------------------- fakes
PRIMARY = {"index": 1, "primary": True, "left": 0, "top": 0, "right": 2560, "bottom": 1440, "width": 2560, "height": 1440}
VERTICAL = {"index": 2, "primary": False, "left": -1080, "top": -545, "right": 0, "bottom": 1375, "width": 1080,
            "height": 1920}


class FakeEnv(S.Env):
    def __init__(self, monitors=(PRIMARY, VERTICAL)):
        self.mons = [dict(m) for m in monitors]
        self.state = 0              # the "screen": changes when the fake hands act
        self.own = []               # [(rect, excluded)]
        self.foreground_excluded = False   # env.foreground_capture_exclusion() fake result
        self.grab_calls = 0
        self.own_hit = False
        self.title = "Paint"
        self.cur = (100, 100)
        self.restored = None
        self.untouched = True
        self.t = 0.0
        self.his_rect = (10, 10, 500, 500)
        self.wins = []              # [S.Win] z-order, top first

    def windows(self):
        return list(self.wins)

    def dpi(self):
        import contextlib

        return contextlib.nullcontext()

    def now(self):
        return self.t

    def sleep(self, sec):
        self.t += max(0.01, float(sec))

    def monitors(self):
        return [dict(m) for m in self.mons]

    def grab(self, display):
        self.grab_calls += 1
        shade = (self.state * 40) % 256
        img = Image.new("RGB", (display.width, display.height), (200, 200, 200))
        img.paste((shade, 30, 0), (0, 0, display.width // 2, display.height // 2))
        return img

    def own_windows(self):
        return list(self.own)

    def foreground_capture_exclusion(self):
        return self.foreground_excluded

    def own_window_at(self, x, y):
        return self.own_hit

    def his_window_rect(self):
        return self.his_rect

    def front_title(self):
        return self.title

    def focus_line(self):
        return "metin_alani «Ad»"

    def focus_start(self):
        return self.focus_line

    def ocr_start(self, img):
        return lambda: "ekrandaki yazı"

    def cursor(self):
        return self.cur

    def restore_cursor(self, x, y):
        self.restored = (x, y)
        self.cur = (x, y)

    def hand_mark(self):
        return 1.0

    def hand_untouched(self, mark):
        return self.untouched


class FakeBrain:
    def __init__(self, env, mcp=()):
        self.env = env
        self.calls = []
        self.mcp_tool_names = list(mcp)
        self.tool_definitions = [_fn(n) for n in ("run_powershell", "see_screen", "screen_click", "mouse", "press_keys",
                                                  "type_text", "input_sequence", "smooth_drag", "ui_tree", "move",
                                                  "click_ui_element")]
        self.result = "fare: tık gönderildi"

    def _execute_tool(self, name, args, question="", on_approval=None):
        self.calls.append((name, dict(args)))
        if not self.result.startswith("YAPILMADI"):
            self.env.state += 1
            if name == "mouse":
                self.env.cur = (args.get("x", self.env.cur[0]), args.get("y", self.env.cur[1]))
        return self.result


def _fn(name):
    return {"type": "function", "function": {"name": name, "description": "", "parameters": {"type": "object"}}}


def mapping(mon=PRIMARY):
    w, h = S.canvas_size(MODEL)
    return S.Mapping(w, h, S.Display.of(mon))


# ---------------------------------------------------------------- canvas and mapping
def test_canvas_limits():
    w, h = S.canvas_size(MODEL)
    check((w, h) == (1429, 804), f"4.6 canvas 1429x804, got {w}x{h}")
    check(w * h <= 1_150_000 and max(w, h) <= 1568, "within 1.15 MP and 1568 px")
    check(-(-w // 28) * -(-h // 28) <= 1568, "within the standard tier's visual tokens")
    check(abs(w / h - 16 / 9) < 0.01, "16:9")
    check(S.canvas_size("claude-opus-5-5") == (w, h), "one canvas whatever the tier (pixel cap binds)")


def test_mapping_primary():
    m = mapping()
    check(m.offset == (0, 0) and m.content == (1429, 804), f"16:9 monitor fills the canvas {m.offset} {m.content}")
    check(m.to_desktop(0, 0) == (0, 0), "origin")
    dx, dy = m.to_desktop(1428, 803)
    check(2555 <= dx <= 2559 and 1435 <= dy <= 1439, f"far corner {dx},{dy}")
    cx, cy = m.to_canvas(1280, 720)
    check(abs(cx - 714) <= 1 and abs(cy - 402) <= 1, f"desktop centre -> canvas centre {cx},{cy}")
    back = m.to_desktop(cx, cy)
    check(abs(back[0] - 1280) <= 2 and abs(back[1] - 720) <= 2, f"round trip {back}")
    check(m.to_desktop(1500, 10) is None and m.to_desktop(-5, 10) is None, "off canvas -> None")
    check(m.to_canvas(-10, 10) is None, "a desktop point on another monitor -> None")


def test_mapping_vertical_negative_origin():
    m = mapping(VERTICAL)
    cw, ch = m.content
    check(ch == 804 and 450 <= cw <= 453, f"vertical monitor letterboxed into the canvas {m.content}")
    ox, oy = m.offset
    check(oy == 0 and ox == (1429 - cw) // 2, f"centred {m.offset}")
    check(m.to_desktop(ox, 0) == (-1080, -545), f"content origin -> negative desktop origin {m.to_desktop(ox, 0)}")
    mid = m.to_desktop(ox + cw / 2, 402)
    check(abs(mid[0] - (-540)) <= 3 and abs(mid[1] - 415) <= 3, f"middle {mid}")
    check(m.to_desktop(100, 400) is None and m.to_desktop(1400, 400) is None, "letterbox margin maps to nothing")
    r = m.region_to_desktop(ox, 0, ox + cw, ch)
    check(r[0] == -1080 and r[1] == -545 and abs(r[2] - 0) <= 3 and abs(r[3] - 1375) <= 3, f"region {r}")
    check(m.region_to_desktop(0, 0, 50, 50) is None, "a region wholly in the margin is empty")
    small = S.Mapping(1429, 804, S.Display(3, 2560, 0, 1280, 720))
    check(small.scale == 1.0 and small.content == (1280, 720), "a small monitor is never upscaled")
    check(small.to_desktop(small.offset[0], small.offset[1]) == (2560, 0), "small monitor origin")


def test_default_display():
    env = FakeEnv()
    d = S.default_display(env, S.displays(env))
    check(d.index == 1, "his window on the primary -> MON 1")
    env.his_rect = (-1000, 0, -100, 800)
    check(S.default_display(env, S.displays(env)).index == 2, "his window on the vertical monitor -> MON 2")
    env.his_rect = None
    check(S.default_display(env, S.displays(env)).primary, "unknown -> primary")


VIDEO = S.Win(11, "Video - Opera", (0, 0, 2560, 1400), True)
PAINT = S.Win(22, "resim.png - Paint", (-1080, -545, 0, 1375), False)


def test_default_display_is_not_erays_monitor():
    env = FakeEnv()
    env.cur = (1200, 700)                         # his cursor on the primary, where his video is in front
    env.wins = [VIDEO, PAINT]
    check(S.default_display(env, S.displays(env)).index == 2, "he is using MON 1 (cursor + front) -> her work on MON 2")
    env.cur = (-500, 300)                         # cursor on the vertical one, front window on the primary: ambiguous
    check(S.default_display(env, S.displays(env)).index == 1, "ambiguous -> the old rule (his front window)")
    env.cur = (1200, 700)
    env.wins = [VIDEO]
    check(S.default_display(env, S.displays(env)).index == 1, "nothing elsewhere -> the old rule")


def test_display_follows_a_focused_window():
    t, brain, env = _turn()
    env.cur = (1200, 700)
    env.wins = [VIDEO]
    with eyes.collecting():
        t.run("computer", {"action": "screenshot"}, None)
    check(t.mapping.display.index == 1, "starts on MON 1")
    canvas = (t.mapping.canvas_w, t.mapping.canvas_h)
    real = brain._execute_tool

    def focus(name, args, question="", on_approval=None):
        if name == "focus":
            env.wins = [S.Win(22, PAINT.title, PAINT.rect, True), S.Win(11, VIDEO.title, VIDEO.rect, False)]
            return "FOCUSED «resim.png - Paint»"
        return real(name, args, question=question, on_approval=on_approval)

    brain._execute_tool = focus
    res = t.run("focus", {"window": "Paint"}, None)
    check(t.mapping.display.index == 2 and "MON 2" in res, f"focus re-targets the display to the window's monitor {res}")
    check((t.mapping.canvas_w, t.mapping.canvas_h) != canvas and t.mapping.content == (t.mapping.canvas_w,
          t.mapping.canvas_h), "the canvas follows the portrait monitor (no letterbox)")
    res = t.run("ui_tree", {}, None)
    check("başka monitörde" not in res, "a tool that leaves the front window alone does not re-target")


def test_other_monitor_line_names_windows():
    t, _brain, env = _turn()
    env.cur = (1200, 700)
    env.wins = [VIDEO, PAINT]
    with eyes.collecting():
        res = t.run("computer", {"action": "screenshot"}, None)
    check(t.mapping.display.index == 2, "she looks at MON 2 (his video is on MON 1)")
    check("Diğer monitörler" in res and "MON 1" in res and "«Video - Opera»" in res, f"other-monitor line {res}")


def test_desk_wide_shortcut_refused_on_a_shared_desk():
    t, brain, env = _turn()
    env.cur = (1200, 700)
    env.wins = [VIDEO, PAINT]
    with eyes.collecting():
        res = t.run("computer", {"action": "key", "text": "super+d"}, None)
    check(res.startswith("YAPILMADI") and not brain.calls, "Win+D refused while his windows are on another monitor")
    env.wins = [PAINT]
    with eyes.collecting():
        res = t.run("computer", {"action": "key", "text": "ctrl+s"}, None)
    check(brain.calls and brain.calls[-1][1].get("keys") == "ctrl+s", "a window shortcut is sent")
    t2, brain2, env2 = _turn()
    env2.wins = []
    with eyes.collecting():
        t2.run("computer", {"action": "key", "text": "super+m"}, None)
    check(brain2.calls, "no window elsewhere: Win+M is her call")


def test_canvas_per_monitor():
    check(S.canvas_for(MODEL, 1920, 1080) == (1429, 804), "landscape 1920x1080 -> 1429x804")
    check(S.canvas_for(MODEL, 1080, 1920) == (804, 1429), "portrait 1080x1920 -> 804x1429")
    for w, h in ((2560, 1440), (3440, 1440), (1280, 1024), (1080, 1920), (800, 600), (5120, 1440)):
        cw, ch = S.canvas_for(MODEL, w, h)
        check(max(cw, ch) <= 1568 and cw * ch <= 1_150_000 and cw <= w and ch <= h, f"limits {w}x{h} -> {cw}x{ch}")
        check(-(-cw // 28) * -(-ch // 28) <= 1568, f"token budget {cw}x{ch}")
        check(abs(cw / ch - w / h) < 0.01, f"own aspect {w}x{h} -> {cw}x{ch}")
    for mon in (PRIMARY, VERTICAL):
        d = S.Display.of(mon)
        m = S.Mapping(*S.canvas_for(MODEL, d.width, d.height), d)
        check(m.content == (m.canvas_w, m.canvas_h) and m.offset == (0, 0), f"no letterbox on MON {d.index}")
        for cx, cy in ((0, 0), (m.canvas_w - 1, m.canvas_h - 1), (m.canvas_w // 3, m.canvas_h // 2)):
            dx, dy = m.to_desktop(cx, cy)
            check(d.contains(dx, dy), f"MON {d.index}: canvas ({cx},{cy}) -> desktop ({dx},{dy}) on the monitor")
            back = m.to_canvas(dx, dy)
            check(abs(back[0] - cx) <= 1 and abs(back[1] - cy) <= 1, f"round trip ({cx},{cy}) -> {back}")
    big = S.Mapping(*S.canvas_for(MODEL, 1080, 1920), S.Display.of(VERTICAL))
    check(big.scale > 0.7, f"portrait scale {big.scale:.2f} (was 0.42 with a 16:9 canvas)")


def test_declaration_follows_the_display():
    t, _brain, env = _turn()
    env.cur = (1200, 700)
    env.wins = [VIDEO, PAINT]                     # her work starts on the portrait monitor
    tools = t.tools([_fn("mouse"), _fn("run_powershell")])
    decl = tools[-1]
    w, h = S.canvas_for(MODEL, 1080, 1920)
    check((decl["display_width_px"], decl["display_height_px"]) == (w, h), f"declared the portrait canvas {decl}")
    with eyes.collecting() as pics:
        t.run("computer", {"action": "screenshot"}, None)
    from PIL import Image
    import base64
    import io

    img = Image.open(io.BytesIO(base64.b64decode(pics[-1]["b64"])))
    check(img.size == (w, h), f"the picture matches the declaration {img.size}")
    t.run("switch_display", {"monitor": 1}, None)
    check((decl["display_width_px"], decl["display_height_px"]) == S.canvas_for(MODEL, 2560, 1440),
          "switching monitors updates the SAME declaration dict (closing requests / remembered lists follow)")
    check(t.tools([_fn("mouse")])[-1] is decl, "one declaration per turn")


def test_held_button_released_at_turn_end():
    from tools import input_hands

    t, _brain, env = _turn()
    released = []
    old = input_hands.release_all_held
    input_hands.release_all_held = lambda: released.append(1) or []
    try:
        with eyes.collecting():
            t.run("computer", {"action": "left_mouse_down", "coordinate": [100, 100]}, None)
        t.close()
        check(released == [1], "a button left down by her is released at turn end (cancel / error included)")
        t2, _b2, _e2 = _turn()
        with eyes.collecting():
            t2.run("computer", {"action": "left_click", "coordinate": [100, 100]}, None)
        t2.close()
        check(released == [1], "nothing held: nothing released")
    finally:
        input_hands.release_all_held = old


def test_settle_sees_a_small_highlight():
    env = FakeEnv()
    m = mapping()
    base = S.grab(env, m)
    real = env.grab
    frames = iter([0, 1, 2, 3, 3, 3])

    def highlight(display):
        img = real(display)
        k = next(frames, 3)
        img.paste((90 + k * 20, 90, 90), (100, 100, 108, 108))     # an 8 px icon highlight fading in
        return img

    env.grab = highlight
    shot = S.settle(env, m, before=base.detail)
    check(shot.native.getpixel((104, 104))[0] == 150, "settle waits until the small highlight stops changing")


def test_mask_and_fingerprint():
    env = FakeEnv()
    m = mapping()
    env.own = [((100, 100, 300, 300), False), ((400, 400, 600, 600), True)]
    shot = S.grab(env, m)
    check(shot.native.getpixel((150, 150)) == (0, 0, 0), "a visible own window is painted black")
    check(shot.native.getpixel((450, 450)) != (0, 0, 0), "a window excluded from capture is not masked (app behind shows)")
    a = S.fingerprint(env.grab(m.display))
    env.state += 1
    b = S.fingerprint(env.grab(m.display))
    check(a != b and all(c in "abcdefghijklmnop-" for c in a), "fingerprint changes with the screen, letters only")
    env.state -= 1
    check(S.fingerprint(env.grab(m.display)) == a, "same screen -> same fingerprint")


def test_foreground_capture_excluded_guard():
    env = FakeEnv()
    m = mapping()
    env.foreground_excluded = True
    out = S.grab(env, m)
    check(isinstance(out, str) and "öndeki Lucy penceresi" in out and "UIA" in out,
          "foreground excluded own window -> explicit mismatch error")
    check(env.grab_calls == 0, "no pixels grabbed when the foreground is capture-excluded")
    env.foreground_excluded = None
    out = S.grab(env, m)
    check(isinstance(out, str) and "doğrulanamadı" in out, "uncertain foreground state rejects screen evidence")
    check(env.grab_calls == 0, "no pixels grabbed when the foreground state is uncertain")
    env.foreground_excluded = False
    shot = S.grab(env, m)
    check(not isinstance(shot, str) and env.grab_calls == 1, "foreground not excluded -> normal capture works")


def test_settle_two_equal():
    env = FakeEnv()
    m = mapping()
    seq = iter([0, 1, 2, 2, 2])
    real = env.grab

    def moving(display):
        env.state = next(seq, 2)
        return real(display)

    env.grab = moving
    shot = S.settle(env, m, cap=1.5, gap=0.1)
    check(env.state == 2 and not isinstance(shot, str), "settled once two grabs agree")
    env2 = FakeEnv()
    env2.grab = lambda d, _r=env2.grab: (setattr(env2, "state", env2.state + 1), _r(d))[1]
    t0 = env2.t
    S.settle(env2, m, cap=0.5, gap=0.1)
    check(env2.t - t0 <= 0.7, "a screen that never stops is capped")


def test_settle_waits_for_a_first_repaint_only_when_unchanged():
    env = FakeEnv()
    m = mapping()
    before = S.grab(env, m).detail
    t0 = env.t
    shot = S.settle(env, m, cap=1.0, gap=0.08, before=before, change=0.3)
    check(env.t - t0 >= 0.3 and shot.detail == before, "an unchanged screen is watched for the action's first repaint")
    env.state = 3
    t0 = env.t
    S.settle(env, m, cap=1.0, gap=0.08, before=before, change=0.3)
    check(env.t - t0 < 0.15, "a changed screen returns on the first two equal grabs (one gap)")
    t0 = env.t
    S.settle(env, m, cap=1.0, gap=0.08)
    check(env.t - t0 < 0.15, "no `before`: the first equal pair returns")


def test_step_is_lean():
    """Per-step speed (Eray 2026-12-15): no second screen fact inside the input hand, OCR noted before the next tool
    (not awaited in the step), the focus read beside the encoding."""
    from core.hands import computer_tool as CT
    from tools import input_hands

    t, brain, env = _turn()
    seen = []
    real = brain._execute_tool

    def spy(name, args, question="", on_approval=None):
        seen.append(input_hands._PICTURE_FOLLOWS.get())
        return real(name, args, question=question, on_approval=on_approval)

    brain._execute_tool = spy
    noted = []
    old = CT._note_ocr
    CT._note_ocr = lambda ocr: noted.append(ocr)
    started = []
    env.focus_start = lambda: (started.append(env.t), env.focus_line)[1]
    try:
        with eyes.collecting():
            res = t.run("computer", {"action": "left_click", "coordinate": [100, 100]}, None)
        check(seen == [True], f"the input hand runs inside picture_follows (no duplicate screen fact) {seen}")
        check(not input_hands._PICTURE_FOLLOWS.get(), "picture_follows is reset after the call")
        check(started and "odak" in res, "the focus line comes from the parallel read")
        check(noted == [], "the step does not wait for its OCR")
        with eyes.collecting():
            t.run("computer", {"action": "screenshot"}, None)
        check(noted == ["ekrandaki yazı"], f"the next tool call notes the earlier look's OCR first {noted}")
        t.close()
        check(noted == ["ekrandaki yazı", "ekrandaki yazı"], "turn end notes the last look's OCR")
        env.ocr_start = lambda img: (lambda: (_ for _ in ()).throw(RuntimeError("ocr")))
        with eyes.collecting():
            t.run("computer", {"action": "screenshot"}, None)
        t.flush_ocr()
        check(noted[-1] is None, "an OCR that failed is noted as opaque (fail closed)")
    finally:
        CT._note_ocr = old
    with input_hands.picture_follows():
        check(input_hands._PICTURE_FOLLOWS.get() is True, "picture_follows sets the flag")


# ---------------------------------------------------------------- keys and declaration
def test_key_mapping():
    from tools import input_hands

    cases = {"ctrl+s": "ctrl+s", "Return": "enter", "super": "win", "alt+F4": "alt+f4", "Page_Down": "pagedown",
             "Escape": "escape", "BackSpace": "backspace", "KP_Enter": "enter", "ctrl+shift+Tab": "ctrl+shift+tab",
             "Prior": "pageup", "space": "space", "ctrl+a Delete": "ctrl+a delete", "A": "shift+a", "minus": "minus",
             "bracketleft": "lbracket", "KP_7": "numpad7", "Super_L": "win", "F11": "f11", "Home": "home"}
    for src, want in cases.items():
        got, err = CT.to_press_keys(src)
        check(not err and got == want, f"{src!r} -> {want!r}, got {got!r} {err}")
        _c, perr = input_hands.parse_combos(got)
        check(not perr, f"press_keys parses {got!r}: {perr}")
    check(CT.to_press_keys("")[1], "empty -> error")


def test_declaration_per_model():
    d = CT.declaration_for(MODEL)
    check(d == {"type": "computer_20251124", "name": "computer", "display_width_px": 1429, "display_height_px": 804,
                "enable_zoom": True}, f"Sonnet 4.6 on Bedrock {d}")
    check(CT.declaration_for("claude-opus-4-6") is not None, "Opus 4.6 too")
    check(CT.declaration_for("claude-sonnet-5-5") is None, "5.x: toolset not wired yet (TODO) -> none, old tools stay")
    check(CT.declaration_for("deepseek-chat") is None and CT.declaration_for("") is None, "a brain that cannot see: none")
    t = CT.Turn(FakeBrain(FakeEnv()), "", env=FakeEnv())
    defs = [_fn("see_screen")]
    check(not t.active and t.tools(defs) is defs, "inactive turn: the list is untouched")


# ---------------------------------------------------------------- provider beta + gateway stripping
def test_beta_on_final_tool_list():
    from core.llm.providers import anthropic_provider as AP

    comp = CT.declaration_for(MODEL)
    msgs = [{"role": "user", "content": "paint'te daire çiz"}]
    req = AP._build_request({"model": MODEL, "messages": msgs, "tools": [_fn("ui_tree"), comp], "_lucy_purpose": "chat"},
                            False)[0]
    check(req.get("betas") == ["computer-use-2025-11-24"], f"Bedrock shape carries the computer beta {req.get('betas')}")
    check(any(t.get("type") == "computer_20251124" and "input_schema" not in t for t in req["tools"]),
          "the Anthropic-defined tool passes as is (no input_schema)")
    plain = AP._build_request({"model": MODEL, "messages": msgs, "tools": [_fn("ui_tree")], "_lucy_purpose": "chat"},
                              False)[0]
    check("betas" not in plain, "no computer tool -> no beta on Bedrock")
    # closing request: no tools in kw, the history's tool_use recalls the remembered list (which holds the computer tool)
    AP.remember_assistant_blocks(["tu_1"], [{"type": "tool_use", "id": "tu_1", "name": "computer",
                                             "input": {"action": "screenshot"}}], tools=req["tools"])
    hist = msgs + [{"role": "assistant", "content": None, "tool_calls": [
        {"id": "tu_1", "type": "function", "function": {"name": "computer", "arguments": '{"action": "screenshot"}'}}]},
        {"role": "tool", "tool_call_id": "tu_1", "content": [
            {"type": "text", "text": "ekran"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}]}]
    closing = AP._build_request({"model": MODEL, "messages": hist, "_lucy_purpose": "chat"}, False)[0]
    check(closing.get("betas") == ["computer-use-2025-11-24"], f"closing request re-sends it with the beta {closing.get('betas')}")
    tr = [b for m in closing["messages"] if isinstance(m["content"], list) for b in m["content"] if b.get("type") == "tool_result"]
    check(tr and any(isinstance(c, dict) and c.get("type") == "image" for c in tr[0]["content"]),
          "the screenshot rides in the tool_result as an image block")
    first = AP._build_request({"model": "claude-sonnet-5-5", "messages": msgs, "tools": [comp], "_lucy_purpose": "chat"},
                              False)[0]
    check("computer-use-2025-11-24" in first["betas"] and len(first["betas"]) == len(set(first["betas"])),
          "first-party shape keeps its betas and adds the tool's once")


def test_gateway_strips_for_non_claude():
    from core import llm_gateway as gw

    comp = CT.declaration_for(MODEL)
    kw = {"tools": [_fn("ui_tree"), comp], "tool_choice": "auto",
          "messages": [{"role": "tool", "tool_call_id": "x", "content": [
              {"type": "text", "text": "ekran"}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QQ"}}]}]}
    out = gw._prepare("deepseek", "chat", kw)
    check([t.get("function", {}).get("name") for t in out["tools"]] == ["ui_tree"], "DeepSeek gets only function tools")
    check(isinstance(out["messages"][0]["content"], str), "and no picture")
    only = gw._prepare("deepseek", "chat", {"tools": [comp], "tool_choice": "auto", "messages": []})
    check("tools" not in only and "tool_choice" not in only, "an all-native list disappears with its tool_choice")
    claude = gw._prepare("bedrock", "chat", kw)
    check(any(t.get("type") == "computer_20251124" for t in claude["tools"]), "Bedrock keeps the computer tool")
    check(len(kw["tools"]) == 2, "the caller's list is not mutated")


# ---------------------------------------------------------------- action mapping
def test_plan_actions():
    m = mapping()
    p = CT.plan({"action": "left_click", "coordinate": [714, 402]}, m)
    check(p.tool == "mouse" and p.args["action"] == "click" and p.args["stay"] is True and p.pointer
          and abs(p.args["x"] - 1279) <= 2 and abs(p.args["y"] - 720) <= 2, f"left_click {p}")
    p = CT.plan({"action": "right_click", "coordinate": [10, 10]}, m)
    check(p.tool == "mouse" and p.args["button"] == "right", "right_click")
    p = CT.plan({"action": "double_click", "coordinate": [10, 10]}, m)
    check(p.args["action"] == "double", "double_click")
    p = CT.plan({"action": "left_click"}, m)
    check(p.tool == "mouse" and "x" not in p.args and not p.points, "coordinate-less click at the cursor")
    p = CT.plan({"action": "triple_click", "coordinate": [10, 10]}, m)
    check(p.tool == "input_sequence" and p.args["steps"][-2:] == [{"click": "double"}, {"click": "left"}], f"triple {p.args}")
    p = CT.plan({"action": "left_click", "coordinate": [10, 10], "text": "shift"}, m)
    st = p.args["steps"]
    check(st[0] == {"down": "shift"} and st[-1] == {"up": "shift"} and {"click": "left"} in st, f"shift+click {st}")
    p = CT.plan({"action": "left_click_drag", "start_coordinate": [10, 10], "coordinate": [700, 400]}, m)
    st = p.args["steps"]
    check(p.tool == "input_sequence" and st[1] == {"mouse_down": "left"} and st[-1] == {"mouse_up": "left"}
          and st[0]["to"][0] < st[2]["to"][0] and p.points, f"drag -> down / move / up over the virtual desktop {st}")
    p = CT.plan({"action": "scroll", "coordinate": [700, 400], "scroll_direction": "down", "scroll_amount": 5}, m)
    check(p.tool == "mouse" and p.args["amount"] == -5 and not p.args["horizontal"], f"scroll down {p.args}")
    p = CT.plan({"action": "scroll", "scroll_direction": "left", "scroll_amount": 2}, m)
    check(p.args["amount"] == -2 and p.args["horizontal"], "scroll left")
    p = CT.plan({"action": "scroll", "coordinate": [700, 400], "scroll_direction": "up", "text": "ctrl"}, m)
    check(p.tool == "input_sequence" and {"down": "ctrl"} in p.args["steps"], "ctrl+scroll")
    check(CT.plan({"action": "type", "text": "merhaba"}, m).args == {"text": "merhaba"}, "type -> type_text")
    check(CT.plan({"action": "key", "text": "ctrl+s"}, m).args == {"keys": "ctrl+s"}, "key -> press_keys")
    check(CT.plan({"action": "hold_key", "text": "shift", "duration": 2}, m).args == {"keys": "shift", "hold_sec": 2.0},
          "hold_key")
    check(CT.plan({"action": "mouse_move", "coordinate": [5, 5]}, m).args["action"] == "move", "mouse_move")
    check(CT.plan({"action": "left_mouse_down"}, m).args == {"action": "down", "button": "left"}, "left_mouse_down")
    check(CT.plan({"action": "left_mouse_up"}, m).args == {"action": "up", "button": "left"}, "left_mouse_up")
    from tools import input_hands

    seqs = [CT.plan(a, m) for a in (
        {"action": "triple_click", "coordinate": [10, 10]}, {"action": "left_click", "coordinate": [9, 9], "text": "ctrl+shift"},
        {"action": "left_click_drag", "start_coordinate": [1, 1], "coordinate": [50, 60]},
        {"action": "scroll", "coordinate": [5, 5], "scroll_direction": "right", "text": "shift"},
        {"action": "middle_click", "coordinate": [5, 5], "text": "alt"})]
    for sp in seqs:
        check(sp.tool == "input_sequence", f"sequence plan {sp}")
        for i, step in enumerate(sp.args["steps"]):
            input_hands._parse_step(i, step)   # raises on a step input_sequence would refuse
    vm = mapping(VERTICAL)
    check("dışında" in CT.plan({"action": "left_click", "coordinate": [50, 50]}, vm).error, "a margin click is refused")
    check(CT.plan({"action": "fly"}, m).error, "unknown action")


# ---------------------------------------------------------------- the turn: executor, pictures, fuse, diet
def _turn(env=None, mcp=()):
    env = env or FakeEnv()
    brain = FakeBrain(env, mcp=mcp)
    t = CT.Turn(brain, MODEL, env=env)
    return t, brain, env


def test_diet_per_request():
    t, brain, _env = _turn(mcp=("move",))
    shared = brain.tool_definitions
    before = json.dumps(shared)
    defs = t.tools(shared)
    names = [CT._tool_name(d) for d in defs]
    check(json.dumps(shared) == before and brain.tool_definitions is shared, "the shared list is never mutated")
    check(not set(names) & CT.DIET and "move" not in names, f"diet hides the pixel tools {names}")
    check({"run_powershell", "switch_display", "computer"} <= set(names), "the rest stay")
    check("click_ui_element" not in names, "named-control GUI tools are folded into the computer tool (live 12-15)")
    check(defs[-1]["type"] == "computer_20251124", "the computer tool is last (stable order)")
    t2, b2, _e = _turn(mcp=())
    check("move" in [CT._tool_name(d) for d in t2.tools(b2.tool_definitions)], "a builtin `move` is not an MCP duplicate")


def test_click_runs_existing_tool_with_picture():
    from core import loop_fuse

    t, brain, env = _turn()
    fuse = loop_fuse.Fuse("tur")
    with eyes.collecting() as pics:
        res = t.run("computer", {"action": "left_click", "coordinate": [714, 402]}, fuse)
    check(brain.calls and brain.calls[0][0] == "mouse", f"executed as the existing `mouse` tool {brain.calls}")
    x, y = brain.calls[0][1]["x"], brain.calls[0][1]["y"]
    check(abs(x - 1279) <= 2 and abs(y - 720) <= 2, "desktop coordinates")
    check(len(pics) == 1 and pics[0]["mime"] == "image/jpeg", "a fresh screenshot rides with the result")
    check("EKRAN GÖRÜNTÜSÜ" in res and "1429x804" in res and "fare: tık gönderildi" in res, "result text")
    check("Öndeki pencere" in res and "odak" in res, "one line of UIA facts")
    check("ızgara" not in res and "cyan" not in res, "no grid words")
    with eyes.collecting() as pics:
        t.run("computer", {"action": "screenshot"}, fuse)
    check(len(brain.calls) == 1 and len(pics) == 1, "screenshot is read-only")


def test_fuse_progress_only_on_change():
    from core import loop_fuse
    from core.brain_util import fused_call

    t, brain, env = _turn()
    fuse = loop_fuse.Fuse("tur")
    args = {"action": "left_click", "coordinate": [100, 100]}
    brain.result = "fare: tık gönderildi"
    outs = [fused_call(fuse, "computer", args, lambda: t.run("computer", args, fuse)) for _ in range(3)]
    check(all("SİGORTA" not in o for o in outs), "a click that changes the screen is progress (no fuse note)")
    t2, b2, env2 = _turn()
    fuse2 = loop_fuse.Fuse("tur")
    b2._execute_tool = lambda name, a, question="", on_approval=None: "fare: tık gönderildi"   # screen never changes
    outs2 = [fused_call(fuse2, "computer", args, lambda: t2.run("computer", args, fuse2)) for _ in range(3)]
    check(any("SİGORTA" in o for o in outs2[1:]), f"an unchanged screen after the same click stays no-progress {outs2[-1][-200:]}")


def test_refusals():
    t, brain, env = _turn()
    env.own_hit = True
    res = t.run("computer", {"action": "left_click", "coordinate": [10, 10]})
    check(res.startswith("YAPILMADI") and "bedeninin" in res and not brain.calls, "a click on her own body is refused")
    env.own_hit = False
    brain.result = "YAPILMADI — kırmızı çizgi"
    with eyes.collecting() as pics:
        res = t.run("computer", {"action": "left_click", "coordinate": [10, 10]})
    check("YAPILMADI" in res and not pics, "a refused action carries no picture")
    env.title = "Giriş - şifre yöneticisi"
    try:
        from core.brain_policy import SENSITIVE_WINDOW_KEYWORDS

        env.title = f"x {SENSITIVE_WINDOW_KEYWORDS[0]} y"
    except ImportError:
        pass
    with eyes.collecting() as pics:
        res = t.run("computer", {"action": "screenshot"})
    check("GİZLİLİK KALKANI" in res and not pics, "the privacy shield of see_screen applies")


def test_zoom_cursor_wait_switch():
    t, brain, env = _turn()
    with eyes.collecting() as pics:
        res = t.run("computer", {"action": "zoom", "region": [0, 0, 200, 100]})
    check(len(pics) == 1 and "YAKINLAŞTIRMA" in res, f"zoom returns an image {res[:80]}")
    check(t.run("computer", {"action": "zoom", "region": [0, 0]}).startswith("YAPILMADI"), "bad region refused")
    env.cur = (1280, 720)
    check("X=714" in t.run("computer", {"action": "cursor_position"}) or "X=715" in t.run("computer", {"action": "cursor_position"}),
          "cursor in canvas coordinates")
    env.cur = (-500, 100)
    check("bu monitörde değil" in t.run("computer", {"action": "cursor_position"}), "cursor on the other monitor")
    t0 = env.t
    with eyes.collecting() as pics:
        t.run("computer", {"action": "wait", "duration": 2})
    check(env.t - t0 >= 2 and len(pics) == 1 and not brain.calls, "wait sleeps then looks")
    decl = t.declaration()
    with eyes.collecting() as pics:
        res = t.run("switch_display", {"monitor": 2})
    check(t.mapping.display.index == 2 and t.declaration() == decl and len(pics) == 1, "switch changes only the mapping")
    check(t.run("switch_display", {"monitor": 9}).startswith("YAPILMADI"), "an unknown monitor is refused")
    other = t.run("ui_tree", {})
    check(brain.calls[-1][0] == "ui_tree" and other == brain.result, "other tools go to the executor unchanged")


def test_cursor_restore_only_if_untouched():
    t, brain, env = _turn()
    env.cur = (50, 60)
    t.run("computer", {"action": "left_click", "coordinate": [714, 402]})
    t.close()
    check(env.restored == (50, 60), "pointer back where pixel work began")
    t2, b2, env2 = _turn()
    env2.cur = (50, 60)
    env2.untouched = False
    t2.run("computer", {"action": "left_click", "coordinate": [714, 402]})
    t2.close()
    check(env2.restored is None, "Eray touched it: left alone")


# ---------------------------------------------------------------- escape, history, prompt, look-ahead
def test_physical_escape_only():
    from core import brain_util
    from perception import hand_sense

    class _U:
        down = True

        def GetAsyncKeyState(self, vk):
            return 0x8000 if self.down and vk == 0x1B else 0

    class _W:
        user32 = _U()

    class _C:
        windll = _W()

    clock = [100.0]
    sense = hand_sense.HandSense(clock=lambda: clock[0])
    sense._attach_for_tests()
    real_ctypes, real_sense, real_platform = brain_util.ctypes, hand_sense.SENSE, brain_util.sys.platform
    brain_util.ctypes, hand_sense.SENSE = _C(), sense
    try:
        if real_platform != "win32":
            brain_util.sys.platform = "win32"
        brain_util._OWN_ESC.update(until=0.0, mark=None)
        check(brain_util._is_esc_pressed(), "Escape down, none of hers -> cancel")
        brain_util.note_own_escape()
        clock[0] += 0.1
        sense._feed("key", injected=True)
        check(not brain_util._is_esc_pressed(), "her own injected Escape does not cancel her turn")
        clock[0] += 0.1
        sense._feed("key")
        check(brain_util._is_esc_pressed(), "a physical key during her Escape -> cancel")
        brain_util._OWN_ESC.update(until=0.0, mark=None)
        check(brain_util._is_esc_pressed(), "after the grace, a held Escape cancels again")
    finally:
        brain_util.ctypes, hand_sense.SENSE = real_ctypes, real_sense
        brain_util.sys.platform = real_platform
        brain_util._OWN_ESC.update(until=0.0, mark=None)
    from core.arac import girdi

    check(girdi._sends_escape({"keys": "escape"}) and girdi._sends_escape({"keys": "Esc"}), "press_keys escape seen")
    check(girdi._sends_escape({"steps": [{"key": "esc"}]}) and not girdi._sends_escape({"keys": "ctrl+s"}),
          "input_sequence escape seen, others not")


def test_history_batches():
    def msgs(n):
        out = [{"role": "system", "content": "s"}]
        for i in range(n):
            out.append({"role": "tool", "tool_call_id": str(i), "content": [
                {"type": "text", "text": f"t{i}"}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QQ"}}]})
        return out

    m6 = msgs(6)
    check(eyes.trim_old(m6, keep=3, batch=3) == 0, "up to keep+batch nothing changes (cache prefix stable)")
    m7 = msgs(7)
    check(eyes.trim_old(m7, keep=3, batch=3) == 4, "past it: trimmed down to 3 at once")
    check(sum(1 for m in m7 if isinstance(m["content"], list)) == 3, "newest 3 keep their pictures")
    check(eyes.trim_old(msgs(3)) == 1, "the old path (no batch) is unchanged")
    t, _b, _e = _turn()
    check(t.trim(msgs(6)) == 0 and t.trim(msgs(7)) == 4, "the turn uses keep 3 + batch 3")


def test_prompt_rewrite():
    from core.brain_prompts import TOOL_SYSTEM_ADDON

    t, _b, _e = _turn()
    sysmsg = {"role": "system", "content": "kimlik\n\n" + TOOL_SYSTEM_ADDON.strip()}
    dyn = {"role": "system", "content": "İpucu: Bu soru için YALNIZCA `see_screen` yeterlidir (gerekirse monitor=2).",
           "_lucy_effort": "medium"}
    msgs = [sysmsg, {"role": "user", "content": "`see_screen` kullan"}, dyn]
    t.rewrite(msgs)
    s0 = msgs[0]["content"]
    check(CT.HANDS_PARAGRAPH in s0 and "`see_screen`" not in s0, "tool addon: eyes line + hands paragraph")
    check("`see_screen`" in sysmsg["content"], "the original dict is not mutated (replaced)")
    check("switch_display" in msgs[2]["content"] and msgs[2]["_lucy_effort"] == "medium", "dynamic hint follows, keys kept")
    check(msgs[1]["content"] == "`see_screen` kullan", "Eray's words are never rewritten")
    first = json.dumps(msgs)
    t.rewrite(msgs)
    check(json.dumps(msgs) == first and s0.count(CT.HANDS_PARAGRAPH) == 1, "idempotent (cache-stable)")
    off = CT.Turn(_b, "", env=_e)
    m2 = [dict(sysmsg)]
    off.rewrite(m2)
    check(m2[0]["content"] == sysmsg["content"], "inactive: no rewrite")


def test_look_ahead_canvas():
    env = FakeEnv()
    got = CT.look_ahead_capture("ekranda ne var", env=env, model=MODEL)
    check(got and got["hands"] and got["shot"].b64, "look ahead takes the canvas shot")
    env.title = "x"
    try:
        from core.brain_policy import SENSITIVE_WINDOW_KEYWORDS

        env.title = SENSITIVE_WINDOW_KEYWORDS[0]
        check(CT.look_ahead_capture("", env=env, model=MODEL) is None, "sensitive window: no look ahead")
    except ImportError:
        pass
    check(CT.look_ahead_capture("", env=FakeEnv(), model="") is None, "no computer tool: none")
    t, _b, _e = _turn()
    msg = t.adopt_look(got)
    check(msg["role"] == "user" and msg["content"][1]["type"] == "image_url", "user-turn message with the picture")
    check("ÖNDEN ALINAN" in msg["content"][0]["text"] and "ızgara" not in msg["content"][0]["text"], "canvas text, no grid")
    check(t.mapping is got["shot"].mapping and t.last_fp == got["shot"].fp, "the turn adopts the look's display")


def test_judge_counter():
    from core.redline import judge

    prev = judge.set_call(lambda messages, timeout: '{"karar": "serbest"}')
    try:
        n = judge.asked()
        judge._ask([{"role": "user", "content": "x"}])
        check(judge.asked() == n + 1, "each judge call is counted")
    finally:
        judge.set_call(prev)


def test_start_turn_thread_local():
    env = FakeEnv()
    t = CT.start_turn(FakeBrain(env), True, env=env, model=MODEL)
    check(CT.current() is t and t.active, "the turn is current on this thread")
    seen = []
    th = threading.Thread(target=lambda: seen.append(CT.current()))
    th.start()
    th.join()
    check(seen == [None], "not on another thread")
    t.close()
    check(CT.current() is None, "closed")
    off = CT.start_turn(FakeBrain(env), False, env=env, model=MODEL)
    check(not off.active, "a turn without tools has no computer tool")
    off.close()


def test_brain_loop_integration():
    """Real `Jarvis._ask_impl` (the tool_hints_test harness: fake client, fake executor) with the computer tool on."""
    import importlib.util
    from unittest.mock import patch

    spec = importlib.util.spec_from_file_location("_hv2_harness", ROOT / "tests" / "tool_hints_test.py")
    H = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(H)
    ask = "Paint'te tuvale bir daire çiz"

    def script(kw, k):
        if k == 1:
            return H.Msg("", [H.Call("c1", "computer", {"action": "left_click", "coordinate": [714, 402]})])
        return H.Msg("Çizdim, ekranda görünüyor.")

    j, reqs, ran = H.fake_jarvis(script)
    j.tool_definitions = list(j.tool_definitions) + [_fn("see_screen"), _fn("mouse")]
    shared, before = j.tool_definitions, json.dumps(j.tool_definitions)
    extra = (patch("core.hands.computer_tool.brain_model", return_value=MODEL), patch.object(S, "Env", FakeEnv))
    H.patched(lambda: j._ask_impl(ask, route_info=H.tool_route(ask), skip_critic=True), extra=extra)
    names = [CT._tool_name(t) for t in reqs[0]["tools"]]
    check("computer" in names and "switch_display" in names and not {"see_screen", "mouse"} & set(names),
          f"request carries the computer tool, the diet hides the pixel tools {names[-4:]}")
    check(all(json.dumps(r["tools"]) == json.dumps(reqs[0]["tools"]) for r in reqs), "the same list on every request")
    check(j.tool_definitions is shared and json.dumps(j.tool_definitions) == before, "the shared list is untouched")
    check(ran and ran[0][0] == "mouse" and ran[0][1].get("stay") is True, f"the click ran as the existing tool {ran}")
    tool_msgs = [m for m in reqs[1]["messages"] if m.get("role") == "tool"]
    check(tool_msgs and eyes._has_picture(tool_msgs[0]), "the action's result carries a fresh screenshot")
    sys_text = json.dumps([m.get("content") for m in reqs[0]["messages"] if m.get("role") == "system"], ensure_ascii=False)
    check("EKRAN ELİ" in sys_text, "the tool-lane prompt carries the hands paragraph")
    check(CT.current() is None, "the turn closed")


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  ok  {name}")
    print(f"HANDS V2 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
