"""The input hands (`core/arac/girdi.py`: press_keys, type_text, mouse, input_sequence) as the GUI gate reads them.

The gate's structural readers (`core.redline.gui.facts`) know the screen events by their primitive shape: a key combo
(`press`), typed text (`type`), a click at a point (`click`), a drag (`drag`), a free event (`move` / `scroll`). The input
hands are those same events behind other names, so this module only TRANSLATES a call into primitive events, asks
`gui.facts` for each (no new rule, no word list) and merges the answers dangerous-side-first. Nothing here decides.

- `press_keys`: the combos (`action=up` is a release: free). `type_text`: the text (+ a line break when `press_enter`).
- `mouse`: move / scroll are free; click / double are a click at (x, y), or where the cursor is; `down` on the left
  button is the start of a drag (file drag-and-drop moves things), on the right / middle button a context click; `up`
  completes what `down` began (free).
- `input_sequence`: every step translated the same way, IN ORDER. The screen is read once, BEFORE the call; a step that may
  change the focus or the screen (any click / mouse down, a key that is not proven focus-preserving, typed text with a
  line break or a tab) makes that reading stale. After it, every click, drag, typed text and focus-dependent key (Enter,
  Space, Delete, Ctrl+D, a paste) is unknown -> `isleme` (fail-closed, like an element that was not found): the same steps
  as separate calls would each be read on the real screen, so one call is never judged freer than the calls it replaces.
  Consecutive text steps are one typed text (typing is typing), so a terminal line split over two steps is read whole.
  A click whose point cannot be known (after a raw relative mouse move, which depends on pointer acceleration) is unknown
  too. Typed text together with keys in one call: the console line a later Enter would run is not what is on screen now,
  so in a terminal the line is `bilinmiyor` (opaque). A sequence that sends nothing (waits, scrolls, releases, moves)
  is free. Keys and text are read together, at most `_OLAY_SINIRI` distinct events.
- Held modifiers: `press_keys(action="down")` keeps a key down for up to 20 s (`tools.input_hands.held_modifiers`), and a
  sequence's own `down` step does so inside the call. Every combo is read WITH the held modifiers (a Delete while Shift is
  held is Shift+Delete), and while a modifier is held typed text and clicks are unknown (what the app does with them
  changes).
- `yazi`: any typed text or paste combo in the call. Together with a payment field anywhere in the call's facts it is a
  money step (`core.redline._gui`), whichever hand typed it.
- `window=` names a window the hands will front BEFORE acting; the gate reads that window (not the one that happens to be
  in front now). The focused element inside a window that is not yet in front is unknown, so an Enter / Space there reads
  fail-closed, while a console line, an Explorer selection and the process / class of the window are read from the window
  itself. An element at a screen point belongs to the window that is on top NOW: it counts only when that window is the
  named one (else the point is unknown). When the window cannot be read at all the whole call reads as unknown.

DEFAULT-JUDGED (orchestrator decision after the third security review: a structural reader cannot be complete against a
general keyboard, so the default changed instead of one more shape being patched). A call of the input hands is
structurally FREE only when `_yapisal_serbest` says so, and that function says yes to exactly two shapes:
  (a) nothing is sent that acts: mouse move, scroll, wait, key release;
  (b) typed text with no line break, no tab and no control character into a focused element that is readable and is not a
      payment field - and, in a terminal, only when the focus is that terminal's console text control (its line is read).
Every other call (a key press of any kind, a click or a button down, a paste, Enter, text with a line break, anything the
reader could not read) gets `varsayilan_yargi=True` (`isleme` keeps what the structural reading says, so a click that only
focuses a card field is not turned into a money step): `core.redline._gui` turns it into an opaque finding, so the judge
decides - on top of every stricter structural finding (money, destruction, a known destructive
line, an unreadable step), never instead of one. The facts the judge gets are complete: `girdi_olaylari` (the typed text,
key lists, clicks, in order and in full), the window (process / class / title), the focused element and `oge_degeri` (what
it holds now), `konsol` (the console line now or "bilinmiyor"), `secili_ogeler` (Explorer selection).

Reads only; sends no input (like the rest of `core.redline.gui`).
"""
from __future__ import annotations

