"""Replay identical Turkish WAV arrays through both local listener configurations in real time.

`--offline` runs the synthetic Turkish TTS scenarios with the fake mic, cached Whisper small model and a fake HTTP
429 client: cold/warm on one WAV, warm noise, overlapping voices, a corrected app name and an interruption.
"""
import json
import logging
import math
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
import uuid
from contextlib import ExitStack, suppress
from pathlib import Path

from tools.voice_decode_bench import PHRASES
from tools.voice_harness import blockers
from tools.voice_thin_bench import synth


class _Fake429Response:
    status_code = 429
    headers = {"retry-after": "60"}
    text = "offline rate limit"

    def json(self):
        return {}


class _FakeHTTP429:
    """In-process rate limit response: no socket is opened."""

    def __init__(self):
        self.calls = 0

    def post(self, *args, **kwargs):
        self.calls += 1
        return _Fake429Response()

    def close(self):
        pass


def _norm_tr(text):
    import unicodedata

    value = unicodedata.normalize("NFKC", text or "")
    value = value.replace("İ", "i").replace("I", "ı").casefold()
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^\w]+", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip()


def _misses(text, expected_terms=None, expected_any=None):
    normalized = _norm_tr(text)
    if not normalized:
        return ["empty_transcript"]
    misses = []
    for term in expected_terms or ():
        if _norm_tr(term) not in normalized:
            misses.append(f"missing:{term}")
    if expected_any and not any(
        all(_norm_tr(term) in normalized for term in group) for group in expected_any
    ):
        misses.append("missing_any:" + "|".join("+".join(group) for group in expected_any))
    return misses


def _espeak_turkish(root, text):
    """Offline fallback when Windows TTS is unavailable in the sandbox."""
    import ctypes
    import wave

    import espeakng_loader
    import numpy as np

    lib = ctypes.CDLL(str(espeakng_loader.get_library_path()))
    lib.espeak_Initialize.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int
    ]
    lib.espeak_Initialize.restype = ctypes.c_int
    rate = lib.espeak_Initialize(
        2, 0, str(espeakng_loader.get_data_path()).encode("utf-8"), 0
    )
    if rate <= 0:
        raise RuntimeError("espeak-ng initialization failed")
    lib.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
    lib.espeak_SetVoiceByName.restype = ctypes.c_int
    if lib.espeak_SetVoiceByName(b"tr") != 0:
        raise RuntimeError("espeak-ng Turkish voice unavailable")
    lib.espeak_SetParameter.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lib.espeak_SetParameter.restype = ctypes.c_int
    lib.espeak_SetParameter(1, 130, 0)  # slower rate is more intelligible for Whisper

    callback_type = ctypes.CFUNCTYPE(
        ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p
    )
    chunks = []

    def _callback(samples, count, _events):
        if count > 0:
            chunks.append(np.ctypeslib.as_array(samples, shape=(count,)).copy())
        return 0

    callback = callback_type(_callback)
    lib.espeak_SetSynthCallback.argtypes = [callback_type]
    lib.espeak_SetSynthCallback(callback)
    lib.espeak_Synth.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint, ctypes.c_int,
        ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p,
    ]
    lib.espeak_Synth.restype = ctypes.c_int
    payload = text.encode("utf-8") + b"\0"
    buffer = ctypes.create_string_buffer(payload)
    if lib.espeak_Synth(
        buffer, len(payload), 0, 1, 0, 0x01, None, None
    ) != 0 or not chunks:
        raise RuntimeError("espeak-ng synthesis failed")
    samples = np.concatenate(chunks).astype("<i2")
    path = Path(root) / f"espeak-{uuid.uuid4().hex}.wav"
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(samples.tobytes())
    return path


def _synth_turkish(root, text):
    previous = os.environ.get("PSExecutionPolicyPreference")
    os.environ["PSExecutionPolicyPreference"] = "Bypass"
    windows_error = None
    try:
        try:
            path = Path(synth(Path(root), text))
            if path.is_file() and path.stat().st_size > 44:
                return path, "windows-tts"
            windows_error = "empty Windows TTS output"
        except Exception as error:  # noqa: BLE001 - any Windows TTS failure falls back to espeak-ng
            windows_error = f"{type(error).__name__}: {error}"
    finally:
        if previous is None:
            os.environ.pop("PSExecutionPolicyPreference", None)
        else:
            os.environ["PSExecutionPolicyPreference"] = previous
    print(
        json.dumps(
            {"tts_fallback": "espeak-ng", "windows_error": windows_error},
            ensure_ascii=False,
        ),
        flush=True,
    )
    return _espeak_turkish(root, text), "espeak-ng"


