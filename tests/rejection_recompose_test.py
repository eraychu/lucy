"""CLAIM_AUDIT cause 3: a rejected answer (critic rejection / observer abort) is not voiced as it stands and carries no
canned note. She gets the rejection as a FACT and words her reply herself (one call on her speech path, no tools, no new
loop); when that call gives no words the draft's claim is dropped and only the reviewers' own finding text stands."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_rej_logs_"))

from core import brain as B  # noqa: E402
from core import live_voice  # noqa: E402
from core.agents import critic, observer  # noqa: E402

PASS = 0
DRAFT = "Apollo panelini açtım, şifre soruyor."


def check(cond, msg=""):
    global PASS
    assert cond, msg
    PASS += 1


def run(verdict, llm_view=None, voice=None, calls=None, draft=DRAFT, rolled=1):
    """Real `_verify_and_recover` with a scripted verdict. `voice`: what her speech path returns (callable or text)."""
    facts, asks = [], []

    class FakeJarvis:
        _agent_task_id = "rej-1"

        def _ask_impl(self, *a, **k):
            asks.append(1)
            return DRAFT   # the correction turn says the same claim again: still rejected

        ask = _ask_impl

    def fake_voice(fact, **k):
        facts.append(fact)
        if isinstance(voice, Exception):
            raise voice
        return voice(fact) if callable(voice) else (voice or "")

    with patch.object(critic, "evaluate", lambda **kw: verdict), patch.object(observer, "summary", lambda tid: {}), \
            patch.object(observer, "second_opinion", lambda *a, **k: llm_view), \
            patch.object(live_voice, "generate_live_reaction", fake_voice), \
            patch("memory.agent_journal.touched", lambda tid: rolled), \
            patch("memory.agent_journal.rollback", lambda tid: rolled), patch("memory.agent_journal.cleanup", lambda tid: None):
        out = B.Jarvis._verify_and_recover(FakeJarvis(), "Apollo programını aç", draft, calls=calls)
    return out, facts, asks


def hard_reject(**kw):
    return critic.Verdict(accepted=False, score=20, reasons=["panelin açıldığına dair kanıt yok"], rejection="work",
                          missing="açık pencerenin görüntüsü", **kw)


def test_rejected_draft_is_not_returned_the_fact_reaches_her():
    out, facts, asks = run(hard_reject(), voice="Açtığımı gösteremiyorum; tekrar bakayım mı?")
    check(out == "Açtığımı gösteremiyorum; tekrar bakayım mı?", out)
    check(DRAFT not in out and "(Not:" not in out and "doğrulayamadım" not in out, "no verbatim draft, no canned note")
    check(len(facts) == 1, f"ONE extra model call, no new loop: {facts}")
    f = facts[0]
    check(DRAFT in f and "panelin açıldığına dair kanıt yok" in f and "açık pencerenin görüntüsü" in f
          and "Apollo programını aç" in f, f)
    check("yeniden dene" not in f and "söyle" not in f.split("Denetçilerin")[0], "facts, not orders")


def test_recovery_limit_unchanged():
    out, facts, asks = run(hard_reject(), voice="Tamam.")
    check(len(asks) == 2, f"standard scope: the same two recovery rounds as before, no more: {asks}")


def test_hands_facts_ride_along():
    calls = [("write_file", {"path": "C:/a"}, "Dosya yazıldı: C:/a"), ("mouse", {}, "YAPILMADI — karantina")]
    from core.turn import provenance

    provenance.begin_turn(provenance.eray("x"))
    out, facts, _ = run(hard_reject(), voice="Yapamadım.", calls=calls)
    check("write_file: ok" in facts[0] and "mouse: blocked" in facts[0], facts[0])


def test_unverified_and_rollback_facts():
    out, facts, _ = run(hard_reject(unverified=True), voice="Deneyemedim.")
    check("çalıştırılıp görülmemesi" in facts[0] and "dosyalar yerinde" in facts[0] and "geri alındı" not in facts[0], facts[0])
    wrong = critic.Verdict(accepted=False, score=20, reasons=["çıktı yanlış"], rejection="work", missing="x")
    out, facts, _ = run(wrong, voice="Geri aldım.")
    check("1 dosya değişikliği geri alındı" in facts[0] and "dosyalar yerinde" not in facts[0], facts[0])


def test_observer_abort_without_critic_rejection():
    ok = critic.Verdict(accepted=True, score=95, reasons=["uygun"])
    out, facts, _ = run(ok, llm_view={"verdict": "abort", "reason": "pencere görünmüyor"}, voice="Emin değilim.")
    check(out == "Emin değilim." and len(facts) == 1 and "pencere görünmüyor" in facts[0], (out, facts))


def test_fallback_when_her_words_cannot_be_made():
    for voice in ("", RuntimeError("bütçe sigortası"), "   "):
        out, facts, _ = run(hard_reject(), voice=voice)
        check(DRAFT not in out and "Apollo" not in out, f"the rejected claim is never voiced: {out!r}")
        check(out.startswith("Doğrulanamadı: ") and "panelin açıldığına dair kanıt yok" in out and "(Not:" not in out, out)
    # nothing honest to say -> silence, never a made-up line
    bare = critic.Verdict(accepted=False, score=20, reasons=[], rejection="work")
    out, _f, _a = run(bare, voice="")
    check(out == "", repr(out))
    # a rollback is a fact she did, and it stays in the fallback
    out, _f, _a = run(hard_reject(), voice="")
    check("geri alındı" in out, out)


def test_no_canned_note_left_in_source():
    src = (ROOT / "core" / "brain_agent.py").read_text(encoding="utf-8")
    for needle in ("(Not: bu cevabı", "(Not: bunu yaptım", "istersen tekrar bakayım"):
        check(needle not in src, needle)


def main():
    for fn in (test_rejected_draft_is_not_returned_the_fact_reaches_her, test_recovery_limit_unchanged, test_hands_facts_ride_along,
               test_unverified_and_rollback_facts, test_observer_abort_without_critic_rejection,
               test_fallback_when_her_words_cannot_be_made, test_no_canned_note_left_in_source):
        fn()
    print(f"RET SONRASI KENDI SOZU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
