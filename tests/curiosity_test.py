"""C4 Task 2 (ADR-051) — curiosity receptivity, look rolling, habituation, feed. No network; seeded; a few seconds."""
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
TMP = Path(tempfile.mkdtemp(prefix="curiosity_"))
import config.settings  # noqa: E402,F401  (.env loads with override=True: the env below is written AFTER it)

os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")

from core import config  # noqa: E402
from core.mind import initiative, rapport, urges  # noqa: E402
from perception import attention, omni_watch, screen_state, screen_vision  # noqa: E402

for _ad, _yol in (("rapport", rapport.STORE),):
    if TMP.resolve() not in Path(_yol).resolve().parents:
        raise SystemExit(f"ABORT: {_ad} store not under temp dir: {_yol}")

PASS = 0
CTX = initiative.Context(activity="izliyor", since_chat=1e9)
_REAL_GET = config.get


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def fresh():
    urges.set_seed_for_tests("curiosity")
    urges.reset_for_tests()
    initiative.reset_for_tests()
    with attention._LOCK:
        attention._state.update(alisma=0.0, alisma_t=0.0, alisma_pv=None)
    omni_watch._state["paused"] = ""
    screen_state.reset_for_tests()
    screen_vision.reset_for_tests()
    attention._state.update(busy=False, last_tick=0.0, last_scene="", last_result="")


def cfg_off(key, default=None):
    return False if key == "screen.vision_on_change" else _REAL_GET(key, default)


def t_alicilik_mahremiyet():
    fresh()
    check(initiative.look_receptivity(CTX) > 0, "baseline receptive")
    omni_watch._state["paused"] = "toplantı"
    check(initiative.look_receptivity(CTX) == 0.0, "omni paused -> 0")
    omni_watch._state["paused"] = ""
    with patch("core.presence.is_away", return_value=True):
        check(initiative.look_receptivity(CTX) == 0.0, "away -> 0")
    gor = initiative.Context(activity="görüşme")
    check(initiative.look_receptivity(gor) == 0.0, "meeting -> 0")
    with patch.object(config, "get", cfg_off):
        check(initiative.look_receptivity(CTX) == 0.0, "vision_on_change off -> 0")
        urges.feed("merak", 5.0)
        fired = [initiative.allows_look(CTX, now=time.time() + i)[0] for i in range(1000)]
        check(not any(fired), "allows_look never true when closed")


def t_alicilik_sus_etkilemez():
    fresh()
    before = initiative.look_receptivity(CTX)
    speech_before = initiative.receptivity("watch", CTX)
    rapport.accept("yorum", "azalt", "test", gecerlilik="kalici")
    check(abs(initiative.look_receptivity(CTX) - before) < 1e-3, "sus leaves look receptivity")
    check(initiative.receptivity("watch", CTX) < speech_before, "sus lowers speech receptivity")


def t_alicilik_sohbet():
    fresh()
    calm = initiative.look_receptivity(CTX)
    urges.floor_note_turn("eray")
    urges.floor_note_turn("lucy")
    chat = initiative.look_receptivity(CTX)
    check(0.0 < chat < calm, f"chat lowers look receptivity {chat} < {calm}")


def t_alicilik_sikilma():
    fresh()
    low = initiative.look_receptivity(CTX)
    initiative._S.last_engagement = time.time() - 3 * 3600
    check(initiative.look_receptivity(CTX) > low, "boredom raises look receptivity")


def t_allows_look_atesler():
    fresh()
    now = time.time()
    check(not initiative.allows_look(CTX, now=now)[0], "no urge -> no look")
    urges.feed("merak", 10.0)
    hits = sum(initiative.allows_look(CTX, now=now + 20 * i)[0] for i in range(200))
    check(hits > 0, "high urge fires looks")
    check("bakar" in str(initiative._S.decisions), "firings logged")


