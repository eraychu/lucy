"""Deaf after sleep / device change (voice/listener.py, slice 6h): the listener used to check only `_stream.active`, so when
frames stopped arriving (Windows sleep/resume, headset unplugged, default device changed) she stayed deaf for the week.

Pins: a callback timestamp proves the device delivers; with the switch ON and no frame for DEAF_SEC the stream is closed
(bounded: a dead device's close may block), PortAudio's device list is re-read and the CURRENT default input is opened, logged
once; attempts back off (no tight loop) and an open that fails (no device at all) is a counted attempt, never a crash; only
after several failed attempts do the pages / her own fact say so (`mic_switch.device_state`, `/api/lucy/mic` `cihaz`), and a
frame arriving again clears it; with the switch OFF the device stays released and nothing reopens it (slice 5b). No real
microphone: a fake sounddevice."""
import os
import queue
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_deaf_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_MIC_SWITCH_FILE"] = str(TMP / "mic_switch.json")

import config.settings  # noqa: E402,F401 — loads .env; keys are removed right after

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

import numpy as np  # noqa: E402

import jarvis_bridge  # noqa: E402

jarvis_bridge.set_state = lambda *a, **k: None

from core import listening, mic_switch  # noqa: E402
from voice import listener as L  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Stream:
    def __init__(self, hang_close=False):
        self.active = True
        self.closed = False
        self.aborted = False
        self.hang_close = hang_close
        self.gate = threading.Event()

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def abort(self):
        self.aborted = True

    def close(self):
        if self.hang_close:
            self.gate.wait(30)
        self.closed = True


class _FakeSD:
    """Stands in for `sounddevice`: counts device-list refreshes, can refuse to open (no input device)."""

    def __init__(self):
        self.opened = []
        self.terminated = 0
        self.initialized = 0
        self.fail = None
        self.callbacks = []

    def InputStream(self, **kw):
        if self.fail is not None:
            raise self.fail
        st = _Stream()
        self.opened.append(st)
        self.callbacks.append(kw["callback"])
        return st

    def _terminate(self):
        self.terminated += 1

    def _initialize(self):
        self.initialized += 1


def _listener():
    li = L.JarvisListener.__new__(L.JarvisListener)
    li.ambient_rms = 0.003
    li.speech_threshold = 0.0065
    li._stop_event = threading.Event()
    li._frame_q = queue.Queue(maxsize=250)
    li._stream = None
    li._stream_lock = threading.Lock()
    li._user_speaking = False
    li.last_confidence = None
    li.last_hearing_hint = None
    return li


def _setup():
    mic_switch.reset_for_tests()
    listening.reset_for_tests()
    sd = _FakeSD()
    return sd


def test_frames_flowing_means_no_reopen():
    sd = _setup()
    with patch.object(L, "sd", sd):
        li = _listener()
        li._ensure_stream()
        check(len(sd.opened) == 1 and li._last_frame_at is not None, "opened once, grace timestamp set")
        sd.callbacks[0](np.zeros((L.FRAME_SAMPLES, 1), dtype=np.float32), L.FRAME_SAMPLES, None, None)
        check(not li._frame_q.empty(), "the callback still feeds the queue")
        li._last_frame_at = time.monotonic() - (L.DEAF_SEC - 3)
        li._check_deaf()
        check(len(sd.opened) == 1 and sd.terminated == 0, "frames arrived recently: nothing is reopened")
        check(li._last_frame_at is not None, "(callback stamped)")