import dataclasses

from core.jarvis_log import swallowed as _swallowed
from core.redline import gui

GIRDI_ARACLARI = frozenset({"press_keys", "type_text", "mouse", "input_sequence"})
_OLAY_SINIRI = 16            # engineering: distinct events read per call (each can be a bounded UIA read)
_HATALAR = (OSError, AttributeError, ValueError, TypeError, RuntimeError, ImportError, KeyError)
_BIRAKMA = {"x1": "left", "x2": "left"}
_DEGISTIRICILER = ("ctrl", "alt", "shift", "win")
_ODAK_KIRAN = ("\n", "\r", "\t")           # typed, these submit or move the focus (Enter, Tab)
_BILINMEYEN = gui.Okuyucu()                # reads nothing: every method answers None / [] (everything unknown)

_SESSIZ_ADIMLAR = ("wait", "scroll", "mouse_up", "to", "move")      # steps that send no key and no click
_NEDEN_NOKTA = "tıklama noktası bilinmiyor (fail-closed)"
_NEDEN_BAYAT = "önceki adım odağı ya da ekranı değiştirmiş olabilir: bu adımın neye gideceği bilinmiyor (fail-closed)"
_NEDEN_TUTULAN = "basılı tutulan bir değiştirici tuş var: tıklama/yazı neye dönüşür bilinmiyor (fail-closed)"


class _PencereOkuyucu(gui.Okuyucu):
    """Reads as the named window instead of the current foreground; everything else is the wrapped reader."""

    def __init__(self, base: gui.Okuyucu, pencere: gui.Pencere, kok=None):
        self._b = base
        self._p = pencere
        self._kok = kok if callable(kok) else (lambda h: h)

    def pencere_on(self):
        return self._p

    def odak(self):
        return None      # the focus inside a window that is not in front yet is unknown (fail-closed readings follow)

    def oge_noktada(self, x, y):
        # The element at a screen point is whatever is on top NOW. The hands front the named window BEFORE acting, so
        # only an element that already belongs to that window is what the click will hit; any other is not.
        oge = self._b.oge_noktada(x, y)
        p = getattr(oge, "pencere", None)
        if oge is None or p is None or not getattr(p, "hwnd", 0):
            return None
        try:
            return oge if self._kok(p.hwnd) == self._p.hwnd else None
        except _HATALAR:
            _swallowed()
            return None

    def oge_adla(self, ad, pencere=None, rol=None):
        return self._b.oge_adla(ad, pencere, rol)

    def tarayici(self):
        return self._b.tarayici()

    def gezgin_secimi(self, pencere):
        return self._b.gezgin_secimi(pencere)

    def konsol_satiri(self, pencere):
        return self._b.konsol_satiri(pencere)

    def konsol_bekliyor(self, pencere):
        return self._b.konsol_bekliyor(pencere)

    def iletisim_metni(self, pencere):
        return self._b.iletisim_metni(pencere)

    def onay_penceresi(self, pencere):
        return self._b.onay_penceresi(pencere)


def _hedef(r: gui.Okuyucu, spec) -> gui.Okuyucu:
    """The reader for a call that names a `window`: that window when it is a real, single, not-yet-front window. A
    window that cannot be read is an all-unknown reader (fail-closed), never the window that happens to be in front."""
    s = str(spec or "").strip()
    if not s:
        return r
    try:
        from tools import hands

        res = hands.resolve_window(s)
        win = res.win
        if win is None or res.ambiguous:
            return r         # the hands will refuse (not found / tied); nothing is sent
        fg = hands.BACKEND.foreground()
        if fg and (fg == win.hwnd or hands.BACKEND.root_of(fg) == win.hwnd):
            return r         # already in front: the real focused element is readable
        mk = getattr(r, "_pencere", None)
        pen = mk(win.hwnd) if callable(mk) else None
        if pen is None:
            pen = gui.Pencere(surec=(win.proc or "").casefold(), sinif=hands.facts_of(win).cls, baslik=win.title,
                              hwnd=win.hwnd)
        return _PencereOkuyucu(r, pen, lambda h: hands.BACKEND.root_of(h) or h)
    except _HATALAR:
        _swallowed()
        return _BILINMEYEN


