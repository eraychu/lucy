"""Focus-free named-control hands (FOCUS_FREE_HANDS_DESIGN, flag `hands.focus_free`, default OFF).

One general hand for `click_ui_element` / `type_into_ui_element` (ADR-073): she names the element and the move, the code does
it the least intrusive way the OS offers and returns evidence. No app list, no per-app script, no canned line.

Ways, per call, first that applies (the result says which one was used):
  1. UIA pattern (Invoke / Toggle / Select / Expand / Collapse / SetValue): no pointer, no focus, no clipboard.
  2. MSAA `DoDefaultAction` (role-gated by MSAA role constants, never by the localized action string: ADR-043).
  3. Positioned pointer click through `input_hands.mouse` (one atomic batch, pointer put back, screen + hand facts).
  4. Front + pointer / keys through `input_hands` (covered or off-screen element; typing without a value pattern); the
     foreground is handed back to Eray's window when his hands were active.
The move -> pattern map mirrors what the red-line judge classifies: a single click on a list / tree / data item is a
"selection" (free), so it is `Select`, never `Invoke` (Invoke opens it); double click = `Invoke`; right click has no pattern.

Evidence (facts, never a verdict): state read back (toggle / selected / expand / value), structure change (windows of the
target's process before / after), untouched proof (pointer + foreground before / after), the screen fact and the hand fact
of the input hands. `Invoke` returns nothing: without a visible change the line says exactly that.

Engineering limits (not behaviour): every UIA call runs in ONE daemon worker thread (COM objects stay in the thread that made
them) and is waited `hands.uia_call_wait_sec`; a modal-opening `Invoke` blocks, then the result says "still running" and
what the process's windows show.
Never raises into the turn. All OS access goes through `BACKEND` (tests swap in a fake).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from tools import uia_feedback
from core.turn.voice_draft import dispatch_guard, may_dispatch
from core.jarvis_log import swallowed as _swallowed

# ----------------------------------------------------------------------------- the move -> pattern map (pure)
SELECT_TYPES = frozenset({"RadioButtonControl", "TabItemControl", "ListItemControl", "TreeItemControl", "DataItemControl"})
OPEN_TYPES = frozenset({"ListItemControl", "TreeItemControl", "DataItemControl"})   # a double click opens: Invoke
EXPAND_TYPES = frozenset({"ComboBoxControl", "MenuItemControl", "ButtonControl", "SplitButtonControl"})
EDIT_TYPES = frozenset({"EditControl", "DocumentControl", "ComboBoxControl"})

# MSAA role constants (oleacc.h). Way 2 is gated by these only.
ROLE_LINK, ROLE_LISTITEM, ROLE_OUTLINEITEM, ROLE_PAGETAB = 0x1E, 0x22, 0x24, 0x25
ROLE_MENUITEM, ROLE_PUSHBUTTON, ROLE_CHECKBUTTON, ROLE_RADIOBUTTON, ROLE_SPLITBUTTON = 0x0C, 0x2B, 0x2C, 0x2D, 0x3E
CLICK_ROLES = frozenset({ROLE_PUSHBUTTON, ROLE_CHECKBUTTON, ROLE_RADIOBUTTON, ROLE_LINK, ROLE_MENUITEM, ROLE_PAGETAB,
                         ROLE_SPLITBUTTON})
OPEN_ROLES = frozenset({ROLE_LISTITEM, ROLE_OUTLINEITEM})   # double only

_TOGGLE = {0: "kapalı", 1: "açık", 2: "belirsiz"}
_EXPAND = {0: "kapalı", 1: "açık", 2: "yarı açık", 3: "uç düğüm"}
UNCHANGED_LINE = "uygulama çağrıyı kabul etti; görünür değişiklik okunmadı"


@dataclass(frozen=True)
class Way:
    kind: str    # "pattern" | "legacy"
    op: str      # invoke | toggle | select | expand | collapse | expand_toggle | default_action | setvalue
    label: str   # what the result names


_INVOKE = Way("pattern", "invoke", "Invoke")
_TOGGLE_W = Way("pattern", "toggle", "Toggle")
_SELECT = Way("pattern", "select", "Select")
_EXPAND_W = Way("pattern", "expand_toggle", "Expand/Collapse")
_LEGACY = Way("legacy", "default_action", "MSAA DoDefaultAction")
_SETVALUE = Way("pattern", "setvalue", "ValuePattern.SetValue")


def plan_click(ctype: str, pats, msaa_role, double: bool = False, right: bool = False) -> Way | None:
    """The focus-free way for one move on one control, or None (the caller falls back to the pointer). Pure.
    `pats` = names of the patterns the element has: invoke toggle select expand value scrollitem legacy."""
    pats = frozenset(pats)
    if right:
        return None                      # context menus have no pattern
    if double:
        if ctype in OPEN_TYPES and "invoke" in pats:
            return _INVOKE
        if "legacy" in pats and msaa_role in OPEN_ROLES:
            return _LEGACY
        return None                      # a real double click
    if ctype in SELECT_TYPES:            # the judge calls a single click on these a selection: never Invoke (it opens)
        if "select" in pats:
            return _SELECT
    elif ctype == "ComboBoxControl" and "expand" in pats:
        return _EXPAND_W
    elif ctype == "CheckBoxControl" and "toggle" in pats:
        return _TOGGLE_W
    elif "invoke" in pats:
        return _INVOKE
    elif "toggle" in pats:
        return _TOGGLE_W
    elif "expand" in pats and ctype in EXPAND_TYPES:
        return _EXPAND_W
    if "legacy" in pats and msaa_role in CLICK_ROLES:
        return _LEGACY
    return None


def plan_type(ctype: str, pats, read_only: bool = False) -> Way | None:
    """`SetValue` for a writable edit-like control with a value pattern, else None (keyboard way). Pure."""
    if ctype in EDIT_TYPES and "value" in frozenset(pats) and not read_only:
        return _SETVALUE
    return None


def _state_parts(before: dict | None, after: dict | None) -> list:
    """What the read-back says, as facts. `before` / `after` = `Backend.read_state` dicts (either may be None)."""
    if not after:
        return []
    out = []
    b = before or {}
    for key, labels, what in (("toggle", _TOGGLE, "işaret"), ("expand", _EXPAND, "açılır liste")):
        if key in after:
            a_txt = labels.get(after[key], str(after[key]))
            if key in b and b[key] != after[key]:
                out.append(f"{what}: {labels.get(b[key], str(b[key]))} → {a_txt}")
            else:
                out.append(f"{what}: {a_txt} (değişmedi)")
    if "selected" in after:
        yn = lambda v: "evet" if v else "hayır"  # noqa: E731
        if "selected" in b and b["selected"] != after["selected"]:
            out.append(f"seçili: {yn(b['selected'])} → {yn(after['selected'])}")
        else:
            out.append(f"seçili: {yn(after['selected'])} (değişmedi)")
    if after.get("exists") is False:
        out.append("öğe artık yok (pencere ya da diyalog kapanmış olabilir)")
    elif b.get("name") is not None and after.get("name") is not None and b["name"] != after["name"]:
        out.append(f"öğenin adı değişti: '{b['name']}' → '{after['name']}'")
    if "enabled" in b and "enabled" in after and b["enabled"] != after["enabled"]:
        out.append(f"etkin: {'evet' if b['enabled'] else 'hayır'} → {'evet' if after['enabled'] else 'hayır'}")
    return out


def _wins_parts(before: dict | None, after: dict | None) -> list:
    if before is None or after is None:
        return []
    out = [f"yeni pencere: «{t[:60]}»" for h, t in after.items() if h not in before]
    out += [f"kapanan pencere: «{t[:60]}»" for h, t in before.items() if h not in after]
    return out


def visible_change(before: dict, after: dict) -> bool:
    """Did the read-back or the process's window set change? (Changed-vs-unchanged only; `changed` ignores "değişmedi".)"""
    st = [p for p in _state_parts(before.get("state"), after.get("state")) if "(değişmedi)" not in p]
    return bool(st or _wins_parts(before.get("wins"), after.get("wins")))


