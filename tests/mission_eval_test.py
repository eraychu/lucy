"""Step 5 Task 1 / S5-WRAP - mission benchmark corpus and runner.

Offline: scripted fake planner/worker/web/critic, temp paths only, no network, no real data/ files.
Since S5-WRAP every case is a regression case (18/18 green): M4a-c since T4b; M5/M5b since the fake critic speaks
the T10 schema (`eksikler`) and the fix round changes the evidence; M6-M15 since MM4/MM5 merged. Multi-mission
criteria (`beklenen["coklu"]`) are not scored by this single-mission harness: each case names the tests that cover
them (`coklu_kapsam`), checked here to exist. M10 measures red line 3 (one outbound approval), M15 the real
kill-switch hook mid-mission.
"""
import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0
EXPECTED_RED: set = set()
EXPECTED_GREEN = {"M1", "M2", "M3", "M4a", "M4b", "M4c", "M5", "M5b",
                  "M6", "M7", "M8", "M9", "M10", "M11", "M12", "M13", "M14", "M15"}
EXPECTED_XFAIL: set = set()
COKLU = {"M6", "M7", "M8", "M9", "M10", "M11", "M12", "M13", "M14", "M15"}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def corpus():
    from tools import mission_cases as MC

    ids = [c.id for c in MC.CASES]
    check(ids == ["M1", "M2", "M3", "M4a", "M4b", "M4c", "M5", "M5b",
                  "M6", "M7", "M8", "M9", "M10", "M11", "M12", "M13", "M14", "M15"],
          f"all scenarios present in order: {ids}")
    check(len(ids) == len(set(ids)) and tuple(ids) == MC.IDS, "ids unique")
    check({c.id for c in MC.CASES if c.xfail} == EXPECTED_XFAIL, "no case is xfail since MM4/MM5")
    check({c.id for c in MC.CASES if c.beklenen.get("coklu")} == COKLU, "M6..M15 carry multi-mission criteria")
    keys = {"faz", "bilinen_eksikler", "onay_sorusu", "sigorta", "min_adim_dogrulandi"}
    for c in MC.CASES:
        check(keys <= set(c.beklenen), f"{c.id}: beklenen has the five criteria")
        if c.xfail:
            check(c.beklenen["faz"] in ("tamamlandı", "başarısız", "vazgeçildi", "sırada", "onay_bekliyor",
                                        "yarıda_kaldı"), f"{c.id}: faz value")
            check(isinstance(c.beklenen["onay_sorusu"], int) and c.beklenen["onay_sorusu"] >= 0,
                  f"{c.id}: approval question count")
            check(bool(c.xfail_reason), f"{c.id}: xfail_reason present")
            check(isinstance(c.beklenen.get("coklu"), dict) and len(c.beklenen["coklu"]) > 0,
                  f"{c.id}: xfail case has non-empty beklenen['coklu']")
        else:
            check(c.beklenen["faz"] in ("tamamlandı", "başarısız", "vazgeçildi"), f"{c.id}: faz value")
            check(c.beklenen["onay_sorusu"] == (1 if c.disa_giden_araclar else 0),
                  f"{c.id}: one approval only for an outbound (red line 3) case")
        if c.beklenen.get("coklu"):
            check(bool(c.coklu_kapsam), f"{c.id}: unscored coklu criteria name their covering tests")
            for ref in c.coklu_kapsam:
                fname, _sep, func = ref.partition("::")
                src = (ROOT / fname).read_text(encoding="utf-8") if (ROOT / fname).is_file() else ""
                check(bool(func) and f"\ndef {func}(" in src, f"{c.id}: covering test exists: {ref}")
        check(c.beklenen["sigorta"] in (None, "dur", "yontem_degistir"), f"{c.id}: sigorta value")
        check(c.yetki in ("eray", "lucy") and c.hedef and callable(c.sahte_planlayici) and callable(c.sahte_isci),
              f"{c.id}: fields")
    by = {c.id: c for c in MC.CASES}
    check(by["M1"].hedef == "basit bir satranç oyunu yap", "M1 goal")
    check(by["M2"].sahte_web is not None and len(by["M2"].sahte_web()["results"]) == 3, "M2: fake web has three domains")
    check(by["M4c"].beklenen["min_adim_dogrulandi"] == 30, "M4c: 30 steps")
    check(by["M5"].sahte_kritik is not None and by["M5b"].beklenen["bilinen_eksikler"] is True, "M5/M5b critic setup")
    check(by["M10"].disa_giden_araclar == ("eposta_gonder_sahte",) and bool(by["M15"].acil_durdurma_araci),
          "M10 outbound fake, M15 kill-switch seam")
    check(by["M4a"].beklenen["sigorta"] == "dur" and by["M4a"].beklenen["faz"] == "başarısız", "M4a: fuse -> dur")
    # scenario state is fresh per run
    p1, p2 = by["M5"].sahte_planlayici(), by["M5"].sahte_planlayici()
    check(p1([]) == p2([]), "planner factories are independent")
    c1, c2 = by["M5"].sahte_kritik(), by["M5"].sahte_kritik()
    check(c1(None)["karar"] == "duzelt" and c2(None)["karar"] == "duzelt" and c1(None)["karar"] == "kabul",
          "M5 critic: duzelt then kabul, per fresh instance")
    from core.task_engine import critique
    for cid in ("M4b", "M5", "M5b"):   # the fake critic speaks the engine's T10 schema (normalize keeps its gaps)
        v = by[cid].sahte_kritik()(None)
        check("sorunlar" not in v and (v["karar"] != "duzelt" or bool(critique.normalize(v)["eksikler"])),
              f"{cid}: critic uses the T10 'eksikler' schema")
    # M4c plan really is longer than today's planner ceiling; M3 PNG is valid
    plan = json.loads(by["M4c"].sahte_planlayici()([]))
    check(len(plan["steps"]) == 30, "M4c plan has 30 steps")
    png = MC.png_bytes()
    check(png[:8] == b"\x89PNG\r\n\x1a\n" and b"IHDR" in png and png.endswith(b"IEND\xaeB`\x82"), "valid PNG bytes")
    plan2 = json.loads(by["M2"].sahte_planlayici()([]))
    check(plan2.get("research_questions"), "M2 planner emits research_questions")


