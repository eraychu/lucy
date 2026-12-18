"""Offline Whisper/Groq STT resilience tests and optional synthetic local bench.

No network, microphone or private logs; `--bench` uses the cached small model with a synthetic fixture.
"""
from __future__ import annotations

import contextlib
import io
import sys
import threading
import time
import types
import wave
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from voice import listener as L

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class FakeResp:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = headers or {}
        self.text = "SECRET_RESPONSE_BODY"

    def json(self):
        return self._payload


class FakeHTTP:
    def __init__(self, fn):
        self.fn = fn
        self.calls = []

    def post(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.fn(*args, **kwargs)


class StubModel:
    def __init__(self, text="yerel metin", delay=0.0):
        self.text = text
        self.delay = delay
        self.calls = []

    def transcribe(self, audio, **kwargs):
        self.calls.append(kwargs)
        if self.delay:
            time.sleep(self.delay)
        seg = types.SimpleNamespace(
            text=self.text, avg_logprob=-0.1, no_speech_prob=0.01, compression_ratio=1.0,
        )
        return [seg], None


def new_listener(groq="test-key", http=None, model=None, deadline=0.3):
    obj = L.JarvisListener.__new__(L.JarvisListener)
    obj.model_size = "small"
    obj.device = "cpu"
    obj.compute_type = "int8"
    obj.groq_api_key = groq
    obj.groq_model = "whisper-large-v3-turbo"
    obj._local_model = model
    obj._local_overlap = False
    obj.last_confidence = None
    obj.last_stt_timing = {}
    obj.prompt_hint_fn = None
    obj._http = http or FakeHTTP(lambda *a, **k: FakeResp(200, {"text": "bulut"}))
    obj._model_lock = threading.Lock()
    obj._prewarm_lock = threading.Lock()
    obj._prewarm_started = False
    obj._prewarm_thread = None
    obj._prewarm_event = threading.Event()
    obj._groq_circuit_lock = threading.Lock()
    obj._groq_circuit_until = 0.0
    obj._groq_probe_inflight = False
    obj._groq_worker_lock = threading.Lock()
    obj._groq_worker = None
    obj._groq_deadline = deadline
    return obj


def test_concurrent_cold_start_single_model_load():
    import faster_whisper

    old = faster_whisper.WhisperModel
    loads = []

    class SlowModel(StubModel):
        def __init__(self, size, **kwargs):
            loads.append((size, kwargs))
            time.sleep(0.08)
            super().__init__()

    faster_whisper.WhisperModel = SlowModel
    try:
        obj = new_listener(groq=None, model=None)
        barrier = threading.Barrier(4)
        models = []

        def run():
            barrier.wait(1.0)
            models.append(obj._get_local_model())

        threads = [threading.Thread(target=run, daemon=True) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(2.0)
        check("concurrent cold start loads model once", len(loads) == 1, repr(loads))
        check("concurrent callers share the loaded model", len(models) == 4 and len({id(m) for m in models}) == 1)
    finally:
        faster_whisper.WhisperModel = old


def test_prewarm_cached_local_only_nonblocking_and_uncached_skip():
    import faster_whisper
    import faster_whisper.utils as fw_utils

    old_dl, old_wm = fw_utils.download_model, faster_whisper.WhisperModel
    dl_calls, wm_calls = [], []

    class PrewarmModel(StubModel):
        def __init__(self, size, **kwargs):
            wm_calls.append((size, kwargs))
            time.sleep(0.12)
            super().__init__()

        def transcribe(self, audio, **kwargs):
            super().transcribe(audio, **kwargs)
            return [], None

    fw_utils.download_model = lambda size, **kw: dl_calls.append((size, kw)) or "cached"
    faster_whisper.WhisperModel = PrewarmModel
    try:
        obj = new_listener(groq="k", model=None)
        t0 = time.monotonic()
        started = obj._start_prewarm()
        elapsed = time.monotonic() - t0
        check("prewarm starts without blocking", started and elapsed < 0.08, f"{elapsed:.3f}s")
        check("prewarm started before model load finishes", not obj._prewarm_event.is_set())
        check("duplicate prewarm start is ignored", obj._start_prewarm() is False)
        check("prewarm event completes", obj._prewarm_event.wait(1.5))
        check("prewarm cache check is local-only", dl_calls and dl_calls[0][1].get("local_files_only") is True)
        check("prewarm loads model local-only", wm_calls and wm_calls[0][1].get("local_files_only") is True)
        check("prewarm primes model with silence", bool(obj._local_model) and len(obj._local_model.calls) == 1)

        def no_download(*a, **k):
            raise RuntimeError("model not cached")

        fw_utils.download_model = no_download
        wm_calls.clear()
        obj2 = new_listener(groq="k", model=None)
        check("uncached prewarm starts", obj2._start_prewarm() is True)
        check("uncached prewarm finishes without load", obj2._prewarm_event.wait(1.0) and not wm_calls)
        check("uncached prewarm leaves no model", obj2._local_model is None)
    finally:
        fw_utils.download_model, faster_whisper.WhisperModel = old_dl, old_wm


def test_cloud_success_does_not_wait_for_local_model():
    payload = {"text": "mavi kalem", "segments": [{"text": "mavi kalem", "avg_logprob": -0.2, "no_speech_prob": 0.01}]}
    http = FakeHTTP(lambda *a, **k: FakeResp(200, payload))
    obj = new_listener(groq="k", http=http, model=None)
    obj._prewarm_started = True
    t0 = time.monotonic()
    text = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
    elapsed = time.monotonic() - t0
    check("cloud success returns quickly", text == "mavi kalem" and elapsed < 0.25, f"{elapsed:.3f}s")
    check("cloud success skips local model load", obj._local_model is None)
    check("cloud success records route and confidence", obj.last_stt_timing.get("route") == "groq" and obj.last_confidence is not None)


def test_network_error_and_deadline_fallback_are_sanitized():
    def fail(*a, **k):
        raise httpx.ConnectError("Bearer sk-SECRET https://api.example/private")

    obj = new_listener(http=FakeHTTP(fail), model=StubModel("yerel metin"), deadline=0.2)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        text = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
    printed = out.getvalue()
    check("connect error falls back to local", text == "yerel metin" and obj.last_stt_timing.get("route") == "local")
    check("connect error keeps warning prefix", "SES UYARISI (Groq) > bağlantı hatası" in printed, printed)
    check("connect error does not leak secret or url", "sk-SECRET" not in printed and "api.example" not in printed, printed)

    def slow(*a, **k):
        time.sleep(0.25)
        return FakeResp(200, {"text": "gec gelen", "segments": []})

    slow_http = FakeHTTP(slow)
    obj2 = new_listener(http=slow_http, model=StubModel("hizli yerel"), deadline=0.04)
    t0 = time.monotonic()
    with contextlib.redirect_stdout(io.StringIO()):
        text2 = obj2._transcribe_audio(np.zeros(1600, dtype=np.float32))
    elapsed = time.monotonic() - t0
    check("cloud deadline falls back immediately", text2 == "hizli yerel" and elapsed < 0.2, f"{elapsed:.3f}s")
    check("cloud deadline recorded in timing", obj2.last_stt_timing.get("timeout") is True, repr(obj2.last_stt_timing))


def test_late_timeout_result_is_ignored():
    def slow(*a, **k):
        time.sleep(0.12)
        seg = {"text": "gec gelen", "avg_logprob": -0.01, "no_speech_prob": 0.0}
        return FakeResp(200, {"text": "gec gelen", "segments": [seg]})

    http = FakeHTTP(slow)
    obj = new_listener(http=http, model=StubModel("yerel metin"), deadline=0.03)
    with contextlib.redirect_stdout(io.StringIO()):
        text = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
    conf = dict(obj.last_confidence or {})
    timing = dict(obj.last_stt_timing)
    time.sleep(0.2)
    check("late timeout returns local text", text == "yerel metin")
    check("late timeout leaves confidence untouched", obj.last_confidence == conf and conf.get("avg_logprob") == -0.1)
    check("late timeout leaves timing untouched", obj.last_stt_timing == timing and timing.get("route") == "local")
    check("late timeout does not issue another request", len(http.calls) == 1)


def test_429_circuit_open_skip_and_half_open_probe():
    replies = [
        FakeResp(429, headers={"retry-after": "0.15"}),
        FakeResp(200, {"text": "bulut", "segments": [{"text": "bulut", "avg_logprob": -0.2, "no_speech_prob": 0.01}]}),
        FakeResp(429, headers={"retry-after": "0.5"}),
    ]
    http = FakeHTTP(lambda *a, **k: replies.pop(0))
    obj = new_listener(http=http, model=StubModel("yerel metin"), deadline=0.2)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        first = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
    check("429 falls back locally same turn", first == "yerel metin" and obj.last_stt_timing.get("circuit_opened") is True)
    check("429 warning is sanitized", "SES UYARISI (Groq) > Groq HTTP 429" in out.getvalue(), out.getvalue())
    check("429 body is not logged", "SECRET_RESPONSE_BODY" not in out.getvalue())
    check("429 opens circuit into future", obj._groq_circuit_until > time.monotonic())

    with contextlib.redirect_stdout(io.StringIO()):
        second = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
    check("open circuit skips Groq HTTP entirely", second == "yerel metin" and len(http.calls) == 1)
    check("open circuit timing marks skip", obj.last_stt_timing.get("circuit_open") is True)

    time.sleep(0.18)
    with contextlib.redirect_stdout(io.StringIO()):
        third = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
    check("expired circuit permits one probe", third == "bulut" and len(http.calls) == 2)
    check("probe success closes circuit", obj._groq_circuit_until == 0.0 and obj.last_stt_timing.get("probe") is True)

    obj._groq_circuit_until = time.monotonic() - 0.001
    with contextlib.redirect_stdout(io.StringIO()):
        fourth = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
    check("failed probe falls back and reopens circuit", fourth == "yerel metin" and len(http.calls) == 3)
    check("failed probe marks reopen", obj.last_stt_timing.get("circuit_reopened") is True)
    check("failed probe reopens into future", obj._groq_circuit_until > time.monotonic())


def test_retry_after_parser_bounds():
    check("retry-after seconds parsed", L._retry_after_seconds("2.5") == 2.5)
    check("retry-after capped", L._retry_after_seconds("999") == 60.0)
    check("retry-after missing uses default", L._retry_after_seconds(None) == 8.0)
    check("retry-after invalid uses default", L._retry_after_seconds("not-a-date") == 8.0)


def test_half_open_probe_is_single_flight():
    def slow_ok(*a, **k):
        time.sleep(0.08)
        return FakeResp(200, {"text": "bulut", "segments": [{"text": "bulut", "avg_logprob": -0.2, "no_speech_prob": 0.01}]})

    http = FakeHTTP(slow_ok)
    obj = new_listener(http=http, model=StubModel("yerel metin"), deadline=0.2)
    obj._groq_circuit_until = time.monotonic() - 0.001
    barrier = threading.Barrier(2)
    out: list[str] = []

    def run():
        barrier.wait(1.0)
        with contextlib.redirect_stdout(io.StringIO()):
            out.append(obj._transcribe_audio(np.zeros(1600, dtype=np.float32)))

    threads = [threading.Thread(target=run, daemon=True) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(2.0)
    check("only one half-open probe is sent", len(http.calls) == 1, f"calls={len(http.calls)}")
    check("other caller falls back locally during probe", sorted(out) == ["bulut", "yerel metin"], repr(out))
    check("probe flag cleared after completion", obj._groq_probe_inflight is False)


def test_missing_local_cache_is_graceful_without_download_and_recovers():
    import faster_whisper

    old_wm = faster_whisper.WhisperModel
    attempts = []

    class MissingModel:
        def __init__(self, size, **kwargs):
            attempts.append((size, kwargs))
            raise RuntimeError("model not cached")

    faster_whisper.WhisperModel = MissingModel
    try:
        http = FakeHTTP(lambda *a, **k: FakeResp(429, {"error": "rate"}, {"retry-after": "60"}))
        obj = new_listener(groq="k", http=http, model=None, deadline=0.2)
        obj.last_confidence = {"avg_logprob": -0.01, "no_speech": 0.0}
        text = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
        check("missing local cache returns empty text", text == "", repr(text))
        check("missing local cache loads local-only", attempts and attempts[0][1].get("local_files_only") is True, repr(attempts))
        check("missing local cache clears stale confidence", obj.last_confidence is None)
        check("missing local cache records graceful local timing",
              obj.last_stt_timing.get("route") == "local" and obj.last_stt_timing.get("local_unavailable") is True,
              repr(obj.last_stt_timing))
        check("missing local cache does not retain a failed model", obj._local_model is None)

        class RecoveryModel(StubModel):
            def __init__(self, size, **kwargs):
                attempts.append((size, kwargs))
                super().__init__("model geri geldi")

        faster_whisper.WhisperModel = RecoveryModel
        recovered = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
        check("local fallback recovers once cache exists", recovered == "model geri geldi", repr(recovered))
        check("recovery publishes fresh confidence and route",
              obj.last_confidence is not None and obj.last_stt_timing.get("route") == "local",
              repr(obj.last_confidence))
        check("recovery still uses local-only model loading",
              len(attempts) >= 2 and attempts[-1][1].get("local_files_only") is True, repr(attempts))
    finally:
        faster_whisper.WhisperModel = old_wm


def test_single_inflight_groq_worker_after_timeout():
    entered = threading.Event()
    release = threading.Event()
    payload = {"text": "bulut", "segments": [{"text": "bulut", "avg_logprob": -0.1, "no_speech_prob": 0.01}]}

    def post(*a, **k):
        entered.set()
        release.wait(1.5)
        return FakeResp(200, payload)

    http = FakeHTTP(post)
    obj = new_listener(groq="k", http=http, model=StubModel("yerel"), deadline=0.05)
    try:
        t0 = time.monotonic()
        first = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
        first_elapsed = time.monotonic() - t0
        check("timed-out request falls back locally", first == "yerel" and first_elapsed < 0.5, f"{first_elapsed:.3f}s")
        check("timed-out worker remains in-flight", entered.wait(0.5) and obj._groq_worker is not None and obj._groq_worker.is_alive())
        check("timed-out cloud timing marked", obj.last_stt_timing.get("timeout") is True, repr(obj.last_stt_timing))

        second = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
        check("second call skips HTTP while old worker is alive", second == "yerel" and len(http.calls) == 1, repr(http.calls))
        check("second call reports in-flight fallback", obj.last_stt_timing.get("in_flight") is True, repr(obj.last_stt_timing))

        release.set()
        deadline = time.monotonic() + 1.0
        while obj._groq_worker is not None and time.monotonic() < deadline:
            time.sleep(0.01)
        check("in-flight slot clears when worker exits", obj._groq_worker is None)
        third = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
        check("next turn sends HTTP once worker is free", third == "bulut" and len(http.calls) == 2, f"{third!r} {len(http.calls)}")
        check("late worker result does not override accepted result",
              obj.last_stt_timing.get("route") == "groq" and obj.last_confidence is not None, repr(obj.last_stt_timing))
    finally:
        release.set()


def test_mic_recheck_before_after_send_and_local_decode():
    old_is_off = L.mic_switch.is_off
    state = {"off": False}
    L.mic_switch.is_off = lambda: state["off"]
    try:
        http = FakeHTTP(lambda *a, **k: FakeResp(200, {"text": "bulut"}))
        obj = new_listener(groq="k", http=http, model=StubModel("yerel"), deadline=0.5)
        old_wav = L._float32_to_wav_bytes

        def wav_then_off(audio):
            state["off"] = True
            return old_wav(audio)

        L._float32_to_wav_bytes = wav_then_off
        try:
            obj.last_confidence = {"avg_logprob": -0.02, "no_speech": 0.0}
            text = obj._transcribe_audio(np.zeros(1600, dtype=np.float32))
        finally:
            L._float32_to_wav_bytes = old_wav
        check("mic off immediately before send prevents HTTP", text == "" and not http.calls, repr(http.calls))
        check("pre-send mute clears stale confidence", obj.last_confidence is None)

        state["off"] = False

        def post_then_off(*a, **k):
            state["off"] = True
            return FakeResp(200, {"text": "bulut"})

        http2 = FakeHTTP(post_then_off)
        obj2 = new_listener(groq="k", http=http2, model=StubModel("yerel"), deadline=0.5)
        obj2.last_confidence = {"avg_logprob": -0.02, "no_speech": 0.0}
        text2 = obj2._transcribe_audio(np.zeros(1600, dtype=np.float32))
        check("mic off immediately after send drops cloud text", text2 == "" and len(http2.calls) == 1, f"{text2!r} {len(http2.calls)}")
        check("post-send mute leaves no confidence", obj2.last_confidence is None)
        check("post-send mute is marked in timing", obj2.last_stt_timing.get("muted") is True, repr(obj2.last_stt_timing))

        state["off"] = False

        class MuteDuringDecode(StubModel):
            def transcribe(self, audio, **kwargs):
                result = super().transcribe(audio, **kwargs)
                state["off"] = True
                return result

        obj3 = new_listener(groq=None, http=http, model=MuteDuringDecode("yerel"), deadline=0.5)
        obj3.last_confidence = {"avg_logprob": -0.02, "no_speech": 0.0}
        text3 = obj3._transcribe_audio(np.zeros(1600, dtype=np.float32))
        check("mic off after local decode drops local text", text3 == "", repr(text3))
        check("post-decode mute clears confidence", obj3.last_confidence is None)

        state["off"] = True
        obj4 = new_listener(groq="k", http=http, model=StubModel("yerel"), deadline=0.5)
        obj4.last_confidence = {"avg_logprob": -0.02, "no_speech": 0.0}
        text4 = obj4._transcribe_audio(np.zeros(1600, dtype=np.float32))
        check("muted turn returns empty and clears stale confidence", text4 == "" and obj4.last_confidence is None)

        class MuteOnLock:
            def __init__(self):
                self._lock = threading.Lock()

            def __enter__(self):
                self._lock.acquire()
                state["off"] = True

            def __exit__(self, *args):
                self._lock.release()

        state["off"] = False
        http5 = FakeHTTP(lambda *a, **k: FakeResp(200, {"text": "bulut"}))
        obj5 = new_listener(groq="k", http=http5, model=StubModel("yerel"), deadline=0.5)
        obj5._groq_circuit_until = time.monotonic() - 0.001
        obj5._groq_circuit_lock = MuteOnLock()
        text5 = obj5._transcribe_audio(np.zeros(1600, dtype=np.float32))
        check(
            "pre-send mute after probe acquisition releases probe flag",
            text5 == "" and not http5.calls and obj5._groq_probe_inflight is False,
            f"{text5!r} calls={len(http5.calls)} flag={obj5._groq_probe_inflight}",
        )
    finally:
        L.mic_switch.is_off = old_is_off


def bench_real_cached_model():
    path = ROOT / "tests" / "fixtures" / "stt_synthetic.wav"
    if not path.is_file():
        print("[SKIP] real cached STT bench: synthetic fixture missing")
        return
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    http = FakeHTTP(lambda *a, **k: FakeResp(429, headers={"retry-after": "60"}))
    obj = new_listener(groq="bench-key", http=http, model=None, deadline=0.25)
    if not obj._local_model_cached("small"):
        print("[SKIP] real cached STT bench: small model not cached locally")
        return
    obj._http = http
    with contextlib.redirect_stdout(io.StringIO()):
        first_text = obj._transcribe_audio(audio)
    cold = dict(obj.last_stt_timing)
    with contextlib.redirect_stdout(io.StringIO()):
        second_text = obj._transcribe_audio(audio)
    warm = dict(obj.last_stt_timing)
    check("real cached bench first fallback is local", cold.get("route") == "local", repr(cold))
    check("real cached bench warm fallback skips both cloud and load", warm.get("route") == "local" and warm.get("circuit_open") is True, repr(warm))
    check("real cached bench warm load is effectively zero", warm.get("local_load_ms", 99) < 5.0, repr(warm))
    print(f"[BENCH] sr={sr} audio_s={len(audio)/sr:.2f} cold={cold} warm={warm} texts={first_text!r}/{second_text!r}")


def main() -> int:
    tests = (
        test_concurrent_cold_start_single_model_load,
        test_prewarm_cached_local_only_nonblocking_and_uncached_skip,
        test_cloud_success_does_not_wait_for_local_model,
        test_network_error_and_deadline_fallback_are_sanitized,
        test_late_timeout_result_is_ignored,
        test_429_circuit_open_skip_and_half_open_probe,
        test_retry_after_parser_bounds,
        test_half_open_probe_is_single_flight,
        test_missing_local_cache_is_graceful_without_download_and_recovers,
        test_single_inflight_groq_worker_after_timeout,
        test_mic_recheck_before_after_send_and_local_decode,
    )
    for test in tests:
        try:
            test()
        except Exception as exc:  # noqa: BLE001
            check(test.__name__, False, f"{type(exc).__name__}: {exc}")
    if "--bench" in sys.argv:
        try:
            bench_real_cached_model()
        except Exception as exc:  # noqa: BLE001
            check("bench_real_cached_model", False, f"{type(exc).__name__}: {exc}")
    for line in RESULTS:
        print(line)
    print(f"{len(RESULTS) - len(FAILS)}/{len(RESULTS)} checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
