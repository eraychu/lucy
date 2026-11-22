"""Step 5 MM3: ResultDesk — mission results reach Eray at the right moment through the existing paths (no new voice).

Routing by fact: away -> one absence record; present + failure/need input -> urgent notifier (bg_events/VoiceGate);
present + routine done -> `haber` urge when it exists, else the notifier. Lucy's own missions and sub-agents skipped.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
os.environ.setdefault("JARVIS_MOVED_PATHS_FILE", str(Path(tempfile.mkdtemp(prefix="jarvis_moved_")) / "moved_paths.json"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _m(mid, phase, **kw):
    from core.task_engine.mission import Mission
    m = Mission(id=mid, goal=kw.pop("goal", "CSV'den grafik çıkar"), **kw)
    m.phase = phase
    m.failure_reason = "dosya bulunamadı"
    m.evidence = [{"check": "grafik var", "ok": True, "detail": "out.png"}]
    return m


class Rig:
    def __init__(self, away=False, haber=False):
        self.away = away
        self.notes, self.absence, self.fed, self.saved = [], [], [], []
        from core.task_engine.report import ResultDesk

        def feed(strength, reason):
            if haber:
                self.fed.append(strength)
            return haber
        self.desk = ResultDesk(notifier=self.notes.append, away=lambda: self.away,
                               absence_record=lambda *a: (self.absence.append(a), f"y-{len(self.absence)}")[1],
                               feed=feed, save=self.saved.append)


def test_routes():
    r = Rig()
    check(r.desk.on_finished(_m("M1", "başarısız")) == "acil", "present + failed -> urgent notifier")
    check(r.notes[-1]["urgent"] and r.notes[-1]["mission"] == "M1" and "tamamlanamadı" in r.notes[-1]["text"],
          f"failure payload on the existing notifier path: {r.notes}")
    check(r.desk.on_finished(_m("M2", "tamamlandı")) == "bildirim", "routine done, no haber channel -> notifier")
    check(not r.notes[-1]["urgent"] and r.notes[-1]["final"], "routine payload not urgent")
    check([x["mid"] for x in r.desk.untold()] == ["M1", "M2"], "urgent first in the untold view")

    r = Rig(haber=True)
    check(r.desk.on_finished(_m("M3", "tamamlandı", oncelik="hemen")) == "haber", "routine done -> haber urge")
    check(r.notes == [] and r.fed == [1.0], f"no notifier when the urge carries it; strength from importance: {r.fed}")
    check(r.desk.on_finished(_m("M4", "başarısız")) == "acil", "failure stays urgent even with haber")

    r = Rig(away=True)
    m = _m("M5", "tamamlandı")
    check(r.desk.on_finished(m) == "yokluk", "away -> absence record")
    a = r.absence[-1]
    check(a[0] == "is_sonucu" and a[3] == "M5" and a[4] is True and r.notes == [], f"one is_sonucu record: {a}")
    check(m.anlatildi and r.saved == [m] and r.desk.untold() == [], "handed to the return report: not told twice")
    check(r.desk.on_finished(m) == "", "an already handed result is not routed again")
    check(r.desk.on_milestone(_m("M6", "onay_bekliyor"), "need_input", "onay bekliyor") == "baglam"
          and len(r.absence) == 1, "away + need_input: no second absence record (tool_guard wrote onay_bekliyor)")


def test_skips():
    r = Rig()
    check(r.desk.on_finished(_m("L1", "tamamlandı", yetki={"kaynak": "lucy_hedefi"})) == "", "Lucy's own skipped")
    check(r.desk.on_finished(_m("A1", "tamamlandı", kind="alt", parent_id="R")) == "", "sub-agent skipped")
    check(r.desk.on_finished(_m("V1", "vazgeçildi")) == "", "Eray stopped it himself: nothing to tell")
    check(r.desk.on_milestone(_m("M1", "yürütülüyor"), "method", "yöntem") == "", "non-blocking milestone ignored")
    check(r.desk.on_milestone(_m("M1", "onay_bekliyor"), "need_input", "onay bekliyor") == "acil", "need_input urgent")
    check(r.notes and not r.notes[-1]["final"], "a milestone is not final")
    check(r.desk.mark_told("M1") and r.saved == [], "a told milestone does not set anlatildi")


def test_mark_told_and_recover():
    r = Rig()
    m = _m("M1", "tamamlandı")
    r.desk.on_finished(m)
    check(r.desk.mark_told("M1") and m.anlatildi and r.saved == [m], "told -> anlatildi persisted")
    check(not r.desk.mark_told("M1") and r.desk.untold() == [], "second mark is a no-op")
    r2 = Rig()
    told = _m("T1", "tamamlandı")
    told.anlatildi = True
    r2.desk.recover([_m("U1", "başarısız"), told, _m("L1", "tamamlandı", yetki={"kaynak": "lucy_hedefi"}),
                     _m("R1", "yürütülüyor")])
    check([x["mid"] for x in r2.desk.untold()] == ["U1"], f"recover rebuilds only untold Eray results: "
                                                          f"{r2.desk.untold()}")
    check(r2.absence == [] and len(r2.notes) == 1 and not r2.notes[0]["urgent"],
          f"no haber channel: offered once through the notifier, never as an interruption: {r2.notes}")
    r3 = Rig(haber=True)
    check(r3.desk.recover([_m("U2", "tamamlandı")]) == ["U2"] and r3.fed and r3.notes == [],
          "with haber: the urge is fed, nothing is pushed")
    check(r3.desk.untold()[0]["yol"] == "haber", "the recovered result waits for the haber advertiser")
    check(r3.desk.recover([_m("U2", "tamamlandı")]) == [] and len(r3.fed) == 1, "a second recover adds nothing")


def test_no_voice():
    import ast
    src = (ROOT / "core" / "task_engine" / "report.py").read_text(encoding="utf-8")
    names = {n.attr for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Attribute)}
    check(not names & {"speak", "listen_once", "converse"}, "desk adds no voice of its own")


def main():
    for fn in (test_routes, test_skips, test_mark_told_and_recover, test_no_voice):
        fn()
    print(f"RESULT DESK TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
