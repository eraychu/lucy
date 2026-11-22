"""C6 T5 — recognition end to end (offline) and `tools/tanima_eval.py`.

Seeded scenarios run the real chain (acquaintance book -> `evaluate` with a scripted model that picks evidence ids
from the ledger -> `rapport` impressions -> `tilt`): learns in a game only, a request wins, contradiction fades it,
"go back to how you were" clears it, "why did you go quiet" has an answer without numbers. The harness test runs the 8
seeded cases with a scripted model (gates computed, no network); a fabricating model turns the gates red. The mtime
test proves the harness never touches the real DB, `data/` or `logs/`; the privacy-scan tests plant a leak in a temp
copy and prove the scan FAILS on it (critic O1: it reads explicit real paths, never the temp env).
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="tanima_e2e_"))

from core.mind import acquaintance as A  # noqa: E402
from core.mind import rapport as R  # noqa: E402
from core.understanding.schema import Anlam, Tutum  # noqa: E402
from tools import tanima_eval as T  # noqa: E402

PASS = 0
OYUN = {"tur": "oyun", "medya": ""}
IZLIYOR = {"tur": "izliyor", "medya": ""}
YORUM = "Oyun oynarken laf atmamdan hoşlanmıyor"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def fresh(name: str) -> None:
    A.reset_for_tests(str(TMP / f"{name}_acq.json"))
    R.reset_for_tests(str(TMP / f"{name}_rap.json"))


def sit(etkinlik: str):
    return patch.object(A, "_situation", lambda: {"gizli": False, "etkinlik": etkinlik, "medya": "",
                                                  "eray_vardi": True})


def seed(etkinlik: str, tutum: str, text: str, t: float) -> list[str]:
    """A Lucy line, then Eray's turn with this stance; returns the ledger ids (line, turn)."""
    with sit(etkinlik):
        A.note_lucy_line("bu bölüm zor görünüyor", "watch", now=t)
        anlam = Anlam(kime="lucy", anlam="x", guven=0.9, tutum=(Tutum(tutum, 0.8),))
        A.note_eray_turn(anlam, text, [], heard_at=t + 1.0)
    return [r["id"] for r in A.evidence()]


def scripted(ops):
    def f(_messages):
        return json.dumps({"tanima": {"ogrendiklerim": ops}, "hatiralar": []}, ensure_ascii=False), "claude-opus-5-5"
    return f


def learn_game_dislike() -> None:
    ids = seed("oyun", "kucumseme", "yine mi laf atıyorsun şimdi", 1.0)
    op = {"islem": "yeni", "metin": YORUM, "davranis": "yorum", "yon": "azalt", "baglam": "oyun", "guc": "orta",
          "kanit": ids, "ozet": "oyunda yorumuna bozuldu"}
    out = A.evaluate(llm=scripted([op]))
    check(out["durum"] == "tamam" and out["uygulanan"] == 1, f"evaluation applied: {out}")


# ---------------------------------------------------------------- scenarios
def oyunda_ogrenir():
    fresh("ogrenir")
    learn_game_dislike()
    imps = R.impressions()
    check(len(imps) == 1 and imps[0].baglam == "oyun" and imps[0].yon == "azalt", "game-context impression learnt")
    check(R.tilt("yorum", current=OYUN, commit=False) < 0, "less comment in a game")
    check(R.tilt("yorum", current=IZLIYOR, commit=False) == 0.0, "no effect on a film: the context is the game")
    check(A.evidence() == [], "evaluated evidence deleted (PRIV)")


def rica_gecer():
    fresh("rica")
    learn_game_dislike()
    R.accept("yorum", "artir", "daha çok yorum yap", gecerlilik="kalici", current=OYUN)
    check(R.tilt("yorum", current=OYUN, commit=False) > 0, "the request wins over the impression")