def cursor_pos() -> tuple | None:
    """Where the mouse cursor is now (physical desktop pixels, the unit of `see_screen`); None = unreadable."""
    try:
        import ctypes
        from ctypes import wintypes

        from tools import hands

        with hands.BACKEND.dpi():
            p = wintypes.POINT()
            if ctypes.windll.user32.GetCursorPos(ctypes.byref(p)):
                return (int(p.x), int(p.y))
    except _HATALAR:
        _swallowed()
    return None


def _fiziksel_tutulan() -> frozenset:
    """Modifier keys that are physically down right now (Eray holding Shift on his keyboard): `GetAsyncKeyState`, the
    key state the next synthetic key meets. Unreadable -> none (the hands' own record is read separately)."""
    try:
        import ctypes
        import sys

        if sys.platform != "win32":
            return frozenset()
        gks = ctypes.windll.user32.GetAsyncKeyState
        vks = {"ctrl": (0x11,), "shift": (0x10,), "alt": (0x12,), "win": (0x5B, 0x5C)}
        return frozenset(n for n, ks in vks.items() if any(gks(k) & 0x8000 for k in ks))
    except _HATALAR:
        _swallowed()
        return frozenset()


def _tutulan() -> frozenset:
    """Modifier keys held down now: left by an earlier call (read-only accessor of the hands, up to 20 s) or physically
    down. Unreadable record -> assume Shift, the one that changes what Delete means (fail-closed)."""
    try:
        from tools import input_hands as ih

        kayit = frozenset(str(n) for n in ih.held_modifiers())
    except _HATALAR:
        _swallowed()
        kayit = frozenset({"shift"})
    return kayit | _fiziksel_tutulan()


def _tutulan_dugmeler() -> frozenset:
    """Mouse buttons an earlier call left down (read-only accessor of the hands). Unreadable record -> assume the left one
    is down (fail-closed: a `mouse up` is then read as a click at the cursor, which is judged)."""
    try:
        from tools import input_hands as ih

        return frozenset(str(n) for n in ih.held_buttons())
    except _HATALAR:
        _swallowed()
        return frozenset({"left"})


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _tus_dizesi(value, tutulan=frozenset()) -> str:
    """The key string the gate reads = exactly the keys the hands press: the hands' own parser splits it (a chord of
    several main keys becomes one combo per main key, each with the modifiers), so a key the gate's plain splitter would
    drop (`delete+a`) is still read. `tutulan`: modifiers that are held down meanwhile, they belong to every combo. An
    unparsable string is passed on as it is (the hands then refuse and send nothing)."""
    raw = " ".join(str(v) for v in value) if isinstance(value, (list, tuple)) else value
    try:
        from tools import input_hands as ih

        combos, err = ih.parse_combos(raw)
    except _HATALAR:
        _swallowed()
        return str(raw or "")
    if err:
        return str(raw or "")
    out = []
    for c in combos:
        mods = [k.name for k in c.keys if k.name in _DEGISTIRICILER]
        mods += [m for m in _DEGISTIRICILER if m in tutulan and m not in mods]
        rest = [k.name for k in c.keys if k.name not in _DEGISTIRICILER]
        out.extend(["+".join(mods + [k]) for k in rest] or ["+".join(mods)])
    return " ".join(out)


