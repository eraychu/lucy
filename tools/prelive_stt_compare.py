"""Offline STT comparison: Piper vs eSpeak on clean and degraded synthetic audio.

Calls the real local decoder (`voice.listener.JarvisListener._decode_local`) on a
minimally constructed listener (no mic, UI, Groq or network). Degraded clips are
mixed deterministically in memory and saved as scratch `.npy` files. Transcript
semantics are scored against fixed expected facts for measurement only; the live
LLM `understand()` path is not called.
"""
from __future__ import annotations

import argparse
import ctypes
import datetime
import json
import os
import platform
import sys
import time
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".prelive_stt_cache"
sys.path.insert(0, str(ROOT))

from tools.prelive_stt import percentile, wer
from tools.prelive_stt_synth import TEXTS, resample_16k

VOICES = ("piper", "espeak")
CONDITIONS = ("clean", "low_volume", "noise", "competing_voice")
SNR_DB = 10.0
LOW_VOLUME = 0.2
COMPETING_GAIN = 0.5

# Fixed expected facts for the six synthetic phrases. Terms are ASCII-folded
# substring alternatives; this is an offline scoring rubric, not runtime logic.
CASES = [
    {
        "intent": "write_text",
        "final_target": "text: mavi kalem",
        "intent_terms": [("mavi",), ("kalem",), ("yaz",)],
        "target_terms": [("mavi",), ("kalem",), ("yaz",)],
        "correction": None,
        "apps": [],
    },
    {
        "intent": "create_text_file",
        "final_target": "desktop text file with mavi kalem",
        "intent_terms": [("metin",), ("dosya",), ("olustur",)],
        "target_terms": [("masa",), ("metin",), ("dosya",), ("mavi",), ("kalem",), ("yaz",)],
        "correction": None,
        "apps": [],
    },
    {
        "intent": "create_folder_corrected",
        "final_target": "folder in Documents",
        "intent_terms": [("klasor",), ("olustur",)],
        "target_terms": [("belge",), ("klasor",), ("olustur",)],
        "correction": ("vazgec",),
        "apps": [],
    },
    {
        "intent": "open_app_corrected",
        "final_target": "Calculator",
        "intent_terms": [("hesap",), ("makine",), ("ac",)],
        "target_terms": [("hesap",), ("makine",)],
        "correction": ("yok",),
        "apps": [
            [("paint", "pent", "peynt")],
            [("hesap",), ("makine",)],
        ],
    },
    {
        "intent": "replace_text_corrected",
        "final_target": "text: kirmizi kalem",
        "intent_terms": [("kirmizi",), ("kalem",), ("yaz",)],
        "target_terms": [("kirmizi",), ("kalem",)],
        "correction": ("yerine",),
        "apps": [],
    },
    {
        "intent": "open_app_and_write",
        "final_target": "Notepad with mavi kalem",
        "intent_terms": [("not",), ("defter",), ("ac",)],
        "target_terms": [("not",), ("defter",), ("mavi",), ("kalem",), ("yaz",)],
        "correction": None,
        "apps": [[("not",), ("defter",)]],
    },
]

_TR = str.maketrans({
    "ç": "c", "Ç": "c", "ğ": "g", "Ğ": "g", "ı": "i", "I": "i",
    "İ": "i", "ö": "o", "Ö": "o", "ş": "s", "Ş": "s", "ü": "u", "Ü": "u",
})


def fold(text: str) -> str:
    text = text.translate(_TR).lower()
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text).split())


def matches(text: str, groups) -> bool:
    t = fold(text)
    return all(any(term in t for term in group) for group in groups)


def synth_espeak(text: str) -> np.ndarray:
    """Synthesize one Turkish phrase with the locally installed espeak-ng."""
    import espeakng_loader

    lib = ctypes.CDLL(str(espeakng_loader.get_library_path()))
    lib.espeak_Initialize.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
    ]
    lib.espeak_Initialize.restype = ctypes.c_int
    sr = lib.espeak_Initialize(
        2, 0, str(espeakng_loader.get_data_path()).encode("utf-8"), 0,
    )
    if sr <= 0:
        raise RuntimeError("espeak-ng init failed")
    lib.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
    lib.espeak_SetVoiceByName.restype = ctypes.c_int
    if lib.espeak_SetVoiceByName(b"tr") != 0:
        raise RuntimeError("espeak-ng Turkish voice failed")
    chunks = []
    cb_type = ctypes.CFUNCTYPE(
        ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p,
    )

    def on_synth(wav, count, _events):
        if count > 0:
            chunks.append(np.ctypeslib.as_array(wav, shape=(count,)).copy())
        return 0

    callback = cb_type(on_synth)
    lib.espeak_SetSynthCallback.argtypes = [cb_type]
    lib.espeak_SetSynthCallback(callback)
    lib.espeak_Synth.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint, ctypes.c_int,
        ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p,
    ]
    lib.espeak_Synth.restype = ctypes.c_int
    lib.espeak_Synchronize.argtypes = []
    lib.espeak_Synchronize.restype = ctypes.c_int
    raw = text.encode("utf-8")
    buf = ctypes.create_string_buffer(raw)
    if lib.espeak_Synth(buf, len(raw) + 1, 0, 1, 0, 1, None, None) != 0:
        raise RuntimeError("espeak-ng synth failed")
    lib.espeak_Synchronize()
    pcm = np.concatenate(chunks).astype(np.float32) / 32768.0
    return resample_16k(pcm, sr)