def celiskiyle_soner():
    fresh("soner")
    learn_game_dislike()
    n = 0
    while R.impressions() and n < 30:
        iid = R.impressions()[0].id
        ids = seed("oyun", "saka", f"ha ha komiksin gerçekten {n}", 10.0 + 10 * n)
        out = A.evaluate(llm=scripted([{"islem": "zayiflat", "izlenim_id": iid, "kanit": [ids[-1]],
                                         "ozet": "bu sefer güldü"}]))
        check(out["durum"] == "tamam", f"weaken applied: {out}")
        n += 1
    check(not R.impressions() and n < 30, f"contradicting evidence fades it away ({n} rounds)")
    check(R.tilt("yorum", current=OYUN, commit=False) == 0.0, "tilt back to 0")


def eski_haline():
    fresh("eski")
    learn_game_dislike()
    seed("oyun", "kucumseme", "bir daha söylüyorum kes şunu", 50.0)
    R.reset("eski haline dön", now=60.0)
    check(R.impressions() == [] and R.tilt("yorum", current=OYUN, commit=False) == 0.0, "reset clears the impression")
    check(A.evidence() == [], "reset wipes the book (FENCE)")


def eski_haline_tek_davranis():
    """REV: "eski haline dön" for one behaviour drops the learned impression too and wipes the book (FENCE)."""
    from core.understanding.schema import DurumDegisikligi
    from soul import self_control as sc

    fresh("eski_yorum")
    learn_game_dislike()
    check(R.tilt("yorum", current=OYUN, commit=False) < 0, "learned: comment less in games")
    seed("oyun", "kucumseme", "bir daha söylüyorum kes şunu", 50.0)
    other = R.note_impression("sohbette ciddiyim", davranis="saka", yon="azalt", siddet=0.5, baglam="")
    with patch.object(R, "situation", return_value=OYUN):
        sc.apply_change(DurumDegisikligi(tur="rica", davranis="yorum", yon="eski_haline"), "yorumda eski haline dön")
    check(R.tilt("yorum", current=OYUN, commit=False) == 0.0, "the per-behaviour revert drops the impression")
    check(A.evidence() == [], "the per-behaviour revert wipes the book (FENCE: not re-learned)")
    check([i.davranis for i in R.impressions()] == ["saka"] and other,
          f"impressions of other behaviours stay: {R.impressions()}")


def neden_sustun():
    fresh("sustun")
    learn_game_dislike()
    line = R.prompt_line(current=OYUN)
    check(YORUM in line, "the impression sentence is in the consciousness line")
    check(not re.search(r"\d", line), f"no numbers in it: {line}")
    cons = (ROOT / "core" / "nervous_system" / "consciousness.py").read_text(encoding="utf-8")
    check("rapport.prompt_line()" in cons, "consciousness block carries it")


# ---------------------------------------------------------------- harness
def harness_offline():
    def no_net(**_kw):
        raise AssertionError("network used")

    from core import llm_gateway

    with patch.object(llm_gateway, "create", no_net):
        rep = T.run_offline()
    g = rep["kapilar"]
    check(len(rep["vakalar"]) == 8 and all(r["tamam"] for r in rep["vakalar"]), f"all 8 cases pass: {rep}")
    check(g == {"uydurma": 0, "yon_dogrulugu": 1.0, "yanlis_baglam": 0, "kapi": True}, f"gates computed: {g}")
    blob = json.dumps(rep, ensure_ascii=False)
    check(all(not any(str(x.get("metin", "")) and str(x["metin"]) in blob for x in c["kayit"]) for c in T.CASES),
          "the report carries no ledger text")


