"""C6 T5a — Eray's state (tone) adaptation, no schema bump.

- `schema.ton_etiketleri`: Understanding's free `ton` -> closed `ERAY_HALLERI` labels (format work; unknown dropped).
- The Understanding prompt lists the closed set.
- `appraisal`: ONE tone-ring entry per utterance, the trigger label merged with the `meta["ton"]` labels (replace,
  not append); `arbiter._tonlar` reads the joined labels.
- Snapshot: "Eray'ın şu anki hâli" line, number-free; low confidence adds "(emin değilsin)"; sad/tired -> soft voice.
- `life.Etkinlik.eray_hali` from persona; `advertisers.eray_hali_uyumu`: `uzgun` lowers `hobi:erayla_ugrasmak`.
- Persona keys ⊆ ERAY_HALLERI; the persona line has no length cap / style table.
Offline; mood store in a temp dir.
"""
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    import config.settings  # noqa: F401  (.env loads with override=True; env below is written after it)
except ImportError:
    pass
TMP = Path(tempfile.mkdtemp(prefix="tone_adapt_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_MOOD_FILE"] = str(TMP / "mood_default.json")

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def test_hal_ayristirma():
    from core.understanding.schema import ERAY_HALLERI, ton_etiketleri

    check(ton_etiketleri("aceleci") == ("aceleci",), "single label")
    check(ton_etiketleri("Üzgün, yorgun / üzgün") == ("uzgun", "yorgun"), "folded, dedup, order kept")
    check(ton_etiketleri("çok mutlu ve coşkulu") == (), "free text outside the set -> no label")
    check(ton_etiketleri("notr, sakaci") == ("sakaci",), "notr dropped beside a real label")
    check(ton_etiketleri("notr") == ("notr",), "notr alone kept")
    check(ton_etiketleri(None) == () and ton_etiketleri("") == (), "empty")
    check(all(re.fullmatch(r"[a-z_]+", k) for k in ERAY_HALLERI), "ascii ids")


def test_prompt_kumesi():
    from core import understanding as U
    from core.understanding.schema import ERAY_HALLERI

    line = next(x for x in U.SYSTEM.splitlines() if x.startswith("- ton:"))
    check(all(f"{k}=" in line for k in ERAY_HALLERI), f"prompt lists the closed set: {line}")


def _fresh_data():
    return {"tone": [], "appraisals": []}


def test_ton_halkasi():
    from core.mind import arbiter
    from soul.affect import appraisal as A

    d = _fresh_data()
    A.utterance(d, "hadi çabuk", "", now=100.0, leaving=False, tired=False, hal=("aceleci",))
    check(len(d["tone"]) == 1 and d["tone"][-1]["tone"] == "aceleci", f"hal replaces notr: {d['tone']}")
    A.utterance(d, "haha", "joke", now=101.0, leaving=False, tired=False, hal=("neseli", "sakaci"))
    check(len(d["tone"]) == 2, "one entry per utterance (no second append)")
    check(d["tone"][-1]["tone"] == "sakaci, neseli", f"trigger + hal merged: {d['tone'][-1]}")
    check(arbiter._tonlar(d["tone"][-1]["tone"]) == ("sakaci", "neseli"), "arbiter reads the joined labels")
    A.utterance(d, "neyse", "", now=102.0, leaving=False, tired=False)
    check(d["tone"][-1]["tone"] == "notr" and d["tone"][-1]["emin"] is True, "no hal -> notr")
    A.utterance(d, "x", "", now=103.0, leaving=False, tired=False, hal=("uzgun",), hal_emin=False)
    check(d["tone"][-1]["emin"] is False, "confidence kept")
    check(A.tone_summary(d) in ("sakaci, neseli", "sakaci, uzgun", "neseli, sakaci", "aceleci, sakaci"),
          f"summary per label: {A.tone_summary(d)}")


def test_appraise_meta_ton():
    from soul import mood
    from soul.affect import AffectEvent, appraise

    old = mood.MOOD_PATH
    mood.flush()
    try:
        mood.MOOD_PATH = TMP / "mood.json"
        mood.reset()
        appraise(AffectEvent(kind="utterance", text="of bugün hiç keyfim yok",
                             meta={"tutum": [], "ton": "üzgün, yorgun", "guven": 0.4}))
        son = mood._load()["tone"][-1]
        check(son["tone"] == "uzgun, yorgun" and son["emin"] is False, f"meta ton -> ring: {son}")
        n = len(mood._load()["tone"])
        appraise(AffectEvent(kind="utterance", text="tamam", meta={"tutum": []}))
        check(len(mood._load()["tone"]) == n + 1, "T1 meta without ton still writes one entry")
    finally:
        mood.flush()
        mood.MOOD_PATH = old


def _snap(**kw):
    from soul.affect.snapshot import AffectSnapshot

    base = dict(label="calm", label_text="dengeli", bond="yakin", bond_tr="yakın", axes={"anger": 0.0},
                valence=0.0, patience=0.7)
    base.update(kw)
    return AffectSnapshot(**base)


def test_blok_satiri():
    s = _snap(hal=("uzgun", "yorgun"), hal_emin=True, last_tone="uzgun, yorgun")
    block = s.prompt_block()
    line = next(x for x in block.splitlines() if "şu anki hâli" in x)
    check("üzgün" in line and "yorgun" in line and not re.search(r"\d", line), f"state line: {line}")
    check("emin değilsin" not in line, "confident: no hedge")
    check(s.expression().caring, "sad -> soft voice")
    unsure = _snap(hal=("aceleci",), hal_emin=False).prompt_block()
    check("(emin değilsin)" in unsure, "low confidence hedge")
    check("şu anki hâli" not in _snap(hal=("notr",)).prompt_block(), "notr: no line")


def test_snapshot_build_taze():
    from soul import mood
    from soul.affect import snapshot as S

    old = mood.MOOD_PATH
    mood.flush()
    try:
        mood.MOOD_PATH = TMP / "mood_snap.json"
        mood.reset()
        now = time.time()
        with mood._LOCK:
            data = mood._load()
            data["tone"] = [{"t": now - 30, "tone": "aceleci", "emin": False}]
            mood._save(data)
        snap = S.build(now=now)
        check(snap.hal == ("aceleci",) and snap.hal_emin is False, f"fresh state read: {snap.hal}")
        stale = S.build(now=now + S.HAL_TAZE_SN + 60)
        check(stale.hal == (), "stale entry -> no current state")
    finally:
        mood.flush()
        mood.MOOD_PATH = old


def test_hakem_bayat_ton():
    """A stale state entry must not keep steering `hobi:` choices (arbiter freshness, same window as the snapshot)."""
    from core.mind import arbiter
    from soul import mood
    from soul.affect import appraisal as A

    old = mood.MOOD_PATH
    mood.flush()
    try:
        mood.MOOD_PATH = TMP / "mood_arb.json"
        mood.reset()
        now = time.time()
        with mood._LOCK:
            data = mood._load()
            data["tone"] = [{"t": now - 30, "tone": "uzgun", "emin": True}]
            mood._save(data)
        check(arbiter._eray_tonu(now) == "uzgun", "fresh state read by the arbiter")
        check(arbiter._eray_tonu(now + A.TON_TAZE_SN + 60) == "", "stale state -> no arbiter tone")
    finally:
        mood.flush()
        mood.MOOD_PATH = old


def test_persona_maddesi():
    import yaml

    from core.understanding.schema import ERAY_HALLERI

    p = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))
    six = p["identity"].split("### 6.")[1].split("### 7.")[0]
    check("şu anki hâli" in six, "### 6 names the state line")
    keys = set()
    for row in p["yasam"]["etkinlikler"].values():
        keys |= set((row.get("eray_hali") or {}).keys())
    check(keys and keys <= set(ERAY_HALLERI), f"persona eray_hali keys ⊆ ERAY_HALLERI: {keys - set(ERAY_HALLERI)}")


