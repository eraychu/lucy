"""Turn outcome gate regression: unverified tool rounds close the tool lane and block claims.

Covers the failed/skipped write batch, an unverified write, a confirmed write, refusal to retry a tool after
verification failed, the claim guard's uncertain note, and the pure decision helpers.
"""
import importlib.util
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load():
    spec = importlib.util.spec_from_file_location("_outcome_hints", ROOT / "tests" / "tool_hints_test.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load()
Call, Msg, fake_jarvis, patched, tool_route = H.Call, H.Msg, H.fake_jarvis, H.patched, H.tool_route

ASK = "Not Defteri'ni kapat"
CLOSE = Call("c1", "close_app", {"name": "Not Defteri"})
READ = Call("r1", "read_file", {"path": "notes.txt"})


def _notes(req):
    return [m for m in req["messages"]
            if m.get("role") == "system" and "[DOĞRULAMA]" in str(m.get("content"))]


def _turn(j, spoken):
    return patched(lambda: j._ask_impl(ASK, route_info=tool_route(ASK), on_sentence=spoken.append, skip_critic=True))


def test_failed_read_skips_write_and_blocks_claim():
    def script(kw, n):
        if n == 1:
            return Msg("", [READ, CLOSE])
        if n == 2:
            return Msg("Kapattım.")
        return Msg("Kapatamadım; dosya okunamadı.")

    def tool_fn(name, args):
        if name == "read_file":
            return "HATA: dosya okunamadı"
        return "TAMAM: kapatıldı"

    j, reqs, ran = fake_jarvis(script, tool_fn=tool_fn)
    spoken = []
    out, _ = _turn(j, spoken)

    assert [r[0] for r in ran] == ["read_file"], ran
    assert not any(r[0] == "close_app" for r in ran), "skipped write must not execute"
    assert out == "Kapatamadım; dosya okunamadı." and spoken == [out], (out, spoken)
    notes = _notes(reqs[2])
    assert len(notes) == 1 and reqs[2].get("tool_choice") == "none", (notes, reqs[2].get("tool_choice"))
    note = str(notes[0].get("content"))
    assert "TEKRARLAMA" in note and "kanıt" in note, note
    assert "Kapattım." not in spoken


def test_unverified_write_closes_tools_and_never_retries():
    def script(kw, n):
        if n == 1:
            return Msg("", [CLOSE])
        if n == 2:
            return Msg("Kapattım.")
        return Msg("Kapattım.", [CLOSE])

    def tool_fn(name, args):
        return "DOĞRULANAMADI: pencere kapanmadı"

    j, reqs, ran = fake_jarvis(script, tool_fn=tool_fn)
    spoken = []
    out, _ = _turn(j, spoken)

    assert [r[0] for r in ran] == ["close_app"], ran
    assert len(ran) == 1, "tool must not be retried after unverified result"
    assert reqs[2].get("tool_choice") == "none", reqs[2].get("tool_choice")
    assert spoken == [] and "Kapattım" not in out, (out, spoken)
    notes = _notes(reqs[2])
    assert len(notes) == 2 and all("TEKRARLAMA" in str(n.get("content")) for n in notes), notes


def test_confirmed_write_claim_is_spoken_without_note():
    def script(kw, n):
        if n == 1:
            return Msg("", [CLOSE])
        return Msg("Kapattım.")

    def tool_fn(name, args):
        return "TAMAM: kapatıldı"

    j, reqs, ran = fake_jarvis(script, tool_fn=tool_fn)
    spoken = []
    out, _ = _turn(j, spoken)

    assert [r[0] for r in ran] == ["close_app"], ran
    assert out == "Kapattım." and spoken == ["Kapattım."], (out, spoken)
    assert len(reqs) == 2 and not any(_notes(r) for r in reqs), (len(reqs), reqs)


def test_claim_guard_uncertain_note_forbids_retry():
    from core.turn.claim_check import ToolLaneClaims

    guard = ToolLaneClaims()
    review = guard.review("Kapattım.", acted=False, can_use_tools=True, uncertain=True)
    assert review.close_tools is True
    assert review.message is not None and review.message.get("role") == "system"
    content = str(review.message.get("content"))
    assert "[DOĞRULAMA]" in content and "TEKRARLAMA" in content and "kanıt" in content, content
    assert guard.review("Kapattım.", acted=True, can_use_tools=True, uncertain=False).message is None


def test_action_verified_rules():
    from core.turn.claim_check import action_verified

    def ok(name, args, text):
        return (name, args, text)

    assert action_verified([]) is False
    assert action_verified([ok("read_file", {"path": "x"}, "TAMAM: okundu")]) is False
    assert action_verified([ok("close_app", {"name": "Not Defteri"}, "TAMAM: kapatıldı")]) is True
    assert action_verified([ok("close_app", {"name": "Not Defteri"}, "DOĞRULANAMADI: pencere kapanmadı")]) is False
    assert action_verified([
        ok("close_app", {"name": "Not Defteri"}, "TAMAM: kapatıldı"),
        ok("read_file", {"path": "x"}, "HATA: dosya okunamadı"),
    ]) is False


def test_reuse_reason_ordered_gates():
    from core.turn.voice_draft import SpeechHold, reuse_reason
    from core.understanding.schema import Anlam, Duzeltme, Hedef

    def anlam(**kw):
        return Anlam(**{"kime": "lucy", "anlam": "test", "guven": 1.0,
                        "hedefler": (Hedef(eylem="oku", yetenek="web"),), **kw})

    ev = threading.Event()
    ev.set()

    def box(meaning=None, applied=None, hold=None, event=ev):
        return {"ev": event, "anlam": meaning or anlam(), "applied": [] if applied is None else applied,
                "voice_hold": hold if hold is not None else SpeechHold()}

    def plan(**kw):
        return SimpleNamespace(**{"lane": "tool", "continuing": False, "prefetch": None,
                                  "tools": frozenset({"web_read"}), **kw})

    def response(arguments='{"url":"https://example.com"}', name="web_read", call_id="call_1",
                 finish_reason="tool_calls", content=""):
        call = SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=arguments))
        message = SimpleNamespace(tool_calls=[call], content=content)
        return SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish_reason, message=message)])

    definitions = [{"type": "function", "function": {"name": "web_read", "parameters": {"type": "object"}}}]
    changed = SpeechHold()
    changed.revise()
    unset = threading.Event()

    assert reuse_reason(response(), {"ev": ev, "anlam": anlam(), "applied": []}, plan(), definitions) == "no_hold"
    assert reuse_reason(response(), box(hold=changed), plan(), definitions) == "changed"
    assert reuse_reason(response(), box(event=unset), plan(), definitions) == "not_settled"
    assert reuse_reason(response(), box(applied=["oku"]), plan(), definitions) == "corrected"
    assert reuse_reason(response(), box(meaning=anlam(duzeltmeler=(Duzeltme("a", "b"),))),
                        plan(), definitions) == "meaning"
    assert reuse_reason(response(), box(), plan(lane="chat"), definitions) == "plan"
    assert reuse_reason(response(finish_reason="length"), box(), plan(), definitions) == "response"
    assert reuse_reason(response(arguments='{"url":'), box(), plan(), definitions) == "response"
    assert reuse_reason(response(arguments='[1]'), box(), plan(), definitions) == "schema"
    assert reuse_reason(response(), box(), plan(), definitions) == "ok"


if __name__ == "__main__":
    tests = sorted((name, fn) for name, fn in list(globals().items())
                   if name.startswith("test_") and callable(fn))
    for name, fn in tests:
        try:
            fn()
        except Exception as exc:
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
            raise
        print(f"PASS {name}")