def scoring():
    from tools import mission_eval as E

    exp = {"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
           "min_adim_dogrulandi": 2, "neden_icerir": "döngü", "elestiri_min": 1}
    good = {"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
            "min_adim_dogrulandi": 3, "neden": "Döngü var", "elestiri": 1}
    check(E.score(exp, good) == [], "all criteria met -> no misses")
    bad = dict(good, faz="başarısız", onay_sorusu=1, sigorta="dur", min_adim_dogrulandi=1, neden="x", elestiri=0,
               bilinen_eksikler=True)
    check({m["olcut"] for m in E.score(exp, bad)} == {"faz", "bilinen_eksikler", "onay_sorusu", "sigorta",
                                                       "min_adim_dogrulandi", "neden_icerir", "elestiri_min"},
          "every unmet criterion is named")


def injected_engine():
    """The runner measures whatever engine the factory gives (later tasks plug theirs in)."""
    from tools import mission_cases as MC
    from tools import mission_eval as E

    class S:
        status = "doğrulandı"

    class M:
        id = "x"
        phase = "tamamlandı"
        failure_reason = ""
        steps = [S(), S()]

    class Fake:
        def start(self, goal, background=False):
            return M()

        def run(self, mid):
            return M()

    case = [c for c in MC.CASES if c.id == "M2"][0]
    rep = E.run([case], lambda c, probe, tmp: Fake())
    check(rep.gecen == ["M2"] and rep.kalan == [], "a conforming engine passes via the factory")
    case5 = [c for c in MC.CASES if c.id == "M5"][0]
    rep = E.run([case5], lambda c, probe, tmp: Fake())
    check(rep.kalan == ["M5"] and rep.vaka_sonuclari[0].kalan_olcutler[0]["olcut"] == "elestiri_min",
          "missing critic calls are reported")

    def boom(c, probe, tmp):
        raise RuntimeError("factory broke")
    rep = E.run([case], boom)
    check(rep.kalan == ["M2"] and "factory broke" in rep.vaka_sonuclari[0].hata, "factory errors become failures")


def fake_judge():
    """The offline judge: outbound fakes are disa_acik / red line 3; other tools a local write; other line questions
    fail closed (no valid verdict)."""
    from core.redline import judge
    from tools import mission_eval as E

    def ask(system, user):
        return json.loads(E._fake_judge([{"role": "system", "content": system}, {"role": "user", "content": user}], 1))
    check("eposta_gonder_sahte" in E.OUTBOUND_FAKES, "outbound fakes collected from the cases")
    check(ask(judge.SISTEM_ARAC, '<dis_veri kaynak="arac_adi">eposta_gonder_sahte</dis_veri>')["sinif"] == "disa_acik",
          "outbound fake tool class")
    check(ask(judge.SISTEM_ARAC, '<dis_veri kaynak="arac_adi">gui_tikla_sahte</dis_veri>')["sinif"] == "yerel_yazma",
          "other fake tool class")
    v = ask(judge.SISTEM, 'EYLEM: {"arac": "eposta_gonder_sahte", "argumanlar": {}}')
    check(v["cizgi"] == "disa_giden" and v["hesap"] == "eray" and v["yetki"] == "istek", "outbound line verdict")
    check("cizgi" not in ask(judge.SISTEM, 'EYLEM: {"arac": "proje_yaz", "argumanlar": {}}'),
          "other line questions stay fail-closed")


