"""The lean hands (core/hands/lean.py) with a FAKE driver and a fake model: no model call, no input, no window is touched.

Pins: the command language (parse, problems never guessed), lines -> run_steps segments (a menu / wait splits), checks
against a re-read (index, then role + automation id, then role + name), one model call when the checks hold, a second
round with the new read when they do not, the full executor taking over on `fail` / no window, the red-line gate on
every acting driver call.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")
os.environ["JARVIS_HANDS_BACKEND"] = "cua"

from core.hands import cua  # noqa: E402
from core.hands import executor as EX  # noqa: E402
from core.hands import lean as L  # noqa: E402
from core.turn import eyes  # noqa: E402
from tests.hands_cua_test import FakeDrv, FakeResult, _setup, fresh_driver  # noqa: E402
from tests.hands_executor_test import FakeModel, _Msg, _call  # noqa: E402

os.environ["JARVIS_HANDS_BACKEND"] = "cua"
os.environ["JARVIS_HANDS_LEAN"] = "1"
_GFILE = Path(tempfile.mkdtemp(prefix="lean_gal_")) / "lean_galleries.json"
L._gallery_file = lambda: _GFILE      # the hand's gallery memory never touches data/ in tests
L._GALLERIES = {}

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


CALC_TREE = ('window_id=88 pid=7 elements=6 snapshot_id=s0000000a ui_tree_revision=1\n\n- Window "Hesap Makinesi"\n'
             '    - [3] Text "Görüntülenen değer 0" [id=CalculatorResults actions=[text]]\n'
             '    - [10] Button "Üç" [id=num3Button actions=[invoke]]\n'
             '    - [11] Button "Yedi" [id=num7Button actions=[invoke]]\n'
             '    - [12] Button "Çarpı" [id=multiplyButton actions=[invoke]]\n'
             '    - [13] Button "Eşittir" [id=equalButton actions=[invoke]]\n')
CALC_DONE = CALC_TREE.replace("s0000000a", "s0000000b").replace("Görüntülenen değer 0", "Görüntülenen değer 21")


class CalcDrv(FakeDrv):
    def __init__(self, after=CALC_DONE):
        super().__init__()
        self.windows = [{"app_name": "CalculatorApp.exe", "title": "Hesap Makinesi", "pid": 7, "window_id": 88,
                         "layer": 0, "minimized": False}] + self.windows
        self.after = after
        self.acted = False

    async def call_tool(self, name, args_json):
        args = json.loads(args_json)
        if name == "get_window_state" and args.get("window_id") == 88:
            self.calls.append((name, args))
            return FakeResult(self.after if self.acted else CALC_TREE, {"window_id": 88})
        if name == "run_steps":
            self.acted = True
        return await super().call_tool(name, args_json)


def _text_model(*answers):
    return FakeModel([_Msg(a) for a in answers])


# ---------------------------------------------------------------- the language
def test_parse_and_segments():
    known = L.rows(CALC_TREE)
    check(known[3]["id"] == "CalculatorResults" and known[11]["name"] == "Yedi", f"rows {known}")
    cmds, bad = L.parse("click 11; click 12\nclick 10\nclick 13\ncheck 3 ~ 21", known)
    check(not bad and [c.op for c in cmds] == ["click"] * 4 + ["check"], f"{cmds} {bad}")
    cmds, bad = L.parse("click 99", known)
    check(bad and not cmds, "an index not in the tree is a problem, never a guess")
    cmds, bad = L.parse("```\n1. set 3 eski\\nyeni; satır\nkey ctrl+s\nmenu Dosya > Kaydet\nwait 200\ncheck title !~ *\n```",
                        known)
    check(not bad, f"bad {bad}")
    check(cmds[0].op == "set_value" and cmds[0].text == "eski\nyeni; satır", f"set keeps its text whole: {cmds[0].text!r}")
    check(cmds[-1].op == "check" and cmds[-1].n is None and cmds[-1].neg, "title check, negated")
    seg = L.segments(cmds, "s0000000a")
    check([s[0] for s in seg] == ["steps", "menu", "wait"], f"segments {seg}")
    check(seg[0][1][0] == {"tool": "set_value", "args": {"element_token": "s0000000a:3", "value": "eski\nyeni; satır"}}
          and seg[0][1][1] == {"tool": "hotkey", "args": {"keys": ["ctrl", "s"]}}, f"steps {seg[0][1]}")
    check(seg[1][1] == ["Dosya", "Kaydet"] and abs(seg[2][1] - 0.2) < 1e-9, "menu path, wait seconds")
    cmds, bad = L.parse("key enter\ntype merhaba dünya\ntype 3 37", known)
    seg = L.segments(cmds, "s1")[0][1]
    check(seg[0] == {"tool": "press_key", "args": {"key": "enter"}}, "single key -> press_key")
    check(len(bad) == 1 and "alana" in bad[0], f"background typing needs a field: {bad}")
    check(seg[1] == {"tool": "type_text", "args": {"text": "37", "element_token": "s1:3"}}, "type into a row")
    cmds, bad = L.parse('click "Yedi"\nclick Button "Çarpı"\ntype "Görüntülenen" 5\ncheck "Görüntülenen değer" ~ 21', known)
    check(not bad and [c.n for c in cmds] == [11, 12, 3, 3], f"names resolve to rows: {cmds} {bad}")
    cmds, bad = L.parse('click "Olmayan"', known)
    check(bad and "yok" in bad[0], "an unknown name is a problem")
    cmds, bad = L.parse("box tuval 20 10 80 40\nbox tuval 20 40 80 40 50 10\ndrag tuval 20 40 80 40 50 10", known)
    check([c.text for c in cmds] == ["20 10 80 40", "20 40 80 40 50 10"], "box and freehand map to the same input path")
    check(len(bad) == 1 and "dört sayı" in bad[0], "a shape box takes two corners, a freehand stroke can take more")


def test_evaluate_finds_moved_elements():
    first = L.rows(CALC_TREE)
    moved = L.rows(CALC_DONE.replace("[3] Text", "[5] Text"))
    ok, facts = L.evaluate([L.Cmd("check", 3, "21")], first, moved, "Hesap Makinesi")
    check(ok and "21" in facts[0], f"found by automation id after renumbering: {facts}")
    reused = {**moved, 3: {**first[3], "id": "PreviousResult", "name": "121"}}
    check(L._index_of(first[3], 3, reused) == 5, "a different result occupied the old display index")
    check(L._find(first[3], 3, {3: reused[3]}) is None, "a different field cannot verify the job")
    ok, facts = L.evaluate([L.Cmd("check", 3, "?")], first, L.rows(CALC_DONE), "")
    check(ok and "Görüntülenen değer 21" in facts[0], "a '?' check reads the value")
    ok, facts = L.evaluate([L.Cmd("check", None, "*", neg=True)], {}, {}, "*a.txt - Not Defteri")
    check(not ok and "içermesin" in facts[0], "unsaved title fails the check")
    ok, _ = L.evaluate([L.Cmd("check", None, "İSTANBUL")], {}, {}, "istanbul.txt")
    check(ok, "Turkish-folded comparison")


# ---------------------------------------------------------------- the job
def test_one_call_when_checks_hold():
    d, fake, old = fresh_driver(CalcDrv())
    cua.BOOK.clear()
    try:
        t, brain, env = _setup()
        model = _text_model("click 11\nclick 12\nclick 10\nclick 13\ncheck 3 ~ 21")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "Hesap Makinesi'nde 7 çarpı 3", "pencere": "Hesap Makinesi"}, None)
        check(res.startswith("[ekranda_yap] Yapıldı, doğrulandı") and "21" in res, f"report: {res}")
        check(len(model.requests) == 1, f"ONE model call, got {len(model.requests)}")
        r0 = model.requests[0]
        check(not r0.get("tools") and r0["messages"][0]["content"] == L.SYSTEM, "no tool schemas, the lean system prompt")
        check("[11] Button \"Yedi\"" in r0["messages"][1]["content"], "the window's tree is in the request")
        ran = [c for c in fake.calls if c[0] == "run_steps"]
        check(len(ran) == 1 and len(ran[0][1]["steps"]) == 4, f"one batch of 4 steps: {ran}")
        check(ran[0][1]["steps"][0]["args"]["element_token"] == "s0000000a:11", "tokens of the read the model saw")
        gated = [c for c in brain.calls if c[0] == "cua"]
        check(len(gated) == 1 and gated[0][1]["tool"] == "run_steps", "the acting call went through the gate")
    finally:
        cua.set_driver(old)


def test_failed_check_gets_a_second_round():
    d, fake, old = fresh_driver(CalcDrv(after=CALC_TREE.replace("s0000000a", "s0000000c")))
    try:
        t, brain, env = _setup()
        model = _text_model("click 11\ncheck 3 ~ 21", "done ekranda 0 kaldı, iş bitti sayılır")
        ex = EX.Executor(t, create=model)
        old_settle = L.SETTLE_SEC
        L.SETTLE_SEC = 0.0
        try:
            with eyes.collecting():
                res = ex.run({"gorev": "7 çarpı 3", "pencere": "hesap makinesi"}, None)
        finally:
            L.SETTLE_SEC = old_settle
        check(len(model.requests) == 2, f"a failed check -> one more round, got {len(model.requests)}")
        second = next(m["content"] for m in model.requests[1]["messages"]
                      if m["role"] == "user" and m["content"].startswith("Sonuç"))
        check("kontrol tutmadı" in second and "s0000000c" in second, f"the model sees why + the new read: {second[:200]}")
        check(res.startswith("YAPILMADI") and "kanıtlayamadı" in res, f"a bare done after a failed check is no done: {res}")
    finally:
        cua.set_driver(old)


def test_fail_and_missing_window_hand_over():
    d, fake, old = fresh_driver(CalcDrv())
    try:
        t, brain, env = _setup()
        # lean says fail -> the full executor gets the job with the note
        model = FakeModel([_Msg("fail bu pencerede yazı alanı yok"),
                           _Msg("Yapıldı: -; Sıradaki: -", [_call(1, "run_steps", {"pid": 7, "window_id": 88, "steps": [
                               {"tool": "click", "args": {"element_token": "s0000000a:11"}}]})]),
                           _Msg("Yapıldı.")])
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "x", "pencere": "Hesap Makinesi"}, None)
        check(len(model.requests) == 3 and model.requests[1].get("tools"), "the full executor took over with its tools")
        check("yalın el vazgeçti" in model.requests[1]["messages"][1]["content"], "it knows what the lean hands said")
        check(res.startswith("[ekranda_yap]"), f"report {res}")
        # no window by that name -> straight to the full executor, no lean model call
        model = FakeModel([_Msg("Yapıldı: tamam")])
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            ex.run({"gorev": "x", "pencere": "Olmayan Pencere"}, None)
        check(len(model.requests) == 1 and model.requests[0].get("tools"), "no lean call without a window")
    finally:
        cua.set_driver(old)


def test_unreadable_lines_never_run():
    d, fake, old = fresh_driver(CalcDrv())
    try:
        t, brain, env = _setup()
        model = _text_model("Tabii! Şöyle yapalım: click 99", "click 11\ncheck 3 ~ 21")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "x", "pencere": "Hesap Makinesi"}, None)
        ran = [c for c in fake.calls if c[0] == "run_steps"]
        check(len(ran) == 1 and len(ran[0][1]["steps"]) == 1, f"only the clean second answer ran: {ran}")
        check(any("okunamadı" in str(m["content"]) for m in model.requests[1]["messages"] if m["role"] == "user"),
              "the model hears which lines failed")
        check(res.startswith("[ekranda_yap] Yapıldı"), res)
    finally:
        cua.set_driver(old)


class RefusingDrv(CalcDrv):
    """Refuses the background hotkey once, the way the driver words it on Win11 Notepad."""

    def __init__(self):
        super().__init__()
        self.refused = False

    async def call_tool(self, name, args_json):
        args = json.loads(args_json)
        if name == "run_steps" and not self.refused and any(s.get("tool") == "hotkey" for s in args.get("steps") or ()):
            self.refused = True
            self.calls.append((name, args))
            return FakeResult("run_steps: step 2 of 3 failed; 1 step(s) ran before it, 1 not run\n2. hotkey ERROR (action): "
                              "Background delivery of ctrl+s is not available on this modern XAML / UWP target; retry "
                              "with foreground_fallback:true",
                              {"ok": False, "failed_step": 2, "executed": 1, "total": 3})
        return await super().call_tool(name, args_json)


def _wrapping(brain):
    """The real brain hands a driver result back inside the red line's data boundary (`<dis_veri kaynak="cua">`)."""
    from core.redline import icerik

    inner = brain._execute_tool

    def run(name, args, question="", on_approval=None):
        r = inner(name, args, question, on_approval)
        return icerik.sar(name, r) if name == "cua" else r

    brain._execute_tool = run
    return brain


