"""Voice harness fake microphone (voice/fake_mic.py) + harness helpers (tools/voice_harness.py)."""
import os
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from voice import fake_mic as F  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _wav(path, sr, seconds, amp=0.3):
    t = np.arange(int(sr * seconds)) / sr
    a = (amp * np.sin(2 * np.pi * 220 * t) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(a.tobytes())


def test_gate():
    check(not F.requested({}), "no flags -> not requested")
    check(not F.requested({"JARVIS_FAKE_MIC": "1"}), "fake flag without the dev API -> refused")
    check(F.requested({"JARVIS_FAKE_MIC": "1", "JARVIS_DEV_API": "1"}), "both flags -> requested")
    old = {k: os.environ.pop(k, None) for k in ("JARVIS_FAKE_MIC", "JARVIS_DEV_API")}
    try:
        import sounddevice
        real = sounddevice.InputStream
        check(F.install() is False and sounddevice.InputStream is real, "install refuses without both flags")
        r = F.dev_push({"path": "x.wav"})
        check(not r["ok"] and "not installed" in r["detail"], "mic_wav refused while not installed")
    finally:
        for k, v in old.items():
            if v is not None:
                os.environ[k] = v


def test_install_swaps_stream():
    import sounddevice
    real = sounddevice.InputStream
    os.environ["JARVIS_FAKE_MIC"], os.environ["JARVIS_DEV_API"] = "1", "1"
    try:
        check(F.install() and F.installed(), "install with both flags")
        check(sounddevice.InputStream is F.FakeInputStream, "sounddevice.InputStream is the fake")
        check(F.install(), "idempotent")
        from voice import listener
        check(listener.sd.InputStream is F.FakeInputStream, "the listener's sd resolves the fake at call time")
    finally:
        sounddevice.InputStream = real
        F._installed = False
        os.environ.pop("JARVIS_FAKE_MIC", None)
        os.environ.pop("JARVIS_DEV_API", None)


def test_load_wav():
    d = Path(tempfile.mkdtemp(prefix="fake_mic_"))
    _wav(d / "a.wav", 22050, 1.0)
    a = F.load_wav(d / "a.wav")
    check(a.dtype == np.float32 and abs(len(a) - 16000) <= 1, f"resampled to 16 kHz ({len(a)})")
    check(abs(float(np.sqrt(np.mean(a ** 2))) - F.TARGET_RMS) < 0.005, "normalised to TARGET_RMS")
    check(float(np.abs(a).max()) <= 0.95 + 1e-6, "peak capped")


def test_stream_delivers_ambient_then_push():
    feed = F._Feed()
    old, F.FEED = F.FEED, feed
    frames, lock = [], threading.Lock()

    def cb(indata, n, _t, _s):
        with lock:
            frames.append((indata.shape, float(np.sqrt(np.mean(indata ** 2)))))
    try:
        s = F.FakeInputStream(samplerate=16000, channels=1, dtype="float32", blocksize=480, callback=cb)
        s.start()
        check(s.active, "stream active after start")
        time.sleep(0.35)
        with lock:
            amb = list(frames)
        check(len(amb) >= 6, f"real-time frames arrive ({len(amb)})")
        check(all(sh == (480, 1) for sh, _r in amb), "block shape (480, 1) like PortAudio")
        check(max(r for _s, r in amb) < 0.01, "ambient is quiet")
        item = feed.push(np.full(4800, 0.1, np.float32), "tone", lead_sec=0.06)
        check(item["sec"] == 0.36 and item["id"] == 1, f"push returns the item ({item})")
        time.sleep(0.8)
        with lock:
            loud = [r for _s, r in frames if r > 0.05]
        check(len(loud) >= 9, f"pushed samples reached the callback ({len(loud)} loud frames)")
        h = feed.snapshot()["history"][0]
        check(h["start_wall"] and h["end_wall"] and h["end_wall"] >= h["start_wall"], "first/last sample times kept")
        check(feed.snapshot()["queued_sec"] == 0, "nothing left queued")
        s.close()
        check(not s.active and s.closed, "closed")
        try:
            s.start()
            check(False, "a closed stream must not restart")
        except RuntimeError:
            check(True, "closed stream refuses start")
        try:
            F.FakeInputStream(samplerate=44100, blocksize=480, callback=cb)
            check(False, "wrong rate must raise")
        except ValueError:
            check(True, "only the listener's format is served")
    finally:
        F.FEED = old


def test_harness_helpers():
    from tools import voice_harness as H
    check(H.pct([], 0.5) is None and H.pct([3, 1, 2], 0.5) == 2 and H.pct([1, 2, 3, 4, 5], 0.9) == 5, "percentile")
    rows = [{"src": "voice", "lane": "chat", "first_audio_at_ms": 2000, "stt_done_at_ms": 1500},
            {"src": "voice", "lane": "chat", "first_audio_at_ms": 3000, "stt_done_at_ms": 1600},
            {"src": "voice", "lane": "tool", "first_audio_at_ms": 5000, "note": "ses kesildi"},
            {"src": "ask", "lane": "chat", "first_audio_at_ms": 1}]
    lines = ["[2026-12-13 10:00:00] [stdout] [BARGE-IN] ses kesildi Δ=180 ms",
             "[2026-12-13 10:00:01] [stdout] [UYKU] adsız söz atlandı: neden=istek, 7 kelime",
             "[2026-12-13 10:00:02] Traceback (most recent call last):"]
    m = H.summarize(rows, lines)
    check(m["voice_turns"] == 3 and m["chat"]["n"] == 2 and m["chat"]["p50"] in (2000, 3000), f"lanes {m}")
    check(m["tool"]["n"] == 1 and m["notes"] == ["ses kesildi"], "tool lane + notes")
    check(m["barge_cut_ms"] == [180] and len(m["sleep_events"]) == 1 and len(m["exceptions"]) == 1, "log parse")
    check(set(H.OVERHEARD) and all("lus" not in v.lower() and "lucy" not in v.lower() for v in H.OVERHEARD.values()),
          "overheard lines never carry her name")


def main():
    for fn in (test_gate, test_install_swaps_stream, test_load_wav, test_stream_delivers_ambient_then_push,
               test_harness_helpers):
        fn()
    print(f"FAKE MIC TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
