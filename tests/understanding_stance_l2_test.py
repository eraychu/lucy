"""Step 5 L2 — Eray's irritation at Lucy reaches the mood engine (live-1 item 5; ADR-043).

Live bug: "bugün gerçekten çok sinir bozucusun" was understood as "bir şikâyet" with an empty `tutum`, so the mood
engine got nothing and `_apply_feelings` logged nothing. Root cause (probed on the fallback model, temperature 0):
the stance list had no clear home for an irritated complaint aimed at Lucy herself — the prompt said complaining is
not an insult — so the model wavered between `hakaret 0.4` and `[]` on the same input. Fix: the prompt places a
complaint/irritation aimed at Lucy under `hakaret` with `siddet` = harshness (a complaint about something else stays
out), `tutum` is written for every utterance, and `_apply_feelings` logs what it applied (or that the field was
missing). No network; temp mood file; the real data/*.json is untouched.
Run: python tests/understanding_stance_l2_test.py
"""
import copy
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="l2_stance_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
try:
    import config.settings  # noqa: F401 — loads .env first; test env is written after it
except ImportError:
    pass

PASS = 0
SOZ = "bugün gerçekten çok sinir bozucusun"   # live-1 item 5 (Eray's words)
# Recorded understanding output for SOZ (fallback model, 2026-11-22 probe; the run that kept the stance).
RECORDED = {"kime": "lucy", "anlam": "Eray bugün Lucy'nin davranışından rahatsız olduğunu, onu sinir bozucu "
            "bulduğunu söylüyor.", "guven": 0.9, "beklenti": "", "bekleyen_sorular": [], "durum_degisikligi": [],
            "hedefler": [], "ton": "sinirli", "cevap_gerekir": True, "hizli_eylem": [],
            "tutum": [{"tur": "hakaret", "siddet": 0.4}], "oneri_cevabi": None, "ciddi": False}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _feel(anlam, text=SOZ):
    """Runs the shared feeling gate on a temp mood file; returns (mood before, mood after, system_log calls)."""
    from mind import turn_control as TC
    from soul import mood
    from soul.affect import appraisal

    old = mood.MOOD_PATH
    logs = []
    mood.flush()
    try:
        mood.MOOD_PATH = TMP / f"mood_{len(text)}_{id(anlam)}.json"
        mood.reset()
        appraisal.drain()
        before = copy.deepcopy(mood._load())   # _load may hand out the cached dict
        TC._FELT.update(text="", at=0.0)
        with patch("core.emotion_sync.push", lambda *a, **k: None), \
                patch("core.system_log.system_log", lambda lvl, mod, msg, **k: logs.append((lvl, mod, msg))):
            TC._apply_feelings(anlam, text)
        mood.flush()
        after = copy.deepcopy(mood._load())
    finally:
        mood.MOOD_PATH = old
    return before, after, [m for m in logs if m[1] == "duygu"]


def recorded_insult_moves_mood():
    from core.understanding.schema import parse

    anlam = parse(json.dumps(RECORDED, ensure_ascii=False))
    check(anlam is not None and [t.tur for t in anlam.tutum] == ["hakaret"], "recorded output parses with its stance")
    before, after, logs = _feel(anlam)
    check(after["axes"]["anger"] > before["axes"]["anger"], "irritation at Lucy raises anger")
    check(after["axes"]["hurt"] > before["axes"]["hurt"], "irritation at Lucy raises hurt")
    check(after.get("last_trigger") == "insult", f"the trigger is recorded: {after.get('last_trigger')}")
    check(any(a.get("kind") == "insult" for a in after.get("appraisals") or []), "an appraisal is written")
    check(len(logs) == 1 and logs[0][0] == "info", f"exactly one info line from _apply_feelings: {logs}")
    line = logs[0][2]
    check("hakaret 0.4" in line and "öfke" in line and "→" in line, f"the line shows what was applied: {line}")


def missing_stance_field_is_visible():
    from core.understanding.schema import parse

    raw = {k: v for k, v in RECORDED.items() if k != "tutum"}
    anlam = parse(json.dumps(raw, ensure_ascii=False))
    check(anlam is not None and anlam.tutum == (), "a missing tutum still parses (empty)")
    _, _, logs = _feel(anlam)
    check(len(logs) == 1 and logs[0][0] == "warning" and "tutum" in logs[0][2],
          f"a missing tutum field is logged, not silent: {logs}")


def empty_stance_is_quiet_at_info():
    from core.understanding.schema import parse

    anlam = parse(json.dumps({**RECORDED, "tutum": []}, ensure_ascii=False))
    before, after, logs = _feel(anlam, text="bugün hava güzel")
    check(after["axes"]["anger"] == before["axes"]["anger"], "no stance, no anger change")
    check(all(lvl == "debug" for lvl, _, _ in logs), f"an empty stance is not an info/warning line: {logs}")


def someone_else_does_not_feel():
    from core.understanding.schema import parse

    anlam = parse(json.dumps({**RECORDED, "kime": "baska"}, ensure_ascii=False))
    before, after, logs = _feel(anlam)
    check(after["axes"]["anger"] == before["axes"]["anger"] and not logs, "words to someone else do not hurt Lucy")


def prompt_places_irritation_at_lucy():
    from core.understanding import SYSTEM

    i = SYSTEM.index("- tutum:")
    block = SYSTEM[i:SYSTEM.index("- guncel_bilgi_gerekir:")]
    check("her söz için yazılır" in block, "tutum is written for every utterance")
    # 2026-12-08: a complaint / correction of how Lucy works is `elestiri` (feedback), no longer an insult; the
    # insult is contempt aimed at her as a person, with its evidence quote the contemptuous part.
    check("elestiri=" in block and "hakaret DEĞİLDİR" in block,
          "feedback / complaint about how Lucy works is its own stance, not an insult")
    check("KİŞİ olarak" in block and "hakaret kanıtı olamaz" in block,
          "an insult is contempt aimed at her as a person, shown by the contemptuous quote")
    check("başka bir şeyden yakınmak" in block.lower(), "a complaint about something else stays out")


if __name__ == "__main__":
    for fn in (recorded_insult_moves_mood, missing_stance_field_is_visible, empty_stance_is_quiet_at_info,
               someone_else_does_not_feel, prompt_places_irritation_at_lucy):
        fn()
        print(f"OK {fn.__name__}")
    print(f"understanding_stance_l2_test: {PASS} checks passed")
