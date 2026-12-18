"""Offline regression tests for mic off/on generation invalidation.

No network, real microphone, screen, logs or secrets: only fake streams/models/HTTP.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import queue
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

TMP = Path(tempfile.mkdtemp(prefix="jarvis_mic_gen_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
SWITCH_FILE = TMP / "mic_switch.json"
os.environ["JARVIS_MIC_SWITCH_FILE"] = str(SWITCH_FILE)
import config.settings  # noqa: E402,F401

for _key in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:
    os.environ.pop(_key, None)

import numpy as np  # noqa: E402
import jarvis_bridge  # noqa: E402

jarvis_bridge.set_state = lambda *a, **k: None
from core import mic_switch  # noqa: E402
from voice import listener as L  # noqa: E402
import voice_stt_resilience_test as R  # noqa: E402

PASSED = 0
FAILS: list[str] = []


def check(cond, label):
    global PASSED
    if cond:
        PASSED += 1
    else:
        FAILS.append(label)
        print(f"[FAIL] {label}")


def wait_until(predicate, timeout=1.5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


def fresh_switch():
    try:
        SWITCH_FILE.unlink()
    except FileNotFoundError:
        pass
    mic_switch.reset_for_tests()


def off_on():
    before = mic_switch.generation()
    mic_switch.set_off(True, "test", now=10.0)
    mic_switch.set_off(False, "test", now=11.0)
    return before


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def audio_fixture():
    return np.zeros(1600, dtype=np.float32)


class FakeStream:
    def __init__(self):
        self.active = False
        self.started = False
        self.stopped = False
        self.closed = False

    def start(self):
        self.active = True
        self.started = True

    def stop(self):
        self.stopped = True
        self.active = False

    def close(self):
        self.closed = True
        self.active = False

    def abort(self):
        self.close()


def make_listener(groq=None, model=None, http=None, deadline=0.3):
    obj = R.new_listener(groq=groq, http=http, model=model, deadline=deadline)
    stream = FakeStream()
    stream.active = True
    gen = mic_switch.generation()
    obj._frame_q = queue.Queue(maxsize=250)
    obj._stop_event = threading.Event()
    obj._stream = stream
    obj._stream_lock = threading.Lock()
    obj._stream_gen = gen
    obj._queue_gen = gen
    obj._active_mic_gen = gen
    obj._capture_gen = gen
    obj._pending_capture_gen = None
    obj._settled = None
    obj._settled_gen = None
    obj._preview = None
    obj._preview_inflight = []
    obj._hedge_lock = threading.Lock()
    obj._hedge = None
    obj._user_speaking = False
    obj._last_frame_at = time.monotonic()
    obj._deaf_active = False
    obj._deaf_attempts = 0
    obj._deaf_next_at = 0.0
    obj.ambient_rms = 0.003
    obj.speech_threshold = 0.0065
    obj.last_hearing_hint = None
    obj.echo_text_fn = None
    obj._last_seg_untriggered = False
    obj._cand_echo = ([], "")
    obj._http = http or R.FakeHTTP(lambda *a, **k: R.FakeResp(200, {"text": "bulut"}))
    return obj


def cleanup_workers(obj):
    wait_until(lambda: getattr(obj, "_groq_worker", None) is None, 1.0)
    wait_until(lambda: getattr(obj, "_hedge", None) is None, 1.0)


def test_generation_counter_and_persistence():
    fresh_switch()
    check(mic_switch.generation() == 0 and not mic_switch.is_off(), "fresh switch starts at generation 0")
    mic_switch.set_off(False, "test", now=1.0)
    check(mic_switch.generation() == 0, "turning on while already on does not bump generation")
    mic_switch.set_off(True, "test", now=2.0)
    g1 = mic_switch.generation()
    check(g1 == 1, "turning off bumps generation once")
    mic_switch.set_off(True, "test", now=3.0)
    check(mic_switch.generation() == g1, "repeated off does not bump generation again")
    mic_switch.set_off(False, "test", now=4.0)
    check(mic_switch.generation() == g1, "turning on does not bump generation")
    mic_switch.set_off(True, "test", now=5.0)
    g2 = mic_switch.generation()
    check(g2 == g1 + 1, "second off after on bumps generation again")

    mic_switch.reset_for_tests(restart=True)
    check(mic_switch.is_off(), "off state persists across restart")
    check(mic_switch.state().get("since") == 5.0, "persisted off timestamp survives restart")
    check(mic_switch.generation() == 0, "generation is in-memory and restarts at 0")
    mic_switch.set_off(False, "test", now=6.0)
    check(mic_switch.generation() == 0, "turning on after restart does not bump generation")

    SWITCH_FILE.write_text(json.dumps({"kapali": True, "since": 42.0, "kaynak": "eski"}), encoding="utf-8")
    mic_switch.reset_for_tests(restart=True)
    check(mic_switch.is_off() and mic_switch.state().get("since") == 42.0, "legacy persisted file loads off state")
    check(mic_switch.generation() == 0, "legacy persisted file without generation loads at 0")

    mic_switch.set_off(False, "test", now=7.0)
    mic_switch.reset_for_tests()
    check(mic_switch.generation() == 0 and not mic_switch.is_off(), "non-restart reset clears state and generation")

    old = L.mic_switch
    try:
        L.mic_switch = types.SimpleNamespace(is_off=lambda: False)
        check(L._mic_generation() == 0, "listener tolerates replaced switch without generation()")
        L.mic_switch = types.SimpleNamespace(is_off=lambda: False, generation=lambda: "bozuk")
        check(L._mic_generation() == 0, "listener tolerates malformed generation value")
    finally:
        L.mic_switch = old


def test_groq_dispatch_rejects_stale_generation():
    fresh_switch()
    g0 = mic_switch.generation()
    model = R.StubModel("yerel")
    http = R.FakeHTTP(lambda *a, **k: R.FakeResp(200, {"text": "bulut"}))
    obj = make_listener(groq="test-key", model=model, http=http, deadline=0.3)
    obj._active_mic_gen = g0
    obj._capture_gen = g0
    obj.last_confidence = {"avg_logprob": -0.02}
    off_on()
    check(mic_switch.generation() == g0 + 1 and not mic_switch.is_off(), "off->on snapshot is stale while switch is on")
    text = quiet(obj._transcribe_audio, audio_fixture())
    check(text == "" and not http.calls, "stale generation prevents Groq dispatch")
    timing = dict(obj.last_stt_timing)
    check(timing.get("route") == "muted" and timing.get("muted") is True, "muted timing published on stale dispatch")
    check(obj.last_confidence is None and not model.calls, "stale dispatch clears confidence and skips local decode")


def test_groq_inflight_off_on_discards_and_cancels_hedge():
    fresh_switch()
    g0 = mic_switch.generation()
    holder = {}
    model = R.StubModel("gec yerel", delay=0.16)
    obj_holder = {}

    def post(*_args, **_kwargs):
        obj = obj_holder["obj"]

        def started():
            hedge = getattr(obj, "_hedge", None)
            return hedge is not None and bool(model.calls)

        wait_until(started, 0.8)
        holder["hedge"] = getattr(obj, "_hedge", None)
        off_on()
        return R.FakeResp(200, {
            "text": "gec bulut",
            "segments": [{"text": "gec bulut", "avg_logprob": -0.01, "no_speech_prob": 0.0}],
        })

    http = R.FakeHTTP(post)
    obj = make_listener(groq="test-key", model=model, http=http, deadline=0.6)
    obj_holder["obj"] = obj
    obj._local_overlap = True
    obj._active_mic_gen = g0
    obj._capture_gen = g0
    obj.last_confidence = {"avg_logprob": -0.02}
    text = quiet(obj._transcribe_audio, audio_fixture())
    check(text == "" and len(http.calls) == 1, "off->on during Groq request discards cloud result")
    check(len(model.calls) == 1, "in-flight local hedge ran once before cancellation")
    timing = dict(obj.last_stt_timing)
    check(timing.get("route") == "muted" and timing.get("muted") is True, "in-flight stale result publishes muted timing")
    check(obj.last_confidence is None, "in-flight stale result clears confidence")
    hedge = holder.get("hedge")
    check(hedge is not None and hedge._cancel is True, "in-flight stale result cancels local hedge")
    if hedge is not None:
        hedge.result()
        check(hedge._value is None, "cancelled hedge never yields a value")
    cleanup_workers(obj)
    check(obj._hedge is None and obj._groq_worker is None, "hedge and Groq worker clean up after stale turn")


def test_local_decode_off_on_rejects_publication():
    fresh_switch()
    g0 = mic_switch.generation()

    class ToggleModel(R.StubModel):
        def transcribe(self, audio, **kwargs):
            self.calls.append(kwargs)
            off_on()
            return [types.SimpleNamespace(
                text=self.text, avg_logprob=-0.1, no_speech_prob=0.01, compression_ratio=1.0,
            )], None

    model = ToggleModel("eski yerel")
    obj = make_listener(groq=None, model=model)
    obj._active_mic_gen = g0
    obj._capture_gen = g0
    obj.last_confidence = {"avg_logprob": -0.02}
    text = quiet(obj._transcribe_audio, audio_fixture())
    check(text == "" and len(model.calls) == 1, "off->on during local decode discards local text")
    timing = dict(obj.last_stt_timing)
    check(timing.get("route") == "muted" and timing.get("muted") is True, "stale local decode publishes muted timing")
    check(obj.last_confidence is None, "stale local decode clears confidence")


def test_hedge_direct_stale_and_cloud_hedge_flow():
    fresh_switch()
    g0 = mic_switch.generation()
    model = R.StubModel("gec yerel", delay=0.12)
    obj = make_listener(groq="test-key", model=model, deadline=0.3)
    obj._local_overlap = True
    obj._active_mic_gen = g0
    obj._capture_gen = g0
    hedge = obj._start_local_hedge(audio_fixture(), "istem", True, g0)
    check(hedge is not None, "direct hedge starts when generation is current")
    if hedge is not None:
        check(wait_until(lambda: bool(model.calls), 0.8), "direct hedge enters local decode")
        off_on()
        value = hedge.result()
        check(value is None, "direct hedge discards value after off->on")
        cleanup_workers(obj)
        check(obj._hedge is None, "direct hedge clears active slot")

    fresh_switch()
    g0 = mic_switch.generation()
    entered = threading.Event()
    release = threading.Event()

    class GateModel(R.StubModel):
        def transcribe(self, audio, **kwargs):
            self.calls.append(kwargs)
            entered.set()
            release.wait(1.5)
            return [types.SimpleNamespace(
                text=self.text, avg_logprob=-0.1, no_speech_prob=0.01, compression_ratio=1.0,
            )], None

    gated_model = GateModel("gec yerel")
    http = R.FakeHTTP(lambda *a, **k: R.FakeResp(500))
    obj2 = make_listener(groq="test-key", model=gated_model, http=http, deadline=0.06)
    obj2._local_overlap = True
    obj2._active_mic_gen = g0
    obj2._capture_gen = g0
    obj2.last_confidence = {"avg_logprob": -0.02}
    toggled = threading.Event()

    def toggler():
        if entered.wait(1.0):
            off_on()
        release.set()
        toggled.set()

    worker = threading.Thread(target=toggler, daemon=True)
    worker.start()
    try:
        text = quiet(obj2._transcribe_audio, audio_fixture())
    finally:
        release.set()
        worker.join(1.0)
    check(toggled.is_set() and entered.is_set(), "cloud hedge flow entered local decode and toggled mic")
    check(text == "" and len(http.calls) == 1 and len(gated_model.calls) == 1,
          "off->on during cloud hedge discards hedge result")
    timing = dict(obj2.last_stt_timing)
    check(timing.get("route") == "muted" and timing.get("muted") is True, "cloud hedge stale flow publishes muted timing")
    check(obj2.last_confidence is None, "cloud hedge stale flow clears confidence")
    cleanup_workers(obj2)


def test_finish_segment_stale_preview_and_settled_gen():
    fresh_switch()
    g0 = mic_switch.generation()
    model = R.StubModel("olmamali")
    obj = make_listener(groq=None, model=model)
    obj._active_mic_gen = g0
    obj._capture_gen = g0

    def decode_then_toggle():
        time.sleep(0.05)
        off_on()
        return "eski onizleme", {"avg_logprob": -0.1, "no_speech_prob": 0.01}

    settled = L.PauseDecode(decode_then_toggle)
    obj._settled = settled
    obj._settled_gen = g0
    obj._preview = settled
    obj._preview_inflight = [settled]
    obj.last_confidence = {"eski": True}
    text = quiet(obj._finish_segment, audio_fixture(), mic_gen=g0)
    check(text == "" and not model.calls, "off->on during delayed preview decode discards preview text")
    timing = dict(obj.last_stt_timing)
    check(timing.get("route") == "muted" and timing.get("muted") is True and timing.get("preview") is True,
          "stale delayed preview publishes muted preview timing")
    check(obj.last_confidence is None, "stale delayed preview clears confidence")
    check(obj._settled is None and obj._settled_gen is None and obj._preview is None,
          "stale delayed preview clears settled and preview state")
    check(obj._preview_inflight == [settled] and settled.done(),
          "finished stale worker is retained until the next state clear")
    obj._clear_audio_state()
    check(not obj._preview_inflight, "next audio-state clear prunes finished worker")

    fresh_switch()
    g0 = mic_switch.generation()
    off_on()
    g1 = mic_switch.generation()
    obj2 = make_listener(groq=None, model=model)
    obj2._active_mic_gen = g1
    obj2._capture_gen = g1
    stale_preview = L.PauseDecode(lambda: ("eski onizleme", {"avg_logprob": -0.1, "no_speech_prob": 0.01}))
    stale_preview.result()
    obj2._settled = stale_preview
    obj2._settled_gen = g0
    obj2._preview = stale_preview
    obj2._preview_inflight = [stale_preview]
    obj2.last_confidence = {"eski": True}
    text2 = quiet(obj2._finish_segment, audio_fixture(), mic_gen=g1)
    check(text2 == "" and not model.calls, "stale settled generation rejects preview even with current capture gen")
    timing2 = dict(obj2.last_stt_timing)
    check(timing2.get("route") == "muted" and timing2.get("muted") is True and timing2.get("preview") is True,
          "stale settled generation publishes muted timing")
    check(obj2.last_confidence is None, "stale settled generation clears confidence")
    check(obj2._settled is None and obj2._settled_gen is None and obj2._preview is None and not obj2._preview_inflight,
          "stale settled generation clears settled and preview state and prunes finished worker")


def test_capture_queue_drain_and_mid_capture_off_on():
    fresh_switch()
    g0 = mic_switch.generation()
    model = R.StubModel("olmamali")
    obj = make_listener(groq=None, model=model)
    loud = np.full(L.FRAME_SAMPLES, 0.2, dtype=np.float32)
    for _ in range(4):
        obj._frame_q.put_nowait(loud.copy())
    obj._queue_gen = g0
    off_on()
    g1 = mic_switch.generation()
    result = quiet(obj._capture_segment, timeout=0.05)
    check(result is None, "stale queued frames do not start capture")
    check(obj._frame_q.empty(), "queued frames from old generation are drained")
    check(obj._queue_gen == g1 and obj._queue_gen != g0, "capture adopts current generation after drain")
    check(not model.calls, "drained stale capture invokes no STT")

    fresh_switch()
    g0 = mic_switch.generation()
    obj2 = make_listener(groq=None, model=model)
    calls = {"n": 0}

    def on_start():
        calls["n"] += 1
        off_on()

    for _ in range(4):
        obj2._frame_q.put_nowait(loud.copy())
    result2 = quiet(obj2._capture_segment, timeout=1.0, on_speech_start=on_start)
    check(result2 is None and calls["n"] == 1, "off->on at speech start drops in-progress capture")
    check(obj2._stream is None and obj2._stream_gen is None, "dropped capture releases stale stream")
    check(obj2._stream is None, "dropped capture detaches stream reference")
    check(obj2._settled is None and obj2._preview is None, "dropped capture clears settled and preview")
    check(not model.calls, "dropped mid-capture segment never reaches STT")
    check(mic_switch.generation() == g0 + 1 and not mic_switch.is_off(), "mid-capture toggle advanced generation")


def test_ensure_stream_replaces_stale_stream_and_callback_drops():
    fresh_switch()
    g0 = mic_switch.generation()
    obj = make_listener(groq=None)
    old_stream = obj._stream
    for _ in range(2):
        obj._frame_q.put_nowait(np.full(L.FRAME_SAMPLES, 0.2, dtype=np.float32))
    obj._queue_gen = g0
    off_on()
    g1 = mic_switch.generation()
    created = []
    old_sd = L.sd.InputStream

    def fake_input_stream(**kwargs):
        stream = FakeStream()
        created.append((stream, kwargs))
        return stream

    L.sd.InputStream = fake_input_stream
    try:
        obj._ensure_stream()
    finally:
        L.sd.InputStream = old_sd
    check(len(created) == 1 and obj._stream is created[0][0], "stale stream replaced with a fresh stream")
    check(old_stream.stopped and old_stream.closed, "old generation stream is stopped and closed")
    check(obj._stream_gen == g1 and obj._queue_gen == g1, "new stream and queue record current generation")
    check(obj._frame_q.empty(), "stale queued frames drained when replacing stream")
    callback = created[0][1].get("callback")
    check(callable(callback), "new stream installs callback")
    frame = np.full((L.FRAME_SAMPLES, 1), 0.2, dtype=np.float32)
    if callable(callback):
        callback(frame, L.FRAME_SAMPLES, None, None)
        check(obj._frame_q.qsize() == 1, "current generation callback accepts one frame")
        off_on()
        callback(frame, L.FRAME_SAMPLES, None, None)
        check(obj._frame_q.qsize() == 1, "callback from stale generation drops frame even while switch is on")
    obj._stream.close()


def test_listen_once_off_on_drops_turn_and_cleans_state():
    fresh_switch()
    g0 = mic_switch.generation()
    model = R.StubModel("olmamali")
    http = R.FakeHTTP(lambda *a, **k: R.FakeResp(200, {"text": "bulut"}))
    obj = make_listener(groq="test-key", model=model, http=http, deadline=0.3)
    obj._local_overlap = True
    obj.last_confidence = {"avg_logprob": -0.02}
    loud = np.full(L.FRAME_SAMPLES, 0.2, dtype=np.float32)
    for _ in range(4):
        obj._frame_q.put_nowait(loud.copy())
    calls = {"n": 0}

    def on_start():
        calls["n"] += 1
        off_on()

    result = quiet(obj.listen_once, timeout=1.0, on_speech_start=on_start)
    check(result is None and calls["n"] == 1, "listen_once drops a turn when mic turns off and on")
    check(obj._stream is None and obj._stream_gen is None, "listen_once releases stream after stale turn")
    check(not http.calls and not model.calls, "stale listen_once turn never reaches Groq or local STT")
    check(obj.last_confidence is None, "stale listen_once turn clears confidence")
    check(obj._settled is None and obj._settled_gen is None and obj._preview is None and not obj._preview_inflight,
          "stale listen_once turn clears settled and preview state")
    check(obj._pending_capture_gen is None and obj._user_speaking is False and not obj._frame_q.qsize(),
          "stale listen_once turn clears pending generation, speech flag and queue")
    check(mic_switch.generation() == g0 + 1 and not mic_switch.is_off(), "listen_once toggle left generation advanced")


def test_stale_pause_worker_retained_and_never_published():
    fresh_switch()
    g0 = mic_switch.generation()
    model = R.StubModel("olmamali")
    http = R.FakeHTTP(lambda *a, **k: R.FakeResp(200, {"text": "bulut"}))
    obj = make_listener(groq="test-key", model=model, http=http)
    old_entered, old_release = threading.Event(), threading.Event()
    new_entered, new_release = threading.Event(), threading.Event()

    def decode_old():
        old_entered.set()
        old_release.wait(1.0)
        return "eski onizleme", {"avg_logprob": -0.2}

    def decode_new():
        new_entered.set()
        new_release.wait(1.0)
        return "yeni onizleme", {"avg_logprob": -0.1}

    old = L.PauseDecode(decode_old)
    new = None
    try:
        check(old_entered.wait(1.0), "stale pause worker entered decode")
        if not old_entered.is_set():
            return
        obj._settled = old
        obj._settled_gen = g0
        obj._track_preview(old)
        obj._clear_audio_state()
        check(obj._settled is None and obj._preview is None and obj._preview_inflight == [old],
              "clearing audio state keeps a running pause worker reference")
        check(not obj._preview_busy(),
              "cleared stale preview does not block the next capture preview")

        new = L.PauseDecode(decode_new)
        obj._track_preview(new)
        check(new_entered.wait(1.0), "new pause worker entered decode")
        check(obj._preview is new and old in obj._preview_inflight and new in obj._preview_inflight,
              "new capture preview starts without waiting for the stale worker")
        check(obj._settled is None and obj._preview_busy(),
              "new preview is current while stale worker remains un-published")

        old_release.set()
        check(wait_until(old.done, 1.0), "stale pause worker finished")
        check(old.result() == ("eski onizleme", {"avg_logprob": -0.2}),
              "stale worker result stays private")
        check(obj._preview is new and obj._settled is None,
              "stale worker completion never publishes preview or settled state")

        obj._settled = new
        obj._settled_gen = g0
        new_release.set()
        check(wait_until(new.done, 1.0), "current pause worker finished")
        text = quiet(obj._finish_segment, audio_fixture(), mic_gen=g0)
        check(text == "yeni onizleme" and not model.calls and not http.calls,
              "finish consumes only the current preview and never the stale one")
        check(obj._settled is None and obj._settled_gen is None and obj._preview is None
              and not obj._preview_inflight,
              "finish clears current preview and prunes finished workers")
    finally:
        old_release.set()
        if new is not None:
            new_release.set()
        old.result()
        if new is not None:
            new.result()


def main() -> int:
    tests = (
        test_generation_counter_and_persistence,
        test_groq_dispatch_rejects_stale_generation,
        test_groq_inflight_off_on_discards_and_cancels_hedge,
        test_local_decode_off_on_rejects_publication,
        test_hedge_direct_stale_and_cloud_hedge_flow,
        test_finish_segment_stale_preview_and_settled_gen,
        test_capture_queue_drain_and_mid_capture_off_on,
        test_ensure_stream_replaces_stale_stream_and_callback_drops,
        test_listen_once_off_on_drops_turn_and_cleans_state,
        test_stale_pause_worker_retained_and_never_published,
    )
    for test in tests:
        try:
            test()
        except Exception as exc:  # noqa: BLE001
            check(False, f"{test.__name__} raised {type(exc).__name__}: {exc}")
    try:
        SWITCH_FILE.unlink()
    except FileNotFoundError:
        pass
    mic_switch.reset_for_tests()
    if FAILS:
        for line in FAILS:
            print(line)
        print(f"MIKROFON KAPAT-AC GECERSIZLIK TESTI BASARISIZ ({len(FAILS)} hata, {PASSED} kontrol)")
        return 1
    print(f"MIKROFON KAPAT-AC GECERSIZLIK TESTI GECTI ({PASSED} kontrol)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
