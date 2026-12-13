"""A16 (live review 2026-12-08): she reappears where Eray last put her.

The resting place (monitor by name + the window's horizontal centre and bottom edge, relative to that monitor's work
area) is saved in core/preferences when she stands still after a move (drag + landing, walk), never per frame, and
restored at start when the monitor still exists, has the same work area and the spot is on it; else today's default.
Fakes only: no real window, no real screens, a temporary preferences file.
"""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="window_rest_logs_"))

from core import preferences  # noqa: E402
from body import geometry as G  # noqa: E402

LEFT = ("\\\\.\\DISPLAY1", (0, 0, 1920, 1040))
RIGHT = ("\\\\.\\DISPLAY2", (1920, 0, 2560, 1400))
W, H = 400, 600

_fails = 0


def check(cond, label):
    global _fails
    if not cond:
        _fails += 1
    print(("ok   " if cond else "FAIL ") + label)


class FakeScreen:
    def __init__(self, name, rect):
        self._n, self._r = name, rect

    def name(self):
        return self._n

    def availableGeometry(self):
        left, top, w, h = self._r
        return SimpleNamespace(left=lambda: left, top=lambda: top, width=lambda: w, height=lambda: h)

    def contains(self, x, y):
        left, top, w, h = self._r
        return left <= x < left + w and top <= y < top + h + 40


class FakeQGui:
    """Stands in for QGuiApplication: the monitors that exist right now."""
    screens_now = [LEFT, RIGHT]

    @classmethod
    def screens(cls):
        return [FakeScreen(n, r) for n, r in cls.screens_now]

    @classmethod
    def screenAt(cls, pt):
        for s in cls.screens():
            if s.contains(pt.x(), pt.y()):
                return s
        return None


class FakePet(G.GeometryMixin):
    def __init__(self, x, y, w=W, h=H):
        self._x, self._y, self._w, self._h = x, y, w, h
        self.moves = []
        self.panel = False

    def x(self):
        return self._x

    def y(self):
        return self._y

    def width(self):
        return self._w

    def height(self):
        return self._h

    def move(self, x, y):
        self._x, self._y = x, y
        self.moves.append((x, y))

    def _depth_enabled(self):
        return not self.panel


def _prefs():
    tmp = Path(tempfile.mkdtemp(prefix="window_rest_prefs_")) / "preferences.json"
    return patch.object(preferences, "PATH", tmp)


