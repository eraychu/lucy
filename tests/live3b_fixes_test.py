"""Canlı test 3b (2026-11-19) düzeltmeleri — kök nedenler loglardan bulundu.

E1 Ctrl+C: terminalden kopyalarken Lucy kapanıyordu (iki kez) → tek basış kapatmaz.
E7 Ses: söz kesme Fish'i 60 sn kapatıyordu → sonraki cevap anahtarsız yedeğe düşüp sessiz kalıyordu.
E9 Router: Groq gpt-oss 80 belirteçte JSON'u yarım bırakıyordu (400) → düşünme düşük, sınır 400.
Diğer düzeltmeler (onay sorusu, anlatım otoritesi, geri getirme, çoklu monitör, pano) bu dosyaya eklendikçe büyür.
"""
import os
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def ctrl_c():
    from core import lifecycle

    quits = []
    with patch.object(lifecycle, "request_quit", lambda reason="": quits.append(reason)):
        lifecycle._LAST_INTERRUPT[0] = 0.0
        check(lifecycle.on_interrupt(now=1000.0) is False and not quits, "tek Ctrl+C kapatmaz (kopyalama)")
        check(lifecycle.on_interrupt(now=1010.0) is False and not quits, "10 sn sonra ikinci basış yine ilk sayılır")
        check(lifecycle.on_interrupt(now=1011.5) is True and quits, "3 sn içinde ikinci basış kapatır")
    src = (ROOT / "run_jarvis3d.py").read_text(encoding="utf-8")
    check("on_interrupt" in src and 'request_quit("Ctrl+C")' not in src, "masaüstü uygulaması yeni işleyiciyi kullanır")


def fish_not_disabled_on_barge_in():
    from voice import speaker as S

    cls =next(c for c in vars(S).values() if isinstance(c, type) and hasattr(c, "_try_fish"))
    sp = cls.__new__(cls)
    sp._fish_block_until = 0.0
    stop = threading.Event()
    stop.set()
    with patch("tools.fish_voice.available", return_value=True), \
         patch("tools.fish_voice.synthesize", return_value=None):
        check(sp._try_fish("merhaba", stop) is None, "kesilen sentez None")
    check(sp._fish_block_until == 0.0, "söz kesme Fish'i devre dışı BIRAKMAZ")
    with patch("tools.fish_voice.available", return_value=True), \
         patch("tools.fish_voice.synthesize", return_value=None):
        sp._try_fish("merhaba", threading.Event())
    check(sp._fish_block_until > 0, "gerçek Fish arızası yine kısa süre devre dışı bırakır")


def router_request():
    src = (ROOT / "core" / "router.py").read_text(encoding="utf-8")
    check('"reasoning_effort": "low"' in src and "max_tokens=400" in src, "Groq yönlendirici düşünmeyi kısar, JSON yarım kalmaz")


def main():
    ctrl_c()
    fish_not_disabled_on_barge_in()
    router_request()
    print(f"CANLI TEST 3B DUZELTMELERI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
