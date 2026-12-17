"""Offline dialogue continuity across history rollover, revisions and session boundaries."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run():
    from core.brain import Jarvis
    from core.understanding import context, overheard
    from memory import database, dialogue
    from tools import memory_hands
    from tools.dialogue_probe import PAIRS, QUESTIONS

    database.initialize()
    database.save_message("user", "Teleskop için önceki oturum")
    brain = Jarvis.__new__(Jarvis)
    brain._session_min_id = database.get_latest_message_id()
    context.bind(brain)
    for user, reply in PAIRS:
        database.save_message("user", user)
        database.save_message("assistant", reply)
    for query, key in zip(QUESTIONS, ("petrol yeşili", "çarşamba", "elektrik", "karar vermeyelim")):
        assert key not in str(brain._history_window())
        hist = brain._chat_history(query)
        assert key in str(hist) and "önceki oturum" not in str(hist)
        assert key in str(context._older(query, context._recent()))
        assert hist[-40:] == brain._history_window()
    assert brain._chat_history("Selam") == brain._history_window()
    assert not dialogue.earlier("Teleskop", None, 80)
    assert not dialogue.earlier("Teleskop", 1, 20, ["Teleskop buradaydı"])
    assert "son tercih" in context._conversation([("user", "ilk " + "a" * 400 + " son tercih")])[0]["soz"]
    database.save_message("user", "Mandolin için kırmızı olsun.")
    database.save_message("assistant", "Olur.")
    database.save_message("user", "Vazgeçtim, turuncu.")
    database.save_message("user", overheard.unsure_row("Mandolin gizli"))
    result = memory_hands.memory_lookup("Mandolin", "konusmalar")
    assert "turuncu" in result and "gizli" not in result
    assert "gizli" not in str(dialogue.earlier("Mandolin", 1, database.get_latest_message_id()))
    with database.connect() as db:
        db.execute("UPDATE messages SET created_at = '2021-01-01' WHERE content LIKE 'Mandolin%'")
    assert "turuncu" not in memory_hands.memory_lookup("Mandolin", "konusmalar")
    print("Dialogue continuity OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        os.environ.update(JARVIS_DATA_ROOT=root, JARVIS_DB_PATH=root + "/test.db")
        run()