def t_alisma():
    fresh()
    n = 1000.0
    for _ in range(3):
        attention.note_look(0, 1, now=n)
    a0 = attention.alisma(now=n)
    check(0.0 < a0 < 1.0, f"habituation grows but < 1: {a0}")
    fresh()
    for _ in range(3):
        attention.note_look(3, 1, now=n)
    check(attention.alisma(now=n) < a0, "ilginc=3 habituates less than 0")
    fresh()
    for _ in range(3):
        attention.note_look(0, 1, now=n)
    attention.note_look(3, 2, now=n)
    check(attention.alisma(now=n) == 0.0, "new page_version resets")
    fresh()
    attention.note_look(0, 1, now=n)
    a1 = attention.alisma(now=n)
    check(attention.alisma(now=n + 600) < a1, "decays over time")
    attention.note_look(None, 1, now=n + 600)
    check(attention.alisma(now=n + 600) > 0.0, "None ilginc is neutral")


def t_ilgi_ve_besleme():
    fresh()
    with patch("core.mind.life.sevgi", side_effect=lambda k, now=None: 0.9 if k == "erayin_oyununu_izlemek" else 0.3):
        hi = attention.ilgi("oyun")
        lo = attention.ilgi("izliyor")
    check(hi == 0.9 and lo == 0.3, "liking comes from life.sevgi")
    default = urges.params()["merak"]["ilgi_varsayilan"]
    check(attention.ilgi("diğer") == default, "unmapped activity uses ilgi_varsayilan")
    check(attention.ilgi("görüşme") == 0.0, "meeting interest 0")
    t_frozen = time.time()   # frozen clock: habituation decays between alisma() and the feed under suite load
    with patch("core.mind.life.sevgi", return_value=0.5), patch.object(time, "time", lambda: t_frozen):
        a = attention.feed_curiosity(0.9, "oyun", 1.0)
        b = attention.feed_curiosity(0.3, "oyun", 1.0)
        check(abs(a / b - 9.0) < 1e-9, "feed is score squared")
        attention.note_look(0, 1, now=t_frozen)
        h = attention.alisma()
        c = attention.feed_curiosity(0.9, "oyun", 1.0)
        check(abs(c / a - (1.0 - h)) < 1e-6, "habituation scales feed")
    with patch("core.mind.life.sevgi", side_effect=lambda k, now=None: 0.9 if k == "erayin_oyununu_izlemek" else 0.3):
        fresh()
        x = attention.feed_curiosity(0.5, "oyun", 1.0)
        y = attention.feed_curiosity(0.5, "izliyor", 1.0)
    check(x > y, "higher liking feeds more")
    fresh()
    attention.feed_curiosity(0.8, "diğer", 5.0)
    check(urges.level("merak") > 0.0, "feed raises merak level")


def t_note_looked_tuketim():
    fresh()
    urges.feed("merak", 4.0)
    full = urges.level("merak")
    initiative.note_looked("skipped")
    check(abs(urges.level("merak") - full) < 1e-3, "skipped leaves level")
    initiative.note_looked("failed")
    part = urges.level("merak")
    check(0.0 < part < full, "failed consumes partially")
    initiative.note_looked("looked")
    check(urges.level("merak") == 0.0, "looked zeroes")
    try:
        initiative.note_looked("bilinmeyen")
        check(False, "unknown outcome must raise")
    except ValueError:
        check(True, "unknown outcome raises")


# ---------------------------------------------------------------- Task 3: single cropped look
class _SyncThread:
    def __init__(self, target=None, args=(), **_k):
        self._t, self._a = target, args

    def start(self):
        self._t(*self._a)


class _Res:
    parts = {"ses": 0.0}
    score = 0.9
    reasons = ("fark",)


def _frames(n=6):
    from types import SimpleNamespace

    base = time.time()
    return [SimpleNamespace(ts=base - 10 + i, diff=0.3, jpeg=b"", dhash=i, title="V") for i in range(n)]