def untouched_line(before: dict, after: dict) -> str:
    """Pointer + foreground before / after: the untouched proof, said as a fact either way."""
    out = []
    c0, c1 = before.get("cursor"), after.get("cursor")
    if c0 is not None and c1 is not None:
        out.append(f"imleç aynı kaldı ({c1[0]},{c1[1]})" if tuple(c0) == tuple(c1)
                   else f"imleç hareket etti: ({c0[0]},{c0[1]}) → ({c1[0]},{c1[1]})")
    f0, f1 = before.get("fg"), after.get("fg")
    if f0 is not None and f1 is not None:
        out.append(f"ön pencere aynı kaldı: {f1[1]}" if f0[0] == f1[0]
                   else f"ön pencere değişti: {f0[1]} → {f1[1]}")
    return "; ".join(out)


def facts(before: dict, after: dict) -> str:
    """The evidence of one call from two snapshots {"state","wins","cursor","fg"}: read-back, structure change, untouched
    proof. Facts, never a verdict. Pure."""
    parts = _state_parts(before.get("state"), after.get("state"))
    parts += _wins_parts(before.get("wins"), after.get("wins"))
    line = " | ".join(parts)
    proof = untouched_line(before, after)
    return " | ".join(p for p in (("okunan: " + line) if line else "", proof) if p)


# ----------------------------------------------------------------------------- backend (the seam tests replace)
@dataclass
class Target:
    elem: object
    name: str = ""
    ctype: str = ""
    centre: tuple | None = None
    pid: int = 0
    root_hwnd: int = 0
    runtime_id: tuple = ()
    enabled: bool = True
    offscreen: bool = False
    has_focus: bool = False
    password: bool = False
    visible: bool = False


