"""Measure local faster-whisper STT on ready synthetic Turkish Piper clips.

Uses .prelive_stt_cache/manual-0.npy .. manual-5.npy (16 kHz float32) and TEXTS
from tools/prelive_stt_synth.py. Never downloads models or uses the network.
"""
from __future__ import annotations

import argparse
import ast
import ctypes
import datetime
import json
import os
import platform
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".prelive_stt_cache"
CLIPS = 6
BEAMS = (1, 5)
REPEATS = (1, 2)
THREADS = 6


def load_texts() -> list[str]:
    src = (ROOT / "tools" / "prelive_stt_synth.py").read_text(encoding="utf-8")
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "TEXTS" for t in node.targets
        ):
            texts = ast.literal_eval(node.value)
            if len(texts) != CLIPS:
                raise RuntimeError(f"expected {CLIPS} TEXTS, got {len(texts)}")
            return texts
    raise RuntimeError("TEXTS not found in tools/prelive_stt_synth.py")


def norm(text: str) -> str:
    text = text.replace("İ", "i").replace("I", "ı").lower()
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text).split())


def wer(ref: str, hyp: str) -> tuple[float, int, int]:
    r, h = norm(ref).split(), norm(hyp).split()
    if not r:
        return 0.0, 0, 0
    dp = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        prev, dp[0] = dp[0], i
        for j, hw in enumerate(h, 1):
            cur = dp[j]
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + (rw != hw))
            prev = cur
    edits = dp[-1]
    return edits / len(r), edits, len(r)


if sys.platform == "win32":
    class _PMC(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    # Private WinDLL handles: argtypes/restype must not leak onto the process-wide `ctypes.windll` copies.
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.GetCurrentProcess.restype = ctypes.c_void_p
    _psapi = ctypes.WinDLL("psapi", use_last_error=True)
    _psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong,
    ]
    _psapi.GetProcessMemoryInfo.restype = ctypes.c_int
    _HANDLE = _k32.GetCurrentProcess()

    def rss_mb() -> tuple[float, float]:
        pmc = _PMC()
        pmc.cb = ctypes.sizeof(_PMC)
        if not _psapi.GetProcessMemoryInfo(_HANDLE, ctypes.byref(pmc), pmc.cb):
            raise OSError("GetProcessMemoryInfo failed")
        return pmc.WorkingSetSize / 1048576, pmc.PeakWorkingSetSize / 1048576
else:
    import resource

    def rss_mb() -> tuple[float, float]:
        cur = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        return cur, cur


