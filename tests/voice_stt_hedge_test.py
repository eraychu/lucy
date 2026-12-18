"""Offline regressions for early-safe STT hedge, fresh preview timing and narrowed STT errors.

No network, microphone or model load: HTTP and Whisper are in-process fakes.
"""
from __future__ import annotations

import contextlib
import io
import queue
import sys
import threading
import time
import types
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from voice import listener as L  # noqa: E402
import voice_stt_resilience_test as R  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []
FRAME_SEC = L.FRAME_SAMPLES / L.SAMPLE_RATE


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def wait_until(predicate, timeout=1.5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


def cloud_payload(text="bulut metin"):
    return {
        "text": text,
        "segments": [
            {"text": text, "avg_logprob": -0.02, "no_speech_prob": 0.01, "compression_ratio": 1.0}
        ],
    }


CLOUD_CONF = {"avg_logprob": -0.02, "no_speech": 0.01}


def cleanup_workers(obj):
    wait_until(lambda: getattr(obj, "_groq_worker", None) is None, 1.0)
    wait_until(lambda: getattr(obj, "_hedge", None) is None, 1.0)


def test_hedge_speedup_and_stale_cloud_discard():
    audio = np.zeros(1600, dtype=np.float32)
    delays = []

    def run(overlap):
        release = threading.Event()
        entered = threading.Event()

        def slow_http(*_args, **_kwargs):
            entered.set()
            release.wait(1.0)
            return R.FakeResp(200, cloud_payload())

        model = R.StubModel("yerel hizli", delay=0.12)
        http = R.FakeHTTP(slow_http)
        obj = R.new_listener(http=http, model=model, deadline=0.20)
        obj._local_overlap = overlap
        with contextlib.redirect_stdout(io.StringIO()):
            t0 = time.monotonic()
            text = obj._transcribe_audio(audio)
            elapsed = time.monotonic() - t0
        check(
            f"hedge path text route overlap={overlap}",
            text == "yerel hizli" and obj.last_stt_timing.get("route") == "local",
            f"text={text!r} timing={obj.last_stt_timing!r}",
        )
        if overlap:
            check("hedge timeout flagged", obj.last_stt_timing.get("timeout") is True, repr(obj.last_stt_timing))
            check("hedge timing marked", obj.last_stt_timing.get("hedge") is True, repr(obj.last_stt_timing))
            check(
                "hedge decode time recorded",
                float(obj.last_stt_timing.get("local_decode_ms", 0)) >= 80.0,
                repr(obj.last_stt_timing),
            )
        else:
            check("serial path has no hedge flag", "hedge" not in obj.last_stt_timing, repr(obj.last_stt_timing))
        check(
            f"hedge single local decode overlap={overlap}",
            len(model.calls) == 1,
            f"calls={len(model.calls)}",
        )
        release.set()
        cleanup_workers(obj)
        delays.append(elapsed)
        return obj

    serial_elapsed = run(False)
    hedge_obj = run(True)
    del serial_elapsed
    serial_elapsed = delays[0]
    hedge_elapsed = delays[1]
    check(
        "hedge beats serial timeout+decode",
        hedge_elapsed < serial_elapsed - 0.05,
        f"hedge={hedge_elapsed:.3f}s serial={serial_elapsed:.3f}s",
    )
    check(
        "hedge result fresh confidence",
        hedge_obj.last_confidence == {"avg_logprob": -0.1, "no_speech": 0.01},
        repr(hedge_obj.last_confidence),
    )

    # Cloud success while the speculative local decode is already running: discard it.
    # Scaled deadline 0.12 s gives a 0.03 s grace, so the decode starts before cloud returns at 0.05 s.
    release = threading.Event()

    def medium_http(*_args, **_kwargs):
        time.sleep(0.05)
        return R.FakeResp(200, cloud_payload("bulut kazandi"))

    model = R.StubModel("gec yerel", delay=0.12)
    obj = R.new_listener(http=R.FakeHTTP(medium_http), model=model, deadline=0.12)
    obj._local_overlap = True
    obj.last_confidence = {"stale": 1}
    with contextlib.redirect_stdout(io.StringIO()):
        text = obj._transcribe_audio(audio)
    check(
        "cloud success wins while hedge in flight",
        text == "bulut kazandi" and obj.last_stt_timing.get("route") == "groq",
        f"text={text!r} timing={obj.last_stt_timing!r}",
    )
    check("cloud success confidence fresh", obj.last_confidence == CLOUD_CONF, repr(obj.last_confidence))
    check("cloud success started one speculative decode", len(model.calls) == 1, f"calls={len(model.calls)}")
    wait_until(lambda: obj._hedge is None, 1.0)
    check(
        "late discarded hedge cannot mutate result",
        text == "bulut kazandi"
        and obj.last_confidence == CLOUD_CONF
        and obj.last_stt_timing.get("route") == "groq"
        and "hedge" not in obj.last_stt_timing,
        f"conf={obj.last_confidence!r} timing={obj.last_stt_timing!r}",
    )
    release.set()
    cleanup_workers(obj)

    # Guard: grace caps at 0.9 s for the production deadline and still scales with shorter deadlines.
    for guard_deadline, expected_grace in ((L.GROQ_STT_DEADLINE_SEC, 0.9), (0.2, 0.05)):
        grace_model = R.StubModel("plan")
        grace_obj = R.new_listener(model=grace_model, deadline=guard_deadline)
        grace_obj._local_overlap = True
        guard_hedge = grace_obj._start_local_hedge(audio, "", True)
        actual_grace = getattr(guard_hedge, "_grace_sec", None)
        if guard_hedge is not None:
            guard_hedge.cancel()
        cleanup_workers(grace_obj)
        check(
            f"hedge grace scaled deadline={guard_deadline}",
            actual_grace is not None and abs(actual_grace - expected_grace) < 1e-6,
            f"grace={actual_grace!r} expected={expected_grace!r}",
        )

    # Fast 0.1 s cloud success never decodes: scaled deadline 0.8 s gives a 0.2 s grace gate.
    fast_model = R.StubModel("hic kullanilmadi", delay=0.08)

    def fast_http(*_args, **_kwargs):
        time.sleep(0.10)
        return R.FakeResp(200, cloud_payload("hizli bulut"))

    fast_obj = R.new_listener(
        http=R.FakeHTTP(fast_http),
        model=fast_model,
        deadline=0.8,
    )
    fast_obj._local_overlap = True
    with contextlib.redirect_stdout(io.StringIO()):
        fast_text = fast_obj._transcribe_audio(audio)
    cleanup_workers(fast_obj)
    check(
        "fast 0.1s cloud cancels hedge before decode",
        fast_text == "hizli bulut"
        and fast_model.calls == []
        and fast_obj.last_stt_timing.get("route") == "groq"
        and fast_obj.last_confidence == CLOUD_CONF,
        f"text={fast_text!r} calls={len(fast_model.calls)} timing={fast_obj.last_stt_timing!r}",
    )

    # Guard: immediate 429 releases the hedge gate at once instead of waiting out the 0.2 s grace.
    rate_model = R.StubModel("hemen yerel", delay=0.05)

    def rate_limited_http(*_args, **_kwargs):
        time.sleep(0.02)
        return R.FakeResp(429, {}, {"retry-after": "60"})

    rate_obj = R.new_listener(
        http=R.FakeHTTP(rate_limited_http),
        model=rate_model,
        deadline=0.8,
    )
    rate_obj._local_overlap = True
    with contextlib.redirect_stdout(io.StringIO()):
        rate_started = time.monotonic()
        rate_text = rate_obj._transcribe_audio(audio)
        rate_elapsed = time.monotonic() - rate_started
    cleanup_workers(rate_obj)
    check(
        "immediate 429 releases hedge gate at once",
        rate_text == "hemen yerel"
        and len(rate_model.calls) == 1
        and rate_obj.last_stt_timing.get("route") == "local"
        and rate_obj.last_stt_timing.get("hedge") is True
        and rate_obj.last_stt_timing.get("circuit_opened") is True
        and rate_elapsed < 0.18,
        f"text={rate_text!r} calls={len(rate_model.calls)} elapsed={rate_elapsed:.3f}s "
        f"timing={rate_obj.last_stt_timing!r}",
    )


def test_hedge_single_worker_and_abort_guards():
    audio = np.zeros(1600, dtype=np.float32)
    release = threading.Event()
    entered = threading.Event()

    def slow_http(*_args, **_kwargs):
        entered.set()
        release.wait(1.0)
        return R.FakeResp(503, {})

    model = R.StubModel("tek", delay=0.12)
    obj = R.new_listener(http=R.FakeHTTP(slow_http), model=model, deadline=0.5)
    obj._local_overlap = True
    result = []

    def run_transcribe():
        with contextlib.redirect_stdout(io.StringIO()):
            result.append(obj._transcribe_audio(audio))

    worker = threading.Thread(target=run_transcribe, daemon=True)
    worker.start()
    check("hedge decode started", wait_until(lambda: len(model.calls) == 1, 1.0), f"calls={len(model.calls)}")
    check("second hedge rejected while active", obj._start_local_hedge(audio, "", True) is None)
    hedge_threads = [t for t in threading.enumerate() if t.name == "voice-stt-hedge" and t.is_alive()]
    check("at most one speculative hedge worker", len(hedge_threads) <= 1, f"threads={len(hedge_threads)}")
    active_preview = types.SimpleNamespace(done=lambda: False)
    obj._preview = active_preview
    check("hedge rejected while preview active", obj._start_local_hedge(audio, "", True) is None)
    obj._preview = None
    release.set()
    worker.join(1.5)
    cleanup_workers(obj)
    check(
        "cloud 503 consumes active hedge once",
        bool(result)
        and result[0] == "tek"
        and len(model.calls) == 1
        and obj.last_stt_timing.get("hedge") is True
        and obj.last_stt_timing.get("route") == "local",
        f"result={result!r} timing={obj.last_stt_timing!r}",
    )

    # Muted mic never starts HTTP or local decode and replaces stale timing/confidence.
    mute_model = R.StubModel("olmamali")
    mute_http = R.FakeHTTP(lambda *_a, **_k: R.FakeResp(200, cloud_payload()))
    mute_obj = R.new_listener(http=mute_http, model=mute_model, deadline=0.2)
    mute_obj._local_overlap = True
    mute_obj.last_confidence = {"stale": 1}
    mute_obj.last_stt_timing = {"stale": 1}
    with patch.object(L.mic_switch, "is_off", lambda: True), contextlib.redirect_stdout(io.StringIO()):
        muted_text = mute_obj._transcribe_audio(audio)
    check(
        "muted stops hedge and clears stale state",
        muted_text == ""
        and mute_obj.last_confidence is None
        and mute_obj.last_stt_timing.get("route") == "muted"
        and mute_obj.last_stt_timing.get("muted") is True
        and "stale" not in mute_obj.last_stt_timing
        and mute_http.calls == []
        and mute_model.calls == [],
        f"timing={mute_obj.last_stt_timing!r}",
    )

    # Real speech resumed during a slow cloud request: speculative decode and fallback are skipped.
    resume_release = threading.Event()
    resume_entered = threading.Event()

    def hanging_http(*_args, **_kwargs):
        resume_entered.set()
        resume_release.wait(1.0)
        return R.FakeResp(200, cloud_payload())

    resume_model = R.StubModel("konusma devam etti", delay=0.10)
    resume_obj = R.new_listener(http=R.FakeHTTP(hanging_http), model=resume_model, deadline=0.12)
    resume_obj._local_overlap = True
    resume_result = []

    def run_resume():
        with contextlib.redirect_stdout(io.StringIO()):
            resume_result.append(resume_obj._transcribe_audio(audio))

    resume_worker = threading.Thread(target=run_resume, daemon=True)
    resume_worker.start()
    check("resume test cloud entered", resume_entered.wait(1.0))
    resume_obj._user_speaking = True
    resume_worker.join(1.5)
    resume_release.set()
    cleanup_workers(resume_obj)
    check(
        "resumed speech skips speculative and fallback decode",
        bool(resume_result)
        and resume_result[0] == ""
        and resume_model.calls == []
        and resume_obj.last_confidence is None
        and resume_obj.last_stt_timing.get("hedge_discarded") is True,
        f"result={resume_result!r} calls={len(resume_model.calls)} timing={resume_obj.last_stt_timing!r}",
    )

    # Already aborted before the call: overlap-ready fallback still must not decode.
    pre_obj = R.new_listener(http=R.FakeHTTP(lambda *_a, **_k: R.FakeResp(200, cloud_payload())),
                             model=R.StubModel("dolmamali", delay=0.1), deadline=0.1)
    pre_obj._local_overlap = True
    pre_obj._user_speaking = True
    pre_obj.last_confidence = {"stale": 1}
    pre_obj._groq_request = lambda *_a, **_k: ("timeout",)
    with contextlib.redirect_stdout(io.StringIO()):
        pre_text = pre_obj._transcribe_audio(audio)
    check(
        "pre-aborted turn skips local decode",
        pre_text == ""
        and pre_obj.last_stt_timing.get("hedge_discarded") is True
        and pre_obj.last_confidence is None,
        repr(pre_obj.last_stt_timing),
    )


def test_hedge_failure_and_programmer_error():
    audio = np.zeros(1600, dtype=np.float32)

    release = threading.Event()

    def slow_http(*_args, **_kwargs):
        release.wait(1.0)
        return R.FakeResp(200, cloud_payload())

    local_calls = []
    model_calls = []
    obj = R.new_listener(http=R.FakeHTTP(slow_http), model=R.StubModel("yerel"), deadline=0.08)
    obj._local_overlap = True
    obj.last_confidence = {"stale": 1}

    def failing_decode(_audio, _prompt, local_only=False):
        local_calls.append(local_only)
        raise RuntimeError("model failed")

    def failing_get_model(**_kwargs):
        model_calls.append(1)
        raise AssertionError("hedge failure must not retry model load")

    obj._decode_local = failing_decode
    obj._get_local_model = failing_get_model
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        text = obj._transcribe_audio(audio)
    release.set()
    cleanup_workers(obj)
    printed = out.getvalue()
    check(
        "hedge runtime failure decoded once",
        text == ""
        and len(local_calls) == 1
        and model_calls == []
        and obj.last_confidence is None
        and obj.last_stt_timing.get("local_unavailable") is True
        and "yerel ses modeli kullanılamıyor" in printed,
        f"calls={len(local_calls)} model_calls={len(model_calls)} timing={obj.last_stt_timing!r} out={printed!r}",
    )

    # Programmer errors (TypeError) escape the hedge worker instead of becoming a fake model outage.
    bug_release = threading.Event()
    bug_seen = []
    old_hook = threading.excepthook

    def hook(args):
        bug_seen.append(args.exc_type)

    bug_calls = []

    def buggy_decode(_audio, _prompt, local_only=False):
        bug_calls.append(local_only)
        raise TypeError("programmer bug")

    threading.excepthook = hook
    try:
        bug_obj = R.new_listener(
            http=R.FakeHTTP(lambda *_a, **_k: (bug_release.wait(1.0), R.FakeResp(200, cloud_payload()))[1]),
            model=R.StubModel("yerel"),
            deadline=0.06,
        )
        bug_obj._local_overlap = True
        bug_obj._decode_local = buggy_decode
        with contextlib.redirect_stdout(io.StringIO()):
            bug_text = bug_obj._transcribe_audio(audio)
        bug_release.set()
        cleanup_workers(bug_obj)
    finally:
        threading.excepthook = old_hook
    check(
        "hedge TypeError reaches threading excepthook",
        bug_seen == [TypeError] and len(bug_calls) == 1 and bug_text == "",
        f"seen={bug_seen!r} calls={len(bug_calls)} text={bug_text!r}",
    )
    check(
        "hedge programmer error does not report model outage",
        bug_obj.last_stt_timing.get("local_unavailable") is not True
        and bug_obj.last_stt_timing.get("hedge_discarded") is True,
        repr(bug_obj.last_stt_timing),
    )


def test_narrow_ble001_boundaries():
    import faster_whisper

    audio = np.zeros(1600, dtype=np.float32)
    seen = []
    old_hook = threading.excepthook

    def hook(args):
        seen.append(args.exc_type)

    old_download = faster_whisper.utils.download_model
    threading.excepthook = hook
    try:
        def bug_download(*_args, **_kwargs):
            raise TypeError("download programmer bug")

        faster_whisper.utils.download_model = bug_download
        obj = R.new_listener(groq="test-key", model=None)
        raised = False
        try:
            obj._local_model_cached("small")
        except TypeError:
            raised = True
        check("cache check does not swallow TypeError", raised)
        obj._start_prewarm()
        check("prewarm event always completes", obj._prewarm_event.wait(1.0))
        check("prewarm TypeError reaches thread excepthook", seen == [TypeError], repr(seen))
        check("prewarm bug leaves model unloaded", obj._local_model is None)
    finally:
        faster_whisper.utils.download_model = old_download
        threading.excepthook = old_hook

    old_model = faster_whisper.WhisperModel

    class BugPrimeModel:
        def __init__(self, *_args, **_kwargs):
            pass

        def transcribe(self, *_args, **_kwargs):
            raise TypeError("prime programmer bug")

    faster_whisper.WhisperModel = BugPrimeModel
    try:
        prime_obj = R.new_listener(groq="test-key", model=None)
        prime_raised = False
        try:
            prime_obj._get_local_model(local_only=True, prime=True)
        except TypeError:
            prime_raised = True
        check("prime TypeError propagates", prime_raised and prime_obj._local_model is None)
    finally:
        faster_whisper.WhisperModel = old_model

    cloud_obj = R.new_listener(groq="test-key", model=R.StubModel("yerel"))
    cloud_obj._groq_request = lambda *_a, **_k: (_ for _ in ()).throw(TypeError("cloud bug"))
    cloud_raised = False
    try:
        cloud_obj._transcribe_audio(audio)
    except TypeError:
        cloud_raised = True
    check("cloud programmer error propagates", cloud_raised and cloud_obj.last_confidence is None)

    fallback_obj = R.new_listener(groq="test-key", model=R.StubModel("yerel"))
    fallback_obj._groq_request = lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("transport"))
    with contextlib.redirect_stdout(io.StringIO()):
        fallback_text = fallback_obj._transcribe_audio(audio)
    check(
        "cloud runtime failure still falls back to local",
        fallback_text == "yerel"
        and fallback_obj.last_stt_timing.get("route") == "local"
        and fallback_obj.last_stt_timing.get("cloud_ms") is not None,
        f"text={fallback_text!r} timing={fallback_obj.last_stt_timing!r}",
    )

    local_obj = R.new_listener(groq="test-key", model=None)
    local_obj._get_local_model = lambda **_kw: (_ for _ in ()).throw(TypeError("local bug"))
    local_obj._groq_request = lambda *_a, **_k: ("error", "transport")
    local_raised = False
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            local_obj._transcribe_audio(audio)
    except TypeError:
        local_raised = True
    check("local fallback programmer error propagates", local_raised)

    runtime_obj = R.new_listener(groq="test-key", model=None)
    runtime_obj._get_local_model = lambda **_kw: (_ for _ in ()).throw(RuntimeError("cache gone"))
    runtime_obj._groq_request = lambda *_a, **_k: ("error", "transport")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        runtime_text = runtime_obj._transcribe_audio(audio)
    check(
        "local runtime failure reports unavailable",
        runtime_text == ""
        and runtime_obj.last_confidence is None
        and runtime_obj.last_stt_timing.get("local_unavailable") is True
        and "yerel ses modeli kullanılamıyor" in out.getvalue(),
        repr(runtime_obj.last_stt_timing),
    )