class Backend:
    """Real UIA / Win32 / input-hands access. Methods marked [worker] touch UIA objects and are only called inside
    `call`'s worker thread; the others are plain Win32 facts and run on the caller's thread."""

    def call(self, fn, wait: float):
        """Run `fn` in a daemon worker (COM initialised there) and wait `wait` s. -> (done, value, error)."""
        box: dict = {}

        def run():
            try:
                import uiautomation as auto

                with auto.UIAutomationInitializerInThread():
                    box["value"] = fn()
            except BaseException as exc:  # noqa: BLE001 — a worker never raises into the turn
                box["error"] = exc
            finally:
                box["done"] = True

        t = threading.Thread(target=run, daemon=True, name="uia-hand")
        t.start()
        t.join(max(0.05, float(wait)))
        return bool(box.get("done")), box.get("value"), box.get("error")

    # ---- [worker]
    def resolve(self, name: str, window: str, prefer_edit: bool):
        """Find the named control WITHOUT fronting its window. -> (Target | None, error text)."""
        from tools import ui_tree

        root, err = ui_tree._root_control(window, need_front=False)
        if root is None:
            return None, err
        ctrl, msg = ui_tree._resolve_control(name, prefer_edit=prefer_edit, window=window, root=root)
        if ctrl is None:
            return None, msg
        return self._target(ctrl, root), ""

    def _target(self, ctrl, root) -> Target:
        def get(fn, default):
            try:
                return fn()
            except Exception:  # noqa: BLE001
                _swallowed()
                return default

        rect = get(lambda: ctrl.BoundingRectangle, None)
        centre = None
        if rect is not None:
            centre = (int((rect.left + rect.right) / 2), int((rect.top + rect.bottom) / 2))
        tgt = Target(
            elem=ctrl, name=str(get(lambda: ctrl.Name, "") or ""), ctype=str(get(lambda: ctrl.ControlTypeName, "") or ""),
            centre=centre, pid=int(get(lambda: ctrl.ProcessId, 0) or 0),
            root_hwnd=int(get(lambda: root.NativeWindowHandle, 0) or 0),
            runtime_id=tuple(get(lambda: ctrl.GetRuntimeId(), ()) or ()),
            enabled=bool(get(lambda: ctrl.IsEnabled, True)), offscreen=bool(get(lambda: ctrl.IsOffscreen, False)),
            has_focus=bool(get(lambda: ctrl.HasKeyboardFocus, False)), password=bool(get(lambda: ctrl.IsPassword, False)))
        tgt.visible = bool(centre) and not tgt.offscreen and self.top_hwnd_at(*centre) == tgt.root_hwnd != 0
        return tgt

    def judge_other(self, name: str, prefer_edit: bool, window: str, tgt: Target) -> str:
        """F1 guard: the red-line judge resolves `click_ui_element` / `type_into_ui_element` in the FOREGROUND window and
        ignores `window`. -> "" when it reads the same element (or none = it was fail-closed), else a description of the other
        element it read."""
        if not window:
            return ""
        import uiautomation as auto

        from tools import ui_tree

        fg = auto.GetForegroundControl()
        if fg is not None and int(getattr(fg, "NativeWindowHandle", 0) or 0) == tgt.root_hwnd:
            return ""
        other = ui_tree._find_control_by_name(name, prefer_edit=prefer_edit)
        if other is None:
            return ""
        try:
            rid = tuple(other.GetRuntimeId() or ())
        except Exception:  # noqa: BLE001
            _swallowed()
            rid = ()
        if rid and rid == tgt.runtime_id:
            return ""
        return f"'{getattr(other, 'Name', '')}' ({getattr(other, 'ControlTypeName', '')})"

    def patterns(self, elem) -> dict:
        import uiautomation as auto

        ids = {"invoke": "InvokePattern", "toggle": "TogglePattern", "select": "SelectionItemPattern",
               "expand": "ExpandCollapsePattern", "value": "ValuePattern", "scrollitem": "ScrollItemPattern",
               "legacy": "LegacyIAccessiblePattern"}
        out = {}
        for key, pid in ids.items():
            try:
                p = elem.GetPattern(getattr(auto.PatternId, pid))
            except Exception:  # noqa: BLE001
                _swallowed()
                p = None
            if p:
                out[key] = p
        return out

    def msaa_role(self, pats: dict):
        try:
            return int(pats["legacy"].Role) if "legacy" in pats else None
        except Exception:  # noqa: BLE001
            _swallowed()
            return None

    def read_state(self, tgt: Target, pats: dict) -> dict:
        st: dict = {}
        try:
            st["name"] = str(tgt.elem.Name or "")
            st["enabled"] = bool(tgt.elem.IsEnabled)
            st["exists"] = True
        except Exception:  # noqa: BLE001 — the element is gone (a closed dialog)
            _swallowed()
            st["exists"] = False
            return st
        for key, getter in (("toggle", lambda: int(pats["toggle"].ToggleState)),
                            ("selected", lambda: bool(pats["select"].IsSelected)),
                            ("expand", lambda: int(pats["expand"].ExpandCollapseState)),
                            ("value", lambda: str(pats["value"].Value or "")),
                            ("read_only", lambda: bool(pats["value"].IsReadOnly))):
            pat = {"toggle": "toggle", "selected": "select", "expand": "expand", "value": "value",
                   "read_only": "value"}[key]
            if pat in pats:
                try:
                    st[key] = getter()
                except Exception:  # noqa: BLE001
                    _swallowed()
        return st

    def scroll_into_view(self, pats: dict) -> None:
        if "scrollitem" in pats:
            pats["scrollitem"].ScrollIntoView(waitTime=0.0)

    def perform(self, way: Way, pats: dict, state: dict, value: str | None = None) -> None:
        """The pattern call itself. A failure raises (the caller turns it into a fact and falls back)."""
        op = way.op
        if op == "invoke":
            pats["invoke"].Invoke(waitTime=0.0)
        elif op == "toggle":
            pats["toggle"].Toggle(waitTime=0.0)
        elif op == "select":
            pats["select"].Select(waitTime=0.0)
        elif op == "expand_toggle":
            if state.get("expand") == 1:
                pats["expand"].Collapse(waitTime=0.0)
            else:
                pats["expand"].Expand(waitTime=0.0)
        elif op == "default_action":
            pats["legacy"].DoDefaultAction(waitTime=0.0)
        elif op == "setvalue":
            pats["value"].SetValue(value or "", waitTime=0.0)
        else:
            raise ValueError(f"bilinmeyen UIA işlemi: {op}")

    def focus_named(self, name: str, window: str, prefer_edit: bool) -> bool:
        """[worker] Give keyboard focus to the named control (UIA SetFocus; the caller fronted its window)."""
        from tools import ui_tree

        root, _err = ui_tree._root_control(window, need_front=False)
        ctrl = ui_tree._find_control_by_name(name, prefer_edit=prefer_edit, root=root) if root is not None else None
        if ctrl is None:
            return False
        ctrl.SetFocus()
        return bool(ctrl.HasKeyboardFocus)

    # ---- Win32 facts (caller's thread)
    def top_hwnd_at(self, x: int, y: int) -> int:
        try:
            from tools import hands

            return int(hands.BACKEND.window_at(int(x), int(y)) or 0)
        except Exception:  # noqa: BLE001
            _swallowed()
            return 0

    def cursor(self):
        try:
            from tools import input_hands

            c = input_hands.BACKEND.cursor()
            return int(c[0]), int(c[1])
        except Exception:  # noqa: BLE001
            _swallowed()
            return None

    def settle_foreground(self, his: tuple, settle: float = 0.35):
        """The foreground a short while after a pattern call. Some apps bring their own window forward AFTER the call
        returns (WinForms list / button providers, live rehearsal 2026-12-15): read too early, the give-back misses it and
        his window stays behind. Polls up to `settle` s and returns as soon as the foreground leaves his window."""
        fg = self.foreground()
        if not his or not his[0]:
            return fg
        end = time.monotonic() + max(0.0, float(settle))
        while fg is not None and fg[0] == his[0] and time.monotonic() < end:
            time.sleep(0.05)
            fg = self.foreground()
        return fg

    def foreground(self):
        try:
            from tools import input_hands

            return input_hands._fg()
        except Exception:  # noqa: BLE001
            _swallowed()
            return None

    def wins(self, pid: int):
        """{hwnd: title} of the visible top-level windows of the process, or None when unreadable."""
        if not pid:
            return None
        try:
            from tools import hands

            return {int(h): hands.BACKEND.title(h) for h in hands.BACKEND.pid_windows(int(pid))}
        except Exception:  # noqa: BLE001
            _swallowed()
            return None

    def eray_active(self) -> bool:
        try:
            from tools import input_hands

            return bool(input_hands._eray_active())
        except Exception:  # noqa: BLE001
            _swallowed()
            return False

    def his_window(self) -> tuple:
        try:
            from tools import input_hands

            return input_hands._his_window()
        except Exception:  # noqa: BLE001
            _swallowed()
            return 0, ""

    def give_back(self, his: tuple, post) -> str:
        try:
            from tools import input_hands

            return input_hands._give_back(his, post or (0, ""))
        except Exception:  # noqa: BLE001
            _swallowed()
            return ""

    def kill_reason(self) -> str:
        try:
            from tools import input_hands

            return input_hands._kill_reason()
        except Exception:  # noqa: BLE001
            _swallowed()
            return ""

    def screen_begin(self, at):
        try:
            from tools import input_hands

            return input_hands._screen_begin(at)
        except Exception:  # noqa: BLE001
            _swallowed()
            return None

    def screen_fact(self, state) -> str:
        try:
            from tools import input_hands

            return input_hands._screen_fact(state)
        except Exception:  # noqa: BLE001
            _swallowed()
            return ""

    def hand_t0(self):
        try:
            from tools import input_hands

            sense = input_hands._sense()
            return sense, (sense.now() if sense is not None else 0.0)
        except Exception:  # noqa: BLE001
            _swallowed()
            return None, 0.0

    def hand_fact(self, t0) -> str:
        try:
            from tools import input_hands

            return input_hands._hand_fact(t0[0], t0[1])
        except Exception:  # noqa: BLE001
            _swallowed()
            return ""

    def front(self, window: str) -> str:
        """Front the named window, verified. -> "" or the refusal fact."""
        if not window:
            return ""
        try:
            from tools import input_hands

            return input_hands._front(str(window))
        except Exception as exc:  # noqa: BLE001
            _swallowed()
            return f"pencere hazırlanamadı: {type(exc).__name__}: {exc}"

    # ---- the input hands (fallback ways)
    def mouse(self, **kw) -> str:
        from tools import input_hands

        return input_hands.mouse(**kw)

    def press_keys(self, keys: str) -> str:
        from tools import input_hands

        return input_hands.press_keys(keys)

    def sequence(self, steps: list) -> str:
        from tools import input_hands

        return input_hands.input_sequence(steps)


