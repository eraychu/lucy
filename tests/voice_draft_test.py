"""Offline tests for core.turn.voice_draft: SpeechHold and reusable draft checks."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.turn.voice_draft import SpeechHold, may_dispatch, proposal, reusable
from core.understanding.schema import Anlam, Duzeltme, Hedef


def _tool_def(name="web_read"):
    return {"type": "function", "function": {"name": name, "description": "Read a page",
                                             "parameters": {"type": "object", "properties": {}}}}


def _response(arguments='{"url": "https://example.com"}', name="web_read", call_id="call_1",
              finish_reason="tool_calls", content=""):
    call = SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=arguments))
    message = SimpleNamespace(tool_calls=[call], content=content)
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish_reason, message=message)])


def _anlam(**kw):
    base = {"kime": "lucy", "anlam": "test", "guven": 1.0,
            "hedefler": (Hedef(eylem="oku", yetenek="web"),), **kw}
    return Anlam(**base)


def _box(anlam=None, applied=None, hold=None):
    ev = threading.Event()
    ev.set()
    return {"ev": ev, "anlam": anlam or _anlam(),
            "applied": [] if applied is None else applied, "voice_hold": hold or SpeechHold()}


def _plan(**kw):
    return SimpleNamespace(**{"lane": "tool", "continuing": False,
                              "tools": frozenset({"web_read"}), "prefetch": None, **kw})


class SpeechHoldTest(unittest.TestCase):
    def test_revision_during_approval(self):
        hold, cancel = SpeechHold(), threading.Event()
        with proposal(hold, hold.revision, cancel, None):
            self.assertTrue(may_dispatch())
            hold.begin()
            hold.revise()
            hold.release()
            self.assertFalse(may_dispatch())
        with proposal(hold, hold.revision, cancel, None):
            self.assertTrue(may_dispatch())
            cancel.set()
            self.assertFalse(may_dispatch())
        self.assertTrue(may_dispatch())

    def test_pause_survives_acoustic_release(self):
        hold, pause, started = SpeechHold(), threading.Event(), threading.Event()
        result = []
        hold.begin()

        def worker():
            with proposal(hold, 0, None, pause):
                started.set()
                result.append(may_dispatch())

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        self.assertTrue(started.wait(2))
        pause.set()
        hold.release()
        thread.join(0.1)
        self.assertTrue(thread.is_alive())
        pause.clear()
        thread.join(2)
        self.assertEqual(result, [True])

    def test_uncertain_hearing_excludes_drafts(self):
        from core.thin_core import prepare_voice
        box = {}
        prepare_voice(box, "Lucy notu yaz", {"duyma": "düşük güven"})
        self.assertNotIn("voice_hold", box)

    def _worker(self, hold, cancel):
        out, started = [], threading.Event()
        def run():
            started.set()
            out.append(hold.wait(cancel))
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.assertTrue(started.wait(2))
        return thread, out

    def test_changed_and_idempotent_begin(self):
        hold = SpeechHold()
        self.assertFalse(hold.changed)
        hold.begin()
        self.assertTrue(hold.changed)
        hold.begin()
        hold.release()
        self.assertTrue(hold.changed)

    def test_wait_release(self):
        hold = SpeechHold()
        hold.begin()
        thread, out = self._worker(hold, threading.Event())
        thread.join(0.05)
        self.assertTrue(thread.is_alive())
        hold.release()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(out, [True])
        self.assertTrue(hold.wait(threading.Event()))

    def test_wait_cancel(self):
        hold = SpeechHold()
        hold.begin()
        cancel = threading.Event()
        thread, out = self._worker(hold, cancel)
        thread.join(0.05)
        self.assertTrue(thread.is_alive())
        cancel.set()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(out, [False])
        self.assertFalse(hold.wait(cancel))


class ReusableTest(unittest.TestCase):
    def test_eligible(self):
        self.assertTrue(reusable(_response(), _box(), _plan(), [_tool_def()]))

    def test_rejects_non_reusable(self):
        definitions = [_tool_def()]
        begun = SpeechHold()
        begun.begin()
        cases = [
            ("corrected", _response(), _box(_anlam(duzeltmeler=(Duzeltme("a", "b"),))), _plan(), definitions),
            ("not_for_her", _response(), _box(_anlam(kime="baska")), _plan(), definitions),
            ("netlestir", _response(), _box(_anlam(netlestir="hangi?")), _plan(), definitions),
            ("applied", _response(), _box(applied=["oku"]), _plan(), definitions),
            ("changed", _response(), _box(hold=begun), _plan(), definitions),
            ("malformed_json", _response(arguments='{"url":'), _box(), _plan(), definitions),
            ("wrong_name", _response(name="web_search"), _box(), _plan(), definitions),
            ("no_id", _response(call_id=""), _box(), _plan(), definitions),
            ("non_tool", _response(), _box(), _plan(lane="chat"), definitions),
            ("truncated", _response(finish_reason="length"), _box(), _plan(), definitions),
            ("continuing", _response(), _box(), _plan(continuing=True), definitions),
            ("prefetch", _response(), _box(), _plan(prefetch=object()), definitions),
            ("absent_definition", _response(), _box(), _plan(), [_tool_def("web_search")]),
        ]
        for label, response, box, plan, defs in cases:
            with self.subTest(label=label):
                self.assertFalse(reusable(response, box, plan, defs))


if __name__ == "__main__":
    unittest.main()