def _collage_env(vlm, frames=None, stale=False):
    """Patches for a collage look without images or network."""
    from perception.frame_ring import RING

    fr = _frames() if frames is None else frames
    return [patch.object(RING, "since", lambda ts: list(fr)),
            patch.object(attention, "pick_keyframes", lambda f: list(f)),
            patch.object(attention, "build_collage", lambda f: b"x"),
            patch("tools.vision.analyze_frame_fast", vlm),
            patch.object(attention, "_transcribe_recent", lambda s: "ses"),
            patch.object(screen_state, "stale", lambda since: stale)]


def _run_consider(vlm, kind="kolaj", **kw):
    from contextlib import ExitStack

    attention._state.update(busy=True, last_scene="")
    with ExitStack() as st:
        for p in _collage_env(vlm, **kw):
            st.enter_context(p)
        attention._consider(time.time(), _Res(), "Video - YouTube", kind)


def _vid_snap():
    screen_state.reset_for_tests()
    screen_vision.reset_for_tests()
    screen_state.update(now=time.time() - 30, fg="Video - YouTube - Opera",
                        monitors=[("ana monitör", "Video - YouTube - Opera")], audio_level=0.05)


def _events():
    from core import bus

    seen = []
    off = bus.subscribe(bus.SCENE_OBSERVED, lambda **p: seen.append(p), module="t3")
    return seen, off


def t_sus_sonrasi_bakar():
    from contextlib import ExitStack

    fresh()
    rapport.accept("yorum", "azalt", "test", gecerlilik="kalici")
    urges.feed("merak", 50.0)
    seen, off = _events()
    calls = []
    with patch.object(initiative, "sense", lambda: CTX), patch.object(attention.threading, "Thread", _SyncThread), \
            patch.object(initiative, "allows_speech", side_effect=AssertionError("look must not ask the speech gate")):
        with ExitStack() as st:
            for p in _collage_env(lambda *a, **k: calls.append(1) or '{"ne": "x oldu", "ilginc": 3}'):
                st.enter_context(p)
            for i in range(400):
                attention.on_tick(time.time() + 30 * i, 0.5, "Video")
                if calls:
                    break
    off()
    check(len(calls) == 1, "request 'sus': strong moment still looks once")
    check(seen and seen[-1]["interest"] == 1.0, "event published (speech decision stays elsewhere)")
    check(attention._state["busy"] is False, "busy cleared")


def t_zemin_eray_bakar():
    fresh()
    urges.feed("merak", 50.0)
    ctx = initiative.Context(activity="izliyor", since_chat=0.0)   # Eray is talking: floor is his
    ok = any(initiative.allows_look(ctx, now=time.time() + 30 * i)[0] for i in range(300))
    check(ok, "look decision is independent of the speech floor")
    calls = []
    _run_consider(lambda *a, **k: calls.append(1) or '{"ne": "a", "ilginc": 0}')
    check(calls == [1], "look runs, no speech path")


def t_bakis_eylem_degil():
    from core.mind import arbiter

    fresh()
    seen, off = _events()
    y0 = urges.level("yorum")
    with patch.object(arbiter, "karar", side_effect=AssertionError("look is not an action")):
        _run_consider(lambda *a, **k: '{"ne": "patlama oldu", "ilginc": 3}')
    off()
    check(urges.level("yorum") > y0, "interesting result only feeds yorum")


def t_siradan_sonuc_bilinir():
    fresh()
    _vid_snap()
    seen, off = _events()
    urges.feed("merak", 5.0)
    y0, m0 = urges.level("yorum"), urges.level("merak")
    _run_consider(lambda *a, **k: '{"ne": "menüde gezinti", "ilginc": 0}')
    off()
    g = screen_state.snapshot().gorsel
    check(g is not None and "menüde" in g.metin, "ordinary result is still known (set_visual)")
    check(not seen and urges.level("yorum") <= y0 + 1e-6, "no event, yorum not fed (natural decay only)")
    check(urges.level("merak") < m0, "curiosity spent after the look")


