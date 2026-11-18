"""D6 (canlı test 3) — laf sokma ayarı: kırgınlık sürer, aynı laf üst üste sokulmaz.

Lucy "göğsüme dürttün"ü 5 cevap art arda açtı; Eray kırgınlığın sürmesini ama lafın duruma göre, arada gelmesini
istiyor (sahte/kalıp hissettirmesin).
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    from soul import affect, mood
    from soul.affect import grievances as G

    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="jab_")) / "mood.json"
    mood.reset()
    for _ in range(3):
        affect.appraise(affect.AffectEvent("touch", sub="poke", region="chest", intensity=0.7))
    g0 = G.open_list(mood._load())[0]
    res0 = g0[1]
    check("henüz söylemedin" in affect.prompt_block(), "ilk başta söylemek doğal")

    mood.on_lucy_reply("Göğsüme kaç kere dürtüp durdun, sayısını ben mi tutayım?")
    block = affect.prompt_block()
    check("TEKRAR ETME" in block, f"az önce söyledi → tekrar etme:\n{block}")
    mood.on_lucy_reply("Peki, ne istiyorsun?")
    check("TEKRAR ETME" in affect.prompt_block(), "bir cevap sonra hâlâ tekrar yok")
    mood.on_lucy_reply("Tamam.")
    check("laf sokma, ton yeter" in affect.prompt_block(), "birkaç cevap: yalnız ton")
    for _ in range(3):
        mood.on_lucy_reply("Hı hı.")
    check("kısa bir iğne" in affect.prompt_block(), "dinlendikten sonra uygun anda iğne izni")
    g1 = G.open_list(mood._load())[0]
    check(g1[0]["mentions"] == 1 and g1[1] >= res0 * 0.9, "kırgınlık sürüyor (söylemek onu silmez)")
    print(f"LAF SOKMA AYARI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
