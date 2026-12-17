"""Dev-only fake microphone for the voice harness (`tools/voice_harness.py`).

A driven copy started with `JARVIS_DEV_API=1` AND `JARVIS_FAKE_MIC=1` never opens a real input device: `install()` puts
`FakeInputStream` in place of `sounddevice.InputStream`, so the listener's own `_ensure_stream` builds this stream and
everything after the device (frame queue, VAD/endpointing, barge-in, Groq STT, understanding, reply, TTS) runs its real
code. The stream delivers 30 ms frames in real time: low ambient noise, or the samples of a WAV pushed through the dev
API (`/api/debug/act {"action": "mic_wav", "path": ...}`). Each pushed item records when its first and last sample
reached the listener (wall + monotonic), the harness's ground truth for "end of speech".

Without both env flags nothing here is installed and the real microphone path is untouched.
"""
from __future__ import annotations

import os
import threading
import uuid
import time
import wave
from collections import deque
from pathlib import Path

import numpy as np

ENV = "JARVIS_FAKE_MIC"
SAMPLE_RATE = 16000
FRAME_SAMPLES = 480                 # 30 ms @ 16 kHz, the listener's block size
AMBIENT_RMS = 0.002                 # quiet room floor (calibration reads this as ambient)
TARGET_RMS = 0.08                   # pushed speech level: well above the speaker-mode barge threshold (~0.02)
MAX_PUSH_SEC = 30.0                 # engineering bound for one pushed clip
HISTORY_MAX = 50

_installed = False
_lock = threading.Lock()


def requested(env=None) -> bool:
    """Both flags present: the dev API (localhost-only debug routes) and the fake-mic switch."""
    e = os.environ if env is None else env
    return e.get("JARVIS_DEV_API") == "1" and e.get(ENV) == "1"


