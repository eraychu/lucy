"""Interruptible playback wait in voice/speaker.py.

Pins that `_play_wav_bytes` waits on `stop_event.wait(0.025)` instead of sleeping blindly: an interrupt
wakes the loop immediately and still stops the channel + clears state, while normal playback keeps its
40 fps amplitude cadence. Fake pygame / bridge / clock; no real audio and no real sleeps."""
import os
import struct
import sys
import tempfile
import threading
import traceback
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="speaker_wakeup_logs_"))

import jarvis_bridge  # noqa: E402
from core import latency  # noqa: E402
from voice import loudness  # noqa: E402
from voice import speaker as S  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Clock:
    def __init__(self):
        self.t = 100.0
        self.sleep_calls = []

    def monotonic(self):
        return self.t

    def perf_counter(self):
        return self.t

    def time(self):
        return 1_700_000_000.0 + self.t

    def sleep(self, sec):
        self.sleep_calls.append(sec)
        self.t += sec


class _WaitEvent:
    def __init__(self, clock, interrupt_on_wait=False):
        self.clock = clock
        self.flag = False
        self.wait_calls = []
        self.interrupt_on_wait = interrupt_on_wait

    def is_set(self):
        return self.flag

    def set(self):
        self.flag = True

    def wait(self, timeout=None):
        self.wait_calls.append(timeout)
        if self.interrupt_on_wait:
            self.flag = True
            return True
        self.clock.t += float(timeout or 0.0)
        return self.flag


class _BareEvent:
    """An event-like object with only is_set (no wait): playback must fall back to the old sleep."""

    def __init__(self):
        self.flag = False

    def is_set(self):
        return self.flag


class _Snd:
    def __init__(self, length):
        self.length = length
        self.volume = 1.0

    def get_length(self):
        return self.length

    def set_volume(self, v):
        self.volume = v


class _Chan:
    def __init__(self, busy_checks=0, stay_busy=False):
        self.busy_checks = busy_checks
        self.stay_busy = stay_busy
        self.busy_queries = 0
        self.played = []
        self.stopped = 0
        self.volumes = []

    def get_busy(self):
        self.busy_queries += 1
        if self.stay_busy:
            return True
        return self.busy_queries <= self.busy_checks

    def play(self, sound):
        self.played.append(sound)

    def stop(self):
        self.stopped += 1

    def set_volume(self, v):
        self.volumes.append(v)


class _Mixer:
    def __init__(self, chan):
        self.chan = chan
        self.sounds = []
        self.inits = 0
        self.quits = 0
        self.on = True

    def init(self, **k):
        self.inits += 1
        self.on = True

    def quit(self):
        self.quits += 1
        self.on = False

    def get_init(self):
        return (44100, -16, 2) if self.on else None

    def set_num_channels(self, n):
        pass

    def Channel(self, i):
        return self.chan

    def Sound(self, f):
        snd = _Snd(0.2)
        self.sounds.append(snd)
        return snd


def _wav(sec=0.2):
    n = int(44100 * sec) * 2
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + n, b"WAVE", b"fmt ", 16, 1, 1, 44100, 88200, 2, 16, b"data", n) + b"\0" * n


def _speaker(mixer):
    sp = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
    sp.__dict__.update(dict(_play_lock=threading.Lock(), _current_stop_event=None, _speaking=False, _mixer_ready=True,
                            _channel=mixer.chan, _last_interrupt=None, _pending_texts=[], _spoken_texts=[], _epoch=0,
                            _stream_completed=False, _audio_started_for=None, _ducked=False, _now_playing=""))
    return sp


def _log():
    return {"amps": [], "states": [], "records": [], "env_fps": [], "tone_fps": []}


@contextmanager
def _patched(mixer, clock, log):
    def fake_envelope(wav, fps=40):
        log["env_fps"].append(fps)
        return [0.9, 0.7, 0.5, 0.3, 0.1]

    def fake_tone(wav, fps=40):
        log["tone_fps"].append(fps)
        return ["a", "b", "c"]

    fake_server = SimpleNamespace(audio_goes_to_phone=lambda: False)
    patches = [
        patch.object(S.pygame, "mixer", mixer),
        patch.object(S, "time", clock),
        patch.object(S, "_expression_gain", lambda: 1.0),
        patch.object(S, "_show_subtitle", lambda *a, **k: None),
        patch.object(S, "_clear_subtitle", lambda: None),
        patch.object(loudness, "condition", lambda wav: (wav, {"dur": 0.2})),
        patch.object(loudness, "record", lambda *a, **k: log["records"].append((a, k))),
        patch.object(loudness, "silent_output", lambda: False),
        patch.object(jarvis_bridge, "set_state", lambda st: log["states"].append(st)),
        patch.object(jarvis_bridge, "send_amplitude", lambda *a: log["amps"].append(a)),
        patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None),
        patch.object(jarvis_bridge, "infer_emotion", lambda text: "neutral"),
        patch.object(jarvis_bridge, "compute_rms_envelope", fake_envelope),
        patch.object(jarvis_bridge, "compute_mouth_tone", fake_tone),
        patch.object(jarvis_bridge, "send_audio", lambda *a, **k: 0),
        patch.object(latency, "audio_started", lambda *a, **k: None),
        patch.dict(sys.modules, {"server": fake_server}),
    ]
    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        yield