def rms(audio: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(audio, dtype=np.float64)))) if len(audio) else 0.0


def fit_len(audio: np.ndarray, n: int) -> np.ndarray:
    if len(audio) >= n:
        return audio[:n]
    if len(audio) == 0:
        return np.zeros(n, dtype=np.float32)
    return np.tile(audio, int(np.ceil(n / len(audio))))[:n]


def mix_clip(voice: str, condition: str, index: int, clips: dict) -> np.ndarray:
    base = clips[voice][index]
    if condition == "clean":
        return base.copy()
    if condition == "low_volume":
        return (base * LOW_VOLUME).astype(np.float32)
    if condition == "noise":
        rng = np.random.default_rng(20261218 + index)
        noise = rng.standard_normal(len(base)).astype(np.float32)
        noise *= rms(base) / (10.0 ** (SNR_DB / 20.0)) / max(rms(noise), 1e-9)
        mixed = base + noise
    elif condition == "competing_voice":
        other_voice = "espeak" if voice == "piper" else "piper"
        other = fit_len(clips[other_voice][(index + 1) % len(TEXTS)], len(base))
        gain = COMPETING_GAIN * rms(base) / max(rms(other), 1e-9)
        mixed = base + other * gain
    else:
        raise ValueError(condition)
    peak = float(np.max(np.abs(mixed))) if len(mixed) else 0.0
    if peak > 0.99:
        mixed = mixed * (0.99 / peak)
    return mixed.astype(np.float32)