class _Feed:
    """Process-wide sample source shared by every FakeInputStream (the listener may reopen its stream)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: deque = deque()       # [item_dict, samples, offset]
        self._rng = np.random.default_rng(7)
        self.history: deque = deque(maxlen=HISTORY_MAX)
        self._next_id = 1
        self.frames_out = 0
        self._last_stamp = 0.0

    def push(self, audio: np.ndarray, name: str, lead_sec: float = 0.0, turn_id: str | None = None) -> dict:
        audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        # Measure before adding queue lead-in so it cannot shift the RMS frame boundaries.
        speech_end = next((min(end, len(audio)) for end in range(
            ((len(audio) + FRAME_SAMPLES - 1) // FRAME_SAMPLES) * FRAME_SAMPLES, 0, -FRAME_SAMPLES)
            if np.mean(audio[end - FRAME_SAMPLES:end] ** 2) > (2 * AMBIENT_RMS) ** 2), None)
        lead_samples = max(0, int(lead_sec * SAMPLE_RATE))
        if lead_sec > 0:
            audio = np.concatenate([np.zeros(lead_samples, np.float32), audio])
        speech_offset = (speech_end + lead_samples) / SAMPLE_RATE if speech_end is not None else None
        with self._lock:
            item = {"id": self._next_id, "name": name, "sec": round(len(audio) / SAMPLE_RATE, 3),
                    "pushed_wall": time.time(), "start_wall": None, "end_wall": None, "end_mono": None,
                    "turn_id": turn_id or uuid.uuid4().hex, "speech_end_offset_sec": speech_offset,
                    "speech_end_mono": None,
                    "queued_ahead_sec": round(self.queued_sec_locked(), 3)}
            self._next_id += 1
            self._items.append([item, audio, 0])
            self.history.append(item)
        return dict(item)

    def queued_sec_locked(self) -> float:
        return sum((len(a) - off) for _i, a, off in self._items) / SAMPLE_RATE

    def next_frame(self) -> np.ndarray:
        frame = (self._rng.standard_normal(FRAME_SAMPLES) * AMBIENT_RMS).astype(np.float32)
        with self._lock:
            # Coarse OS clocks can return the same tick for consecutive frames; keep delivery order strict.
            stamp = max(time.monotonic(), self._last_stamp + 1e-6)
            self._last_stamp = stamp
            need, pos = FRAME_SAMPLES, 0
            while need > 0 and self._items:
                entry = self._items[0]
                item, audio, off = entry
                if off == 0 and item["start_wall"] is None:
                    item["start_wall"] = time.time()
                take = min(need, len(audio) - off)
                frame[pos:pos + take] += audio[off:off + take]
                entry[2] = off + take
                offset = item["speech_end_offset_sec"]
                if offset is not None and item["speech_end_mono"] is None and entry[2] >= round(offset * SAMPLE_RATE):
                    item["speech_end_mono"] = stamp
                pos += take
                need -= take
                if entry[2] >= len(audio):
                    item["end_wall"], item["end_mono"] = time.time(), stamp
                    self._items.popleft()
            self.frames_out += 1
        return frame

    def snapshot(self) -> dict:
        with self._lock:
            return {"queued_sec": round(self.queued_sec_locked(), 3), "frames_out": self.frames_out,
                    "history": [dict(h) for h in self.history]}

    def heard(self, at: float) -> dict | None:
        """Match the captured last voiced frame to the clip being fed at that time."""
        with self._lock:
            matches = (item for item in self.history if item["speech_end_mono"] is not None)
            item = min(matches, key=lambda item: abs(at - item["speech_end_mono"]), default=None)
            return dict(item) if item is not None and abs(at - item["speech_end_mono"]) <= 0.45 else None

    def note_stt(self, turn_id: str, text: str) -> None:
        with self._lock:
            for item in reversed(self.history):
                if item["turn_id"] == turn_id:
                    item["stt_empty"] = not bool(text)
                    item["stt_done_mono"] = time.monotonic()
                    break


FEED = _Feed()


class FakeInputStream:
    """Drop-in for `sounddevice.InputStream` as the listener uses it (callback mode, mono float32)."""

    def __init__(self, samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=FRAME_SAMPLES,
                 callback=None, **_kw) -> None:
        if int(samplerate) != SAMPLE_RATE or int(blocksize) != FRAME_SAMPLES or int(channels) != 1:
            raise ValueError(f"fake mic serves {SAMPLE_RATE} Hz mono {FRAME_SAMPLES}-sample blocks only")
        self.samplerate, self.blocksize, self.channels, self.dtype = SAMPLE_RATE, FRAME_SAMPLES, 1, dtype
        self._callback = callback
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.closed = False

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop.is_set()

    def start(self) -> None:
        if self.closed:
            raise RuntimeError("stream closed")
        if self.active:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="fake-mic", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        step = FRAME_SAMPLES / SAMPLE_RATE
        nxt = time.perf_counter()
        while not self._stop.is_set():
            now = time.perf_counter()
            if now < nxt:
                time.sleep(min(step, nxt - now))
                continue
            frame = FEED.next_frame().reshape(-1, 1)
            if self._callback is not None:
                self._callback(frame, FRAME_SAMPLES, None, None)
            nxt += step
            if now - nxt > 1.0:      # the process stalled: do not burst a second of backlog into the listener
                nxt = now

    def stop(self) -> None:
        self._stop.set()
        th = self._thread
        if th is not None and th is not threading.current_thread():
            th.join(1.0)

    def abort(self) -> None:
        self.stop()

    def close(self) -> None:
        self.stop()
        self.closed = True


def install() -> bool:
    """Swap `sounddevice.InputStream` for the fake one (idempotent). Refuses unless `requested()`."""
    global _installed
    if not requested():
        return False
    with _lock:
        if _installed:
            return True
        import sounddevice
        sounddevice._real_InputStream = sounddevice.InputStream   # kept for inspection only
        sounddevice.InputStream = FakeInputStream
        _installed = True
    try:
        from core.system_log import system_log
        system_log("warning", "fake_mic", "fake microphone installed (dev harness): no real input device is opened")
    except (ImportError, OSError):
        pass
    return True


def installed() -> bool:
    return _installed


def load_wav(path) -> np.ndarray:
    """Mono float32 @ 16 kHz, RMS-normalised to TARGET_RMS (peak capped). PCM 8/16/32-bit WAV."""
    with wave.open(str(path), "rb") as w:
        sr, ch, width, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    if width == 2:
        a = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
    elif width == 4:
        a = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648.0
    elif width == 1:
        a = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"unsupported sample width {width}")
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != SAMPLE_RATE and len(a):
        t_new = np.arange(int(len(a) * SAMPLE_RATE / sr)) / SAMPLE_RATE
        a = np.interp(t_new, np.arange(len(a)) / sr, a).astype(np.float32)
    rms = float(np.sqrt(np.mean(a ** 2))) if len(a) else 0.0
    if rms > 1e-6:
        a = a * (TARGET_RMS / rms)
        peak = float(np.abs(a).max())
        if peak > 0.95:
            a = a * (0.95 / peak)
    return a.astype(np.float32)


def dev_push(body: dict) -> dict:
    """Dev API `mic_wav`: {"path": wav, "lead_sec"?: float}. Returns the queued item (id, sec, queued_ahead_sec)."""
    if not _installed:
        return {"ok": False, "detail": f"fake mic not installed (start the copy with JARVIS_DEV_API=1 {ENV}=1)"}
    p = Path(str(body.get("path") or ""))
    if p.suffix.lower() != ".wav" or not p.is_file():
        return {"ok": False, "detail": f"path must be an existing .wav: {str(p)!r}"}
    try:
        audio = load_wav(p)
    except (OSError, ValueError, EOFError, wave.Error) as exc:
        return {"ok": False, "detail": f"unreadable wav: {exc!r}"}
    if len(audio) / SAMPLE_RATE > MAX_PUSH_SEC:
        return {"ok": False, "detail": f"clip longer than {MAX_PUSH_SEC} s"}
    lead = max(0.0, min(5.0, float(body.get("lead_sec") or 0.0)))
    return {"ok": True, "detail": FEED.push(audio, p.stem, lead)}


def dev_state() -> dict:
    return {"ok": True, "detail": {"installed": _installed, **FEED.snapshot()}}
