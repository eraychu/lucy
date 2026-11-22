"""perception/own_space_watch.py (Y2 T3): Lucy notices Eray looking into her own space.

Fakes for window_state / process names / omni / affect: paused -> window_state never queried; full path, Explorer
D6/work folder and diary name match; bare work file names and an unrelated "Lucy" folder never match; own window
and Lucy's self-open -> no event; one appraisal per (item, live window). Offline, temp root only."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="own_space_watch_test_"))
os.environ["JARVIS_LUCY_ALAN_DIR"] = str(_TMP / "alan")
os.environ["JARVIS_LUCY_ALAN_INDEX"] = str(_TMP / "idx" / "lucy_alan_index.json")
os.environ["JARVIS_DB_PATH"] = str(_TMP / "t.db")
(_TMP / "alan").mkdir()

from core import own_space  # noqa: E402
from perception import omni_watch, own_space_watch as w  # noqa: E402

FAILS: list[str] = []
DAY = "2026-11-22"


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip())
    if not cond:
        FAILS.append(name)


def _fresh() -> Path:
    r = _TMP / "alan"
    shutil.rmtree(r, ignore_errors=True)
    r.mkdir()
    Path(os.environ["JARVIS_LUCY_ALAN_INDEX"]).unlink(missing_ok=True)
    own_space._reset_for_tests()
    w._reset_for_tests()
    g = r / own_space.GUNLUK
    g.mkdir()
    (g / f"Lucy Günlüğü {DAY}.md").write_text("## 10:00\n\ngizli\n", encoding="utf-8")
    e = r / own_space.ESERLER
    (e / "Lucy - Kış şiiri").mkdir(parents=True)
    (e / "Lucy - Kış şiiri" / "notlar.txt").write_text("x", encoding="utf-8")
    (e / "Lucy - Bitti").mkdir()
    (r / own_space.ARSIV).mkdir()
    own_space.scan()
    own_space.mark("Lucy - Kış şiiri", "bitmedi", "m1")
    return r


class Env:
    """windows: {hwnd: title}; procs: {hwnd: (pid, exe)}; records window queries and appraisals."""

    def __init__(self, windows: dict, procs: dict | None = None, paused: str = "") -> None:
        self.windows, self.procs, self.paused = windows, procs or {}, paused
        self.queries = 0
        self.events: list = []

    def list_windows(self) -> dict:
        self.queries += 1
        return dict(self.windows)

    def proc(self, hwnd: int) -> tuple[int, str]:
        self.queries += 1
        return self.procs.get(hwnd, (4242, "notepad.exe"))

    def run(self, titles) -> list:
        with patch.dict(omni_watch._state, {"paused": self.paused}), \
                patch("tools.window_state.list_windows", self.list_windows), \
                patch("tools.close_app._proc_name", self.proc), \
                patch("tools.close_app._own_hwnds", lambda: set()), \
                patch("soul.affect.appraise", lambda ev: self.events.append(ev) or {}):
            return w.check(titles)


def test_matches() -> None:
    r = _fresh()
    diary = r / own_space.GUNLUK / f"Lucy Günlüğü {DAY}.md"
    t1 = f"{diary} - Notepad"
    env = Env({1: t1})
    env.run([t1])
    check("full path diary -> gunluk", [(e.kind, e.sub, e.text) for e in env.events]
          == [("kurcalama", "gunluk", f"Lucy Günlüğü {DAY}")], str(env.events))
    check("path match intensity 1.0", env.events and env.events[0].intensity == 1.0)

    t2 = f"Lucy Günlüğü {DAY}.md - Notepad"
    env = Env({2: t2})
    env.run([t2])
    check("diary file name -> gunluk", [e.sub for e in env.events] == ["gunluk"])

    work = r / own_space.ESERLER / "Lucy - Kış şiiri"
    t3 = f"{work}\\notlar.txt - Visual Studio Code"
    env = Env({3: t3})
    env.run([t3])
    check("full path unfinished work (name has ' - ') -> eser_bitmedi",
          [(e.sub, e.text) for e in env.events] == [("eser_bitmedi", "Kış şiiri")], str(env.events))

    t4 = "Lucy - Kış şiiri - File Explorer"
    env = Env({4: t4}, {4: (900, "explorer.exe")})
    env.run([t4])
    check("explorer work folder -> eser_bitmedi", [e.sub for e in env.events] == ["eser_bitmedi"], str(env.events))

    env = Env({5: "Lucy - Bitti"}, {5: (900, "explorer.exe")})
    env.run(["Lucy - Bitti"])
    check("explorer finished work -> eser", [e.sub for e in env.events] == ["eser"])

    env = Env({6: "Lucy Arşivi"}, {6: (900, "explorer.exe")})
    env.run(["Lucy Arşivi"])
    check("explorer D6 archive -> arsiv", [e.sub for e in env.events] == ["arsiv"])

    env = Env({7: "Lucy Günlüğü"}, {7: (900, "notepad.exe")})
    env.run(["Lucy Günlüğü"])
    check("D6 name outside Explorer -> nothing", env.events == [])


def test_no_false_accusation() -> None:
    _fresh()
    for title in ("notlar.txt - Notepad", "Lucy - Notepad", "Lucy", "Lucy (2014) Fragman - YouTube",
                  "Lucy günlüğü tutar mı - Google", "Lucy Günlüğü 2026-01-01.md - Notepad",
                  "Lucy - Başka şey - File Explorer"):
        env = Env({9: title}, {9: (900, "explorer.exe")})
        env.run([title])
        check(f"no event: {title!r}", env.events == [], str(env.events))
    other = _TMP / "baska" / "Lucy"
    other.mkdir(parents=True, exist_ok=True)
    title = f"{other}\\notlar.txt - Notepad"
    env = Env({9: title})
    env.run([title])
    check("unrelated 'Lucy' folder elsewhere -> no event", env.events == [])
    sib = _TMP / "alan2" / own_space.GUNLUK
    sib.mkdir(parents=True, exist_ok=True)
    title = f"{sib}\\x.md - Notepad"
    env = Env({9: title})
    env.run([title])
    check("sibling folder sharing the root's prefix -> no event", env.events == [])
    env = Env({9: "notlar.txt - Notepad"})
    env.run(["notlar.txt - Notepad"])
    check("unmatched titles: window_state not queried", env.queries == 0, str(env.queries))


def test_gates() -> None:
    r = _fresh()
    t = f"{r / own_space.GUNLUK / f'Lucy Günlüğü {DAY}.md'} - Notepad"
    env = Env({1: t}, paused="görüşme")
    env.run([t])
    check("omni paused -> nothing, window_state not queried", env.events == [] and env.queries == 0)
    env = Env({1: t})
    env.run([t, "Zoom Meeting"])
    check("call window visible -> nothing", env.events == [] and env.queries == 0)
    with patch.object(w, "_omni_paused", lambda: True):
        env = Env({1: t})
        env.run([t])
    check("omni state unreadable (fail closed) -> nothing", env.events == [])
    with patch.object(own_space, "enabled", lambda: False):
        env = Env({1: t})
        env.run([t])
    check("alan.v1 off -> nothing", env.events == [] and env.queries == 0)


def test_own_and_self_open() -> None:
    r = _fresh()
    diary = r / own_space.GUNLUK / f"Lucy Günlüğü {DAY}.md"
    t = f"{diary} - Notepad"
    env = Env({1: t}, {1: (os.getpid(), "python.exe")})
    env.run([t])
    check("Lucy's own process window -> nothing", env.events == [])

    w._reset_for_tests()
    with patch("os.startfile", lambda *_a: None, create=True):
        from tools import local

        local.open_target(str(diary))
    env = Env({2: t})
    env.run([t])
    check("Lucy opened it herself (open_target) -> nothing", env.events == [])
    env.run([t])
    check("self-opened window stays hers while it lives", env.events == [])
    env.windows = {3: t}
    env.run([t])
    check("a new window later (Eray) -> event", [e.sub for e in env.events] == ["gunluk"])

    # She opens a file INSIDE a work folder (item = the folder): still her own open, not Eray.
    wf = r / own_space.ESERLER / "Lucy - Kış şiiri" / "notlar.txt"
    with patch("os.startfile", lambda *_a: None, create=True):
        from tools import local

        local.open_target(str(wf))
    tw = f"{wf} - Notepad++"
    env = Env({4: tw})
    env.run([tw])
    check("Lucy opened a file inside her work folder -> nothing", env.events == [], str(env.events))


def test_long_title() -> None:
    r = _fresh()
    deep = r / own_space.ESERLER / "Lucy - Kış şiiri" / ("u" * 150 + ".txt")
    deep.write_text("x", encoding="utf-8")
    full = f"{deep} - Notepad++"
    snap = " ".join(full.split())[:200]   # what screen_state keeps
    env = Env({1: full})
    env.run([snap])
    check("title longer than the snapshot cut still finds its window", [e.sub for e in env.events]
          == ["eser_bitmedi"], f"{len(full)} {env.events}")


def test_dedupe() -> None:
    r = _fresh()
    t = f"{r / own_space.GUNLUK / f'Lucy Günlüğü {DAY}.md'} - Notepad"
    env = Env({1: t, 50: "Başka"})
    env.run([t])
    env.run(["Başka"])
    env.run([t])   # alt-tab back to the same window
    check("same live window -> one appraisal", len(env.events) == 1, str(len(env.events)))
    env.windows = {50: "Başka"}
    env.run(["Başka"])
    env.windows = {2: t}
    env.run([t])   # closed and opened again: a new look
    check("reopened window -> new appraisal", len(env.events) == 2, str(len(env.events)))
    check("seen set holds only matched live windows", set(w._SEEN) == {os.path.normcase(
        str(r / own_space.GUNLUK / f"Lucy Günlüğü {DAY}.md"))} and list(next(iter(w._SEEN.values()))) == [2])


def test_install() -> None:
    from core import bus

    w._S["kuruldu"] = False
    w.install()
    w.install()
    subs = bus.stats()["subscribers"].get(bus.SCREEN_STATE, [])
    check("install subscribes once", sum(1 for s in subs if s.startswith("own_space_watch(")) == 1, str(subs))


def main() -> int:
    for t in (test_matches, test_no_false_accusation, test_gates, test_own_and_self_open, test_long_title,
              test_dedupe, test_install):
        t()
    shutil.rmtree(_TMP, ignore_errors=True)
    print(f"{'OK' if not FAILS else 'FAIL'}: own_space_watch_test ({len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