def _mod_adlari(value) -> set:
    """The modifier names inside a key string (for the held set a `down` / `up` step changes)."""
    try:
        from tools import input_hands as ih

        combos, err = ih.parse_combos(" ".join(str(v) for v in value) if isinstance(value, (list, tuple)) else value)
    except _HATALAR:
        _swallowed()
        return set()
    if err:
        return set()
    return {k.name for c in combos for k in c.keys if k.name in _DEGISTIRICILER}


def _belirsiz(neden: str, yazi: bool = False, ayrinti: str | None = None) -> tuple:
    """An event whose effect cannot be read. `ayrinti` = WHAT it sends (typed text, keys, click): the judge must see it
    even when the place it goes to is unknown."""
    return ("belirsiz", {"neden": neden, "yazi": yazi, "ayrinti": ayrinti})


def _odak_rolu(r: gui.Okuyucu):
    """Role of what has the keyboard focus now (a terminal's line is a text field); None = unreadable."""
    try:
        oge = r.odak()
        p = (oge.pencere if oge is not None and oge.pencere is not None else None) or r.pencere_on()
        return "metin_alani" if gui._terminal_mi(p) else (oge.rol if oge is not None else None)
    except _HATALAR:
        _swallowed()
        return None


def _olaylar(tool: str, a: dict, r: gui.Okuyucu) -> tuple:
    """-> (events, readable). An event is (primitive name, args) or ("belirsiz", {...}) for what cannot be known."""
    if tool == "input_sequence":
        return _dizi(a, r)
    tut = _tutulan()             # modifiers an earlier call left down
    if tool == "press_keys":
        if str(a.get("action") or "press").casefold() == "up":
            return [("move", {})], True
        return [("press", {"keys": _tus_dizesi(a.get("keys"), tut)})], True
    if tool == "type_text":
        text = str(a.get("text") or "")
        if gui._bool(a.get("press_enter")):
            text += "\n"
        if tut:
            return [_belirsiz(_NEDEN_TUTULAN, yazi=True, ayrinti="yazı: " + text)], True
        return [("type", {"text": text})], True
    if tool == "mouse":
        act = str(a.get("action") or "click").casefold()
        if tut and act not in ("move", "scroll") and not (act == "up" and not _tutulan_dugmeler()):
            return [_belirsiz(_NEDEN_TUTULAN, ayrinti=_fare_tarifi(a))], True
        return _fare(a, _int(a.get("x")), _int(a.get("y")), cursor_pos())
    return [], False


def _fare_tarifi(a: dict) -> str:
    return f"fare {str(a.get('action') or 'click').casefold()} ({str(a.get('button') or 'left').casefold()})"


def _fare(a: dict, x, y, cur) -> tuple:
    act = str(a.get("action") or "click").casefold()
    btn = str(a.get("button") or "left").casefold()
    if act in ("move", "scroll") or (act == "up" and not _tutulan_dugmeler()):
        return [("move", {})], True
    pt = (x, y) if x is not None and y is not None else cur
    if pt is None:
        return [_belirsiz(_NEDEN_NOKTA, ayrinti=_fare_tarifi(a))], True
    if act == "down":
        if _BIRAKMA.get(btn, btn) == "left":
            return [("drag", {"x": pt[0], "y": pt[1]})], True
        return [("click", {"x": pt[0], "y": pt[1], "button": "right"})], True
    return [("click", {"x": pt[0], "y": pt[1], "button": "right" if btn in ("right", "middle") else "left",
                       "double": act == "double"})], True