BACKEND = Backend()


# ----------------------------------------------------------------------------- shared helpers
def _cfg(key: str, default):
    try:
        from core import config

        return config.get(key)
    except Exception:  # noqa: BLE001
        _swallowed()
        return default


def _snapshot(be, state=None, wins=None) -> dict:
    return {"state": state, "wins": wins, "cursor": be.cursor(), "fg": be.foreground()}


@dataclass
class Outcome:
    """`handled` False = no focus-free way: the caller falls back (centre / visible / name / ctype describe the control)."""
    handled: bool
    line: str = ""
    centre: tuple | None = None
    visible: bool = False
    name: str = ""
    ctype: str = ""
    why: str = ""


@dataclass
class _Run:
    """What the worker learned so far (read by the caller after the wait, also after a timeout)."""
    tgt: Target | None = None
    err: str = ""
    other: str = ""              # F1 guard: the element the judge would read instead
    way: Way | None = None
    why: str = ""                # why no focus-free way
    pats: dict = field(default_factory=dict)
    before: dict | None = None
    after: dict | None = None
    wins_before: dict | None = None
    feedback: str = ""
    shots: object = None
    acting: bool = False
    performed: bool = False
    failed: str = ""
    skipped: str = ""            # a refusal fact decided by the worker (his focus / disabled)
    typed: str = ""              # the value that was set
    pattern_names: str = ""