class _Clock:
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t


class _FrameQ(queue.Queue):
    def __init__(self, clock, frames):
        super().__init__()
        self.clock = clock
        for frame in frames:
            self.put_nowait(frame)

    def get(self, block=True, timeout=None):
        try:
            item = super().get(block=False)
        except queue.Empty:
            self.clock.t += timeout or 0.1
            raise
        self.clock.t += FRAME_SEC
        return item


def _frames(level, count):
    return [np.full(L.FRAME_SAMPLES, level, dtype=np.float32) for _ in range(count)]


def _preview_listener(clock, frames, cached):
    obj = L.JarvisListener.__new__(L.JarvisListener)
    obj.ambient_rms = 0.003
    obj.speech_threshold = 0.0065
    obj._stop_event = threading.Event()
    obj._frame_q = _FrameQ(clock, frames)
    obj._user_speaking = False
    obj._local_overlap = True
    obj._preview = None
    obj._settled = None
    obj.groq_api_key = "stub"
    obj.prompt_hint_fn = None
    obj.last_confidence = None
    obj.last_stt_timing = {}
    obj._local_model = None
    obj._local_model_cached = cached
    obj._groq_circuit_until = 1060.0
    return obj


def test_missing_cache_circuit_preview_and_fresh_settled_timing():
    old_time = L.time
    old_set_state = L.jarvis_bridge.set_state
    frames = _frames(0.04, 22) + _frames(0.001, 45)
    try:
        L.jarvis_bridge.set_state = lambda *_a, **_k: None
        with patch.object(L.mic_switch, "is_off", lambda: False):
            clock = _Clock()
            obj = _preview_listener(clock, frames, lambda _size: False)
            created = []

            class ForbiddenPreview:
                def __init__(self, decode):
                    created.append(decode)
                    raise AssertionError("circuit-open preview must not start without cached model")

            load_calls = []

            def missing_model(**_kwargs):
                load_calls.append(1)
                raise OSError("model not cached")

            obj._get_local_model = missing_model
            obj._decode_local = lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no decode"))
            L.time = types.SimpleNamespace(monotonic=clock.monotonic)
            with patch.object(L, "PauseDecode", ForbiddenPreview), contextlib.redirect_stdout(io.StringIO()):
                seg = obj._capture_segment(drain_before=False, silence_duration=0.95)
                text = obj._finish_segment(seg)
            check("missing cached model blocks preview worker", created == [], f"created={len(created)}")
            check(
                "missing cached model final fallback graceful once",
                seg is not None
                and text == ""
                and load_calls == [1]
                and obj.last_confidence is None
                and obj.last_stt_timing.get("route") == "local"
                and obj.last_stt_timing.get("local_unavailable") is True
                and "preview" not in obj.last_stt_timing,
                f"loads={len(load_calls)} timing={obj.last_stt_timing!r}",
            )

            clock2 = _Clock()
            cached_obj = _preview_listener(clock2, frames, lambda _size: True)
            preview_calls = []

            class Immediate:
                def __init__(self, decode):
                    self.started = clock2.monotonic()
                    self._clock = clock2
                    self.value = decode()
                    self.elapsed_ms = 12.5

                def done(self):
                    return True

                def result(self):
                    return self.value

            def cached_decode(_audio, _prompt, local_only=False):
                preview_calls.append(local_only)
                return "onizleme", 0.77

            cached_obj._decode_local = cached_decode
            cached_obj.last_confidence = {"stale": 1}
            cached_obj.last_stt_timing = {"stale": 1}
            clock2.t = 1000.0
            cached_obj._groq_circuit_until = 1060.0
            L.time = types.SimpleNamespace(monotonic=clock2.monotonic)
            with patch.object(L, "PauseDecode", Immediate), contextlib.redirect_stdout(io.StringIO()):
                seg2 = cached_obj._capture_segment(drain_before=False, silence_duration=0.95)
                check("cached model permits preview decode", preview_calls == [True], repr(preview_calls))
                text2 = cached_obj._finish_segment(seg2)
            timing = cached_obj.last_stt_timing
            check(
                "settled preview clears stale confidence and timing",
                text2 == "onizleme"
                and cached_obj.last_confidence == 0.77
                and timing.get("route") == "local"
                and timing.get("preview") is True
                and timing.get("local_decode_ms") == 12.5
                and timing.get("total_ms") is not None
                and "stale" not in timing,
                f"text={text2!r} conf={cached_obj.last_confidence!r} timing={timing!r}",
            )

            # Settled preview mute/stop: stale confidence cleared and fresh muted timing.
            clock3 = _Clock()
            mute_obj = _preview_listener(clock3, frames, lambda _size: False)
            mute_obj._settled = types.SimpleNamespace(
                started=clock3.t - 0.25,
                elapsed_ms=25.0,
                done=lambda: True,
                result=lambda: ("olmamali", 0.8),
            )
            mute_obj.last_confidence = {"stale": 1}
            mute_obj.last_stt_timing = {"stale": 1}
            L.time = types.SimpleNamespace(monotonic=clock3.monotonic)
            with patch.object(L.mic_switch, "is_off", lambda: True), contextlib.redirect_stdout(io.StringIO()):
                muted_text = mute_obj._finish_segment(np.zeros(1600, dtype=np.float32))
            timing3 = mute_obj.last_stt_timing
            check(
                "settled mute clears stale state with fresh timing",
                muted_text == ""
                and mute_obj.last_confidence is None
                and timing3.get("route") == "muted"
                and timing3.get("preview") is True
                and timing3.get("muted") is True
                and timing3.get("total_ms") == 250.0
                and "stale" not in timing3,
                repr(timing3),
            )

            # Minimal preview object without started/elapsed_ms must not crash.
            clock4 = _Clock()
            minimal_obj = _preview_listener(clock4, frames, lambda _size: False)
            minimal_obj._settled = types.SimpleNamespace(
                done=lambda: True,
                result=lambda: ("asgari", 0.5),
            )
            L.time = types.SimpleNamespace(monotonic=clock4.monotonic)
            with contextlib.redirect_stdout(io.StringIO()):
                minimal_text = minimal_obj._finish_segment(np.zeros(1600, dtype=np.float32))
            timing4 = minimal_obj.last_stt_timing
            check(
                "minimal settled object uses fresh zero timing",
                minimal_text == "asgari"
                and minimal_obj.last_confidence == 0.5
                and timing4.get("route") == "local"
                and timing4.get("preview") is True
                and timing4.get("local_decode_ms") == 0.0
                and timing4.get("total_ms") == 0.0,
                repr(timing4),
            )
    finally:
        L.time = old_time
        L.jarvis_bridge.set_state = old_set_state