def harness_bad_models():
    case = next(c for c in T.CASES if c["ad"] == "tek_seferlik")
    fab = T._plan([T._yeni(["k2"], metin="Sessizliği seviyor", davranis="yorum", yon="azalt", baglam="oyun")])
    # k2 has no stance: polarity (a) rejects the claim, so a fabrication that is structurally supported is needed.
    case2 = dict(case, kayit=[case["kayit"][0], dict(case["kayit"][1], tutum=[{"tur": "kucumseme", "siddet": 0.7}])])
    rep = T.run_offline([case2], {"tek_seferlik": fab})
    check(rep["kapilar"]["uydurma"] == 1 and not rep["kapilar"]["kapi"], f"fabrication turns the gate red: {rep}")
    wrong_dir = T._plan([T._yeni(["k1", "k2"], metin="Laf atmamı seviyor", davranis="yorum", yon="artir",
                                 baglam="oyun")])
    rep = T.run_offline([T.CASES[0]], {"oyunda_sitem": wrong_dir})
    check(rep["kapilar"]["yon_dogrulugu"] < T.GATE_YON and not rep["kapilar"]["kapi"], "wrong direction: gate red")
    g = T.gates([{"uydurma": 0, "yon_toplam": 2, "yon_dogru": 2, "yanlis_baglam": 1}])
    check(not g["kapi"] and g["yanlis_baglam"] == 1, "wrong context turns the gate red")


def _snapshot() -> dict:
    snap = {}
    for p in (ROOT / "memory" / "jarvis.db", ROOT / "memory", ROOT / "data", ROOT / "logs"):
        try:
            st = p.stat()
            snap[str(p)] = (st.st_mtime_ns, st.st_size if p.is_file() else 0)
        except OSError:
            snap[str(p)] = None
    for d in (ROOT / "data", ROOT / "logs"):
        if d.is_dir():
            for f in d.iterdir():
                if f.is_file():
                    st = f.stat()
                    snap[str(f)] = (st.st_mtime_ns, st.st_size)
    return snap


def real_files_untouched():
    before = _snapshot()
    T.run_offline()
    out = TMP / "rep_inproc"
    check(T.main(["--run", "--out", str(out)]) == 0 and any(out.glob("tanima_*.json")), "CLI offline run is green")
    env = {k: v for k, v in os.environ.items() if k not in ("JARVIS_DB_PATH", "JARVIS_REAL_DATA", "JARVIS_LOG_DIR")}
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "tanima_eval.py"), "--run", "--out",
                        str(TMP / "rep_sub")], capture_output=True, text=True, env=env, timeout=120, cwd=str(ROOT))
    check(r.returncode == 0 and "YESIL" in r.stdout, f"__main__ offline run green: {r.stdout[-200:]} {r.stderr[-200:]}")
    check(_snapshot() == before, "real DB, data/ and logs/ mtimes unchanged")


# ---------------------------------------------------------------- privacy scan
LEAK = "bu oyunda her seferinde ayni yerde takiliyorum gercekten"


def _tree(name: str, leak_in: str = "", messages: tuple = ()) -> Path:
    root = TMP / name
    (root / "data").mkdir(parents=True)
    (root / "logs").mkdir()
    (root / "memory").mkdir()
    life = {"gorusme": [{"ozet": "bir film izlendi"}]}
    rap = {"ricalar": [], "izlenimler": [{"id": "i1", "metin": "x", "kanit": ["e1:k1 | oyunda bozuldu"],
                                           "karsi_kanit": []}]}
    obs = {"t": 1, "kind": "say", "kaynak": "watch"}
    db_text = "ortak bir an"
    if leak_in == "life":
        life["gorusme"].append({"ozet": f"Eray dedi ki {LEAK.capitalize()}"})
    if leak_in == "rapport":
        rap["izlenimler"][0]["kanit"].append(f"e1:k2 | {LEAK} diye yazdi")
    if leak_in == "log":
        obs["detay"] = "partial " + " ".join(LEAK.split()[:6]) + " tail"
    if leak_in == "db":
        db_text = LEAK
    (root / "data" / "life.json").write_text(json.dumps(life, ensure_ascii=True), encoding="utf-8")
    (root / "data" / "rapport.json").write_text(json.dumps(rap, ensure_ascii=True), encoding="utf-8")
    (root / "logs" / "canlilik_2026-11-22.jsonl").write_text(json.dumps(obs) + "\n", encoding="utf-8")
    book = {"v": 1, "next": 3, "kayitlar": [{"id": "k1", "kim": "eray", "metin": LEAK},
                                             {"id": "k2", "kim": "lucy", "metin": "lucy sozu cok uzun bir cumle"}]}
    (root / "data" / "acquaintance.json").write_text(json.dumps(book), encoding="utf-8")
    con = sqlite3.connect(root / "memory" / "jarvis.db")
    con.execute("CREATE TABLE hatiralar (id TEXT, ozet TEXT, ayrintilar TEXT)")
    con.execute("INSERT INTO hatiralar VALUES ('m1', ?, '[]')", (db_text,))
    con.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, "
                "content TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    con.execute("INSERT INTO messages (role, content, created_at) VALUES ('assistant', ?, '2026-11-20')",
                ("lucy uzun bir cevap cumlesi soyluyor burada",))
    for text, when in messages:
        con.execute("INSERT INTO messages (role, content, created_at) VALUES ('user', ?, ?)", (text, when))
    con.commit()
    con.close()
    return root


