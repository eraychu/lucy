"""Y1 Task 2 (ADR-058) — Lucy's own life store (`core/mind/life.py`).

Liking that grows and fades with experience, satiation, habit (a learned daily rhythm, never a trigger), Eray's
rhythm (type + time only), encounters, persistence with a lossy-read backup, restart closing open experiences.
No network, no threads except the concurrency check; fake clock via `now=`. Data isolation is fail-closed: the store
must resolve under a temp dir or the test aborts before touching anything.
"""
import json
import math
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="life_store_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")

PASS = 0
DAY = 86400.0
# Local midnight (the habit kernel uses the local time of day).
BASE = time.mktime((2026, 11, 1, 0, 0, 0, 0, 0, -1))


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _guard():
    from core.mind import life

    tmp = TMP.resolve()
    if tmp not in Path(life.STORE).resolve().parents:
        raise SystemExit(f"ABORT: life.STORE not under temp dir: {life.STORE}")
    if "soul.mood" in sys.modules:   # life must not import mood; if something else did, keep it off data/
        from soul import mood

        mood.MOOD_PATH = TMP / "mood.json"
    return life


_N = [0]


def _fresh(name: str | None = None):
    life = _guard()
    _N[0] += 1
    path = TMP / (name or f"life_{_N[0]}.json")
    try:
        path.unlink()
    except OSError:
        pass
    life.reset_for_tests(str(path))
    _guard()
    return life, path


def _at(day: int, hour: float) -> float:
    return time.mktime((2026, 11, 1 + day, int(hour), int(round((hour % 1) * 60)), 0, 0, 0, -1))


def _p():
    from core.mind import urges

    return urges.params()["yasam"]


# ---------------------------------------------------------------- liking
def sevgi_onsel():
    life, _ = _fresh()
    check(abs(life.sevgi("gezinmek", now=BASE) - 0.6) < 1e-12, "no experience → liking == persona prior")
    keys = {e.anahtar for e in life.catalog(now=BASE)}
    check("gezinmek" in keys and "erayla_ugrasmak" in keys, "persona catalog loaded")
    e = next(x for x in life.catalog(now=BASE) if x.anahtar == "gezinmek")
    check(e.fiil == "gez" and e.kaynak == "persona" and e.efor == "orta", "Etkinlik fields from persona")


def sevgi_ogrenir():
    life, _ = _fresh()
    t = BASE
    for _ in range(5):
        d = life.note_done("gezinmek", "boşta", now=t)
        check(life.note_outcome(d, 1.0, now=t + 60), "close with enjoyment")
        d = life.note_done("muzik_dinlemek", "boşta", now=t)
        life.note_outcome(d, -1.0, now=t + 60)
        t += 600
    check(life.sevgi("gezinmek", now=t) > 0.6, "enjoyed → liking rises")
    check(life.sevgi("muzik_dinlemek", now=t) < 0.55, "bad experiences → liking falls")
    d = life.note_done("gunluk_tutmak", "boşta", now=t)
    life.note_outcome(d, None, now=t + 1)
    check(abs(life.sevgi("gunluk_tutmak", now=t + 2) - 0.5) < 1e-12, "no evidence → liking unchanged")
    check(life.note_outcome(d, 1.0, now=t + 3) is False, "closing twice is refused")
    check(life.note_outcome("d999999", 1.0, now=t) is False, "unknown experience refused")


def sevgi_soner():
    life, _ = _fresh()
    t = BASE
    for i in range(5):
        d = life.note_done("gezinmek", "boşta", now=t + i)
        life.note_outcome(d, 1.0, now=t + i)
    tau = _p()["sevgi"]["unutma_tau_sn"]
    check(abs(life.sevgi("gezinmek", now=t + 10 * tau) - 0.6) < 0.01, "liking returns to the prior when not done")


