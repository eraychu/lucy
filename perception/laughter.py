"""Gerçek gülme algısı — Karakter planı K2 (docs/archive/plans-2026-11/LUCY_KARAKTER_PLANI.md §2.3).

Whisper Türkçe modda kahkahayı ya atıyor ya da "Altyazı M.K." halüsinasyonu üretiyor; metin güvenilmez.
Bu modül SESİN kendisini YAMNet (AudioSet, 521 sınıf; Laughter/Giggle/Snicker/Belly laugh/Chuckle) ile
yerelde, CPU'da, 0 token sınıflandırır.

Model: `model/yamnet/yamnet.onnx` (+ `yamnet.data`, `labels.txt`) — Qualcomm AI Hub YamNet v0.66.0,
float ONNX, MIT lisans; girdi [1,1,96,64] log-mel yama, çıktı [1,521] sınıf puanı. İndirme: Eray onayı
2026-11-18 (sha256 zip cf08212c…abd309). Model git'e girmez (`model/` ignore).

GÖLGE MOD: `laughter.enabled` açıkken yalnız ÖLÇER ve loglar (`system.log` `laughter`, RAM halkası,
`recent()`); Lucy'nin davranışını DEĞİŞTİRMEZ. Eşik Eray'ın gerçek kayıtlarıyla (`tools/laugh_probe.py`)
ayarlanmadan ruh haline/şaka defterine bağlanmaz (yanlış "güldün" demek yapaylıktır).
"""
from __future__ import annotations

import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = BASE_DIR / "model" / "yamnet"

SR = 16000
WIN = 400            # 25 ms
HOP = 160            # 10 ms
NFFT = 512
MEL_BANDS = 64
MEL_LO, MEL_HI = 125.0, 7500.0
LOG_OFFSET = 0.001
PATCH = 96           # 0.96 sn
PATCH_HOP = 48       # 0.48 sn
LAUGH_IDS = (13, 14, 15, 16, 17, 18)   # Laughter, Baby laughter, Giggle, Snicker, Belly laugh, Chuckle
SPEECH_ID = 0

_LOCK = threading.Lock()
_SESSION = None
_LABELS: list[str] = []
_MEL: np.ndarray | None = None
_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="laughter")
_RECENT: deque = deque(maxlen=40)


@dataclass(frozen=True)
class LaughResult:
    laugh: float          # gülme olasılığı (yama başına en yüksek, sınıflar içinde en yüksek)
    laugh_mean: float     # yamalar ortalaması
    speech: float         # konuşma olasılığı (en yüksek)
    laugh_sec: float      # gülme eşiğini aşan yaklaşık süre (sn)
    top: str              # en güçlü sınıf adı
    patches: int
    audio_sec: float


# ------------------------------------------------------------------ ön işleme (YAMNet params.py ile aynı)
def _hz_to_mel(f):
    return 1127.0 * np.log1p(np.asarray(f, dtype=np.float64) / 700.0)


def mel_matrix() -> np.ndarray:
    """tf.signal.linear_to_mel_weight_matrix eşdeğeri: (257, 64), DC satırı sıfır."""
    global _MEL
    if _MEL is not None:
        return _MEL
    bins = NFFT // 2 + 1
    freqs = np.linspace(0.0, SR / 2.0, bins)[1:]
    spec_mel = _hz_to_mel(freqs)[:, None]
    edges = np.linspace(_hz_to_mel(MEL_LO), _hz_to_mel(MEL_HI), MEL_BANDS + 2)
    lower, center, upper = edges[:-2], edges[1:-1], edges[2:]
    lo = (spec_mel - lower) / (center - lower)
    up = (upper - spec_mel) / (upper - center)
    w = np.maximum(0.0, np.minimum(lo, up))
    _MEL = np.vstack([np.zeros((1, MEL_BANDS)), w]).astype(np.float32)
    return _MEL


def resample(wave: np.ndarray, sr: int) -> np.ndarray:
    wave = np.asarray(wave, dtype=np.float32).reshape(-1)
    if sr == SR or not len(wave):
        return wave
    n = int(round(len(wave) * SR / float(sr)))
    return np.interp(np.linspace(0, len(wave) - 1, n), np.arange(len(wave)), wave).astype(np.float32)


def log_mel(wave16k: np.ndarray) -> np.ndarray:
    """(kare, 64) log-mel spektrogram."""
    w = np.asarray(wave16k, dtype=np.float32)
    min_len = PATCH * HOP + WIN - HOP          # en az bir yama
    if len(w) < min_len:
        w = np.pad(w, (0, min_len - len(w)))
    n_frames = 1 + (len(w) - WIN) // HOP
    idx = np.arange(WIN)[None, :] + HOP * np.arange(n_frames)[:, None]
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(WIN) / WIN)).astype(np.float32)  # periyodik Hann
    mag = np.abs(np.fft.rfft(w[idx] * window, n=NFFT)).astype(np.float32)
    return np.log(mag @ mel_matrix() + LOG_OFFSET)