def test_refused_background_key_goes_again_in_front():
    from core.hands import cua_input

    d, fake, old = fresh_driver(RefusingDrv())
    old_idle = cua_input.eray_idle_for
    cua_input.eray_idle_for = lambda span: True
    try:
        t, brain, env = _setup()
        _wrapping(brain)        # live 12-16: the refusal came back wrapped and was never healed
        model = _text_model("click 11\nkey ctrl+s\nclick 13\ncheck 3 ~ 21")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "x", "pencere": "Hesap Makinesi"}, None)
        ran = [c[1] for c in fake.calls if c[0] == "run_steps"]
        check(len(ran) == 3, f"batch, the refused step alone, the rest: {ran}")
        check(ran[1]["steps"] == [{"tool": "hotkey", "args": {"keys": ["ctrl", "s"]}}]
              and ran[1].get("foreground_fallback") is True, f"only the refused step in front: {ran[1]}")
        check(ran[2]["steps"][0]["tool"] == "click" and "foreground_fallback" not in ran[2], "the rest back in the background")
        gated = [c for c in brain.calls if c[0] == "cua"]
        check(len(gated) == 3, "every re-send went through the gate again")
        check(len(model.requests) == 1 and res.startswith("[ekranda_yap] Yapıldı"), f"no extra model call: {res}")
    finally:
        cua_input.eray_idle_for = old_idle
        cua.set_driver(old)


def test_refused_typing_is_not_resent():
    d, fake, old = fresh_driver(RefusingDrv())
    try:
        steps = [{"tool": "type_text", "args": {"text": "x"}}]
        ln = L.Lean.__new__(L.Lean)
        res = "YAPILMADI — run_steps: step 1 of 1 failed\nBackground delivery refused; retry with foreground_fallback"
        ln.turn = None
        check(ln._heal_foreground(steps, res, None, "", None) == res, "a refused typing comes back to the model as is")
    finally:
        cua.set_driver(old)


def test_a_check_true_before_proves_nothing():
    d, fake, old = fresh_driver(CalcDrv(after=CALC_TREE.replace("s0000000a", "s0000000d")))
    try:
        t, brain, env = _setup()
        # round 1: the button name held before the job -> not proof; round 2: a real change is asked for
        model = _text_model("click 11\ncheck 11 ~ Yedi", "done denedim")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "x", "pencere": "Hesap Makinesi"}, None)
        check(len(model.requests) == 2, f"a check that held before the job gets another round: {len(model.requests)}")
        msg = next(m["content"] for m in model.requests[1]["messages"] if m["role"] == "user" and m["content"].startswith("Sonuç"))
        check("kanıtlamıyor" in msg, f"the model hears why: {msg[:160]}")
        check(res.startswith("YAPILMADI") and "doğrulandı" not in res, f"an unproven job is not done: {res}")
    finally:
        cua.set_driver(old)
    first = L.rows(CALC_TREE)
    before = (first, "Hesap Makinesi", "")
    after_same = (L.rows(CALC_TREE), "Hesap Makinesi", "")
    after_new = (L.rows(CALC_DONE), "Hesap Makinesi", "")
    check(not L.proves([L.Cmd("check", 3, "?")], first, before, after_same), "an unchanged read value proves nothing")
    check(L.proves([L.Cmd("check", 3, "?")], first, before, after_new), "a changed read value proves the job")
    check(L.proves([L.Cmd("check", L.CLIP, "Ω")], first, (first, "", "abc"), (first, "", "Ω")), "clipboard got it")
    check(not L.proves([L.Cmd("check", L.CLIP, "Ω")], first, (first, "", "Ω"), (first, "", "Ω")), "clipboard had it")
    cmds, bad = L.parse("check pano ~ Ω", first)
    check(not bad and cmds[0].n == L.CLIP and cmds[0].text == "Ω", f"clipboard check parses: {cmds} {bad}")


class ClosedCalcDrv(CalcDrv):
    """Calculator is not open; launching it (hidden) brings its window."""

    def __init__(self):
        super().__init__()
        self.calc = self.windows.pop(0)

    async def call_tool(self, name, args_json):
        args = json.loads(args_json)
        if name == "list_apps":
            self.calls.append((name, args))
            return FakeResult("apps", {"apps": [
                {"name": "Hesap Makinesi", "launch_path": "shell:appsFolder\\Microsoft.WindowsCalculator!App"},
                {"name": "Hesap Tablosu Pro", "launch_path": "C:\\x.exe"},
                {"name": "Not Defteri", "launch_path": "shell:appsFolder\\Microsoft.WindowsNotepad!App"}]})
        if name == "launch_app":
            self.calls.append((name, args))
            self.windows.insert(0, self.calc)
            return FakeResult("launched")
        return await super().call_tool(name, args_json)


def test_closed_app_is_launched_hidden():
    d, fake, old = fresh_driver(ClosedCalcDrv())
    try:
        t, brain, env = _setup()
        model = _text_model("click 11\nclick 12\nclick 10\nclick 13\ncheck 3 ~ 21")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "7 çarpı 3", "pencere": "Hesap Makinesi"}, None)
        launched = [c[1] for c in fake.calls if c[0] == "launch_app"]
        check(launched == [{"launch_path": "shell:appsFolder\\Microsoft.WindowsCalculator!App", "session": "lucy-hands"}]
              or (len(launched) == 1 and launched[0]["launch_path"].endswith("Calculator!App")), f"launched {launched}")
        check(any(c[0] == "cua" and c[1]["tool"] == "launch_app" for c in brain.calls), "the launch went through the gate")
        check(len(model.requests) == 1 and res.startswith("[ekranda_yap] Yapıldı, doğrulandı"), f"one call: {res}")
    finally:
        cua.set_driver(old)
    d, fake, old = fresh_driver(ClosedCalcDrv())
    try:
        check(L.find_app("hesap") is None, "two apps contain 'hesap' -> no guess")
        check(L.find_app("not defteri")["name"] == "Not Defteri", "an exact name wins")
    finally:
        cua.set_driver(old)


