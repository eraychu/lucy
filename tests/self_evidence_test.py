"""Source and time boundaries of self-knowledge, prior dialogue and inline reads."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
_TMP = tempfile.TemporaryDirectory()
ROOT = Path(_TMP.name)
os.environ.update(JARVIS_DATA_ROOT=str(ROOT), JARVIS_DB_PATH=str(ROOT / "test.db"),
                  JARVIS_WILL_FILE=str(ROOT / "will.json"), PYTHON_DOTENV_DISABLED="1",
                  JARVIS_LOCAL_DIALOGUE="0")

from core.mind import private_voice, self_loop, will  # noqa: E402
from core.turn import lean_context, pull, trail  # noqa: E402
from memory import database  # noqa: E402


class SelfEvidenceTest(unittest.TestCase):
    def setUp(self):
        database.initialize()
        database.clear_history()
        will.reset_for_tests(path=str(ROOT / "will.json"))
        private_voice.reset_for_tests()
        self.enterContext(patch.dict(self_loop._S, sonuclar=[]))

    def test_created_and_refreshed_wishes_have_distinct_date_labels(self):
        self.assertEqual(lean_context.inner_state(), [])
        item = will.desire("Heykel yapmak", .9)
        self.assertIn("ilk kayıt", str(lean_context.inner_state()))
        item.pop("ilk_kayit")
        will.STORE.write_text(json.dumps({"istekler": [item]}), encoding="utf-8")
        will.reset_for_tests(keep_file=True)
        self.assertIn("son güncelleme", str(lean_context.inner_state()))
        self.assertNotIn("ilk kayıt", str(lean_context.inner_state()))

    def test_started_is_not_a_completed_change(self):
        result = dict(t=time.time(), tur="giy", durum="basladi", ozet="Yağmurluk")
        self_loop._S["sonuclar"].append(result)
        self.assertIn("başladın", str(lean_context.inner_state()))
        self.assertNotIn("değiştirdin", self_loop.prompt_line())
        self.assertFalse(self_loop.prompt_line(result["t"] - 10))
        result["durum"] = "yapildi"
        self.assertIn("değiştirdin", self_loop.prompt_line())

    def test_recent_effects_survive_many_read_receipts(self):
        calls = [(f"local_task_{n}", {}, "done") for n in range(15)]
        with patch.object(trail, "_evidence_allowed", return_value=True), patch.object(trail, "_evidence", return_value="x" * 90):
            note = trail.record(None, calls, lookups=[("memory_lookup", "ok")] * 20)
        self.assertLessEqual(len(note), trail.MAX_CHARS)
        self.assertIn("local_task_14", note)

    def test_thought_expires_and_is_not_a_wish(self):
        idea = private_voice.note_thought("Yelken rengi ne güzel.")
        line = str(lean_context.inner_state())
        self.assertIn("Söylemediğin", line)
        self.assertIn("Yelken rengi", line)
        self.assertFalse(will.view())
        private_voice.mark_spoken(idea["id"])
        self.assertEqual(lean_context.inner_state(), [])
        private_voice.note_thought("Eski fikir", now=time.time() - 1e7)
        self.assertEqual(lean_context.inner_state(), [])

    def test_pull_receipt_keeps_status_and_never_the_payload(self):
        for result, label in (("SONUÇ YOK: özel", "sonuç yok"), ("özel", "yanıt döndü"), ("HATA: özel", "error")):
            view = SimpleNamespace(lookups=[])
            fake = SimpleNamespace(_execute_tool=lambda *a, **k: result)
            call = dict(name="memory_lookup", arguments='{"sorgu":"gizli"}')
            self.assertEqual(pull._run_one(fake, call, "soru", view), result)
            mid = database.save_message("assistant", "Yanıt")
            note = trail.record(mid, [], lookups=view.lookups)
            self.assertIn("memory_lookup: " + label, note)
            self.assertNotIn("özel", note)
            self.assertNotIn("gizli", note)
            self.assertNotEqual(note, trail.NO_ACTION)
        view = SimpleNamespace(lookups=[])
        pull._run_one(fake, dict(name="defter", arguments='{"eylem":"yaz"}'), "soru", view)
        self.assertFalse(view.lookups)


if __name__ == "__main__":
    unittest.main()