def test_record_and_target_round_trip():
    rec = G.rest_record(*RIGHT[:1], RIGHT[1], 3000, 1400)
    check(rec == {"monitor": RIGHT[0], "dx": 1080, "dy": 1400, "sw": 2560, "sh": 1400}, "record is monitor-relative")
    x, y = G.rest_target(rec, [LEFT, RIGHT], W, H)
    check((x, y) == (3000 - W // 2, 1400 - H), f"same desktop: same spot ({x},{y})")
    # the desktop was rearranged (monitor moved): she is on the same monitor, same spot on it
    moved = ("\\\\.\\DISPLAY2", (-2560, 0, 2560, 1400))
    x2, y2 = G.rest_target(rec, [LEFT, moved], W, H)
    check((x2, y2) == (-2560 + 1080 - W // 2, 1400 - H), f"rearranged desktop follows the monitor ({x2},{y2})")


def test_unusable_records_fall_back():
    rec = G.rest_record(LEFT[0], LEFT[1], 900, 1040)
    check(G.rest_target(None, [LEFT], W, H) is None and G.rest_target({}, [LEFT], W, H) is None, "no record: default")
    check(G.rest_target(rec, [RIGHT], W, H) is None, "monitor is gone: default")
    check(G.rest_target(rec, [(LEFT[0], (0, 0, 1280, 720))], W, H) is None, "work area changed size: default")
    off = dict(rec, dx=5000)
    check(G.rest_target(off, [LEFT], W, H) is None, "saved spot is off the monitor: default")
    check(G.rest_target(dict(rec, dy=-5), [LEFT], W, H) is None, "bottom above the monitor: default")
    check(G.rest_target({"monitor": 3, "dx": "x"}, [LEFT], W, H) is None, "garbage record: default")
    edge = G.rest_record(LEFT[0], LEFT[1], 5, 1040)   # centre at the very left edge: window clamped onto the monitor
    check(G.rest_target(edge, [LEFT], W, H) == (0, 1040 - H), "edge spot is clamped onto the monitor")


def test_saved_when_she_settles_not_per_frame_and_restored_at_start():
    with _prefs(), patch.object(G, "QGuiApplication", FakeQGui), patch.object(G, "QPoint", lambda x, y: SimpleNamespace(x=lambda: x, y=lambda: y)):
        pet = FakePet(1500, 440)   # on the left monitor, bottom at 1040
        pet._note_rest()
        check(preferences.get(G.REST_PREF) is None, "not saved before she has moved (startup keeps the old place)")
        pet._rest_armed = True   # a drag / walk tick has run
        writes = []
        real_set = preferences.set
        with patch.object(preferences, "set", side_effect=lambda k, v: writes.append(v) or real_set(k, v)):
            pet._note_rest()
            pet._note_rest()
            pet._note_rest()
            check(len(writes) == 1, f"idle ticks at one spot write once ({len(writes)})")
            pet._x = 1400
            pet._note_rest()
            check(len(writes) == 2, "a new resting spot writes again")
            pet.panel = True
            pet._x = 100
            pet._note_rest()
            check(len(writes) == 2, "panel mode never saves")
        saved = preferences.get(G.REST_PREF)
        check(saved == {"monitor": LEFT[0], "dx": 1400 + W // 2, "dy": 1040, "sw": 1920, "sh": 1040}, f"saved record {saved}")
        # next start: a fresh window restores it
        fresh = FakePet(1000, 440)
        check(fresh._restore_rest() is True and fresh.moves == [(1400, 1040 - H)], f"restored {fresh.moves}")
        # no extra save right after a restore (the restored place is the saved one)
        fresh._rest_armed = True
        with patch.object(preferences, "set", side_effect=AssertionError("must not rewrite the same place")):
            fresh._note_rest()


def test_restore_falls_back_when_monitor_is_gone_and_keeps_the_record():
    with _prefs(), patch.object(G, "QGuiApplication", FakeQGui), patch.object(G, "QPoint", lambda x, y: SimpleNamespace(x=lambda: x, y=lambda: y)):
        pet = FakePet(2500, 800)
        pet._rest_armed = True
        pet._note_rest()
        rec = preferences.get(G.REST_PREF)
        check(rec and rec["monitor"] == RIGHT[0], f"saved on the right monitor {rec}")
        with patch.object(FakeQGui, "screens_now", [LEFT]):   # the second monitor is not connected today
            fresh = FakePet(0, 0)
            check(fresh._restore_rest() is False and fresh.moves == [], "monitor gone: nothing moved, caller uses the default")
            fresh._note_rest()   # not armed: the default spot never overwrites the saved one
            check(preferences.get(G.REST_PREF) == rec, "saved place survives a day without that monitor")


def test_unreadable_preferences_do_not_break_start():
    with patch.object(preferences, "get", side_effect=OSError("locked")):
        pet = FakePet(10, 10)
        check(pet._restore_rest() is False, "a failing store means the default")


def test_wiring():
    src = (ROOT / "run_jarvis3d.py").read_text(encoding="utf-8")
    check("if not self._restore_rest()" in src and "self._place_bottom_right(self._leftmost_avail())" in src, "start restores, else default")
    loco = (ROOT / "body" / "locomotion.py").read_text(encoding="utf-8")
    check("note_rest()" in loco and "self._rest_armed = True" in loco, "idle tick notes the rest; moving arms it")
    check("if not self._restore_rest()" in (ROOT / "body" / "bridge.py").read_text(encoding="utf-8"), "page reload keeps her place")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print(f"\nPENCERE DİNLENME YERİ TESTİ {'GEÇTİ' if not _fails else 'BAŞARISIZ'} ({_fails} hata)")
    sys.exit(1 if _fails else 0)
