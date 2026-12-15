"""C4 T4 (ADR-051): the Omni-off fallback (`tools/video._vision_worker`) looks from curiosity (`_frame_decision`),
shares habituation with `perception.attention`, honours privacy and has no timer/quota. No network; fake clock."""
import inspect
import os
os.environ.setdefault("JARVIS_YASAM_V1", "1")   # her own-life loop is off by default since 2026-12-15; this test exercises it
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="video_fallback_"))
import config.settings  # noqa: E402,F401  (.env loads with override=True: the env below is written AFTER it)

os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")

from core import config  # noqa: E402
from core.mind import initiative, rapport, urges  # noqa: E402
from perception import attention, omni_watch, screen_state  # noqa: E402
from tools import video  # noqa: E402

if TMP.resolve() not in Path(rapport.STORE).resolve().parents:
    raise SystemExit(f"ABORT: rapport store not under temp dir: {rapport.STORE}")

PASS = 0
WATCH = initiative.Context(activity="izliyor", since_chat=1e9)
_REAL_GET = config.get
_REAL_TIME = time.time
# Fake clock starts at a fixed local midday: Lucy's daily rhythm (`ic_dunya.yasam.ritim`) lowers her energy early and
# late, so a wall-clock start made the burst check depend on when the suite ran (3/8 at 08:00, 8/8 at 12:00).
_DAY_START = time.mktime(time.localtime(_REAL_TIME())[:3] + (12, 0, 0, 0, 0, -1))


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def fresh(seed="fallback"):
    # Reset FIRST, then seed: `urges.reset_for_tests` clears the seed and reseeds the RNG from OS entropy, so the old
    # order (seed, then reset) made every roll random and the day drift follow the real date (the FLAKE: 4/8 vs 5/8).
    urges.reset_for_tests()
    urges.set_seed_for_tests(seed)
    initiative.reset_for_tests()
    rapport.reset_for_tests()
    with attention._LOCK:
        attention._state.update(alisma=0.0, alisma_t=0.0, alisma_pv=None, busy=False, last_tick=0.0)
    omni_watch._state["paused"] = ""
    screen_state.reset_for_tests()


def _stream(seconds, diff_at, spike_at=lambda t: False, ctx=WATCH, step=0.25, extra=()):
    """Drive `_frame_decision` + `_fallback_look` on a fake clock; returns the times of vision calls."""
    clock = [_DAY_START]
    calls = []

    def fake_vlm(*_a, **_k):
        calls.append(clock[0])
        return "bir sahne"

    with ExitStack() as st:
        st.enter_context(patch.object(time, "time", lambda: clock[0]))
        st.enter_context(patch("tools.vision.analyze_frame_fast", fake_vlm))
        st.enter_context(patch.object(video, "_encode_jpeg", lambda img: "x"))
        st.enter_context(patch.object(video, "_media_line", lambda: ""))
        st.enter_context(patch.object(video, "_own_window_active", lambda: False))
        for p in extra:
            st.enter_context(p)
        t0 = clock[0]
        t = 0.0
        while t < seconds:
            now = t0 + t
            clock[0] = now
            if video._frame_decision(diff_at(t), spike_at(t), ctx.activity, now, step, ctx):
                video._fallback_look(None, None, diff_at(t), spike_at(t))
            t += step
    return [c - t0 for c in calls]


def t_yedek_degisimsiz_bakmaz():
    fresh()
    calls = _stream(600, lambda t: 0.0)
    check(calls == [], f"audio present, no change for 10 min -> 0 vision calls: {len(calls)}")


def t_yedek_patlama_bakar():
    # The look is a roll (ADR-044), not a trigger: a 3 s burst feeds ~1.5 x ilgi curiosity, k = 0.11 (persona,
    # tuned once with a curiosity simulation), so P(look within 10 s) ~ 1 - exp(-1.5 x ilgi) ~ 2/3 per seed. Seeds are fixed
    # (deterministic result); 24 trials with a half threshold leave room for persona retuning, while a dead burst path
    # (0 hits: the quiet prefix never looks) or a weak one still fails.
    hits = early = 0
    n = 24
    for seed in range(n):
        fresh(f"patlama{seed}")
        # quiet still frame, then a sudden audio burst with a big scene change at 60 s, lasting a few seconds
        calls = _stream(75, lambda t: 0.6 if 60 <= t < 63 else 0.0, spike_at=lambda t: 60 <= t < 63)
        early += any(c < 60 for c in calls)
        if any(60 <= c <= 70 for c in calls):
            hits += 1
    check(early == 0, f"no look before the burst (still, quiet frame): {early}/{n}")
    check(hits >= n // 2, f"audio burst -> a look within seconds in most seeds: {hits}/{n}")


def t_yedek_alisma_ortak():
    fresh()
    check(attention.alisma() == 0.0, "no habituation yet")
    calls = _stream(120, lambda t: 0.5)
    check(calls, "continuous change looks at least once")
    check(attention.alisma() > 0.0, "fallback look raises the shared habituation (attention is its writer)")


def t_yedek_mahremiyet():
    def cfg_off(key, default=None):
        return False if key == "screen.vision_on_change" else _REAL_GET(key, default)

    big = lambda t: 0.8   # noqa: E731
    burst = lambda t: True   # noqa: E731
    fresh()
    check(_stream(300, big, burst, extra=[patch.object(config, "get", cfg_off)]) == [], "vision_on_change off -> 0")
    fresh()
    check(_stream(300, big, burst, extra=[patch("core.presence.is_away", return_value=True)]) == [], "away -> 0")
    fresh()
    check(_stream(300, big, burst, ctx=initiative.Context(activity="görüşme")) == [], "meeting -> 0")
    fresh()
    omni_watch._state["paused"] = "toplantı"
    check(_stream(300, big, burst) == [], "omni paused (meeting/sensitive window) -> 0")
    omni_watch._state["paused"] = ""


def t_yedek_basarisiz_kismi():
    fresh()
    urges.feed("merak", 4.0)
    full = urges.level("merak")
    with patch("tools.vision.analyze_frame_fast", lambda *a, **k: ""), \
            patch.object(video, "_encode_jpeg", lambda img: "x"):
        out = video._fallback_look(None, None, 0.5, False)
    check(out == "failed" and 0.0 < urges.level("merak") < full, "empty vision -> failed, partial spend")
    from core.llm_gateway import RunawayLoop

    def boom(*a, **k):
        raise RunawayLoop("fuse")

    with patch("tools.vision.analyze_frame_fast", boom), patch.object(video, "_encode_jpeg", lambda img: "x"):
        check(video._fallback_look(None, None, 0.5, False) == "failed", "fuse does not leak")


def t_yedek_kota_yok():
    src = inspect.getsource(video._vision_worker) + inspect.getsource(video._frame_decision)
    bad = [k for k in ("frame_interval_sec", "max_frames_per_hour", "max_gap", "last_at", "diff < trigger",
                       "diff_trigger", "should_fire") if k in src]
    check(not bad, f"retired timer/quota/threshold still in the fallback: {bad}")
    check("_frame_decision(" in inspect.getsource(video._vision_worker), "the curiosity decision is the only path")


def main():
    t0 = _REAL_TIME()
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
    print(f"video_fallback_curiosity_test: {PASS} checks passed ({_REAL_TIME() - t0:.1f}s)")


if __name__ == "__main__":
    main()
