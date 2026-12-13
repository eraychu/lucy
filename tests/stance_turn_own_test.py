"""F6 (live-2 L2 leak) — each turn's stance is that turn's own; insult grievance severity follows intensity.

Live bug (live-2, a2.log): after "sinir bozucusun" the next two neutral requests ("Hesap Makinesi'ni aç/kapat") were
read as `tutum: hakaret 0.3` (the model over-read the insult in `son_konusma`), pushing anger and hurt to 1.00.
Fix: schema v13 `Tutum.kanit` — a verbatim quote from THIS utterance showing the stance; the single feeling gate
(`mind/turn_control._apply_feelings`) drops a stance whose quote is not in this utterance (a provenance check like
`consent_for`, not a keyword decision; ADR-043) and logs it as a warning. A stance without a quote is still applied
(older/fallback outputs). The prompt says the stance is read from `soz` only. Also: the insult grievance opened at a
fixed 0.55 for any harshness; on the Understanding path its severity now follows `siddet` (word path keeps 0.55).
No network; temp mood file; the real data/*.json is untouched.
Run: python tests/stance_turn_own_test.py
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
TMP = Path(tempfile.mkdtemp(prefix="f6_stance_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
try:
    import config.settings  # noqa: F401 — loads .env first; test env is written after it
except ImportError:
    pass

PASS = 0
INSULT = "bugün gerçekten çok sinir bozucusun"
NEUTRAL = "Hesap Makinesi'ni aç"
BASE = {"kime": "lucy", "anlam": "Eray Hesap Makinesi'ni açmasını istiyor.", "guven": 0.95, "beklenti": "",
        "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "ton": "notr", "cevap_gerekir": True,
        "hizli_eylem": [], "oneri_cevabi": None, "ciddi": False}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def P(tutum, **kw):
    from core.understanding.schema import parse

    return parse(json.dumps({**BASE, "tutum": tutum, **kw}, ensure_ascii=False), is_ids=set())


def _feel(anlam, text, name):
    """The shared feeling gate on a fresh temp mood file; returns (before, after, duygu log lines)."""
    from mind import turn_control as TC
    from soul import mood
    from soul.affect import appraisal

    old = mood.MOOD_PATH
    logs = []
    mood.flush()
    try:
        mood.MOOD_PATH = TMP / f"mood_{name}.json"
        mood.reset()
        appraisal.drain()
        before = copy.deepcopy(mood._load())
        TC._FELT.update(text="", at=0.0)
        with patch("core.emotion_sync.push", lambda *a, **k: None), \
                patch("core.system_log.system_log", lambda lvl, mod, msg, **k: logs.append((lvl, mod, msg))):
            TC._apply_feelings(anlam, text)
        mood.flush()
        after = copy.deepcopy(mood._load())
    finally:
        mood.MOOD_PATH = old
    return before, after, [m for m in logs if m[1] == "duygu"]


def schema_reads_kanit():
    from core.understanding import schema as S

    a = P([{"tur": "hakaret", "siddet": 0.4, "kanit": "sinir bozucusun"}])
    check(S.SCHEMA_VERSION >= 13 and a is not None and a.surum == S.SCHEMA_VERSION, "schema v13")
    check(a.tutum[0].kanit == "sinir bozucusun", f"kanit parsed: {a.tutum}")
    check(P([{"tur": "hakaret", "siddet": 0.4}]).tutum[0].kanit == "", "kanit optional")
    own, dropped = a.stance_for(INSULT)
    check(len(own) == 1 and not dropped, "quote in this utterance: kept")
    own, dropped = a.stance_for(NEUTRAL)
    check(own == () and len(dropped) == 1, "quote from an earlier turn: dropped")
    own, _ = P([{"tur": "hakaret", "siddet": 0.4, "kanit": "SİNİR bozucusun!"}]).stance_for(INSULT)
    check(len(own) == 1, "format differences (case, punctuation) do not drop a real quote")
    own, dropped = P([{"tur": "hakaret", "siddet": 0.4, "kanit": "sinir"}]).stance_for("sinirli bir gün")
    check(own == () and dropped, "quote must match at word boundaries")


def leaked_insult_is_not_felt():
    """Live-2 replay: the neutral request carries a quote of the previous insult -> no anger, one warning."""
    a = P([{"tur": "hakaret", "siddet": 0.3, "kanit": "sinir bozucusun"}])
    before, after, logs = _feel(a, NEUTRAL, "leak")
    check(after["axes"]["anger"] == before["axes"]["anger"], "a stance quoted from another turn moves no anger")
    check(after["axes"]["hurt"] == before["axes"]["hurt"], "...nor hurt")
    check(not any(g.get("kind") == "insult" for g in after.get("grievances") or []), "no insult grievance")
    warn = [m for m in logs if m[0] == "warning"]
    check(len(warn) == 1 and "hakaret" in warn[0][2], f"the dropped stance is visible: {logs}")


def own_insult_is_felt():
    a = P([{"tur": "hakaret", "siddet": 0.5, "kanit": "sinir bozucusun"}])
    before, after, logs = _feel(a, INSULT, "own")
    check(after["axes"]["anger"] > before["axes"]["anger"], "this turn's own insult raises anger")
    check(not [m for m in logs if m[0] == "warning"], f"no warning for a grounded stance: {logs}")


def unquoted_stance_still_applies():
    a = P([{"tur": "hakaret", "siddet": 0.5}])
    before, after, _ = _feel(a, INSULT, "noquote")
    check(after["axes"]["anger"] > before["axes"]["anger"], "a stance without kanit is applied (compat)")


def _insult_severity(sid, name):
    a = P([{"tur": "hakaret", "siddet": sid}])
    _, after, _ = _feel(a, INSULT, name)
    gs = [g for g in after.get("grievances") or [] if g.get("kind") == "insult"]
    check(len(gs) == 1, f"one insult grievance: {after.get('grievances')}")
    return float(gs[0]["severity"])


def grievance_follows_intensity():
    mild, mid, harsh = _insult_severity(0.1, "mild"), _insult_severity(0.5, "mid"), _insult_severity(0.95, "harsh")
    check(mild < mid < harsh, f"severity follows siddet: {mild} < {mid} < {harsh}")
    check(abs(mid - 0.5) < 0.02, f"a middling insult weighs what Understanding reported (was 0.15 + 0.8*sid): {mid}")
    check(harsh > 0.9 and mild < 0.15, f"a harsh insult stays deep, a mild one is light: {mild} / {harsh}")
    check(mild < 0.35, f"a mild complaint is a light grievance: {mild}")


def word_path_keeps_fixed_severity():
    from soul.affect import appraisal

    data = {}
    appraisal.utterance(data, "salaksın", "insult", now=1000.0)
    gs = [g for g in data.get("grievances") or [] if g.get("kind") == "insult"]
    check(len(gs) == 1 and abs(float(gs[0]["severity"]) - 0.55) < 1e-6, f"no intensity -> 0.55: {gs}")


def prompt_reads_stance_from_this_utterance():
    from core.understanding import SYSTEM

    i = SYSTEM.index("- tutum:")
    block = SYSTEM[i:SYSTEM.index("- guncel_bilgi_gerekir:")]
    check("kanit" in block, "the prompt asks for a quote per stance")
    check("son_konusma" in block and "taşınmaz" in block, "an earlier turn's stance does not carry over")


def long_quote_cut_at_word_boundary():
    """A long verbatim quote is cut at a word boundary, so a genuine long stance is not dropped by a mid-word cut."""
    long_utt = " ".join(["gerçekten"] * 40) + " sinir bozucusun"
    a = P([{"tur": "hakaret", "siddet": 0.5, "kanit": long_utt}])
    q = a.tutum[0].kanit
    check(len(q) <= 200 and long_utt.startswith(q) and not q.endswith(" "), f"cut at a word: {len(q)}")
    own, dropped = a.stance_for(long_utt)
    check(len(own) == 1 and not dropped, "a long genuine quote is kept")


def acquaintance_records_own_stance():
    """The acquaintance book (Eray's reactions to Lucy's lines) records only this turn's own stance as well."""
    from unittest.mock import patch as _p

    from core.mind import acquaintance as A

    A.reset_for_tests(str(TMP / "acq.json"))
    sit = {"gizli": False, "etkinlik": "", "medya": "", "eray_vardi": True}
    with _p.object(A, "_situation", lambda: dict(sit)):
        A.note_eray_turn(P([{"tur": "hakaret", "siddet": 0.3, "kanit": "sinir bozucusun"}]), NEUTRAL, now=1000.0)
        A.note_eray_turn(P([{"tur": "hakaret", "siddet": 0.5, "kanit": "sinir bozucusun"}]), INSULT, now=1100.0)
    recs = A._S["items"]
    check(len(recs) == 2, f"two records: {recs}")
    check(recs[0]["tutum"] == [] and not recs[0]["yuklu"], f"leaked stance not recorded: {recs[0]}")
    check(recs[1]["tutum"] and recs[1]["tutum"][0]["tur"] == "hakaret", f"own stance recorded: {recs[1]}")
    A.reset_for_tests(str(TMP / "acq2.json"))


if __name__ == "__main__":
    for fn in (schema_reads_kanit, leaked_insult_is_not_felt, own_insult_is_felt, unquoted_stance_still_applies,
               grievance_follows_intensity, word_path_keeps_fixed_severity, prompt_reads_stance_from_this_utterance,
               long_quote_cut_at_word_boundary, acquaintance_records_own_stance):
        fn()
        print(f"OK {fn.__name__}")
    print(f"stance_turn_own_test: {PASS} checks passed")