def t_ilginc_sonuc_yoruma():
    fresh()
    _vid_snap()
    seen, off = _events()
    y0 = urges.level("yorum")
    _run_consider(lambda *a, **k: '{"ne": "gol oldu", "ilginc": 3}')
    off()
    check(urges.level("yorum") > y0, "yorum rises")
    check(seen and seen[-1]["interest"] == 1.0 and seen[-1]["heard"] == "ses", "event interest 1.0 with audio heard")


def t_bayat_yazilmaz():
    from core import metrics

    fresh()
    _vid_snap()
    urges.feed("merak", 5.0)
    m0 = urges.level("merak")
    with patch.object(metrics, "count") as cnt:
        _run_consider(lambda *a, **k: '{"ne": "eski", "ilginc": 3}', stale=True)
    check(screen_state.snapshot().gorsel is None, "stale: no set_visual")
    check(any(c.args[0] == "merak_bakis_bosa" for c in cnt.call_args_list), "empty-look counter")
    check(urges.level("merak") > 0.0 and urges.level("merak") <= m0, "stale: curiosity not over-spent")


def t_sigorta_sizmaz():
    from core.llm_gateway import RunawayLoop

    fresh()

    def boom(*a, **k):
        raise RunawayLoop("fuse")

    urges.feed("merak", 5.0)
    _run_consider(boom)
    check(attention._state["busy"] is False, "busy cleared after fuse")


def t_pencere_kirpma():
    fresh()
    _vid_snap()
    check(attention.look_kind() == "pencere", "media page with window -> pencere")
    screen_state.reset_for_tests()
    screen_state.update(now=time.time() - 30, fg="main.py - Visual Studio Code", monitors=[], audio_level=0.0)
    check(attention.look_kind() == "kolaj", "non-media -> kolaj")
    _vid_snap()
    with patch.object(screen_vision, "look", return_value=True) as lk:
        attention._state["busy"] = True
        attention._consider(time.time(), _Res(), "V", "pencere")
    check(lk.call_count == 1 and lk.call_args.args[0] == "merak", "window look uses screen_vision.look")
    calls = []
    with patch.object(screen_vision, "grab_window", return_value=None), \
            patch("tools.vision.analyze_frame_fast", lambda *a, **k: calls.append(1) or "x"):
        attention._state["busy"] = True
        attention._consider(time.time(), _Res(), "V", "pencere")
    check(calls == [] and "bulunamadı" in attention.status()["skipped"], "missing window -> skipped, 0 vision calls")


def _kedi_snap():
    screen_state.reset_for_tests()
    screen_vision.reset_for_tests()
    screen_state.update(now=time.time() - 30, fg="Kedi videosu - YouTube - Opera",
                        monitors=[("ana monitör", "Kedi videosu - YouTube - Opera")], audio_level=0.05)


def _window_look(desc, res, diff=0.4):
    def fake_look(reason, now=None):
        screen_state.set_visual(desc, screen_state.snapshot().page_version)
        return True

    with patch.object(screen_vision, "look", fake_look), \
            patch.object(attention, "_transcribe_recent", lambda s: "miyav sesi"):
        attention._state["busy"] = True
        attention._consider(time.time(), res, "Kedi videosu - YouTube - Opera", "pencere", diff)


class _Strong:
    parts = {"ses": 0.7}
    score = 0.9
    reasons = ("ses",)


class _Weak:
    parts = {"ses": 0.0}
    score = 0.2
    reasons = ("fark",)


