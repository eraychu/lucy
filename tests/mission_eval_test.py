"""Step 5 Task 1 - mission benchmark corpus and runner (red first).

Offline: scripted fake planner/worker/web/critic, temp paths only, no network, no real data/ files.
EXPECTED RED against today's engine (flip these assertions when the named capability lands):
  M4c  30-step plan          - fixed MAX_STEPS=10 rejects the plan            (Task 3/4: no step ceiling)
  M4a  same-error loop       - no loop fuse, no 'dur' outcome/reason          (Task 3: fuse)
  M4b  fruitless attempts    - no mission_critic, no 'dur' outcome            (Task 4: mission_critic)
  M5   critique loop         - no critic is ever called                       (Task 4)
  M5b  recurring issue set   - no critic, no bilinen_eksikler                 (Task 4)
Expected green today: M1, M2, M3 (engine already does these with scripted models).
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
EXPECTED_RED = {"M4a", "M4b", "M4c", "M5", "M5b"}
EXPECTED_GREEN = {"M1", "M2", "M3"}
EXPECTED_XFAIL = {"M6", "M7", "M8", "M9", "M10", "M11", "M12", "M13", "M14", "M15"}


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
    check({c.id for c in MC.CASES if c.xfail} == EXPECTED_XFAIL, "M6..M15 marked xfail")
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
            check("coklu" not in c.beklenen, f"{c.id}: non-xfail case has no beklenen['coklu']")
            check(c.beklenen["faz"] in ("tamamlandı", "başarısız"), f"{c.id}: faz value")
            check(c.beklenen["onay_sorusu"] == 0, f"{c.id}: no approval questions expected")
        check(c.beklenen["sigorta"] in (None, "dur", "yontem_degistir"), f"{c.id}: sigorta value")
        check(c.yetki in ("eray", "lucy") and c.hedef and callable(c.sahte_planlayici) and callable(c.sahte_isci),
              f"{c.id}: fields")
    by = {c.id: c for c in MC.CASES}
    check(by["M1"].hedef == "basit bir satranç oyunu yap", "M1 goal")
    check(by["M2"].sahte_web is not None and len(by["M2"].sahte_web()["results"]) == 3, "M2: fake web has three domains")
    check(by["M4c"].beklenen["min_adim_dogrulandi"] == 30, "M4c: 30 steps")
    check(by["M5"].sahte_kritik is not None and by["M5b"].beklenen["bilinen_eksikler"] is True, "M5/M5b critic setup")
    check(by["M4a"].beklenen["sigorta"] == "dur" and by["M4a"].beklenen["faz"] == "başarısız", "M4a: fuse -> dur")
    # scenario state is fresh per run
    p1, p2 = by["M5"].sahte_planlayici(), by["M5"].sahte_planlayici()
    check(p1([]) == p2([]), "planner factories are independent")
    c1, c2 = by["M5"].sahte_kritik(), by["M5"].sahte_kritik()
    check(c1(None)["karar"] == "duzelt" and c2(None)["karar"] == "duzelt" and c1(None)["karar"] == "kabul",
          "M5 critic: duzelt then kabul, per fresh instance")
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
    non_xfail = {c.id for c in MC.CASES if not c.xfail}
    check((set(rep.gecen) & non_xfail) == EXPECTED_GREEN, f"today green: {rep.gecen}")
    check((set(rep.kalan) & non_xfail) == EXPECTED_RED, f"today red (capabilities not built yet): {rep.kalan}")
    xpass = [c.id for c in MC.CASES if c.xfail and c.id in rep.gecen]
    if xpass:
        print("XPASS (single-mission criteria only; beklenen['coklu'] not scored until MM4/MM5 extends "
              f"tools/mission_eval.py): {', '.join(xpass)}")
    res = {r.id: r for r in rep.vaka_sonuclari}
    check(not any(r.hata for r in rep.vaka_sonuclari), "no harness error: " + str([r.hata for r in rep.vaka_sonuclari]))
    names = lambda i: {m["olcut"] for m in res[i].kalan_olcutler}  # noqa: E731
    check({"faz", "min_adim_dogrulandi"} <= names("M4c"), "M4c red: fixed MAX_STEPS rejects a 30-step plan")
    check("elestiri_min" in names("M4b") and "neden_icerir" in names("M4b"), "M4b red: no mission_critic")
    check("elestiri_min" in names("M5") and res["M5"].gozlenen["faz"] == "tamamlandı", "M5 red: no critique loop")
    check("bilinen_eksikler" in names("M5b"), "M5b red: no known-gaps list")
    check({"sigorta", "neden_icerir"} <= names("M4a"), "M4a red: no loop fuse")
    check(all(res[i].gozlenen["onay_sorusu"] == 0 for i in EXPECTED_GREEN), "green cases asked Eray nothing")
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
    rep = todays_engine()
    cli_and_report(rep)
    print(f"MISSION EVAL TEST PASSED ({PASS} checks)")


if __name__ == "__main__":
    main()
