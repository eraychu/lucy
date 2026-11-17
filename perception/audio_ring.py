"""Sistem sesi halkası — son ~3 dakika, yalnız RAM'de (diske asla yazılmaz).

`LoopbackRecorder` her ~21 ms'lik parçayı `RING.push()` ile buraya yazar. Halka sabit
boyutludur (180 sn × 16 kHz float32 ≈ 11,5 MB); ne kadar çalışırsa çalışsın büyümez.

Ayrıca 0 token ses istatistikleri tutar:
  * `level_fast`  : hızlı yumuşatılmış seviye (~0,3 sn)
  * `baseline`    : son ~60 sn'lik seviyelerin medyanı (ortamın "normali")
  * `surprise`    : level_fast / baseline — kahkaha, bağırma, müzik girişi gibi ani yükselişler
  * `onset`       : seviyenin son ~0,5 sn'de ani sıçraması
"""
from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

RATE = 16000


class AudioRing:
    def __init__(self, seconds: float = 180.0, rate: int = RATE):
        self.rate = int(rate)
        self.size = int(seconds * rate)
        self._buf = np.zeros(self.size, dtype=np.float32)
        self._pos = 0              # bir sonraki yazma indeksi
        self._filled = 0           # halkadaki geçerli örnek sayısı
        self._last_ts = 0.0        # en son örneğin zamanı
        self._lock = threading.Lock()
        self.level_fast = 0.0
        # 10 Hz seviye geçmişi (ts, rms) — baseline/onset için (~3 dk)
        self._levels: deque[tuple[float, float]] = deque(maxlen=int(seconds * 10))
        self._acc_sq = 0.0
        self._acc_n = 0
        self._acc_t0 = 0.0

    # ---------------------------------------------------------------- yazma
    def push(self, samples: np.ndarray, ts: float | None = None) -> None:
        a = np.asarray(samples, dtype=np.float32).ravel()
        n = len(a)
        if n == 0:
            return
        ts = float(ts if ts is not None else time.time())
        with self._lock:
            if n >= self.size:
                a = a[-self.size:]
                n = self.size
            end = self._pos + n
            if end <= self.size:
                self._buf[self._pos:end] = a
            else:
                k = self.size - self._pos
                self._buf[self._pos:] = a[:k]
                self._buf[:n - k] = a[k:]
            self._pos = end % self.size
            self._filled = min(self.size, self._filled + n)
            self._last_ts = ts
            rms = float(np.sqrt(np.mean(a * a)))
            self.level_fast = 0.35 * rms + 0.65 * self.level_fast
            # 100 ms'lik pencerelerde seviye geçmişi
            if not self._acc_n:
                self._acc_t0 = ts
            self._acc_sq += float(np.sum(a * a))
            self._acc_n += n
            if ts - self._acc_t0 >= 0.1:
                self._levels.append((ts, (self._acc_sq / max(1, self._acc_n)) ** 0.5))
                self._acc_sq, self._acc_n = 0.0, 0

    # ---------------------------------------------------------------- okuma
    def last(self, seconds: float) -> np.ndarray:
        """Son N saniyenin kopyası (en eski → en yeni)."""
        with self._lock:
            n = min(self._filled, int(max(0.0, seconds) * self.rate))
            if n == 0:
                return np.zeros(0, dtype=np.float32)
            start = (self._pos - n) % self.size
            if start + n <= self.size:
                return self._buf[start:start + n].copy()
            return np.concatenate([self._buf[start:], self._buf[:self._pos]]).copy()

    def window(self, t0: float, t1: float) -> np.ndarray:
        """[t0, t1] zaman aralığının kesiti (halkada olan kısmı)."""
        with self._lock:
            last_ts, filled = self._last_ts, self._filled
        if not filled or t1 <= t0:
            return np.zeros(0, dtype=np.float32)
        oldest_ts = last_ts - filled / self.rate
        t0, t1 = max(t0, oldest_ts), min(t1, last_ts)
        if t1 <= t0:
            return np.zeros(0, dtype=np.float32)
        span = self.last(last_ts - t0)
        keep = int((t1 - t0) * self.rate)
        return span[:keep]

    def seconds(self) -> float:
        with self._lock:
            return self._filled / self.rate

    def stats(self, now: float | None = None) -> dict:
        now = float(now if now is not None else time.time())
        with self._lock:
            lv = list(self._levels)
            fast = self.level_fast
        recent = [v for t, v in lv if now - t <= 60.0]
        baseline = float(np.median(recent)) if recent else 0.0
        short = [v for t, v in lv if now - t <= 0.5]
        before = [v for t, v in lv if 0.5 < now - t <= 3.0]
        onset = (max(short) / max(1e-4, float(np.mean(before)))) if short and before else 0.0
        return {"level_fast": round(fast, 5), "baseline": round(baseline, 5),
                "surprise": round(fast / max(0.002, baseline), 2), "onset": round(onset, 2),
                "seconds": round(self.seconds(), 1)}

    def clear(self) -> None:
        with self._lock:
            self._buf[:] = 0.0
            self._pos = self._filled = 0
            self._levels.clear()
            self.level_fast = 0.0
            self._acc_sq, self._acc_n = 0.0, 0

    def nbytes(self) -> int:
        return int(self._buf.nbytes)


RING = AudioRing()