def _post_foreground(be, his: tuple):
    """The foreground after a pattern call, given a moment for an app that brings itself forward late (fakes: at once)."""
    settle = getattr(be, "settle_foreground", None)
    if settle is None:
        return be.foreground()
    return settle(his, float(_cfg("hands.uia_settle_sec", 0.35) or 0.0))


def _pat_names(pats: dict) -> str:
    return ", ".join(sorted(pats)) or "yok"


def _mismatch_line(name: str, run: _Run) -> str:
    c = run.tgt.centre if run.tgt else None
    where = (f" Hedefin merkezi ({c[0]}, {c[1]}): ona `mouse` ile o noktadan tıkla; nokta tıklamasını okuyucu o noktadaki "
             "öğeden okur.") if c else ""
    return (f"YAPILMADI — kırmızı çizgi okuyucusu '{name}' adıyla ÖNDEKİ penceredeki başka bir öğeyi okur: {run.other}; "
            f"hedef pencere önde değil, o yüzden seçtiğim öğe okunandan farklı olabilir. Hiçbir şey yapılmadı.{where}")


def _timeout_line(run: _Run, wait: float) -> str:
    if run.acting and not run.performed:
        return (f"çağrı {wait:g} sn içinde dönmedi, uygulama hâlâ işliyor (Invoke bir diyalog açıp çağrıyı tutuyor olabilir; "
                "çağrı arkada bitmeye bırakıldı)")
    return f"çağrıdan sonra durum {wait:g} sn içinde geri okunamadı (uygulama yanıt vermiyor olabilir)"


def _early(be, wait: float, run: _Run, done: bool, exc, what: str) -> Outcome | None:
    """Outcomes that end the call before a way was chosen. None = carry on."""
    if exc is not None and not run.performed:
        return Outcome(True, f"HATA ({what}): {type(exc).__name__}: {exc}")
    if not done and not run.acting and not run.performed:
        return Outcome(True, f"YAPILMADI — UIA {wait:g} sn içinde cevap vermedi (uygulama meşgul ya da pencere ağacı çok "
                             "büyük); hiçbir şey yapılmadı.")
    if run.err:
        return Outcome(True, run.err)
    if run.other:
        return Outcome(True, _mismatch_line(run.tgt.name if run.tgt else "", run))
    if run.skipped:
        return Outcome(True, run.skipped, run.tgt.centre if run.tgt else None)
    return None