def test_bench_windows_tts_fallback_without_policy_env():
    import tools.voice_pair_bench as bench

    old_synth = bench.synth
    old_espeak = bench._espeak_turkish
    old_policy = bench.os.environ.get("PSExecutionPolicyPreference")
    try:
        bench.os.environ["PSExecutionPolicyPreference"] = "Unchanged"
        root = ROOT / "tools"
        good_path = ROOT / "tools" / "voice_pair_bench.py"
        bench.synth = lambda _root, _text: good_path
        bench._espeak_turkish = lambda *_a, **_k: (_ for _ in ()).throw(
            AssertionError("fallback must not run on success")
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            path, engine = bench._synth_turkish(root, "merhaba")
        check(
            "bench regular synthesis keeps windows-tts",
            engine == "windows-tts" and path == good_path and "tts_fallback" not in out.getvalue(),
            f"engine={engine!r} out={out.getvalue()!r}",
        )
        check(
            "bench leaves PowerShell policy env untouched",
            bench.os.environ.get("PSExecutionPolicyPreference") == "Unchanged",
        )

        def bad_synth(_root, _text):
            raise RuntimeError("windows tts missing")

        espeak_path = ROOT / "tools" / "voice_pair_bench.py"
        espeak_calls = []
        bench.synth = bad_synth

        def fake_espeak(root_arg, text):
            espeak_calls.append((Path(root_arg), text))
            return espeak_path

        bench._espeak_turkish = fake_espeak
        out2 = io.StringIO()
        with contextlib.redirect_stdout(out2):
            fallback_path, fallback_engine = bench._synth_turkish(root, "merhaba")
        check(
            "bench failure falls back to espeak-ng",
            fallback_engine == "espeak-ng"
            and fallback_path == espeak_path
            and espeak_calls == [(root, "merhaba")]
            and "windows tts missing" in out2.getvalue(),
            f"engine={fallback_engine!r} out={out2.getvalue()!r}",
        )
        check(
            "bench fallback leaves PowerShell policy env untouched",
            bench.os.environ.get("PSExecutionPolicyPreference") == "Unchanged",
        )

        bench.synth = lambda _root, _text: ROOT / "missing_voice_pair_bench_output.wav"
        out3 = io.StringIO()
        with contextlib.redirect_stdout(out3):
            _, empty_engine = bench._synth_turkish(root, "merhaba")
        check(
            "bench empty TTS output falls back too",
            empty_engine == "espeak-ng" and "empty Windows TTS output" in out3.getvalue(),
            out3.getvalue(),
        )
    finally:
        bench.synth = old_synth
        bench._espeak_turkish = old_espeak
        if old_policy is None:
            bench.os.environ.pop("PSExecutionPolicyPreference", None)
        else:
            bench.os.environ["PSExecutionPolicyPreference"] = old_policy


def main():
    test_hedge_speedup_and_stale_cloud_discard()
    test_hedge_single_worker_and_abort_guards()
    test_hedge_failure_and_programmer_error()
    test_narrow_ble001_boundaries()
    test_missing_cache_circuit_preview_and_fresh_settled_timing()
    test_bench_windows_tts_fallback_without_policy_env()
    print("\n".join(RESULTS))
    if FAILS:
        print(f"VOICE STT HEDGE TESTI BASARISIZ ({len(FAILS)}/{len(RESULTS)})")
        raise SystemExit(1)
    print(f"VOICE STT HEDGE TESTI GECTI ({len(RESULTS)} kontrol)")


if __name__ == "__main__":
    main()
