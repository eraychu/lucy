"""Focus-free named-control hands (`tools/uia_hands.py`, flag `hands.focus_free`; FOCUS_FREE_HANDS_DESIGN).

Fakes only: a fake `uia_hands.BACKEND` (UIA elements, patterns, Win32 facts, the input hands), a fake `uiautomation` module for
the real `Backend` methods, the real anti-cheat sensor on a fake machine (it senses only; nothing is refused for a game). No real UIA, no
real input, no window, no pointer move reaches this PC.

Covers: every row of the move -> pattern table (a single click on a list item is Select, never Invoke), the read-back / structure
/ untouched-proof lines (toggle, selected, value, password hidden), the modal-block timeout, the judge-mismatch refusal (F1 guard)
and its "none found" pass, his focus + active hands = no SetValue, big value = keyboard way, the pattern path never touching
the input hands, the fallback path reaching `input_hands` with pointer return, the hand acting while a protected game is reported,
the flag (off = the old path), the tarif line, and the browser gate / untouched proof (F2).
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")

from perception import anticheat as ac  # noqa: E402
from core import tool_result  # noqa: E402
from core.turn import chain, effect_verify  # noqa: E402
from tools import browser as B  # noqa: E402
from tools import ui_tree  # noqa: E402
from tools import uia_hands as U  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


# ----------------------------------------------------------------------------- the fake machine
class FakeBackend:
    """Same surface as `uia_hands.Backend`; `elements` = name -> spec. Everything that would reach the desktop is logged."""

    def __init__(self, elements: dict, judge: dict | None = None, active: bool = False, fg_after: int | None = None):
        self.elements = elements
        self.judge = judge or {}
        self.active = active
        self.log: list = []          # every call, in order
        self.injected: list = []     # what would have reached the desktop (mouse / keys / sequence / fronting)
        self.cursor_pos = (500, 400)
        self.fg = (0x111, "«Eray'ın penceresi»")
        self.fg_after = fg_after
        self.wins_now = {0x111: "Eray'ın penceresi", 0x222: "Test"}
        self.release = threading.Event()

    # ---- worker side
    def call(self, fn, wait):
        box: dict = {}

        def run():
            try:
                box["value"] = fn()
            except BaseException as exc:  # noqa: BLE001
                box["error"] = exc
            finally:
                box["done"] = True

        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(wait)
        return bool(box.get("done")), box.get("value"), box.get("error")

    def resolve(self, name, window, prefer_edit):
        self.log.append(("resolve", name, window, prefer_edit))
        spec = self.elements.get(name)
        if spec is None:
            return None, f"BULUNAMADI: '{name}' isimli UI öğesi {'seçilen' if window else 'aktif'} pencerede yok."
        return U.Target(elem=name, name=name, ctype=spec["ctype"], centre=spec.get("centre", (640, 360)), pid=7,
                        root_hwnd=0x222, runtime_id=(1, 2), enabled=spec.get("enabled", True),
                        offscreen=spec.get("offscreen", False), has_focus=spec.get("focus", False),
                        password=spec.get("password", False), visible=spec.get("visible", True)), ""

    def judge_other(self, name, prefer_edit, window, tgt):
        self.log.append(("judge", name, window))
        return self.judge.get(name, "") if window else ""

    def patterns(self, elem):
        return {k: object() for k in self.elements[elem]["pats"]}

    def msaa_role(self, pats):
        return None

    def _spec_of(self, tgt):
        return self.elements[tgt.elem]

    def read_state(self, tgt, pats):
        spec = self._spec_of(tgt)
        st = {"name": tgt.name, "enabled": True, "exists": not spec.get("gone")}
        st.update({k: v for k, v in spec.get("state", {}).items()})
        return st

    def scroll_into_view(self, pats):
        self.log.append(("scroll_into_view",))

    def perform(self, way, pats, state, value=None):
        spec = self.elements[self._current]
        self.log.append(("perform", way.op, value))
        if spec.get("raise"):
            raise RuntimeError(spec["raise"])
        st = spec.setdefault("state", {})
        if way.op == "invoke":
            if spec.get("opens"):
                self.wins_now[0x333] = spec["opens"]
            if spec.get("block"):
                self.release.wait(5)
        elif way.op == "toggle":
            st["toggle"] = 0 if st.get("toggle") else 1
        elif way.op == "select":
            st["selected"] = True
        elif way.op == "expand_toggle":
            st["expand"] = 0 if state.get("expand") == 1 else 1
        elif way.op == "setvalue" and spec.get("sticks", True):
            st["value"] = value
        if spec.get("moves_cursor"):
            self.cursor_pos = spec["moves_cursor"]
        if self.fg_after:
            self.fg = (self.fg_after, "«Uygulama»")

    def focus_named(self, name, window, prefer_edit):
        self.log.append(("focus_named", name))
        return True

    # ---- Win32 facts
    def top_hwnd_at(self, x, y):
        return 0x222

    def cursor(self):
        return self.cursor_pos

    def foreground(self):
        return self.fg

    def wins(self, pid):
        return dict(self.wins_now)

    def eray_active(self):
        return self.active

    def his_window(self):
        return self.fg if self.active else (0, "")

    def give_back(self, his, post):
        self.log.append(("give_back", his, post))
        if his[0] and post and post[0] != his[0]:
            self.fg = his
            return f" | ön pencere Eray'ın kullandığına geri verildi: {his[1]}"
        return ""

    def kill_reason(self):
        return ""

    def screen_begin(self, at):
        return None

    def screen_fact(self, state):
        return ""

    def hand_t0(self):
        return None, 0.0

    def hand_fact(self, t0):
        return ""

    def front(self, window):
        if window:
            self.injected.append(("front", window))
        return ""

    # ---- the input hands
    def mouse(self, **kw):
        self.injected.append(("mouse", kw))
        return f"GİRDİ GÖNDERİLDİ: yapılan: tık ({kw['x']},{kw['y']}); imleç geri kondu"

    def press_keys(self, keys):
        self.injected.append(("keys", keys))
        return "GİRDİ GÖNDERİLDİ: yapılan: tuş"

    def sequence(self, steps):
        self.injected.append(("sequence", steps))
        return "GİRDİ GÖNDERİLDİ: yapılan: dizi"

    _current = ""


class Run:
    """One call through the fake: `be.elements[name]` is the control; remembers it for `perform`."""

    def __init__(self, be: FakeBackend, wait: float = 1.0):
        self.be, self.wait = be, wait

    def __enter__(self):
        cfg = {"hands.uia_call_wait_sec": self.wait, "hands.setvalue_max_chars": 20000}
        be = self.be
        orig_resolve = be.resolve

        def resolve(name, window, prefer_edit):
            be._current = name
            return orig_resolve(name, window, prefer_edit)

        be.resolve = resolve
        self._ps = [patch.object(U, "BACKEND", be), patch.object(U, "_cfg", lambda k, d: cfg.get(k, d))]
        for p in self._ps:
            p.start()
        return be

    def __exit__(self, *exc):
        self.be.release.set()
        for p in self._ps:
            p.stop()
        return False


def btn(ctype="ButtonControl", pats=("invoke",), **kw):
    return dict(ctype=ctype, pats=set(pats), **kw)


# ----------------------------------------------------------------------------- 1. the table (pure)
def table_checks() -> None:
    print("move -> pattern table")
    cases = [
        ("Button invoke", ("ButtonControl", {"invoke"}, None, False, False), "invoke"),
        ("MenuItem invoke", ("MenuItemControl", {"invoke"}, None, False, False), "invoke"),
        ("Hyperlink invoke", ("HyperlinkControl", {"invoke"}, None, False, False), "invoke"),
        ("SplitButton invoke", ("SplitButtonControl", {"invoke", "expand"}, None, False, False), "invoke"),
        ("CheckBox toggle", ("CheckBoxControl", {"toggle"}, None, False, False), "toggle"),
        ("CheckBox with invoke too: still toggle", ("CheckBoxControl", {"toggle", "invoke"}, None, False, False), "toggle"),
        ("toggle Button (no invoke)", ("ButtonControl", {"toggle"}, None, False, False), "toggle"),
        ("RadioButton select", ("RadioButtonControl", {"select", "invoke"}, None, False, False), "select"),
        ("TabItem select", ("TabItemControl", {"select", "invoke"}, None, False, False), "select"),
        ("ListItem single click: Select, never Invoke", ("ListItemControl", {"select", "invoke"}, None, False, False), "select"),
        ("TreeItem single click: Select", ("TreeItemControl", {"select", "invoke", "expand"}, None, False, False), "select"),
        ("DataItem single click: Select", ("DataItemControl", {"select", "invoke"}, None, False, False), "select"),
        ("ComboBox expand/collapse", ("ComboBoxControl", {"expand", "value"}, None, False, False), "expand_toggle"),
        ("MenuItem expand only", ("MenuItemControl", {"expand"}, None, False, False), "expand_toggle"),
        ("Button with invoke AND expand: invoke", ("ButtonControl", {"invoke", "expand"}, None, False, False), "invoke"),
        ("ListItem double: Invoke", ("ListItemControl", {"select", "invoke"}, None, True, False), "invoke"),
        ("TreeItem double: Invoke", ("TreeItemControl", {"invoke"}, None, True, False), "invoke"),
    ]
    for name, args, want in cases:
        way = U.plan_click(*args)
        check(f"click: {name}", way is not None and way.op == want, str(way))
    for name, args in [
        ("ListItem single with ONLY invoke: no way (the pointer selects)", ("ListItemControl", {"invoke"}, None, False, False)),
        ("ListItem single without patterns", ("ListItemControl", set(), None, False, False)),
        ("right click: no pattern", ("ButtonControl", {"invoke"}, None, False, True)),
        ("double on a Button: a real double click", ("ButtonControl", {"invoke"}, None, True, False)),
        ("Edit has nothing to click", ("EditControl", {"value"}, None, False, False)),
        ("nothing at all", ("PaneControl", set(), None, False, False)),
    ]:
        check(f"click: {name}", U.plan_click(*args) is None)
    # way 2: MSAA role constants only
    check("legacy: push button role without patterns -> DoDefaultAction",
          (U.plan_click("ButtonControl", {"legacy"}, U.ROLE_PUSHBUTTON, False, False) or U.Way("", "", "")).op == "default_action")
    check("legacy: link / radio / page tab / menu item / check button roles click",
          all(U.plan_click("CustomControl", {"legacy"}, r, False, False) is not None
              for r in (U.ROLE_LINK, U.ROLE_RADIOBUTTON, U.ROLE_PAGETAB, U.ROLE_MENUITEM, U.ROLE_CHECKBUTTON)))
    check("legacy: list item role does NOT single click (it opens)",
          U.plan_click("ListItemControl", {"legacy"}, U.ROLE_LISTITEM, False, False) is None)
    check("legacy: list item / outline item roles double only",
          all(U.plan_click("ListItemControl", {"legacy"}, r, True, False) is not None
              for r in (U.ROLE_LISTITEM, U.ROLE_OUTLINEITEM)))
    check("legacy: right click is never a default action",
          U.plan_click("ButtonControl", {"legacy"}, U.ROLE_PUSHBUTTON, False, True) is None)
    check("legacy: no pattern call when the element has no legacy pattern",
          U.plan_click("ButtonControl", set(), U.ROLE_PUSHBUTTON, False, False) is None)
    # typing
    check("type: Edit with ValuePattern", (U.plan_type("EditControl", {"value"}) or U.Way("", "", "")).op == "setvalue")
    check("type: Document / ComboBox with ValuePattern",
          all(U.plan_type(c, {"value"}) is not None for c in ("DocumentControl", "ComboBoxControl")))
    check("type: read-only value = no way", U.plan_type("EditControl", {"value"}, True) is None)
    check("type: no ValuePattern = no way", U.plan_type("EditControl", {"legacy"}) is None)
    check("type: a Button is not typed into", U.plan_type("ButtonControl", {"value"}) is None)


# ----------------------------------------------------------------------------- 2. evidence lines (pure)
def evidence_checks() -> None:
    print("evidence lines")
    b = {"state": {"toggle": 0, "name": "Seç", "enabled": True, "exists": True}, "wins": {1: "A"}, "cursor": (5, 6),
         "fg": (9, "«W»")}
    a = {"state": {"toggle": 1, "name": "Seç", "enabled": True, "exists": True}, "wins": {1: "A", 2: "Onay"}, "cursor": (5, 6),
         "fg": (9, "«W»")}
    out = U.facts(b, a)
    check("toggle read-back says before -> after", "işaret: kapalı → açık" in out, out)
    check("a new dialog of the process is a fact", "yeni pencere: «Onay»" in out, out)
    check("untouched proof: pointer and foreground the same", "imleç aynı kaldı (5,6)" in out and "ön pencere aynı kaldı" in out, out)
    a2 = dict(a, cursor=(9, 9), fg=(10, "«Başka»"), wins={})
    out2 = U.facts(b, a2)
    check("moved pointer / foreground / closed window are said", "imleç hareket etti: (5,6) → (9,9)" in out2
          and "ön pencere değişti: «W» → «Başka»" in out2 and "kapanan pencere: «A»" in out2, out2)
    check("visible_change true on a toggle, false when nothing moved", U.visible_change(b, a)
          and not U.visible_change(b, dict(b, state=dict(b["state"]))))
    sel = U._state_parts({"selected": False}, {"selected": True, "exists": True})
    check("selected read-back", sel == ["seçili: hayır → evet"], str(sel))
    gone = U._state_parts({"name": "x"}, {"exists": False})
    check("element gone is a fact", gone and "artık yok" in gone[0], str(gone))
    exp = U._state_parts({"expand": 0}, {"expand": 1})
    check("expand read-back", exp == ["açılır liste: kapalı → açık"], str(exp))


# ----------------------------------------------------------------------------- 3. act_click / click (fake backend)
def feedback_checks() -> None:
    from types import SimpleNamespace as NS
    from unittest.mock import patch
    from core.turn import effort
    from tools import uia_feedback as feedback

    label = NS(ControlTypeName="TextControl", ProcessId=7, IsPassword=False, IsOffscreen=False,
               Name="", GetRuntimeId=lambda: (42, -3), GetNextSiblingControl=lambda: None)
    parent = NS(ProcessId=7, ClassName="App", GetRuntimeId=lambda: (42, 5), GetFirstChildControl=lambda: label)
    target = NS(pid=7, elem=NS(GetParentControl=lambda: parent))
    before = feedback.snapshot(target)
    label.Name = "Seçildi"
    after = feedback.snapshot(target)
    for prop, value in (("IsPassword", True), ("IsOffscreen", True), ("ProcessId", 8), ("ControlTypeName", "EditControl")):
        with patch.object(label, prop, value):
            check("ignore " + prop, not feedback.snapshot(target))
    check("unchanged or replaced label", not feedback.observation(before, before)
          and not feedback.observation(before, {99: "başka"}))
    check("ambiguous changes", not feedback.observation({1: "", 2: ""}, {1: "a", 2: "b"}))
    with Run(FakeBackend({"Tamam": btn()})), patch.object(feedback, "snapshot", side_effect=[before, after]):
        result = U.click("Tamam")
    name, args = "click_ui_element", {"target_name": "Tamam"}
    wrapped = f'<dis_veri kaynak="test">{result}</dis_veri>'
    check("empty to visible, no success", "Seçildi" in result and U.UNCHANGED_LINE not in result
          and tool_result.classify(wrapped, name).status == "unverified", result)
    check("hold dependent action", bool(chain.skip_text([(name, wrapped)], name, {"target_name": "İleri"})))
    proof = effect_verify.TurnEvidence()
    with effect_verify.per_call() as ev:
        proof.observe(name, args, ev, wrapped)
    check("reconsider without retry", not proof.uncertain.is_set() and not proof.verified
          and not proof.admit(name, {"target_name": " TAMAM "}) and proof.admit(name, {"target_name": "İleri"}))
    check("no premature failure advice", not effort.Ladder().after_round([(name, args, wrapped)]).failed)


def click_checks() -> None:
    print("click ways")
    els = {
        "Tamam": btn(),
        "Seç": btn("CheckBoxControl", ("toggle",), state={"toggle": 0}),
        "Dosya.txt": btn("ListItemControl", ("select", "invoke"), state={"selected": False}),
        "SadeceInvoke": btn("ListItemControl", ("invoke",)),
        "Kaydet": btn(opens="Kaydet diyalogu"),
        "Liste": btn("ComboBoxControl", ("expand", "value"), state={"expand": 0}),
        "Kapat": btn(gone=True),
        "Pasif": btn(enabled=False),
        "Gizli": btn(visible=False, offscreen=True, pats=("scrollitem",)),
    }
    be = FakeBackend(els)
    with Run(be):
        r = U.click("Tamam")
        check("button: Invoke, named, no focus / pointer, starts uncertain",
              r.startswith("DOĞRULANAMADI —") and "ÇAĞRILDI: 'Tamam' (ButtonControl)" in r
              and "odak ve imleç alınmadan: Invoke" in r, r)
        check("button: Invoke gives no read-back -> says so, claims no success", U.UNCHANGED_LINE in r and "TIKLANDI" not in r, r)
        cls = tool_result.classify(r, "click_ui_element")
        check("unchanged Invoke result is classified unverified", cls.status == "unverified" and not cls.ok, cls.status)
        skip = chain.skip_text([("click_ui_element", r)], "write_file", {"path": "x.txt", "content": "y"})
        check("chain: a change after the unverified Invoke is held back",
              bool(skip) and skip.startswith(chain.NOT_RUN_HEAD) and "click_ui_element" in skip and "unverified" in skip,
              str(skip))
        read_skip = chain.skip_text([("click_ui_element", r)], "read_file", {"path": "x.txt"})
        check("chain: a look-up after the unverified Invoke still runs", read_skip is None, str(read_skip))
        proof = effect_verify.TurnEvidence()
        with effect_verify.per_call() as ev:
            proof.observe("click_ui_element", {}, ev, r)
        check("TurnEvidence: unchanged click marks uncertainty and stops to verify the target",
              proof.uncertain.is_set() and not proof.verified
              and proof.uncertainty_message() == "Hedefte beklenen değişikliği doğrulayamadım. Burada durdum.",
              proof.uncertainty_message())
        check("button: untouched proof in the line", "imleç aynı kaldı (500,400)" in r and "ön pencere aynı kaldı" in r, r)
        check("pattern path never reaches the input hands or fronts a window", be.injected == [], str(be.injected))
        r = U.click("Seç")
        check("checkbox: Toggle with read-back kapalı -> açık", "Toggle" in r and "işaret: kapalı → açık" in r
              and U.UNCHANGED_LINE not in r, r)
        r = U.click("Dosya.txt")
        check("list item single click: Select (never Invoke) + selected read-back", "Select" in r and "Invoke" not in r
              and "seçili: hayır → evet" in r, r)
        performed = [c[1] for c in be.log if c[0] == "perform"]
        check("log: only invoke / toggle / select happened, in order", performed == ["invoke", "toggle", "select"], str(performed))
        r = U.click("Dosya.txt", double=True)
        check("list item double click: Invoke", "Invoke" in r and [c[1] for c in be.log if c[0] == "perform"][-1] == "invoke", r)
        r = U.click("Liste")
        check("combo box: Expand/Collapse with state", "Expand/Collapse" in r and "açılır liste: kapalı → açık" in r, r)
        r = U.click("Kaydet")
        check("a dialog the call opened is named", "yeni pencere: «Kaydet diyalogu»" in r, r)
        r = U.click("Kapat")
        check("element gone after the call is said", "artık yok" in r, r)
        n = len(be.log)
        r = U.click("Pasif")
        check("disabled element: refused as a fact, no pattern call", "devre dışı" in r and r.startswith("YAPILMADI")
              and not any(c[0] == "perform" for c in be.log[n:]), r)
        check("pattern ways so far injected nothing", be.injected == [], str(be.injected))
        r = U.click("Yok")
        check("not found: honest BULUNAMADI, nothing injected", r.startswith("BULUNAMADI") and be.injected == [], r)

    # fallbacks: pointer ways
    be = FakeBackend(els)
    with Run(be):
        r = U.click("SadeceInvoke")
        check("list item with only Invoke -> pointer click (selection), pattern NOT called", r.startswith("TIKLANDI")
              and not any(c[0] == "perform" for c in be.log), r)
        m = [c for c in be.injected if c[0] == "mouse"]
        check("pointer way goes through input_hands.mouse (one atomic click, pointer returned by it)",
              len(m) == 1 and m[0][1] == dict(action="click", x=640, y=360, button="left"), str(be.injected))
        check("the line says which way and why", "imleçle tıklandı, imleç geri kondu" in r and "UIA:" in r, r)
        be.injected.clear()
        U.click("SadeceInvoke", right=True)
        check("right click: mouse button right", be.injected[0][1]["button"] == "right" and be.injected[0][1]["action"] == "click",
              str(be.injected))
        be.injected.clear()
        U.click("Tamam", double=True)
        check("double click on a button: real double click", be.injected[0][1]["action"] == "double", str(be.injected))
        be.injected.clear()
        r = U.click("Gizli")
        fr = [c[0] for c in be.injected]
        check("off-screen element: window fronted first (way 4), then the pointer click", fr == ["front", "mouse"] or
              r.startswith("YAPILMADI"), str(be.injected) + r)

    # way 4: covered element, Eray active -> foreground handed back
    els2 = {"Örtülü": btn(visible=False, pats=())}
    be = FakeBackend(els2, active=True)
    be.elements["Örtülü"]["visible"] = False

    def resolve_after_front(name, window, prefer_edit, _orig=be.resolve):
        t, e = _orig(name, window, prefer_edit)
        if t is not None and any(c[0] == "front" for c in be.injected):
            t.visible = True   # fronting uncovered it
        return t, e

    be.resolve = resolve_after_front
    with Run(be):
        be.resolve = resolve_after_front
        r = U.click("Örtülü", window="Test")
        check("way 4: window fronted (verified), then clicked, pointer way named", [c[0] for c in be.injected] == ["front", "mouse"]
              and "pencere öne alınıp imleçle tıklandı" in r, r + str(be.injected))
        check("way 4: foreground given back to Eray's window", any(c[0] == "give_back" and c[1][0] == 0x111 for c in be.log), str(be.log))

    # Provider exceptions can arrive after Invoke. Never risk a duplicate click.
    be = FakeBackend({"Bozuk": btn(**{"raise": "COMError -2147220991"})})
    with Run(be):
        r = U.click("Bozuk")
        check("provider error: uncertain, no pointer retry", r.startswith("DOĞRULANAMADI") and not be.injected, r)

    # a provider that moves the pointer behind a pattern call: said, not hidden
    be = FakeBackend({"Sinsi": btn(moves_cursor=(10, 10), pats=("invoke",))})
    with Run(be):
        r = U.click("Sinsi")
        check("a pattern call that moved the pointer is reported", "imleç hareket etti: (500,400) → (10,10)" in r, r)

    # foreground taken by the app itself, Eray active -> given back
    be = FakeBackend({"Açar": btn()}, active=True, fg_after=0x999)
    with Run(be):
        r = U.click("Açar")
        check("app fronted itself while Eray was active: foreground handed back and said",
              "ön pencere değişti" in r and "geri verildi" in r, r)


# ----------------------------------------------------------------------------- 4. modal block, judge, anti-cheat
def limits_checks() -> None:
    print("engineering limits and guards")
    be = FakeBackend({"Modal": btn(block=True, opens="Onay")})
    with Run(be, wait=0.3):
        r = U.click("Modal")
        check("modal-blocking Invoke: returns within the wait with 'still running' + the new dialog", "dönmedi" in r
              and "hâlâ işliyor" in r and "yeni pencere: «Onay»" in r, r)
        check("no success claim on a call still running", "TIKLANDI" not in r and U.UNCHANGED_LINE not in r, r)
        be.release.set()

    # F1 guard
    be = FakeBackend({"Gönder": btn()}, judge={"Gönder": "'Gönder' (ButtonControl)"})
    with Run(be):
        r = U.click("Gönder", window="Test")
        check("judge reads a DIFFERENT element: refused, nothing called, centre in the line",
              r.startswith("YAPILMADI") and "başka bir öğeyi" in r and "(640, 360)" in r and "mouse" in r, r)
        check("refusal: no pattern call and nothing injected", not any(c[0] == "perform" for c in be.log) and be.injected == [])
        r = U.type_text("Gönder", "x", window="Test")
        check("same guard for typing", r.startswith("YAPILMADI") and "başka bir öğeyi" in r, r)
        r = U.click("Gönder")
        check("no window named = same root as the judge: no guard",
              r.startswith("DOĞRULANAMADI —") and "ÇAĞRILDI:" in r, r)
    be = FakeBackend({"Gönder": btn()}, judge={})
    with Run(be):
        r = U.click("Gönder", window="Test")
        check("judge found none (fail-closed) or the same element: the hand acts",
              r.startswith("DOĞRULANAMADI —") and "ÇAĞRILDI:" in r, r)

    # kill switch
    be = FakeBackend({"Tamam": btn()})
    be.kill_reason = lambda: "acil durdurma basıldı"
    with Run(be):
        r = U.click("Tamam")
        check("kill switch stops the hand before any resolve", r.startswith("YAPILMADI") and not be.log, r)

    # the real sensor on a fake machine: a protected game reported running changes nothing, the hand acts either way
    for protected in (True, False):
        be = FakeBackend({"Tamam": btn()})
        with Run(be), _World(protected):
            check("sensor precondition", bool(ac.protected_game(fresh=True)) is protected)
            r = U.click("Tamam")
            check(f"real sensor, protected={protected}: the hand acts",
                  r.startswith("DOĞRULANAMADI —") and "ÇAĞRILDI:" in r, r)


# ----------------------------------------------------------------------------- 5. typing
def type_checks() -> None:
    print("typing ways")
    els = {
        "Ad": btn("EditControl", ("value",), state={"value": "eski", "read_only": False}),
        "Şifre": btn("EditControl", ("value",), password=True, state={"value": "", "read_only": False}),
        "Odaklı": btn("EditControl", ("value",), focus=True, state={"value": "yazdığım", "read_only": False}),
        "Yapışmaz": btn("EditControl", ("value",), sticks=False, state={"value": "a", "read_only": False}),
        "SaltOkunur": btn("EditControl", ("value",), state={"value": "x", "read_only": True}),
        "Düz": btn("EditControl", ("legacy",)),
    }
    be = FakeBackend(els)
    with Run(be):
        r = U.type_text("Ad", "merhaba dünya")
        check("SetValue: no focus, pointer or clipboard, read-back equals", r.startswith("DEĞER AYARLANDI: 'Ad'")
              and "odak, imleç ve pano alınmadan" in r and "geri okunan değer yazılanla aynı" in r, r)
        check("SetValue path injected nothing", be.injected == [], str(be.injected))
        check("clear_first replaced the whole value", [c for c in be.log if c[0] == "perform"][-1][2] == "merhaba dünya")
        r = U.type_text("Ad", " !", clear_first=False)
        check("clear_first=False writes old + text and says caret / undo are reset",
              [c for c in be.log if c[0] == "perform"][-1][2] == "merhaba dünya !" and "geri alma geçmişi" in r, r)
        r = U.type_text("Şifre", "gizli123")
        check("password field: value hidden both ways", "gizli alan" in r and "gizli123" not in r, r)
        r = U.type_text("Yapışmaz", "b")
        check("value did not stick: said as a fact, never success", "FARKLI" in r, r)
        n = len(be.log)
        r = U.type_text("SaltOkunur", "z")
        check("read-only box: no SetValue, keyboard way", not any(c[0] == "perform" for c in be.log[n:]) and
              r.startswith("YAZILDI") and any(c[0] == "sequence" for c in be.injected), r)
    # his keyboard focus + his hands active
    be = FakeBackend(els, active=True)
    with Run(be):
        r = U.type_text("Odaklı", "üstüne")
        check("his focus AND his active hands: no SetValue, his text kept, fact returned",
              r.startswith("YAPILMADI") and "klavye odağında" in r and not any(c[0] == "perform" for c in be.log), r)
        r = U.type_text("Ad", "x")
        check("another box while he is active: still SetValue", r.startswith("DEĞER AYARLANDI"), r)
    be = FakeBackend(els, active=False)
    with Run(be):
        r = U.type_text("Odaklı", "üstüne")
        check("his focus but his hands idle: SetValue allowed", r.startswith("DEĞER AYARLANDI"), r)
    # big value -> keyboard way (no clipboard, pointer returned)
    be = FakeBackend(els)
    with Run(be):
        with patch.object(U, "_cfg", lambda k, d: {"hands.uia_call_wait_sec": 1.0, "hands.setvalue_max_chars": 10}.get(k, d)):
            r = U.type_text("Ad", "a" * 50, press_enter=True)
        seq = [c for c in be.injected if c[0] == "sequence"]
        check("big value: no SetValue, keyboard sequence click + ctrl+a + backspace + text(enter) + pointer return",
              not any(c[0] == "perform" for c in be.log) and len(seq) == 1
              and seq[0][1] == [{"click": "left", "at": [640, 360]}, {"key": "ctrl+a"}, {"key": "backspace"},
                                {"text": "a" * 50, "enter": True}, {"to": [500, 400]}], str(be.injected))
        check("keyboard way line says it did not use the clipboard", "pano kullanılmadı" in r and r.startswith("YAZILDI"), r)
    # press_enter after SetValue: brief focus, key, given back
    be = FakeBackend(els, active=True)
    with Run(be):
        U.type_text("Ad", "x", press_enter=True, window="Test")
        kinds = [c[0] for c in be.injected]
        check("Enter after SetValue: window fronted, element focused, key sent", kinds == ["front", "keys"]
              and any(c[0] == "focus_named" for c in be.log), str(be.injected) + str(be.log))


# ----------------------------------------------------------------------------- 6. the real Backend class on a fake uiautomation
class _Rect:
    left, right, top, bottom = 10, 30, 20, 60


class _Ctrl:
    Name = "Tamam"
    ControlTypeName = "ButtonControl"
    BoundingRectangle = _Rect()
    ProcessId = 42
    NativeWindowHandle = 0
    IsEnabled = True
    IsOffscreen = False
    HasKeyboardFocus = False
    IsPassword = False

    def __init__(self):
        self.calls: list = []

    def GetRuntimeId(self):
        return [42, 7]

    def GetPattern(self, pid):
        self.calls.append(("GetPattern", pid))
        return {"InvokePattern": _Pat(self, "invoke"), "TogglePattern": _Pat(self, "toggle")}.get(_PID_NAMES.get(pid))


_PID_NAMES = {1: "InvokePattern", 2: "TogglePattern", 3: "ValuePattern"}


class _Pat:
    def __init__(self, ctrl, name):
        self.ctrl, self.name = ctrl, name
        self.ToggleState, self.IsReadOnly, self.Value = 1, False, "v"

    def Invoke(self, waitTime=0.5):
        self.ctrl.calls.append(("Invoke", waitTime))

    def Toggle(self, waitTime=0.5):
        self.ctrl.calls.append(("Toggle", waitTime))

    def SetValue(self, value, waitTime=0.5):
        self.ctrl.calls.append(("SetValue", value, waitTime))


def backend_checks() -> None:
    print("the real Backend on fake UIA objects")
    be = U.Backend()
    ctrl = _Ctrl()
    fake_auto = types.SimpleNamespace(
        PatternId=types.SimpleNamespace(InvokePattern=1, TogglePattern=2, ValuePattern=3, SelectionItemPattern=4,
                                        ExpandCollapsePattern=5, ScrollItemPattern=6, LegacyIAccessiblePattern=7),
        UIAutomationInitializerInThread=lambda: _NullCtx(), GetForegroundControl=lambda: types.SimpleNamespace(
            NativeWindowHandle=0xAAA))
    with patch.dict(sys.modules, {"uiautomation": fake_auto}):
        pats = be.patterns(ctrl)
        check("patterns: only the ones the element has", set(pats) == {"invoke", "toggle"}, str(set(pats)))
        be.perform(U._INVOKE, pats, {})
        be.perform(U._TOGGLE_W, pats, {})
        check("perform: Invoke / Toggle with waitTime 0 (no sleep in the pattern call)",
              ctrl.calls[-2:] == [("Invoke", 0.0), ("Toggle", 0.0)], str(ctrl.calls))
        st = be.read_state(U.Target(elem=ctrl, name="Tamam"), pats)
        check("read_state: name, enabled, toggle", st["name"] == "Tamam" and st["enabled"] and st["toggle"] == 1, str(st))
        try:
            be.perform(U.Way("pattern", "bogus", "x"), pats, {})
            raised = False
        except ValueError:
            raised = True
        check("perform: unknown op raises (never a silent no-op)", raised)

        done, val, err = be.call(lambda: 5, 1.0)
        check("call: runs in a worker with COM initialised, returns the value", (done, val, err) == (True, 5, None))
        gate = threading.Event()
        done, val, err = be.call(lambda: gate.wait(3), 0.1)
        check("call: a hung provider call returns not-done after the wait (worker left to finish)", done is False)
        gate.set()
        done, val, err = be.call(lambda: 1 / 0, 1.0)
        check("call: an exception is returned, not raised", done and isinstance(err, ZeroDivisionError))

        root = types.SimpleNamespace(NativeWindowHandle=0x222)
        with patch.object(ui_tree, "_root_control", lambda w, need_front=False: (root, "")), \
                patch.object(ui_tree, "_find_control_by_name", lambda n, prefer_edit=False, root=None, **k: ctrl), \
                patch.object(U.Backend, "top_hwnd_at", lambda self, x, y: 0x222):
            tgt, err = be.resolve("Tamam", "Test", False)
            check("resolve: target facts (centre, pid, root, runtime id, visible) and no fronting",
                  tgt.centre == (20, 40) and tgt.pid == 42 and tgt.root_hwnd == 0x222 and tgt.runtime_id == (42, 7)
                  and tgt.visible and err == "", str(tgt))
        with patch.object(ui_tree, "_root_control", lambda w, need_front=False: (None, "pencere bulunamadı: x")):
            tgt, err = be.resolve("Tamam", "x", False)
            check("resolve: window error passes through", tgt is None and err.startswith("pencere bulunamadı"))
        with patch.object(ui_tree, "_root_control", lambda w, need_front=False: (root, "")), \
                patch.object(ui_tree, "_find_control_by_name", lambda *a, **k: None):
            tgt, err = be.resolve("Yok", "", True)
            check("resolve: not found says metin kutusu for edit searches", err.startswith("BULUNAMADI") and "metin kutusu" in err)
        # judge_other: foreground root differs -> compares the element the judge would read
        tgt = U.Target(elem=ctrl, name="Tamam", root_hwnd=0x222, runtime_id=(42, 7))
        other = _Ctrl()
        other.GetRuntimeId = lambda: [1, 1]
        other.Name = "Tamam"
        with patch.object(ui_tree, "_find_control_by_name", lambda n, prefer_edit=False, root=None, **k: other):
            check("judge_other: a different RuntimeId in the foreground is reported", "Tamam" in be.judge_other("Tamam", False, "Test", tgt))
            check("judge_other: no window named -> no guard", be.judge_other("Tamam", False, "", tgt) == "")
        with patch.object(ui_tree, "_find_control_by_name", lambda n, prefer_edit=False, root=None, **k: ctrl):
            check("judge_other: same RuntimeId -> same element", be.judge_other("Tamam", False, "Test", tgt) == "")
        with patch.object(ui_tree, "_find_control_by_name", lambda *a, **k: None):
            check("judge_other: judge finds none (fail-closed) -> fine", be.judge_other("Tamam", False, "Test", tgt) == "")
        fake_auto.GetForegroundControl = lambda: types.SimpleNamespace(NativeWindowHandle=0x222)
        with patch.object(ui_tree, "_find_control_by_name", lambda *a, **k: other):
            check("judge_other: target IS the foreground -> same element by construction", be.judge_other("Tamam", False, "Test", tgt) == "")


class _NullCtx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# ----------------------------------------------------------------------------- 7. flag, tarif, ui_tree wiring
def wiring_checks() -> None:
    print("flag, tarif, ui_tree wiring")
    from core import config
    from core.arac import ekran

    check("hands.focus_free default is ON (live rehearsal 2026-12-15)", config.SETTINGS["hands.focus_free"].default is True)
    check("wait / max chars defaults", config.get("hands.uia_call_wait_sec") == 2.0 and config.get("hands.setvalue_max_chars") == 20000)
    seen: list = []
    with patch.object(U, "click", lambda *a: seen.append(("click",) + a) or "FF-CLICK"), \
            patch.object(U, "type_text", lambda *a: seen.append(("type",) + a) or "FF-TYPE"), \
            patch.object(ui_tree, "auto", object()):
        with patch.object(ui_tree, "_focus_free", lambda: True):
            r1 = ui_tree.click_ui_element("Tamam", True, False, "Not")
            r2 = ui_tree.type_into_ui_element("Ad", "x", True, False, "Not")
        check("flag ON: click_ui_element / type_into_ui_element go to uia_hands with the same arguments",
              (r1, r2) == ("FF-CLICK", "FF-TYPE") and seen == [("click", "Tamam", True, False, "Not"),
                                                               ("type", "Ad", "x", True, False, "Not")], str(seen))
        seen.clear()
        with patch.object(ui_tree, "_focus_free", lambda: False), patch.object(ui_tree, "pyautogui", None), \
                patch.object(ui_tree, "_root_control", lambda w, need_front=False: (None, "ROOT-HATASI")):
            r1 = ui_tree.click_ui_element("Tamam")
        check("flag OFF: the old path runs, uia_hands untouched", r1 == "ROOT-HATASI" and seen == [], r1)
    base = ekran._odaksiz("TABAN", " EK")
    with patch.object(config, "get", lambda k, d=None: True if k == "hands.focus_free" else d):
        on = base()
    with patch.object(config, "get", lambda k, d=None: False if k == "hands.focus_free" else d):
        off = base()
    check("tarif: flag off = the old bytes, flag on = the focus-free sentence appended", off == "TABAN" and on == "TABAN EK")
    live = {a.ad: a.tarif() for a in ekran.ARACLAR if a.ad in ("click_ui_element", "type_into_ui_element")}
    check("tarif: by default (flag on) the real tools say the focus-free way",
          ekran._ODAKSIZ_TIK.strip() in live["click_ui_element"] and ekran._ODAKSIZ_YAZ.strip() in live["type_into_ui_element"])
    for fn in (ekran._ODAKSIZ_TIK, ekran._ODAKSIZ_YAZ):
        check("tarif sentence is Turkish runtime text naming the way in the result", "UI Automation" in fn and "sonuç" in fn)


# ----------------------------------------------------------------------------- 8. browser (F2)
class _World:
    """The real anti-cheat sensor on a fake machine (as `tests/anticheat_senders_test.py`)."""

    def __init__(self, protected: bool):
        self.protected, self.t = protected, 1000.0

    def scm(self, names):
        return {n: (ac.RUNNING if (self.protected and n == "EasyAntiCheat") else ac.ABSENT) for n in names}

    def __enter__(self):
        self._saved = (ac._scm_reader, ac._proc_reader, ac._clock)
        ac._scm_reader, ac._proc_reader, ac._clock = self.scm, (lambda: []), lambda: self.t
        ac.reset()
        return self

    def __exit__(self, *exc):
        ac._scm_reader, ac._proc_reader, ac._clock = self._saved
        ac.reset()
        return False


def browser_checks() -> None:
    print("browser actions and untouched proof")
    for protected in (True, False):
        with _World(protected), patch.object(B, "_focus_free", lambda: False):   # the plain path; flag ON below
            ran: list = []
            a = B._BrowserActor()
            a._handle = lambda action, kw: ran.append(action) or "durum"
            res = {}
            for label, act, kw in (("open", "open", {"url": "x.com"}), ("click", "click", {"element_id": 1}),
                                   ("type", "type", {"text": "a"}), ("state", "state", {}), ("scroll", "scroll", {}),
                                   ("back", "back", {}), ("download_el", "download", {"element_id": 4}),
                                   ("download_url", "download", {"url": "u"}), ("read", "read", {}), ("close", "close", {})):
                res[label] = a.call(act, _timeout=3, **kw)
            check(f"protected={protected}: all actions reach the worker as before, none is refused for a game",
                  all(v == "durum" for v in res.values()) and len(ran) == len(res), f"{res} {ran}")
            a.close()
    with _World(True):
        ran = []
        bg = B._BrowserActor(headed=False)
        bg._handle = lambda action, kw: ran.append(action) or "arka plan"
        out = bg.call("render", _timeout=3, url="x")
        check("protected: the headless background actor (render / URL download) runs", out == "arka plan", out)
        bg.close()
    # untouched proof + give-back after the first launch (flag ON, fake backend)
    be = FakeBackend({}, active=True, fg_after=0x999)
    with _World(False), patch.object(U, "BACKEND", be), patch.object(B, "_focus_free", lambda: True):
        a = B._BrowserActor()

        def handle(action, kw):
            be.fg = (0x999, "«Lucy'nin tarayıcısı»")   # the first launch of her window took the foreground
            be.cursor_pos = be.cursor_pos
            return "sayfa durumu"
        a._handle = handle
        out = a.call("open", _timeout=3, url="x.com")
        check("flag on: the result carries the untouched proof (pointer same, foreground change said)",
              "sayfa durumu" in out and "Odak/imleç kanıtı" in out and "imleç aynı kaldı" in out and "ön pencere değişti" in out, out)
        check("flag on: first launch took the foreground while Eray was active -> given back",
              "geri verildi" in out and be.fg[0] == 0x111, out + str(be.log))
        be.fg = (0x111, "«Eray'ın penceresi»")
        be.log.clear()
        a._context = object()   # already launched: no give-back bookkeeping
        out2 = a.call("state", _timeout=3)
        check("flag on, window already open: proof line but no give-back", "Odak/imleç kanıtı" in out2
              and not any(c[0] == "give_back" for c in be.log), out2)
        a._context = None
        a.close()
    with _World(False), patch.object(B, "_focus_free", lambda: False):
        a = B._BrowserActor()
        a._handle = lambda action, kw: "düz"
        check("flag off: the result is untouched text", a.call("state", _timeout=3) == "düz")
        a.close()


def main() -> int:
    table_checks()
    evidence_checks()
    feedback_checks()
    click_checks()
    limits_checks()
    type_checks()
    backend_checks()
    wiring_checks()
    browser_checks()
    print(f"\n{len(FAILS)} FAIL" if FAILS else "\nall ok")
    for f in FAILS:
        print("  FAIL:", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
