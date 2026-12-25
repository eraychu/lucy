"""Microphone input relative to recent accepted speech. No audio retained."""
from collections import deque
from statistics import median
from types import SimpleNamespace

import numpy as np


_ENOUGH_HISTORY = 5
_SIMILAR_DB = 2.0
_CLUE_NOTE = "Bu gözlem tek başına niyeti veya muhatabı göstermez."


def _direction(value):
    if value is None:
        return None
    if abs(value) <= _SIMILAR_DB:
        return "similar"
    return "higher" if value > 0 else "lower"


class VoiceLevelTracker:
    def __init__(self):
        self.history = deque(maxlen=15)

    def reset(self):
        self.history.clear()

    def _cue(self, n, delta, previous_delta):
        last = _direction(previous_delta)
        if last is None:
            return "Ses düzeyi için henüz karşılaştırma yok. " + _CLUE_NOTE
        text = {
            "similar": "Ses düzeyi bir önceki söze yakın.",
            "higher": "Ses düzeyi bir önceki söze göre daha yüksek.",
            "lower": "Ses düzeyi bir önceki söze göre daha düşük.",
        }[last]
        recent = _direction(delta)
        if n >= _ENOUGH_HISTORY and recent != last:
            text += " " + {
                "similar": "Son sözlerin genel düzeyine yakın.",
                "higher": "Son sözlerin genel düzeyine göre yüksek.",
                "lower": "Son sözlerin genel düzeyine göre düşük.",
            }[recent]
        return text + " " + _CLUE_NOTE

    def measure_and_record(self, parts, *, ambient_rms, speech_threshold, learn):
        from core.system_log import system_log

        threshold = max(ambient_rms * 1.25, speech_threshold * 0.55, 1e-6)
        levels = []
        for part in parts:
            samples = np.asarray(part, dtype=np.float32).reshape(-1)
            frames = samples[:samples.size // 480 * 480].reshape(-1, 480)  # 30 ms at 16 kHz
            if not len(frames):
                continue
            rms = np.sqrt(np.mean(np.square(frames, dtype=np.float64), axis=1))
            active = rms[np.isfinite(rms) & (rms > threshold)]
            levels.extend(20.0 * np.log10(active))
        if len(levels) < 3:
            return None
        level = float(median(levels))
        n = len(self.history)
        delta = level - median(self.history) if n else None
        previous_delta = level - self.history[-1] if n else None
        if learn:
            self.history.append(level)
        delta_text = "none" if delta is None else f"{delta:+.1f}"
        previous_text = "none" if previous_delta is None else f"{previous_delta:+.1f}"
        system_log("info", "voice_level",
                   f"dbfs={level:.1f} delta={delta_text} previous_delta={previous_text} n={n}")
        return SimpleNamespace(text=self._cue(n, delta, previous_delta), dbfs=level,
                               delta=delta, previous_delta=previous_delta, n=n)
