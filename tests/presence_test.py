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
    # B (2026-11-30): a return needs evidence — one input reading does not end an absence; input must continue.
    check(m.observe(1496.0, 0.5) is None and m.state == "away", "tek girdi dönüş sayılmaz")
    check(m.observe(1504.0, 0.5) is None and m.state == "away", "girdi sürmedi → hâlâ yok")
    check(m.observe(1512.0, 0.5) == "present", "dönüş (girdi sürdü)")
    v = m.view(1520.0)
    check(v["returned"] and abs(v["last_away_minutes"] - 25.0) < 0.1, f"25 dk yoktu: {v}")
    check(not m.view(1512.0 + P.RETURN_WINDOW_SEC + 1)["returned"], "dönüş penceresi biter")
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
    check(callable(M.say_own), "iç ses modülü yerinde (her own decided line)")


def test_remote_contact_keeps_away():
    """Eray 2026-11-26: a phone message is contact, not presence — away (and autonomy) holds; Lucy is told."""
    P.reset_for_tests()
    with patch.object(P, "_enabled", return_value=True):
        P.observe(700.0, now=1000.0)
        check(P.state() == "away", "8+ dk girdi yok → yok")
        P.note_remote("telefondan selam", now=1010.0)
        P._on_user_activity(text="telefondan selam")      # the brain's USER_ACTIVITY for that phone turn
        check(P.state() == "away", "telefon mesajı 'başında' sayılmaz")
        v = P.view(1020.0)
        check(v["remote"] and v["remote_ago_sec"] == 10, "görünüm: uzaktan ulaşıyor")
        line = P.prompt_line(1020.0)
        check("telefondan" in line and "sende" in line, "bilinç satırı: telefondan yazıyor, PC sende")
        P._on_user_activity(text="masada yazılı söz")     # 6m: a typed / HTTP / WS turn is NOT presence evidence, whoever sent it
        check(P.state() == "away", "6m: USER_ACTIVITY metni (yazılı/HTTP) 'başında' yapmaz")
        P.note_voice(now=1025.0)                          # words heard through the microphone loop (voice/listener) are
        check(P.state() == "present" and not P.view(1030.0)["remote"], "PC'den söz (mikrofon) → başında")
    P.reset_for_tests()


def test_own_input_is_not_eray():
    """Live 2026-11-26: Lucy's own click reset Windows' input clock and read as `away → present`."""
    P.reset_for_tests()
    with patch.object(P, "_enabled", return_value=True):
        t = 50_000.0
        P.observe(5.0, now=t)                      # Eray's real input at t-5
        P.observe(900.0, now=t + 895.0)
        check(P.state() == "away", "Eray uzakta")
        with patch.object(P.time, "time", return_value=t + 900.0):
            span = P.own_input().__enter__()       # Lucy clicks at t+900..t+903
        with patch.object(P.time, "time", return_value=t + 903.0):
            span.__exit__(None, None, None)
        P.observe(0.5, now=t + 903.2)              # the OS says "input 0.5 s ago" — it was hers
        check(P.state() == "away", "kendi tıklaması Eray'ın dönüşü sayılmaz")
        P.observe(0.2, now=t + 960.0)              # a real input long after her span: one input is only a blip (B)
        check(P.state() == "away", "tek gerçek girdi henüz dönüş değil")
        P.observe(0.2, now=t + 968.0)
        P.observe(0.2, now=t + 976.0)              # ... but it continues
        check(P.state() == "present", "Eray'ın sürdürdüğü gerçek girdi dönüştür")
    P.reset_for_tests()


# Live 2026-11-29 02:58:37-03:12:50 (`logs/system.log` [presence]): music playing, nobody at the PC. Offsets (s) of the
# logged transitions; "idle" = the 1 Hz initiative reading was above the media threshold, "away" = below it (or a
# no-audio observer read 0). 74 transitions in 14.2 min under the old code.
_FLAP_1 = [(0.0, 0), (1.8, 1), (2.8, 0), (14.8, 1), (16.1, 0), (21.8, 1), (22.8, 0), (23.8, 1), (25.8, 0), (26.2, 1),
           (26.8, 0), (27.8, 1), (28.8, 0), (31.8, 1), (32.8, 0), (34.8, 1), (35.8, 0), (36.2, 1), (38.8, 0),
           (42.8, 1), (43.8, 0), (44.8, 1), (45.8, 0)]
