"""Focused checks for the active + recent mission window in hooks.list_lines and mission_records_context."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class FakeMission:
    def __init__(self, mid, phase, goal="hedef", progress="ilerliyor"):
        self.id = mid
        self.phase = phase
        self.goal = goal
        self._progress = progress

    def progress_line(self):
        return self._progress


class FakeEngine:
    def __init__(self, missions):
        self._missions = dict(missions)
        self.gets = []

    def get(self, mid):
        self.gets.append(mid)
        return self._missions.get(mid)


def item(i, gid, status="çalışıyor", goal=None):
    return {"id": f"is{i}", "gorev_id": gid, "status": status, "goal": goal or f"hedef {i}"}


def line_ids(lines):
    return [line.split()[1] for line in lines]


def active_plus_recent_window():
    from core.task_engine import hooks

    items = [
        item(0, "M1", status="durduruldu"),                        # old active (STOPPED after restart)
        item(1, "M2", status="yapıldı"),                           # old archived passive
        item(2, "M3", status="durduruldu"),                        # old cut inactive
        item(3, "M4", status="durduruldu"),                        # old paused active (kept by Eray)
        item(4, "M5", status="yapıldı"),
        item(5, "M6", status="çalışıyor"),                         # old active
        item(6, "M7", status="vazgeçildi"),
        item(7, "M8", status="başarısız"),
        item(8, "M9", status="yapıldı"),
        item(9, "M10", status="yapıldı"),
        item(10, "M11", status="yapıldı"),
        item(11, "M12", status="yapıldı"),                         # recent closed
        item(12, "M13", status="çalışıyor"),                       # recent active
        item(13, "M14", status="başarısız"),                       # recent closed
    ]
    missions = {
        "M1": FakeMission("M1", "yürütülüyor", progress="eski ama canlı"),
        "M2": FakeMission("M2", "tamamlandı"),
        "M3": FakeMission("M3", "yarıda_kaldı"),
        "M4": FakeMission("M4", "duraklatıldı"),
        "M5": FakeMission("M5", "tamamlandı"),
        "M6": FakeMission("M6", "yürütülüyor"),
        "M7": FakeMission("M7", "vazgeçildi"),
        "M8": FakeMission("M8", "başarısız"),
        "M9": FakeMission("M9", "tamamlandı"),
        "M10": FakeMission("M10", "tamamlandı"),
        "M11": FakeMission("M11", "tamamlandı"),
        "M12": FakeMission("M12", "tamamlandı"),
        "M13": FakeMission("M13", "yürütülüyor"),
        "M14": FakeMission("M14", "başarısız"),
    }
    engine = FakeEngine(missions)
    old_engine = hooks._S["engine"]
    try:
        hooks._S["engine"] = engine
        with _mission_items(items):
            lines = hooks.list_lines(last=3)
        check(line_ids(lines) == ["M1", "M4", "M6", "M12", "M13", "M14"],
              f"old active + newest 3, in ledger order and without duplicates: {line_ids(lines)}")
        check(lines[0] == "- M1 (iş is0) [yürütülüyor] hedef 0 :: eski ama canlı",
              f"line shape preserved: {lines[0]}")
        check("M3" not in line_ids(lines), "old inactive mission stays out even when its row is recent enough")
        check(lines.count("- M13 (iş is12) [yürütülüyor] hedef 12 :: ilerliyor") == 1,
              "active mission inside the recent window is emitted once")
        for gid in ("M2", "M5", "M7", "M8", "M9", "M10", "M11"):
            check(gid not in engine.gets, f"old retired ledger row {gid} is skipped without loading the archive")
        for gid in ("M1", "M4", "M6", "M12", "M13", "M14"):
            check(gid in engine.gets, f"loaded mission {gid} was resolved from the engine")
    finally:
        hooks._S["engine"] = old_engine


def default_window_zero_and_duplicates():
    from core.task_engine import hooks

    items = [item(0, "M1", status="durduruldu"), item(1, "M2", status="yapıldı")]
    items.extend(item(i, f"M{i + 1}", status="yapıldı") for i in range(2, 12))
    missions = {"M1": FakeMission("M1", "yürütülüyor")}
    missions.update({f"M{i}": FakeMission(f"M{i}", "tamamlandı") for i in range(3, 13)})
    engine = FakeEngine(missions)
    old_engine = hooks._S["engine"]
    try:
        hooks._S["engine"] = engine
        with _mission_items(items):
            default = hooks.list_lines()
            zero = hooks.list_lines(last=0)
        check(line_ids(default) == ["M1"] + [f"M{i}" for i in range(3, 13)],
              f"default last=10 keeps active + newest 10: {line_ids(default)}")
        check("M2" not in engine.gets, "old archived row under the default window is not loaded")
        check(line_ids(zero) == ["M1"], f"last=0 keeps every active mission and no recent rows: {line_ids(zero)}")

        dup_items = [item(0, "D1", status="çalışıyor"), item(1, "D1", status="çalışıyor")]
        dup_engine = FakeEngine({"D1": FakeMission("D1", "yürütülüyor")})
        hooks._S["engine"] = dup_engine
        with _mission_items(dup_items):
            dup = hooks.list_lines(last=2)
        check(line_ids(dup) == ["D1"], f"duplicate ledger rows collapse to one line: {line_ids(dup)}")
        check(dup_engine.gets == ["D1"], f"duplicate ledger rows load once: {dup_engine.gets}")
    finally:
        hooks._S["engine"] = old_engine


def archived_row_skips_missing_live_file():
    from core.task_engine import hooks

    class MissingLiveEngine(FakeEngine):
        def __init__(self, missions):
            super().__init__(missions)
            self._live = {}
            self.store = type("S", (), {"_path": lambda self, mid: ROOT / "__no_live__" / f"{mid}.json"})()

    items = [item(0, "OLD", status="durduruldu"), item(1, "ACT", status="yapıldı")]
    engine = MissingLiveEngine({
        "OLD": FakeMission("OLD", "tamamlandı"),
        "ACT": FakeMission("ACT", "tamamlandı"),
    })
    old_engine = hooks._S["engine"]
    try:
        hooks._S["engine"] = engine
        with _mission_items(items):
            lines = hooks.list_lines(last=1)
        check(line_ids(lines) == ["ACT"], f"newest row still included: {line_ids(lines)}")
        check(engine.gets == ["ACT"], f"old row without a live file is not loaded from done/: {engine.gets}")
    finally:
        hooks._S["engine"] = old_engine


def known_live_active_mission_without_file_is_kept():
    from core.task_engine import hooks

    class KnownLiveEngine(FakeEngine):
        def __init__(self, missions):
            super().__init__(missions)
            self._live = {"LIVE": FakeMission("LIVE", "yürütülüyor", progress="canlı")}
            self.store = type("S", (), {"_path": lambda self, mid: ROOT / "__no_live__" / f"{mid}.json"})()

    items = [item(0, "LIVE", status="yapıldı"), item(1, "ACT", status="yapıldı")]
    engine = KnownLiveEngine({
        "LIVE": FakeMission("LIVE", "yürütülüyor", progress="canlı"),
        "ACT": FakeMission("ACT", "tamamlandı"),
    })
    old_engine = hooks._S["engine"]
    try:
        hooks._S["engine"] = engine
        with _mission_items(items):
            lines = hooks.list_lines(last=1)
        check(line_ids(lines) == ["LIVE", "ACT"],
              f"known live active mission is not skipped when its live file is missing: {line_ids(lines)}")
        check(engine.gets == ["LIVE", "ACT"], f"known live active row is resolved from the engine: {engine.gets}")
    finally:
        hooks._S["engine"] = old_engine


def mission_context_forwards_window_without_reslicing():
    from core import brain_context as B
    from core.task_engine import hooks

    original = hooks.list_lines
    try:
        rows = [f"- M{i} [yürütülüyor] hedef" for i in range(1, 5)]
        hooks.list_lines = lambda last=10: list(rows)
        out = B.mission_records_context(last=1)
        check(out.splitlines()[0] == "[GÖREV MOTORU İŞLERİ — kayıt]", "header preserved")
        check(all(row in out for row in rows),
              "zero-arg hook double works and the context applies no second slice")
        check(B.MISSION_RECORDS_NOTE in out, "mission note preserved")

        seen = []

        def with_last(last=10):
            seen.append(last)
            return ["- M7 [yürütülüyor] a", "- M8 [tamamlandı] b"]

        hooks.list_lines = with_last
        out2 = B.mission_records_context(last=4)
        check(seen == [4], f"last is forwarded to hooks.list_lines: {seen}")
        check("- M7 [yürütülüyor] a" in out2 and "- M8 [tamamlandı] b" in out2,
              "hook lines are emitted exactly as returned")

        hooks.list_lines = lambda last=10: []
        check(B.mission_records_context() == "", "no hook lines still yields no block")

        def boom(last=10):
            raise KeyError("bozuk")

        hooks.list_lines = boom
        check(B.mission_records_context() == "", "hook failures still yield no block")
    finally:
        hooks.list_lines = original


class _mission_items:
    def __init__(self, items):
        self.items = items
        self.original = None

    def __enter__(self):
        from core.mind import commitments

        self.original = commitments.mission_items
        commitments.mission_items = lambda: list(self.items)
        return self

    def __exit__(self, exc_type, exc, tb):
        from core.mind import commitments

        commitments.mission_items = self.original
        return False


def main():
    active_plus_recent_window()
    default_window_zero_and_duplicates()
    archived_row_skips_missing_live_file()
    known_live_active_mission_without_file_is_kept()
    mission_context_forwards_window_without_reslicing()
    print(f"OK — {PASS} checks")


if __name__ == "__main__":
    main()