def _dizi(a: dict, r: gui.Okuyucu) -> tuple:
    """`input_sequence`: the steps in order (see the module doc: after a step that may change the focus or the screen,
    clicks / drags / typed text / focus-dependent keys are unknown)."""
    steps = a.get("steps")
    if isinstance(steps, str):
        try:
            import json

            steps = json.loads(steps)
        except ValueError:
            return [], False
    if not isinstance(steps, (list, tuple)) or not steps or not all(isinstance(s, dict) for s in steps):
        return [], False
    ev: list = []
    pos = cursor_pos()           # None = unknown from the start
    tutulan = set(_tutulan())    # modifiers held down: from earlier calls, then by this sequence's own `down` steps
    bayat = False                # a step may have changed the focus / screen since the one reading the gate has
    tampon = ""                  # typed text not emitted yet: consecutive text steps are one typed text
    rol: list = []               # role of the focus at the start (read once, only when a key needs it)

    def yaz_bosalt() -> None:
        nonlocal tampon, bayat
        if not tampon:
            return
        metin, tampon = tampon, ""
        if tutulan:
            ev.append(_belirsiz(_NEDEN_TUTULAN, yazi=True, ayrinti="yazı: " + metin))
        elif bayat:
            ev.append(_belirsiz(_NEDEN_BAYAT, yazi=True, ayrinti="yazı: " + metin))
        else:
            ev.append(("type", {"text": metin}))
        if any(ch in metin for ch in _ODAK_KIRAN):
            bayat = True         # Enter / Tab ran: the focus (and the screen) may be elsewhere now

    for s in steps:
        if "text" in s:
            tampon += str(s.get("text") or "") + ("\n" if s.get("enter") else "")
            if any(ch in tampon for ch in _ODAK_KIRAN):
                yaz_bosalt()
            continue
        dugme_birak = "mouse_up" in s and bool(_tutulan_dugmeler())    # releases a button an earlier call left down = a click
        if dugme_birak or not any(k in s for k in _SESSIZ_ADIMLAR):
            yaz_bosalt()         # a step that sends nothing (a wait, a scroll, a move) does not split the typed text
        if "key" in s or "hold" in s or "down" in s:
            ham = s.get("key") if "key" in s else s.get("hold") if "hold" in s else s.get("down")
            dizge = _tus_dizesi(ham, tutulan)
            birlesimler = gui.normalize_keys(dizge)
            ayrisik = [gui._split_combo(cb) for cb in birlesimler]
            if bayat and any(gui._odak_bagimli(m, k) or cb in gui._YAPISTIR
                             for (m, k), cb in zip(ayrisik, birlesimler)):
                ev.append(_belirsiz(_NEDEN_BAYAT, yazi=any(cb in gui._YAPISTIR for cb in birlesimler),
                                    ayrinti="tuş: " + dizge))
            else:
                ev.append(("press", {"keys": dizge}))
            if not bayat:
                if not rol:
                    rol.append(_odak_rolu(r))
                for (m, k) in ayrisik:
                    # A modifier alone keeps the focus (Alt / Win alone open a menu / Start); a main key must be proven.
                    if (not k and ({"alt", "win"} & m)) or (k and not gui._odagi_tutar(m, k, rol[0])):
                        bayat = True
            if "down" in s:
                tutulan |= _mod_adlari(ham)
        elif "up" in s:
            tutulan -= _mod_adlari(s.get("up"))
        elif "to" in s:
            v = s.get("to")
            pos = (_int(v[0]), _int(v[1])) if isinstance(v, (list, tuple)) and len(v) == 2 else None
            if pos is not None and None in pos:
                pos = None
        elif "move" in s:
            pos = None           # raw relative movement: where the cursor ends up depends on pointer acceleration
        elif "click" in s or "mouse_down" in s or dugme_birak:
            kind = "click" if "click" in s else "mouse_down" if "mouse_down" in s else "mouse_up"
            at = s.get("at")
            if kind == "click" and isinstance(at, (list, tuple)) and len(at) == 2:
                pos = (_int(at[0]), _int(at[1]))
                if None in pos:
                    pos = None
            v = str(s.get(kind) or "").casefold()
            sub, _ = _fare({"action": "double" if v == "double" else "click" if kind == "click"
                            else "up" if kind == "mouse_up" else "down",
                            "button": "left" if v == "double" else v},
                           pos[0] if pos else None, pos[1] if pos else None, None)
            tarif = f"{kind} ({v or 'left'})" + (f" konum {pos}" if pos else "")
            if tutulan:
                ev.append(_belirsiz(_NEDEN_TUTULAN, ayrinti=tarif))
            elif bayat:
                ev.append(_belirsiz(_NEDEN_BAYAT, ayrinti=tarif))
            else:
                ev.extend(sub)
            bayat = True         # a click / button press can move the focus, open a menu or a dialog
        # wait / scroll / mouse_up: nothing is sent that the screen reading depends on (free)
    yaz_bosalt()
    return (ev or [("move", {})]), True


