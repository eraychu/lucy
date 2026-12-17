"""Offline regression tests for PauseDecode and JarvisListener._decode_local.

No microphone, audio device, model loading or network access: a stub model supplies fake Whisper segments.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _result_with_timeout(job, timeout: float = 2.0):
    """Read job.result() on a daemon thread so a broken implementation cannot hang this script."""
    box: dict[str, object] = {}
    done = threading.Event()

    def read() -> None:
        try:
            box["status"] = "ok"
            box["value"] = job.result()
        except BaseException as exc:  # noqa: BLE001
            box["status"] = "error"
            box["error"] = exc
        finally:
            done.set()

    helper = threading.Thread(target=read, daemon=True)
    helper.start()
    if not done.wait(timeout):
        return "timeout", None
    if box["status"] == "ok":
        return "ok", box.get("value")
    return "error", box.get("error")


def test_pause_decode_starts_background_and_returns_tuple() -> None:
    from voice.overlap import PauseDecode

    release = threading.Event()
    started = threading.Event()
    seen_threads = []
    expected = ("mavi kalem yaz", {"avg_logprob": -0.2, "no_speech": 0.05})

    def decode():
        seen_threads.append(threading.current_thread())
        started.set()
        release.wait(2.0)
        return expected

    t0 = time.monotonic()
    job = PauseDecode(decode)
    elapsed = time.monotonic() - t0
    check("constructor starts decode in background without blocking", elapsed < 0.75, f"elapsed={elapsed:.3f}s")
    check("background decoder runs", started.wait(1.0))
    check(
        "background decoder is not the caller thread",
        bool(seen_threads) and seen_threads[0] is not threading.current_thread(),
    )
    release.set()
    status, value = _result_with_timeout(job)
    check("result() returns the decode tuple", status == "ok" and value == expected, f"{status}: {value!r}")
    check("decode runs exactly once", len(seen_threads) == 1, f"calls={len(seen_threads)}")


def test_pause_decode_contains_decode_exception() -> None:
    from voice.overlap import PauseDecode

    started = threading.Event()
    release = threading.Event()

    def decode():
        started.set()
        release.wait(2.0)
        raise RuntimeError("offline fake decode failure")

    job = None
    ctor_error = None
    try:
        job = PauseDecode(decode)
    except Exception as exc:  # noqa: BLE001
        ctor_error = exc
    check("decode exception does not escape constructor", ctor_error is None, repr(ctor_error))
    check("failing decoder starts in background", started.wait(1.0))
    release.set()
    if job is not None:
        status, value = _result_with_timeout(job)
        check("decode exception does not escape result()", status == "ok", f"{status}: {value!r}")
        check("decode failure yields None", status == "ok" and value is None, repr(value))


def test_pause_decode_concurrent_instances_are_isolated() -> None:
    from voice.overlap import PauseDecode

    slow_gate = threading.Event()
    slow_started = threading.Event()
    slow_expected = ("gec gelen parca", {"avg_logprob": -0.3, "no_speech": 0.02})

    def slow_decode():
        slow_started.set()
        slow_gate.wait(2.0)
        return slow_expected

    slow_job = PauseDecode(slow_decode)
    check("slow decode starts in background", slow_started.wait(1.0))

    fast_jobs = {}
    fast_expected = {}
    for i in range(5):
        expected = (f"parca-{i}", {"avg_logprob": -0.1 * (i + 1), "no_speech": 0.02 * i})
        fast_expected[i] = expected
        fast_jobs[i] = PauseDecode(lambda expected=expected: expected)

    def failing_decode():
        raise RuntimeError("fake failure")

    failing_job = PauseDecode(failing_decode)

    for i, expected in fast_expected.items():
        status, value = _result_with_timeout(fast_jobs[i])
        check(f"fast instance {i} returns its own tuple", status == "ok" and value == expected, f"{status}: {value!r}")
    status, value = _result_with_timeout(failing_job)
    check(
        "failing sibling returns None without affecting others",
        status == "ok" and value is None,
        f"{status}: {value!r}",
    )

    slow_gate.set()
    status, value = _result_with_timeout(slow_job)
    check(
        "slow instance returns its own tuple after release",
        status == "ok" and value == slow_expected,
        f"{status}: {value!r}",
    )


def test_pause_decode_preserves_empty_text_and_none_confidence() -> None:
    from voice.overlap import PauseDecode

    expected = ("", None)
    status, value = _result_with_timeout(PauseDecode(lambda: expected))
    check(
        "valid tuple with empty text and None confidence is not a failure",
        status == "ok" and value == expected,
        f"{status}: {value!r}",
    )


class _StubModel:
    """Stand-in for faster_whisper.WhisperModel: records calls and yields fake segments."""

    def __init__(self, segments_or_fn):
        self._segments_or_fn = segments_or_fn
        self.calls: list[tuple[object, dict[str, object]]] = []
        self._lock = threading.Lock()

    def transcribe(self, audio, **kwargs):
        with self._lock:
            self.calls.append((audio, dict(kwargs)))
        source = self._segments_or_fn
        segments = source(audio, kwargs) if callable(source) else source
        return iter(segments), SimpleNamespace(language=kwargs.get("language"))


def _audio(fill: float):
    import numpy as np

    return np.full(1600, fill, dtype=np.float32)


def _segment(text: str, *, avg_logprob=-0.2, no_speech_prob=0.05, compression_ratio=1.1):
    return SimpleNamespace(
        text=text,
        avg_logprob=avg_logprob,
        no_speech_prob=no_speech_prob,
        compression_ratio=compression_ratio,
    )


def _listener_with_stub(model):
    from voice.listener import JarvisListener

    listener = JarvisListener.__new__(JarvisListener)
    listener._local_model = model
    listener._model_lock = threading.Lock()
    listener.model_size = "small"
    listener.last_confidence = None
    return listener


def test_decode_local_forwards_prompt_and_returns_text_confidence() -> None:
    audio = _audio(0.1)
    prompt = "Lucy, Eray, Paint uygulaması, mavi kalem"
    model = _StubModel(
        [
            _segment(" mavi kalem yaz ", avg_logprob=-0.2, no_speech_prob=0.05, compression_ratio=1.0),
            _segment(" ve kaydet ", avg_logprob=-0.4, no_speech_prob=0.25, compression_ratio=1.2),
        ]
    )
    listener = _listener_with_stub(model)
    decode = getattr(listener, "_decode_local", None)
    check("JarvisListener._decode_local exists", callable(decode), type(decode).__name__)
    if not callable(decode):
        return

    result = decode(audio, prompt)
    check("_decode_local returns (text, confidence)", isinstance(result, tuple) and len(result) == 2, repr(result))
    if not (isinstance(result, tuple) and len(result) == 2):
        return
    text, confidence = result
    check("_decode_local returns joined decoded text", text == "mavi kalem yaz ve kaydet", repr(text))
    check(
        "_decode_local returns summary confidence",
        confidence == {"avg_logprob": -0.3, "no_speech": 0.25},
        repr(confidence),
    )
    check("_decode_local calls the stub model once", len(model.calls) == 1, f"calls={len(model.calls)}")
    if model.calls:
        call_audio, kwargs = model.calls[0]
        check(
            "prompt is forwarded as initial_prompt",
            kwargs.get("initial_prompt") == prompt,
            repr(kwargs.get("initial_prompt")),
        )
        check("configured audio is forwarded to the stub model", call_audio is audio, type(call_audio).__name__)


def test_decode_local_filters_noise_segments() -> None:
    model = _StubModel(
        [
            _segment(" Merhaba ", avg_logprob=-0.15, no_speech_prob=0.05, compression_ratio=1.1),
            _segment("Altyazı M.K.", avg_logprob=-0.10, no_speech_prob=0.10, compression_ratio=3.2),
            _segment("abone olmayı unutmayın", avg_logprob=-1.4, no_speech_prob=0.85, compression_ratio=1.2),
            _segment(" devam et ", avg_logprob=-0.9, no_speech_prob=0.7, compression_ratio=2.4),
        ]
    )
    listener = _listener_with_stub(model)
    decode = getattr(listener, "_decode_local", None)
    check("JarvisListener._decode_local exists for noise test", callable(decode), type(decode).__name__)
    if not callable(decode):
        return

    result = decode(_audio(0.2), "Lucy, Eray")
    check("noise-filtered decode returns a two-tuple", isinstance(result, tuple) and len(result) == 2, repr(result))
    if not (isinstance(result, tuple) and len(result) == 2):
        return
    text, confidence = result
    check("noisy segments are dropped and clean text is kept", text == "Merhaba devam et", repr(text))
    check(
        "noise-filtered decode still returns confidence",
        isinstance(confidence, dict)
        and isinstance(confidence.get("avg_logprob"), (int, float))
        and isinstance(confidence.get("no_speech"), (int, float)),
        repr(confidence),
    )


def test_decode_local_all_noise_returns_empty_text() -> None:
    model = _StubModel(
        [
            _segment("Altyazı M.K.", avg_logprob=-0.1, no_speech_prob=0.1, compression_ratio=3.0),
            _segment("abone olmayı unutmayın", avg_logprob=-1.5, no_speech_prob=0.9, compression_ratio=1.0),
        ]
    )
    listener = _listener_with_stub(model)
    decode = getattr(listener, "_decode_local", None)
    check("JarvisListener._decode_local exists for all-noise test", callable(decode), type(decode).__name__)
    if not callable(decode):
        return

    result = decode(_audio(0.3), "Lucy, Eray")
    check("all-noise decode returns a two-tuple", isinstance(result, tuple) and len(result) == 2, repr(result))
    if isinstance(result, tuple) and len(result) == 2:
        check("all-noise decode returns empty text", result[0] == "", repr(result[0]))


def test_decode_local_concurrent_calls_are_isolated() -> None:
    audio_a = _audio(0.4)
    audio_b = _audio(0.5)
    prompt_a = "ilk istek"
    prompt_b = "ikinci istek"

    def responder(audio, _kwargs):
        if audio is audio_a:
            time.sleep(0.05)
            return [_segment("mavi kalem", avg_logprob=-0.1, no_speech_prob=0.01, compression_ratio=1.0)]
        return [_segment("kırmızı kalem", avg_logprob=-0.5, no_speech_prob=0.3, compression_ratio=1.1)]

    model = _StubModel(responder)
    listener = _listener_with_stub(model)
    decode = getattr(listener, "_decode_local", None)
    check("JarvisListener._decode_local exists for concurrent test", callable(decode), type(decode).__name__)
    if not callable(decode):
        return

    start = threading.Barrier(2)
    results: dict[str, object] = {}
    errors: list[BaseException] = []

    def run(key: str, audio, prompt: str) -> None:
        try:
            start.wait(2.0)
            results[key] = decode(audio, prompt)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    first = threading.Thread(target=run, args=("a", audio_a, prompt_a), daemon=True)
    second = threading.Thread(target=run, args=("b", audio_b, prompt_b), daemon=True)
    first.start()
    second.start()
    first.join(2.0)
    second.join(2.0)
    check("concurrent _decode_local calls do not raise", not errors, repr(errors))
    check(
        "concurrent _decode_local call A gets its own result",
        results.get("a") == ("mavi kalem", {"avg_logprob": -0.1, "no_speech": 0.01}),
        repr(results.get("a")),
    )
    check(
        "concurrent _decode_local call B gets its own result",
        results.get("b") == ("kırmızı kalem", {"avg_logprob": -0.5, "no_speech": 0.3}),
        repr(results.get("b")),
    )
    prompts = sorted(kwargs.get("initial_prompt") for _, kwargs in model.calls)
    check("concurrent calls forward their own prompts", prompts == sorted((prompt_a, prompt_b)), repr(prompts))


def main() -> int:
    tests = (
        test_pause_decode_starts_background_and_returns_tuple,
        test_pause_decode_contains_decode_exception,
        test_pause_decode_concurrent_instances_are_isolated,
        test_pause_decode_preserves_empty_text_and_none_confidence,
        test_decode_local_forwards_prompt_and_returns_text_confidence,
        test_decode_local_filters_noise_segments,
        test_decode_local_all_noise_returns_empty_text,
        test_decode_local_concurrent_calls_are_isolated,
    )
    for test in tests:
        try:
            test()
        except Exception as exc:  # noqa: BLE001
            check(test.__name__, False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
