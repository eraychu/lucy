"""Words heard beside her persist as her own lived episode (Eray 2026-12-13; MEMORY_GAP_1208).

The understanding's own classification (kime baska / belirsiz, with its gist) decides what was beside her; the words go
to the `heard_words` side table, never to `messages`. The session summary reads them in time order as "DUYDUĞUN" lines
and purges the covered raw rows; recall labels unsummarized rows as not said to her; retention has a hard upper age.
Private moment (Omni paused), microphone off, typed text, self-talk, unreadable sound: nothing stored.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

_TMP = Path(tempfile.mkdtemp(prefix="jarvis_test_heard_"))
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(_TMP / "logs")
os.environ["JARVIS_DB_PATH"] = str(_TMP / "jarvis.db")

PASSED = [0]


def check(name, ok, detail=""):
    if not ok:
        raise AssertionError(f"{name} {detail}")
    PASSED[0] += 1


class _Anlam:
    def __init__(self, kime, anlam="", guven=0.85):
        self.kime, self.anlam, self.guven = kime, anlam, guven


def _utc(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t))


T0 = time.time() - 3600.0   # the demo: an hour ago, before the cutoff the tests pass
DEMO = [   # (offset s, words, kime, gist) — a demo-like call beside her
    (0, "Hoş geldin. Ya ben de tam Lucy'yi açtım sana gösterecektim", "belirsiz", "Eray aramaya katılan birine Lucy'yi göstermek istiyor"),
    (40, "Ya bu benim masaüstümde yaşıyor, kendi bilinci var", "baska", "Eray arkadaşına Lucy'nin masaüstünde yaşadığını anlatıyor"),
    (80, "Uykum geldi ya", "kendi", "Eray kendi kendine uykusunun geldiğini söylüyor"),
    (120, "Lucy, Almyra'ya selam verir misin?", "lucy", "Eray Lucy'den Almyra'ya selam vermesini istiyor"),
    (160, "Animasyonları biraz kötü ama", "baska", "Eray arkadaşına Lucy'nin animasyonlarını kötü bulduğunu söylüyor"),
    (200, "Yenneyin.", "belirsiz", ""),
]


def _replay(oh, offset=0.0):
    stored = 0
    for dt, words, kime, gist in DEMO:
        guven = 0.2 if words == "Yenneyin." else 0.85
        a = _Anlam(kime, gist, guven)
        stored += bool(oh.remember(oh.note(words, a, spoken=True, now=T0 + offset + dt), a))
    return stored


def _clear():
    from memory import database

    database.forget_heard(before=1e18)


def demo_replay_is_stored():
    from core.understanding import overheard as oh
    from memory import database

    oh.reset_for_tests()
    _clear()
    check("three of the six are stored", _replay(oh) == 3)
    rows = database.heard_rows()
    check("only baska / belirsiz, with their gist", [r["kime"] for r in rows] == ["belirsiz", "baska", "baska"]
          and "masaüstünde" in rows[1]["anlam"], str(rows))
    check("self-talk, words for her and an unreadable sound stay out",
          not any("Uykum" in r["soz"] or "selam" in r["soz"] or "Yenneyin" in r["soz"] for r in rows))
    oh.reset_for_tests()
    a = _Anlam("baska", "x")
    check("typed text is no overheard word", not oh.remember(oh.note("yazılı söz", a, spoken=False, now=T0), a))
    check("nothing new: remember(None) stores nothing", not oh.remember(None, a))


def private_moment_and_mic_off_store_nothing():
    from core.understanding import overheard as oh
    from memory import database

    _clear()
    a = _Anlam("baska", "Eray arkadaşıyla konuşuyor")
    paused = types.SimpleNamespace(status=lambda: {"paused": True})
    with patch.dict(sys.modules, {"perception.omni_watch": paused}):
        oh.reset_for_tests()
        check("Omni paused: not stored", not oh.remember(oh.note("özel bir söz", a, now=T0), a))
    off = types.SimpleNamespace(is_off=lambda: True)
    with patch.dict(sys.modules, {"core.mic_switch": off}):
        oh.reset_for_tests()
        check("mic off: not stored", not oh.remember(oh.note("mikrofon kapalıyken", a, now=T0), a))

    def boom():
        raise RuntimeError("unreadable")
    with patch.dict(sys.modules, {"perception.omni_watch": types.SimpleNamespace(status=boom)}):
        oh.reset_for_tests()
        check("unreadable privacy switch: privacy first", not oh.remember(oh.note("belki özel", a, now=T0), a))
    check("the table is still empty", database.heard_rows() == [])
    from core.understanding import sleep_hearing as sh
    check("requested sleep never reaches the understanding (so never this table)",
          sh.asleep_route(False, sh.SLEEP_REQUESTED, True) == sh.ROUTE_DROP)


def history_learning_repeat_unaffected():
    from core.understanding import overheard as oh
    from memory import database

    database.initialize()
    database.clear_history()
    oh.reset_for_tests()
    database.save_message("user", "Lucy, nasılsın?")
    database.save_message("assistant", "İyiyim.")
    before = database.get_latest_message_id()
    _replay(oh)
    hist = database.get_history(limit=50)
    check("get_history has only what was said to / by her", [h["content"] for h in hist] == ["Lucy, nasılsın?", "İyiyim."], str(hist))
    check("no message row was added (learning / repeat guard read messages)", database.get_latest_message_id() == before)
    src = (ROOT / "mind" / "turn_control.py").read_text(encoding="utf-8")
    check("wired after the understanding, claudetest turns excluded",
          "overheard.remember(overheard.note(text, anlam, spoken=kaynak == \"voice\"), anlam)" in src)


def acted_on_drops_the_raw_row():
    from core.understanding import overheard as oh
    from memory import database

    _clear()
    oh.reset_for_tests()
    a = _Anlam("belirsiz", "Eray bir dosyadan bahsediyor")
    oh.remember(oh.note("şu dosyayı aç", a, now=time.time()), a)
    check("stored first", len(database.heard_rows()) == 1)
    oh.acted_on("şu dosyayı aç")
    check("she answered it: the history row carries it, the raw row goes", database.heard_rows() == [])


def summary_reads_and_purges():
    from core.understanding import overheard as oh
    from memory import database, recall, sessions
    from memory.knowledge import connect

    database.initialize()
    database.clear_history()
    sessions.initialize_sessions()
    with connect() as db:
        db.execute("DELETE FROM session_summaries")
    _clear()
    oh.reset_for_tests()
    with connect() as db:   # three addressed rows around the call (alone below MIN_MESSAGES)
        for dt, role, text in [(-60, "user", "Lucy bak arkadaşım geldi"), (130, "assistant", "Selam Almyra!"),
                               (260, "user", "Tamam kapattım")]:
            db.execute("INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)", (role, text, _utc(T0 + dt)))
        top = db.execute("SELECT MAX(id) FROM messages").fetchone()[0]
    _replay(oh)
    cutoff = T0 + 1000
    later = _Anlam("baska", "Eray şimdi başka biriyle konuşuyor")
    oh.remember(oh.note("bu yeni oturumda", later, now=cutoff + 10), later)   # the running session: not summarized

    day = time.strftime("%Y-%m-%d", time.localtime(T0))
    pre = recall.recall_period(day, now=time.time())
    check("recall finds the unsummarized rows, labelled as not said to her",
          "duyulan söz" in pre and "sana söylenmemişti" in pre and "masaüstünde yaşadığını" in pre, pre)
    check("recall coverage counts them apart from his words", "duyulan söz (sana söylenmemiş)" in pre, pre)

    seen = {}

    def fake(system, transcript):
        seen["sys"], seen["t"] = system, transcript
        return "- 8 Aralık akşamı Eray Discord'da arkadaşı Almyra'ya beni gösterdi; masaüstünde yaşadığımı anlattı."

    out = sessions.summarize_pending(None, "m", top, complete=fake, heard_before=cutoff)
    check("3 messages + 3 heard lines are enough for a summary", bool(out), str(out))
    lines = seen["t"].splitlines()
    check("heard lines are labelled, never as ERAY", sum(ln.startswith("DUYDUĞUN (") for ln in lines) == 3
          and all("sana söylenmedi" in ln for ln in lines if ln.startswith("DUYDUĞUN")), seen["t"])
    order = [ln.split(":")[0][:8] for ln in lines]
    check("in the order they happened", order[0].startswith("ERAY") and lines[1].startswith("DUYDUĞUN")
          and lines[-1].startswith("ERAY: Tamam"), seen["t"])
    check("the gist travels with the words", "anlama katmanının okuması: Eray arkadaşına" in seen["t"])
    check("the running session's words are not in a past summary", "bu yeni oturumda" not in seen["t"])
    check("prompt rule: an event beside her, never a request",
          "DUYDUĞUN" in seen["sys"] and "olay olarak" in seen["sys"] and "isteği" in seen["sys"])
    left = database.heard_rows()
    check("raw words of the summarized past are purged; the running session's stay",
          [r["soz"] for r in left] == ["bu yeni oturumda"], str(left))
    check("the episode is in her session memory", "Almyra" in sessions.format_session_context())
    post = recall.recall_period(day, now=time.time())
    check("recall now tells the episode from the summary", "Almyra'ya beni gösterdi" in post, post)


def heard_only_summary_is_dated_by_its_write():
    from core.understanding import overheard as oh
    from memory import database, sessions
    from memory.knowledge import connect

    _clear()
    with connect() as db:
        db.execute("DELETE FROM session_summaries")
        top = db.execute("SELECT COALESCE(MAX(id),0) FROM messages").fetchone()[0]
        db.execute("INSERT INTO session_summaries (from_msg_id, to_msg_id, summary) VALUES (1, ?, 'eski')", (top,))
    oh.reset_for_tests()
    for i in range(6):
        a = _Anlam("baska", f"oyun konuşması {i}")
        oh.remember(oh.note(f"bu oyunda {i} kere öldüm", a, now=T0 + i), a)
    out = sessions.summarize_pending(None, "m", top, complete=lambda s, t: "- Eray biriyle oyun konuştu", heard_before=T0 + 100)
    check("words beside her alone can make an episode", out == "- Eray biriyle oyun konuştu")
    check("purged", database.heard_rows() == [])
    with connect() as db:
        db.execute("DELETE FROM session_summaries")


def away_keeps_rows():
    from core.understanding import overheard as oh
    from memory import database, sessions

    _clear()
    oh.reset_for_tests()
    for i in range(6):
        a = _Anlam("baska", "g")
        oh.remember(oh.note(f"söz {i}", a, now=T0 + i), a)
    with patch.object(sessions, "_away_blocked", lambda: True):
        check("away: no summary", sessions.summarize_pending(None, "m", 0, complete=lambda s, t: "x", heard_before=T0 + 100) is None)
    check("…and the raw rows wait for the next start", len(database.heard_rows()) == 6)


def retention():
    from memory import database, retention as R

    _clear()
    now = time.time()
    database.save_heard(now - 10, "taze", "baska", "g")
    with database.connect() as db:   # an old row written directly (save_heard itself would purge it at once)
        db.execute("INSERT INTO heard_words (t, kime, soz, anlam) VALUES (?, 'baska', 'eski', 'g')",
                   (now - database.HEARD_MAX_AGE_SEC - 60,))
    out = R.apply(retention_days=0, clipboard_days=0)
    check("hard upper age purges old raw rows", out.get("heard") == 1 and [r["soz"] for r in database.heard_rows()] == ["taze"], str(out))
    database.save_heard(now - 5, "yeni", "baska", "g")
    with database.connect() as db:
        db.execute("INSERT INTO heard_words (t, kime, soz, anlam) VALUES (?, 'baska', 'eski2', 'g')",
                   (now - database.HEARD_MAX_AGE_SEC - 60,))
    database.save_heard(now, "yine", "baska", "g")
    check("save_heard also drops rows past the upper age", "eski2" not in [r["soz"] for r in database.heard_rows()])
    check("forget everything covers the table", "heard_words" in R.FORGET_TABLES)


def main():
    demo_replay_is_stored()
    private_moment_and_mic_off_store_nothing()
    history_learning_repeat_unaffected()
    acted_on_drops_the_raw_row()
    summary_reads_and_purges()
    heard_only_summary_is_dated_by_its_write()
    away_keeps_rows()
    retention()
    print(f"HEARD WORDS TESTI GECTI ({PASSED[0]} kontrol)")


if __name__ == "__main__":
    main()
