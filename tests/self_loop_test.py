"""One mind (ADR-065) — `core/mind/self_loop.py` (gate, snapshot, parser, journal), `core/mind/notebook.py` and the
`defter` tool.

Snapshot builder degrades when authorities are missing; the decision parser accepts every kind and turns anything
malformed into None; `uyandir` never raises and never blocks the caller; the gate asks the model only for a new
moment (same situation -> no second call); notebook read/write/bounds and first-run seeding; tool registration.
(Execution of decisions: `tests/one_mind_test.py`.) No network: the model is an injected fake; every store resolves
under a temp dir; the executor is a recording fake.
"""
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

TMP = Path(tempfile.mkdtemp(prefix="self_loop_test_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_MISSIONS_DIR"] = str(TMP / "missions")
os.environ["JARVIS_LUCY_ALAN_DIR"] = str(TMP / "alan")
os.environ["JARVIS_LUCY_ALAN_INDEX"] = str(TMP / "idx" / "alan_index.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
# This test is about the gate's mechanics with Eray "away" moments; the default-off away switch is tested in
# `tests/away_awareness_test.py` (2026-11-30).
os.environ["JARVIS_AWAY_MODEL_CALLS"] = "1"

from core.mind import gesture_catalog, notebook, self_loop as SL  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _an(**kw):
    base = dict(id="a1", t=1795900000.0, olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present",
                uzaktan=False, eray_etkinlik="video", eray_tonu="", since_chat=4000.0, sikilma=0.1, enerji=0.7)
    base.update(kw)
    return SL.An(**base)


FIXED = {"ekran": lambda: ("youtube", "oynuyor"), "is": lambda: (), "haber": lambda: (),
         "duygu": lambda: "happy", "defter": lambda: "x", "beden": lambda: "standing|"}
DONE: list = []


def _kayit(k, an):
    DONE.append((k.tur, an.id))
    return {"durum": "yapildi", "neden": ""}
FAKE_SECTIONS = {k: (lambda an, k=k: f"{k} bölümü") for k, _t, _f in SL.BOLUMLER}


class _Model:
    def __init__(self, answer='{"karar": "hic", "neden": "izliyoruz, gerek yok"}', delay=0.0):
        self.answer, self.delay, self.calls = answer, delay, []

    def __call__(self, msgs):
        self.calls.append(msgs)
        if self.delay:
            time.sleep(self.delay)
        return self.answer, {"prompt_tokens": 100, "completion_tokens": 20}, "claude-sonnet-5-5"


def _fresh(model=None, sections=None):
    SL.reset_for_tests()
    log = TMP / f"journal_{uuid.uuid4().hex}.jsonl"   # monotonic_ns ticks ~15 ms on Windows: names collided
    SL.install_for_tests(llm=model or _Model(), log_path=log, kaynaklar=sections or FAKE_SECTIONS, yurutucu=_kayit)
    return log


# ---------------------------------------------------------------- snapshot
def snapshot_degrades():
    def boom(an):
        raise RuntimeError("authority down")

    secs = dict(FAKE_SECTIONS, ekran=boom, defter=lambda an: "")
    b = SL.anlik_goruntu(_an(), secs)
    check("ekran" not in b and "defter" not in b, "failing / empty authority leaves its section out")
    check(b.get("eray") == "eray bölümü" and len(b) == len(SL.BOLUMLER) - 2, "other sections still built")
    txt = SL.degisken_metin(b)
    check("### Eray" in txt and "### Ekran" not in txt and "Yalnız JSON" not in txt and "JSON" in SL.SORU,
          "volatile text shape (the question is the fixed user turn)")
    long = SL.anlik_goruntu(_an(), {"eray": lambda an: "x" * 5000})
    check(len(long["eray"]) <= SL._BOLUM_MAX, "a section is bounded")
    # real authorities in a temp environment: whatever is missing degrades, nothing raises
    real = SL.anlik_goruntu(_an(olaylar=("sohbet_bitti",), durtuler=frozenset({"yorum"}),
                                ayrinti=("Eray'ın bir işi bitti",)))
    check("simdi" in real and "uyandiran" in real, f"real readers degrade gracefully: {sorted(real)}")
    check("konuşman az önce bitti" in real["uyandiran"] and "ekrandakine bir şey demek" in real["uyandiran"]
          and "Eray'ın bir işi bitti" in real["uyandiran"], "trigger line: events + urges + the fact that woke her")
    sabit = SL.sabit_istem()
    check(sabit == SL.sabit_istem() and "## YAPABİLECEKLERİN" in sabit, "stable prefix is byte-stable")
    check("{jestler}" not in sabit and "{yerler}" not in sabit and "{hisler}" not in sabit
          and "sol_ekran" in sabit, "gesture list, places and feeling names filled in")


# ---------------------------------------------------------------- parser
def parser_kinds():
    gesture_catalog.install_for_tests({"nod": {"short": "başını sallar", "kind": "jest"}})
    try:
        ok = {
            '{"karar":"hic","neden":"gerek yok"}': "hic",
            '```json\n{"karar":"izle","neden":"birlikte bakalım"}\n```': "izle",
            '{"karar":"soyle","soz":"Bu çok tatlıydı.","neden":"güldüm"}': "soyle",
            '{"karar":"jest","jest":"nod","neden":"onaylıyorum"}': "jest",
            '{"karar":"git","nereye":"bos_yer","neden":"yalnız kalmasın"}': "git",
            '{"karar":"is","is":{"eylem":"birak","sayfa":"arşiv","ne":"rafa kaldır"},"neden":"olmuyor"}': "is",
            '{"karar":"is","is":{"eylem":"basla","sayfa":"t","ne":"not yaz","olcut":"dosya","ilk_adim":"ara"}}': "is",
            '{"karar":"not","not":{"sayfa":"arşiv","yazi":"Betikler birikti."},"neden":"unutmayayım"}': "not",
        }
        for raw, tur in ok.items():
            k = SL.coz(raw)
            check(k is not None and k.tur == tur, f"parsed {tur}: {raw[:40]}")
        bad = ["", "hiç", "{not json", '["hic"]', '{"karar":"dans"}', '{"karar":"soyle","soz":""}',
               '{"karar":"jest","jest":"cartwheel_unknown"}', '{"karar":"git"}',
               '{"karar":"git","nereye":"Eray\'ın yanına"}', '{"karar":"is","is":{"eylem":"basla","sayfa":"x"}}',
               '{"karar":"is","is":{"eylem":"yap","sayfa":"x"}}', '{"karar":"is","is":"x"}',
               '{"karar":"not","not":{"sayfa":"x"}}', '{"karar":"not"}']
        for raw in bad:
            check(SL.coz(raw) is None, f"malformed -> None: {raw!r}")
    finally:
        gesture_catalog.install_for_tests(None)


def failed_call_is_nothing():
    def broken(msgs):
        raise TimeoutError("slow")

    _fresh(broken)
    rec = SL.isle(_an(), okuyucular=FIXED)
    check(rec["cagri"] and rec["karar"] is None and "TimeoutError" in rec["hata"], "failed call -> no decision")
    _fresh(_Model("bunu yapamam"))
    rec = SL.isle(_an(), okuyucular=FIXED)
    check(rec["karar"] is None and rec["hata"] == "gecersiz_cevap", "malformed answer -> no decision")


# ---------------------------------------------------------------- hook
def hook_never_raises_never_blocks():
    m = _Model(delay=0.6)
    log = _fresh(m)
    t0 = time.monotonic()
    with patch.object(SL, "an_al", side_effect=RuntimeError("broken reader")):
        SL.uyandir("sohbet_bitti")
    check(time.monotonic() - t0 < 0.1, "a broken wake returns at once, no exception")
    SL.an_al()   # warm the readers (first-use imports are not the hot path)
    t0 = time.monotonic()
    SL.uyandir("sohbet_bitti", "konuşma bitti")
    check(time.monotonic() - t0 < 0.1, "uyandir only enqueues: a slow model never blocks the caller")

    def _recs():
        out = []
        for x in (log.read_text(encoding="utf-8").splitlines() if log.exists() else []):
            try:
                out.append(json.loads(x))
            except ValueError:
                pass
        return out

    deadline = time.time() + 10
    while time.time() < deadline and not any(r.get("cagri") for r in _recs()):
        time.sleep(0.05)
    recs = _recs()
    check(len(m.calls) >= 1 and any(r["cagri"] for r in recs),
          f"the worker made the call off-thread and logged it: {len(m.calls)} {recs}")
    SL.reset_for_tests()


def not_in_tests_without_injection():
    SL.reset_for_tests()
    check(not SL.etkin(), "never runs from a test/script unless a model is injected")
    SL.install_for_tests(llm=_Model())
    check(SL.etkin(), "an injected model runs it")
    SL.reset_for_tests()
    with patch.dict(os.environ, {"JARVIS_YASAM_V1": "0"}), patch("core.data_paths.real_data", lambda: True), \
            patch("core.data_paths.under_tests", lambda: False):
        check(not SL.etkin(), "`yasam.v1` off -> she starts nothing on her own")


# ---------------------------------------------------------------- gate
def gate_same_situation_no_second_call():
    m = _Model()
    log = _fresh(m)
    r1 = SL.isle(_an(durtuler=frozenset({"hareket"})), okuyucular=FIXED)
    check(r1["cagri"] and len(m.calls) == 1, "first look calls")
    r2 = SL.isle(_an(id="a2", t=1795900030.0, durtuler=frozenset({"hareket"}), olaylar=("is_haber", "duygu")),
                 okuyucular=FIXED)
    check(not r2["cagri"] and r2["kapi"] == "ayni_durum" and len(m.calls) == 1,
          "same situation (level events, an urge already considered) -> no second call")
    check(r2["karar"] is None and r2["son_bakis"] == r1["id"],
          "gated record makes no decision of its own; it points at the look whose decision stands")
    r3 = SL.isle(_an(id="a3", olaylar=("sohbet_bitti",)), okuyucular=FIXED)
    check(r3["cagri"] and "olay:sohbet_bitti" in r3["yenilik"], "edge event -> new look")
    r4 = SL.isle(_an(id="a4", durtuler=frozenset({"yorum"})), okuyucular=FIXED)
    check(r4["cagri"] and r4["yenilik"] == ["durtu:yorum"], "a newly risen urge -> new look")
    r5 = SL.isle(_an(id="a5", durtuler=frozenset({"yorum"})), okuyucular=FIXED)
    check(not r5["cagri"], "the same urge again -> no call")
    r6 = SL.isle(_an(id="a6", durtuler=frozenset({"yorum"})),
                 okuyucular=dict(FIXED, ekran=lambda: ("youtube", "duraklatildi")))
    check(r6["cagri"] and r6["yenilik"][0] == "degisti:ekran", "screen state changed -> new look")
    r7 = SL.isle(_an(id="a7", varlik="away", durtuler=frozenset({"yorum"})),
                 okuyucular=dict(FIXED, ekran=lambda: ("youtube", "duraklatildi")))
    check(r7["cagri"] and "degisti:varlik" in r7["yenilik"], "presence changed -> new look")
    n = len(m.calls)
    r8 = SL.isle(_an(id="a8", since_chat=10.0, olaylar=("ilginc_an",)), okuyucular=FIXED)
    check(not r8["cagri"] and r8["kapi"] == "sohbet_suruyor" and len(m.calls) == n,
          "while they are talking the chat brain is her voice: no call")
    recs = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    check(len(recs) == 7 and all("kapi" in r for r in recs), "every moment logged but a bare repeat of a weighed urge")
    called = [r for r in recs if r["cagri"]]
    check(all(r.get("usd", 0) > 0 and r.get("tokenler") and "boyut" in r for r in called), "cost/tokens logged")
    msgs = m.calls[0]
    check([x["role"] for x in msgs] == ["system", "user", "system"] and msgs[1]["content"] == SL.SORU
          and "## ŞU ANKİ DURUMUN" in msgs[2]["content"],
          "stable system + fixed user turn first, volatile snapshot last (in-place system message)")
    check(msgs[0]["content"] == m.calls[1][0]["content"] and msgs[1] == m.calls[1][1],
          "stable prefix identical across calls (cacheable)")
    from tools import self_loop_report

    rep = self_loop_report.rapor(self_loop_report.oku([log]), 15)
    check(rep["anlar"] == 7 and rep["cagri"] == len(m.calls) and rep["kararlar"] == {"hic": len(m.calls)}
          and len(rep["ornekler"]) == len(m.calls), f"report reads her journal: {rep}")
    SL.reset_for_tests()


# ---------------------------------------------------------------- notebook
def notebook_read_write_bounds():
    kok = TMP / "defter"
    notebook.reset_for_tests(kok)
    check(notebook.ozet() == "" and notebook.sayfalar() == [], "empty notebook")
    r = notebook.yaz("Arşivimi düzenlemek", neden="Müziklerim dağınık.", sirada="önce envanter",
                     now=1795900000.0)
    check(r.startswith("DEFTERE YAZILDI") and "yeni sayfa" in r, "page created")
    notebook.yaz("Arşivimi düzenlemek", yaptim="envanter çıkardım", now=1795900100.0)
    notebook.yaz("Arşivimi düzenlemek", olmadi="betik yolu yanlıştı", sirada="tek betik, elle kontrol",
                 now=1795900200.0)
    txt = notebook.oku("Arşivimi düzenlemek")
    check("Müziklerim dağınık." in txt and "envanter çıkardım" in txt and "betik yolu yanlıştı" in txt
          and "tek betik, elle kontrol" in txt and "önce envanter" not in txt, "append vs replace sections")
    check((kok / notebook.DIZIN).exists() and "Arşivimi düzenlemek" in (kok / notebook.DIZIN).read_text("utf-8"),
          "index derived from pages")
    oz = notebook.ozet()
    check("sırada: tek betik" in oz and "son olmayan: " in oz and len(oz) <= notebook._OZET_MAX, "compact view")
    check(notebook.kapat("Arşivimi düzenlemek", "rafa kaldırdım").startswith("DEFTERE YAZILDI"), "close")
    check("kapanmış: «Arşivimi düzenlemek» (rafa kaldırdım)" in notebook.ozet(), "closed pages listed by title")
    check(notebook.yaz("", neden="x").startswith("DEFTERE YAZILMADI"), "empty title refused")
    check(notebook.yaz("x").startswith("DEFTERE YAZILMADI"), "nothing to write refused")
    check(notebook.oku("yok böyle").startswith("DEFTERDE YOK"), "missing page is said honestly")
    notebook.yaz("..\\..\\kaçış", neden="dışarı yazmaya çalış")
    check(not (TMP / "kaçış.md").exists() and all(p.parent == kok for p in kok.glob("*.md")),
          "a path-like title stays inside the notebook")
    for i in range(30):
        notebook.yaz(f"sayfa {i}", neden="n" * 900, sirada="s" * 900)
    check(len(notebook.ozet()) <= notebook._OZET_MAX, "compact view bounded with many pages")
    big = None
    for i in range(40):
        big = notebook.yaz("dolu sayfa", yaptim="y" * 1200)
    check(big.startswith("DEFTERE YAZILMADI") and "doldu" in big, "page size bounded (refused, not truncated)")
    check(len(notebook.oku("dolu sayfa")) <= notebook._OKU_MAX, "read back bounded")


def notebook_facts():
    """Two facts for her: `ozet` keeps the END of a long `sırada`; `yaz` says what it replaced (never refuses)."""
    notebook.reset_for_tests(TMP / "defter_facts")
    uzun = ("Sayfayı okudum ama kaynak hâlâ belirsiz; önce rüzgâr türbinlerinin kanat sayısını ve dönüş hızını "
            "karşılaştıracağım, sonra Eray'a sorup cevabı bekleyeceğim. Cevap gelmeden bu sayfaya yeniden dönmem.")
    r1 = notebook.yaz("Türbin gürültüsü", neden="Merak ettim.", sirada=uzun, now=1795900000.0)
    check("yeni sayfa" in r1 and "yerine yazdın" not in r1, f"first write replaces nothing: {r1}")
    oz = notebook.ozet()
    check(oz.rstrip().endswith("yeniden dönmem.") and "sırada: " in oz, f"whole sırada incl. its last sentence: {oz}")
    check(len(oz) <= notebook._OZET_MAX, "overall compact view not grown")
    notebook.yaz("Türbin gürültüsü", olmadi="kaynak bulunamadı", now=1795900050.0)
    ca = "BAŞLANGIÇ: türbin sesi. " + ("x " * 400).strip() + " SON KARAR: beklerim."
    notebook.yaz("Uzun", sirada=ca, now=1795900060.0)
    oz2 = notebook.ozet()
    satir = [ln for ln in oz2.splitlines() if "«Uzun»" in ln][0]
    check("sırada: BAŞLANGIÇ: türbin" in satir and "…" in satir and satir.rstrip().endswith("SON KARAR: beklerim.")
          and len(satir) <= notebook._OZET_SAYFA + 6,
          f"a cut keeps the HEAD and the TAIL with an ellipsis between: {satir}")
    check(satir.index("BAŞLANGIÇ") < satir.index("…") < satir.index("SON KARAR"), "the ellipsis sits between them")
    r2 = notebook.yaz("Türbin gürültüsü", sirada="Eray'a sordum, bekliyorum.", now=1795900100.0)
    check("«sırada» kısmının yerine yazdın; önceki: «Sayfayı okudum" in r2 and r2.startswith("DEFTERE YAZILDI (doğrulandı)"),
          f"replace shows the previous text: {r2}")
    onceki = r2.split("önceki: «", 1)[1].rsplit("»", 1)[0]
    check(len(onceki) <= notebook._ONCEKI_MAX and onceki.endswith("…"), "previous text bounded to 120")
    r3 = notebook.yaz("Türbin gürültüsü", yaptim="Eray'a sordum", olmadi="cevap yok", now=1795900200.0)
    check("«yaptım» satırı eklendi" in r3 and "«olmadı» satırı eklendi" in r3 and "önceki" not in r3,
          f"appended lines say eklendi: {r3}")
    r4 = notebook.yaz("Türbin gürültüsü", sirada="Eray'a sordum, bekliyorum.", now=1795900300.0)
    check(r4.startswith("DEFTERE YAZILDI (doğrulandı)") and "önceki: «Eray'a sordum, bekliyorum.»" in r4
          and "Eray'a sordum, bekliyorum." in notebook.oku("Türbin gürültüsü"),
          f"identical text: previous == new, still written, not refused: {r4}")


def notebook_seed():
    from core.task_engine.mission import MissionStore

    store = MissionStore()
    ids = []
    for phase, why in (("tamamlandı", ""), ("vazgeçildi", "Eray durdurdu"), ("başarısız", "ilerlemiyorum")):
        m = store.create("müzik ve görsel arşivini düzenlemek — kendi alanındaki «Lucy Arşivi» klasörü")
        m.phase, m.failure_reason, m.summary = phase, why, "betik yazıldı" if phase == "tamamlandı" else ""
        store.save(m)
        ids.append(m.id)
    recs = [{"id": f"r{i}", "tur": "istek", "metin": "müzik ve görsel arşivini düzenlemek", "durum": "vazgecti",
             "gorev": mid, "at": 1795800000.0 + i} for i, mid in enumerate(ids)]
    recs.append({"id": "r9", "tur": "istek", "metin": "«müzik ve görsel» arşivini düzenlemek", "durum": "acik",
                 "at": 1795800100.0})
    recs.append({"id": "r8", "tur": "istek", "metin": "bir şey üretmek", "durum": "yapildi", "at": 1795800200.0})
    Path(os.environ["JARVIS_WILL_FILE"]).write_text(json.dumps({"istekler": recs}, ensure_ascii=False), "utf-8")
    from core import own_space

    arsiv = own_space.archive_dir(create=True)
    (arsiv / "arsiv_yonetici.py").write_text("print(1)", "utf-8")
    from core.system_log import SYSLOG_FILE

    Path(SYSLOG_FILE).parent.mkdir(parents=True, exist_ok=True)
    with open(SYSLOG_FILE, "a", encoding="utf-8") as fh:
        fh.write(f"[2026-11-29 01:22:48.012] [INFO] [ozerklik] kendi işimi bıraktım ({ids[1]}): başka bir şeye "
                 "geçti\n")
    kok = TMP / "defter_seed"
    notebook.reset_for_tests(kok, kurulum_yapildi=False)
    ps = notebook.ilk_sayfalar()
    check(len(ps) == 2, f"one page per goal (near-identical wording grouped): {[p['baslik'] for p in ps]}")
    a = next(p for p in ps if "arşiv" in p["baslik"])
    olmadi = " ".join(a["olmadi"])
    check("günlüğe göre ben başka bir şeye geçince kesildi" in olmadi and "ilerlemiyorum" in olmadi,
          f"honest about who stopped it (record says Eray, her own stop line says otherwise): {olmadi}")
    check("arsiv_yonetici.py" in a["elimde"] and a["kapat_neden"] is None, "archive folder listed; page stays open")
    n = notebook.ilk_kurulum()
    check(n == 2 and (kok / notebook.DIZIN).exists(), "first run writes the pages + index")
    check(notebook.ilk_kurulum() == 0, "seeded once")
    check(arsiv.joinpath("arsiv_yonetici.py").exists(), "nothing in her space deleted")
    notebook.reset_for_tests(TMP / "defter")


# ---------------------------------------------------------------- tool
def tool_registration():
    from core.arac import kayit

    a = kayit.get("defter")
    check(a is not None and a.etki == "yerel_yazma" and a.olgular.hedef == "lucy_kendi", "own-space write class")
    check("beyin" in a.kanallar and "defter" in kayit.adlar("beyin"), "offered to the brain")
    check(not kayit.hatalar() or all("defter" not in str(h) for h in kayit.hatalar()), "declaration valid")
    notebook.reset_for_tests(TMP / "defter_tool")
    out = a.yurut({"eylem": "yaz", "sayfa": "çizim", "neden": "denemek istiyorum"}, kayit.Baglam())
    check(out.startswith("DEFTERE YAZILDI"), "tool writes")
    check("denemek istiyorum" in a.yurut({"eylem": "oku", "sayfa": "çizim"}, kayit.Baglam()), "tool reads")
    check("«çizim»" in a.yurut({"eylem": "liste"}, kayit.Baglam()), "tool lists")
    notebook.reset_for_tests(TMP / "defter")


GECMIS = {"g_sozler": lambda: "«merhaba» (3 dk önce)", "g_beden": lambda: "", "g_bekleyen": lambda: "",
          "g_sonuclar": lambda: ""}


def signature_granularity():
    base = SL.durum_imzasi(_an(), FIXED)
    idle = SL.durum_imzasi(_an(varlik="idle"), FIXED)
    away = SL.durum_imzasi(_an(varlik="away"), FIXED)
    check(base == idle and base["varlik"] == "burada" and away["varlik"] == "yok",
          "present/idle is one 'here' (hands off the mouse is not news); away is")
    son = SL.Bakis(id="b", t=0.0, imza=dict(base, eray_etkinlik="kod"), duzeyler={})
    for tr in ("boşta", "lucy_ile"):
        check(SL.durum_imzasi(_an(eray_etkinlik=tr), FIXED, son)["eray_etkinlik"] == "kod",
              f"'{tr}' keeps the last real activity")
    check(SL._gun_dilimi(1795900000.0) == SL._gun_dilimi(1795900000.0 + 600), "ten minutes is the same part of day")
    from core.mind import autonomy, will

    class M:
        phase = "yürütülüyor"

    with patch.object(will, "running_work", lambda: [{"id": "w1", "gorev": "g1"}]), \
            patch.object(autonomy, "mission", lambda mid: M):
        a = SL._is_imzasi()
        M.phase = "planlanıyor"
        b = SL._is_imzasi()
        M.phase = "başarısız"
        c = SL._is_imzasi()
    check(a == b == (("w1", "g1", "suruyor"),) and c[0][2] == "başarısız",
          "a job advancing is not news; failing / finishing / waiting is")
    check(SL.imza_anahtari(base) == SL.imza_anahtari(dict(reversed(list(base.items())))), "key is order-free")


def held_posture_line():
    """Her snapshot says which posture she holds, for how long, who put her there, what the body loops in it and
    whether she can get up herself; sulking is not "sitting" in the signature."""
    from core import posture

    clock = [1000.0]
    m = posture.reset_machine()
    m.clock = lambda: clock[0]
    try:
        m.request("ledge_sitting", "physical", "test")
        clock[0] += 34 * 60
        line = SL._durus_satiri("ledge_sitting")
        check("pencerenin kenarında" in line and "34" in line and "kalkabilirsin" in line,
              f"ledge seat: what, how long, she may get up: {line}")
        m.request("sitting", "user", "test")
        line = SL._durus_satiri("ledge_sitting" if m.base == "ledge_sitting" else m.base)
        check("kalkabilirsin" in line and "kalkamazsın" not in line and "Eray istedi" in line,
              f"Eray's seat: who put her there is told, and she may get up herself (E1 relaxed): {line}")
        check(SL._DURUS_SINIFI["sulking"] != SL._DURUS_SINIFI["sitting"], "sulking is not the sitting class")
    finally:
        posture.reset_machine()


def gate_known_situations():
    m = _Model()
    _fresh(m)
    t = 1795900000.0
    SL.isle(_an(t=t), okuyucular={**FIXED, **GECMIS})
    r = SL.isle(_an(id="b1", t=t + 5, varlik="idle", olaylar=("varlik", "bosa_dustu", "etkinlik_degisti", "duygu")),
                okuyucular={**FIXED, **GECMIS})
    check(not r["cagri"] and r["kapi"] == "ayni_durum", f"level events + idle flicker -> no call: {r['yenilik']}")
    r = SL.isle(_an(id="b2", t=t + 10, varlik="away"), okuyucular={**FIXED, **GECMIS})
    check(r["cagri"] and r["yenilik"] == ["degisti:varlik"], "Eray left -> look")
    r = SL.isle(_an(id="b3", t=t + 15), okuyucular={**FIXED, **GECMIS})
    check(not r["cagri"] and r["kapi"] == "bilinen_durum" and r["son_bakis"] == "a1" and len(m.calls) == 2,
          "back to a situation she already looked at, same history -> her decision there, no call")
    r = SL.isle(_an(id="b4", t=t + 20, varlik="away"), okuyucular={**FIXED, **GECMIS})
    check(not r["cagri"] and r["kapi"] == "bilinen_durum", "A -> B -> A -> B flapping costs nothing")
    r = SL.isle(_an(id="b5", t=t + 25), okuyucular={**FIXED, **GECMIS, "g_sozler": lambda: "«yeni bir söz»"})
    check(r["cagri"] and r["kapi"] == "yeni", "same signature but her own lines differ -> look again")
    yeni = {**FIXED, **GECMIS, "g_sozler": lambda: "«yeni bir söz»"}
    r = SL.isle(_an(id="b6", t=t + 200, since_chat=100.0), okuyucular=yeni)   # he spoke at t+100, chat now over
    check(r["cagri"] and r["yenilik"] == ["olay:konusma_oldu"], f"Eray spoke since her last look -> look: {r['yenilik']}")
    r = SL.isle(_an(id="b7", t=t + 205, olaylar=("sikilma",)), okuyucular=yeni)
    check(r["cagri"] and r["yenilik"] == ["durtu:sikilma"], f"boredom rising is an urge: {r['yenilik']}")
    r = SL.isle(_an(id="b8", t=t + 210, olaylar=("sikilma",)), okuyucular=yeni)
    check(not r["cagri"], "boredom she already considered in this situation -> no call")
    SL.reset_for_tests()


def burst_coalesces():
    m = _Model(delay=0.3)
    log = _fresh(m)
    SL.install_for_tests(llm=m, log_path=log, kaynaklar=FAKE_SECTIONS, yerlesme=0.3, yurutucu=_kayit)
    one = SL.birlestir([_an(id="x1", olaylar=("varlik",), durtuler=frozenset({"yorum"}), ayrinti=("a",)),
                        _an(id="x2", olaylar=("sohbet_bitti",), varlik="away", ayrinti=("b",))])
    check(one.id == "x2" and one.varlik == "away" and one.olaylar == ("varlik", "sohbet_bitti")
          and one.durtuler == frozenset({"yorum"}) and one.ayrinti == ("a", "b"),
          "a burst becomes one moment at the latest state with every trigger and fact")
    orig = SL.durum_imzasi
    moments = iter([_an(id=f"c{i}", t=1795900000.0 + i, varlik="away" if i % 2 else "present") for i in range(5)])
    with patch.object(SL, "durum_imzasi", lambda an, okuyucular=None, onceki=None: orig(an, FIXED, onceki)), \
            patch.object(SL, "gecmis_imzasi", lambda okuyucular=None: "h"), \
            patch.object(SL, "an_al", lambda *a, **k: next(moments)):
        for i in range(5):
            SL.uyandir("varlik")
            time.sleep(0.05)
        deadline = time.time() + 8
        while time.time() < deadline and len(log.read_text(encoding="utf-8").splitlines() if log.exists() else []) < 5:
            time.sleep(0.05)
    recs = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    called = [r for r in recs if r["cagri"]]
    check(len(m.calls) == 1 and len(called) == 1 and called[0]["id"] == "c4",
          f"five triggers within one moment -> ONE look at the settled state: {[(r['id'], r['kapi']) for r in recs]}")
    check(sum(r["kapi"] == "birlesti" for r in recs) == 4 and all(r.get("birlestigi") == "c4" for r in recs
                                                                  if r["kapi"] == "birlesti"),
          "the merged moments are logged and point at the look")
    check(all(r["karar"] is None for r in recs if r["kapi"] == "birlesti"), "a merged moment carries no copied decision")
    SL.reset_for_tests()


def feeling_wake_after_her_line_is_not_a_second_line():
    """Soak 2026-12-13: a scene look said a line, her feeling moved ~3 s later (`duygu` wake), the gate saw the same
    situation (`ayni_durum`, no call, nothing executed) — but the row copied the look's decision, so the journal read
    42 "soyle" rows for 19 lines spoken. One line said -> exactly one journal row carries it."""
    m = _Model('{"karar":"soyle","soz":"Maviden kapkaraya, şimdi de bembeyaz bir ekran.","neden":"sahne değişti"}')
    log = _fresh(m)
    DONE.clear()
    t = 1795900000.0
    r1 = SL.isle(_an(id="s1", t=t, olaylar=("varlik",), durtuler=frozenset({"yorum"})), okuyucular=FIXED)
    r2 = SL.isle(_an(id="s2", t=t + 3, olaylar=("duygu",)), okuyucular=FIXED)   # as logged: tetik ["duygu"], urge spent
    check(r1["cagri"] and (r1["karar"] or {}).get("tur") == "soyle", f"the scene look speaks: {r1['karar']}")
    check(not r2["cagri"] and r2["kapi"] == "ayni_durum" and len(m.calls) == 1 and DONE == [("soyle", "s1")],
          f"the feeling wake asks no model and executes nothing: {r2['kapi']} {DONE}")
    recs = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    soyle = [r for r in recs if (r.get("karar") or {}).get("tur") == "soyle"]
    check([r["id"] for r in soyle] == ["s1"] and any(r["id"] == "s2" and r["son_bakis"] == "s1" for r in recs),
          f"one line said -> one journal row carries it; the feeling row points at it: {[(r['id'], r['kapi']) for r in recs]}")
    SL.reset_for_tests()


def budget_only_for_work():
    """2026-11-29 budget shape: her monthly pool (left, days left) is a fact in the WORK section only; economy mode is
    stated there too; never in the speaking context."""
    from core import llm_gateway as gw

    an = _an()
    with patch.object(gw, "own_work_paused", lambda: False), patch.object(gw, "own_work_pool", lambda: (12.5, 30.0, 9)), \
            patch.object(gw, "economy", lambda: False):
        line = SL._butce_satiri()
        b = SL.anlik_goruntu(an, {"isler": SL._b_isler, "eray": SL._b_eray})
    check("$12.50 kaldı" in line and "9 gün" in line and line in b.get("isler", ""), f"pool line: {line!r}")
    check("ekonomi" not in line, "no economy note on a normal day")
    with patch.object(gw, "own_work_paused", lambda: True), patch.object(gw, "economy", lambda: True):
        line = SL._butce_satiri()
        b = SL.anlik_goruntu(an, {"isler": SL._b_isler, "eray": SL._b_eray})
    check("havuz bitti" in line and "ekonomi modundasın" in line and line in b.get("isler", ""),
          f"spent pool + economy mode, in the work section: {b.get('isler')!r}")
    check(not any("havuz" in v or "ekonomi" in v for k, v in b.items() if k != "isler") and "butce" not in dict(
        (k, 1) for k, _t, _f in SL.BOLUMLER), "never in the speaking context")
    check("Eray'la konuşup konuşmamanı değil" in SL.TALIMAT, "instructions: budget is about her work only")


def urge_news_only_when_clearly_stronger():
    """Cost pass 2026-11-29: an urge she already weighed in the same situation stays inside her until it is clearly
    stronger (its own let-go share); an urge she acted on is spent, so its return is news again."""
    from core.mind import urges

    pay = float(urges._params()["kanallar"]["hareket"]["kismi_tuketim"])
    m = _Model()
    _fresh(m)
    t = 1795900000.0

    def an(i, lvl):
        return _an(id=f"u{i}", t=t + 30 * i, durtuler=frozenset({"hareket"}), duzey=(("hareket", lvl),))

    r1 = SL.isle(an(1, 0.5), okuyucular=FIXED)
    r2 = SL.isle(an(2, 0.5 * (1 + pay) * 0.98), okuyucular=FIXED)
    check(r1["cagri"] and not r2["cagri"] and r2["kapi"] == "ayni_durum", "a slightly stronger pull is not news")
    r3 = SL.isle(an(3, 0.5 * (1 + pay) * 1.05), okuyucular=FIXED)
    check(r3["cagri"] and r3["yenilik"] == ["durtu:hareket"], "a clearly stronger pull is news")
    r4 = SL.isle(an(4, 0.6), okuyucular=FIXED)
    check(not r4["cagri"], "weighed at the higher level now: a weaker return is not news")
    # acted on -> spent: the next rise is a new pull
    m2 = _Model('{"karar":"git","nereye":"bos_yer","neden":"biraz dolaşayım"}')
    _fresh(m2)
    SL.isle(an(5, 0.5), okuyucular=FIXED)
    r6 = SL.isle(an(6, 0.3), okuyucular=FIXED)
    check(r6["cagri"] and "durtu:hareket" in r6["yenilik"], "an urge she acted on comes back as news")
    SL.reset_for_tests()


def own_consequence_is_not_news():
    """Her walk changes her body field after the look: that is her own act, not a new situation."""
    m = _Model('{"karar":"git","nereye":"bos_yer","neden":"biraz dolaşayım"}')
    _fresh(m)
    SL.isle(_an(id="o1", olaylar=("sohbet_bitti",)), okuyucular=FIXED)
    m.answer = '{"karar": "hic", "neden": "yürüdüm"}'
    r2 = SL.isle(_an(id="o2", t=1795900030.0), okuyucular=dict(FIXED, beden=lambda: "walking|"))
    check(not r2["cagri"], "her own walk's body change does not wake another look")
    r3 = SL.isle(_an(id="o3", t=1795900060.0), okuyucular=dict(FIXED, beden=lambda: "walking|",
                                                                ekran=lambda: ("youtube", "duraklatildi")))
    check(r3["cagri"] and r3["yenilik"] == ["degisti:ekran"], "a real change still wakes her")
    SL.reset_for_tests()


def opening_look_not_after_a_crash_restart():
    """Slice 6h: a start that follows a crash must not pay a model call just for starting (a crash loop would pay for every try)."""
    from tools import launch_guard

    woken: list = []
    try:
        with patch.object(SL, "uyandir", lambda olay, *a, **k: woken.append(olay)), \
                patch("core.memory_gist.mark_session"), patch("core.self_knowledge.begin"), patch("core.lifecycle.register"):
            launch_guard._QUIET[0] = False
            SL.acilis()
            check(woken == ["acilis"], f"an ordinary start wakes her opening look: {woken}")
            woken.clear()
            launch_guard._QUIET[0] = True
            SL.acilis()
            check(woken == [], f"a start right after a crash wakes nothing (no paid call just for starting): {woken}")
    finally:
        launch_guard._QUIET[0] = False


def aklindan_provenance_and_failures():
    """Review fixes: a draw is committed only after a look that returned (not on a failed call, the dollar fuse, an
    exception); a thing written on a look with outside content makes the look that shows it dirty; `az_once` drops whole
    rows and keeps the notebook's "what it replaced" fact."""
    from core.mind import akil, self_act

    T = 1795900000.0
    Oge = akil.Oge
    temiz = Oge("h:1", "hatira", 0.0, "Bir hatıran (3 gün önce): ", "bir şey")
    kirli = Oge("i:m1", "ilgi", 0.0, "Kapattığın bir merak (5 gün önce): ", "«bir sayfadan gelen»", "", True)
    secs = {k: v for k, v in FAKE_SECTIONS.items() if k not in ("aklindan", "uyandiran", "haber", "okudugun")}   # no fake outside text
    pull = dict(olaylar=("durtu",), durtuler=frozenset({"dalma"}))
    rd = {"a": lambda now: [temiz], "b": lambda now: [kirli]}
    keys_all = ("h:1", "i:m1")
    # a failed call / an unreadable answer / an exception in `karar_ver`: nothing committed, no journal key
    def broken(msgs):
        raise TimeoutError("slow")

    for ad, model in (("failed call", broken), ("garbled answer", _Model("bunu yapamam"))):
        log = _fresh(model, secs)
        akil.install_for_tests(rd)
        r = SL.isle(_an(**pull), okuyucular=FIXED)
        check(r["cagri"] and r["karar"] is None and "aklindan" not in r, f"{ad}: no journal key")
        check(all(akil.iz_yasi(k, T) is None for k in keys_all), f"{ad}: no trace")
        check(all("aklindan" not in json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()), f"{ad}: journal clean")
    log = _fresh(_Model(), secs)
    akil.install_for_tests(rd)
    with patch.object(SL, "karar_ver", side_effect=RuntimeError("boom")):
        try:
            SL.isle(_an(**pull), okuyucular=FIXED)
            raised = False
        except RuntimeError:
            raised = True
    check(raised and all(akil.iz_yasi(k, T) is None for k in keys_all), "an exception in karar_ver: no trace")
    _fresh(_Model(), secs)
    akil.install_for_tests(rd)
    SL._S["llm"] = None   # background spend runaway: no look
    with patch.object(SL, "_dolar_sigortasi", lambda: True):
        r = SL.isle(_an(**pull), okuyucular=FIXED)
    check(r["kapi"] == "dolar_sigortasi" and "aklindan" not in r and all(akil.iz_yasi(k, T) is None for k in keys_all),
          "the dollar fuse: no trace, no key")
    # provenance: a dirty item makes the look carry outside content, exactly like `okudugun`
    seen = []
    m = _Model('{"karar":"soyle","soz":"selam","neden":"x"}')
    _fresh(m, secs)
    SL._S["yurutucu"] = lambda k, an: seen.append((an.dis_icerik, an.dis_metin)) or {"durum": "yapildi", "neden": ""}
    akil.install_for_tests(rd)
    SL.isle(_an(**pull), okuyucular=FIXED)
    check(seen and seen[0][0] is True and "bir sayfadan gelen" in seen[0][1], f"a dirty thing taints the look: {seen}")
    check("aklindan" in SL.dis_bolumler({"aklindan": "x"}, True) and "aklindan" not in SL.dis_bolumler({"aklindan": "x"}),
          "dis_bolumler names the section only for a dirty draw")
    seen.clear()
    _fresh(m, secs)
    SL._S["yurutucu"] = lambda k, an: seen.append((an.dis_icerik, an.dis_metin)) or {"durum": "yapildi", "neden": ""}
    akil.install_for_tests({"a": lambda now: [temiz]})
    SL.isle(_an(**pull), okuyucular=FIXED)
    check(seen and seen[0][0] is False, f"a clean draw leaves the look clean: {seen}")
    # the flag is set where the thing is written: `self_act._ilgi` on a look with / without outside content
    from types import SimpleNamespace as NS
    from core.mind import interests

    interests.reset_for_tests(TMP / "ilgi_kirli" / "_ilgiler.json")
    k = NS(is_eylem="merak", alan={"ne": "bir şey", "neden": "okudum", "kaynak": "okudugum"}, neden="")
    self_act._ilgi(k, NS(dis_icerik=True))
    k2 = NS(is_eylem="merak", alan={"ne": "başka şey", "neden": "kendiliğinden", "kaynak": "defterim"}, neden="")
    self_act._ilgi(k2, NS(dis_icerik=False))
    rows = {r["ne"]: r for r in interests._load()}
    check(rows["bir şey"].get("kirli") is True and "kirli" not in rows["başka şey"], "`kirli` is set only on a look with outside content")
    interests.kapat("m1", "bitti", kirli=True)
    interests.kapat("m2", "bitti")
    pr = {r["ne"]: r["kirli"] for r in interests.past(T)}
    check(pr == {"bir şey": True, "başka şey": False}, f"`past` carries the flag; an old record counts as clean: {pr}")
    # az_once: the cap drops whole rows from the OLDEST end, and the notebook's replaced text survives the result chain
    notebook.reset_for_tests(TMP / "defter_az")
    notebook.yaz("Türbin", sirada="Sayfayı okudum ama kaynak hâlâ belirsiz.", now=T - 100)
    SL._S["sonuclar"].clear()
    SL._S["yurutucu"] = lambda k, an: self_act._not(k, an)
    kn = SL.coz('{"karar":"not","not":{"sayfa":"Türbin","yazi":"Eray gelince sorayım.","bolum":"sirada"},"neden":"karar verdim"}')
    SL.yurut(kn, _an())
    metin = SL._b_az_once(_an())
    check("önceki: «Sayfayı okudum ama kaynak hâlâ belirsiz" in metin and "…" not in metin.split("önceki")[0],
          f"the 'what it replaced' fact reaches her next look: {metin!r}")
    for i in range(6):
        SL._S["sonuclar"].append({"t": T - 50 + i, "tur": "soyle", "durum": "olmadi", "ozet": f"satır {i}", "neden": "n" * 150})
    metin = SL._b_az_once(_an())
    satirlar = metin.split("\n")
    check(len(metin) <= SL._BOLUM_SINIRI["az_once"] and satirlar[-1].startswith(("0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "b"))
          and all(x.endswith(".") for x in satirlar) and "satır 5" in metin, f"whole rows, newest kept: {metin[:80]!r}")
    # one malformed journal row does not empty the seeds
    jp = TMP / "bozuk.jsonl"
    iyi = json.dumps({"t": T - 60, "aklindan": ["h:9"], "cagri": True, "karar": {"tur": "hic"}})
    jp.write_text('{"t": "bozuk"}\n' + iyi + "\n", encoding="utf-8")
    SL.reset_for_tests()
    SL.install_for_tests(log_path=jp, egilim=True)
    akil.install_for_tests({})
    SL._aklindan_tohumla(T)
    check(akil.iz_yasi("h:9", T) == 60.0, "a malformed row is skipped, the others seed")
    check(SL._egilim_tohumla(jp, T) >= 1, "same for the wake propensity")
    SL.reset_for_tests()


def own_time_is_not_ranked_below_nothing():
    """2026-12-12 own-time findings: nothing in what she is shown ranks `hic` first or the default, and what pulls her reaches her
    as a fact (its strength as a word, her own channel's bucket), not a number."""
    T = SL.TALIMAT
    check("en sık cevabın olmalı" not in T and "(varsayılan)" not in T and "boş durmamak için iş başlatma" not in T,
          "instructions: `hic` is neither the most frequent answer nor the default")
    check("canının çekmesi, sıkılman, merakın" in T and "tek başına geçen zaman da senin hayatın" in T
          and "Sesinin kimseye ulaşmaması yalnız sözü ilgilendirir" in T, "instructions: wanting counts as a reason; her time alone is hers")
    from core.mind import urges

    esik = float(urges._params()["kanallar"]["hareket"]["zemin_esigi"])
    for mult, word in ((0.2, "hafif"), (0.7, "belirgin"), (1.5, "güçlü"), (3.0, "çok güçlü")):
        s = SL._b_uyandiran(_an(olaylar=("durtu",), durtuler=frozenset({"hareket"}), duzey=(("hareket", esik * mult),)))
        check(f"içinden kalkıp dolaşmak geldi ({word})" in s, f"pull strength as a word ({mult}x floor): {s!r}")
        check(not any(ch.isdigit() for ch in s), f"no number in the wake line: {s!r}")
    s = SL._b_uyandiran(_an(olaylar=("durtu",), durtuler=frozenset({"hareket"})))
    check("kalkıp dolaşmak geldi" in s and "(" not in s, f"a strength that was not read adds no word: {s!r}")
    from core import memory_gist

    with patch.object(memory_gist, "own_lines", lambda n=0: [{"role": "assistant", "at": 1795899000.0, "text": "selam", "tur": "x"}]), \
            patch.object(memory_gist, "own_habits", lambda now=None: "[KONUŞMA ÇEŞİTLİLİĞİ] x. Susmak ya da tek kelime de bir cevaptır."):
        check("KONUŞMA ÇEŞİTLİLİĞİ" in memory_gist.own_lines_prompt(now=1795900000.0), "chat keeps the habit line")
        check("KONUŞMA ÇEŞİTLİLİĞİ" not in SL._b_sozler(_an()) and "selam" in SL._b_sozler(_an()),
              "her life loop shows her lines without the chat habit tail")


def aklindan_in_the_look():
    """2026-12-12 own time: a few of her own past things (`core/mind/akil`) are in the look of an inner pull or of
    Eray's absence; the draw is for a look that goes on and enters the trace only after her look returned."""
    from core.mind import akil

    T = 1795900000.0
    Oge = akil.Oge
    pool = {"a": [Oge("h:1", "hatira", 0.0, "Bir hatıran (3 gün önce): ", "Eray fan sesinden yakındı"),
                  Oge("h:2", "hatira", -1.0, "Bir hatıran (9 gün önce): ", "birlikte film izledik")],
            "b": [Oge("o:1", "hareket", 0.0, "Bir hareketin (12 gün önce): ", "«own_selamlama»", " — taslak (saklanmamış)")]}
    rd = {ad: (lambda now, it=items: list(it)) for ad, items in pool.items()}
    secs = {k: v for k, v in FAKE_SECTIONS.items() if k not in ("aklindan", "uyandiran")}   # the real wake line
    pull = dict(olaylar=("durtu",), durtuler=frozenset({"dalma"}))
    # when it is shown: an inner pull, or Eray away; never on a look his words or the screen woke
    for kw, beklenen in ((pull, True), (dict(olaylar=("durtu",), durtuler=frozenset({"hareket"})), True),
                         (dict(olaylar=("sikilma",)), True), (dict(olaylar=("duygu",)), True),
                         (dict(varlik="away", olaylar=("etkinlik_degisti",)), True),
                         (dict(olaylar=("sohbet_bitti",)), False), (dict(olaylar=("ilginc_an",)), False),
                         (dict(olaylar=("durtu",), durtuler=frozenset({"yorum"})), False),
                         (dict(olaylar=("sohbet_bitti", "sikilma")), False)):
        check(SL._aklindan_gosterilir(_an(**kw)) is beklenen, f"shown on {kw}: {beklenen}")
    akil.install_for_tests(rd)
    def goruntu(an):
        """The look as `isle` builds it: the prepared draw replaces the section reader."""
        an2, kay, keys, _dis = SL._aklindan_hazirla(an, None, secs)
        return SL.anlik_goruntu(an2, kay)

    b = goruntu(_an(**pull))
    check("aklindan" in b and len(b["aklindan"]) <= SL._BOLUM_SINIRI["aklindan"] == 360, "the section is in the look, bounded")
    check("aklindan" not in goruntu(_an(olaylar=("sohbet_bitti",))), "not on his words")
    check(SL._b_aklindan(_an(**pull)) == "" and "aklindan" not in SL.anlik_goruntu(_an(**pull), secs),
          "the reader alone never draws: what she sees is only what is committed and journaled")
    yavas, degisken = SL.bolumle(b)
    check("aklindan" not in SL._YAVAS_BOLUMLER and "Aklına gelenler" not in yavas and "### Aklına gelenler" in degisken
          and degisken.index("### İçinde olan") < degisken.index("### Aklına gelenler") < degisken.index("### Bedenin"),
          "volatile part, right after `sen`")
    check("aklindan" not in SL.dis_bolumler(b) and "aklına gelenler" in SL.TALIMAT, "clean provenance; the instructions name the section")
    akil.install_for_tests({})
    check("aklindan" not in goruntu(_an(**pull)), "empty pool -> no section")
    # a failing draw leaves no section and no second draw (shown <=> committed)
    akil.install_for_tests(rd)
    with patch.object(akil, "cek", side_effect=RuntimeError("boom")):
        an2, kay, keys, dis = SL._aklindan_hazirla(_an(**pull), None, secs)
    check(keys == () and dis == "" and "aklindan" not in SL.anlik_goruntu(an2, kay), "a failed draw: nothing shown, nothing to commit")
    # a look that goes on: the draw reaches her prompt and the journal; the trace is written after her look
    m = _Model()
    log = _fresh(m, secs)
    akil.install_for_tests(rd)
    r = SL.isle(_an(**pull), okuyucular=FIXED)
    icerik = m.calls[0][2]["content"]
    check(r["cagri"] and len(r["aklindan"]) == 3 and set(r["aklindan"]) == {"h:1", "h:2", "o:1"}, f"journal keys: {r.get('aklindan')}")
    sec_metin = icerik.split("### Aklına gelenler\n", 1)[1].split("\n\n###", 1)[0]
    dal_satir = icerik.split("aklına gelen: ", 1)[1].split("\n", 1)[0].split("; ")[0]
    check(dal_satir and dal_satir not in sec_metin and len(sec_metin.split("\n")) == 2,
          f"one item in the wake detail, the others in the section, none twice: {dal_satir!r}")
    kayit = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    check(kayit[-1]["aklindan"] == r["aklindan"] and all(akil.iz_yasi(k, T) == 0.0 for k in r["aklindan"]),
          "journalled, and in the trace after her look")
    # a restart reads the journal's keys back into the trace (the loop's own journal path)
    akil.reset_for_tests()
    SL._aklindan_tohumla(T + 600)
    check(all(akil.iz_yasi(k, T + 600) == 600.0 for k in r["aklindan"]) and akil.tohumlandi(), "seeded from the journal's last day")
    # a look the cheap gate drops leaves no trace (she never saw it), nor a journal key
    asked: list = []

    def kapi_hayir(msgs):
        asked.append(msgs)
        return '{"dikkat": false, "neden": "sıradan"}', {"prompt_tokens": 300, "completion_tokens": 10}, "claude-haiku-5-5"

    m = _Model()
    log = TMP / f"journal_{uuid.uuid4().hex}.jsonl"
    SL.reset_for_tests()
    SL.install_for_tests(llm=m, log_path=log, kaynaklar=secs, yurutucu=_kayit, kapi=kapi_hayir, tohum=3)
    akil.install_for_tests(rd)
    SL.isle(_an(olaylar=("sohbet_bitti",)), okuyucular=FIXED)    # Eray's own news: never gated
    n = len(m.calls)
    with patch.object(SL, "_golge_orani", lambda: 0.0):
        r = SL.isle(_an(id="g2", t=T + 100, olaylar=("durtu",), durtuler=frozenset({"dalma"}), duzey=(("dalma", 5.0),)),
                    okuyucular=dict(FIXED, ekran=lambda: ("baska", "x")))
    check(r["kapi"] == "ucuz_kapi_hayir" and len(m.calls) == n and "aklindan" not in r, f"gate dropped it: {r['kapi']}")
    check(asked and "aklına gelen: " in asked[-1][1]["content"], "the cheap gate sees the drawn item in the wake detail")
    check(all(akil.iz_yasi(k, T + 100) is None for k in ("h:1", "h:2", "o:1")), "a dropped look leaves no trace")
    # Eray away with the background calls held: no look, no draw
    SL.reset_for_tests()
    akil.install_for_tests(rd)
    with patch.object(SL, "_uzakta_sessiz", lambda an: True):
        SL.isle(_an(id="u1", varlik="away", olaylar=("etkinlik_degisti",)), okuyucular=FIXED)
    check(all(akil.iz_yasi(k, T) is None for k in ("h:1", "h:2", "o:1")), "a held look leaves no trace either")
    SL.reset_for_tests()


def main() -> int:
    for fn in (aklindan_in_the_look, aklindan_provenance_and_failures, own_time_is_not_ranked_below_nothing, opening_look_not_after_a_crash_restart, snapshot_degrades, parser_kinds, failed_call_is_nothing, hook_never_raises_never_blocks,
               not_in_tests_without_injection, gate_same_situation_no_second_call,
               urge_news_only_when_clearly_stronger, own_consequence_is_not_news,
               signature_granularity, held_posture_line, gate_known_situations, burst_coalesces, budget_only_for_work,
               feeling_wake_after_her_line_is_not_a_second_line, notebook_read_write_bounds, notebook_facts, notebook_seed, tool_registration):
        fn()
    SL.reset_for_tests()
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"SELF LOOP TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
