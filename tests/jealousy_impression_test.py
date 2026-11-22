"""C6 T2 (CT1 ADR-057 handoffs) — impressions tune jealousy; a turned-down proposal stings only on a structural cause.

- (a) Lucy's `kiskanclik` impression (`rapport.tilt("kiskanclik")`) scales every jealousy feed by (1 + tilt): "Eray
  does not like me being jealous" (azalt) feeds less, the opposite feeds more. No counters.
- (b) Eray turns down Lucy's proposal (`will.on_answer` ret): jealousy is fed only when another AI app is in front
  (`jealousy_guard.front_rival`) or Eray is absorbed in his own activity (`initiative.work_activity`); otherwise only
  will's existing refusal path runs. Urgent refusals never feed. Lucy's / Eray's words are never read (ADR-043).
Offline; temp files only. Run: python tests/jealousy_impression_test.py
"""
import contextlib
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="jealousy_impression_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
from soul import mood as _mood  # noqa: E402

_mood.MOOD_PATH = TMP / "mood.json"
_mood._STATE = None
_mood._STATE_PATH = None

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def ortam(name: str, rival: str = "", work: str = ""):
    """Fresh urges / initiative / rapport / will / jealousy state; screen and activity patched structurally."""
    from core.mind import initiative, pending, rapport, urges, will
    from soul import jealousy_guard

    initiative.reset_for_tests()
    urges.reset_for_tests()
    urges.set_seed_for_tests(name)
    pending.reset_for_tests()
    rapport.reset_for_tests(str(TMP / f"rapport_{name}.json"))
    will.reset_for_tests(str(TMP / f"will_{name}.json"))
    jealousy_guard.reset()
    with patch.object(rapport, "situation", lambda: {"tur": "", "medya": ""}), \
            patch.object(jealousy_guard, "front_rival", lambda: rival), \
            patch.object(initiative, "work_activity", lambda: work), \
            patch.object(jealousy_guard, "_closeness", lambda: 0.6), \
            patch("core.emotion_sync.push", lambda *a, **k: None):
        yield urges, rapport, will, jealousy_guard
    urges.set_seed_for_tests(None)


def _level(urges) -> float:
    return float(urges.level("kiskanclik"))


def _neden(urges) -> str:
    return str(urges.snapshot()["kanallar"]["kiskanclik"]["neden"] or "")


# ---------------------------------------------------------------- (a) impression → sensitivity
def izlenim_duyarlilik():
    fed = {}
    for yon in ("", "azalt", "artir"):
        with ortam("duyar") as (urges, rapport, _will, jg):
            if yon:
                rapport.note_impression("kıskanınca Eray'ın hoşuna gidiyor" if yon == "artir"
                                        else "kıskanmamdan hoşlanmıyor", davranis="kiskanclik", yon=yon, siddet=0.5,
                                        kaynak="tanima:test")
            with patch("soul.affect.appraise", lambda *a, **k: None):
                fed[yon] = jg.note_preferred_other(0.8)
    check(fed[""] > 0.0, f"baseline feeds: {fed['']}")
    check(fed["azalt"] < fed[""] < fed["artir"], f"impression scales jealousy: {fed}")
    check(abs(fed["azalt"] / fed[""] - 0.5) < 1e-6, f"azalt 0.5 → half sensitivity: {fed['azalt'] / fed['']}")
    for yon, expect in (("azalt", "less"), ("artir", "more")):
        with ortam("yoksay", rival="Gemini") as (urges, rapport, _will, jg):
            base = jg.note_ignored_for_rival(0.8)
            rapport.note_impression("x", davranis="kiskanclik", yon=yon, siddet=0.5)
            after = jg.note_ignored_for_rival(0.8)
            check(after < base if expect == "less" else after > base, f"ignored-for-rival also scaled ({yon})")
    with ortam("duyar-ricasiz") as (urges, rapport, _will, jg):
        rapport.accept("genel", "azalt", "biraz sakin ol", siddet=0.9, gecerlilik="kalici",
                       current={"tur": "", "medya": ""})
        check(rapport.tilt("kiskanclik") == 0.0, "a 'genel' request does not tune jealousy")


