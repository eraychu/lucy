"""Red-line facts of ONE Cua Driver call (the registered tool `cua`, core/arac/cua.py).

A `run_steps` batch is ONE call and gets ONE check: its steps are read as the same primitive events the input hands use
(`core/redline/girdi.py`: typed text, key combos, a click on a named element), against the window each step names (the
driver's `window_id` IS the Win32 handle), and joined into one `GuiFacts` by the same pipeline (`girdi.from_events`). So
the structural lines are the ones a direct hand meets:
- a payment field / frame among the targets -> money;
- Explorer + Delete (or Ctrl+D) with the read selection -> destruction;
- a terminal line that would run -> the shell parser (an unknown line is judged);
- an acting step in a confirmation surface (`#32770` dialog, modal owned window, the Recycle Bin) -> judged.
Ordinary GUI steps ride the fast path (`kirmizi_cizgi.gui_hizli`, `core.redline._hizli_gui`); with the setting off, or on her
own initiative, the judge reads `girdi_olaylari` (every step's text, keys and target in order, in full).

Element names come from `core.hands.cua.BOOK` (what the model's last window reads said about a token / index). A step whose
target is unknown (pixels, an unread token) is an unreadable step (`belirsiz`), exactly like an input-hands step after a focus
change. No keyword lists: a name is a fact for the reader and the judge, never a rule.
"""
from __future__ import annotations

from core.jarvis_log import swallowed as _swallowed
from core.redline import girdi, gui

_HATALAR = girdi._HATALAR
_STEP_LIMIT = 64


def _combo(keys, modifiers=None) -> str:
    if isinstance(keys, str):
        parts = [keys]
    else:
        parts = [str(k) for k in (keys or ())]
    mods = [str(m) for m in (modifiers or ())] if isinstance(modifiers, (list, tuple)) else []
    return "+".join(mods + parts)


def _element(wid, a: dict):
    from core.hands import cua

    return cua.BOOK.lookup(wid, a.get("element_token"), a.get("element_index"))


def _named(wid, a: dict) -> str:
    hit = _element(wid, a)
    return (hit[1] if hit else "") or ""


def _step_events(tool: str, a: dict, wid, title: str) -> list:
    """Events of one driver action. Always at least one (an unknown step is a `belirsiz` event, never nothing)."""
    name = _named(wid, a)
    if tool in ("click", "double_click", "right_click"):
        if name:
            right = tool == "right_click" or str(a.get("button") or "") in ("right", "middle")
            dbl = tool == "double_click" or int(a.get("count") or 1) > 1
            return [("tap", {"text": name, "window": title or None, "double_click": dbl, "right_click": right})]
        where = f"({a.get('x')}, {a.get('y')})" if a.get("x") is not None else str(a.get("element_token") or "?")
        return [("belirsiz", {"neden": "tıklanan öğe okunamadı (piksel ya da okunmamış öğe)",
                              "ayrinti": f"tıklama {where}"})]
    if tool in ("type_text", "set_value"):
        text = str(a.get("text") if tool == "type_text" else a.get("value") or "")
        if name:
            return [("type_into_ui_element", {"target_name": name, "text": text, "press_enter": False})]
        return [("type", {"text": text})]
    if tool == "press_key":
        return [("press", {"keys": _combo(a.get("key"), a.get("modifiers"))})]
    if tool == "hotkey":
        return [("press", {"keys": _combo(a.get("keys"))})]
    if tool == "invoke_menu":
        path = [str(p) for p in (a.get("path") or ()) if p]
        if path:
            return [("tap", {"text": path[-1], "window": title or None})]
        return [("belirsiz", {"neden": "menü yolu okunamadı"})]
    if tool == "drag":
        return [("belirsiz", {"neden": "sürükleme: neyin taşındığı okunamadı",
                              "ayrinti": f"sürükle ({a.get('from_x')}, {a.get('from_y')}) -> ({a.get('to_x')}, {a.get('to_y')})"})]
    if tool in ("scroll", "move_cursor", "launch_app", "bring_to_front"):
        return [("move", {})]
    return [("belirsiz", {"neden": f"tanınmayan sürücü eylemi: {tool[:30]}"})]