def _birlestir(items: list) -> gui.GuiFacts:
    """Merge the facts of several events: the dangerous side wins (like `gui._merge` for a key sequence)."""
    first = next((f for f in items if f.isleme), items[0])
    out = dataclasses.replace(first)
    for f in items:
        if f is first:
            continue
        if f.isleme and not out.isleme:
            out = dataclasses.replace(out, isleme=True, neden=f.neden)
        out = dataclasses.replace(
            out, terminal=out.terminal or f.terminal, odeme_alani=out.odeme_alani or f.odeme_alani,
            odeme_cercevesi=out.odeme_cercevesi or f.odeme_cercevesi, bulundu=out.bulundu and f.bulundu,
            satir_tam=out.satir_tam and f.satir_tam)
        if f.gezgin_silme == "kalici" or (f.gezgin_silme and not out.gezgin_silme):
            out = dataclasses.replace(out, gezgin_silme=f.gezgin_silme, secili_ogeler=f.secili_ogeler)
        elif out.gezgin_silme and out.secili_ogeler is None and f.secili_ogeler is not None:
            out = dataclasses.replace(out, secili_ogeler=f.secili_ogeler)
    lines = [f for f in items if f.satir_durumu]
    if any(f.satir_durumu == "bilinmiyor" for f in lines) or len(lines) > 1:
        out = dataclasses.replace(out, satir_durumu="bilinmiyor", calisacak_satir=None,
                                  aday_satir=next((f.aday_satir for f in lines if f.aday_satir), None), isleme=True)
    elif lines:
        out = dataclasses.replace(out, satir_durumu=lines[0].satir_durumu, calisacak_satir=lines[0].calisacak_satir,
                                  aday_satir=lines[0].aday_satir, yazilan_satir=lines[0].yazilan_satir)
    return out


def _yazi_mi(ev: list, sadece_rakam: bool = False) -> bool:
    """Does the call type or paste? Typed text (also an unknown one that was typed text), a paste combo, and key presses
    that are typed characters (`press_keys "4 1 1 1"`: card digits as keys). `sadece_rakam`: of the key presses only
    digits count (a game's letter keys are not card data)."""
    for name, ea in ev:
        if name in ("type", "type_into_ui_element"):
            return True
        if name == "belirsiz" and isinstance(ea, dict) and ea.get("yazi"):
            return True
        if name == "press" and isinstance(ea, dict):
            for cb in gui.normalize_keys(ea.get("keys")):
                if cb in gui._YAPISTIR or gui.yazi_tusu(cb, sadece_rakam):
                    return True
    return False


def _duz_yazi(text: str) -> bool:
    """Plain typed text: every character is printable (no line break, tab, control or invisible format character)."""
    return all(ch.isprintable() for ch in text)


def _yazi_alani_hazir(rr: gui.Okuyucu) -> bool:
    """Is the keyboard focus on something that is just a text field right now? A terminal: its console text control
    AND the shell itself waiting (the last non-empty row is the prompt row: rows below it mean a program may read single keys); anything else: a readable text field that is
    not a payment field. A window that is not in front yet has an unknown focus."""
    if isinstance(rr, _PencereOkuyucu):
        return False
    try:
        from core.redline import _ODEME_ALANLARI

        oge = rr.odak()
        if oge is None:
            return False
        p = (oge.pencere if oge.pencere is not None else None) or rr.pencere_on()
        if p is None:
            return False
        if gui._terminal_mi(p):
            return rr.konsol_bekliyor(p) is True
        return oge.rol == "metin_alani" and not oge.odeme_alani and oge.alan_turu not in _ODEME_ALANLARI
    except _HATALAR:
        _swallowed()
        return False


