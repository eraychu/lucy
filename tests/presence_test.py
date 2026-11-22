"""Faz B — Varlık otoritesi (ADR-032): Eray yokken Lucy sesli söylenmez; dönüşü fark eder."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core import presence as P  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def test_machine():
    m = P.PresenceMachine(since=0.0)
    check(m.observe(10.0, 5.0) is None and m.state == "present", "etkin")
    check(m.observe(200.0, 190.0) == "idle", "3 dk girdi yok → boşta")
    check(m.observe(600.0, 590.0, media_audio=0.05) is None and m.state == "idle",
          "medya çalıyorsa (izliyor olabilir) yok sayılmaz")
    check(m.observe(700.0, 690.0) == "away", "8 dk girdi + ses yok → yok")
    check(abs(m.away_started - 10.0) < 1e-6, "yokluk son girdiden sayılır")
    check(m.observe(1510.0, 0.0) == "present", "dönüş")
    v = m.view(1520.0)
    check(v["returned"] and abs(v["last_away_minutes"] - 25.0) < 0.1, f"25 dk yoktu: {v}")
    check(not m.view(1510.0 + P.RETURN_WINDOW_SEC + 1)["returned"], "dönüş penceresi biter")
    m2 = P.PresenceMachine(since=0.0)
    m2.observe(300.0, 300.0)
    m2.note_voice(310.0)
    check(m2.observe(320.0, 320.0) == "present", "ses de varlık kanıtı")


def test_module_and_gate():
    from core import bus
    from core.mind import initiative as I

    I.reset_for_tests()
    seen = []
    bus.subscribe(bus.PRESENCE_CHANGED, lambda **p: seen.append(p), module="presence_test")
    P.observe(600.0, 0.0, now=10_000.0)
    check(P.state() == "away" and seen and seen[-1]["new"] == "away", f"olay yayınlandı: {seen}")
    ctx = I.Context("boşta", "", 600.0, 0.0, False, 1e9)
    for intent in ("inner_monologue", "callout", "watch", "jealousy"):
        ok, why = I.allows_speech(intent, ctx)
        check(not ok and "Eray yok" in why, f"{intent}: yokken sesli konuşmaz ({why})")
    check("bilgisayarın başında değil" in P.prompt_line(now=10_000.0), "bilinç satırı")
    P.note_voice(now=10_000.0 + 1500.0)
    check(P.state() == "present", "Eray konuştu → burada")
    line = P.prompt_line(now=10_000.0 + 1530.0)
    check("döndü" in line and "yoktu" in line, f"dönüş satırı: {line}")
    with patch.object(P, "_enabled", lambda: False):
        P.observe(600.0, 0.0, now=20_000.0)
        check(P.audible_ok()[0], "bayrak kapalı → eski davranış")
    I.reset_for_tests()
    check(P.state() == "present", "test sıfırlaması")


def test_inner_monologue_silent_when_away():
    from core import inner_monologue as M
    from core.mind import initiative as I

    I.reset_for_tests()
    P.observe(900.0, 0.0)
    spoken = []
    with patch.object(I, "_call", lambda name, *a: spoken.append(name) or True), \
            patch.object(I, "sense", lambda: I.Context("boşta", "", 900.0, 0.0, False, 1e9)), \
            patch.object(I, "_triggers", lambda ctx: [("sikilma", "sıkılma eşiği 0.4")]), \
            patch.object(I, "boredom", lambda now=None: 0.7):
        I.tick()
    check("speak" not in spoken, f"yokken inisiyatif konuşmadı: {spoken}")
    I.reset_for_tests()
    check(callable(M.speak), "iç ses modülü yerinde")


def main():
    for fn in (test_machine, test_module_and_gate, test_inner_monologue_silent_when_away):
        fn()
    print(f"VARLIK TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