def edinilen_duser():
    life, _ = _fresh()
    key = life.add_acquired("kuş videoları izlemek", "izle_kendi", "kuşlar", "", 0.45, "çok ilgisini çekti", now=BASE)
    check(key and any(e.anahtar == key and e.kaynak == "edinilen" for e in life.catalog(now=BASE)), "acquired in catalog")
    check(abs(life.sevgi(key, now=BASE) - 0.45) < 1e-9, "acquired prior")
    p = _p()["sevgi"]
    t_off = BASE + p["edinilen_tau_sn"] * math.log(0.45 / p["unutma_esigi"]) + 1.0
    check(all(e.anahtar != key for e in life.catalog(now=t_off)), "acquired interest fades out of the catalog")
    key2 = life.add_acquired("eski haritalar", "kurcala", "harita", "", 0.5, "", now=BASE)
    check(life.set_acquired_onsel(key2, 0.7, now=BASE) and abs(life.sevgi(key2, now=BASE) - 0.7) < 1e-9, "set onsel")
    check(life.drop_acquired(key2, "ilgisi söndü") is True, "drop acquired")
    check(all(e.anahtar != key2 for e in life.catalog(now=BASE)), "dropped one leaves the catalog")
    check(life.set_acquired_onsel("gezinmek", 0.1) is False, "persona prior cannot be set")


def persona_birakilamaz():
    life, _ = _fresh()
    check(life.drop_acquired("gezinmek") is False, "persona activity cannot be dropped")
    check(any(e.anahtar == "gezinmek" for e in life.catalog(now=BASE)), "stays in catalog")


# ---------------------------------------------------------------- satiation / habit
def doyma():
    life, _ = _fresh()
    check(life.doyma("gezinmek", now=BASE) == 0.0, "no satiation at start")
    life.note_done("gezinmek", "boşta", now=BASE)
    a = life.doyma("gezinmek", now=BASE)
    life.note_done("gezinmek", "boşta", now=BASE)
    b = life.doyma("gezinmek", now=BASE)
    check(0.0 < a < b < 1.0, f"satiation rises and stays < 1: {a} {b}")
    tau = _p()["doyma"]["tau_sn"]
    check(life.doyma("gezinmek", now=BASE + 10 * tau) < 0.01, "satiation fades")


def aliskanlik_sifir_gecmis():
    life, _ = _fresh()
    for h in range(24):
        check(life.aliskanlik("gezinmek", "boşta", now=_at(3, h)) == 0.0, f"no history → habit exactly 0 at {h}:00")
    v = life.view("boşta", now=BASE)
    check(all(x == 0.0 for x in v.aliskanlik.values()), "view habit exactly 0 with no history")


def aliskanlik_saat():
    life, _ = _fresh()
    for day in range(10):
        d = life.note_done("muzik_dinlemek", "oyun", now=_at(day, 23))
        life.note_outcome(d, 0.8, now=_at(day, 23) + 600)
    gece = life.aliskanlik("muzik_dinlemek", "oyun", now=_at(10, 23))
    sabah = life.aliskanlik("muzik_dinlemek", "oyun", now=_at(10, 10))
    baska = life.aliskanlik("muzik_dinlemek", "odaklı_iş", now=_at(10, 23))
    check(gece > 3 * sabah and gece > 0.0, f"habit stronger at its hour: {gece} vs {sabah}")
    check(baska < gece, "lower for another Eray activity")
    check(0.0 <= gece <= 1.0, "habit within 0..1")


def saat_geri():
    life, _ = _fresh()
    ileri = BASE + 3600
    d = life.note_done("gezinmek", "boşta", now=ileri)
    life.note_outcome(d, 0.9, now=ileri)
    life.note_eray_state("oyun", now=ileri)
    life.note_eray_state("boşta", now=ileri + 600)
    for f in (lambda: life.sevgi("gezinmek", now=BASE), lambda: life.doyma("gezinmek", now=BASE),
              lambda: life.aliskanlik("gezinmek", "boşta", now=BASE)):
        x = f()
        check(math.isfinite(x) and 0.0 <= x <= 1.0, f"clock back → finite in [0,1]: {x}")
    life.note_eray_state("oyun", now=BASE)   # clock jumped back mid-segment
    e = life.expected_liveliness(now=BASE)
    check(e is None or (math.isfinite(e) and 0.0 <= e <= 1.0), "rhythm survives clock back")