def test_interrupt_wakes_while_waiting():
    clock = _Clock()
    chan = _Chan(stay_busy=True)
    mx = _Mixer(chan)
    sp = _speaker(mx)
    sp._pending_texts = ["bir iki üç"]
    ev = _WaitEvent(clock, interrupt_on_wait=True)
    log = _log()
    with _patched(mx, clock, log):
        sp._play_wav_bytes(_wav(0.2), ev, "bir iki üç")

    check(ev.wait_calls == [0.025], f"playback waited through stop_event.wait(0.025): {ev.wait_calls}")
    check(clock.sleep_calls == [], f"the blind sleep is gone: {clock.sleep_calls}")
    check(len(mx.sounds) == 1 and chan.played == mx.sounds, "the clip was handed to the channel once")
    check(chan.stopped == 1, f"interrupt still stops the channel: {chan.stopped}")
    check(sp._now_playing == "", "nothing is left marked as playing")
    check(sp._spoken_texts == [], "an interrupted sentence is not counted as spoken")
    check(sp._last_interrupt is not None and sp._last_interrupt["cut_word"] == "bir",
          f"interrupt bookkeeping is preserved: {sp._last_interrupt}")
    check(log["states"] == ["speaking", "idle"], f"state is reset after the interrupt: {log['states']}")
    check(log["amps"][-1] == (0.0,), f"amplitude is reset after the interrupt: {log['amps']}")
    check(log["env_fps"] == [40] and log["tone_fps"] == [40], "envelope and tone still ask for 40 fps")


def test_normal_playback_preserves_amplitude_cadence():
    clock = _Clock()
    chan = _Chan(busy_checks=3)
    mx = _Mixer(chan)
    sp = _speaker(mx)
    sp._pending_texts = ["bir iki"]
    ev = _WaitEvent(clock)
    log = _log()
    with _patched(mx, clock, log):
        sp._play_wav_bytes(_wav(0.2), ev, "bir iki")

    check(chan.busy_queries == 4, f"channel polled until done: {chan.busy_queries}")
    check(ev.wait_calls == [0.025, 0.025, 0.025], f"each loop waits 25 ms on the event: {ev.wait_calls}")
    check(clock.sleep_calls == [], f"the normal path never calls time.sleep: {clock.sleep_calls}")
    check(log["amps"] == [(0.9, "a"), (0.7, "b"), (0.5, "c"), (0.0,)],
          f"amplitude follows the 40 fps envelope at 25 ms steps: {log['amps']}")
    check(log["states"] == ["speaking", "idle"], f"state sequence preserved: {log['states']}")
    check(log["env_fps"] == [40] and log["tone_fps"] == [40], "envelope and tone still ask for 40 fps")
    check(sp._spoken_texts == ["bir iki"] and sp._pending_texts == [], "finished sentence counts as spoken")
    check(sp._now_playing == "" and sp._last_interrupt is None, "normal finish clears playing state without interrupt")
    check(chan.stopped == 0, "a normal finish does not stop the channel")
    check(len(mx.sounds) == 1 and chan.played == mx.sounds, "the clip was handed to the channel once")
    check(mx.sounds[0].volume == 1.0 and chan.volumes == [1.0], "gain/volume path preserved")


def test_optional_event_without_wait_and_none_fallback():
    clock = _Clock()
    chan = _Chan(busy_checks=2)
    mx = _Mixer(chan)
    sp = _speaker(mx)
    log = _log()
    with _patched(mx, clock, log):
        sp._play_wav_bytes(_wav(0.2), _BareEvent(), "merhaba")

    check(clock.sleep_calls == [0.025, 0.025], f"an is_set-only event keeps the sleep fallback: {clock.sleep_calls}")
    check(log["amps"] == [(0.9, "a"), (0.7, "b"), (0.0,)], f"cadence preserved with fallback: {log['amps']}")
    check(sp._spoken_texts == ["merhaba"], "the clip still completes with a minimal event object")

    clock2 = _Clock()
    chan2 = _Chan(busy_checks=1)
    mx2 = _Mixer(chan2)
    sp2 = _speaker(mx2)
    log2 = _log()
    with _patched(mx2, clock2, log2):
        sp2._play_wav_bytes(_wav(0.2), None, "tamam")

    check(clock2.sleep_calls == [0.025], f"None stop_event plays with the sleep fallback: {clock2.sleep_calls}")
    check(log2["amps"] == [(0.9, "a"), (0.0,)], f"None stop_event keeps amplitude cadence: {log2['amps']}")
    check(sp2._spoken_texts == ["tamam"], "None stop_event completes playback")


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
        print(f"SES UYANDIRMA TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"SES UYANDIRMA TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
