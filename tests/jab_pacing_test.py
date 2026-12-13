"""D6 (canlı test 3) — laf sokma ayarı: kırgınlık sürer, aynı laf üst üste sokulmaz.

Lucy "göğsüme dürttün"ü 5 cevap art arda açtı; Eray kırgınlığın sürmesini ama lafın duruma göre, arada gelmesini
istiyor (sahte/kalıp hissettirmesin).

C3 (ADR-044): ipucu cevap sırasından değil, son söyleyişin zamanla sönen izinden gelir
(`ic_dunya.kuslik.sitem_izi_tau_sn`). Ayrıntılı sayaçsızlık testi
`tests/affect_traces_test.py`.
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
try:
    import config.settings  # noqa: F401 — .env'i override=True ile yükler
except ImportError:
    pass

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _durttu():
    from soul import affect, mood
    from soul.affect import grievances as G

    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="jab_")) / "mood.json"
    mood.reset()
    for _ in range(3):
        affect.appraise(affect.AffectEvent("touch", sub="poke", region="chest", intensity=0.7))
    return G.open_list(mood._load())[0][1]


def zamanla():
    """C3: ipucu söyleyişin zamanla sönen izinden; cevap sayısı değiştirmez."""
    from core.mind import urges
    from soul import affect, mood
    from soul.affect import grievances as G

    clock = [time.time()]
    with patch.object(time, "time", lambda: clock[0]):
        res0 = _durttu()
        check("henüz dile getirmedin" in affect.prompt_block(), "ilk başta söylemek doğal")
        gid = G.gid(G.open_list(mood._load())[0][0])
        mood.on_lucy_reply("Göğsüme kaç kere dürtüp durdun, sayısını ben mi tutayım? [sitem: %s]" % gid)
        for text in ("Peki, ne istiyorsun?", "Tamam.", "Hı hı.", "Hı hı.", "Hı hı."):
            mood.on_lucy_reply(text)
            # Slice 4b turned the hint from an instruction ("TEKRAR ETME") into facts: how many times and how long ago.
            block = affect.prompt_block()
            check("1 kez dile getirdin, en son az önce" in block, "cevaplar izi söndürmez (saat durağan)")
        tau = float(urges.params()["kuslik"]["sitem_izi_tau_sn"])
        clock[0] += 1.2 * tau
        check("1 kez dile getirdin, en son" in affect.prompt_block() and "az önce" not in affect.prompt_block().split(
            "dile getirdin, en son", 1)[1][:12], "zaman geçince 'en son' yaşı büyür (olgu, talimat değil)")
        clock[0] += 3.0 * tau
        check("dk önce" in affect.prompt_block() or "saat önce" in affect.prompt_block(), "iz sönünce yaş hâlâ olgu")
        check("laf sokabilir" in affect.prompt_block(), "kırgınlığı belli etmek serbest (art arda değil, söner)")
        g1 = G.open_list(mood._load())[0]
        check(g1[0]["mentions"] == 1 and g1[1] >= res0 * 0.8, "kırgınlık sürüyor (söylemek onu silmez)")
        mood.flush()


def main():
    zamanla()
    print(f"LAF SOKMA AYARI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