# ---------------------------------------------------------------- Eray's rhythm
def ritim_veri_yok():
    life, _ = _fresh()
    check(life.expected_liveliness(now=BASE) is None, "no rhythm data → None")
    check(life.rhythm_confidence(now=BASE) == 0.0, "no data → confidence exactly 0")


def ritim_aksam_oyun():
    life, _ = _fresh()
    for day in range(14):
        for hour, tur in ((1, "yok"), (9, "odaklı_iş"), (12, "geziniyor"), (13, "odaklı_iş"), (18, "boşta"),
                          (20, "oyun"), (23.5, "lucy_ile")):
            life.note_eray_state(tur, now=_at(day, hour))
    now = _at(14, 0.5)
    e22 = life.expected_liveliness(now=_at(14, 22))
    e10 = life.expected_liveliness(now=_at(14, 10))
    check(e22 is not None and e10 is not None and e22 > e10, f"evening games → livelier at 22:00: {e22} vs {e10}")
    c = life.rhythm_confidence(now=now)
    check(0.9 < c < 1.0, f"confidence grows with data days: {c}")


def ritim_kelime():
    life, path = _fresh()
    life.note_eray_state("YouTube - Kedi videosu", now=BASE)
    life.note_eray_state("C:\\Users\\Eray\\gizli.txt", now=BASE + 10)
    check(life.expected_liveliness(now=BASE + 20) is None, "title strings are rejected (closed vocabulary)")
    life.note_eray_state("away", now=BASE + 30)
    life.note_eray_state("oyun", now=BASE + 3600)
    raw = path.read_text(encoding="utf-8")
    check("YouTube" not in raw and "gizli" not in raw, "no title in life.json")
    from core.mind.initiative import ACTIVITY_PATTERNS

    check({n for n, _ in ACTIVITY_PATTERNS} <= set(life.ERAY_DURUMLARI), "ACTIVITY_PATTERNS names accepted")


def ritim_sinirli():
    life, path = _fresh()
    t = BASE
    for i in range(10_000):
        life.note_eray_state("oyun" if i % 2 else "odaklı_iş", now=t)
        t += 7.0
    # Yesterday is kept after 10k short alternations today.
    day0 = _at(0, 20)
    life.note_eray_state("lucy_ile", now=day0)
    life.note_eray_state("yok", now=day0 + 3 * 3600)
    life.note_eray_state("oyun", now=_at(1, 5))
    for i in range(10_000):
        life.note_eray_state("oyun" if i % 2 else "boşta", now=_at(1, 6) + i * 3.0)
    data = json.loads(path.read_text(encoding="utf-8"))
    check(len(json.dumps(data["ritim"])) < 200_000, "rhythm store bounded")
    check(life.expected_liveliness(now=_at(1, 21)) is not None, "yesterday evening still informs today")
    later = _at(40, 12)
    life.note_eray_state("boşta", now=later)
    life.note_eray_state("oyun", now=later + 60)
    check(life.rhythm_confidence(now=later + 120) < 0.5, "old days age out (retention ~two weeks)")


# ---------------------------------------------------------------- persistence
def kalicilik():
    life, path = _fresh()
    d = life.note_done("gezinmek", "boşta", now=BASE)
    life.note_outcome(d, 1.0, now=BASE + 10)
    s1, m1 = life.sevgi("gezinmek", now=BASE + 20), life.doyma("gezinmek", now=BASE + 20)
    life.reset_for_tests(str(path))
    check(abs(life.sevgi("gezinmek", now=BASE + 20) - s1) < 1e-12, "liking survives restart")
    check(abs(life.doyma("gezinmek", now=BASE + 20) - m1) < 1e-12, "satiation survives restart")