def percentile(values: list[float], p: float) -> float:
    xs = sorted(values)
    if not xs:
        return 0.0
    pos = (len(xs) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def transcribe(model, audio: np.ndarray, beam: int) -> str:
    segs, _ = model.transcribe(
        audio,
        language="tr",
        beam_size=beam,
        initial_prompt="",
        condition_on_previous_text=False,
        vad_filter=False,
    )
    return " ".join(s.text.strip() for s in segs).strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, help="write markdown report to this path")
    ap.add_argument("--json", type=Path, default=CACHE / "prelive_stt_results.json")
    args = ap.parse_args()

    os.environ["HF_HUB_OFFLINE"] = "1"
    texts = load_texts()
    clips = []
    for i in range(CLIPS):
        path = CACHE / f"manual-{i}.npy"
        a = np.load(path)
        if a.dtype != np.float32 or a.ndim != 1 or len(a) == 0:
            raise RuntimeError(f"bad clip {path}: {a.dtype} {a.shape}")
        clips.append(a)
        print(f"clip {i}: {len(a) / 16000:.2f}s ref={texts[i]}")

    rss_before_mb, _ = rss_mb()
    started = time.perf_counter()
    from faster_whisper import WhisperModel, __version__ as fw_version
    model = WhisperModel(
        "small", device="cpu", compute_type="int8",
        cpu_threads=THREADS, local_files_only=True,
    )
    load_s = time.perf_counter() - started
    rss_after_load_mb, peak_after_load_mb = rss_mb()
    print(f"model loaded in {load_s:.2f}s rss={rss_after_load_mb:.1f}MB")

    silent = np.zeros(16000, dtype=np.float32)
    warmups = {}
    for beam in BEAMS:
        t0 = time.perf_counter()
        transcribe(model, silent, beam)
        warmups[beam] = (time.perf_counter() - t0) * 1000

    rows = []
    order = [(rep, i, beam) for rep in REPEATS for i in range(CLIPS) for beam in BEAMS]
    for n, (rep, i, beam) in enumerate(order, 1):
        t0 = time.perf_counter()
        c0 = time.process_time()
        text = transcribe(model, clips[i], beam)
        wall_ms = (time.perf_counter() - t0) * 1000
        cpu_ms = (time.process_time() - c0) * 1000
        rss_cur, peak = rss_mb()
        clip_wer, edits, ref_words = wer(texts[i], text)
        row = {
            "repeat": rep, "clip": i, "beam": beam,
            "wall_ms": round(wall_ms, 1), "cpu_ms": round(cpu_ms, 1),
            "rss_mb": round(rss_cur, 1), "peak_rss_mb": round(peak, 1),
            "wer": round(clip_wer, 4), "edits": edits, "ref_words": ref_words,
            "text": text,
        }
        rows.append(row)
        print(f"[{n:02d}/{len(order)}] rep={rep} clip={i} beam={beam} "
              f"wall={wall_ms:.0f}ms cpu={cpu_ms:.0f}ms wer={clip_wer:.3f} :: {text}")

    rss_final_mb, peak_final_mb = rss_mb()
    summary = {}
    for beam in BEAMS:
        rs = [r for r in rows if r["beam"] == beam]
        wall = [r["wall_ms"] for r in rs]
        cpu = [r["cpu_ms"] for r in rs]
        edits = sum(r["edits"] for r in rs)
        ref_words = sum(r["ref_words"] for r in rs)
        summary[str(beam)] = {
            "runs": len(rs),
            "edits": edits,
            "ref_words": ref_words,
            "wer": round(edits / ref_words, 4) if ref_words else 0.0,
            "wall_p50_ms": round(percentile(wall, 0.50), 1),
            "wall_p95_ms": round(percentile(wall, 0.95), 1),
            "cpu_p50_ms": round(percentile(cpu, 0.50), 1),
            "cpu_p95_ms": round(percentile(cpu, 0.95), 1),
            "rss_max_mb": round(max(r["rss_mb"] for r in rs), 1),
            "stable": all(
                r1["text"] == r2["text"]
                for r1 in rs if r1["repeat"] == 1
                for r2 in rs if r2["repeat"] == 2 and r2["clip"] == r1["clip"]
            ),
        }

    data = {
        "model": "small", "device": "cpu", "compute_type": "int8",
        "faster_whisper": fw_version, "cpu_threads": THREADS,
        "local_files_only": True, "hf_hub_offline": True,
        "python": sys.version.split()[0], "platform": platform.platform(),
        "processor": os.environ.get("PROCESSOR_IDENTIFIER", platform.processor()),
        "load_s": round(load_s, 2),
        "rss_before_load_mb": round(rss_before_mb, 1),
        "rss_after_load_mb": round(rss_after_load_mb, 1),
        "peak_after_load_mb": round(peak_after_load_mb, 1),
        "rss_final_mb": round(rss_final_mb, 1),
        "peak_final_mb": round(peak_final_mb, 1),
        "warmup_ms": {str(k): round(v, 1) for k, v in warmups.items()},
        "summary": summary, "rows": rows,
        "texts": texts,
    }
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = []
    lines.append("# Pre-live STT measurement: faster-whisper small CPU int8")
    lines.append("")
    stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    lines.append(f"Actual run of `tools/prelive_stt.py` at {stamp}.")
    lines.append("")
    lines.append("## Setup")
    lines.append("")
    lines.append(f"- Model: `faster-whisper` {fw_version}, `small`, CPU, `int8`, "
                 f"`cpu_threads={THREADS}`, `local_files_only=True`, `HF_HUB_OFFLINE=1`.")
    lines.append("- Clips: 6 synthetic Turkish Piper clips from `.prelive_stt_cache/manual-0..5.npy` "
                 "(16 kHz float32), source voice `tr_TR-dfki-medium`; TEXTS from "
                 "`tools/prelive_stt_synth.py`.")
    lines.append("- Runs: 6 clips x 2 beams (1, 5) x 2 repeats = 24 timed transcriptions; "
                 "1 silent warmup per beam excluded from stats.")
    lines.append("- Decoding: `language=\"tr\"`, `initial_prompt=\"\"`, "
                 "`condition_on_previous_text=False`, `vad_filter=False`; only `beam_size` differs.")
    lines.append(f"- Host: `{platform.platform()}`; processor `{data['processor']}`; Python {data['python']}.")
    lines.append(f"- Model load: {load_s:.2f} s (wall); warmup ms: "
                 f"beam1={warmups[1]:.1f}, beam5={warmups[5]:.1f}.")
    lines.append("")
    lines.append("## Results")
    lines.append("")
    lines.append("| beam | runs | edits / ref words | WER | wall p50 ms | wall p95 ms | "
                 "CPU p50 ms | CPU p95 ms | max RSS MB | repeat-identical |")
    lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|")
    for beam in BEAMS:
        s = summary[str(beam)]
        lines.append(f"| {beam} | {s['runs']} | {s['edits']} / {s['ref_words']} | "
                     f"{s['wer'] * 100:.2f}% | {s['wall_p50_ms']:.1f} | {s['wall_p95_ms']:.1f} | "
                     f"{s['cpu_p50_ms']:.1f} | {s['cpu_p95_ms']:.1f} | {s['rss_max_mb']:.1f} | "
                     f"{'yes' if s['stable'] else 'no'} |")
    lines.append("")
    lines.append(f"RSS (process working set): before model import/load {rss_before_mb:.1f} MB; "
                 f"after load {rss_after_load_mb:.1f} MB; process peak after load {peak_after_load_mb:.1f} MB; "
                 f"final {rss_final_mb:.1f} MB; peak after all runs {peak_final_mb:.1f} MB.")
    lines.append("")
    lines.append("Latency percentiles use linear interpolation over the 12 timed runs per beam "
                 "(6 clips x 2 repeats). CPU time is process-wide CPU time (`time.process_time`) "
                 "for the timed transcribe call across all worker threads, so it can exceed wall "
                 "time with 6 threads; wall time is `time.perf_counter` around the call.")
    lines.append("")
    lines.append("## Actual transcripts")
    lines.append("")
    for i, ref in enumerate(texts):
        lines.append(f"### Clip {i} ({len(clips[i]) / 16000:.2f} s)")
        lines.append("")
        lines.append(f"- Reference: `{ref}`")
        for beam in BEAMS:
            for rep in REPEATS:
                r = next(x for x in rows if x["clip"] == i and x["beam"] == beam and x["repeat"] == rep)
                lines.append(f"- beam {beam}, repeat {rep} ({r['wall_ms']:.1f} ms, "
                             f"WER {r['wer'] * 100:.1f}%): `{r['text']}`")
        lines.append("")
    lines.append("## Per-run timings")
    lines.append("")
    lines.append("| repeat | clip | beam | wall ms | CPU ms | RSS MB | peak RSS MB | edits | ref words | WER |")
    lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in rows:
        lines.append(f"| {r['repeat']} | {r['clip']} | {r['beam']} | {r['wall_ms']:.1f} | "
                     f"{r['cpu_ms']:.1f} | {r['rss_mb']:.1f} | {r['peak_rss_mb']:.1f} | "
                     f"{r['edits']} | {r['ref_words']} | {r['wer'] * 100:.1f}% |")
    lines.append("")
    lines.append("## Caveats")
    lines.append("")
    lines.append("- Synthetic, clean, single-voice clips only (6 short utterances), no real user speech, "
                 "microphone, codec, noise, room echo or game load; absolute WER is not a production estimate.")
    lines.append("- Tiny sample: 12 timed runs per beam; p50/p95 are rough and a single outlier moves p95. "
                 "Two repeats only check repeatability, not confidence.")
    lines.append("- WER uses Turkish-aware lowercasing (İ->i, I->ı), strips punctuation/ellipsis, "
                 "collapses whitespace and computes word Levenshtein edits aggregated over all runs per beam; "
                 "it is case/punctuation-insensitive, and names such as `Lusi` vs `Lucy` count as errors.")
    lines.append("- RSS is process working-set sampled after each call plus process peak working set; "
                 "it includes model, libraries and allocator retention, not per-call isolated memory.")
    lines.append("- Timings are CPU-only int8 on this Windows host with 6 threads while other system "
                 "processes may run; they exclude model load, audio capture/resampling and synthesis.")
    lines.append("- Paths/numbers come from the single local run saved in "
                 "`.prelive_stt_cache/prelive_stt_results.json`; no network or model download was used.")
    lines.append("")
    report = "\n".join(lines)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