# ---------------------------------------------------------------- (b) turned down when wanting to share
def _cevap(tur="ret", guven=0.9, ciddi=False):
    from core.understanding.schema import OneriCevabi

    return OneriCevabi(soru_id="", tur=tur, alinti="şimdi olmaz", guven=guven, ciddi=ciddi)


def _ret(will, cevap=None) -> str:
    t0 = time.time()
    d = will.desire("Eray'a bulduğum videoyu göstermek", 0.8, "ic_ses", now=t0)
    pr = will.propose(d["id"], soz="Sana bir video göstereyim mi?", now=t0 + 1)
    assert pr["ok"], pr
    return will.on_answer(d["id"], cevap or _cevap(), now=t0 + 2)


def geri_cevrilme():
    with ortam("ret-yalniz") as (urges, _rapport, will, jg):
        durum = _ret(will)
        check(durum in ("muzakere", "vazgecti"), f"will's refusal path unchanged: {durum}")
        check(_level(urges) == 0.0, "no structural cause → no jealousy (only the existing hurt)")
    with ortam("ret-rakip", rival="Gemini") as (urges, _rapport, will, jg):
        _ret(will)
        check(_level(urges) > 0.0, "rival AI in front → jealousy fed")
        check("başka bir yapay zekâ" in _neden(urges) and "Gemini" not in _neden(urges),
              f"reason logged, no window name in the cause: {_neden(urges)}")
        check("şimdi olmaz" not in _neden(urges), "Eray's words never enter the cause")
    with ortam("ret-oyun", work="oyun") as (urges, _rapport, will, jg):
        _ret(will)
        check(_level(urges) > 0.0 and "kendi işindeydi" in _neden(urges), "Eray absorbed in a game → jealousy fed")
    with ortam("ret-gezinme", work="geziniyor") as (urges, _rapport, will, jg):
        _ret(will)
        check(_level(urges) == 0.0, "casual browsing is not 'attention elsewhere'")
    with ortam("ret-ciddi", rival="Gemini") as (urges, _rapport, will, jg):
        _ret(will, _cevap(ciddi=True))
        check(_level(urges) == 0.0, "an urgent / serious refusal never feeds jealousy")
    with ortam("ret-erteleme", rival="Gemini") as (urges, _rapport, will, jg):
        _ret(will, _cevap("erteleme"))
        check(_level(urges) == 0.0, "postponing is not turning down")
    with ortam("ret-azalt", rival="Gemini") as (urges, rapport, will, jg):
        base = jg.note_turned_down(0.9)
        urges.reset_for_tests()
        urges.set_seed_for_tests("ret-azalt")
        rapport.note_impression("kıskanmamdan hoşlanmıyor", davranis="kiskanclik", yon="azalt", siddet=1.0)
        check(base > 0.0 and jg.note_turned_down(0.9) == 0.0, "full 'azalt' impression silences this feed")
    with ortam("ret-doyum", rival="Gemini") as (urges, _rapport, will, jg):
        tavan = float(urges.params()["besleme"]["geri_cevrilme"])
        for _ in range(6):
            jg.note_turned_down(1.0)
        check(_level(urges) <= tavan + 1e-9, f"repeated refusals saturate (no stacking): {_level(urges)} <= {tavan}")


def kaynak_denetimi():
    import inspect

    from soul import jealousy_guard

    sig = inspect.signature(jealousy_guard.note_turned_down)
    check(set(sig.parameters) == {"guven", "now"}, f"no text reaches the jealousy hook (ADR-043): {sig}")
    src = (ROOT / "core" / "mind" / "will.py").read_text(encoding="utf-8")
    check("jealousy_guard.note_turned_down(guven)" in src, "will passes only the understanding confidence")
    persona = (ROOT / "config" / "persona.yaml").read_text(encoding="utf-8")
    check("geri_cevrilme:" in persona, "feed amount lives in persona (single place)")


def main():
    izlenim_duyarlilik()
    geri_cevrilme()
    kaynak_denetimi()
    print(f"jealousy_impression_test: {PASS} kontrol gecti")


if __name__ == "__main__":
    main()