def bozuk_dosya():
    life, path = _fresh()
    path.write_text("{ bu json değil", encoding="utf-8")
    life.reset_for_tests(str(path))
    check(abs(life.sevgi("gezinmek", now=BASE) - 0.6) < 1e-12, "broken file → still decides with priors")
    baks = list(TMP.glob(path.name + ".*.bak"))
    check(len(baks) == 1, f"lossy read backed up: {baks}")
    life.note_done("gezinmek", "boşta", now=BASE)
    check(baks[0].exists() and baks[0].read_text(encoding="utf-8") == "{ bu json değil", "backup kept after write")
    check(isinstance(json.loads(path.read_text(encoding="utf-8")), dict), "new write is valid JSON")
    check(len(list(TMP.glob(path.name + ".*.bak"))) == 1, "next write does not create/overwrite backups")


def ritim_bozuk_kova():
    life, path = _fresh()
    good = f"{life._gun(BASE)}|10|oyun"
    path.write_text(json.dumps({"ritim": {"kova": {good: 600.0, "bozuk": 5.0, "1|2": 5.0, "x|3|oyun": 5.0,
                                                   f"{life._gun(BASE)}|25|oyun": 5.0,
                                                   f"{life._gun(BASE)}|4|uydurma": 5.0,
                                                   f"{life._gun(BASE)}|5|oyun": True}}}), encoding="utf-8")
    life.reset_for_tests(str(path))
    check(life.expected_liveliness(now=BASE + 3600) is not None, "malformed buckets do not crash liveliness")
    life.note_eray_state("oyun", now=BASE + 3600)   # exercises _prune
    kova = json.loads(path.read_text(encoding="utf-8"))["ritim"]["kova"]
    check(set(kova) == {good}, f"only the well-formed bucket kept: {kova}")
    check(len(list(TMP.glob(path.name + ".*.bak"))) == 1, "malformed buckets → lossy read backed up")


def kayit_sinirlari():
    life, path = _fresh()
    # [-0:] slice: as many open experiences as the ring size must not keep every closed one.
    for i in range(life._DENEYIM_SAKLA + 5):
        life._S["data"]["deneyimler"].append({"id": f"d{i}", "anahtar": "gezinmek", "at": BASE, "acik": True})
    for i in range(50):
        life._S["data"]["deneyimler"].append({"id": f"c{i}", "anahtar": "gezinmek", "at": BASE, "acik": False,
                                              "keyif": 0.1})
    life._S["loaded"] = True
    life._save()
    data = json.loads(path.read_text(encoding="utf-8"))
    check(all(r["acik"] for r in data["deneyimler"]), "ring full of open experiences → closed ones dropped")
    life, path = _fresh()
    for i in range(life._EDINILEN_SAKLA + 40):
        key = life.add_acquired(f"ilgi {chr(65 + i % 26)}{i}", "izle", "", "", 0.5, "", now=BASE + i)
        if i < 30:
            life.drop_acquired(key)
        life.note_done(key, "boşta", now=BASE + i)
    data = json.loads(path.read_text(encoding="utf-8"))
    check(len(data["edinilen"]) == life._EDINILEN_SAKLA, "acquired interests bounded")
    check(all(r["durum"] == "gecerli" for r in data["edinilen"].values()), "dropped interests pruned first")
    check(len(data["doyma"]) <= life._DOYMA_SAKLA, "satiation traces bounded")


