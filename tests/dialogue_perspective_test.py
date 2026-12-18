"""Offline checks for source attribution, conversation lookup and continuity after restart."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run():
    from core import llm_gateway
    from core.turn import lean_context
    from core.understanding import overheard
    from memory import database, local_dialogue, sessions
    from tools import memory_hands

    assert "yazılı" in lean_context.channel_fact(False)
    assert "dökümü" in lean_context.channel_fact(True)
    options = {"_session_digest": True}
    assert llm_gateway._prepare("deploy", "summarize", options)["reasoning_effort"] == "none"
    assert llm_gateway._prepare("deploy", "summarize", {})["reasoning_effort"] == "max"
    assert llm_gateway._prepare("deploy", "chat", options)["reasoning_effort"] == "high"
    for provider in ("anthropic", "gemini", "deploy"):
        assert "_session_digest" not in llm_gateway._prepare(provider, "summarize", options)
    database.initialize()
    user = "Sence hangi son?"
    view = "Sessiz olan. Bence saatin durması yeter."
    trace = "İZ|Sence hangi son?|Bence saatin durması yeter."
    rows = [{"role": "user", "content": user, "id": 1}, {"role": "assistant", "content": view, "id": 2}]
    for bad in (trace.replace("yeter", "yetmez"), trace.replace("Sence hangi son?", "hangi son?"),
                "İZ|Sessiz olan.|Sence hangi son?", "İZ|Sence hangi son?|Bence saatin durması"):
        assert sessions._ground_trace(bad + "\n- Özet", rows) == "- Özet"
    assert not sessions._ground_trace(trace, [rows[0], dict(rows[1], id=3)])
    assert not sessions._ground_trace(trace, [dict(rows[0], content=overheard.unsure_row(user)), rows[1]])
    assert sessions._ground_trace("- Önceki biçim", []) == "- Önceki biçim"
    database.save_message("user", "Bugün hava sakin.")
    database.save_message("assistant", "Evet, öyle.")
    database.save_message("user", user)
    database.save_message("assistant", view)
    database.save_message("user", "Bunu sonra seçelim.")
    end = database.save_message("assistant", "Peki.")
    from unittest.mock import MagicMock
    client = MagicMock()
    client.chat.completions.create.return_value.choices[0].finish_reason = "length"
    assert sessions.summarize_pending(client, None, end) is None
    assert not sessions.get_recent_summaries()
    summary = sessions.summarize_pending(None, None, end, complete=lambda *_: trace + "\n- Henüz karar yok.")
    assert "Henüz karar yok" in summary
    pointer = sessions.format_session_pointer()
    assert "Eray «Sence hangi son?»" in pointer and "Lucy «Bence saatin durması yeter.»" in pointer
    # The lean social block's last-conversation slot keeps the dated digest (not only its first 180 chars), without a
    # duplicate pointer; stance/reason distinct from Eray, temporary scope, feelings, changed choices and uncertainty stay.
    from types import SimpleNamespace
    rich = (
        "- Eray taşınmaya karar verdi; Lucy «İskenderun'da kalmak istemiyorum» dedi, gerekçesi iş imkânlarının İstanbul'da olması.\n"
        "- Geçici olarak yalnız bu akşam için sessiz kalacak.\n"
        "- Eray bu akşam tedirgin hissetti; bu geçici bir ruh hâli, kalıcı özellik değil.\n"
        "- Önce kararı ertelemek istedi, sonra yarın konuşmaya karar verdi.\n"
        "- Toplantının saati henüz belirsiz."
    )
    sessions.initialize_sessions()
    with database.connect() as db:
        db.execute("INSERT INTO session_summaries (from_msg_id, to_msg_id, summary) VALUES (?, ?, ?)",
                   (end + 1, end + 100, rich))
    database.save_message("user", "Yarın yine konuşuruz.")
    database.save_message("assistant", "Tamam.")
    digest = sessions.format_session_context(1, max_chars=sessions.SESSION_DIGEST_MAX)
    for needle in ("[ÖNCEKİ KONUŞMALARIN ÖZETİ — tarihli hatıra", "konuşma:", "Lucy «İskenderun'da kalmak istemiyorum»",
                   "Eray taşınmaya karar verdi", "gerekçesi", "yalnız bu akşam için", "geçici bir ruh hâli",
                   "Önce kararı ertelemek istedi, sonra yarın konuşmaya karar verdi", "henüz belirsiz"):
        assert needle in digest, needle
    assert len(digest) <= sessions.SESSION_DIGEST_MAX
    with patch("core.memory_gist.snippet", return_value=""):
        last = lean_context._last_conversation(SimpleNamespace(_session_min_id=None))
    assert len(last) == 1 and last[0] == digest
    assert "Son konuşmanız:" not in last[0]
    bounded = sessions.format_session_context(1, max_chars=220)
    assert len(bounded) <= 220 and "[ÖNCEKİ KONUŞMALARIN ÖZETİ — tarihli hatıra" in bounded and "konuşma:" in bounded
    database.save_message("user", overheard.unsure_row("Şüpheli kayıt"))
    database.save_message("assistant", "[claudetest] deneme")

    def search(query, candidates):
        assert query == "Diyalogsuz final"
        assert all("Şüpheli" not in text and "deneme" not in text for _, text in candidates)
        return {4: 0.65} if any(rid == 4 for rid, _ in candidates) else {}

    with patch.object(local_dialogue, "nearest", search):
        found = memory_hands.memory_lookup("Diyalogsuz final", "konusmalar")
        assert view in found and "Bunu sonra seçelim." in found and "kesin değil" in found
        assert "Şüpheli" not in found and "deneme" not in found
        assert found.index(user) < found.index(view) < found.index("Bunu sonra seçelim.")
    with patch.dict(os.environ, JARVIS_LOCAL_DIALOGUE="0"):
        assert not local_dialogue.nearest("test", [(1, "test")])
        assert view in memory_hands.memory_lookup("saatin", "konusmalar")
    with patch.object(local_dialogue, "nearest", search):
        with database.connect() as db:
            db.execute("DELETE FROM messages WHERE id = 4")
        assert view not in memory_hands.memory_lookup("Diyalogsuz final", "konusmalar")
    print("Dialogue perspective OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        os.environ.update(JARVIS_DATA_ROOT=root, JARVIS_DB_PATH=root + "/test.db")
        run()