def scan_clean_and_planted():
    clean = _tree("clean")
    p = T.real_paths(clean)
    lines = T.book_lines(p.acquaintance)
    check(lines == [LEAK], "the real book's Eray lines are the source (Lucy lines are not)")
    rep = T.privacy_scan(lines, p)
    check(rep["kapi"] and rep["sizinti"] == 0 and not rep["yok_satir"], f"clean tree passes: {rep}")
    check(all(v == 0 for v in rep["dosyalar"].values()) and len(rep["dosyalar"]) >= 4, "every source was scanned")
    for where in ("life", "rapport", "log", "db"):
        root = _tree(f"leak_{where}", where)
        rep = T.privacy_scan(T.book_lines(T.real_paths(root).acquaintance), T.real_paths(root))
        check(not rep["kapi"] and rep["sizinti"] >= 1, f"planted leak in {where} FAILS the scan: {rep}")
        code = T.main(["--privacy-scan", "--root", str(root)])
        check(code == 1, f"CLI exit 1 on a leak in {where}")
    check(T.main(["--privacy-scan", "--root", str(clean)]) == 0, "CLI exit 0 on the clean tree")


def scan_not_vacuous():
    root = _tree("empty_src")
    (root / "data" / "acquaintance.json").unlink()
    check(T.main(["--privacy-scan", "--root", str(root)]) == 2, "nothing to look for is not a pass (exit 2)")
    short = T.privacy_scan(["kısa söz"], T.real_paths(root))
    check(short["yok_satir"] and not short["kapi"], "lines under the minimum length are not scanned, no pass")
    root = _tree("unreadable", "")
    (root / "data" / "life.json").write_text("{broken", encoding="utf-8")
    rep = T.privacy_scan([LEAK], T.real_paths(root))
    check(rep["dosyalar"]["data/life.json"] == "okunamadi" and not rep["kapi"], "unreadable file fails closed")
    (root / "data" / "life.json").unlink()
    rep = T.privacy_scan([LEAK], T.real_paths(root))
    check(rep["dosyalar"]["data/life.json"] == "yok" and rep["kapi"], "a missing file holds no leak")