def okunamazken_birlesir():
    life, path = _fresh()
    d0 = life.note_done("gezinmek", "boşta", now=BASE)
    life.note_outcome(d0, 0.5, now=BASE + 5)
    e0 = life.add_acquired("eski haritalar", "kurcala", "harita", "", 0.5, "", now=BASE)
    life.reset_for_tests(str(path))
    real = Path.read_text

    def fail(self, *a, **kw):
        if Path(self) == path:
            raise PermissionError("locked")
        return real(self, *a, **kw)

    Path.read_text = fail
    try:
        d1 = life.note_done("gezinmek", "boşta", now=BASE + 100)
        k1 = life.note_encounter("kuşlar", "izleme", 0.9, "", now=BASE + 100)
    finally:
        Path.read_text = real
    check(life.note_outcome(d1, 0.8, now=BASE + 110), "unread-time experience still closable after recovery")
    data = json.loads(path.read_text(encoding="utf-8"))
    ids = [r["id"] for r in data["deneyimler"]]
    check(d0 in ids and d1 in ids and len(set(ids)) == len(ids), f"file + unread-time experiences merged: {ids}")
    check(k1 in [r["id"] for r in data["karsilasmalar"]], "unread-time encounter merged")
    check(e0 in data["edinilen"], "file's acquired interest kept")
    # son_id must come from edinilen keys too: a lower stored son_id never reuses an e<N> key.
    data["son_id"] = 0
    data["deneyimler"], data["karsilasmalar"] = [], []
    path.write_text(json.dumps(data), encoding="utf-8")
    life.reset_for_tests(str(path))
    e1 = life.add_acquired("yeni ilgi", "izle", "", "", 0.5, "", now=BASE + 200)
    check(e1 != e0 and e0 in json.loads(path.read_text(encoding="utf-8"))["edinilen"], "no key collision")


def yeniden_baslatma_acik_deneyim():
    life, path = _fresh()
    d = life.note_done("gezinmek", "boşta", now=BASE)
    check([x["id"] for x in life.open_experiences()] == [d], "experience is open")
    life.reset_for_tests(str(path))
    check(life.open_experiences() == [], "open experience closed on restart")
    rec = next(x for x in json.loads(path.read_text(encoding="utf-8"))["deneyimler"] if x["id"] == d)
    check(rec["keyif"] is None and rec["acik"] is False, "closed without enjoyment")
    check(abs(life.sevgi("gezinmek", now=BASE + 5) - 0.6) < 1e-12, "liking unchanged after restart close")


def eszamanli():
    life, path = _fresh()

    def worker(i):
        for j in range(25):
            d = life.note_done("gezinmek", "boşta", now=BASE + i * 100 + j)
            life.note_outcome(d, 0.5, now=BASE + i * 100 + j)

    th = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in th:
        t.start()
    for t in th:
        t.join()
    data = json.loads(path.read_text(encoding="utf-8"))
    check(len([x for x in data["deneyimler"] if x["anahtar"] == "gezinmek"]) == 100, "4 threads → all recorded")
    check(not list(TMP.glob(path.name + "*.tmp")), "no leftover tmp files")


# ---------------------------------------------------------------- encounters, review, privacy
def karsilasma_ve_inceleme():
    life, _ = _fresh()
    k = life.note_encounter("kuşlar", "izleme", 0.9, "uzun uzun izledi", now=BASE)
    check(k.startswith("k"), "encounter id")
    d = life.note_done("bir_konuyu_kurcalamak", "boşta", amac_id="w12", now=BASE)
    life.note_outcome(d, 0.7, now=BASE + 5)
    life.note_done("gezinmek", "boşta", now=BASE)   # no goal → not in review
    u = life.unreviewed()
    check([x["id"] for x in u["karsilasmalar"]] == [k], "unreviewed encounters")
    check([x["id"] for x in u["deneyimler"]] == [d], "only closed goal experiences for review")
    life.mark_reviewed([k, d])
    u = life.unreviewed()
    check(u["karsilasmalar"] == [] and u["deneyimler"] == [], "mark_reviewed")