def t_pencere_yorumu_besler():
    fresh()
    _kedi_snap()
    seen, off = _events()
    y0 = urges.level("yorum")
    _window_look("kedi masadan bardağı düşürüyor", _Strong())
    off()
    check(seen, "window look publishes SCENE_OBSERVED")
    ev = seen[-1]
    check(abs(ev["interest"] - 0.9) < 1e-9 and ev["spike"] is True, f"moment travels with the look: {ev}")
    check(ev["heard"] == "miyav sesi" and abs(ev["diff"] - 0.4) < 1e-9, "audio heard and real diff")
    check(ev["media"] == "Kedi videosu - YouTube - Opera", f"raw media window title: {ev['media']}")
    check(urges.level("yorum") > y0, "yorum rises from the window look")
    check(attention.status()["last_result"].startswith("3: "), "last_result carries what she saw")
    # duplicate text: no second event
    seen2, off2 = _events()
    _window_look("kedi masadan bardağı düşürüyor", _Strong())
    off2()
    check(not seen2, "same scene text: no duplicate event")
    # weak moment: proportional feed, no STT
    fresh()
    _kedi_snap()
    seen3, off3 = _events()
    y1 = urges.level("yorum")
    _window_look("kedi uyuyor", _Weak())
    off3()
    check(seen3 and seen3[-1]["heard"] == "", "weak moment: no transcription")
    gain_weak = urges.level("yorum") - y1
    check(0.0 < gain_weak, "weak moment feeds a little")


def t_pencere_karsilasma_d15():
    from core import watch_react as WR
    from core.mind import life

    fresh()
    _kedi_snap()
    seen, off = _events()
    _window_look("kedi masadan bardağı düşürüyor", _Strong())
    off()
    ev = seen[-1]
    check(WR._media_konu(ev["media"]) == "Kedi videosu", f"media title survives for D15: {WR._media_konu(ev['media'])}")
    notes = []
    with patch.object(life, "note_encounter", lambda *a, **k: notes.append(a) or "k1"):
        WR._note_encounter(ev["media"], ev["interest"], ev["scene"])
    check(len(notes) == 1 and notes[0][0] == "Kedi videosu", f"one encounter with the media title: {notes}")


def t_yeni_sayfa_alisma_sifir():
    fresh()
    _vid_snap()
    pv1 = screen_state.snapshot().page_version
    for _ in range(3):
        attention.note_look(0, pv1)
    check(attention.alisma() > 0.0, "habituated on page 1")
    screen_state.update(now=time.time() - 20, fg="Başka video - YouTube - Opera",
                        monitors=[("ana monitör", "Başka video - YouTube - Opera")], audio_level=0.05)
    check(screen_state.snapshot().page_version != pv1, "page changed")
    check(attention.alisma() == 0.0, "new page without a look: habituation 0")


def t_tek_bakis_kilidi():
    _vid_snap()
    calls = []
    screen_vision._LOOK_LOCK.acquire()
    try:
        with patch("tools.vision.analyze_frame_fast", lambda *a, **k: calls.append(1) or "x"):
            check(screen_vision.look("test") is False, "concurrent look returns False")
        check(calls == [] and screen_vision.status()["called"] is False, "0 vision calls, called False")
    finally:
        screen_vision._LOOK_LOCK.release()


def t_due_tazeleme_yok():
    _vid_snap()
    snap = screen_state.snapshot()
    st = {"pv": snap.page_version, "at": 0.0, "hash": 0, "failed": True}
    check(screen_vision.due(time.time() + 60, snap, st, (1 << 20) - 1) == "", "no refresh timer, no failed retry")
    st["pv"] = -1
    check(screen_vision.due(time.time() + 60, snap, st, None) == "sayfa değişti", "new page_version -> look")


def t_basarisiz_sayfa_merak():
    fresh()
    _vid_snap()
    m0 = urges.level("merak")
    with patch.object(screen_vision, "look", return_value=False):
        why = screen_vision.tick(time.time() + 60)
    check(why == "sayfa değişti" and urges.level("merak") > m0, "failed page look feeds bilinmeyen_sayfa")


def t_kaynak_denetimi():
    src = "".join((ROOT / f).read_text(encoding="utf-8")
                  for f in ("perception/attention.py", "perception/screen_vision.py", "core/config.py"))
    for bad in ("omni.interest_threshold", "omni.collage_per_hour", "_hour_count", "screen.vision_refresh_sec",
                "watch.frame_interval_sec", "watch.max_frames_per_hour", ">= 20.0", "allows_speech("):
        check(bad not in src, f"legacy gone: {bad}")


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
    print(f"curiosity_test: {PASS} checks passed")


if __name__ == "__main__":
    main()