def _yapisal_serbest(ev: list, rr: gui.Okuyucu) -> bool:
    """THE WHITELIST (default deny): True only for (a) events that send nothing that acts (`move`: mouse move, scroll,
    wait, key release) and (b) typed text that is plain (`_duz_yazi`) into a focused text field (`_yazi_alani_hazir`).
    A key press, a click, a drag, an unreadable step, or any event this function does not name is False (judged)."""
    yazilar: list = []
    for ad, ea in ev:
        if ad == "move":
            continue
        if ad == "type" and isinstance(ea, dict) and isinstance(ea.get("text"), str):
            yazilar.append(ea["text"])
            continue
        return False
    return all(_duz_yazi(t) for t in yazilar) and (not yazilar or _yazi_alani_hazir(rr))


def _olay_metinleri(ev: list) -> list:
    """The call's events in order and in full, for the judge (moves send nothing and are left out)."""
    out: list = []
    for ad, ea in ev:
        ea = ea if isinstance(ea, dict) else {}
        if ad == "type":
            out.append("yazı: " + str(ea.get("text") or ""))
        elif ad == "type_into_ui_element":
            out.append(f"yazı (alan: {str(ea.get('target_name') or '?')[:80]}): " + str(ea.get("text") or ""))
        elif ad == "tap":
            out.append(f"öğeye basma: {str(ea.get('text') or '?')[:120]}"
                       + (" (sağ)" if ea.get("right_click") else "") + (" (çift)" if ea.get("double_click") else ""))
        elif ad == "press":
            out.append("tuş: " + str(ea.get("keys") or ""))
        elif ad == "click":
            out.append(f"tıklama ({ea.get('button')}{', çift' if ea.get('double') else ''}): "
                       f"({ea.get('x')}, {ea.get('y')})")
        elif ad == "drag":
            out.append(f"sol düğme basılı tutma / sürükleme başlangıcı: ({ea.get('x')}, {ea.get('y')})")
        elif ad == "belirsiz":
            out.append("okunamayan adım: " + str(ea.get("neden") or "")
                       + (" — gönderdiği: " + str(ea["ayrinti"]) if ea.get("ayrinti") else ""))
    return out


def _yargic_olgulari(out: gui.GuiFacts, ev: list, rr: gui.Okuyucu) -> gui.GuiFacts:
    """The complete facts of a judged call (see the module doc). Each read is bounded and fails to None / "bilinmiyor"."""
    try:
        oge = rr.odak()
        p = (oge.pencere if oge is not None and oge.pencere is not None else None) or rr.pencere_on()
        degisen: dict = {"girdi_olaylari": _olay_metinleri(ev)}
        if out.oge_degeri is None and oge is not None and oge.deger is not None:
            degisen["oge_degeri"] = oge.deger
        if out.terminal and p is not None:
            raw = rr.konsol_satiri(p)
            degisen["konsol"] = ("bilinmiyor" if raw is None
                                else gui.kes(gui.strip_prompt(raw) or "(boş satır)", gui._DEGER_SINIRI))
        if out.secili_ogeler is None and gui._gezgin_mi(p):
            sel = rr.gezgin_secimi(p)
            if sel is not None:
                degisen["secili_ogeler"] = sel
        return dataclasses.replace(out, **degisen)
    except _HATALAR:
        _swallowed()
        return dataclasses.replace(out, girdi_olaylari=_olay_metinleri(ev))