def gizlilik():
    life, path = _fresh()
    d = life.note_done("erayin_oyununu_izlemek", "görüşme", kanit="toplantıdaki yüzler", now=BASE)
    life.note_outcome(d, 0.5, kanit="toplantı notu", now=BASE + 1)
    raw = path.read_text(encoding="utf-8")
    check("toplantı" not in raw, "no evidence stored during görüşme")
    import types

    fake = types.ModuleType("perception.omni_watch")
    fake.status = lambda: {"paused": True}
    old = sys.modules.get("perception.omni_watch")
    sys.modules["perception.omni_watch"] = fake
    try:
        life.note_done("erayla_izlemek", "izliyor", kanit="duraklatılmış sahne", now=BASE + 2)
        k = life.note_encounter("gizli konu", "izleme", 0.9, "duraklatılmış", now=BASE + 3)
    finally:
        if old is None:
            sys.modules.pop("perception.omni_watch", None)
        else:
            sys.modules["perception.omni_watch"] = old
    raw = path.read_text(encoding="utf-8")
    check("duraklatılmış" not in raw and "gizli konu" not in raw and k == "", "nothing stored while Omni paused")
    life.note_done("gezinmek", "boşta", kanit="x" * 5000, now=BASE + 4)
    rec = json.loads(path.read_text(encoding="utf-8"))["deneyimler"][-1]
    check(len(rec["kanit"]) <= 200, "evidence capped")


def hatirlama_izi():
    life, _ = _fresh()
    check(life.recall_trace("m1", now=BASE) == 0.0, "no trace at start")
    life.note_recalled("m1", now=BASE)
    a = life.recall_trace("m1", now=BASE)
    check(0.0 < a <= 1.0, "recall leaves a trace")
    check(life.recall_trace("m1", now=BASE + 30 * DAY) < 0.01, "trace fades")


def gorunum():
    life, _ = _fresh()
    v = life.view("boşta", now=BASE)
    keys = {e.anahtar for e in v.etkinlikler}
    check(keys == set(v.sevgi) == set(v.doyma) == set(v.aliskanlik), "view maps cover the catalog")
    try:
        v.sevgi["gezinmek"] = 0.0
        check(False, "view is read-only")
    except TypeError:
        check(True, "view maps are read-only")


def prompt_sayisiz():
    life, _ = _fresh()
    for i in range(3):
        d = life.note_done("gezinmek", "boşta", now=BASE + i)
        life.note_outcome(d, 1.0, now=BASE + i)
    life.add_acquired("1990'lar müziği", "dinle", "90lar", "", 0.6, "", now=BASE)
    line = life.prompt_line(now=BASE + 10)
    check(line and not any(c.isdigit() for c in line), f"prompt line has no digits: {line!r}")
    check(len(line) <= 600, "prompt line bounded")


def kaynak_denetimi():
    src = (ROOT / "core" / "mind" / "life.py").read_text(encoding="utf-8")
    low = src.casefold()
    for bad in (".hour ==", ".hour <", "per_hour", "cooldown", "min_gap", "sleep(", "from soul import mood",
                "soul.mood", "max_", "interval"):
        check(bad not in low, f"life.py has no {bad!r} (ADR-044 / lock order)")


def main():
    sevgi_onsel()
    sevgi_ogrenir()
    sevgi_soner()
    edinilen_duser()
    persona_birakilamaz()
    doyma()
    aliskanlik_sifir_gecmis()
    aliskanlik_saat()
    saat_geri()
    ritim_veri_yok()
    ritim_aksam_oyun()
    ritim_kelime()
    ritim_sinirli()
    kalicilik()
    bozuk_dosya()
    ritim_bozuk_kova()
    kayit_sinirlari()
    okunamazken_birlesir()
    yeniden_baslatma_acik_deneyim()
    eszamanli()
    karsilasma_ve_inceleme()
    gizlilik()
    hatirlama_izi()
    gorunum()
    prompt_sayisiz()
    kaynak_denetimi()
    print(f"LIFE STORE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
