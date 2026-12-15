"""core/mind/own_works.py + autonomy.own_goal (one mind, ADR-065): her own goals in her own space.

- `autonomy.own_goal` (her life loop's `is basla`): G-SEC off -> refused with the reason; on -> the job starts with
  its mission folder preset inside `Lucy Eserleri` (status `bitmedi`; OZERK_IS `bitti` + verified phase -> `bitti`,
  failed -> stays `bitmedi`); a running job of the same page is not started twice; `drop_page` (her `is birak`) stops
  it, not as a refusal.
- A non-own work passes no workspace (old engine signature still works); no own space -> no start; the empty folder
  of a job that never started goes.
- `hatiralar.since`: created >= t0 only, oldest first, read-only.
Offline: temp dirs, temp DB, fake engine; the real %LOCALAPPDATA%\\Lucy is never touched.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="own_works_test_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
import config.settings  # noqa: E402,F401  (.env loads with override=True: env below is written AFTER it)

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
for _k, _v in {"JARVIS_LIFE_FILE": "life.json", "JARVIS_WILL_FILE": "will.json", "JARVIS_RAPPORT_FILE": "rapport.json",
               "JARVIS_COMMITMENTS_FILE": "commitments.json", "JARVIS_ABSENCE_FILE": "absence.json",
               "JARVIS_ACTIVITY_FILE": "activity.json", "JARVIS_LUCY_STATE_FILE": "lucy_state.json",
               "JARVIS_MISSIONS_DIR": "missions", "JARVIS_DB_PATH": "t.db",
               "JARVIS_LUCY_ALAN_DIR": "alan", "JARVIS_LUCY_ALAN_INDEX": "idx/lucy_alan_index.json"}.items():
    os.environ[_k] = str(TMP / _v)
(TMP / "alan").mkdir()
os.environ.pop("JARVIS_OZERKLIK_ENABLED", None)   # G-SEC default (off); turned on only inside `gsec()`
os.environ.pop("JARVIS_ALAN_V1", None)

from soul import mood as _mood  # noqa: E402

_mood.MOOD_PATH = TMP / "mood.json"
_mood._STATE = None
_mood._STATE_PATH = None

from core import own_space  # noqa: E402
from core.mind import autonomy, commitments, life, own_works as OF, will  # noqa: E402
from core.redline import paths  # noqa: E402

commitments.reset_for_tests(str(TMP / "commitments.json"))
REAL_LUCY = str(paths.real_roots()["lucy_alani"])
REAL_EXISTED = os.path.exists(REAL_LUCY)
PASS = 0
T0 = time.time()


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _guard():
    tmp = TMP.resolve()
    for name, p in (("life", life.STORE), ("will", will.STORE), ("mood", _mood.MOOD_PATH),
                    ("commitments", commitments.STORE), ("alan", own_space.root()), ("index", own_space.index_path())):
        if p is None or tmp not in Path(p).resolve().parents:
            raise SystemExit(f"ABORT: {name} store not under temp dir: {p}")


_guard()


class gsec:
    """G-SEC on for this block only (process env; defaults stay off)."""
    KEYS = {"JARVIS_OZERKLIK_ENABLED": "1", "JARVIS_TASK_ENGINE_ENABLED": "1", "JARVIS_KIRMIZI_CIZGI_V1": "1"}

    def __enter__(self):
        self.old = {k: os.environ.get(k) for k in self.KEYS}
        os.environ.update(self.KEYS)

    def __exit__(self, *exc):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class FakeEngine:
    def __init__(self, accepts_workspace=True):
        self.started: list = []
        self.missions: dict = {}
        self.accepts = accepts_workspace

    def start(self, goal, task_id="", background=True, yetki=None, **kw):
        if kw and not self.accepts:
            raise TypeError("unexpected kwargs")
        mid = f"F{len(self.started) + 1}"
        m = SimpleNamespace(id=mid, goal=goal, phase="yürütülüyor", active=True, workspace=kw.get("workspace", ""),
                            evidence=[], summary="", failure_reason="", bekleyen_onaylar=[], updated=time.time(),
                            yetki=yetki)
        self.started.append({"goal": goal, "kw": dict(kw)})
        self.missions[mid] = m
        return m

    def get(self, mid):
        return self.missions.get(mid)

    def cancel(self, mid, neden=""):
        m = self.missions.get(mid)
        if m is not None:
            m.phase, m.active = "vazgeçildi", False
        return True


def _fresh():
    import shutil

    from core import presence

    OF.install()
    life.reset_for_tests(str(TMP / "life.json"))
    will.reset_for_tests(str(TMP / "will.json"))
    commitments.reset_for_tests(str(TMP / "commitments.json"))
    autonomy.reset_for_tests()
    presence.reset_for_tests()
    r = TMP / "alan"
    shutil.rmtree(r, ignore_errors=True)
    r.mkdir()
    own_space.index_path().unlink(missing_ok=True)
    own_space._reset_for_tests()
    _guard()


# ---------------------------------------------------------------- tests


def test_autonomy_presets_workspace():
    _fresh()
    eng = FakeEngine()
    autonomy.set_engine(eng)
    with gsec(), patch.object(autonomy, "_varlik", lambda: "away"), patch.object(autonomy, "_acil_durdurma", lambda: False):
        d = will.desire("bir şey üretmek", 0.9, kaynak=OF.KAYNAK_ESER, is_tanimi="bir şey üretmek — kendi alanında bir eser")
        mid = autonomy.start({"id": d["id"]})
        check(bool(mid), "own work started while away")
        ws = eng.started[-1]["kw"].get("workspace", "")
        w = own_space.works_dir()
        check(ws and Path(ws).parent == w and Path(ws).name.startswith(own_space.ESER_ONEKI),
              f"mission folder preset inside Lucy Eserleri: {ws}")
        ad = Path(ws).name
        check(own_space.index()["eserler"][ad]["durum"] == "bitmedi", "new work is bitmedi")
        OF._on_ozerk_is(durum="basladi", gorev=mid)
        check(own_space.index()["eserler"][ad]["gorev"] == mid, "basladi -> mission id recorded")
        eng.missions[mid].phase = "tamamlandı"
        OF._on_ozerk_is(durum="bitti", gorev=mid)
        check(own_space.index()["eserler"][ad]["durum"] == "bitti", "verified end -> bitti")
        # a failed work stays bitmedi
        d2 = will.desire("başka bir eser üretmek", 0.9, kaynak=OF.KAYNAK_ESER, is_tanimi="başka bir eser")
        mid2 = autonomy.start({"id": d2["id"]})
        ad2 = Path(eng.started[-1]["kw"]["workspace"]).name
        check(ad2 != ad, "second work gets its own folder")
        eng.missions[mid2].phase = "başarısız"
        OF._on_ozerk_is(durum="bitti", gorev=mid2)
        check(own_space.index()["eserler"][ad2]["durum"] == "bitmedi", "failed -> stays bitmedi")
        # archive work: the archive folder itself
        d3 = will.desire("arşivini düzenlemek", 0.9, kaynak=OF.KAYNAK_ARSIV, is_tanimi="arşiv — kendi alanında")
        autonomy.start({"id": d3["id"]})
        check(Path(eng.started[-1]["kw"]["workspace"]) == own_space.archive_dir(), "archive work -> Lucy Arşivi")
        # a non-own work passes no workspace (old engine signature)
        old = FakeEngine(accepts_workspace=False)
        autonomy.set_engine(old)
        d4 = will.desire("yılan oyunu yazmak", 0.9, kaynak="ic_ses", is_tanimi="yılan oyunu")
        check(bool(autonomy.start({"id": d4["id"]})) and old.started[-1]["kw"] == {}, "non-own work: no workspace kw")
        # no own space -> no start, no engine call
        autonomy.set_engine(eng)
        n = len(eng.started)
        d5 = will.desire("bir şiir üretmek", 0.9, kaynak=OF.KAYNAK_ESER, is_tanimi="şiir")
        with patch.object(own_space, "root", lambda: None):
            check(autonomy.start({"id": d5["id"]}) is None and len(eng.started) == n, "no own space -> not started")
        # the desire closed at the start (race): mission cancelled and its empty folder goes too
        d6 = will.desire("bir masal üretmek", 0.9, kaynak=OF.KAYNAK_ESER, is_tanimi="masal")
        with patch.object(will, "note_started", lambda *a, **k: False):
            check(autonomy.start({"id": d6["id"]}) is None, "race -> not started")
        ws6 = eng.started[-1]["kw"].get("workspace", "")
        check(bool(ws6) and not os.path.exists(ws6), "race -> empty own-space folder removed")
    check(not autonomy.enabled(), "G-SEC back off")
    autonomy.set_engine(None)


def test_discard_only_empty():
    _fresh()
    with gsec():
        ws = OF.mission_workspace(OF.KAYNAK_ESER, "deneme", now=T0)
        check(bool(ws) and os.path.isdir(ws), "folder made")
        (Path(ws) / "siir.md").write_text("x", encoding="utf-8")
        OF.discard_workspace(ws)
        check(os.path.isdir(ws), "non-empty folder kept")
        ws2 = OF.mission_workspace(OF.KAYNAK_ESER, "deneme", now=T0)
        check(ws2 != ws, "collision -> suffixed name")
        OF.discard_workspace(ws2)
        check(not os.path.exists(ws2), "empty unused folder removed")
        OF.discard_workspace(str(own_space.archive_dir(create=True)))
        check(own_space.archive_dir().is_dir(), "archive folder never removed")
    check(OF.mission_workspace("yasam", "x") == "", "non-own kaynak -> no folder")


def test_hatiralar_since():
    from memory import hatiralar

    a = hatiralar.add("eski anı", [], {}, 0.5, "test", "test:eski", now=T0 - 86400)
    b = hatiralar.add("bugünkü anı", [], {}, 0.5, "test", "test:bugun", now=T0)
    check(bool(a) and bool(b), "memories stored in the temp DB")
    got = hatiralar.since(T0 - 10, 10)
    check([g["ozet"] for g in got] == ["bugünkü anı"], f"since: created >= t0 only {got}")
    check(hatiralar.since(T0 - 2 * 86400, 1)[0]["ozet"] == "eski anı", "oldest first, bounded")
    check(hatiralar.since(T0, 0) == [], "n=0 -> empty")


def test_own_goal():
    _fresh()
    eng = FakeEngine()
    autonomy.set_engine(eng)
    ok, why = autonomy.own_goal("Rüzgar türbinleri", "türbinler hakkında bir not yaz")
    check(not ok and "kapalı" in why and not eng.started, f"G-SEC off -> refused, said honestly: {why}")
    with gsec(), patch.object(autonomy, "_acil_durdurma", lambda: False):
        ok, why = autonomy.own_goal("Rüzgar türbinleri", "türbinler hakkında kısa bir not yaz",
                                    olcut="not dosyası var ve 3 kaynak içeriyor", ilk_adim="kaynak ara")
        check(ok and len(eng.started) == 1, f"G-SEC on -> her goal starts (Eray present: own space never waits): {why}")
        goal = eng.started[-1]["goal"]
        check("Başarı ölçütü: not dosyası var" in goal and "İlk adım: kaynak ara" in goal,
              f"her criterion and first step reach the planner: {goal}")
        ws = eng.started[-1]["kw"].get("workspace", "")
        check(ws and Path(ws).parent == own_space.works_dir(), f"mission folder inside Lucy Eserleri: {ws}")
        run = will.running_work()
        check(run and autonomy.page_of(run[0]) == "Rüzgar türbinleri", "the job is recorded under its notebook page")
        ok2, why2 = autonomy.own_goal("Rüzgar türbinleri", "yeniden başla")
        check(not ok2 and "zaten sürüyor" in why2 and len(eng.started) == 1, f"no second job for a page: {why2}")
        ok3, why3 = autonomy.drop_page("Rüzgar türbinleri", "başka bir yol deneyeceğim")
        check(ok3 and eng.missions[run[0]["gorev"]].phase == "vazgeçildi", f"her `birak` stops the job: {why3}")
        check(not autonomy.drop_page("Rüzgar türbinleri")[0], "nothing running for that page any more")
        rec = next(r for r in will._S["istekler"] if r.id == run[0]["id"])
        check(not rec.reddedildi, "her own stop is not a refusal")
    autonomy.set_engine(None)


def test_own_goal_resumes_unfinished():
    """2026-11-29 (M63 -> M64): deciding `is` for a page whose own mission was cut resumes THAT mission; the identity
    is the wish record the mission's authority points to, not text similarity."""
    _fresh()
    eng = FakeEngine()
    autonomy.set_engine(eng)
    resumed: list = []

    def surdur(m):
        resumed.append(m.id)
        m.phase, m.active = "yürütülüyor", True
        return True

    with gsec(), patch.object(autonomy, "_acil_durdurma", lambda: False), patch.object(autonomy, "_surdur", surdur):
        ok, _why = autonomy.own_goal("Rüzgar türbinleri", "türbinler hakkında kısa bir not yaz")
        mid = will.running_work()[0]["gorev"]
        m = eng.missions[mid]
        m.phase, m.active = "yarıda_kaldı", False   # cut (restart / budget pause / parked for Eray)
        autonomy.sweep()
        check(ok and not will.running_work(), "the cut mission closed its wish record on evidence")
        ok2, why2 = autonomy.own_goal("Rüzgar türbinleri", "kaldığım yerden devam")
        check(ok2 and "kaldığın yerden" in why2 and resumed == [mid] and len(eng.started) == 1,
              f"same page -> her unfinished mission resumes, no copy: {why2} {resumed} {len(eng.started)}")
        run = will.running_work()
        check(run and run[0]["gorev"] == mid and commitments.own_job(mid), "wish and ledger follow the same mission")
        ok3, why3 = autonomy.own_goal("Rüzgar türbinleri", "bir daha")
        check(not ok3 and "zaten sürüyor" in why3, f"running again -> not started twice: {why3}")
        ok4, _w4 = autonomy.own_goal("Deniz fenerleri", "fenerler hakkında bir not yaz")
        check(ok4 and len(eng.started) == 2, "another page is another job")
        # her finished mission is not resumed: a new wish of that page starts a new job
        m2 = eng.missions[next(r["gorev"] for r in will.running_work() if r["gorev"] != mid)]
        m2.phase, m2.active = "tamamlandı", False
        autonomy.sweep()
        ok5, _w5 = autonomy.own_goal("Deniz fenerleri", "ikinci bir not")
        check(ok5 and len(eng.started) == 3, "a finished job is not resumed")
    autonomy.set_engine(None)


def test_source_audit():
    import re

    src = (ROOT / "core" / "mind" / "own_works.py").read_text(encoding="utf-8")
    check(not re.search(r"per_hour|min_gap|cooldown|time\.sleep|ozerklik\.enabled\s*=", src),
          "no behavioural clocks / quotas / flag flips")
    check("core.redline import" not in src.replace("core.redline.icerik import sar", ""), "no red-line import")


def main():
    for fn in (test_autonomy_presets_workspace, test_discard_only_empty, test_own_goal,
               test_own_goal_resumes_unfinished, test_hatiralar_since, test_source_audit):
        fn()
    check(os.path.exists(REAL_LUCY) == REAL_EXISTED, "real %LOCALAPPDATA%\\Lucy untouched")
    print(f"own_works_test: {PASS} checks passed")


if __name__ == "__main__":
    main()