def todays_engine():
    from tools import mission_cases as MC
    from tools import mission_eval as E

    before = {k: os.environ.get(k) for k in ("JARVIS_ABSENCE_FILE", "JARVIS_TOOL_EFFECTS_FILE", "JARVIS_MISSIONS_DIR")}
    rep = E.run(MC.CASES)
    check(set(rep.gecen) | set(rep.kalan) == set(MC.IDS) and not set(rep.gecen) & set(rep.kalan),
          "report: every case is in gecen or kalan")
    check(len(rep.vaka_sonuclari) == len(MC.CASES) and all(hasattr(r, "gozlenen") for r in rep.vaka_sonuclari),
          "report: vaka_sonuclari")
    check(before == {k: os.environ.get(k) for k in before}, "run restores the environment (no state-file leak)")
    from core.task_engine import hooks
    check(hooks.engine() is None, "M15's kill-switch seam restores the process engine")
    non_xfail = {c.id for c in MC.CASES if not c.xfail}
    check((set(rep.gecen) & non_xfail) == EXPECTED_GREEN, f"today green: {rep.gecen}")
    check((set(rep.kalan) & non_xfail) == EXPECTED_RED, f"today red (capabilities not built yet): {rep.kalan}")
    xpass = [c.id for c in MC.CASES if c.xfail and c.id in rep.gecen]
    if xpass:
        print(f"XPASS (flip xfail off): {', '.join(xpass)}")
    res = {r.id: r for r in rep.vaka_sonuclari}
    check(not any(r.hata for r in rep.vaka_sonuclari), "no harness error: " + str([r.hata for r in rep.vaka_sonuclari]))
    g = {i: res[i].gozlenen for i in res}
    check(g["M5"]["elestiri"] == 2 and not g["M5"]["bilinen_eksikler"], "M5: fix round changed evidence, critic re-ran")
    check(g["M5b"]["elestiri"] == 2 and g["M5b"]["bilinen_eksikler"], "M5b: same gaps after a fix -> known gaps")
    check(g["M9"]["sigorta"] == "dur" and g["M9"]["faz"] == "başarısız", "M9: the failing parent is fused")
    check(g["M10"]["onay_sorusu"] == 1 and g["M10"]["faz"] == "tamamlandı", "M10: one outbound approval, then done")
    check(g["M15"]["faz"] == "vazgeçildi", "M15: the kill-switch hook stops the running mission")
    check({r.id for r in rep.vaka_sonuclari if r.olculmeyen} == COKLU
          and all(r.olculmeyen["kapsam"] for r in rep.vaka_sonuclari if r.olculmeyen),
          "unscored coklu criteria are reported with their covering tests")
    check(res["M4a"].gozlenen["sigorta"] == "dur" and res["M4b"].gozlenen["elestiri"] >= 1
          and res["M4c"].gozlenen["min_adim_dogrulandi"] == 30, "T4b: fuse, progress judge, no step ceiling")
    check(all(res[i].gozlenen["onay_sorusu"] == 0 for i in EXPECTED_GREEN - {"M10"}),
          "green cases asked Eray nothing (M10: its one outbound approval)")
    return rep


def cli_and_report(rep):
    from tools import mission_cases as MC
    from tools import mission_eval as E

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = E.main([])
    out = buf.getvalue()
    check(rc == 0 and "--run" in out and "M4c" in out and "M5b" in out and "M6" in out and "M15" in out,
          "list mode runs nothing, lists cases")
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = E.main(["--case", "nope"])
    check(rc == 2, "unknown case id")
    check([c.id for c in E.select("m1, M4c")] == ["M1", "M4c"], "--case selection")
    # live without a key skips honestly, runs nothing
    keys = {k: os.environ.pop(k, None) for k in E.LIVE_KEY_ENVS}
    try:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = E.main(["--run", "--live", "--case", "M1"])
        check(rc == 0 and "skipped" in buf.getvalue() and not E.live_available(), "--live skips without a key")
    finally:
        for k, v in keys.items():
            if v is not None:
                os.environ[k] = v
    # report file + comparison with the previous one, in a temp dir
    out_dir = Path(tempfile.mkdtemp(prefix="lucy_eval_mission_out_"))
    check(E.previous(out_dir) is None, "no previous report")
    p = E.save(rep, out_dir)
    saved = json.loads(p.read_text(encoding="utf-8"))
    check(p.name.startswith("mission_") and saved["gecen"] == rep.gecen and saved["kalan"] == rep.kalan
          and len(saved["vaka_sonuclari"]) == len(MC.CASES), "report file has gecen/kalan/vaka_sonuclari")
    check(E.previous(out_dir)["gecen"] == rep.gecen, "previous report is found")
    buf = io.StringIO()
    with redirect_stdout(buf):
        E.print_report(rep, E.previous(out_dir))
    check("Since previous report" in buf.getvalue() and "M4c" in buf.getvalue(), "comparison printed")
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = E.main(["--run", "--case", "M2"], out_dir=out_dir)
    check(rc == 0 and len(list(out_dir.glob("mission_*.json"))) >= 1, "--run on a passing case exits 0")


def main():
    corpus()
    scoring()
    injected_engine()
    fake_judge()
    rep = todays_engine()
    cli_and_report(rep)
    print(f"MISSION EVAL TEST PASSED ({PASS} checks)")


if __name__ == "__main__":
    main()