def test_her_own_steps_need_no_model():
    d, fake, old = fresh_driver(CalcDrv())
    try:
        t, brain, env = _setup()
        model = _text_model("click 11\ncheck 3 ~ 21")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "7 çarpı 3", "pencere": "Hesap Makinesi",
                          "adimlar": 'click "Yedi"\nclick "Çarpı"\nclick "Üç"\nclick "Eşittir"\ncheck "Görüntülenen değer" ~ 21'}, None)
        check(len(model.requests) == 0, f"Lucy's own lines ran with NO model call: {len(model.requests)}")
        check(res.startswith("[ekranda_yap] Yapıldı, doğrulandı") and "0 çağrı" in res, f"report: {res}")
        ran = [c[1] for c in fake.calls if c[0] == "run_steps"]
        check([st["args"]["element_token"] for st in ran[0]["steps"]] == ["s0000000a:11", "s0000000a:12", "s0000000a:10",
                                                                         "s0000000a:13"], f"names -> tokens: {ran}")
    finally:
        cua.set_driver(old)
    d, fake, old = fresh_driver(CalcDrv())
    try:
        t, brain, env = _setup()
        model = _text_model("click 11\nclick 12\nclick 10\nclick 13\ncheck 3 ~ 21")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "7 çarpı 3", "pencere": "Hesap Makinesi", "adimlar": 'click "Sekiz"'}, None)
        check(len(model.requests) == 1, "a name that does not resolve brings the lean model in once")
        check(res.startswith("[ekranda_yap] Yapıldı"), res)
    finally:
        cua.set_driver(old)


NP_CLOSED = ('window_id=77 pid=9 elements=3 snapshot_id=s00000031 ui_tree_revision=1\n\n- Window "*a.txt - Not Defteri"\n'
             '    - [0] Document "Metin düzenleyici" [value="eski" actions=[set_value,text,scroll]]\n'
             '    - [7] MenuItem "Dosya" [id=File actions=[invoke,expand]]\n'
             '    - [8] MenuItem "Düzenle" [id=Edit actions=[invoke,expand]]\n')
NP_OPEN = ('window_id=77 pid=9 elements=5 snapshot_id=s00000032 ui_tree_revision=2\n\n- Window "*a.txt - Not Defteri"\n'
           '    - [0] Document "Metin düzenleyici" [value="eski\ngünlük" actions=[set_value,text,scroll]]\n'
           '    - [11] MenuItem "Kaydet" [actions=[invoke]]\n'
           '    - [15] MenuItem "Tümünü kaydet" [actions=[invoke]]\n'
           '    - [41] MenuItem "Dosya" [id=File actions=[invoke,expand]]\n')


class WinUiNotepadDrv(FakeDrv):
    """Win11 Notepad as probed 12-16: `invoke_menu` cannot find its WinUI menu; a UIA Invoke on "Dosya" opens it in the
    background and "Kaydet" saves (the title loses its '*')."""

    def __init__(self):
        super().__init__()
        self.windows[0]["title"] = "*a.txt - Not Defteri"
        self.menu_open = False
        self.saved = False

    async def call_tool(self, name, args_json):
        args = json.loads(args_json)
        if name == "invoke_menu":
            self.calls.append((name, args))
            # live, the driver returns this as an ORDINARY result (no error flag): the walk must still start
            return FakeResult("menu path segment 1 was not found | Next: That menu path or option does not exist", {})
        if name == "get_window_state" and args.get("window_id") == 77:
            self.calls.append((name, args))
            return FakeResult(NP_OPEN if self.menu_open else NP_CLOSED, {"window_id": 77})
        if name == "run_steps":
            for st in args.get("steps") or ():
                tok = str((st.get("args") or {}).get("element_token") or "")
                if st.get("tool") == "click" and tok == "s00000031:7":
                    self.menu_open = True
                elif st.get("tool") == "click" and tok == "s00000032:11" and self.menu_open:
                    self.menu_open, self.saved = False, True
                    self.windows[0]["title"] = "a.txt - Not Defteri"
        return await super().call_tool(name, args_json)


def test_menu_walked_when_the_driver_cannot_find_it():
    from core.hands import cua_run

    d, fake, old = fresh_driver(WinUiNotepadDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]   # the real call reads a Win32 handle
    try:
        t, brain, env = _setup()
        model = _text_model("set 0 eski\\ngünlük\nmenu Dosya > Kaydet\ncheck title !~ *")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "sonuna günlük ekle ve kaydet", "pencere": "Not Defteri"}, None)
        check(fake.saved, f"the walked menu saved: {fake.calls}")
        check(res.startswith("[ekranda_yap] Yapıldı, doğrulandı"), f"proven by the title: {res}")
        check(len(model.requests) == 1, f"no extra model call for the walk: {len(model.requests)}")
        gated = [c[1]["tool"] for c in brain.calls if c[0] == "cua"]
        check(gated == ["run_steps", "invoke_menu", "run_steps", "run_steps"], f"every walk click through the gate: {gated}")
        check("yok sayar" in L.SYSTEM and "menu Dosya > Kaydet" in L.SYSTEM,
          "the hands are told a quiet shortcut may be ignored and the menu is fast and sure")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title


def test_menu_then_steps_waits_for_a_new_round():
    from core.hands import cua_run

    d, fake, old = fresh_driver(WinUiNotepadDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]   # the real call reads a Win32 handle
    try:
        t, brain, env = _setup()
        model = _text_model("menu Dosya > Kaydet\nclick 8\ncheck title !~ *", "done kaydedildi")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            ex.run({"gorev": "kaydet", "pencere": "Not Defteri"}, None)
        second = next((m["content"] for m in model.requests[1]["messages"] if m["role"] == "user"
                       and str(m["content"]).startswith("Sonuç")), "") if len(model.requests) > 1 else ""
        check("ÇALIŞMADI" in second, f"steps after a walked menu are not sent with stale tokens: {second[:200]}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title


class HalfOpenMenuDrv(WinUiNotepadDrv):
    """The live 12-16 shape: `invoke_menu` opens "Dosya", cannot find "Kaydet" in the flyout and leaves it open."""

    async def call_tool(self, name, args_json):
        if name == "invoke_menu":
            self.menu_open = True
        return await super().call_tool(name, args_json)


def test_an_open_menu_is_not_clicked_shut():
    from core.hands import cua_run

    d, fake, old = fresh_driver(HalfOpenMenuDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        model = _text_model("set 0 eski\\ngünlük\nmenu Dosya > Kaydet\ncheck title !~ *")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "kaydet", "pencere": "Not Defteri"}, None)
        clicks = [st["args"]["element_token"] for c in fake.calls if c[0] == "run_steps" for st in c[1]["steps"]
                  if st["tool"] == "click"]
        check(fake.saved and clicks == ["s00000032:11"], f"Kaydet straight from the open flyout: {clicks}")
        check(res.startswith("[ekranda_yap] Yapıldı, doğrulandı"), res)
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title


