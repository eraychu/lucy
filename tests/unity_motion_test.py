"""Exercise the real voice-motion pipe protocol without Unity, audio output or inference."""
import io
import json
import os
import queue
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from body import unity_link as u


def clip(samples=8000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(b"\0\0" * samples)
    return buf.getvalue()


class Pipe:
    def __init__(self):
        self.stdin = self
        self.requests = queue.Queue()
        self.replies = queue.Queue()
        self.stdout = iter(self.replies.get, None)

    def write(self, line):
        self.requests.put(json.loads(line))

    def flush(self):
        pass

    def finish(self, req):
        self.replies.put(json.dumps(dict(req, ok=True, json=f"{req['id']}.vm.json")))


class Motion(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, LUCY_UNITY_BODY="1", LUCY_VOICE_MOTION="1"))
        self.enterContext(patch("tempfile.gettempdir", return_value=self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(patch.object(u, "_ensure"))
        self.start = self.enterContext(patch.object(u, "_vm_start"))
        self.enterContext(patch.object(u, "connected", True))
        self.enterContext(patch.object(u, "_q", queue.Queue(maxsize=64)))
        self.pipe = Pipe()
        self.enterContext(patch.dict(u._vm, p=self.pipe, line=None))
        self.worker = threading.Thread(target=u._vm_worker, args=(self.pipe,), daemon=True)
        self.worker.start()

    def tearDown(self):
        with u._vm_cv:
            u._vm["p"] = None
            u._vm_cv.notify_all()
        self.pipe.replies.put(None)
        self.worker.join(2)
        self.assertFalse(self.worker.is_alive())

    def receive(self):
        return json.loads(u._q.get(timeout=2))["a"]

    def speak(self, emotion="happy"):
        u.say_bytes(clip(), emotion)
        a = self.receive()
        self.assertEqual(a["cmd"], "say")
        return a["wav"]

    def test_warmup_and_reused_wav(self):
        self.speak()
        current = self.speak("sad")
        self.pipe.replies.put('{"ready":true}')
        first = self.pipe.requests.get(timeout=2)
        self.assertEqual((first["wav"], first["styles"][0]), (current, "Sad"))
        for _ in range(6):
            newest = self.speak()
        self.assertEqual(current, newest)
        self.pipe.finish(first)
        last = self.pipe.requests.get(timeout=2)
        self.assertEqual(last["id"], first["id"] + 6)
        self.pipe.finish(first)  # duplicate reply
        self.pipe.finish(last)
        self.assertEqual(self.receive(), {"cmd": "vmotion", "wav": newest, "json": f"{last['id']}.vm.json"})

    def test_interrupt_and_disconnect(self):
        self.pipe.replies.put('{"ready":true}')
        for interrupt in ("idle", "disconnect"):
            self.speak()
            req = self.pipe.requests.get(timeout=2)
            if interrupt == "idle":
                u.mirror({"type": "state", "value": "idle"})
                self.assertEqual(self.receive()["cmd"], "hush")
            else:
                u._disconnected()
                u.connected = True
            self.assertIsNone(u._vm["line"])
            self.pipe.finish(req)
        self.speak()
        self.pipe.finish(self.pipe.requests.get(timeout=2))
        self.assertEqual(self.receive()["cmd"], "vmotion")

    def test_short_and_dropped_clips(self):
        u.say_bytes(clip(799))
        self.assertEqual(self.receive()["cmd"], "say")
        u._q = queue.Queue(maxsize=1)
        u._q.put_nowait("full")
        u.say_bytes(clip())
        self.start.assert_not_called()
        self.assertIsNone(u._vm["line"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
