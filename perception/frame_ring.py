"""Ekran kare halkası — son ~3 dakika, saniyede 1 küçük kare, yalnız RAM'de.

Her kare: zaman, 512 px JPEG (kolaj/VLM için), 160x90 gri parmak izi (fark için),
64 bit dHash (yenilik için), o anki pencere başlığı, önceki kareye fark.
180 kare ≈ 4-6 MB; deque(maxlen) ile sabit kalır, diske yazılmaz.
"""
from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Frame:
    ts: float
    jpeg: bytes
    thumb: bytes          # 160x90 gri (L) ham baytlar
    dhash: int
    title: str
    diff: float


def dhash(gray_img, size: int = 8) -> int:
    """Fark hash'i (PIL 'L' görüntü): benzer görüntüler küçük Hamming mesafesi verir."""
    from PIL import Image

    small = gray_img.resize((size + 1, size), Image.Resampling.BILINEAR)
    px = list(small.getdata())
    h = 0
    for row in range(size):
        for col in range(size):
            left = px[row * (size + 1) + col]
            right = px[row * (size + 1) + col + 1]
            h = (h << 1) | (1 if left > right else 0)
    return h


def hamming(a: int, b: int) -> int:
    return bin(int(a) ^ int(b)).count("1")


class FrameRing:
    def __init__(self, maxlen: int = 180):
        self._frames: deque[Frame] = deque(maxlen=int(maxlen))
        self._lock = threading.Lock()

    def add(self, frame: Frame) -> None:
        with self._lock:
            self._frames.append(frame)

    def since(self, t0: float) -> list[Frame]:
        with self._lock:
            return [f for f in self._frames if f.ts >= t0]

    def between(self, t0: float, t1: float) -> list[Frame]:
        """Frames with t0 <= ts <= t1, oldest first (a new list; evidence windows)."""
        with self._lock:
            return [f for f in self._frames if t0 <= f.ts <= t1]

    def latest(self) -> Frame | None:
        with self._lock:
            return self._frames[-1] if self._frames else None

    def novelty(self, h: int, now: float, exclude_recent_sec: float = 20.0) -> int:
        """Bu görüntüye en çok benzeyen ESKİ karenin Hamming mesafesi (büyük = yeni görüntü).
        Son `exclude_recent_sec` saniye hariç (az önce gördüğümüz sahnenin devamı sayılmasın)."""
        with self._lock:
            old = [f.dhash for f in self._frames if now - f.ts > exclude_recent_sec]
        if not old:
            return 0  # henüz karşılaştıracak geçmiş yok: "bilmiyorum" ≠ "yeni"
        return min(hamming(h, o) for o in old)

    def clear(self) -> None:
        with self._lock:
            self._frames.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._frames)

    def nbytes(self) -> int:
        with self._lock:
            return sum(len(f.jpeg) + len(f.thumb) for f in self._frames)


RING = FrameRing()