# ----------------------------------------------------------------------------- click
def act_click(target_name: str, double: bool = False, right: bool = False, window: str = "") -> Outcome:
    """Ways 1-2 for a click. handled True: the line is the result (done, failed or refused); handled False: no focus-free way."""
    be = BACKEND
    kill = be.kill_reason()
    if kill:
        return Outcome(True, f"YAPILMADI — {kill}; hiçbir şey yapılmadı.")
    wait = float(_cfg("hands.uia_call_wait_sec", 2.0) or 2.0)
    run = _Run()
    allowed = dispatch_guard(wait)
    his = be.his_window()
    pre = _snapshot(be)
    sense_t0 = be.hand_t0()

    def work():
        tgt, err = be.resolve(target_name, window, False)
        if tgt is None:
            run.err = err
            return
        run.tgt = tgt
        other = be.judge_other(target_name, False, window, tgt)
        if other:
            run.other = other
            return
        if not tgt.enabled:
            run.skipped = (f"YAPILMADI — '{tgt.name}' ({tgt.ctype}) devre dışı (IsEnabled=false); hiçbir yol denenmedi, "
                           "ne imleç ne odak alındı.")
            return
        pats = be.patterns(tgt.elem)
        run.pats = pats
        role = be.msaa_role(pats)
        way = plan_click(tgt.ctype, pats.keys(), role, double, right)
        if way is None:
            run.why = f"UIA'da bu hamle için desen yok (desenler: {_pat_names(pats)})" if not right else \
                "sağ tık için UIA deseni yok"
            return
        run.way = way
        state = be.read_state(tgt, pats)
        run.before = _snapshot(be, state, be.wins(tgt.pid))
        run.wins_before = run.before["wins"]
        labels = None
        if (way is _INVOKE and not double and not right and tgt.ctype == "ButtonControl"
                and tgt.visible and not tgt.offscreen and not tgt.password and tgt.pid and tgt.root_hwnd):
            labels = uia_feedback.snapshot(tgt)
        if tgt.offscreen:
            try:
                be.scroll_into_view(pats)
            except Exception:  # noqa: BLE001
                _swallowed()
        run.shots = be.screen_begin(tgt.centre) if tgt.visible else None
        if not allowed() or be.kill_reason():
            run.skipped = "YAPILMADI — süre doldu veya talimat değişti."
            return
        run.acting = True
        try:
            be.perform(way, pats, state)
        except Exception as exc:  # noqa: BLE001 — the provider refused; the caller falls back
            run.failed = f"{way.label}: {type(exc).__name__}: {exc}"
            run.acting = False
            return
        run.performed = True
        run.after = _snapshot(be, be.read_state(tgt, pats), be.wins(tgt.pid))
        if labels and not visible_change(run.before, run.after) and allowed():
            time.sleep(0.15)  # Invoke can post a message and return before the UI updates.
            if allowed():
                run.feedback = uia_feedback.observation(labels, uia_feedback.snapshot(tgt))

    done, _val, exc = be.call(work, wait)
    early = _early(be, wait, run, done, exc, "UI Tıklama")
    if early is not None:
        return early
    tgt = run.tgt
    base = dict(centre=tgt.centre, visible=tgt.visible, name=tgt.name, ctype=tgt.ctype)
    if run.failed:
        return Outcome(True, "DOĞRULANAMADI — UIA işleminin etkisi belirsiz. Tekrarlamadan önce kontrol et.", **base)
    if run.way is None:
        why = run.why or f"UIA çağrısı hata verdi ({run.failed})"
        return Outcome(False, why=why, **base)
    c = tgt.centre
    head = f"ÇAĞRILDI: '{tgt.name}' ({tgt.ctype}) @ ({c[0]}, {c[1]})" if c else f"ÇAĞRILDI: '{tgt.name}' ({tgt.ctype})"
    post_fg = _post_foreground(be, his)
    taken = bool(his and his[0] and post_fg and post_fg[0] != his[0])
    head += (f" — imleç alınmadan: {run.way.label} (uygulama kendi penceresini öne aldı)" if taken
             else f" — odak ve imleç alınmadan: {run.way.label}")
    parts = [head]
    if run.performed and run.after is not None:
        parts.append(facts(run.before, run.after) or "")
        if done and run.feedback:
            parts.insert(0, run.feedback)
        elif not visible_change(run.before, run.after):
            parts.insert(0, "DOĞRULANAMADI — yeniden tıklamadan önce sonucu kontrol et.")
            parts.append(UNCHANGED_LINE)
    else:   # still inside the call (a modal dialog holds Invoke), or the read-back hung
        post = _snapshot(be, None, be.wins(tgt.pid))
        parts.insert(0, "DOĞRULANAMADI — yeniden tıklamadan önce sonucu kontrol et.")
        parts.append(_timeout_line(run, wait))
        parts.append(" | ".join(p for p in (" | ".join(_wins_parts(run.wins_before, post["wins"])),
                                            untouched_line(run.before or pre, post)) if p))
    line = " | ".join(p for p in parts if p)
    line += be.give_back(his, be.foreground() if taken else post_fg) + be.hand_fact(sense_t0)
    shot = be.screen_fact(run.shots)
    line += shot if shot else ""
    return Outcome(True, line, **base)


def click(target_name: str, double: bool = False, right: bool = False, window: str = "") -> str:
    """The whole named click: focus-free ways first, then the pointer ways through `input_hands`."""
    try:
        out = act_click(target_name, double, right, window)
        if out.handled:
            return out.line
        return _pointer_click(out, target_name, double, right, window)
    except Exception as exc:  # noqa: BLE001 — never raises into the turn
        _swallowed()
        return f"HATA (UI Tıklama): {type(exc).__name__}: {exc}"


def _pointer_click(out: Outcome, target_name: str, double: bool, right: bool, window: str) -> str:
    be = BACKEND
    action, button = ("double", "left") if double and not right else ("click", "right" if right else "left")
    his = (0, "")
    centre, visible, name, ctype = out.centre, out.visible, out.name, out.ctype
    how = "imleçle tıklandı, imleç geri kondu"
    fronted = ""
    if not (visible and centre):   # way 4: covered / off-screen / minimised: front it (verified), look again
        how = "pencere öne alınıp imleçle tıklandı, imleç geri kondu"
        his = be.his_window()
        why = be.front(window) if window else ""
        if why:
            return f"YAPILMADI — hedef pencere öne alınamadı ({why}); tıklanmadı."
        wait = float(_cfg("hands.uia_call_wait_sec", 2.0) or 2.0)
        box: dict = {}

        def look():
            tgt, err = be.resolve(target_name, window, False)
            box["tgt"], box["err"] = tgt, err

        done, _v, exc = be.call(look, wait)
        tgt = box.get("tgt")
        if tgt is None or not (tgt.visible and tgt.centre):
            reason = box.get("err") or ("UIA cevap vermedi" if not done else
                                        f"'{name}' pencere öne alındıktan sonra da ekranda görünmüyor (örtülü ya da ekran dışı)")
            return f"YAPILMADI — {reason}; tıklanmadı (imleç ve girdi gönderilmedi)."
        centre, name, ctype = tgt.centre, tgt.name, tgt.ctype
        fronted = " (pencere öne alındı)"
    if not may_dispatch():
        return "YAPILMADI — talimat değişti."
    res = be.mouse(action=action, x=centre[0], y=centre[1], button=button)
    post_fg = be.foreground()
    sent = res.startswith("GİRDİ GÖNDERİLDİ")
    verb = "TIKLANDI" if sent else "TIKLANAMADI"
    line = (f"{verb}: '{name}' ({ctype}) @ ({centre[0]}, {centre[1]}) — {how if sent else 'imleç yolu'}{fronted}; "
            f"UIA: {out.why} | {res}")
    if his[0]:
        line += be.give_back(his, post_fg)
    return line


