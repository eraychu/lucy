"""General input hands (`tools/input_hands.py`, `core/arac/girdi.py`, gate view `core/redline/girdi.py`).

Fakes only: the input backend, the clock, the foreground facts and the window fronting are swapped in, so no key or mouse
event reaches the real desktop. Checked:
- key combos map to the right key events (modifiers first, released in reverse), names resolve like the gate reads them;
- holds take the time asked (fake clock); a sequence is validated whole and bounded (duration, steps, hold, text);
- keys / buttons are released after an exception, after the turn's cancel event, after Eray touches the input devices;
- every result names the window that had the foreground (and the one after, when it changed); `window=` that cannot be
  fronted refuses and sends nothing;
- Lucy's own input is discounted (input ledger + presence) around every injected event;
- relative mouse moves add up; Turkish text is sent as Unicode units; a key left down on purpose is released on `up`;
- registry: effect class `gui` via `effects.of`, same families as `screen_click`, the executor passes the cancel event;
- gate view: the red-line GUI reader sees these calls like the primitive events they are (Shift+Delete in Explorer,
  a chord that hides a Delete, a terminal line, `window=` read from the named window).
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")

from core.redline import girdi as _gate  # noqa: E402
from perception import hand_sense as hs  # noqa: E402
from perception import screen_delta as sd  # noqa: E402
from tools import input_hands as ih  # noqa: E402

# Never read the real keyboard in tests (as `redline_input_hands_test` does): on 2026-12-08 this test failed 8 checks in
# two suite runs because Eray was holding a modifier key (push-to-talk / a game) and the gate, rightly, failed closed.
_gate._fiziksel_tutulan = lambda: frozenset()

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


class Fake:
    """Records every injected event; `fail_at` raises on the n-th event (1-based)."""

    def __init__(self, fail_at: int = 0):
        self.ev: list = []
        self.fail_at = fail_at
        self.pos = (100, 100)

    def _rec(self, item) -> None:
        self.ev.append(item)
        if self.fail_at and len(self.ev) == self.fail_at:
            raise OSError("SendInput reddedildi (sahte)")

    def key(self, vk, down, ext=False):
        self._rec(("key", vk, down))

    def unit(self, code, down):
        self._rec(("unit", code, down))

    def move_rel(self, dx, dy):
        self._rec(("rel", dx, dy))

    def move_abs(self, x, y):
        self.pos = (x, y)
        self._rec(("abs", x, y))
        return self.pos

    def button(self, name, down):
        self._rec(("btn", name, down))

    def click_at_down(self, x, y, name):
        """The atomic positioned press: ONE event (move + down together), the pointer is there afterwards."""
        self.pos = (x, y)
        self._rec(("click_at", x, y, name))

    def click_at_up(self, x, y, name):
        """The atomic positioned release: ONE event (move + up together)."""
        self.pos = (x, y)
        self._rec(("up_at", x, y, name))

    def wheel(self, notches, horizontal=False):
        self._rec(("wheel", notches, horizontal))

    def cursor(self):
        return self.pos


class Clock:
    def __init__(self):
        self.t = 100.0
        self.sleeps: list = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


class NoGuard:
    def __init__(self, ev=None, after=0, why="Eray klavyeye/fareye dokundu; ekran işini bıraktım"):
        self.ev, self.calls, self.after, self.why = ev, 0, after, why

    def check(self):
        self.calls += 1
        if self.ev is not None and self.ev.is_set():
            return "iş durduruldu"
        if self.after and self.calls > self.after:
            return self.why
        return ""


class FakeScreen:
    """Scripted frames for the screen fact: each `snap` returns the next one (the last repeats). `None` entries = capture
    failure. Never touches the real screen."""

    def __init__(self, frames=()):
        self.frames = list(frames)
        self.calls: list = []
        self.rects: list = []      # the window rectangle each snap was asked for (None = the whole monitor)

    def __call__(self, region=None, monitor=0, rect=None):
        self.calls.append((region, monitor))
        self.rects.append(rect)
        if not self.frames:
            return None
        f = self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]
        return f


def thumb(fill: int = 100, changed: int = 0, n: int = 100) -> bytes:
    """A flat grey thumbnail of `n` pixels with `changed` of them far off the base (a visible change)."""
    return bytes([fill] * (n - changed) + [(fill + 90) % 256] * changed)


class Env:
    """Swap the module's seams for fakes; restore on exit. The screen fact is OFF unless `screen=` (a FakeScreen) is given:
    no capture, no delay."""

    def __init__(self, fake=None, guard_after=0, fg="«Not Defteri» (notepad.exe, 0x1A2B, monitör 0)", live=False,
                 sense=True, screen=None):
        self.fake = fake or Fake()
        self.screen = screen or FakeScreen()
        self.clock = Clock()
        self.live = live
        # the hand sense: a real `HandSense` on the fake clock, attached without the OS thread (sense=False: unavailable)
        self.sense = hs.HandSense(clock=self.clock.now) if sense else None
        if self.sense is not None:
            self.sense._attach_for_tests()
        self.spans = {"ledger": 0, "presence": 0}
        self.guard_after = guard_after
        self.fg = [(0x1A2B, fg)]
        self.at_win = (0, "")      # the window under a positioned click; (0, "") = unreadable -> foreground wording
        self.his_active = False    # Eray's own hands on the keyboard / mouse just before the call
        self.refronts: list = []   # handles the call handed the foreground back to
        self.refront_ok = True
        self.win_rect = None       # the named target window's rectangle (None = unreadable -> the whole monitor)
        self.protected = ""        # the anti-cheat sense (never read the real machine here): the running protected game

    def __enter__(self):
        import contextlib

        outer = self

        @contextlib.contextmanager
        def ledger():
            outer.spans["ledger"] += 1
            yield

        @contextlib.contextmanager
        def presence():
            outer.spans["presence"] += 1
            yield

        self.old = (ih.BACKEND, ih._now, ih._sleep, ih._ledger_span, ih._presence_span, ih.make_guard, ih._fg,
                    ih._kill_reason, ih._sense, ih._live_turn)
        self.old_at = (ih._at_win, ih._eray_active, ih._refront)
        ih._at_win = lambda at: outer.at_win
        self.old_wr = ih._win_rect
        ih._win_rect = lambda hwnd: outer.win_rect
        ih._eray_active = lambda: outer.his_active
        ih._refront = lambda h: outer.refronts.append(h) or outer.refront_ok
        ih._sense = lambda: outer.sense
        ih._live_turn = lambda: outer.live
        self.old_ac = ih._protected_game
        ih._protected_game = lambda fresh=False: outer.protected
        ih.BACKEND, ih._now, ih._sleep = self.fake, self.clock.now, self.clock.sleep
        ih._ledger_span, ih._presence_span = ledger, presence
        ih.make_guard = lambda ev: NoGuard(ev, outer.guard_after)
        ih._fg = lambda: outer.fg[-1]
        ih._kill_reason = lambda: ""
        self.old_snap = sd._snap
        sd._snap = self.screen
        return self

    def __exit__(self, *exc):
        sd._snap = self.old_snap
        ih._win_rect = self.old_wr
        (ih.BACKEND, ih._now, ih._sleep, ih._ledger_span, ih._presence_span, ih.make_guard, ih._fg,
         ih._kill_reason, ih._sense, ih._live_turn) = self.old
        ih._at_win, ih._eray_active, ih._refront = self.old_at
        ih._protected_game = self.old_ac
        ih.release_all_held()
        return False


def keys_of(ev) -> list:
    return [(e[1], e[2]) for e in ev if e[0] == "key"]


VK = {"ctrl": 0xA2, "shift": 0xA0, "alt": 0xA4, "win": 0x5B, "s": ord("S"), "w": ord("W"), "a": ord("A"),
      "c": ord("C"), "tab": 0x09, "enter": 0x0D, "f11": 0x7A}


# ----------------------------------------------------------------------------- keys
def test_parse_and_combo_events() -> None:
    combos, err = ih.parse_combos("ctrl+shift+s")
    check("a combo parses with modifiers first", not err and [k.name for k in combos[0].keys] == ["ctrl", "shift", "s"],
          f"{combos} {err}")
    combos, err = ih.parse_combos("s+ctrl")
    check("modifier order is normalised", [k.name for k in combos[0].keys] == ["ctrl", "s"], f"{combos}")
    combos, err = ih.parse_combos("ctrl+a ctrl+c")
    check("a space-separated sequence is several combos", len(combos) == 2 and combos[1].label == "ctrl+c", f"{combos}")
    for name in ("Esc", "F11", "Return", "Del", "numpad5", "pgdn", "super", "lwin", "minus", "?"):
        k = ih.resolve_key(name)
        check(f"key name «{name}»", (k is not None) == (name != "?"), f"{k}")
    check("an F-key resolves to its virtual key", ih.resolve_key("f11").vk == 0x7A)
    check("an unknown name is refused with the name", ih.parse_combos("ctrl+blorp")[1].startswith("tanınmayan tuş adı"))
    check("l/r modifier names are not accepted (the gate reads plain ctrl/shift/alt/win)",
          ih.resolve_key("lshift") is None and ih.resolve_key("rctrl") is None)

    with Env() as env:
        out = ih.press_keys("ctrl+s")
        check("ctrl+s: down ctrl, down s, up s, up ctrl",
              keys_of(env.fake.ev) == [(VK["ctrl"], True), (VK["s"], True), (VK["s"], False), (VK["ctrl"], False)],
              f"{env.fake.ev}")
        check("the result says it was SENT, not that it worked", out.startswith("GİRDİ GÖNDERİLDİ") and out.endswith(ih.UNSEEN_LINE), out)
        check("the result gives facts, never an order to look (ADR-073)", "doğrula" not in out and "bakarak" not in out, out)
    with Env() as env:
        ih.press_keys("alt+tab f11")
        check("a sequence presses each combo in order",
              keys_of(env.fake.ev) == [(VK["alt"], True), (VK["tab"], True), (VK["tab"], False), (VK["alt"], False),
                                       (VK["f11"], True), (VK["f11"], False)], f"{env.fake.ev}")
    with Env() as env:
        ih.press_keys("win+d")
        check("Win+D", keys_of(env.fake.ev)[0] == (VK["win"], True) and keys_of(env.fake.ev)[1] == (ord("D"), True))


def test_hold_and_down_up() -> None:
    with Env() as env:
        ih.press_keys("w", hold_sec=3)
        ev = keys_of(env.fake.ev)
        check("hold: down then up", ev == [(VK["w"], True), (VK["w"], False)], f"{ev}")
        check("hold lasts the time asked (fake clock)", abs(env.clock.t - 100.0 - 3.0) < 0.1, f"{env.clock.t}")
    with Env() as env:
        out = ih.press_keys("w", hold_sec=ih.MAX_HOLD_SEC + 1)
        check("hold above the bound is refused with the bound and nothing is sent",
              out.startswith("YAPILMADI") and "sınır dışı" in out and env.fake.ev == [], out)
    with Env() as env:
        out = ih.press_keys("w", action="down")
        check("down leaves the key down on purpose, says so, names the watchdog",
              keys_of(env.fake.ev) == [(VK["w"], True)] and "basılı bırakıldı" in out and "kendiliğinden" in out, out)
        out = ih.press_keys("w", action="up")
        check("up releases it", keys_of(env.fake.ev)[-1] == (VK["w"], False), f"{env.fake.ev}")
        check("nothing stays registered after up", ih.release_all_held() == [])
    with Env() as env:
        ih.press_keys("w a", action="down")
        rel = ih.release_all_held()
        check("release_all_held lets go of everything left down", set(rel) == {"w", "a"}
              and (VK["w"], False) in keys_of(env.fake.ev) and (VK["a"], False) in keys_of(env.fake.ev), f"{rel} {env.fake.ev}")


def test_release_on_exception_and_cancel() -> None:
    with Env(Fake(fail_at=2)) as env:   # event 1 = ctrl down, event 2 = s down raises
        out = ih.press_keys("ctrl+s")
        ev = keys_of(env.fake.ev)
        check("an exception mid-combo still releases the modifier", (VK["ctrl"], False) in ev, f"{ev}")
        check("…and the result says it failed", out.startswith("HATA") and "ctrl" in out, out)
    with Env() as env:
        cancel = threading.Event()
        orig = env.clock.sleep

        def sleep_then_cancel(s):
            orig(s)
            if env.clock.t > 101.0:
                cancel.set()

        ih._sleep = sleep_then_cancel
        out = ih.press_keys("w", hold_sec=10, cancel_event=cancel)
        ev = keys_of(env.fake.ev)
        check("cancel during a hold stops it early and releases the key",
              ev == [(VK["w"], True), (VK["w"], False)] and env.clock.t < 110.0, f"{ev} {env.clock.t}")
        check("the result says it was stopped, and the interrupted hold is in what was done",
              out.startswith("DURDURULDU") and "w (" in out and "yarıda kaldı" in out, out)
    with Env(guard_after=3) as env:
        out = ih.press_keys("w", hold_sec=10)
        check("Eray touching the keyboard / mouse stops the hold and releases", out.startswith("DURDURULDU")
              and "Eray" in out and keys_of(env.fake.ev)[-1] == (VK["w"], False), out)
    with Env() as env:
        cancel = threading.Event()

        def sleep_cancel(s):
            env.clock.t += s
            cancel.set()

        ih._sleep = sleep_cancel
        out = ih.input_sequence([{"down": "w"}, {"wait": 5}, {"key": "e"}], cancel_event=cancel)
        ev = keys_of(env.fake.ev)
        check("cancel between steps of a sequence: the step after is not done, the held key is released",
              (VK["w"], True) in ev and (VK["w"], False) in ev and (ord("E"), True) not in ev and out.startswith("DURDURULDU"),
              f"{ev} {out}")
        check("…and the result says what was released", "bırakıldı" in out and "w" in out, out)


# ----------------------------------------------------------------------------- sequence
def test_sequence_bounds_and_run() -> None:
    steps = [{"hold": "w", "sec": 3}, {"move": [200, -40], "sec": 0.4}, {"click": "left"}, {"key": "e"}, {"wait": 0.5}]
    with Env() as env:
        out = ih.input_sequence(steps)
        rel = [e for e in env.fake.ev if e[0] == "rel"]
        check("relative moves add up to the requested total", (sum(e[1] for e in rel), sum(e[2] for e in rel)) == (200, -40),
              f"{rel}")
        check("the move is spread over several raw events (camera look)", len(rel) > 5, f"{len(rel)}")
        check("the click is a left down + up", ("btn", "left", True) in env.fake.ev and ("btn", "left", False) in env.fake.ev)
        check("a sequence takes about its planned time", 3.5 < env.clock.t - 100.0 < 6.0, f"{env.clock.t}")
        check("every step is in the result", out.count(";") >= 4 and "fare göreli (+200,-40)" in out, out)
    with Env() as env:
        out = ih.input_sequence([{"hold": "w", "sec": 15}, {"hold": "d", "sec": 15}, {"wait": 5}])
        check("a sequence over the total bound is refused whole, nothing sent",
              out.startswith("YAPILMADI") and "30" in out and env.fake.ev == [], out)
    with Env() as env:
        out = ih.input_sequence([{"key": "a"}] * (ih.MAX_STEPS + 1))
        check("too many steps is refused with the bound", out.startswith("YAPILMADI") and str(ih.MAX_STEPS) in out
              and env.fake.ev == [], out)
    with Env() as env:
        out = ih.input_sequence([{"key": "a"}, {"hold": "blorp", "sec": 1}])
        check("a bad key name anywhere refuses the whole call before step 1 runs",
              out.startswith("YAPILMADI") and "adım 2" in out and env.fake.ev == [], out)
        out = ih.input_sequence([{"key": "a", "wait": 1}])
        check("a step with two actions is refused", out.startswith("YAPILMADI") and "bir eylem" in out)
        out = ih.input_sequence([{"hold": "w"}])
        check("a hold without sec is refused", out.startswith("YAPILMADI") and "sec" in out)
        out = ih.input_sequence([{"move": [10]}])
        check("a malformed pair is refused", out.startswith("YAPILMADI"))
    with Env() as env:
        out = ih.input_sequence([{"down": "w"}, {"key": "e"}])
        ev = keys_of(env.fake.ev)
        check("a key still down at the end of a sequence is released and reported",
              ev[0] == (VK["w"], True) and ev[-1] == (VK["w"], False) and "basılı kalanlar bırakıldı: w" in out, f"{ev} {out}")
        check("…and nothing is left registered", ih.release_all_held() == [])
    with Env() as env:
        ih.input_sequence([{"mouse_down": "left"}, {"to": [300, 200]}, {"mouse_up": "left"}])
        check("a drag: down, absolute move, up", env.fake.ev == [("btn", "left", True), ("abs", 300, 200), ("btn", "left", False)],
              f"{env.fake.ev}")
    with Env(Fake(fail_at=3)) as env:
        out = ih.input_sequence([{"mouse_down": "left"}, {"wait": 0.1}, {"key": "x"}])
        check("a mouse button held when an exception hits is released",
              ("btn", "left", False) in env.fake.ev and out.startswith("HATA"), f"{env.fake.ev} {out}")


# ----------------------------------------------------------------------------- foreground fact, window=
def test_foreground_fact_and_window() -> None:
    with Env() as env:
        env.fg = [(0x1A2B, "«Belge — Not Defteri» (notepad.exe, 0x1A2B, monitör 0)")]
        ih._sleep = lambda s: (setattr(env.clock, "t", env.clock.t + s), env.fg.append((0x1A2B, "«*Belge — Not Defteri» (notepad.exe, 0x1A2B, monitör 0)")))
        out = ih.press_keys("a")
        check("a title that changes while typing (`*`) is the same window: no warning", "DİKKAT" not in out, out)
    with Env() as env:
        out = ih.press_keys("ctrl+s")
        check("the result names the foreground window the input went to", "girdi şu pencereye gitti: «Not Defteri»" in out
              and "notepad.exe" in out, out)
        check("no change -> no warning", "DİKKAT" not in out, out)
    with Env() as env:
        seq = [(0x1A2B, "«Not Defteri» (notepad.exe, 0x1A2B, monitör 0)"), (0x77, "«Oyun» (game.exe, 0x77, monitör 1)")]
        env.fg = [seq[0]]

        def sleep_switch(s):
            env.clock.t += s
            env.fg.append(seq[1])

        ih._sleep = sleep_switch
        out = ih.press_keys("alt+tab")
        check("a foreground change during the call is reported as a fact", "DİKKAT: çağrı bitince önde: «Oyun»" in out, out)
    real_front = ih._front
    with Env() as env:
        ih._front = lambda spec: "hedef pencere öne alınamadı (Windows odağı vermedi; önde hâlâ «X»)"
        out = ih.press_keys("ctrl+s", window="Not Defteri")
        check("window= that cannot be fronted refuses with the fact and sends nothing",
              out.startswith("YAPILMADI") and "öne alınamadı" in out and env.fake.ev == [], out)
        out = ih.type_text("merhaba", window="Not Defteri")
        check("same for typing", out.startswith("YAPILMADI") and env.fake.ev == [], out)
        out = ih.mouse("move", dx=5, dy=5, window="Not Defteri")
        check("same for the mouse", out.startswith("YAPILMADI") and env.fake.ev == [], out)
        ih._front = real_front
    with Env() as env:
        called = []
        ih._front = lambda spec: called.append(spec) or ""
        ih.press_keys("ctrl+s", window="Not Defteri")
        check("window= is fronted first, then the keys go", called == ["Not Defteri"] and len(env.fake.ev) == 4, f"{called}")
        ih._front = real_front


# ----------------------------------------------------------------------------- presence discount
def test_own_input_discount() -> None:
    with Env() as env:
        ih.press_keys("ctrl+s")
        check("every injected event is inside a ledger span and a presence span",
              env.spans["ledger"] >= 4 and env.spans["presence"] >= 4, f"{env.spans}")
    with Env() as env:
        ih.type_text("ab")
        check("typing is discounted too", env.spans["ledger"] >= 1 and env.spans["presence"] >= 1, f"{env.spans}")
    with Env() as env:
        ih.mouse("scroll", amount=2)
        check("mouse is discounted too", env.spans["ledger"] >= 1 and env.spans["presence"] >= 1, f"{env.spans}")
    # the real spans exist and are usable (a failing span must not block the input)
    import contextlib

    with Env() as env:
        def broken():
            raise ImportError("no presence")

        ih._presence_span = broken
        ih.press_keys("a")
        check("an unavailable presence span does not block the input", keys_of(env.fake.ev) == [(ord("A"), True), (ord("A"), False)])
    with contextlib.ExitStack():
        from core import presence

        check("presence.own_input exists (the span the hands use)", hasattr(presence, "own_input"))


# ----------------------------------------------------------------------------- text, mouse
def test_text_and_mouse() -> None:
    with Env() as env:
        out = ih.type_text("Çağrı ışığı\nİ")
        units = [e[1] for e in env.fake.ev if e[0] == "unit" and e[2]]
        check("Turkish characters go as Unicode units", units[:5] == [ord(c) for c in "Çağrı"], f"{units}")
        check("every unit is down + up", len([e for e in env.fake.ev if e[0] == "unit"]) == 2 * len(units))
        check("a line break is an Enter key", (VK["enter"], True) in keys_of(env.fake.ev), f"{keys_of(env.fake.ev)}")
        check("the dotted capital İ is sent", ord("İ") in units, f"{units}")
        check("typed text is reported by length, not echoed", "13 karakter" in out and "Çağrı" not in out, out)
    with Env() as env:
        ih.type_text("😀")
        units = [e[1] for e in env.fake.ev if e[0] == "unit" and e[2]]
        check("a character outside the BMP is a surrogate pair", units == [0xD83D, 0xDE00], f"{[hex(u) for u in units]}")
    with Env() as env:
        out = ih.type_text("x" * (ih.MAX_TEXT_CHARS + 1))
        check("text over the bound is refused with the bound", out.startswith("YAPILMADI") and str(ih.MAX_TEXT_CHARS) in out
              and env.fake.ev == [], out)
        out = ih.type_text("")
        check("empty text is refused", out.startswith("YAPILMADI"))
    with Env() as env:
        ih.type_text("a", press_enter=True)
        check("press_enter ends with Enter", keys_of(env.fake.ev)[-2:] == [(VK["enter"], True), (VK["enter"], False)])
    with Env() as env:
        ih.mouse("move", dx=120, dy=-30)
        check("relative move is a raw relative event", env.fake.ev == [("rel", 120, -30)], f"{env.fake.ev}")
        out = ih.mouse("move", x=640, y=360)
        check("absolute move", env.fake.ev[-1] == ("abs", 640, 360), f"{env.fake.ev}")
        env.fake.ev.clear()
        out = ih.mouse("click", x=10, y=20, button="right")
        check("click: ONE batch (move + down) there, the release as a batch on the same point, then the pointer goes back",
              env.fake.ev == [("click_at", 10, 20, "right"), ("up_at", 10, 20, "right"), ("abs", 640, 360)], f"{env.fake.ev}")
        check("the pointer going back is a fact in the result", "imleç eski yerine döndü (640,360)" in out, out)
        check("the pointer waits a moment on the point before it goes back", ih.RETURN_DWELL_SEC in env.clock.sleeps,
              f"{env.clock.sleeps}")
        env.fake.ev.clear()
        out = ih.mouse("click", x=10, y=20, stay=True)
        check("stay: the pointer is left on the clicked point",
              env.fake.ev == [("click_at", 10, 20, "left"), ("up_at", 10, 20, "left")] and "imleç şimdi (10,20)" in out,
              f"{env.fake.ev} {out}")
        env.fake.ev.clear()
        out = ih.mouse("click")
        check("a click where the pointer already is: nothing to go back to",
              env.fake.ev == [("btn", "left", True), ("btn", "left", False)] and "döndü" not in out, f"{env.fake.ev} {out}")
        env.fake.ev.clear()
        ih.mouse("double", button="left")
        check("double click: two clicks", env.fake.ev.count(("btn", "left", True)) == 2 and env.fake.ev.count(("btn", "left", False)) == 2,
              f"{env.fake.ev}")
        env.fake.ev.clear()
        ih.mouse("scroll", amount=-3)
        check("scroll down is negative notches", env.fake.ev == [("wheel", -3, False)], f"{env.fake.ev}")
        out = ih.mouse("move")
        check("move without a target is refused", out.startswith("YAPILMADI"))
        out = ih.mouse("scroll")
        check("scroll without amount is refused", out.startswith("YAPILMADI"))
        out = ih.mouse("move", dx=ih.MAX_REL_MOVE + 1, dy=0)
        check("a huge relative move is refused", out.startswith("YAPILMADI"))
        out = ih.mouse("move", x="abc", y=1)
        check("a non-number is refused, not raised", out.startswith("YAPILMADI"), out)
        env.fake.ev.clear()
        ih.mouse("down", button="left")
        check("button down is left down on purpose", env.fake.ev[0] == ("btn", "left", True) and len(env.fake.ev) >= 1)
        ih.mouse("up", button="left")
        check("button up releases", ("btn", "left", False) in env.fake.ev)
        check("…and nothing stays registered", ih.release_all_held() == [])


def test_hands_of_eray() -> None:
    """7a: the live turn is not stopped by his hands (the result reports them); a mission is stopped by DELIBERATE input
    only; drift stops nothing; sense unavailable -> the old guard and a plain statement."""
    from core.task_engine import resources as R

    def feed_at(env, t_from, kind, travel=0):
        orig, fired = env.clock.sleep, [False]

        def sleep_feed(s):
            orig(s)
            if env.clock.t > t_from and not fired[0]:
                fired[0] = True
                env.sense._feed(kind, travel, env.clock.t)

        ih._sleep = sleep_feed

    def real_guard(env):
        # the real InputGuard on the fake sense; the OS tick says "Eray touched" all the time (the hair trigger)
        led = R.InputLedger(input_age=lambda: 0.0, clock=env.clock.now)
        ih.make_guard = lambda ev: R.InputGuard(led, cancel_event=ev, foreground=lambda: 0, sense=env.sense)

    # live turn: a deliberate key press does not stop the call and is reported as a kind
    with Env(live=True) as env:
        real_guard(env)
        feed_at(env, 101.0, "key")
        out = ih.press_keys("w", hold_sec=3)
        check("live turn: a key press by Eray does not stop the call",
              out.startswith("GİRDİ GÖNDERİLDİ") and keys_of(env.fake.ev) == [(VK["w"], True), (VK["w"], False)], out)
        check("live turn: the result says what his hands did (kind only)", "Bu sırada Eray'ın eli: tuşa bastı." in out, out)
    with Env(live=True) as env:
        real_guard(env)
        feed_at(env, 101.0, "move", 400)
        out = ih.press_keys("w", hold_sec=3)
        check("live turn: a fast mouse move does not stop it either and is reported",
              out.startswith("GİRDİ GÖNDERİLDİ") and "fareyi oynattı" in out, out)
    with Env(live=True) as env:
        real_guard(env)
        feed_at(env, 101.0, "move", 6)
        out = ih.press_keys("w", hold_sec=3)
        check("live turn: drift is reported as not a touch", out.startswith("GİRDİ GÖNDERİLDİ")
              and "dokunuş sayılmaz" in out, out)
    with Env(live=True) as env:
        real_guard(env)
        out = ih.press_keys("w", hold_sec=1)
        check("live turn: nothing happened -> no fact line", "Bu sırada" not in out and "sensör" not in out, out)
    # live turn: cancel and the kill switch still stop every call
    with Env(live=True) as env:
        real_guard(env)
        cancel = threading.Event()
        orig = env.clock.sleep

        def sleep_then_cancel(s):
            orig(s)
            if env.clock.t > 101.0:
                cancel.set()

        ih._sleep = sleep_then_cancel
        out = ih.press_keys("w", hold_sec=3, cancel_event=cancel)
        check("live turn: the cancel event still stops the call", out.startswith("DURDURULDU") and "iş durduruldu" in out, out)
        check("live turn: the key is released after a cancel", keys_of(env.fake.ev)[-1] == (VK["w"], False))
    with Env(live=True) as env:
        real_guard(env)
        ih._kill_reason = lambda: "acil durdurma basıldı"
        out = ih.press_keys("w", hold_sec=1)
        check("live turn: the kill switch still stops the call", out.startswith("DURDURULDU") and "acil durdurma" in out, out)

    # background mission: deliberate input stops it between events, with today's text; drift does not
    for kind, travel in (("key", 0), ("button", 0), ("wheel", 0), ("move", 400)):
        with Env(live=False) as env:
            real_guard(env)
            feed_at(env, 101.0, kind, travel)
            out = ih.press_keys("w", hold_sec=3)
            check(f"mission: deliberate input ({kind}) stops the call with today's text",
                  out.startswith("DURDURULDU: Eray klavyeye/fareye dokundu; ekran işini bıraktım")
                  and keys_of(env.fake.ev)[-1] == (VK["w"], False), out)
    with Env(live=False) as env:
        real_guard(env)
        feed_at(env, 101.0, "move", 6)
        out = ih.press_keys("w", hold_sec=3)
        check("mission: mouse drift does not stop the call", out.startswith("GİRDİ GÖNDERİLDİ")
              and "dokunuş sayılmaz" in out, out)
    with Env(live=False) as env:
        real_guard(env)
        orig = env.clock.sleep

        last = [env.clock.t]

        def drift_every_tick(s):
            orig(s)
            if env.clock.t - last[0] >= hs.BUCKET_SEC:      # 30 counts per 0.25 s bucket: wobble, never a touch
                last[0] = env.clock.t
                env.sense._feed("move", 30, env.clock.t)

        ih._sleep = drift_every_tick
        out = ih.press_keys("w", hold_sec=5)
        check("mission: a long wobble below the floor never adds up to a stop", out.startswith("GİRDİ GÖNDERİLDİ"), out)

    # sense unavailable: the old guard (fake: stops after N checks) decides, and the result says so
    for live in (True, False):
        with Env(live=live, sense=False, guard_after=3) as env:
            out = ih.press_keys("w", hold_sec=3)
            check(f"sense unavailable ({'live turn' if live else 'mission'}): the old guard still stops the call",
                  out.startswith("DURDURULDU: Eray klavyeye/fareye dokundu"), out)
            check("and the result says the hand sense was not there", "El sensörü" in out, out)
    with Env(live=False, sense=False) as env:
        out = ih.press_keys("w", hold_sec=1)
        check("sense unavailable, nothing touched: the call runs and says so", out.startswith("GİRDİ GÖNDERİLDİ")
              and "El sensörü" in out, out)

    # how the live turn is read: the turn lane's thread state (the same fact the executor reads for the P0 HAND hold)
    from core.turn import lane

    real_live = ih._live_turn
    check("outside a turn the real reader says not live", real_live() is False)
    lane._TURN.state = {"owner": 0, "job_tid": "", "tids": []}
    try:
        check("inside a user turn the real reader says live", real_live() is True)
        seen = []
        t = threading.Thread(target=lambda: seen.append(real_live()))
        t.start()
        t.join()
        check("another thread (a mission's) is not the live turn", seen == [False], str(seen))
    finally:
        lane._TURN.state = None


# ----------------------------------------------------------------------------- registry
def test_registry() -> None:
    from core.arac import kayit
    from core.redline import effects

    names = ("press_keys", "type_text", "mouse", "input_sequence")
    for n in names:
        check(f"{n}: effect class gui via effects.of", effects.of(n, {}) == "gui", f"{effects.of(n, {})}")
        a = kayit.get(n)
        check(f"{n}: declared and valid", a is not None)
    sc = kayit.get("screen_click")
    check("same capability families as screen_click", all(kayit.get(n).aileler == sc.aileler for n in names), f"{sc.aileler}")
    check("no new core tool (cekirdek) is added", not any(kayit.get(n).cekirdek for n in names))
    sent: dict = {}
    orig = ih.press_keys

    def spy(**kw):
        sent.update(kw)
        return "ok"

    ih.press_keys = spy
    try:
        class B:
            cancel_event = threading.Event()

        out = kayit.get("press_keys").yurut({"keys": "a", "_gerekce": "x", "stray": 1}, B())
        check("the executor passes the cancel event and drops undeclared arguments",
              sent.get("cancel_event") is B.cancel_event and sent.get("keys") == "a" and "_gerekce" not in sent
              and "stray" not in sent and out == "ok", f"{sent}")
    finally:
        ih.press_keys = orig
    seq_sent: dict = {}
    orig_seq = ih.input_sequence
    ih.input_sequence = lambda **kw: seq_sent.update(kw) or "ok"
    try:
        kayit.get("input_sequence").yurut({"steps": [{"key": "a"}], "dur": {"degismezse": True}, "stray": 1}, B)
        check("input_sequence: her `dur` reaches the hand, undeclared arguments still do not",
              seq_sent.get("dur") == {"degismezse": True} and "stray" not in seq_sent, f"{seq_sent}")
    finally:
        ih.input_sequence = orig_seq
    props = kayit.get("input_sequence").sema["properties"]
    check("input_sequence: `dur` is optional and described as a fact (no advice)",
          "dur" in props and "dur" not in kayit.get("input_sequence").sema["required"]
          and not any(w in props["dur"]["description"].casefold() for w in ("önerilir", "kullan", "mutlaka", "gerekir")),
          f"{props.get('dur')}")
    for n in names:
        check(f"{n}: description is short", len(kayit.get(n).tarif) < 700, f"{len(kayit.get(n).tarif)}")


# ----------------------------------------------------------------------------- gate view
def test_gate_view() -> None:
    from core.redline import girdi as g
    from core.redline import gui

    def fake(**kw):
        class Sahte(gui.Okuyucu):
            def pencere_on(self):
                return kw.get("on")

            def oge_noktada(self, x, y):
                self.q = (x, y)
                return kw.get("nokta")

            def odak(self):
                return kw.get("odak")

            def gezgin_secimi(self, p):
                return kw.get("secim")

            def konsol_satiri(self, p):
                return kw.get("satir")

        return Sahte()

    expl = gui.Pencere(surec="explorer.exe", sinif="CabinetWClass", baslik="Belgeler", hwnd=5)
    term = gui.Pencere(surec="windowsterminal.exe", sinif="CASCADIA_HOSTING_WINDOW_CLASS", baslik="PowerShell", hwnd=6)
    note = gui.Pencere(surec="notepad.exe", sinif="Notepad", baslik="x - Not Defteri", hwnd=7)
    liste = gui.Oge(rol="liste_ogesi", ad="a.txt", pencere=expl)
    alan = gui.Oge(rol="metin_alani", ad="metin", pencere=note)

    f = g.facts("press_keys", {"keys": "shift+delete"}, fake(on=expl, odak=liste, secim=["C:/x/a.txt"]))
    check("gate: shift+delete in Explorer through press_keys = permanent delete fact",
          f.isleme and f.gezgin_silme == "kalici" and f.secili_ogeler == ["C:/x/a.txt"], f"{f}")
    f = g.facts("press_keys", {"keys": "delete+a"}, fake(on=expl, odak=liste, secim=["C:/x/a.txt"]))
    check("gate: a chord that hides a Delete is read as Delete (not dropped by the plain splitter)",
          f.isleme and f.gezgin_silme == "cop", f"{f}")
    f = g.facts("press_keys", {"keys": ["shift+delete"]}, fake(on=expl, odak=liste, secim=["C:/x/a.txt"]))
    check("gate: keys given as a list are read too", f.gezgin_silme == "kalici", f"{f}")
    f = g.facts("press_keys", {"keys": "ctrl+s"}, fake(on=note, odak=alan))
    check("gate: ctrl+s in a text field is not an işleme", not f.isleme, f"{f}")
    f = g.facts("press_keys", {"keys": "shift+delete", "action": "up"}, fake(on=expl, odak=liste, secim=["x"]))
    check("gate: releasing a key is free", not f.isleme and f.gezgin_silme is None, f"{f}")
    f = g.facts("type_text", {"text": "dir\n"}, fake(on=term, satir="PS C:\\> "))
    check("gate: typing a line into a terminal is the terminal line", f.terminal and f.satir_durumu == "bilinen"
          and f.calisacak_satir == "dir", f"{f}")
    f = g.facts("type_text", {"text": "dir", "press_enter": True}, fake(on=term, satir="PS C:\\> "))
    check("gate: press_enter counts as the line break", f.satir_durumu == "bilinen" and f.calisacak_satir == "dir", f"{f}")
    f = g.facts("type_text", {"text": "merhaba"}, fake(on=note, odak=alan))
    check("gate: plain text in a text field is not an işleme", not f.isleme, f"{f}")
    f = g.facts("mouse", {"action": "move", "dx": 10, "dy": 0}, fake(on=note))
    check("gate: a raw mouse move is free", not f.isleme, f"{f}")
    f = g.facts("mouse", {"action": "scroll", "amount": 3}, fake(on=note))
    check("gate: scrolling is free", not f.isleme, f"{f}")
    btn = gui.Oge(rol="dugme", ad="Sil", pencere=note)
    f = g.facts("mouse", {"action": "click", "x": 50, "y": 60}, fake(on=note, nokta=btn))
    check("gate: clicking a button is an işleme", f.isleme, f"{f}")
    f = g.facts("mouse", {"action": "click", "x": 50, "y": 60, "button": "right"}, fake(on=note, nokta=btn))
    check("gate: a right click only opens a context menu", not f.isleme, f"{f}")
    f = g.facts("mouse", {"action": "down", "x": 50, "y": 60}, fake(on=expl, nokta=liste))
    check("gate: pressing the left button on a file item can start a drag-and-drop (işleme)", f.isleme, f"{f}")
    f = g.facts("mouse", {"action": "up"}, fake(on=expl))
    check("gate: a button release is free", not f.isleme, f"{f}")
    f = g.facts("input_sequence", {"steps": [{"hold": "w", "sec": 3}, {"move": [200, 0], "sec": 0.4}]},
                fake(on=note, odak=alan))
    check("gate: holding a letter and looking around is free", not f.isleme, f"{f}")
    f = g.facts("input_sequence", {"steps": [{"move": [200, 0]}, {"click": "left"}]}, fake(on=note, odak=alan))
    check("gate: a click after a raw move has an unknown point -> işleme (fail-closed)", f.isleme and "bilinmiyor" in f.neden,
          f"{f}")
    f = g.facts("input_sequence", {"steps": [{"to": [50, 60]}, {"click": "left"}]}, fake(on=note, nokta=btn))
    check("gate: a click after an absolute move is read at that point", f.isleme and f.oge_rolu == "dugme", f"{f}")
    f = g.facts("input_sequence", {"steps": [{"key": "delete"}, {"key": "a"}]}, fake(on=expl, odak=liste, secim=["C:/x/a.txt"]))
    check("gate: a Delete inside a sequence is seen", f.gezgin_silme == "cop", f"{f}")
    f = g.facts("input_sequence", {"steps": [{"text": "rm x"}, {"key": "enter"}]}, fake(on=term, satir="PS C:\\> "))
    check("gate: text and Enter in one call in a terminal: the line is unknown (opaque), not a stale known line",
          f.terminal and f.satir_durumu == "bilinmiyor", f"{f}")
    f = g.facts("input_sequence", {"steps": "not a list"}, fake(on=note))
    check("gate: an unreadable sequence is fail-closed", f.isleme, f"{f}")
    f = g.facts("input_sequence", {"steps": [{"key": "a"}] * 3 + [{"click": "left", "at": [i, i]} for i in range(40)]},
                fake(on=note, nokta=gui.Oge(rol="metin_alani", pencere=note)))
    check("gate: a very long sequence is capped and fail-closed", f.isleme, f"{f}")

    # window= is read from the named window, not the one in front
    import tools.hands as hands

    class W:
        hwnd, proc, title, pid, rect, monitor = 5, "explorer.exe", "Belgeler", 1, (0, 0, 1, 1), 0
        ambiguous = False

    class Res:
        win = W()
        ambiguous = False

    class FB:
        @staticmethod
        def foreground():
            return 99

        @staticmethod
        def root_of(h):
            return h

    import types

    old = (hands.resolve_window, hands.BACKEND, hands.facts_of)
    hands.resolve_window = lambda spec, pid=None: Res()
    hands.BACKEND = FB()
    hands.facts_of = lambda win, probe=False: types.SimpleNamespace(cls="CabinetWClass")
    try:
        f = g.facts("press_keys", {"keys": "shift+delete", "window": "Belgeler"},
                    fake(on=note, odak=alan, secim=["C:/x/a.txt"]))
        check("gate: window= is read as that window (Explorer), not the text editor in front",
              f.pencere_sureci == "explorer.exe" and f.isleme and f.gezgin_silme == "kalici", f"{f}")
        check("gate: …and the focus inside it is unknown, so the selection is whatever Explorer reports",
              f.secili_ogeler == ["C:/x/a.txt"], f"{f}")
    finally:
        hands.resolve_window, hands.BACKEND, hands.facts_of = old

    # through the whole gate (no judge). Round 3 = DEFAULT-JUDGED: only mouse move / scroll / wait / key release and plain
    # typed text into a text field are structurally free; any key press (a shortcut, a held game key) goes to the judge
    # (`gui_varsayilan`, asked here because there is no judge).
    from core.redline import red_line
    from core.redline import gui as gui_mod

    gui_mod.set_reader(fake(on=note, odak=alan))
    try:
        for tool, args in (("type_text", {"text": "merhaba"}), ("mouse", {"action": "move", "dx": 4, "dy": 4})):
            k = red_line(tool, args, {"kaynak": "eray"}, {"yargic": None})
            check(f"red_line: {tool} (plain) is serbest, no approval asked", k.eylem == "serbest", f"{k.eylem} {k.kanit}")
        for tool, args in (("press_keys", {"keys": "ctrl+s"}), ("input_sequence", {"steps": [{"hold": "w", "sec": 1}]})):
            k = red_line(tool, args, {"kaynak": "eray"}, {"yargic": None})
            check(f"red_line: {tool} (a key press) is judged (default-judged)", k.eylem != "serbest" and "gui_varsayilan" in k.kanit,
                  f"{k.eylem} {k.kanit}")
    finally:
        gui_mod.set_reader(None)


# ----------------------------------------------------------------------------- atomic positioned click (1a-2)
def test_positioned_click() -> None:
    # the normalisation, incl. a two-monitor layout whose origin is negative (a monitor left of the primary one)
    vx, vy, vw, vh = -1920, 0, 3840, 1080
    check("normalise: the left edge of the virtual desktop is 0", ih.abs_normalize(-1920, 0, vx, vy, vw, vh) == (0, 0))
    check("normalise: the last pixel is 65535", ih.abs_normalize(1919, 1079, vx, vy, vw, vh) == (65535, 65535))
    check("normalise: the primary monitor origin sits in the middle of a negative-origin desktop",
          ih.abs_normalize(0, 0, vx, vy, vw, vh) == (round(1920 * 65535 / 3839), 0), f"{ih.abs_normalize(0, 0, vx, vy, vw, vh)}")
    check("normalise: a point outside is clamped", ih.abs_normalize(-5000, 9000, vx, vy, vw, vh) == (0, 65535))
    check("normalise: a one-pixel desktop does not divide by zero", ih.abs_normalize(0, 0, 0, 0, 1, 1) == (0, 0))

    # the backend: ONE SendInput call with two records (absolute virtual-desk move + the button down); nothing is sent
    if ih._OK:
        batches: list = []
        singles: list = []

        class Spy(ih.Win32Input):
            def _virtual_desk(self):
                return (vx, vy, vw, vh)

            def _send_many(self, inps):
                batches.append([(int(i.type), int(i.mi.dx), int(i.mi.dy), int(i.mi.mouseData), int(i.mi.dwFlags)) for i in inps])

            def _send(self, inp):   # the single-record path is faked too: this test must never reach SendInput
                singles.append(int(inp.mi.dwFlags))

        w = Spy()
        w.click_at_down(0, 0, "left")
        nx = round(1920 * 65535 / 3839)
        check("backend: one batch of two records", len(batches) == 1 and len(batches[0]) == 2, f"{batches}")
        check("backend: record 1 = absolute move over the virtual desktop (MOVE|ABSOLUTE|VIRTUALDESK)",
              batches[0][0] == (0, nx, 0, 0, 0x0001 | 0x8000 | 0x4000), f"{batches}")
        check("backend: record 2 = the left button down, no move", batches[0][1] == (0, 0, 0, 0, 0x0002), f"{batches}")
        batches.clear()
        w.click_at_down(100, 50, "x2")
        check("backend: an extra button carries its data word", batches[0][1][3] == 2 and batches[0][1][4] == 0x0080, f"{batches}")
        batches.clear()
        w.button("left", False)
        check("backend: the plain button path is untouched (a single record, left up = 0x0004)",
              batches == [] and singles == [0x0004], f"{batches} {singles}")
    try:
        ih._NoBackend().click_at_down(1, 2, "left")
        check("no backend: the positioned click raises a stated error", False)
    except OSError as e:
        check("no backend: the positioned click raises a stated error", "SendInput" in str(e), str(e))

    # the runner: position -> one batch, then the up; a plain move step is the old SetCursorPos path
    with Env() as env:
        ih.mouse("click", x=10, y=20)
        check("mouse click at x,y: batch, release batch, back",
              env.fake.ev == [("click_at", 10, 20, "left"), ("up_at", 10, 20, "left"), ("abs", 100, 100)], f"{env.fake.ev}")
        env.fake.ev.clear()
        out = ih.mouse("double", x=7, y=8)
        check("double at x,y: the press is the batch both times (same point), one return at the end",
              env.fake.ev == [("click_at", 7, 8, "left"), ("up_at", 7, 8, "left")] * 2 + [("abs", 100, 100)], f"{env.fake.ev}")
        check("the log names the click with its point and where the pointer went back",
              "çift tık left (7,8)" in out and "imleç eski yerine döndü (100,100)" in out, out)
        env.fake.ev.clear()
        ih.mouse("click")
        check("a click without a position is the plain button path", env.fake.ev == [("btn", "left", True), ("btn", "left", False)])
        env.fake.ev.clear()
        ih.mouse("move", x=3, y=4)
        ih.mouse("down", x=5, y=6)
        check("move / down with a position keep the old absolute move",
              env.fake.ev[0] == ("abs", 3, 4) and env.fake.ev[1] == ("abs", 5, 6) and env.fake.ev[2] == ("btn", "left", True), f"{env.fake.ev}")
        ih.release_all_held()
    with Env() as env:
        out = ih.input_sequence([{"click": "left", "at": [30, 40]}, {"click": "double", "at": [50, 60]}, {"click": "right"}])
        check("sequence: a click step with `at` is the batch (press and release), without it the plain press; no return",
              env.fake.ev == [("click_at", 30, 40, "left"), ("up_at", 30, 40, "left")]
              + [("click_at", 50, 60, "left"), ("up_at", 50, 60, "left")] * 2
              + [("btn", "right", True), ("btn", "right", False)], f"{env.fake.ev}")
        check("sequence: own-input spans wrap every send", env.spans["ledger"] >= 5 and env.spans["presence"] >= 5, f"{env.spans}")
        check("sequence: the log carries the points", "tık left (30,40)" in out and "çift tık left (50,60)" in out, out)
    with Env(fake=Fake(fail_at=1)) as env:
        out = ih.mouse("click", x=1, y=2)
        check("a refused batch is a stated error and the button is released anyway",
              out.startswith("HATA") and ("btn", "left", False) in env.fake.ev, f"{out} {env.fake.ev}")

    # screen_click delegates to the same hands
    from tools import local

    with Env() as env:
        out = local.screen_click(10, 20, "right", False)
        check("screen_click: same injection (batch, release batch, back)",
              env.fake.ev == [("click_at", 10, 20, "right"), ("up_at", 10, 20, "right"), ("abs", 100, 100)], f"{env.fake.ev}")
        check("screen_click: the result carries the window fact and the cursor fact",
              out.startswith("GİRDİ GÖNDERİLDİ") and "girdi şu pencereye gitti" in out and "imleç eski yerine döndü (100,100)" in out, out)
        env.fake.ev.clear()
        local.screen_click("55", 66.0, "left", True)
        check("screen_click: double + numeric strings", env.fake.ev.count(("click_at", 55, 66, "left")) == 2, f"{env.fake.ev}")
        env.fake.ev.clear()
        bad = local.screen_click(1, 2, "pen")
        check("screen_click: a bad button is refused and nothing is sent", bad.startswith("YAPILMADI") and env.fake.ev == [], bad)


# ----------------------------------------------------------------------------- what the screen did (1a-2)
def shots(p0, p1, a, box=None, mon=2, scoped=False):
    """Three scripted frames; `box` = (p0 box, p1 box, a box) thumbnails; `scoped` = they cover a target window only."""
    b = box or (None, None, None)
    return FakeScreen([sd.Frame(p0, b[0], mon, scoped), sd.Frame(p1, b[1], mon, scoped), sd.Frame(a, b[2], mon, scoped)])


def test_click_target_window() -> None:
    """A positioned click names the window under the point; that window coming to the front is not a warning."""
    tgt = (0x2C3D, "«Oyun» (game.exe, 0x2C3D, monitör 1)")
    with Env() as env:
        env.at_win = tgt
        env.fg.append(tgt)                      # after the click the clicked window is in front
        env.fg.insert(0, env.fg[0])
        out = ih.mouse("click", x=10, y=20)
        check("the click names the window under the point", "tık şu pencerenin üstüne gitti: «Oyun»" in out, out)
        check("the clicked window in front afterwards is no warning", "DİKKAT" not in out and "Not Defteri" not in out, out)
    with Env() as env:
        env.at_win = tgt
        out = ih.mouse("click", x=10, y=20)     # front stays Notepad (a window that does not take the focus)
        check("front unchanged after a click on another window: said plainly, no warning",
              "önde olan pencere değişmedi: «Not Defteri»" in out and "DİKKAT" not in out, out)
    with Env() as env:
        env.at_win = tgt
        third = (0x9999, "«Uyarı» (other.exe, 0x9999, monitör 0)")
        orig = ih._fg
        seq = [env.fg[0], third]
        ih._fg = lambda: seq.pop(0) if len(seq) > 1 else seq[0]
        try:
            out = ih.mouse("click", x=10, y=20)
        finally:
            ih._fg = orig
        check("a third window in front after the click is the warning", "DİKKAT: çağrı bitince önde: «Uyarı»" in out, out)
    with Env() as env:
        out = ih.mouse("click", x=10, y=20)     # the window under the point could not be read
        check("unreadable target: the foreground wording as before", "girdi şu pencereye gitti: «Not Defteri»" in out, out)
        out = ih.press_keys("w")
        check("keys never name a click target", "girdi şu pencereye gitti" in out and "tık şu" not in out, out)


def test_foreground_handed_back() -> None:
    """One keyboard focus is shared: a call that moved the foreground while Eray was using the computer gives it back."""
    tgt = (0x2C3D, "«Oyun» (game.exe, 0x2C3D, monitör 1)")

    def run(active, ok=True, **kw):
        with Env() as env:
            env.at_win, env.his_active, env.refront_ok = tgt, active, ok
            seq = [env.fg[0], env.fg[0], tgt]            # his window read, pre, post (the click activated the target)
            orig = ih._fg
            ih._fg = lambda: seq.pop(0) if len(seq) > 1 else seq[0]
            try:
                return ih.mouse("click", x=10, y=20, **kw), env.refronts
            finally:
                ih._fg = orig

    out, re_ = run(True)
    check("Eray was using it: the foreground goes back to his window",
          re_ == [0x1A2B] and "ön pencere Eray'ın kullandığına geri verildi: «Not Defteri»" in out, f"{out} {re_}")
    out, re_ = run(True, ok=False)
    check("Windows refused: said as not handed back", "geri verilemedi: «Not Defteri»" in out, out)
    out, re_ = run(True, stay=True)
    check("stay: nothing is handed back", re_ == [] and "geri veril" not in out, f"{out} {re_}")
    with Env() as env:
        env.at_win = tgt
        seq = [env.fg[0], tgt]                           # not active: his window is never read
        orig = ih._fg
        ih._fg = lambda: seq.pop(0) if len(seq) > 1 else seq[0]
        try:
            out = ih.mouse("click", x=10, y=20)
        finally:
            ih._fg = orig
        check("Eray was not using the computer: the clicked window keeps the foreground",
              env.refronts == [] and "geri veril" not in out, f"{out} {env.refronts}")
    with Env() as env:
        env.his_active = True
        out = ih.press_keys("w")
        check("the foreground did not move: nothing to hand back", env.refronts == [] and "geri veril" not in out, out)


def test_screen_fact() -> None:
    real_front_for_screen = ih._front
    flat = thumb(100)
    with Env(screen=shots(flat, flat, thumb(100, changed=12))) as env:
        out = ih.press_keys("w")
        check("changed after a still screen: the area and that it was still",
              out.endswith("Girdiden sonra ekranda değişen alan: %12 (öncesinde ekran durgundu).") and " | Girdiden" in out, out)
        check("the frames are taken once per call: P0, P1, A", len(env.screen.calls) == 3, f"{env.screen.calls}")
        check("later frames stay on the monitor of the first", [c[1] for c in env.screen.calls] == [0, 2, 2], f"{env.screen.calls}")
        check("the pre gap and the settle are the configured sensing numbers",
              0.1 in env.clock.sleeps and 0.35 in env.clock.sleeps, f"{env.clock.sleeps}")
        check("no verdict words, no retry advice", not any(w in out for w in ("başarılı", "başarısız", "tekrar dene")), out)
    with Env(screen=shots(flat, flat, flat)) as env:
        out = ih.type_text("a")
        check("nothing changed: said as a fact", out.endswith("Girdiden sonra ekran değişmedi."), out)
    with Env(screen=shots(flat, thumb(100, changed=8), thumb(100, changed=17))) as env:
        out = ih.mouse("move", dx=5, dy=5)
        check("the screen was already moving: both numbers, not proof alone",
              out.endswith("Ekran zaten hareketliydi (%8); girdiden sonraki fark (%9) tek başına kanıt değil."), out)
    with Env(screen=shots(bytes(100), flat, flat)) as env:
        out = ih.press_keys("w")
        check("a black frame is not capturable, not unchanged", out.endswith(sd.BLACK_LINE) and "değişmedi" not in out, out)
    with Env(screen=shots(flat, flat, bytes(100))) as env:
        out = ih.press_keys("w")
        check("a black frame after the input is the same statement", out.endswith(sd.BLACK_LINE), out)
    with Env(screen=FakeScreen([None])) as env:
        out = ih.press_keys("w")
        check("capture failure: said as not looked, no screen delay", "Girdiden" not in out and out.endswith(ih.UNSEEN_LINE)
              and 0.35 not in env.clock.sleeps and 0.1 not in env.clock.sleeps, f"{out} {env.clock.sleeps}")
    with Env(screen=FakeScreen([sd.Frame(flat), None])) as env:
        out = ih.press_keys("w")
        check("the frame after failed: not looked, never an exception",
              out.startswith("GİRDİ GÖNDERİLDİ") and "Girdiden" not in out and out.endswith(ih.UNSEEN_LINE), out)

    class Boom(FakeScreen):
        def __call__(self, region=None, monitor=0):
            raise RuntimeError("grab boom")

    with Env(screen=Boom()) as env:
        out = ih.press_keys("w")
        check("a capture that raises is swallowed", out.startswith("GİRDİ GÖNDERİLDİ") and out.endswith(ih.UNSEEN_LINE), out)
    os.environ["JARVIS_HANDS_SCREEN_FACT"] = "0"
    try:
        with Env(screen=shots(flat, flat, thumb(100, changed=50))) as env:
            out = ih.press_keys("w")
            check("flag off: said as not looked, no capture, no delay", out.endswith(ih.UNSEEN_LINE) and env.screen.calls == []
                  and 0.35 not in env.clock.sleeps, f"{out} {env.screen.calls}")
    finally:
        del os.environ["JARVIS_HANDS_SCREEN_FACT"]

    # with a click position: the box around the point is read too
    box_still, box_hit = thumb(50, n=64), thumb(50, changed=26, n=64)
    with Env(screen=shots(flat, flat, flat, box=(box_still, box_still, box_hit))) as env:
        out = ih.mouse("click", x=10, y=20)
        check("a click: the whole screen did not change but the clicked region did",
              "Girdiden sonra ekran değişmedi. Tıklanan bölge değişti (%41)." in out, out)
        check("the click point reaches the capture", env.screen.calls[0][0] == (10, 20), f"{env.screen.calls}")
    with Env(screen=shots(flat, flat, flat, box=(box_still, box_still, box_still))) as env:
        out = ih.mouse("double", x=10, y=20)
        check("a click: the region did not change", out.endswith("Tıklanan bölge değişmedi."), out)
    with Env(screen=shots(flat, flat, flat, box=(box_still, thumb(50, changed=10, n=64), thumb(50, changed=20, n=64)))) as env:
        out = ih.mouse("click", x=10, y=20)
        check("a click: the region was already moving", "Tıklanan bölge zaten hareketliydi (%16); girdiden sonraki fark (%16) tek başına kanıt değil." in out, out)
    with Env(screen=shots(flat, flat, flat, box=(box_still, box_still, box_hit))) as env:
        out = ih.input_sequence([{"click": "left", "at": [1, 2]}, {"click": "left", "at": [30, 40]}])
        check("a sequence reads the box around its last positioned click", env.screen.calls[0][0] == (30, 40) and "Tıklanan bölge değişti" in out, out)
    with Env(screen=shots(flat, flat, flat, box=(box_still, box_still, box_hit))) as env:
        out = ih.mouse("move", x=10, y=20)
        check("a plain move asks for no region (the real snap then makes no box)", env.screen.calls[0][0] is None, f"{env.screen.calls}")

    # a NAMED target window: the three frames cover that window (its rectangle), the words say "pencere"
    win = (100, 50, 902, 642)
    with Env(screen=shots(flat, flat, thumb(100, changed=12), scoped=True)) as env:
        env.win_rect = win
        ih._front = lambda spec: ""
        try:
            out = ih.press_keys("w", window="Oyun")
        finally:
            ih._front = real_front_for_screen
        check("a named window: P0, P1 and A are all scoped to its rectangle", env.screen.rects == [win, win, win], f"{env.screen.rects}")
        check("a scoped fact is a fact about the window, no verdict",
              out.endswith("Girdiden sonra pencerede değişen alan: %12 (öncesinde pencere durgundu).")
              and not any(w in out for w in ("başarılı", "başarısız", "tekrar dene")), out)
    with Env(screen=shots(flat, flat, flat)) as env:
        env.win_rect = win
        ih._front = lambda spec: ""
        try:
            ih.press_keys("w", window="Oyun")
            ih.press_keys("w")
        finally:
            ih._front = real_front_for_screen
        check("no named window: the whole monitor as before (the foreground rectangle is not used)",
              env.screen.rects == [win, win, win, None, None, None], f"{env.screen.rects}")
    with Env(screen=shots(flat, flat, flat)) as env:
        env.win_rect = None     # the target window's rectangle cannot be read: the old whole-monitor fact
        ih._front = lambda spec: ""
        try:
            ih.press_keys("w", window="Oyun")
        finally:
            ih._front = real_front_for_screen
        check("an unknown rectangle: whole monitor", env.screen.rects == [None, None, None], f"{env.screen.rects}")

    # input_sequence: what the window did after EACH key (one frame inside each wait after keys, one at the end)
    steps = [{"key": "up"}, {"wait": 0.5}, {"key": "up"}, {"wait": 0.5}, {"key": "right"}]
    with Env(screen=FakeScreen([sd.Frame(thumb(100), None, 2, True), sd.Frame(thumb(100), None, 2, True),
                                sd.Frame(thumb(100, changed=12), None, 2, True),   # after the first up
                                sd.Frame(thumb(100, changed=12), None, 2, True),   # second up: same picture, nothing moved
                                sd.Frame(thumb(100, changed=30), None, 2, True)])) as env:   # after right (the end frame)
        env.win_rect = (100, 50, 902, 642)
        ih._front = lambda spec: ""
        try:
            out = ih.input_sequence(steps, window="Oyun")
        finally:
            ih._front = real_front_for_screen
        check("per key: the window change after each key is a fact, a key that changed nothing shows %0",
              "tuşlar (pencere değişimi): up %12, up %0, right %18" in out, out)
        check("per key: the frames are the window's (rectangle), P0 P1 + 2 in-wait + end",
              env.screen.rects == [(100, 50, 902, 642)] * 5, f"{env.screen.rects}")
        waited = sum(x for x in env.clock.sleeps if x >= 0.1)
        check("per key: the frames are taken INSIDE the waits (the call is not longer than its plan)",
              waited <= 1.0 + 1e-6, f"{waited}")
        check("per key: still no verdict", not any(w in out for w in ("başarılı", "başarısız", "duvar", "tekrar dene")), out)
        check("per key: the keys were all sent", [k[0] for k in keys_of(env.fake.ev) if k[1]] == [0x26, 0x26, 0x27],
              f"{keys_of(env.fake.ev)}")
    with Env(screen=FakeScreen([sd.Frame(thumb(100), None, 2), sd.Frame(thumb(100), None, 2),
                                sd.Frame(thumb(100), None, 2), sd.Frame(thumb(100), None, 2),
                                sd.Frame(thumb(100), None, 2)])) as env:
        out = ih.input_sequence(steps)
        check("no named window: the whole monitor, the line says ekran",
              "tuşlar (ekran değişimi): up %0 ×2, right %0" in out and env.screen.rects == [None] * 5, out)
    with Env(screen=FakeScreen([sd.Frame(thumb(100), None, 2, True)] * 3)) as env:
        out = ih.input_sequence([{"key": "up"}, {"wait": 0.5}])
        check("a single key reading is the screen fact itself: no extra line", "tuşlar" not in out, out)
    with Env(screen=FakeScreen([sd.Frame(thumb(100), None, 2, True)] * 6)) as env:
        out = ih.input_sequence([{"key": "up"}, {"wait": 0.01}, {"key": "up"}, {"wait": 0.01}, {"key": "up"}])
        check("a wait shorter than a grab takes no frame: only P0, P1 and the end frame; one reading = no extra line",
              "tuşlar" not in out and len(env.screen.calls) == 3, f"{len(env.screen.calls)} {out}")
    with Env(screen=FakeScreen([sd.Frame(thumb(100), None, 2, True)] * 200)) as env:
        names = ["pagedown", "backspace", "capslock", "printscreen"]
        many = []
        for i in range(30):
            many += [{"key": names[i % 4]}, {"wait": 0.06}]
        out = ih.input_sequence(many)
        line = out.split("tuşlar", 1)[1].split(" | ")[0] if "tuşlar" in out else ""
        check("a long run stays one short line (engineering cap on characters, none on her keys)",
              0 < len(line) <= ih.KEYS_LINE_MAX and "okuma)" in line, f"{len(line)} {out[-500:]}")
    with Env(screen=FakeScreen([sd.Frame(thumb(100), None, 2, True), sd.Frame(thumb(100), None, 2, True), None,
                                sd.Frame(thumb(100, changed=12), None, 2, True), sd.Frame(thumb(100, changed=12), None, 2, True)])) as env:
        out = ih.input_sequence(steps)
        check("a failed grab for a key says ? and the next reading is still taken", "up ?" in out, out)

    # her stop condition (`dur`): the keys after the one that met it are not sent; no condition = as before
    def fr(changed=0, scoped=True):
        return sd.Frame(thumb(100, changed=changed), None, 2, scoped)

    bump = [{"key": "up"}, {"wait": 0.5}, {"key": "up"}, {"wait": 0.5}, {"key": "right"}, {"wait": 0.5}, {"key": "right"},
            {"wait": 0.5}, {"key": "right"}]

    def pressed(env):
        return [k[0] for k in keys_of(env.fake.ev) if k[1]]

    with Env(screen=FakeScreen([fr(), fr(), fr(12), fr(12)])) as env:
        out = ih.input_sequence(bump, dur={"degismezse": True})
        check("dur degismezse: stops after the key that changed nothing, as a fact with its place and what was not sent",
              "durdu: 2. tuştan sonra (up) pencere %0 (degismezse) — kalan 3 tuş ve 2 başka adım gönderilmedi" in out
              and out.startswith("GİRDİ GÖNDERİLDİ"), out)
        check("dur degismezse: the remaining keys are NOT sent", pressed(env) == [0x26, 0x26], f"{keys_of(env.fake.ev)}")
        check("dur: no verdict words", not any(w in out for w in ("başarılı", "başarısız", "duvar", "tekrar dene")), out)
    with Env(screen=FakeScreen([fr(), fr(), fr(3), fr(40)])) as env:
        out = ih.input_sequence(bump, dur='{"degisim_ustu": 10}')   # a JSON string is read like the object
        check("dur degisim_ustu: stops after a key whose change is above her percent",
              "durdu: 2. tuştan sonra (up) pencere %37 (degisim_ustu %10) — kalan 3 tuş" in out and pressed(env) == [0x26, 0x26], out)
    with Env(screen=FakeScreen([fr(), fr(), fr(3), fr(8)])) as env:
        out = ih.input_sequence(bump, dur={"degisim_ustu": 10})
        check("dur degisim_ustu: a change at or under her percent does not stop; the fact says how many readings were looked at",
              "durdu" not in out and "dur: koşul sağlanmadı (" in out and len(pressed(env)) == 5, out)
    with Env(screen=FakeScreen([fr(), fr(), fr(12), fr(12)])) as env:
        out = ih.input_sequence(bump)
        check("no dur: the whole sequence runs, nothing about a condition",
              len(pressed(env)) == 5 and "durdu" not in out and "dur:" not in out and "dur yok" not in out, out)
    for none in ({}, {"degismezse": False}, "", None):
        with Env(screen=FakeScreen([fr(), fr(), fr(12), fr(12)])) as env:
            out = ih.input_sequence(bump, dur=none)
            check(f"dur {none!r} is no condition", len(pressed(env)) == 5 and "durdu" not in out and "dur yok" not in out, out)
    with Env(screen=FakeScreen([fr(), fr(), fr(12), fr(12)])) as env:
        out = ih.input_sequence([{"down": "w"}] + bump, dur={"degismezse": True})
        ups = [k for k in keys_of(env.fake.ev) if not k[1]]
        check("a held key is released when the sequence stops early (and said so)",
              "durdu: 2. tuştan sonra (up)" in out and "basılı kalanlar bırakıldı: w" in out and (ord("W"), False) in ups
              and pressed(env) == [ord("W"), 0x26, 0x26], out)
    with Env(screen=FakeScreen([fr(), fr(), fr(12), fr(12)])) as env:
        out = ih.input_sequence([{"key": "up"}, {"wait": 0.5}, {"key": "up"}, {"wait": 0.5}], dur={"degismezse": True})
        check("the condition met at the very last step: said as met, with nothing left unsent",
              "dur koşulu sağlandı: 2. tuştan sonra (up) pencere %0 (degismezse) — gönderilmemiş adım kalmamıştı" in out
              and "durdu" not in out, out)
    with Env(screen=FakeScreen([fr(), fr(), fr(12), fr(12)])) as env:
        out = ih.input_sequence([{"key": "up"}, {"wait": 0.5}, {"key": "left right"}, {"wait": 0.5}, {"key": "a"}], dur={"degismezse": True})
        check("back-to-back keys share one reading: the stop names the pair",
              "durdu: 2-3. tuşlardan sonra (left right) pencere %0" in out and "kalan 1 tuş gönderilmedi" in out, out)
    with Env(screen=FakeScreen([fr(), fr(), None, fr(12), fr(12)])) as env:
        out = ih.input_sequence(bump, dur={"degismezse": True})
        check("a failed grab is no reading: it never stops the sequence by itself", "durdu: 1." not in out and "durdu: 2." not in out, out)
    with Env(screen=FakeScreen([fr(), fr(), fr()])) as env:
        out = ih.input_sequence([{"key": "up"}, {"key": "up"}], dur={"degismezse": True})
        check("dur without a wait after the keys: no reading, said as a fact; everything is sent",
              "dur: hiç okuma alınamadı" in out and len(pressed(env)) == 2, out)
    with Env() as env:   # the screen fact is off: no readings exist at all
        out = ih.input_sequence(bump, dur={"degismezse": True})
        check("dur with no window reading available: said, the sequence runs whole",
              "dur: pencere okuması yok" in out and len(pressed(env)) == 5, out)
    for bad, why in (("{bad", "JSON değil"), ([1], "nesne olmalı"), ({"foo": 1}, "bilinmeyen alan: foo"),
                     ({"degismezse": "evet"}, "degismezse true/false olmalı"), ({"degisim_ustu": 500}, "degisim_ustu 0-100"),
                     ({"degisim_ustu": True}, "degisim_ustu 0-100")):
        with Env(screen=FakeScreen([fr(), fr(), fr(12), fr(12)])) as env:
            out = ih.input_sequence(bump, dur=bad)
            check(f"a malformed dur {bad!r} is ignored with a fact; the sequence runs whole",
                  f"dur yok sayıldı ({why}" in out and "dizi koşulsuz çalıştı" in out and len(pressed(env)) == 5
                  and "durdu" not in out, out)

    # the order in the result: the hand fact first, then the screen fact; a refusal sends nothing and captures nothing
    with Env(screen=shots(flat, flat, flat)) as env:
        out = ih.press_keys("blorp")
        check("a refused call takes no frames", out.startswith("YAPILMADI") and env.screen.calls == [], out)


def main() -> int:
    for fn in (test_parse_and_combo_events, test_hold_and_down_up, test_release_on_exception_and_cancel,
               test_sequence_bounds_and_run, test_foreground_fact_and_window, test_own_input_discount, test_text_and_mouse,
               test_positioned_click, test_click_target_window, test_foreground_handed_back, test_screen_fact,
               test_hands_of_eray, test_registry, test_gate_view):
        print(fn.__name__)
        fn()
    if FAILS:
        print(f"INPUT HANDS TEST FAILED ({len(FAILS)}): {FAILS}")
        return 1
    print("INPUT HANDS TEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
