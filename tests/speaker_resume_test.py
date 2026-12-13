"""Audio output after Windows sleep / lock / resume or a device change (voice/speaker.py + core/liveness, slice 6h).

SDL keeps a channel "busy" when its output device died under it, so a sentence never ends and nothing is heard. Pins: a sound
still "playing" well past its own length makes the speaker open the mixer afresh instead of waiting forever; the resume hook
re-opens the mixer when she is not speaking (and leaves a sentence being spoken alone); the watchdog's resume runs the
registered hooks on their own threads. Fake pygame / bridge; nothing is played."""
import os
import struct
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="speaker_resume_logs_"))

import jarvis_bridge  # noqa: E402
from core import liveness  # noqa: E402
from voice import speaker as S  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Chan:
    def __init__(self, busy=True):
        self.busy = busy
        self.stopped = 0

    def get_busy(self):
        return self.busy

    def play(self, sound):
        pass

    def stop(self):
        self.stopped += 1

    def set_volume(self, v):
        pass


class _Mixer:
    def __init__(self):
        self.inits = 0
        self.quits = 0
        self.on = True
        self.chan = _Chan()

    def init(self, **k):
        self.inits += 1
        self.on = True

    def quit(self):
        self.quits += 1
        self.on = False

    def get_init(self):
        return (44100, -16, 1) if self.on else None

    def set_num_channels(self, n):
        pass

    def Channel(self, i):
        return self.chan

    def Sound(self, f):
        return type("Snd", (), {"get_length": lambda self: 0.2, "set_volume": lambda self, v: None})()


def _wav(sec=0.2):
    n = int(44100 * sec) * 2
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + n, b"WAVE", b"fmt ", 16, 1, 1, 44100, 88200, 2, 16, b"data", n) + b"\0" * n


def _speaker(mixer):
    sp = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
    sp.__dict__.update(dict(_play_lock=threading.Lock(), _current_stop_event=None, _speaking=False, _mixer_ready=True,
                            _channel=mixer.chan, _last_interrupt=None, _pending_texts=[], _spoken_texts=[], _epoch=0,
                            _stream_completed=False, _audio_started_for=None, _ducked=False, _now_playing=""))
    return sp


def _patched(mixer):
    saved = (S.pygame.mixer, jarvis_bridge.set_state, jarvis_bridge.send_amplitude, jarvis_bridge.compute_rms_envelope,
             jarvis_bridge.compute_mouth_tone, jarvis_bridge.set_emotion)
    S.pygame.mixer = mixer
    jarvis_bridge.set_state = lambda *a, **k: None
    jarvis_bridge.send_amplitude = lambda *a, **k: None
    jarvis_bridge.compute_rms_envelope = lambda *a, **k: []
    jarvis_bridge.compute_mouth_tone = lambda *a, **k: []
    jarvis_bridge.set_emotion = lambda *a, **k: None
    return saved


def _restore(saved):
    (S.pygame.mixer, jarvis_bridge.set_state, jarvis_bridge.send_amplitude, jarvis_bridge.compute_rms_envelope,
     jarvis_bridge.compute_mouth_tone, jarvis_bridge.set_emotion) = saved


def test_a_channel_that_never_finishes_reopens_the_mixer_instead_of_waiting_forever():
    mx = _Mixer()
    saved = _patched(mx)
    old = S.AUDIO_OVERRUN_SEC
    S.AUDIO_OVERRUN_SEC = 0.15
    try:
        sp = _speaker(mx)
        ev = threading.Event()
        t0 = time.monotonic()
        done = threading.Thread(target=lambda: sp._play_wav_bytes(_wav(0.2), ev, ""), daemon=True)
        done.start()
        done.join(6.0)
        check(not done.is_alive(), "the sentence ended instead of waiting forever on a dead output device")
        check(time.monotonic() - t0 < 5.0, "within a few seconds")
        check(mx.quits == 1 and mx.inits == 1 and sp._mixer_ready, f"the mixer was opened afresh: quits={mx.quits} inits={mx.inits}")
        # a healthy channel that finishes on time is left alone
        mx2 = _Mixer()
        mx2.chan.busy = False
        _restore(saved)
        saved = _patched(mx2)
        sp2 = _speaker(mx2)
        sp2._play_wav_bytes(_wav(0.2), threading.Event(), "")
        check(mx2.quits == 0, "a healthy output is never reopened")
    finally:
        S.AUDIO_OVERRUN_SEC = old
        _restore(saved)


def test_resume_reopens_the_mixer_only_when_she_is_not_speaking():
    mx = _Mixer()
    saved = _patched(mx)
    try:
        sp = _speaker(mx)
        sp._speaking = True
        sp._on_resume()
        check(mx.quits == 0, "mid-sentence: left alone")
        sp._speaking = False
        sp._on_resume()
        check(mx.quits == 1 and mx.inits == 1 and sp._mixer_ready, "idle: output reopened on the current default device")
        mx.init = lambda **k: (_ for _ in ()).throw(RuntimeError("no device"))
        sp.reinit_mixer("test")   # no output device at all right now: not a crash
        check(sp._mixer_ready is False, "and the next play retries through _ensure_mixer")
    finally:
        _restore(saved)


def test_resume_hooks_run_on_their_own_threads_and_a_failing_one_is_harmless():
    liveness.reset_for_tests()
    ran, gate = [], threading.Event()

    def good():
        ran.append("good")

    def boom():
        raise RuntimeError("x")

    def hangs():
        gate.wait(10)

    liveness.on_resume(good)
    liveness.on_resume(good)   # registering twice does not run twice
    liveness.on_resume(boom)
    liveness.on_resume(hangs)
    t0 = time.monotonic()
    n = liveness.run_resume_hooks()
    check(n == 3 and time.monotonic() - t0 < 1.0, "a hook that hangs does not hold the caller (the housekeeping thread)")
    time.sleep(0.3)
    check(ran == ["good"], f"each ran once: {ran}")
    gate.set()
    liveness.reset_for_tests()
    src = (ROOT / "run_jarvis3d.py").read_text(encoding="utf-8")
    check("liveness.run_resume_hooks()" in src, "the housekeeping loop runs them when a resume was detected")
    sp = (ROOT / "voice" / "speaker.py").read_text(encoding="utf-8")
    check("liveness.on_resume(self._on_resume)" in sp, "the speaker registers itself")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = []
    for fn in tests:
        try:
            fn()
            print(f"  ok  {fn.__name__}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            print(f"  FAIL {fn.__name__}: {type(exc).__name__}: {exc}")
            failed.append(fn.__name__)
    if failed:
        print(f"SES CIKISI UYKU TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"SES CIKISI UYKU TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