def make_listener():
    from voice.listener import JarvisListener

    obj = JarvisListener.__new__(JarvisListener)
    obj.model_size = "small"
    obj.device = "cpu"
    obj.compute_type = "int8"
    obj._local_overlap = True
    obj.groq_api_key = None
    return obj


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--audio-dir", type=Path, default=CACHE / "prelive_compare_audio")
    ap.add_argument("--out", type=Path, default=CACHE / "prelive_stt_compare_results.json")
    args = ap.parse_args()
    if args.repeats < 1:
        raise SystemExit("--repeats must be >= 1")

    piper = []
    for i in range(len(TEXTS)):
        path = CACHE / f"manual-{i}.npy"
        a = np.load(path)
        if a.dtype != np.float32 or a.ndim != 1 or not len(a):
            raise RuntimeError(f"bad clip {path}: {a.dtype} {a.shape}")
        piper.append(a)
    espeak = []
    for i, text in enumerate(TEXTS):
        clip = synth_espeak(text)
        if clip.dtype != np.float32 or not len(clip):
            raise RuntimeError(f"bad eSpeak clip {i}")
        espeak.append(clip)
    clips = {"piper": piper, "espeak": espeak}

    audio = {v: {c: [] for c in CONDITIONS} for v in VOICES}
    args.audio_dir.mkdir(parents=True, exist_ok=True)
    for voice in VOICES:
        for condition in CONDITIONS:
            for i in range(len(TEXTS)):
                clip = mix_clip(voice, condition, i, clips)
                audio[voice][condition].append(clip)
                np.save(args.audio_dir / f"{voice}_{condition}_{i}.npy", clip)

    from voice.listener import WHISPER_PROMPT
    from faster_whisper import __version__ as fw_version

    listener = make_listener()
    started = time.perf_counter()
    listener._decode_local(np.zeros(8000, dtype=np.float32), "", local_only=True)
    load_s = time.perf_counter() - started
    load_ms = getattr(listener, "_local_model_load_ms", load_s * 1000.0)
    print(f"model loaded in {load_ms:.1f} ms (warmup wall {load_s:.2f} s)")

    rows = []
    total = len(VOICES) * len(CONDITIONS) * len(TEXTS) * args.repeats
    n = 0
    for voice in VOICES:
        for condition in CONDITIONS:
            for repeat in range(1, args.repeats + 1):
                for i, ref in enumerate(TEXTS):
                    a = audio[voice][condition][i]
                    c0 = time.process_time()
                    t0 = time.perf_counter()
                    text, conf = listener._decode_local(a, WHISPER_PROMPT, local_only=True)
                    wall_ms = (time.perf_counter() - t0) * 1000.0
                    cpu_ms = (time.process_time() - c0) * 1000.0
                    clip_wer, edits, ref_words = wer(ref, text)
                    case = CASES[i]
                    corr_ok = (
                        matches(text, [case["correction"]])
                        if case["correction"] is not None else None
                    )
                    app_ok = sum(1 for groups in case["apps"] if matches(text, groups))
                    row = {
                        "voice": voice, "condition": condition, "clip": i, "repeat": repeat,
                        "wall_ms": round(wall_ms, 1), "cpu_ms": round(cpu_ms, 1),
                        "wer": round(clip_wer, 4), "edits": edits, "ref_words": ref_words,
                        "text": text,
                        "intent": case["intent"], "intent_ok": matches(text, case["intent_terms"]),
                        "final_target": case["final_target"],
                        "target_ok": matches(text, case["target_terms"]),
                        "correction_ok": corr_ok,
                        "apps_expected": len(case["apps"]), "apps_ok": app_ok,
                        "avg_logprob": None if not conf else conf.get("avg_logprob"),
                    }
                    rows.append(row)
                    n += 1
                    print(f"[{n:03d}/{total}] {voice}/{condition} clip={i} rep={repeat} "
                          f"wall={wall_ms:.0f}ms wer={clip_wer:.3f} "
                          f"intent={int(row['intent_ok'])} target={int(row['target_ok'])} "
                          f"::{text}")

    summary = {}
    for voice in VOICES:
        summary[voice] = {}
        for condition in CONDITIONS:
            rs = [r for r in rows if r["voice"] == voice and r["condition"] == condition]
            edits = sum(r["edits"] for r in rs)
            ref_words = sum(r["ref_words"] for r in rs)
            wall = [r["wall_ms"] for r in rs]
            cpu = [r["cpu_ms"] for r in rs]
            corr_runs = [r for r in rs if r["correction_ok"] is not None]
            apps_expected = sum(r["apps_expected"] for r in rs)
            apps_ok = sum(r["apps_ok"] for r in rs)
            stable = all(
                len({r["text"] for r in rs if r["clip"] == i}) == 1
                for i in range(len(TEXTS))
            )
            summary[voice][condition] = {
                "runs": len(rs),
                "edits": edits, "ref_words": ref_words,
                "wer": round(edits / ref_words, 4) if ref_words else 0.0,
                "wall_p50_ms": round(percentile(wall, 0.50), 1),
                "wall_p95_ms": round(percentile(wall, 0.95), 1),
                "cpu_p50_ms": round(percentile(cpu, 0.50), 1),
                "cpu_p95_ms": round(percentile(cpu, 0.95), 1),
                "intent_ok": sum(r["intent_ok"] for r in rs),
                "target_ok": sum(r["target_ok"] for r in rs),
                "corrections_ok": sum(r["correction_ok"] is True for r in corr_runs),
                "corrections_expected": len(corr_runs),
                "apps_ok": apps_ok, "apps_expected": apps_expected,
                "repeat_identical": stable,
            }

    data = {
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "decoder": "voice.listener.JarvisListener._decode_local",
        "model": "small", "device": "cpu", "compute_type": "int8",
        "cpu_threads": 6, "beam_size": 5, "prompt": WHISPER_PROMPT,
        "faster_whisper": fw_version, "local_files_only": True, "hf_hub_offline": True,
        "python": sys.version.split()[0], "platform": platform.platform(),
        "processor": os.environ.get("PROCESSOR_IDENTIFIER", platform.processor()),
        "load_ms": round(load_ms, 1), "warmup_wall_s": round(load_s, 2),
        "repeats": args.repeats, "snr_db": SNR_DB, "low_volume": LOW_VOLUME,
        "competing_gain": COMPETING_GAIN, "noise_seed_base": 20261218,
        "audio_dir": str(args.audio_dir), "texts": TEXTS, "cases": CASES,
        "summary": summary, "runs": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nwrote {args.out}")
    print("\nvoice   condition        runs   WER    intent target corr    apps   "
          "p50 ms  p95 ms  stable")
    for voice in VOICES:
        for condition in CONDITIONS:
            s = summary[voice][condition]
            print(f"{voice:7s} {condition:15s} {s['runs']:4d} {s['wer']*100:5.1f}% "
                  f"{s['intent_ok']:2d}/{s['runs']:<2d} {s['target_ok']:2d}/{s['runs']:<2d} "
                  f"{s['corrections_ok']}/{s['corrections_expected']}   "
                  f"{s['apps_ok']}/{s['apps_expected']}   "
                  f"{s['wall_p50_ms']:6.0f} {s['wall_p95_ms']:6.0f}  "
                  f"{'yes' if s['repeat_identical'] else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