def patches(spec: np.ndarray) -> np.ndarray:
    """(N, 1, 96, 64) model girdileri."""
    n = 1 + max(0, (len(spec) - PATCH) // PATCH_HOP)
    return np.stack([spec[i * PATCH_HOP:i * PATCH_HOP + PATCH] for i in range(n)])[:, None].astype(np.float32)


# ------------------------------------------------------------------ model
def available() -> bool:
    return (MODEL_DIR / "yamnet.onnx").exists() and (MODEL_DIR / "yamnet.data").exists()


def _session():
    global _SESSION, _LABELS
    with _LOCK:
        if _SESSION is None:
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1      # arka planda, sohbeti yavaşlatmasın
            _SESSION = ort.InferenceSession(str(MODEL_DIR / "yamnet.onnx"), sess_options=opts,
                                            providers=["CPUExecutionProvider"])
            _LABELS = [x.strip() for x in (MODEL_DIR / "labels.txt").read_text(encoding="utf-8").splitlines()
                       if x.strip()]
        return _SESSION


def class_scores(wave: np.ndarray, sr: int = SR) -> np.ndarray:
    """(yama, 521) sınıf puanları."""
    sess = _session()
    name = sess.get_inputs()[0].name
    out = [sess.run(None, {name: p[None]})[0][0] for p in patches(log_mel(resample(wave, sr)))]
    logits = np.clip(np.stack(out).astype(np.float64), -60.0, 60.0)
    return (1.0 / (1.0 + np.exp(-logits))).astype(np.float32)   # Qualcomm sürümü ham logit döndürür


def labels() -> list[str]:
    _session()
    return list(_LABELS)


def analyze(wave: np.ndarray, sr: int = SR, threshold: float | None = None) -> LaughResult:
    sc = class_scores(wave, sr)
    laugh = sc[:, LAUGH_IDS].max(axis=1)
    thr = float(_cfg("laughter.threshold", 0.35) if threshold is None else threshold)
    top_i = int(np.argmax(sc.max(axis=0)))
    names = labels()
    return LaughResult(
        laugh=round(float(laugh.max()), 3),
        laugh_mean=round(float(laugh.mean()), 3),
        speech=round(float(sc[:, SPEECH_ID].max()), 3),
        laugh_sec=round(float((laugh >= thr).sum()) * PATCH_HOP * HOP / SR, 2),
        top=names[top_i] if top_i < len(names) else str(top_i),
        patches=int(len(sc)),
        audio_sec=round(len(wave) / float(sr), 2),
    )


# ------------------------------------------------------------------ gölge mod gözlemi
def _cfg(key: str, default):
    try:
        from core import config
        return config.get(key)
    except (ImportError, KeyError):
        return default


def enabled() -> bool:
    return bool(_cfg("laughter.enabled", False)) and available()


def observe(wave: np.ndarray, sr: int = SR, *, text: str = "", dropped: bool = False, source: str = "mic") -> bool:
    """Dinleyicinin kestiği ses parçasını ARKA PLANDA puanla, logla (davranış değiştirmez). Kuyruğa alındıysa True."""
    if not enabled() or wave is None or not len(wave):
        return False
    _POOL.submit(_observe_job, np.array(wave, dtype=np.float32, copy=True), int(sr), str(text or ""),
                 bool(dropped), source)
    return True


def _observe_job(wave, sr, text, dropped, source) -> None:
    t0 = time.perf_counter()
    try:
        r = analyze(wave, sr)
    except Exception as exc:  # noqa: BLE001 — algı hatası sohbeti etkilemesin; görünür kalsın
        from core.system_log import system_log
        system_log("warning", "laughter", f"analiz hatası {type(exc).__name__}: {exc}", echo_console=False)
        return
    ms = round((time.perf_counter() - t0) * 1000)
    rec = {"ts": time.time(), "source": source, "text": text[:80], "dropped": dropped, "ms": ms, **asdict(r)}
    with _LOCK:
        _RECENT.append(rec)
    from core.system_log import system_log
    system_log("info", "laughter",
               f"gülme={r.laugh:.2f} (ort {r.laugh_mean:.2f}, {r.laugh_sec:.1f} sn) konuşma={r.speech:.2f} "
               f"en={r.top!r} {r.audio_sec:.1f} sn {ms} ms | stt={'ATILDI ' if dropped else ''}{text[:50]!r}",
               echo_console=False)


def recent(n: int = 10) -> list[dict]:
    with _LOCK:
        return list(_RECENT)[-max(1, int(n)):]