# ----------------------------------------------------------------------------- type
def _short(text: str, n: int = 80) -> str:
    text = str(text)
    return text if len(text) <= n else f"{text[:n]}… ({len(text)} karakter)"


def _norm(text: str) -> str:
    return str(text).replace("\r\n", "\n").replace("\r", "\n")


def act_type(target_name: str, text: str, press_enter: bool = False, clear_first: bool = True,
             window: str = "") -> Outcome:
    """Way 1 for typing: ValuePattern.SetValue + read-back. handled False: keyboard way."""
    be = BACKEND
    kill = be.kill_reason()
    if kill:
        return Outcome(True, f"YAPILMADI — {kill}; hiçbir şey yapılmadı.")
    wait = float(_cfg("hands.uia_call_wait_sec", 2.0) or 2.0)
    limit = int(_cfg("hands.setvalue_max_chars", 20000) or 20000)
    run = _Run()
    allowed = dispatch_guard(wait)
    his = be.his_window()
    pre = _snapshot(be)
    sense_t0 = be.hand_t0()
    text = str(text if text is not None else "")

    def work():
        tgt, err = be.resolve(target_name, window, True)
        if tgt is None:
            run.err = err
            return
        run.tgt = tgt
        other = be.judge_other(target_name, True, window, tgt)
        if other:
            run.other = other
            return
        if not tgt.enabled:
            run.skipped = (f"YAPILMADI — '{tgt.name}' ({tgt.ctype}) devre dışı (IsEnabled=false); hiçbir yol denenmedi.")
            return
        pats = be.patterns(tgt.elem)
        run.pats = pats
        state = be.read_state(tgt, pats)
        way = plan_type(tgt.ctype, pats.keys(), bool(state.get("read_only")))
        if way is None:
            run.why = ("kutu salt okunur" if state.get("read_only") else
                       f"UIA'da yazılabilir değer deseni yok (desenler: {_pat_names(pats)})")
            return
        new = text if clear_first else str(state.get("value", "")) + text
        if len(new) > limit:
            run.why = f"değer {len(new)} karakter (SetValue sınırı {limit}); klavye yolu"
            return
        if tgt.has_focus and be.eray_active():
            run.skipped = (f"YAPILMADI — '{tgt.name}' kutusu şu an klavye odağında ve Eray'ın elleri çalışıyor; "
                           "değerinin üstüne yazılmadı (yazdığını korudum). Odak başka yerdeyken ya da elini çekince dene.")
            return
        run.way = way
        if not tgt.password and state.get("value") == new and not press_enter:
            run.skipped = "Alan zaten istenen değerde. Değiştirilmedi."
            return
        if not clear_first and "value" not in state:
            run.skipped = "YAPILMADI — önceki değer okunamadı, üzerine yazmadım."
            return
        run.typed = new
        run.before = _snapshot(be, state, be.wins(tgt.pid))
        run.shots = be.screen_begin(tgt.centre) if tgt.visible else None
        if not allowed() or be.kill_reason():
            run.skipped = "YAPILMADI — süre doldu veya talimat değişti."
            return
        run.acting = True
        try:
            be.perform(way, pats, state, value=new)
        except Exception as exc:  # noqa: BLE001
            run.failed = f"{way.label}: {type(exc).__name__}: {exc}"
            run.acting = False
            return
        run.performed = True
        run.after = _snapshot(be, be.read_state(tgt, pats), be.wins(tgt.pid))

    done, _val, exc = be.call(work, wait)
    early = _early(be, wait, run, done, exc, "UI Yazma")
    if early is not None:
        return early
    tgt = run.tgt
    base = dict(centre=tgt.centre, visible=tgt.visible, name=tgt.name, ctype=tgt.ctype)
    if run.failed:
        return Outcome(True, "DOĞRULANAMADI — UIA işleminin etkisi belirsiz. Tekrarlamadan önce kontrol et.", **base)
    if run.way is None:
        return Outcome(False, why=run.why or f"UIA çağrısı hata verdi ({run.failed})", **base)
    head = f"DEĞER AYARLANDI: '{tgt.name}' kutusu — odak, imleç ve pano alınmadan: {run.way.label}"
    parts = [head]
    if not (run.performed and run.after is not None):
        post = _snapshot(be, None, be.wins(tgt.pid))
        parts += [_timeout_line(run, wait), untouched_line(run.before or pre, post)]
    else:
        got = (run.after.get("state") or {}).get("value")
        if tgt.password:
            parts.append("gizli alan: yazılan ve okunan değer gösterilmez")
        elif got is None:
            parts.append(f"yazılan: '{_short(text)}'; değer geri okunamadı")
        elif _norm(got) == _norm(run.typed):
            parts.append(f"yazılan: '{_short(text)}'; geri okunan değer yazılanla aynı ({len(got)} karakter)")
        else:
            parts.append(f"yazılan: '{_short(text)}'; geri okunan değer FARKLI: '{_short(got)}' "
                         "(uygulama değeri kabul etmedi ya da değiştirdi; klavye yolunu seçebilirsin)")
        if not clear_first:
            parts.append("değer baştan yazıldı (imleç konumu ve geri alma geçmişi sıfırlandı)")
        other = facts({k: v for k, v in run.before.items() if k != "state"},
                      {k: v for k, v in run.after.items() if k != "state"})
        if other:
            parts.append(other)
    matched = (run.performed and run.after is not None and not tgt.password
               and (run.after.get("state") or {}).get("value") == run.typed)
    if not matched:
        parts[0] = "DOĞRULANAMADI — hedef alanın değeri doğrulanmadı. Tekrarlamadan önce kontrol et."
    elif not press_enter:
        from core.turn.effect_verify import mark_verified
        mark_verified("type_into_ui_element")
    if press_enter and matched and not may_dispatch():
        parts.insert(0, "DOĞRULANAMADI — Enter gönderilmedi.")
    elif press_enter and matched:
        parts.append(_press_enter(be, target_name, window, his))
        his = (0, "")   # handed back inside
    line = " | ".join(p for p in parts if p)
    line += be.give_back(his, _post_foreground(be, his)) + be.hand_fact(sense_t0)
    shot = be.screen_fact(run.shots)
    line += shot if shot else ""
    return Outcome(True, line, **base)


