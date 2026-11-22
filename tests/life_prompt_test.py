"""Y1 Task 10 (ADR-058) — consciousness lines, persona section 9, inner-voice wish context.

Data isolation is fail-closed: life/will stores must resolve under a temp dir or the test aborts.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="life_prompt_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _guard():
    from core.mind import life, will

    tmp = TMP.resolve()
    for store in (life.STORE, will.STORE):
        if tmp not in Path(store).resolve().parents:
            raise SystemExit(f"ABORT: store not under temp dir: {store}")
    if "soul.mood" in sys.modules:
        from soul import mood

        mood.MOOD_PATH = TMP / "mood.json"
    return life, will


def _decide(arbiter, tur, secilen, ipucu):
    now = time.time()
    with arbiter._LOCK:
        arbiter._S.halka.append({
            "id": f"t{len(arbiter._S.halka)}", "at": now, "secilen": secilen, "tur": tur, "etkinlik": "",
            "ipucu": ipucu, "skor": 1.0, "bilesenler": {}, "ikinci": "", "ikinci_engel": "", "tetikler": [],
            "kaynak": "test", "neden_tr": "canım çekti", "sonuc": "yapildi" if tur != "hic" else "",
            "kanitli": tur != "hic", "deneyim_id": ""})


def _lines(block, key):
    return [ln for ln in block.splitlines() if key in ln]


def bilinc_satirlari():
    life, will = _guard()
    from core import consciousness
    from core.mind import arbiter

    life.reset_for_tests(str(TMP / "life_a.json"))
    arbiter.reset_for_tests()
    _decide(arbiter, "el", "hobi:gezinmek", "biraz ekranda gezindin")
    block = consciousness.prompt_block()
    check("Az önce kendiliğinden" in block, "did-line missing")
    check("Sevdiğin şeyler" in block, "liked-line missing")
    for key in ("Az önce kendiliğinden", "Sevdiğin şeyler"):
        for ln in _lines(block, key):
            check(not any(c.isdigit() for c in ln), f"digits in line: {ln}")
    check(len(block) <= 3000, "block over BLOCK_MAX")
    check("Son cümlelerin" in block, "'Son cümlelerin' line dropped")


def hic_satiri_yok():
    _guard()
    from core import consciousness
    from core.mind import arbiter

    arbiter.reset_for_tests()
    _decide(arbiter, "hic", "hic", "")
    check("Az önce kendiliğinden" not in consciousness.prompt_block(), "hic produced a did-line")


def persona_bolumu():
    from soul import persona

    check("### 9. Kendi hayatın" in persona.identity(), "persona section 9 missing")
    check("### 8. İraden" in persona.identity(), "section 8 lost")


def istek_baglami():
    life, will = _guard()
    from core import inner_monologue

    life.reset_for_tests(str(TMP / "life_b.json"))
    v = life.view("")
    top = max(v.etkinlikler, key=lambda e: v.sevgi[e.anahtar])
    ctx = inner_monologue._desire_context()
    check("Sevdiğin şeyler" in ctx and top.ad in ctx, f"most liked missing: {top.ad!r} / {ctx!r}")
    check(not any(c.isdigit() for c in ctx.split("Sevdiğin şeyler", 1)[1]), "digits in likes/goals context")


if __name__ == "__main__":
    for fn in (bilinc_satirlari, hic_satiri_yok, persona_bolumu, istek_baglami):
        fn()
    print(f"life_prompt_test: {PASS} checks passed")