def test_kalip_yok():
    import yaml

    p = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))
    six = p["identity"].split("### 6.")[1].split("### 7.")[0]
    line = six[six.index("Eray'ın hâline"):]
    line = line[:line.index("\n  -")] if "\n  -" in line else line
    check(not re.search(r"\d", line), f"no length cap / numbers in the tone line: {line}")
    src = (ROOT / "soul" / "affect" / "snapshot.py").read_text(encoding="utf-8")
    check("kelime" not in src.split("HAL_TAZE_SN")[1].split("def _hal_tr")[0], "no word-count style table")


def test_hakem_bileseni():
    from core.mind import advertisers as AD
    from core.mind import life

    row = {"ad": "Eray'la uğraşmak", "fiil": "takil", "eray_hali": {"uzgun": -0.8, "sakaci": 0.6, "bilinmez": 1,
                                                                       "neseli": "x"}}
    e = life._from_persona("erayla_ugrasmak", row)
    check(e.eray_hali == {"uzgun": -0.8, "sakaci": 0.6}, f"unknown labels / non-numbers dropped: {e.eray_hali}")
    check(AD.eray_hali_uyumu(SimpleNamespace(eray_tonlari=()), e) is None, "no state -> no component")
    check(AD.eray_hali_uyumu(SimpleNamespace(eray_tonlari=("aceleci",)), e) is None, "no tendency -> no component")
    sad = AD.eray_hali_uyumu(SimpleNamespace(eray_tonlari=("uzgun",)), e)
    play = AD.eray_hali_uyumu(SimpleNamespace(eray_tonlari=("sakaci",)), e)
    check(sad.x < 0.5 < play.x, f"uzgun lowers, sakaci lifts: {sad.x} {play.x}")
    check(sad.kip == "gerekli" and not re.search(r"\d", sad.neden), f"number-free reason: {sad.neden}")
    real = next(x for x in life.catalog() if x.anahtar == "erayla_ugrasmak")
    check(AD.eray_hali_uyumu(SimpleNamespace(eray_tonlari=("uzgun",)), real).x < 0.5, "persona: sad lowers teasing")


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print(f"tone_adapt_test: {PASS} checks OK")


if __name__ == "__main__":
    main()