def facts(tool: str, args: dict | None, r: gui.Okuyucu) -> gui.GuiFacts:
    """Structural facts of one input-hands call (see the module doc). Fail-closed when the call cannot be read."""
    a = args if isinstance(args, dict) else {}
    rr = _hedef(r, a.get("window"))
    ev, ok = _olaylar(tool, a, rr)
    return from_events(ev, ok, rr)


def from_events(ev: list, ok: bool, rr: gui.Okuyucu) -> gui.GuiFacts:
    """The facts of an ordered event list `[(name, args)]` read against `rr` (the pipeline of `facts`; `core.redline.cua`
    builds the events of a Cua Driver batch and joins here, so a batch is judged by the same readings)."""
    if not ok or not ev:
        d = gui._base(rr.pencere_on(), None)
        d.update(isleme=True, neden="girdi çağrısı okunamadı (fail-closed)")
        return gui._finish(d, rr)
    items: list = []
    seen: set = set()
    for name, ea in ev:
        key = (name, repr(sorted(ea.items())) if isinstance(ea, dict) else "")
        if key in seen:
            continue
        seen.add(key)
        if len(items) >= _OLAY_SINIRI:
            d = gui._base(rr.pencere_on(), None)
            d.update(isleme=True, neden="çok sayıda ayrı olay: hepsi okunmadı (fail-closed)")
            items.append(gui._finish(d, rr))
            break
        if name == "belirsiz":
            d = gui._base(rr.pencere_on(), None)
            d.update(isleme=True, neden=(ea or {}).get("neden") or _NEDEN_NOKTA)
            items.append(gui._finish(d, rr))
            continue
        items.append(gui.facts(name, ea, rr))
    out = _birlestir(items)
    gonderilen = sum(1 for n, _ in ev if n in ("type", "press", "belirsiz"))     # BEFORE the dedupe above
    if out.terminal and out.satir_durumu == "bilinen" and gonderilen > 1:
        # A terminal line that will run, built by more than one typed / key event: each event was read against the
        # console as it is NOW, but the line that runs is what all of them together make (a text split by a wait, letters
        # sent as key steps, a history recall, a completion). Only one event can be read against the console line.
        out = dataclasses.replace(out, satir_durumu="bilinmiyor", calisacak_satir=None, isleme=True,
                                  neden="terminalde çalışacak satırı birden çok yazı/tuş olayı oluşturuyor: satır şu an "
                                        "ekranda olan değil")
    if _yazi_mi(ev):
        out = dataclasses.replace(out, yazi=True)
    if isinstance(rr, _PencereOkuyucu) and not gui._terminal_mi(rr._p) and _yazi_mi(ev, sadece_rakam=True):
        # Typing into a window that is not in front yet: which field has the focus there is unknown (a payment form in a
        # background "pay" window). A terminal is readable (its line is read from the window itself).
        out = dataclasses.replace(out, belirsiz=True, isleme=True,
                                  neden="öndeki olmayan pencereye yazı: odaktaki alan bilinmiyor (fail-closed)")
    if any(n == "belirsiz" for n, _ in ev):
        # An unreadable step next to a readable one (a terminal line, an Explorer deletion): the readable part must not
        # speak for the whole call. `core.redline._gui` adds an opaque finding for it.
        out = dataclasses.replace(out, belirsiz=True, isleme=True)
    if out.isleme or out.belirsiz or not _yapisal_serbest(ev, rr):
        # Default-judged: not on the whitelist (or a stricter reading already said so). The stricter findings stay; the
        # judge is asked on top of them.
        out = dataclasses.replace(out, varsayilan_yargi=True)
        out = _yargic_olgulari(out, ev, rr)
        if gui.sigmiyor(dataclasses.asdict(out)):
            # The events (or the line that will run, the console line, the field value) do not fit the judge prompt whole:
            # the judge must not decide on a cut text, so it is not asked; `core.redline._gui` makes this a structural
            # finding (Eray's approval; Lucy's own initiative: `yapma`).
            out = dataclasses.replace(out, girdi_sigmadi=True)
    return out