def test_no_frames_reopens_on_the_current_default_device_once_and_backs_off():
    sd = _setup()
    logs = []
    with patch.object(L, "sd", sd), patch.object(L, "_dev_log", lambda lvl, msg: logs.append((lvl, msg))):
        li = _listener()
        li._ensure_stream()
        first = sd.opened[0]
        li._frame_q.put_nowait(np.zeros(L.FRAME_SAMPLES, dtype=np.float32))
        li._last_frame_at = time.monotonic() - (L.DEAF_SEC + 2)   # no frame for longer than DEAF_SEC (sleep/resume)
        li._check_deaf()
        check(first.closed and first.aborted, "the dead stream was closed")
        check(sd.terminated == 1 and sd.initialized == 1, "PortAudio's device list was re-read (so the NEW default is used)")
        check(len(sd.opened) == 2 and li._stream is sd.opened[1], "a new stream was opened on the default input")
        check(li._frame_q.empty(), "frames of the dead stream are dropped")
        check(len([m for m in logs if m[0] == "warning"]) == 1, f"logged once: {logs}")
        before = len(sd.opened)
        li._last_frame_at = time.monotonic() - (L.DEAF_SEC + 2)
        li._check_deaf()
        check(len(sd.opened) == before, "the next attempt waits (back-off): no tight reopen loop")
        li._deaf_next_at = 0.0
        li._last_frame_at = time.monotonic() - (L.DEAF_SEC + 2)
        li._check_deaf()
        li._deaf_next_at = 0.0
        li._last_frame_at = time.monotonic() - (L.DEAF_SEC + 2)
        li._check_deaf()
        check(len([m for m in logs if m[0] == "warning"]) == 1, "still only one log line for the whole episode")
        check(li._deaf_attempts >= 3, f"attempts counted: {li._deaf_attempts}")
        check(li._deaf_next_at - time.monotonic() > L.DEAF_SEC, "and the pause grows")
        # frames arrive again: the episode ends, logged once
        li._frame_q.put_nowait(np.zeros(L.FRAME_SAMPLES, dtype=np.float32))
        li._note_heard()
        check(not li._deaf_active and li._deaf_attempts == 0 and logs[-1][0] == "info", "a frame ends the episode")


def test_switch_off_means_nothing_reopens():
    sd = _setup()
    with patch.object(L, "sd", sd):
        li = _listener()
        li._ensure_stream()
        li._last_frame_at = time.monotonic() - 600
        mic_switch.set_off(True, "sayfa")
        li._release_stream()
        n = len(sd.opened)
        li._check_deaf()
        li._ensure_stream()
        check(len(sd.opened) == n and li._stream is None and sd.terminated == 0,
              "switch OFF: the device stays released, nothing reopens it, PortAudio is left alone")
        check(not mic_switch.device_state()["sorun"], "and no device trouble is claimed while he chose silence")
        mic_switch.set_off(False, "sayfa")
        li._stop_event.set()
        li._last_frame_at = time.monotonic() - 600
        li._check_deaf()
        check(len(sd.opened) == n, "a stopped listener reopens nothing either")


