"""D6 (canlı test 3) — laf sokma ayarı: kırgınlık sürer, aynı laf üst üste sokulmaz.

Lucy "göğsüme dürttün"ü 5 cevap art arda açtı; Eray kırgınlığın sürmesini ama lafın duruma göre, arada gelmesini
istiyor (sahte/kalıp hissettirmesin).

C3 (ADR-044): bayrak `canlilik.v1` açıkken ipucu cevap sırasından değil, son söyleyişin zamanla sönen izinden gelir
(`ic_dunya.kuslik.sitem_izi_tau_sn`); cevap sıralı yol bayrak kapalı kalır. Ayrıntılı sayaçsızlık testi
`tests/affect_traces_test.py`.
"""
import contextlib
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
    import config.settings  # noqa: F401 — .env'i override=True ile yükler; bayrak ortamı ONDAN SONRA yazılır
except ImportError:
    pass

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def bayrak(on: bool):
    old = os.environ.get("JARVIS_CANLILIK_V1")
    os.environ["JARVIS_CANLILIK_V1"] = "1" if on else "0"
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            os.environ["JARVIS_CANLILIK_V1"] = old


def _durttu():
    from soul import affect, mood
    from soul.affect import grievances as G

    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="jab_")) / "mood.json"
    mood.reset()
    for _ in range(3):
        affect.appraise(affect.AffectEvent("touch", sub="poke", region="chest", intensity=0.7))
    return G.open_list(mood._load())[0][1]


def cevap_sirali():
    """Bayrak kapalı (eski yol): ipucu Lucy'nin cevap sırasından."""
    from soul import affect, mood
    from soul.affect import grievances as G

    with bayrak(False):
        res0 = _durttu()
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


def zamanla():
    """Bayrak açık (C3): aynı akış, ipucu söyleyişin zamanla sönen izinden; cevap sayısı değiştirmez."""
    from core.mind import urges
    from soul import affect, mood
    from soul.affect import grievances as G

    clock = [time.time()]
    with bayrak(True), patch.object(time, "time", lambda: clock[0]):
        res0 = _durttu()
        check("henüz söylemedin" in affect.prompt_block(), "ilk başta söylemek doğal (bayrak açık)")
        mood.on_lucy_reply("Göğsüme kaç kere dürtüp durdun, sayısını ben mi tutayım?")
        for text in ("Peki, ne istiyorsun?", "Tamam.", "Hı hı.", "Hı hı.", "Hı hı."):
            mood.on_lucy_reply(text)
            check("TEKRAR ETME" in affect.prompt_block(), "cevaplar izi söndürmez (saat durağan)")
        tau = float(urges.params()["kuslik"]["sitem_izi_tau_sn"])
        clock[0] += 1.2 * tau
        check("laf sokma, ton yeter" in affect.prompt_block(), "iz yarı sönünce: yalnız ton")
        clock[0] += 3.0 * tau
        check("kısa bir iğne" in affect.prompt_block(), "iz sönünce uygun anda iğne izni")
        g1 = G.open_list(mood._load())[0]
        check(g1[0]["mentions"] == 1 and g1[1] >= res0 * 0.8, "kırgınlık sürüyor (söylemek onu silmez)")
        mood.flush()


def main():
    cevap_sirali()
    zamanla()
    print(f"LAF SOKMA AYARI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