def _offline_scenarios(root, fake_mic):
    import numpy as np

    tts_sources = {}

    def _clip(name, text):
        path, source = _synth_turkish(root, text)
        tts_sources[name] = source
        return fake_mic.load_wav(path)

    base = _clip("base", PHRASES[0])
    corrected = _clip("corrected_app_name", PHRASES[7])
    overlap_other = _clip("overlap_other", PHRASES[8])
    interrupt = _clip("interruption", "Dur.")

    rng = np.random.default_rng(18)
    warm_noisy = np.clip(
        base + rng.normal(0, 0.006, base.shape).astype(np.float32), -0.98, 0.98
    )

    offset_samples = int(0.35 * 16000)
    mix_len = max(len(base), offset_samples + len(overlap_other))
    overlap = np.zeros(mix_len, dtype=np.float32)
    overlap[:len(base)] += base * 0.65
    overlap[offset_samples:offset_samples + len(overlap_other)] += overlap_other * 0.65

    cut = min(len(base), int(1.8 * 16000))
    cut_audio = base[:cut].copy()
    fade = min(len(cut_audio), int(0.02 * 16000))
    if fade:
        cut_audio[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    interruption = np.concatenate([
        cut_audio,
        np.zeros(int(0.12 * 16000), dtype=np.float32),
        interrupt,
    ])

    def _base_terms(text):
        return _misses(text, expected_terms=["metin", "mavi kalem"])

    return (
        [
            ("cold_same_wav", base, _base_terms),
            ("warm_same_wav", base, _base_terms),
            ("warm_noisy", warm_noisy, _base_terms),
            (
                "overlap_voices",
                overlap,
                lambda text: _misses(
                    text, expected_any=[["metin", "mavi kalem"], ["kırmızı kalem"]]
                ),
            ),
            ("corrected_app_name", corrected, lambda text: _misses(text, expected_terms=["hesap"])),
            ("interruption", interruption, lambda text: _misses(text, expected_terms=["dur"])),
        ],
        tts_sources,
    )


def _run_offline(root, fake_mic, listener):
    from faster_whisper.utils import download_model

    try:
        download_model("small", local_files_only=True)
    except Exception as error:  # noqa: BLE001 - offline bench skips cleanly on any model-load error
        print(
            f"[offline] SKIP: cached faster-whisper 'small' model not found ({type(error).__name__}); "
            "no download attempted",
            flush=True,
        )
        return 2

    scenarios, tts_sources = _offline_scenarios(root, fake_mic)
    modes = [mode.strip() for mode in os.environ.get("VOICE_OFFLINE_MODES", "0,1").split(",") if mode.strip()]
    for mode in modes:
        os.environ["JARVIS_LOCAL_OVERLAP"] = mode
        original_prewarm = listener.JarvisListener._start_prewarm
        listener.JarvisListener._start_prewarm = lambda self: False  # keep the first turn genuinely cold
        try:
            mic = listener.JarvisListener(groq_api_key="offline-bench-key")
        finally:
            listener.JarvisListener._start_prewarm = original_prewarm
        fake_http = _FakeHTTP429()
        real_http = mic._http
        mic._http = fake_http
        with suppress(OSError):
            real_http.close()
        rows = []
        try:
            mic.calibrate()
            for name, audio, expected in scenarios:
                if reasons := blockers():
                    raise RuntimeError(str(reasons))
                turn_id = f"offline-{mode}-{name}-{time.monotonic_ns()}"
                fake_mic.FEED.push(audio, name, lead_sec=0.35, turn_id=turn_id)
                mic.last_stt_timing = {}
                mic.last_confidence = None
                http_before = fake_http.calls
                text = mic.listen_once(timeout=12, silence_duration=0.95)
                finished = time.monotonic()
                item = next(
                    (entry for entry in reversed(fake_mic.FEED.snapshot()["history"])
                     if entry["turn_id"] == turn_id),
                    None,
                )
                speech_end = (item or {}).get("speech_end_mono")
                elapsed_ms = round((finished - speech_end) * 1000.0, 1) if speech_end else None
                timing = dict(mic.last_stt_timing or {})
                route = timing.get("route", "not-recorded")
                misses = expected(text)
                row = {
                    "mode": mode,
                    "scenario": name,
                    "elapsed_ms": elapsed_ms,
                    "route": route,
                    "timing": timing,
                    "http_calls": fake_http.calls - http_before,
                    "transcript": text,
                    "misses": misses,
                }
                print(json.dumps(row, ensure_ascii=False), flush=True)
                rows.append(row)
        finally:
            mic.stop()
            del mic
        summary = {
            "mode": mode,
            "tts": sorted(set(tts_sources.values())),
            "cold_same_wav_ms": rows[0]["elapsed_ms"],
            "warm_same_wav_ms": rows[1]["elapsed_ms"],
            "warm_minus_cold_ms": (
                round(rows[1]["elapsed_ms"] - rows[0]["elapsed_ms"], 1)
                if rows[0]["elapsed_ms"] is not None and rows[1]["elapsed_ms"] is not None else None
            ),
            "total_http_calls": fake_http.calls,
            "miss_count": sum(len(row["misses"]) for row in rows),
            "misses": {row["scenario"]: row["misses"] for row in rows if row["misses"]},
        }
        print(json.dumps({"summary": summary}, ensure_ascii=False), flush=True)
    return 0


def main():
    if blockers():
        raise RuntimeError("busy")
    with ExitStack() as stack:
        folder = Path(tempfile.gettempdir()) / f"jarvis-voice-pair-{os.getpid()}-{time.time_ns()}"
        folder.mkdir(parents=True)
        stack.callback(shutil.rmtree, folder, ignore_errors=True)
        stack.callback(logging.shutdown)
        root = folder
        folder = str(folder)
        os.environ.update(JARVIS_FAKE_MIC="1", JARVIS_DEV_API="1", HF_HUB_OFFLINE="1",
                          JARVIS_DATA_ROOT=folder, JARVIS_LOG_DIR=str(root / "logs"),
                          JARVIS_DB_PATH=str(root / "jarvis.db"))
        from voice import fake_mic
        if not fake_mic.install():
            raise RuntimeError("fake mic required")
        from voice import listener
        if listener.sd.InputStream is not fake_mic.FakeInputStream:
            raise RuntimeError("unexpected input")
        listener.GROQ_API_KEY = ""
        listener.default_context_hint = lambda: ""
        if "--offline" in sys.argv:
            raise SystemExit(_run_offline(root, fake_mic, listener))
        clips = [fake_mic.load_wav(synth(root, phrase)) for phrase in PHRASES]
        indices = [0, *range(len(clips)), 0, 0]
        if "--stress" in sys.argv:
            import numpy as np
            rng = np.random.default_rng(18)
            noisy = clips[3] + rng.normal(0, 0.002, clips[3].shape).astype(np.float32)
            distant = clips[5] * 0.15
            long = fake_mic.load_wav(synth(root, (
                "Lusi, sana biraz uzun bir şey anlatacağım. Sabah belgelerimi düzenledim. "
                "Sonra çalışma masamı topladım. Mavi kalemi arıyordum ama bulamadım. "
                "Şimdi fikrimi değiştirdim. Dosyanın içine sadece kırmızı kalem yaz."
            )))
            clips = [noisy, distant, long]
            indices = [0, 1, 2]
        for mode in ("0", "1"):
            os.environ["JARVIS_LOCAL_OVERLAP"] = mode
            start = time.monotonic()
            mic = listener.JarvisListener()
            print(mode, "load", round(time.monotonic() - start, 3), flush=True)
            rows = []
            try:
                mic.calibrate()
                for index in indices:
                    if reasons := blockers():
                        raise RuntimeError(str(reasons))
                    fake_mic.FEED.push(clips[index], str(index), lead_sec=0.35)
                    text = mic.listen_once(timeout=4, silence_duration=0.95)
                    end = fake_mic.FEED.snapshot()["history"][-1]["speech_end_mono"]
                    if end is None:
                        raise RuntimeError(f"clip {index} did not finish before endpoint")
                    ms = round((time.monotonic() - end) * 1000)
                    print(json.dumps([mode, index, ms, text], ensure_ascii=False), flush=True)
                    rows.append(ms)
                warm = rows[1:]
                p95 = sorted(warm)[math.ceil(.95 * len(warm)) - 1]
                print(mode, "warm median", statistics.median(warm), "p95 nearest rank", p95)
            finally:
                mic.stop()
                del mic


if __name__ == "__main__":
    main()