def test_no_input_device_is_an_attempt_not_a_crash_and_the_pages_learn_it():
    sd = _setup()
    sd.fail = OSError("Error querying device -1")
    seen = []
    mic_switch.on_change(seen.append)
    logs = []
    with patch.object(L, "sd", sd), patch.object(L, "_dev_log", lambda lvl, msg: logs.append((lvl, msg))):
        li = _listener()
        li._ensure_stream()   # used to raise out of listen_once into the brain thread
        check(li._stream is None and li._deaf_active and li._deaf_attempts == 1, "an open that fails is a counted attempt")
        check(not mic_switch.device_state()["sorun"], "one failure is not yet told to the pages (it may fix itself)")
        for _ in range(L.DEAF_REPORT_AFTER):
            li._deaf_next_at = 0.0
            li._last_frame_at = time.monotonic() - (L.DEAF_SEC + 1)
            li._check_deaf()
        dv = mic_switch.device_state()
        check(dv["sorun"] and dv["deneme"] >= L.DEAF_REPORT_AFTER and dv["since"] > 0, f"it keeps failing: the fact is set: {dv}")
        check(seen and seen[-1].get("cihaz", {}).get("sorun") is True, "the pages are pushed the change (websocket)")
        check(len([m for m in logs if m[0] == "warning"]) == 1, f"one log line for the whole outage: {logs}")
        line = mic_switch.fact_line()
        check("Mikrofon cihazı" in line and "Eray kapatmadı" in line and "yazarsa okursun" in line, f"she knows it: {line}")
        check("Mikrofon cihazı" in listening.fact_line(), "in her listening fact too")
        n_pending = li._deaf_next_at
        li._ensure_stream()
        check(li._stream is None and li._deaf_next_at == n_pending, "listen_once's own _ensure_stream does not retry inside the pause")
        # the headset comes back: the next attempt works and frames flow
        sd.fail = None
        li._deaf_next_at = 0.0
        li._last_frame_at = time.monotonic() - (L.DEAF_SEC + 1)
        li._check_deaf()
        check(li._stream is not None, "reopened once the device exists again")
        li._note_heard()
        check(not mic_switch.device_state()["sorun"] and mic_switch.fact_line() == "", "healed: the fact is gone")
        check(seen[-1].get("cihaz", {}).get("sorun") is False, "and the pages are told it healed")
    # a deliberate switch ends any trouble record
    mic_switch.device_report(False, "x", 5)
    check(mic_switch.device_state()["sorun"], "(trouble recorded)")
    mic_switch.set_off(True, "sayfa")
    check(not mic_switch.device_state()["sorun"], "switching the mic off by choice clears the device trouble")
    mic_switch.reset_for_tests()


def test_a_dead_device_whose_close_blocks_does_not_block_the_loop():
    sd = _setup()
    with patch.object(L, "sd", sd), patch.object(L, "CLOSE_WAIT_SEC", 0.3):
        li = _listener()
        li._ensure_stream()
        li._stream.hang_close = True
        stuck = li._stream
        t0 = time.monotonic()
        li._last_frame_at = time.monotonic() - 60
        li._check_deaf()
        check(time.monotonic() - t0 < 3.0, "a close that never returns is abandoned after the bounded wait")
        check(sd.terminated == 0, "and PortAudio is NOT torn down under a stream still being closed")
        check(len(sd.opened) == 2 and li._stream is sd.opened[1], "but a fresh stream is opened")
        stuck.gate.set()


def test_capture_loop_checks_when_the_queue_is_empty():
    """The real `_capture_segment`: an empty queue (no frames) triggers the deaf check; frames flowing do not."""
    sd = _setup()
    with patch.object(L, "sd", sd):
        li = _listener()
        li._ensure_stream()
        li._last_frame_at = time.monotonic() - (L.DEAF_SEC + 5)
        r = li._capture_segment(timeout=0.5, drain_before=False)
        check(r is None, "nothing heard")
        check(len(sd.opened) == 2 and sd.terminated == 1, "the capture loop itself noticed the silence and reopened")
    src = (ROOT / "voice" / "listener.py").read_text(encoding="utf-8")
    check("self._check_deaf()" in src and "self._note_heard()" in src, "wired in the capture loop")


def test_the_voice_loop_stamps_a_heartbeat():
    from core import liveness
    liveness.reset_for_tests()
    sd = _setup()
    with patch.object(L, "sd", sd):
        li = _listener()
        li._ensure_stream()
        li._last_frame_at = time.monotonic()
        li._capture_segment(timeout=0.3, drain_before=False)
        check("voice" in liveness.status()["loops"], "the capture loop stamps `voice`")
        liveness.reset_for_tests()
        mic_switch.set_off(True, "sayfa")
        li.listen_once(timeout=0.2)
        check("voice" in liveness.status()["loops"], "so does the mic-off wait (a deaf-by-choice loop is alive)")
        mic_switch.set_off(False, "sayfa")
        li.stop()
        check("voice" not in liveness.status()["loops"], "a deliberate stop retires it (not a hang)")
    liveness.reset_for_tests()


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
        print(f"MIKROFON SAGIRLIK TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"MIKROFON SAGIRLIK TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