def _plan(call: dict) -> tuple[list, bool]:
    """-> ([(window_id | None, [events])...] grouped by window in order, readable)."""
    from core.hands import cua_run

    tool = str(call.get("tool") or "")
    a = call.get("args") if isinstance(call.get("args"), dict) else {}
    groups: dict = {}

    def add(wid, evs):
        groups.setdefault(wid, []).extend(evs)

    if tool == "run_steps":
        steps = a.get("steps")
        if not isinstance(steps, list) or not steps:
            return [], False
        default = a.get("window_id")
        for st in steps[:_STEP_LIMIT]:
            if not isinstance(st, dict):
                return [], False
            stool = str(st.get("tool") or next((k for k in st if k not in ("args", "wait_for", "expect", "timeout_ms")), ""))
            sa = st.get("args") if isinstance(st.get("args"), dict) else {k: v for k, v in st.items() if k != "tool"}
            if stool in ("press", "type"):
                stool = {"press": "press_key", "type": "type_text"}[stool]
            wid = sa.get("window_id", (sa.get("target") or {}).get("window_id") if isinstance(sa.get("target"), dict) else None)
            wid = default if wid is None else wid
            add(wid, _step_events(stool, sa, wid, cua_run.window_title(wid) if wid is not None else ""))
        if len(steps) > _STEP_LIMIT:
            add(default, [("belirsiz", {"neden": "çok sayıda adım: hepsi okunmadı (fail-closed)"})])
    elif tool == "run_script":
        script = str(a.get("script") or "")
        add(None, [("belirsiz", {"neden": "betik: adımları önceden okunamıyor", "ayrinti": "betik: " + script[:600],
                                 "yazi": True})])
    else:
        wid = cua_run.target_window(tool, a)
        add(wid, _step_events(tool, a, wid, cua_run.window_title(wid) if wid is not None else ""))
    return list(groups.items()), True


def _reader(r: gui.Okuyucu, wid) -> gui.Okuyucu:
    """The reader of the window a step names; a window that cannot be read is an all-unknown reader (fail-closed)."""
    if wid is None:
        return girdi._BILINMEYEN
    try:
        from tools import hands

        h = int(wid)
        rr = girdi._hedef(r, f"0x{h:x}")
        if rr is not r:
            return rr
        fg = hands.BACKEND.foreground()
        if fg and (fg == h or hands.BACKEND.root_of(fg) == h):
            return r                      # already in front: the real focus is readable
        return girdi._BILINMEYEN
    except _HATALAR:
        _swallowed()
        return girdi._BILINMEYEN


def _app_window(wid) -> bool:
    """Is this top-level window an application's own window rather than a confirmation surface? Structure only: a window
    with a minimize / maximize box and no owner can be put in the taskbar and left (Character Map is a `#32770` dialog by
    class but an app; a "delete this?" box has a close button only). Unreadable = not an app window (stays judged)."""
    try:
        import ctypes

        u = ctypes.windll.user32
        h = int(wid)
        style = ctypes.c_long(u.GetWindowLongW(h, -16)).value & 0xFFFFFFFF
        return bool(style & 0x00030000) and not u.GetWindow(h, 4) and bool(u.IsWindowEnabled(h))
    except Exception:  # noqa: BLE001
        _swallowed()
        return False


def facts(args: dict | None, r: gui.Okuyucu) -> gui.GuiFacts:
    """Structural facts of one `cua` call (see the module doc). Fail-closed when the call cannot be read."""
    call = args if isinstance(args, dict) else {}
    groups, ok = _plan(call)
    if not ok or not groups:
        d = gui._base(r.pencere_on(), None)
        d.update(isleme=True, neden="sürücü çağrısı okunamadı (fail-closed)")
        return gui._finish(d, r)
    items = []
    import dataclasses

    for wid, ev in groups:
        f = girdi.from_events(ev, True, _reader(r, wid))
        if f.onay_penceresi and wid is not None and _app_window(wid):
            # an app built as a dialog (class `#32770`) is no confirmation surface: its acting steps are ordinary GUI steps
            f = dataclasses.replace(f, onay_penceresi=False, iletisim_metni=None)
        items.append(f)
    out = items[0] if len(items) == 1 else girdi._birlestir(items)
    if len(items) > 1:                    # events of several windows: the judge facts of the first would speak for all
        out = dataclasses.replace(out, belirsiz=True)
    return out