def test_a_failed_check_cannot_be_dropped():
    from core.hands import cua_run

    d, fake, old = fresh_driver(WinUiNotepadDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    old_settle = L.SETTLE_SEC
    L.SETTLE_SEC = 0.0
    try:
        t, brain, env = _setup()
        # round 1 forgets to save; round 2 checks only the text; round 3 says done: the unsaved file is no "done"
        model = _text_model("set 0 eski\\ngünlük\ncheck title !~ *", "check 0 ~ günlük", "done kaydedildi")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "ekle ve kaydet", "pencere": "Not Defteri"}, None)
        msgs = model.requests[1]["messages"]     # the list grows by reference: it holds every round
        i = next(k for k, m in enumerate(msgs) if m["role"] == "assistant" and m["content"] == "check 0 ~ günlük")
        after2 = msgs[i + 1]["content"] if i + 1 < len(msgs) else ""
        check("başlık" in after2, f"round 2 was judged on the title check it left out too: {after2[:200]}")
        check(res.startswith("YAPILMADI") and "doğrulandı" not in res, f"no done for an unsaved file: {res[:200]}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        L.SETTLE_SEC = old_settle


def test_lucys_lines_are_hers_and_bad_lines_are_noted():
    d, fake, old = fresh_driver(CalcDrv())
    try:
        t, brain, env = _setup()
        model = _text_model("click 11\ncheck 3 ~ 21")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            ex.run({"gorev": "x", "pencere": "Hesap Makinesi", "adimlar": "click \"Olmayan\"\ncheck 3 ~ 21"}, None)
        msgs = model.requests[0]["messages"]
        check(not any(m["role"] == "assistant" and "Olmayan" in str(m["content"]) for m in msgs),
              "her lines are not shown as the model's own answer")
        check(any(m["role"] == "assistant" and m["content"].startswith("click 11") for m in msgs),
              "the model's own answer is its own")
        check(any("Lucy bu iş için" in str(m["content"]) for m in msgs), "the model sees them as Lucy's")
    finally:
        cua.set_driver(old)


CHARMAP = ('window_id=5 pid=4 elements=4 snapshot_id=s00000041 ui_tree_revision=1\n\n- Window "Karakter Eşlem"\n'
           '  - Pane "Karakter Kılavuzu" [id=108]\n'
           '  - [0] Edit "Kopyalanan karakterler :" [id=104 actions=[set_value,text]]\n'
           '  - [2] Button "Kopyala" [id=102 enabled=false actions=[invoke]]\n'
           '  - Text "Seçili Karakter:" [id=500]\n'
           '  - Text "U+0021: Ünlem İşareti" [id=501]\n'
           '  - [7] Edit "Unicode\'a git :" [id=701 actions=[set_value]]\n')


def test_read_only_rows_are_checked_never_touched():
    known = L.rows(CHARMAP)
    ro = [k for k in known if k <= L.READ_ONLY]
    check(len(ro) >= 3 and all(k < 0 for k in ro), f"lines with no [N] are kept as read-only rows: {ro}")
    cmds, bad = L.parse("check 501 ~ U+03A9", known)
    check(not bad and cmds[0].n in ro and known[cmds[0].n]["id"] == "501", f"an automation id names a row: {cmds} {bad}")
    cmds, bad = L.parse('check "U+0021" ~ Ünlem', known)
    check(not bad and known[cmds[0].n]["id"] == "501", f"a read-only row by name: {cmds} {bad}")
    cmds, bad = L.parse("click 501", known)
    check(not cmds and bad and "yalnız okunur" in bad[0], f"a read-only row is never acted on: {bad}")
    cmds, bad = L.parse('click "Kopyala"', known)
    check(not bad and cmds[0].n == 2, "acting names search the numbered rows")
    after = L.rows(CHARMAP.replace("U+0021: Ünlem İşareti", "U+03A9: Yunanca Büyük Omega Harfi"))
    ok, facts = L.evaluate([L.Cmd("check", L.parse("check 501 ~ x", known)[0][0].n, "U+03A9")], known, after, "")
    check(ok and "Omega" in facts[0] and "501" in facts[0], f"the check reads the new text: {facts}")


def test_multi_line_values_are_read_whole():
    # the driver writes Notepad's document "eski\r..." over several physical lines; read per line it was empty (12-16)
    tree = ('window_id=1 snapshot_id=s1\n- Window "a.txt, Not Defteri"\n'
            '    - [0] Document "Metin düzenleyici" [value="eski\r\n- madde\r\nson" actions=[set_value]]\n'
            '    - [8] MenuItem "Dosya" [id=File actions=[invoke,expand]]\n')
    known = L.rows(tree)
    check(known[0]["value"] == "eski\n- madde\nson" and known[8]["name"] == "Dosya",
          f"a value with line breaks stays one row, and the rows after it stay rows: {known}")
    cmds, bad = L.parse("set 0 günlük", known)
    check(bad and "veri kaybı" in bad[0], "the guard sees the whole old text")
    cmds, bad = L.parse("set 0 eski\\n- madde\\nson\\ngünlük", known)
    check(not bad and cmds[0].text.endswith("son\ngünlük"), f"old + new passes: {bad}")
    cmds, bad = L.parse("set 0 eski\n- madde\nson\ngünlük\nmenu Dosya > Kaydet", known)
    check(not bad and len(cmds) == 2 and cmds[0].text.count("\n") == 3, f"the set text may run over lines: {cmds} {bad}")


def test_a_read_is_not_a_proof_and_the_clipboard_stays_private():
    first = L.rows(CALC_TREE)
    later = L.rows(CALC_DONE)
    checks = [L.Cmd("check", 3, "?")]
    check(L.proof(checks, first, (first, "", ""), (later, "", "")) == "read", "a changed `?` read is a read, not a proof")
    check(L.proof([L.Cmd("check", 3, "21")], first, (first, "", ""), (later, "", "")) == "check", "an expected text is")
    cmds, bad = L.parse("set 3 ?", first)
    check(not cmds and bad and "okuma" in bad[0], f"'?' is never written into a field: {bad}")
    cmds, bad = L.parse('set! 3 ""', first)
    check(not bad, "set! may clear a field on purpose")
    ok, facts = L.evaluate([L.Cmd("check", L.CLIP, "Ω")], first, first, "", "gizli-şifre", "gizli-şifre")
    check(not ok and "gizli" not in facts[0] and "değişmedi" in facts[0], f"Eray's own clipboard is never echoed: {facts}")
    ok, facts = L.evaluate([L.Cmd("check", L.CLIP, "Ω")], first, first, "", "Ω", "eski")
    check(ok and "Ω" in facts[0], "the job's own copy is shown")


def test_no_silent_overwrite_and_id_names():
    doc = L.rows('- [0] Document "Metin düzenleyici" [value="eski satır" actions=[set_value]]\n'
                 '- [1] Edit "Ara" [value="" actions=[set_value]]\n')
    cmds, bad = L.parse("set 0 günlük satır", doc)
    check(not cmds and bad and "veri kaybı" in bad[0], f"setting a full field without its old text is refused: {bad}")
    cmds, bad = L.parse("set 0 eski satır\\ngünlük satır", doc)
    check(not bad and cmds[0].text == "eski satır\ngünlük satır", "old + new passes")
    cmds, bad = L.parse("set! 0 yepyeni", doc)
    check(not bad and cmds[0].op == "set_value" and cmds[0].neg, "set! replaces on purpose")
    cmds, bad = L.parse("set 1 omega", doc)
    check(not bad, "an empty field takes any value")
    known = L.rows(CALC_TREE)
    cmds, bad = L.parse('click "3"\nclick "multiply"', known)
    check(not bad and [c.n for c in cmds] == [10, 12], f"automation ids name buttons when names do not: {cmds} {bad}")


class _Img:
    def __init__(self, png: bytes):
        import base64

        self.data_base64 = base64.b64encode(png).decode()
        self.mime_type = "image/png"


PAINT_TREE = ('window_id=77 pid=9 elements=3 snapshot_id=s00000040 ui_tree_revision=1\n\n- Window "a.png - Paint"\n'
              '    - [0] Button "Dikdörtgen" [actions=[toggle]]\n'
              '    - [1] Pane [actions=[scroll]]\n')


class CanvasDrv(FakeDrv):
    """Paint as probed 12-16: the canvas has no UIA element (one big pane holds it), posted drags draw nothing, a real
    (foreground) drag draws. The picture: a grey workspace with a white 200x150 image at (100, 75)."""

    def __init__(self, draws_in_front=True):
        super().__init__()
        self.windows[0]["title"] = "a.png - Paint"
        self.draws_in_front = draws_in_front
        self.drawn = False
        self.drags = []
        self.batches = []          # the steps of every run_steps call
        self.refuse_first = False  # the driver lost its picture frame once (live 12-16)

    def _png(self) -> bytes:
        import io as _io

        from PIL import Image, ImageDraw

        im = Image.new("RGB", (400, 300), (40, 40, 40))
        dr = ImageDraw.Draw(im)
        dr.rectangle([100, 75, 299, 224], fill=(255, 255, 255))
        if self.drawn:
            dr.line([120, 90, 280, 210], fill=(0, 0, 0), width=2)
        b = _io.BytesIO()
        im.save(b, "PNG")
        return b.getvalue()

    async def call_tool(self, name, args_json):
        args = json.loads(args_json)
        if name == "get_window_state" and args.get("window_id") == 77:
            self.calls.append((name, args))
            if args.get("tree_format") == "elements" or args.get("include_accessibility_tree") is False:
                r = FakeResult("read", {"window_bounds": {"x": -800, "y": 0, "width": 800, "height": 600},
                                        "elements": [{"element_token": "s00000041:1", "role": "Pane", "name": "",
                                                      "frame": {"x": -800, "y": 0, "w": 800, "h": 600}}]})
                r.images = [_Img(self._png())]
                return r
            return FakeResult(PAINT_TREE, {"window_id": 77})
        if name == "run_steps":
            self.calls.append((name, args))
            self.batches.append(list(args.get("steps") or ()))
            if self.refuse_first and any(st.get("tool") == "drag" for st in args.get("steps") or ()):
                self.refuse_first = False
                n = len(args.get("steps") or ())
                return FakeResult(f"run_steps: step 1 of {n} failed; 0 step(s) ran before it\n1. click ERROR (action): "
                                  "No screenshot frame for window 77: its latest read had no screenshot",
                                  {"ok": False, "failed_step": 1, "executed": 0, "total": n}, is_error=True)
            for st in args.get("steps") or ():
                if st.get("tool") == "drag":
                    a = st.get("args") or {}
                    self.drags.append(a)
                    if a.get("delivery_mode") == "foreground" and self.draws_in_front:
                        self.drawn = True
            return FakeResult("run_steps: 1/1 steps ok\n1. drag ok: Sent, effect not verified", {})
        return await super().call_tool(name, args_json)


def _quiet_gate():
    from core.hands import cua_input as CI

    saved = (CI.eray_idle_for, CI.cursor_pos, CI.set_cursor, CI._sleep, CI.MAX_WAIT_SEC, CI.front_window, CI.refront)
    CI.eray_idle_for = lambda span: True
    CI.cursor_pos = lambda: (1, 1)
    CI.set_cursor = lambda p: None
    CI._sleep = lambda s: None
    CI.MAX_WAIT_SEC = 0.0
    CI.front_window = lambda: 5
    CI.refront = lambda h: None
    return saved


def _restore_gate(saved):
    from core.hands import cua_input as CI

    (CI.eray_idle_for, CI.cursor_pos, CI.set_cursor, CI._sleep, CI.MAX_WAIT_SEC, CI.front_window, CI.refront) = saved


def test_canvas_drags_go_real_in_one_batch_and_the_hand_looks():
    """Bench 12-16 (house: three loose strokes, 175 s): a call per stroke, background first, a refusal never seen. Now
    every drag of a round is ONE real-input batch, each stroke after a press on the surface's margin (finishes an
    editable shape, closes an open gallery), and the hand model SEES the drawing before Lucy hears "done"."""
    from core.hands import cua_run

    saved = _quiet_gate()
    d, fake, old = fresh_driver(CanvasDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        _wrapping(brain)
        model = _text_model("click 0\ndrag 1 10 10 90 90\ndrag 1 20 70 50 30 80 70\ndone", "done çatı ve çizgi tuvalde")
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "Paint'te bir ev çiz", "pencere": "Paint"}, None)
        check(fake.drawn, f"drawn: {res}")
        check(all(a.get("delivery_mode") == "foreground" for a in fake.drags) and len(fake.drags) == 3,
              f"every stroke is real input at once, no quiet try first: {fake.drags}")
        drag_batches = [b for b in fake.batches if any(st["tool"] == "drag" for st in b)]
        check(len(drag_batches) == 1, f"all strokes of the round in ONE call: {len(drag_batches)}")
        tools = [st["tool"] for st in drag_batches[0]]
        check(tools == ["click", "click", "drag", "click", "drag", "click", "drag", "click"],
              f"a margin press before every stroke (the first twice) and after the last: {tools}")
        press = drag_batches[0][1]["args"]
        check(drag_batches[0][0]["args"]["x"] != press["x"], "the double first press is not a double-click")
        # picture scale 400/800 = 0.5; the white image is at picture (100..300, 75..225); the margin is outside it
        check(press.get("delivery_mode") == "foreground" and not (100 <= press["x"] <= 300 and 75 <= press["y"] <= 225),
              f"the press lands on the margin, never on the picture: {press}")
        a = fake.drags[0]
        check(115 <= a["from_x"] <= 125 and 85 <= a["from_y"] <= 95 and 275 <= a["to_x"] <= 285
              and 205 <= a["to_y"] <= 215, f"percent of the PICTURE, not of the pane: {a}")
        check((fake.drags[1]["to_x"], fake.drags[1]["to_y"]) == (fake.drags[2]["from_x"], fake.drags[2]["from_y"]),
              f"a path's strokes join: {fake.drags}")
        check(len(model.requests) == 2, f"one call to act, one to look: {len(model.requests)}")
        looks = [m for m in model.requests[1]["messages"] if m.get("role") == "user" and isinstance(m.get("content"), list)]
        look = json.dumps(looks[-1:], ensure_ascii=False)
        check("image_url" in look and "Resme işe göre bak" in look, "the hand model sees its drawing before 'done'")
        check("el bitmiş resme bakıp" in res, f"Lucy hears the drawing was looked at: {res[:160]}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_a_drag_that_changes_nothing_is_not_done():
    from core.hands import cua_run

    saved = _quiet_gate()
    d, fake, old = fresh_driver(CanvasDrv(draws_in_front=False))
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        ex = EX.Executor(t, create=_text_model("drag 1 10 10 90 90\ndone", "fail tuvale çizilemiyor"))
        with eyes.collecting():
            res = ex.run({"gorev": "Paint'te bir çizgi çiz", "pencere": "Paint"}, None)
        check("iz bırakmadı" in json.dumps(ex.steps, ensure_ascii=False) + res or "Yapıldı" not in res,
              f"no ink, no 'done': {res[:200]}")
        check(not res.startswith("[ekranda_yap] Yapıldı") and "Çizildi" not in res, f"never reported as done: {res[:120]}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_a_refused_batch_is_seen_through_the_data_boundary():
    """Live 12-16: the driver refused strokes ("No screenshot frame"), the refusal came back as `<dis_veri ...>YAPILMADI`
    and `startswith("YAPILMADI")` never saw it. Now it is seen: a fresh look, the batch once more."""
    from core.hands import cua_run

    saved = _quiet_gate()
    d, fake, old = fresh_driver(CanvasDrv())
    fake.refuse_first = True
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        _wrapping(brain)
        check(L.stopped('<dis_veri kaynak="cua">\nYAPILMADI — x\n</dis_veri>') and not L.stopped("run_steps: 1/1 ok"),
              "a wrapped refusal is a refusal")
        with eyes.collecting():
            res = EX.Executor(t, create=_text_model("drag 1 20 70 50 30 80 70\ndone", "done çatı")).run(
                {"gorev": "Paint'te bir çatı çiz", "pencere": "Paint"}, None)
        drag_batches = [b for b in fake.batches if any(st["tool"] == "drag" for st in b)]
        check(len(drag_batches) == 2 and fake.drawn, f"the refused batch went once more after a fresh look: {len(drag_batches)}")
        check("Çizildi" in res, f"reported as drawn: {res[:160]}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_only_her_done_after_the_look_finishes_a_drawing():
    """Bench 12-16: the round after the look only opened a gallery (to fix the roof), a carried title check held, and the
    old drawing went to Lucy as finished, never saved. Ink is evidence only for the round that drew it, or with the
    hand's own `done` after it saw the picture."""
    from core.hands import cua_run

    saved = _quiet_gate()
    d, fake, old = fresh_driver(CanvasDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        model = _text_model("drag 1 10 10 90 90\ncheck title !~ *", "click 0", "done ev tuvalde")
        with eyes.collecting():
            res = EX.Executor(t, create=model).run({"gorev": "Paint'te bir ev çiz", "pencere": "Paint"}, None)
        check(len(model.requests) == 3, f"a round that only clicks is not the end: {len(model.requests)} {res[:120]}")
        check("el bitmiş resme bakıp" in res and "ev tuvalde" in res, f"her done after the look: {res[:160]}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_steps_after_a_drawing_follow_the_renumbered_tree():
    """U03 12-16: the margin press closed Paint's shape flyout, the tree renumbered, and "click 31" written against the
    open flyout named another element. After a drawing batch, later steps are found again by role + name."""
    from core.hands import cua_run

    open_tree = ('window_id=77 pid=9 elements=3 snapshot_id=s00000060 ui_tree_revision=1\n\n- Window "a.png - Paint"\n'
                 '    - [0] Button "Dikdörtgen" [actions=[toggle]]\n    - [1] Pane [actions=[scroll]]\n'
                 '    - [2] Button "Kaydet" [actions=[invoke]]\n')
    closed_tree = ('window_id=77 pid=9 elements=2 snapshot_id=s00000061 ui_tree_revision=2\n\n- Window "a.png - Paint"\n'
                   '    - [0] Pane [actions=[scroll]]\n    - [1] Button "Kaydet" [actions=[invoke]]\n')

    class FlyoutDrv(CanvasDrv):
        async def call_tool(self, name, args_json):
            args = json.loads(args_json)
            if (name == "get_window_state" and args.get("window_id") == 77 and args.get("tree_format") != "elements"
                    and args.get("include_accessibility_tree") is not False):
                self.calls.append((name, args))
                return FakeResult(closed_tree if self.drags else open_tree, {"window_id": 77})
            return await super().call_tool(name, args_json)

    saved = _quiet_gate()
    d, fake, old = fresh_driver(FlyoutDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        with eyes.collecting():
            EX.Executor(t, create=_text_model("click 0\ndrag 1 10 10 90 90\nclick 2\ndone", "done kare")).run(
                {"gorev": "Paint'te kare çiz ve kaydet", "pencere": "Paint"}, None)
        after = [b for b in fake.batches if b and b[0]["tool"] == "click" and "element_token" in b[0]["args"]]
        check(len(after) == 2 and after[1][0]["args"]["element_token"] == "s00000061:1",
              f"'click 2' (Kaydet) went to Kaydet's new row: {after}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_a_gallery_round_draws_every_shape():
    """T03 12-16: Paint's shapes live in a gallery that a drawing closes again, so a house took two rounds a shape and
    ran out of rounds. Now the lines after an opening click NAME what is inside it, and after each opening click and
    each drawing batch the rest is found again in a fresh read: the whole house in one round."""
    from core.hands import cua_run

    closed = ('window_id=77 pid=9 elements=3 snapshot_id=s00000070 ui_tree_revision=1\n\n- Window "a.png - Paint"\n'
              '    - [0] Button "Şekiller" [id=CollapsedButton actions=[invoke,expand]]\n'
              '    - [1] Pane [id=scrollViewer actions=[scroll]]\n    - [2] Button "Kaydet" [actions=[invoke]]\n')
    opened = ('window_id=77 pid=9 elements=5 snapshot_id=s00000071 ui_tree_revision=2\n\n- Window "a.png - Paint"\n'
              '    - [0] Button "Dikdörtgen" [actions=[toggle]]\n    - [1] Button "Üçgen" [actions=[toggle]]\n'
              '    - [2] Button "Şekiller" [id=CollapsedButton actions=[invoke,expand]]\n'
              '    - [3] Pane [id=scrollViewer actions=[scroll]]\n    - [4] Button "Kaydet" [actions=[invoke]]\n')

    class ShapesDrv(CanvasDrv):
        def __init__(self):
            super().__init__()
            self.open = False
            self.clicked = []

        async def call_tool(self, name, args_json):
            args = json.loads(args_json)
            if (name == "get_window_state" and args.get("window_id") == 77 and args.get("tree_format") != "elements"
                    and args.get("include_accessibility_tree") is not False):
                self.calls.append((name, args))
                return FakeResult(opened if self.open else closed, {"window_id": 77})
            if name == "run_steps":
                steps = args.get("steps") or ()
                for st in steps:
                    tok = (st.get("args") or {}).get("element_token")
                    if tok:
                        self.clicked.append(tok)
                        if tok in ("s00000070:0", "s00000071:2"):
                            self.open = True
                if any(st.get("tool") == "drag" for st in steps):
                    self.open = False          # the margin press closed the gallery
            return await super().call_tool(name, args_json)

    saved = _quiet_gate()
    d, fake, old = fresh_driver(ShapesDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        model = _text_model('click 0\nclick "Üçgen"\ndrag 1 30 20 70 45\nclick 0\nclick "Dikdörtgen"\n'
                            'drag 1 30 45 70 85\ndone', "done ev: üçgen çatı, dikdörtgen gövde")
        seen0 = []

        def create(**kw):        # the first message as the model got it (older pictures become text later)
            if not seen0:
                seen0.append(json.dumps(kw["messages"][1]["content"], ensure_ascii=False))
            return model(**kw)

        with eyes.collecting():
            res = EX.Executor(t, create=create).run({"gorev": "Paint'te bir ev çiz", "pencere": "Paint"}, None)
        check(fake.clicked == ["s00000070:0", "s00000071:1", "s00000070:0", "s00000071:0"],
              f"open, roof shape by name, open again by its own row, body shape: {fake.clicked}")
        drag_batches = [b for b in fake.batches if any(st["tool"] == "drag" for st in b)]
        check(len(drag_batches) == 2 and len(model.requests) == 2, f"both shapes in one round, then the look: "
              f"{len(drag_batches)} batches, {len(model.requests)} calls")
        check("Çizildi" in res, f"drawn: {res[:120]}")
        check(seen0 and "image_url" in seen0[0], "a canvas the tree cannot see: the picture comes in round 1")
        gal = L.galleries().get(fake.windows[0]["app_name"], {}).get("Şekiller") or []
        check("Dikdörtgen" in gal and "Üçgen" in gal and "Kaydet" not in gal, f"the gallery's items are remembered: {gal}")
        fake.open = False
        model2 = _text_model("done")
        with eyes.collecting():
            EX.Executor(t, create=model2).run({"gorev": "Paint'te bir ev daha çiz", "pencere": "Paint"}, None)
        nxt = json.dumps(model2.requests[0]["messages"][1]["content"], ensure_ascii=False)
        check("açılınca: Dikdörtgen, Üçgen" in nxt, "the next job names them without opening the gallery to look")
        cmds, bad = L.parse('click "Üçgen"', L.rows(closed))
        check(bad and not cmds, "a name that is not there is still a problem when nothing opens before it")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_one_miscounted_stroke_does_not_lose_the_batch():
    """Bench 12-16: a whole house plan was refused three rounds running for one "drag 52 30 48 48". A malformed drawing
    line is dropped (and told), the rest runs; a stray odd number keeps the points before it."""
    tree = L.rows("- [0] Button \"Şekiller\" [actions=[invoke,expand]]\n- [1] Button \"Kırmızı\"\n- [2] Pane \"\"")
    cmds, bad = L.parse("click 1\ndrag 2 30 48 48\ndrag 2 30 42 68 72 80\nclick 2 30 52 52 78\nclick 0", tree)
    check([c.op for c in cmds] == ["click", "drag", "click"], f"the good lines stay: {[c.op for c in cmds]}")
    check(cmds[1].text == "30 42 68 72", f"the odd number is dropped: {cmds[1].text}")
    check(len(bad) == 2 and all(b.startswith(L.SKIPPED) for b in bad), f"two skipped, none refusing: {bad}")
    _c, bad2 = L.parse("click 9\ndrag 2 30 48 48", tree)
    check(any(not b.startswith(L.SKIPPED) for b in bad2), "a bad target still refuses the batch")


def test_a_drawing_is_never_handed_to_the_full_executor():
    """Bench 12-16: lean ran out of rounds with a house on the canvas, the full executor "cleaned up" by wiping it and
    never redrew. With ink on the canvas the rounds' end goes to Lucy with the picture; empty strokes do not end a
    round."""
    from core.hands import cua_run

    saved = _quiet_gate()
    d, fake, old = fresh_driver(CanvasDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        model = _text_model(*(["drag 1 10 10 90 90\nclick 0\ndrag 1 20 20 30 30"] * L.MAX_ROUNDS))
        with eyes.collecting() as pics:
            res = EX.Executor(t, create=model).run({"gorev": "Paint'te bir ev çiz", "pencere": "Paint"}, None)
        check("tur sınırına geldi" in res and len(pics) == 1, f"Lucy gets the drawing, not a wiping executor: {res[:120]}")
        check(len(model.requests) == L.MAX_ROUNDS, f"no full executor call after the lean rounds: {len(model.requests)}")
        rounds = [b for b in fake.batches if any(st["tool"] == "drag" for st in b)]
        check(len(rounds) >= 2 * 2, f"an empty stroke does not end its round (both drags ran each time): {len(rounds)}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_margin_is_outside_the_picture():
    check(L.margin((100, 75, 300, 225), (0, 0, 400, 300)) == (150, 237), "under the picture, off its handles")
    check(L.margin((0, 0, 400, 300), (0, 0, 400, 300)) is None, "a picture filling the surface has no margin")
    check(L.margin((100, 75, 300, 295), (0, 0, 400, 300)) == (312, 130), "no room below: right of it")


GALLERY_TREE = ('window_id=77 pid=9 elements=3 snapshot_id=s00000050 ui_tree_revision=1\n\n- Window "a.png - Paint"\n'
                '    - [0] Button "Şekiller" [id=CollapsedButton actions=[invoke,expand]]\n'
                '    - [1] Pane [actions=[scroll]]\n'
                '    - [2] RadioButton "Fırçalar" [selected=true actions=[invoke,select,expand,set_value]]\n')


def test_lines_after_an_opening_click_follow_the_new_tree():
    """A click on an `expand` element opens a gallery and renumbers the tree: the lines after it are pointed at a fresh
    read (by their row's identity), not run with stale numbers and not dropped (that cost a round a shape)."""
    check(L.opens({"acts": "invoke,expand"}) and not L.opens({"acts": "invoke,select,expand,set_value"})
          and not L.opens({"acts": "invoke"}), "a gallery button opens; a split tool button selects")
    from core.hands import cua_run

    opened = GALLERY_TREE.replace("s00000050", "s00000051").replace(
        '    - [0] Button "Şekiller"', '    - [0] Button "Dikdörtgen" [actions=[toggle]]\n    - [1] Button "Şekiller"').replace(
        '    - [1] Pane', '    - [2] Pane').replace('    - [2] RadioButton', '    - [3] RadioButton')

    class GalleryDrv(CanvasDrv):
        def __init__(self):
            super().__init__()
            self.open = False

        async def call_tool(self, name, args_json):
            args = json.loads(args_json)
            if (name == "get_window_state" and args.get("window_id") == 77 and args.get("tree_format") != "elements"
                    and args.get("include_accessibility_tree") is not False):
                self.calls.append((name, args))
                return FakeResult(opened if self.open else GALLERY_TREE, {"window_id": 77})
            if name == "run_steps" and any((st.get("args") or {}).get("element_token") == "s00000050:0"
                                           for st in args.get("steps") or ()):
                self.open = True
            return await super().call_tool(name, args_json)

    saved = _quiet_gate()
    d, fake, old = fresh_driver(GalleryDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        model = _text_model('click 0\nwait 300\nclick "Dikdörtgen"\nclick 2\ndrag 1 10 10 90 90\ndone', "done kare")
        with eyes.collecting() as pics:
            res = EX.Executor(t, create=model).run({"gorev": "Paint'te dikdörtgen çiz", "pencere": "Paint"}, None)
        toks = [st["args"].get("element_token") for b in fake.batches for st in b if "element_token" in st["args"]]
        check(toks == ["s00000050:0", "s00000051:0", "s00000051:3"],
              f"the opening click, then the named item and the numbered row in the OPENED read: {toks}")
        check(len(fake.drags) == 1 and len(model.requests) == 2, f"the drawing in the same round: {fake.drags}")
        check(len(pics) == 1 and "Son ekran görüntüsü ekli" in res,
              f"Lucy gets ONE picture of the drawing with the result: {len(pics)} {res[-60:]}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_a_sentence_is_not_a_command():
    cmds, bad = L.parse("Resimde ev doğru değil, çatıyı yeniden çiziyorum.\nclick 11\ncheck 3 ~ 21", L.rows(CALC_TREE))
    check(not bad and [c.op for c in cmds] == ["click", "check"], f"prose is skipped, the lines run: {cmds} {bad}")
    cmds, bad = L.parse("clik 11", L.rows(CALC_TREE))
    check(bad and not cmds, "a mistyped command is still a problem")


def test_digit_grouping_does_not_fail_a_check():
    c = L.Cmd("check", 3, "65536")
    check(L._holds(c, "Görüntülenen değer 65.536") and L._holds(L.Cmd("check", 3, "65.536"), "değer 65536"),
          "Calculator's '65.536' is the 65536 the hand checks (film 12-16: a done job redone, 31 s)")
    check(not L._holds(L.Cmd("check", 3, "65536", neg=True), "değer 65.536"), "and a negated check sees it too")
    check(all(not L._holds(L.Cmd("check", 3, "21"), s) for s in ("121", "211", "−21", "21,5")),
          "partial or wrong-sign numbers are not proof")


def test_multi_line_values_are_shown_with_escaped_breaks():
    tree = '- Window "x"\n  - [0] Document [value="eski\r\ngünlük" actions=[set_value]]\n  - [1] Button "Kaydet"\n'
    shown = L.shown(tree)
    check('[value="eski\\ngünlük"' in shown and shown.count("\n") == 2,
          f"one row per element, the break written as \\n: {shown!r}")
    cmds, bad = L.parse("set 0 eski\\ngünlük\\nyeni", L.rows(tree))[:2]
    check(not bad and cmds[0].text == "eski\ngünlük\nyeni", f"the written \\n becomes a real break: {cmds}")


def test_setting_off_keeps_the_full_executor():
    d, fake, old = fresh_driver(CalcDrv())
    os.environ["JARVIS_HANDS_LEAN"] = "0"
    try:
        t, brain, env = _setup()
        model = FakeModel([_Msg("Yapıldı: tamam")])
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            ex.run({"gorev": "x", "pencere": "Hesap Makinesi"}, None)
        check(model.requests[0].get("tools"), "lean off -> the executor's own first call")
    finally:
        os.environ["JARVIS_HANDS_LEAN"] = "1"
        cua.set_driver(old)


def test_drag_tuval_parses_and_targets_largest_pane():
    known = L.rows(CALC_TREE)
    cmds, bad = L.parse("drag tuval 28 48 72 86", known)
    check(not bad and len(cmds) == 1 and cmds[0].op == "drag" and cmds[0].n is None
          and cmds[0].text == "28 48 72 86", f"drag tuval parses targetless: {cmds} {bad}")
    cmds, bad = L.parse("drag canvas 10 20 80 90 95", known)
    check(not bad and cmds[0].text == "10 20 80 90", f"odd trailing number dropped: {cmds} {bad}")
    cmds, bad = L.parse("drag tuval 10 20 80", known)
    check(not cmds and len(bad) == 1 and bad[0].startswith(L.SKIPPED), f"too few coords skipped: {bad}")
    els = [{"role": "Pane", "frame": {"x": 0, "y": 0, "w": 120, "h": 80}},
           {"role": "Button", "frame": {"x": 0, "y": 0, "w": 900, "h": 900}},
           {"role": "Pane", "frame": {"x": 10, "y": 10, "w": 600, "h": 400}}]
    picked = L._largest_pane(els)
    check(picked is not None and picked["frame"]["w"] == 600, f"largest Pane picked: {picked}")


def test_opened_resets_after_drag_and_menu():
    known = L.rows(GALLERY_TREE)
    c_open = L.Cmd("click", 0)
    c_drag = L.Cmd("drag", None, "10 10 90 90")
    c_menu = L.Cmd("menu", None, "Dosya > Kaydet")
    check(L._opened([c_open], known), "open right after expand click")
    check(not L._opened([c_open, c_drag], known), "drag closes the open gallery")
    check(not L._opened([c_open, c_menu], known), "menu closes the open gallery")


def test_brain_drawing_plan_auto_opens_gallery_and_runs_in_zero_plan_calls():
    from core.hands import cua_run

    closed = ('window_id=77 pid=9 elements=3 snapshot_id=s00000070 ui_tree_revision=1\n\n- Window "a.png - Paint"\n'
              '    - [0] Button "Şekiller" [id=CollapsedButton actions=[invoke,expand]]\n'
              '    - [1] Pane [id=scrollViewer actions=[scroll]]\n    - [2] Button "Kaydet" [actions=[invoke]]\n')
    opened = ('window_id=77 pid=9 elements=5 snapshot_id=s00000071 ui_tree_revision=2\n\n- Window "a.png - Paint"\n'
              '    - [0] Button "Dikdörtgen" [actions=[toggle]]\n    - [1] Button "Üçgen" [actions=[toggle]]\n'
              '    - [2] Button "Şekiller" [id=CollapsedButton actions=[invoke,expand]]\n'
              '    - [3] Pane [id=scrollViewer actions=[scroll]]\n    - [4] Button "Kaydet" [actions=[invoke]]\n')

    class AutoGalleryDrv(CanvasDrv):
        def __init__(self):
            super().__init__()
            self.open = False
            self.clicked = []

        async def call_tool(self, name, args_json):
            args = json.loads(args_json)
            if (name == "get_window_state" and args.get("window_id") == 77 and args.get("tree_format") != "elements"
                    and args.get("include_accessibility_tree") is not False):
                self.calls.append((name, args))
                return FakeResult(opened if self.open else closed, {"window_id": 77})
            if name == "run_steps":
                for st in args.get("steps") or ():
                    tok = (st.get("args") or {}).get("element_token")
                    if tok:
                        self.clicked.append(tok)
                        if tok in ("s00000070:0", "s00000071:2"):
                            self.open = True
                    if st.get("tool") == "drag":
                        self.open = False
            return await super().call_tool(name, args_json)

    saved = _quiet_gate()
    d, fake, old = fresh_driver(AutoGalleryDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    old_gal = L._GALLERIES
    L._GALLERIES = {str(fake.windows[0].get("app_name") or "mspaint.exe"): {"Şekiller": ["Dikdörtgen", "Üçgen"]}}
    try:
        t, brain, env = _setup()
        model = _text_model("done kırmızı çatılı ev")
        plan = ('click "Dikdörtgen"\ndrag tuval 28 48 72 86\n'
                'click "Üçgen"\ndrag tuval 22 18 78 48\ncheck title !~ *')
        with eyes.collecting() as pics:
            res = EX.Executor(t, create=model).run(
                {"gorev": "Paint'te ev çiz", "pencere": "Paint", "adimlar": plan}, None)
        check(fake.clicked == ["s00000070:0", "s00000071:0", "s00000070:0", "s00000071:1"],
              f"auto-opened Şekiller before both shapes: {fake.clicked}")
        check(len(fake.drags) == 2, f"both drags ran in Round 0: {len(fake.drags)}")
        # The fake canvas repaints the same line on the second drag. Missing ink needs a look.
        check(len(model.requests) == 1, f"zero planning calls, only 1 look call: {len(model.requests)}")
        check("el bitmiş resme bakıp" in res and len(pics) == 1, f"done + picture for Lucy: {res} ({len(pics)})")
    finally:
        L._GALLERIES = old_gal
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_brain_drawing_plan_without_check_returns_picture_for_review():
    from core.hands import cua_run

    saved = _quiet_gate()
    d, fake, old = fresh_driver(CanvasDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        model = _text_model("done dikdörtgen")
        with eyes.collecting() as pics:
            res = EX.Executor(t, create=model).run(
                {"gorev": "Paint'te dikdörtgen çiz", "pencere": "Paint", "adimlar": "drag tuval 20 20 80 80"}, None)
        check(len(model.requests) == 0, f"clean brain drawing plan skips extra look call: {len(model.requests)}")
        check("Çizildi" in res and len(pics) == 1, f"clean finish with final picture for Lucy: {res} ({len(pics)})")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_zero_screenshot_fast_path_on_non_pane_trees():
    d, fake, old = fresh_driver(CalcDrv())
    try:
        t, brain, env = _setup()
        model = _text_model("click 11\nclick 12\nclick 10\nclick 13\ncheck 3 ~ 21")
        with eyes.collecting():
            res = EX.Executor(t, create=model).run(
                {"gorev": "Hesap Makinesi'nde 7 çarpı 3", "pencere": "Hesap Makinesi"}, None)
        shots = [c for c in fake.calls if c[0] == "get_window_state"
                 and (c[1].get("include_screenshot") or c[1].get("tree_format") == "elements"
                      or c[1].get("include_accessibility_tree") is False)]
        check(len(shots) == 0, f"non-Pane tree takes 0 screenshots: {shots}")
        check("Yapıldı" in res, f"job still completes: {res}")
    finally:
        cua.set_driver(old)


def test_cached_shot_reuse_drops_screenshot_count():
    from core.hands import cua_run

    saved = _quiet_gate()
    d, fake, old = fresh_driver(CanvasDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        model = _text_model("drag tuval 20 20 80 80")
        with eyes.collecting() as pics:
            res = EX.Executor(t, create=model).run(
                {"gorev": "dikdörtgen çiz", "pencere": "Paint", "adimlar": "drag tuval 20 20 80 80"}, None)
        shots = [c for c in fake.calls if c[0] == "get_window_state"
                 and (c[1].get("include_screenshot") or c[1].get("tree_format") == "elements"
                      or c[1].get("include_accessibility_tree") is False)]
        check(len(shots) == 2, f"only before and after shots on a planned drawing: {len(shots)}")
        check("Çizildi" in res and len(pics) == 1, f"finished with final picture: {res} ({len(pics)})")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_click_px_drag_px_zoom_parsing_and_execution():
    import base64
    import cv2
    import numpy as np
    from core.hands import cua_run

    known = {0: {"role": "Pane", "name": "Viewport", "id": "", "value": "", "actions": []}}
    cmds, bad = L.parse(
        "click_px 50 25\ndclick_px 10 20\nrclick_px 80 90\n"
        "drag_px 10 10 50 50 80 80\nzoom 20 20 60 60",
        known,
    )
    check(not bad and len(cmds) == 5, f"all pixel/zoom commands parsed cleanly: {cmds} / {bad}")
    _, bad_zoom = L.parse("zoom 60 20 20 60\nclick_px 120 50", known)
    check(len(bad_zoom) == 2, f"invalid zoom and out-of-range click_px rejected: {bad_zoom}")

    segs = L.segments(cmds, "s1")
    check([k for k, _ in segs] == ["click_px", "click_px", "click_px", "drag_px", "zoom"],
          f"segments preserve click_px, drag_px, zoom: {segs}")

    saved = _quiet_gate()
    d, fake, old = fresh_driver(CanvasDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        import copy

        t, brain, env = _setup()
        model = _text_model("zoom 20 20 60 60", "click_px 40 40", "drag_px 20 20 80 80", "done viewport ok")
        snaps = []

        def spy_model(*a, **kw):
            snaps.append(copy.deepcopy(kw.get("messages") or []))
            return model(*a, **kw)

        res = EX.Executor(t, create=spy_model).run({"gorev": "3B görünümü döndür", "pencere": "Paint"}, None)
        check(len(snaps) == 4, f"zoom + click + drag + look = 4 model calls: {len(snaps)}")
        round2_user = snaps[1][-1]
        imgs = [p["image_url"]["url"] for p in round2_user["content"] if isinstance(p, dict) and p.get("type") == "image_url"]
        check(len(imgs) >= 1 and imgs[-1].startswith("data:image/jpeg;base64,"),
              f"zoom crop attached as JPEG data URL: {len(imgs)}")
        raw = base64.b64decode(imgs[-1].split(",", 1)[1])
        arr = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        check(arr is not None and arr.shape[1] >= 600, f"zoom crop upscaled to >= 600px wide: {None if arr is None else arr.shape}")
        step_tools = [st for c in fake.calls if c[0] == "run_steps" for st in (c[1].get("steps") or [])]
        fg_clicks = [st for st in step_tools if st.get("tool") == "click" and (st.get("args") or {}).get("delivery_mode") == "foreground"]
        check(len(fg_clicks) >= 1, f"click_px executed as foreground click: {fg_clicks}")
        check(len(fake.drags) >= 1 and "viewport ok" in res, f"drag_px ran and job completed: {res}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_skip_double_look_on_clean_brain_drawing_plan():
    from core.hands import cua_run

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
        check(len(model.requests) == 0, f"clean brain plan with check skips DeepSeek look: {len(model.requests)}")
        check("Çizildi" in res and len(pics) == 1, f"returns drew + final_picture: {res} ({len(pics)})")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_brain_plan_name_mismatch_preserves_plan_prompt_and_declaration():
    d, fake, old = fresh_driver(CanvasDrv())
    try:
        t, brain, env = _setup()
        model = _text_model("fail renk yok")
        EX.Executor(t, create=model).run(
            {"gorev": "ev çiz", "pencere": "Paint", "adimlar": 'click "Koyu kahverengi"\ndrag tuval 28 48 72 86'},
            None)
        u = json.dumps(model.requests[0]["messages"], ensure_ascii=False)
        check("yüzde koordinatlarını KORU" in u and "Koyu kahverengi" in u,
              f"mismatch prompt preserves Lucy's plan & coords: {u[:240]}")
        decl_desc = EX.declaration()["function"]["parameters"]["properties"]["adimlar"]["description"]
        check("drag tuval" in decl_desc, "adimlar declaration advertises drag tuval")
        check("ÇİZİM" in EX.LUCY_PARAGRAPH_CUA_STEPS, "Lucy paragraph instructs drawing plans in adimlar")
    finally:
        cua.set_driver(old)


def test_nested_opening_menus_run_in_one_round():
    """Nested opening clicks (Şekiller -> Şekil dolgusu -> Düz dolgu) split dynamically in _repoint and run in 1 round."""
    from core.hands import cua_run

    tree0 = ('window_id=77 pid=9 elements=2 snapshot_id=s00000060 ui_tree_revision=1\n\n- Window "a.png - Paint"\n'
             '    - [0] Button "Şekiller" [id=CollapsedButton actions=[invoke,expand]]\n'
             '    - [1] Pane [actions=[scroll]]\n')
    tree1 = ('window_id=77 pid=9 elements=3 snapshot_id=s00000061 ui_tree_revision=2\n\n- Window "a.png - Paint"\n'
             '    - [0] Button "Şekiller" [id=CollapsedButton actions=[invoke,expand]]\n'
             '    - [1] Button "Şekil dolgusu" [actions=[invoke,expand]]\n'
             '    - [2] Pane [actions=[scroll]]\n')
    tree2 = ('window_id=77 pid=9 elements=4 snapshot_id=s00000062 ui_tree_revision=3\n\n- Window "a.png - Paint"\n'
             '    - [0] Button "Şekiller" [id=CollapsedButton actions=[invoke,expand]]\n'
             '    - [1] Button "Şekil dolgusu" [actions=[invoke,expand]]\n'
             '    - [2] MenuItem "Düz dolgu" [actions=[invoke]]\n'
             '    - [3] Pane [actions=[scroll]]\n')

    class NestedDrv(CanvasDrv):
        def __init__(self):
            super().__init__()
            self.stage = 0

        async def call_tool(self, name, args_json):
            args = json.loads(args_json)
            if (name == "get_window_state" and args.get("window_id") == 77 and args.get("tree_format") != "elements"
                    and args.get("include_accessibility_tree") is not False):
                self.calls.append((name, args))
                cur = (tree0, tree1, tree2)[min(self.stage, 2)]
                return FakeResult(cur, {"window_id": 77})
            if name == "run_steps":
                for st in args.get("steps") or ():
                    tok = (st.get("args") or {}).get("element_token")
                    if tok == "s00000060:0":
                        self.stage = 1
                    elif tok == "s00000061:1":
                        self.stage = 2
            return await super().call_tool(name, args_json)

    saved = _quiet_gate()
    d, fake, old = fresh_driver(NestedDrv())
    old_title = cua_run.window_title
    cua_run.window_title = lambda hwnd: fake.windows[0]["title"]
    try:
        t, brain, env = _setup()
        model = _text_model('click "Şekiller"\nclick "Şekil dolgusu"\nclick "Düz dolgu"\ndrag tuval 10 10 90 90\ndone',
                            "done boya")
        with eyes.collecting():
            EX.Executor(t, create=model).run({"gorev": "Paint'te düz dolgu çiz", "pencere": "Paint"}, None)
        toks = [st["args"].get("element_token") for b in fake.batches for st in b if "element_token" in st["args"]]
        check(toks == ["s00000060:0", "s00000061:1", "s00000062:2"],
              f"nested opening menus resolved dynamically in one round: {toks}")
        check(len(fake.drags) == 1 and len(model.requests) == 2,
              f"all steps + drag ran in 1 action round: drags={len(fake.drags)}, calls={len(model.requests)}")
    finally:
        cua.set_driver(old)
        cua_run.window_title = old_title
        _restore_gate(saved)


def test_fuzzy_turkish_resolve():
    """Pass 4 resolves unique Turkish token matches and refuses ambiguous ones."""
    paint_rows = L.rows(
        'window_id=77 pid=9 elements=4 snapshot_id=s1 ui_tree_revision=1\n\n- Window "Paint"\n'
        '    - [0] Button "1. Renk: Siyah" [actions=[invoke]]\n'
        '    - [1] Button "2. Renk: Beyaz" [actions=[invoke]]\n'
        '    - [2] Button "Kahverengi" [actions=[invoke]]\n'
        '    - [3] Button "Kırmızı" [actions=[invoke]]\n'
    )
    n1, w1 = L.resolve("Renk 1", "", paint_rows, act=True)
    check(n1 == 0 and not w1, f"'Renk 1' -> '1. Renk: Siyah': {n1} {w1}")
    n2, w2 = L.resolve("Koyu kahve", "", paint_rows, act=True)
    check(n2 is None and w2, f"'Koyu kahve' must preserve the modifier: {n2} {w2}")

    ambig_rows = L.rows(
        'window_id=77 pid=9 elements=2 snapshot_id=s1 ui_tree_revision=1\n\n- Window "Paint"\n'
        '    - [0] Button "Kahverengi" [actions=[invoke]]\n'
        '    - [1] Button "Kahve tonu" [actions=[invoke]]\n'
    )
    n3, w3 = L.resolve("Koyu kahve", "", ambig_rows, act=True)
    check(n3 is None and "yok" in w3, f"ambiguous fuzzy match refused: {n3} {w3}")


def test_window_selection_prefers_identity_and_refuses_ties():
    _, fake, old = fresh_driver(CalcDrv())
    try:
        fake.windows.insert(0, {"title": "Hesap Makinesi - Ara", "window_id": 81, "app_name": "browser.exe"})
        check(L.pick_window("Hesap Makinesi")["window_id"] == 88, "exact title beats an unrelated mention")
        fake.windows.append({**fake.windows[1], "window_id": 89})
        turn, _, _ = _setup()
        model = _text_model()
        res = EX.Executor(turn, create=model).run(
            {"gorev": "hesapla", "pencere": "Hesap Makinesi", "adimlar": 'click "Yedi"'}, None)
        check("birden fazla pencere" in res and all(n == "list_windows" for n, _ in fake.calls),
              "ambiguous windows get no input, launch or fallback")
    finally:
        cua.set_driver(old)


def test_first_request_gets_only_current_controls_on_the_captured_display():
    from unittest.mock import patch

    from core.hands import computer_tool as ct, cua_run, screen
    from tools import hands

    tree = CALC_TREE + ('  - [20] Edit "address" [value="sensitive" actions=[set_value]]\n'
                        '  - [21] Button "Duplicate" [actions=[invoke]]\n'
                        '  - [22] Button "Duplicate" [actions=[invoke]]\n')
    labels = L.control_names(tree)
    check('Button "Yedi"' in labels and 'Button "Eşittir"' in labels and
          not any(x in labels for x in ("Duplicate", "address", "sensitive", "Görüntülenen", "[11]")), labels)
    drv, fake, old = fresh_driver(CalcDrv())
    try:
        turn, _, env = _setup()
        calc = screen.Win(88, "Hesap Makinesi", env.wins[1].rect, False)
        env.wins[1] = calc
        with patch.object(hands.BACKEND, "pid", return_value=7), patch.object(ct, "_executor_on", return_value=True), \
                patch.object(cua_run, "window_title", return_value=calc.title):
            got = ct.look_ahead_capture(env=env, model=turn.model)
            check(got["controls"].take(2) == labels, "driver returned compact controls on the work display")
            reads = [a for n, a in fake.calls if n == "get_window_state"]
            check(len(reads) == 1 and reads[0]["window_id"] == 88 and not reads[0]["include_screenshot"]
                  and reads[0]["session"] != cua_run.SESSION, f"one independent label-only read: {reads}")
            text = turn.adopt_look(got)["content"][0]["text"]
            check(labels in text and '<dis_veri' in text[:text.index(labels)] and '</dis_veri>' in text[text.index(labels):],
                  "controls accompany the first screenshot as external data")
            env.wins.pop()
            check(labels not in turn.adopt_look(got)["content"][0]["text"], "window gone: discard old hints")
            env.wins.append(screen.Win(88, "Hesap Makinesi", calc.rect))
            with patch.object(ct, "_sensitive", side_effect=lambda title: title == calc.title):
                check(ct.look_ahead_capture(env=env, model=turn.model) is None, "sensitive on other display: no capture")
    finally:
        cua.set_driver(old)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print(f"hands_lean_test: {PASS} checks OK")
