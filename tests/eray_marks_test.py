"""One speech path + Eray's marks on her lines (2026-11-29).

- `core/mind/eray_marks`: append-only marks (yapay / iyi + note); the latest mark of a line wins; a small, capped
  section of the most recent marks; recent spoken lines from every path with where they came from (chat answer /
  her own initiative / reaction / answer to the test driver).
- The marks reach her as knowledge on every speaking path: `persona.identity()` carries them (chat, life loop,
  inner voice, diary) and `live_voice` speaks from that same identity (+ the spoken-mode line), not a copy.
- No canned line: `generate_live_reaction` ignores `fallback`; nothing generated -> nothing said.
- Test artefacts do not make feelings: a test-driver line does not move her mood, nor become an impression of Eray.
Offline: temp files, fake model.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="eray_marks_test_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

os.environ["JARVIS_ERAY_MARKS_FILE"] = str(TMP / "marks.jsonl")
os.environ["JARVIS_GIST_FILE"] = str(TMP / "gist.jsonl")

from core.mind import eray_marks as EM  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def marks_file_and_section():
    check(EM.prompt_section() == "", "no marks: no section (nothing in her prompts)")
    t = time.time()
    EM.add("Geldin demek... Ben seni 73 dakika aramadım.", "yapay", note="çok uzun ve yapay", source="kendiliğinden",
           now=t - 100)
    EM.add("Sessiz bir film gecesi.", "iyi", now=t - 50)
    EM.add("Geldin demek... Ben seni 73 dakika aramadım.", "yapay", note="hâlâ yapay", now=t)
    rows = [json.loads(x) for x in (TMP / "marks.jsonl").read_text("utf-8").splitlines()]
    check(len(rows) == 3, "append-only: every mark is kept")
    sec = EM.prompt_section()
    check("Yapay bulduğu sözlerin" in sec and "73 dakika" in sec and "hâlâ yapay" in sec and "çok uzun" not in sec,
          f"the latest mark of a line wins, with his note: {sec}")
    check("Sevdiği sözlerin" in sec and "Sessiz bir film gecesi." in sec, "liked lines too")
    check("ne çıkaracağın senin kararın" in sec, "knowledge, not an order")
    for i in range(30):
        EM.add(f"yapay söz {i}", "yapay", now=t + i)
    sec2 = EM.prompt_section()
    check(sec2.count("- «") <= EM._BOLUM_YAPAY + EM._BOLUM_IYI and "yapay söz 29" in sec2 and "yapay söz 0»" not in sec2,
          "capped: the most recent marks")
    try:
        EM.add("x", "harika")
        check(False, "unknown mark refused")
    except ValueError:
        check(True, "unknown mark refused")


def marks_on_every_speaking_path():
    from soul import persona

    kim = persona.identity()
    check("Eray'ın sözlerin hakkındaki işaretleri" in kim, "her identity carries his marks (chat, life loop, diary)")
    check(persona.identity() == kim, "byte-stable between marks (cached prefix)")
    from core import live_voice as LV

    check(LV._voice_identity().startswith(kim), "live reactions speak from the same identity, not a copy")
    check(not hasattr(persona, "live_system") and "live_system" not in (persona.style() or {}),
          "the old shortened live-style copy is gone")
    calls = []

    class Fake:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    calls.append(kw)
                    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=""))])

    with patch.object(LV, "_ds", Fake):
        out = LV.generate_live_reaction("Eray seni uyandırdı.", fallback="Dinliyorum.")
    check(out == "", f"no canned fallback line: {out!r}")
    sys_msgs = [m for m in calls[0]["messages"] if m["role"] == "system"]
    # cost/latency slices: the identity block is marks-free (stable 1 h prefix); his marks ride in their own cached segment
    check(sys_msgs[0]["content"] == LV._voice_identity(marks=False), "identity is its own first (cached) system block")
    marks_block = sys_msgs[1]["content"] if len(sys_msgs) > 1 else None
    check(isinstance(marks_block, list) and "işaretleri" in str(marks_block[0].get("text", "")),
          "his marks are their own second (cached) system segment, so every live reaction still carries them")
    from core.mind import self_loop as SL

    # slice 6d cost pass: the stable prefix is marks-free; his marks open the slow cached segment of her life loop's prompt
    yavas, _degisken = SL.bolumle({})
    check("işaretleri" not in SL.sabit_istem() and "işaretleri" in yavas,
          "her life loop's slow cached segment carries them too (not the stable identity prefix)")


def lines_for_his_phone():
    from core import memory_gist as G

    G.GIST_PATH = TMP / "gist.jsonl"
    recs = [{"ts": "10:00:00", "at": 1.0, "role": "user", "text": "nasılsın"},
            {"ts": "10:00:05", "at": 2.0, "role": "assistant", "text": "İyiyim.", "tur": "cevap"},
            {"ts": "10:05:00", "at": 3.0, "role": "assistant", "text": "Bu müzik güzelmiş.", "tur": "kendiliğinden (kendi)"},
            {"ts": "10:06:00", "at": 4.0, "role": "assistant", "text": "Ay!"},
            {"ts": "10:07:00", "at": 5.0, "role": "assistant", "text": "Test mi bu?", "test": True}]
    G.GIST_PATH.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in recs), "utf-8")
    EM.add("İyiyim.", "iyi", note="doğal")
    rows = EM.recent_lines(10)
    check([r["soz"] for r in rows] == ["Test mi bu?", "Ay!", "Bu müzik güzelmiş.", "İyiyim."], f"newest first: {rows}")
    src = {r["soz"]: r["kaynak"] for r in rows}
    check(src == {"Test mi bu?": "test sürüşüne cevap", "Ay!": "tepki / olay", "Bu müzik güzelmiş.": "kendiliğinden",
                  "İyiyim.": "sohbet cevabı"}, f"where each came from: {src}")
    iyi = next(r for r in rows if r["soz"] == "İyiyim.")
    check(iyi["isaret"] == "iyi" and iyi["not"] == "doğal" and iyi["onceki"] == "nasılsın", f"his mark shown: {iyi}")


def test_turns_make_no_feelings():
    from core import self_knowledge as SK
    from soul import mood

    os.environ["JARVIS_MOOD_FILE"] = str(TMP / "mood.json")
    mood.MOOD_PATH = TMP / "mood.json"
    mood._STATE = None
    mood._STATE_PATH = None
    SK.reset_for_tests()
    SK.note_driver("aptal mısın sen", "surucu")
    before = json.dumps(mood._load(), sort_keys=True, default=str)
    mood.on_user_message("aptal mısın sen")
    check(json.dumps(mood._load(), sort_keys=True, default=str) == before, "a test-driver insult does not hurt her")
    from core.mind import acquaintance

    anlam = SimpleNamespace(kime="lucy", tutum=[], stance_for=lambda t: ([], None))
    check(acquaintance.note_eray_turn(anlam, "aptal mısın sen") is None, "nor becomes an impression of Eray")
    from core import memory_gist as G

    with patch.dict(sys.modules, {"core.self_knowledge": SK}):
        meta = G._speech_meta()
    check(meta.get("test") is True, "a line said while the driver talks is labelled for his phone list")
    SK.reset_for_tests()


def main() -> int:
    for fn in (marks_file_and_section, marks_on_every_speaking_path, lines_for_his_phone, test_turns_make_no_feelings):
        fn()
        print(f"  ok  {fn.__name__}")
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"ERAY MARKS TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
