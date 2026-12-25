"""Independent checks for dated wishes, conversation excerpts and session summaries."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
_TMP = tempfile.TemporaryDirectory()
ROOT = Path(_TMP.name)
os.environ.update(JARVIS_DATA_ROOT=str(ROOT), JARVIS_DB_PATH=str(ROOT / "test.db"),
                  JARVIS_WILL_FILE=str(ROOT / "will.json"), PYTHON_DOTENV_DISABLED="1",
                  JARVIS_LOCAL_DIALOGUE="0")

from core.mind import will  # noqa: E402
from memory import database, dialogue, recall, sessions  # noqa: E402
from tools import memory_hands  # noqa: E402


class RecallSourcesTest(unittest.TestCase):
    def setUp(self):
        database.initialize()
        database.clear_history()
        will.reset_for_tests(path=str(ROOT / "will.json"))
        self.day = time.strftime("%Y-%m-%d")

    def test_refresh_after_restart_does_not_move_first_record(self):
        t = time.time() - 86400
        old = time.strftime("%Y-%m-%d", time.localtime(t))
        first = will.desire("İskeledeki ışıkları çizmeyi denemek", .9, now=t)
        will.reset_for_tests(keep_file=True)
        again = will.desire(first["metin"], .8)
        self.assertEqual(first["id"], again["id"])
        self.assertEqual(again["ilk_kayit"], t)
        before = will.STORE.read_bytes()
        with (patch.object(recall, "_read_hayat", return_value=[]),
              patch.object(recall, "_read_diary", return_value=[]),
              patch.object(recall, "_read_missions", return_value=[])):
            found = memory_hands.recall_period(old, turler=["kendi_hayati"])
            other = memory_hands.recall_period(self.day, turler=["kendi_hayati"])
        self.assertIn("istek kaydı", found)
        self.assertIn(first["metin"], found)
        self.assertNotIn(first["metin"], other)
        self.assertEqual(before, will.STORE.read_bytes())

    def test_legacy_record_has_no_invented_birth(self):
        item = will.desire("Heykel yapmak", .9)
        item.pop("ilk_kayit")
        will.STORE.write_text(json.dumps({"istekler": [item]}), encoding="utf-8")
        will.reset_for_tests(keep_file=True)
        self.assertFalse(will.wish_events())

    def test_older_screen_tags_and_internal_reports_are_not_dialogue(self):
        question = "Kelebeklerin renklerini gördün mü?"
        speech = "Kelebeklerin kanatları mavi."
        rows = [("user", question), ("assistant", "[Arka Plan Özeti] Kelebeklerin gizli raporu"),
                ("assistant", "[anim: eğil] " + speech), ("user", "[anim: eğil] ne demek?")]
        selected = dialogue.select(rows, dialogue._terms("kelebeklerin"))
        self.assertEqual([r["content"] for r in selected], [question, speech, rows[-1][1]])
        for role, text in rows:
            database.save_message(role, text)
        with patch.object(sessions, "MIN_MESSAGES", 2), patch.object(sessions, "_away_blocked", return_value=False):
            captured = []
            sessions.summarize_pending(None, None, database.get_latest_message_id(),
                                       complete=lambda *a: captured.append(a[-1]) or "Özet.")
        self.assertTrue(captured)
        for text in (captured[0], memory_hands.memory_lookup("kelebeklerin", "konusmalar"),
                     memory_hands.recall_period(self.day, turler=["konusma"])):
            self.assertIn(speech, text)
            self.assertNotIn("gizli raporu", text)
            self.assertNotIn("[anim: eğil] " + speech, text)
            self.assertIn(rows[-1][1], text)

    def test_closed_wish_is_distinct_from_completed_action(self):
        now = time.time()
        then = now - 365 * 86400
        wish = will.desire("Eski bir resmi çizmek", .9, now=then)
        will.decay(now=now)
        self.assertEqual(will.wish_events(), [
            (then, "istek kaydı", wish["metin"]),
            (now, "istek kapandı (söndü)", wish["metin"]),
        ])

    def test_unreadable_store_does_not_claim_complete_coverage(self):
        with (patch.object(will, "wish_events", side_effect=OSError("örnek")),
              patch.object(recall, "_read_hayat", return_value=[]),
              patch.object(recall, "_read_diary", return_value=[]),
              patch.object(recall, "_read_missions", return_value=[])):
            found = memory_hands.recall_period(self.day, turler=["kendi_hayati"])
        self.assertIn("saklanan tarihli istekler okunamadı", found)


if __name__ == "__main__":
    unittest.main()