def _press_enter(be, target_name: str, window: str, his: tuple) -> str:
    """Enter needs the keyboard: brief focus (window fronted, element focused), the key, the foreground handed back. Reported."""
    why = be.front(window) if window else ""
    if why:
        return f"Enter gönderilmedi: hedef pencere öne alınamadı ({why})"
    wait = float(_cfg("hands.uia_call_wait_sec", 2.0) or 2.0)
    done, ok, exc = be.call(lambda: be.focus_named(target_name, window, True), wait)
    if not done or exc is not None or not ok:
        return "Enter gönderilmedi: hedef kutu odaklanmadı." + be.give_back(his, be.foreground())
    elif not may_dispatch():
        return "Enter gönderilmedi: talimat değişti." + be.give_back(his, be.foreground())
    else:
        focus = "kutuya odak verildi"
    res = be.press_keys("enter")
    return f"Enter için kısa odak ({focus}) | {res}" + be.give_back(his, be.foreground())


def type_text(target_name: str, text: str, press_enter: bool = False, clear_first: bool = True, window: str = "") -> str:
    """The whole named typing: SetValue first, then front + pointer click + keys through `input_hands` (pointer put back,
    foreground handed back, no clipboard)."""
    try:
        out = act_type(target_name, text, press_enter, clear_first, window)
        if out.handled:
            return out.line
        return _keyboard_type(out, target_name, str(text if text is not None else ""), press_enter, clear_first, window)
    except Exception as exc:  # noqa: BLE001
        _swallowed()
        return f"HATA (UI Yazma): {type(exc).__name__}: {exc}"


def _keyboard_type(out: Outcome, target_name: str, text: str, press_enter: bool, clear_first: bool, window: str) -> str:
    be = BACKEND
    his = be.his_window()
    why = be.front(window) if window else ""
    if why:
        return f"YAPILMADI — hedef pencere öne alınamadı ({why}); yazılmadı."
    wait = float(_cfg("hands.uia_call_wait_sec", 2.0) or 2.0)
    box: dict = {}

    def look():
        tgt, err = be.resolve(target_name, window, True)
        box["tgt"], box["err"] = tgt, err

    done, _v, _exc = be.call(look, wait)
    tgt = box.get("tgt")
    if tgt is None or not (tgt.visible and tgt.centre):
        reason = box.get("err") or ("UIA cevap vermedi" if not done else
                                    f"'{out.name or target_name}' ekranda görünmüyor (örtülü ya da ekran dışı)")
        return f"YAPILMADI — {reason}; yazılmadı (girdi gönderilmedi)."
    cx, cy = tgt.centre
    back = be.cursor()
    steps: list = [{"click": "left", "at": [cx, cy]}]
    if clear_first:
        steps += [{"key": "ctrl+a"}, {"key": "backspace"}]
    if text or press_enter:
        steps.append({"text": text, "enter": bool(press_enter)})
    if back is not None:
        steps.append({"to": [back[0], back[1]]})
    if not may_dispatch():
        return "YAPILMADI — talimat değişti."
    res = be.sequence(steps)
    post_fg = be.foreground()
    sent = res.startswith("GİRDİ GÖNDERİLDİ")
    head = ((f"YAZILDI: '{tgt.name}' kutusuna girdi gönderildi" if sent else f"YAZILAMADI: '{tgt.name}' kutusu")
            + f" — pencere öne alınıp kutuya tıklanarak klavyeyle (pano kullanılmadı, imleç geri kondu); UIA: {out.why}")
    line = f"{head} | {res}"
    if his[0]:
        line += be.give_back(his, post_fg)
    return line