_FLAP_2 = [(642.2, 0), (651.2, 1), (652.6, 0), (655.2, 1), (656.2, 0), (659.2, 1), (660.2, 0), (662.2, 1),
           (664.2, 0), (666.2, 1), (667.2, 0), (670.2, 1), (671.2, 0), (691.2, 1), (692.2, 0), (694.2, 1), (696.2, 0),
           (698.2, 1), (699.2, 0), (702.2, 1), (702.5, 0), (704.2, 1), (705.2, 0), (706.2, 1), (707.2, 0), (707.5, 1),
           (708.2, 0), (709.2, 1), (710.2, 0), (713.2, 1), (714.2, 0), (716.2, 1), (717.2, 0), (720.2, 1), (721.2, 0),
           (722.2, 1), (724.2, 0), (730.1, 1), (730.2, 0), (731.2, 1), (733.2, 0), (734.2, 1), (735.1, 0), (738.2, 1),
           (739.2, 0), (741.2, 1), (742.2, 0)]


def replay_flap(seq: list, t_from: float, t_to: float, idle0: float) -> list[str]:
    """Feed the recorded segment at 1 Hz (initiative) plus a no-audio observer every 10 s (live_voice); returns the
    transitions the presence machine makes."""
    m = P.PresenceMachine(state="idle", since=0.0)
    out: list[str] = []
    t = t_from
    while t <= t_to:
        on = [a for s, a in seq if s <= t]
        level = 0.02 if (on and on[-1]) else 0.001
        idle = idle0 + (t - t_from)
        for new in (m.observe(t, idle, level), m.observe(t + 0.4, idle + 0.4) if int(t) % 10 == 0 else None):
            if new:
                out.append(new)
        t += 1.0
    return out


def test_media_flapping_recorded():
    """Regression: hovering media level and a no-audio observer must not toggle idle/away."""
    # Segment 1 starts at the first audio reading after a restart (before it the new process had no evidence).
    a = replay_flap(_FLAP_1, 2.0, 95.0, idle0=502.0)
    check(a == [], f"segment 1 (46 s of hovering music, held until the restart): {a}")
    # Segment 2: no audio reading in the 90 s before 642 s is known -> away, music -> idle, held while it hovers, one
    # settled away ~90 s after the last reading (the log shows no media after 742 s). Old code: 47 transitions.
    b = replay_flap(_FLAP_2, 642.0, 852.0, idle0=482.0)
    check(b == ["away", "idle", "away"], f"segment 2: {b}")
    m = P.PresenceMachine(state="idle", since=0.0)
    m.observe(0.0, 600.0, 0.05)
    check(m.observe(5.0, 605.0) is None and m.observe(5.0, 605.0, None) is None,
          "no audio reading (None) is not silence")
    check(P.MEDIA_HOLD_SEC < 600.0, "hold is an evidence window, not a presence timer")


def test_watching_is_audible():
    """12-13: idle + media audio + a media window = watching (audible); music with no media title / away = not."""
    from unittest.mock import patch
    from core.activity.feeders import media
    from perception import watch_activity
    with patch.object(P, "state", lambda: "idle"), patch.object(P, "_enabled", lambda: True), \
            patch.object(P, "media_on", lambda now=None: True), \
            patch.object(watch_activity, "izlenen", lambda: None):
        with patch.object(media, "is_playing", lambda now=None: True):
            check(P.audible_ok()[0] is True, "idle + media audio + media title (sense) = watching, audible")
        with patch.object(media, "is_playing", lambda now=None: False):
            check(P.audible_ok()[0] is False, "idle + audio with no media window (music) stays silent")
        with patch.object(watch_activity, "izlenen", lambda: {"rect": None}), \
                patch.object(media, "is_playing", lambda now=None: False):
            check(P.audible_ok()[0] is True, "idle + her watched window = audible")
    with patch.object(P, "state", lambda: "idle"), patch.object(P, "_enabled", lambda: True), \
            patch.object(P, "media_on", lambda now=None: False), \
            patch.object(media, "is_playing", lambda now=None: True):
        check(P.audible_ok()[0] is False, "no held media audio: not watching")
    with patch.object(P, "state", lambda: "away"), patch.object(P, "_enabled", lambda: True), \
            patch.object(P, "media_on", lambda now=None: True), patch.object(media, "is_playing", lambda now=None: True):
        check(P.audible_ok()[0] is False, "away is never audible")


def main():
    for fn in (test_machine, test_module_and_gate, test_inner_monologue_silent_when_away,
               test_remote_contact_keeps_away, test_own_input_is_not_eray, test_media_flapping_recorded,
               test_watching_is_audible):
        fn()
    print(f"VARLIK TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