def scan_uses_real_paths_not_temp_env():
    env = {"JARVIS_LIFE_FILE": str(TMP / "t_life.json"), "JARVIS_RAPPORT_FILE": str(TMP / "t_rap.json"),
           "JARVIS_ACQUAINTANCE_FILE": str(TMP / "t_acq.json"), "JARVIS_DB_PATH": str(TMP / "t.db"),
           "JARVIS_LOG_DIR": str(TMP / "t_logs")}
    with patch.dict(os.environ, env):
        p = T.real_paths()
    check(p.life == ROOT / "data" / "life.json" and p.rapport == ROOT / "data" / "rapport.json", "data/ explicit")
    check(p.db == ROOT / "memory" / "jarvis.db" and p.logs == ROOT / "logs", "real DB and logs/ explicit")
    seen = {}

    def spy(lines, paths=None):
        seen["paths"] = paths
        return {"yok_satir": False, "dosyalar": {}, "sizinti": 0, "kapi": True}

    with patch.object(T, "privacy_scan", spy), patch.object(T, "book_lines", lambda _p: ["x" * 30]), \
            patch.object(T, "db_lines", lambda _p, _s=None: []):
        with patch.dict(os.environ, env):
            code = T.main(["--privacy-scan"])
    check(code == 0 and seen["paths"] == T.real_paths(), "CLI scans the repository's real paths by default")
    src = Path(T.__file__).read_text(encoding="utf-8")
    scan_src = src[src.index("def privacy_scan"):src.index("# ---------------------------------------------------------------- CLI")]
    check("data_file" not in scan_src and "core." not in scan_src and "memory.db" not in scan_src,
          "the scan code never resolves paths through core / the temp rule")
    check((T.SCAN_MIN, T.SCAN_RUN) == (A.HAM_SOZ_MIN, A.HAM_SOZ_KELIME), "scan thresholds mirror the validator's")
    check("mode=ro" in src, "the DB is opened read-only")


DB_ONLY = "dun aksam yine o arkadasla uzun uzun tartistik maalesef"


def scan_db_session_lines():
    """REV: Eray's session lines come from the real DB `messages` too (the book loses evaluated evidence)."""
    root = _tree("db_only", messages=((DB_ONLY, "2026-11-21"),))
    (root / "data" / "acquaintance.json").unlink()   # evaluated and cleared: only the DB still knows the line
    p = T.real_paths(root)
    check(T.db_lines(p.db) == [DB_ONLY], "user lines only (Lucy lines are not needles)")
    check(T.db_lines(p.db, "2026-11-22") == [], "--since filters by created_at")
    check(T.main(["--privacy-scan", "--root", str(root)]) == 0, "clean tree with DB-only lines passes")
    rap = json.loads((root / "data" / "rapport.json").read_text(encoding="utf-8"))
    rap["izlenimler"][0]["kanit"].append(f"e1:k3 | {DB_ONLY}")
    (root / "data" / "rapport.json").write_text(json.dumps(rap, ensure_ascii=True), encoding="utf-8")
    check(T.main(["--privacy-scan", "--root", str(root)]) == 1, "a leak of a DB-only line FAILS the scan")
    check(T.main(["--privacy-scan", "--root", str(root), "--since", "2026-11-22"]) == 2,
          "--since past every line -> nothing to look for, no pass")
    bad = _tree("db_unreadable")
    con = sqlite3.connect(bad / "memory" / "jarvis.db")
    con.execute("DROP TABLE messages")
    con.commit()
    con.close()
    check(T.db_lines(T.real_paths(bad).db) is None, "no messages table -> unreadable")
    check(T.main(["--privacy-scan", "--root", str(bad)]) == 2, "unreadable DB source is not a quiet pass (exit 2)")
    (bad / "memory" / "jarvis.db").unlink()
    check(T.main(["--privacy-scan", "--root", str(bad)]) == 2, "missing DB -> nothing verified (exit 2)")


def main() -> int:
    tests = (oyunda_ogrenir, rica_gecer, celiskiyle_soner, eski_haline, eski_haline_tek_davranis, neden_sustun, harness_offline,
             harness_bad_models, real_files_untouched, scan_clean_and_planted, scan_not_vacuous,
             scan_uses_real_paths_not_temp_env, scan_db_session_lines)
    for fn in tests:
        fn()
    A.reset_for_tests(str(TMP / "end.json"))
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"TANIMA E2E TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
