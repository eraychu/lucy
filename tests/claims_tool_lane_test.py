"""L1 (live session 1, item 1): the tool lane's final answer must not claim an action no tool did.

Eray: "Not Defteri'ni kapat". The chat-lane ClaimGate caught "kapattım" and escalated, but the tool lane answered
"Kapattım." with zero tool calls and Notepad stayed open. Now (core/turn/claim_check.py, reusing `claims_action`):
the unbacked claim is not voiced; the model is told nothing was done and calls the tool or says so honestly.
"""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location("_l1_hints", ROOT / "tests" / "tool_hints_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
Call, Msg, fake_jarvis, patched, tool_route = H.Call, H.Msg, H.fake_jarvis, H.patched, H.tool_route

ASK = "Not Defteri'ni kapat"
CLOSE = Call("c1", "close_app", {"name": "Not Defteri"})


def _notes(req):
    return [m for m in req["messages"] if m.get("role") == "system" and "[DOĞRULAMA]" in str(m.get("content"))]


def _turn(j, spoken, **kw):
    return patched(lambda: j._ask_impl(ASK, route_info=tool_route(ASK), on_sentence=spoken.append,
                                       skip_critic=True, **kw))


def test_claim_without_tool_is_not_spoken_then_tool_runs():
    def script(kw, n):
        if n == 1:
            return Msg("Kapattım. Ama nerelerdeydin?")    # the live bug: a claim with no tool call
        if n == 2:
            return Msg("", [CLOSE])
        return Msg("Kapattım.")

    j, reqs, ran = fake_jarvis(script)
    spoken = []
    out, _ = _turn(j, spoken)
    assert [r[0] for r in ran] == ["close_app"], ran
    assert out == "Kapattım." and spoken == ["Kapattım."], (out, spoken)
    assert len(_notes(reqs[1])) == 1 and reqs[1]["tool_choice"] == "auto", reqs[1].get("tool_choice")
    assert not any("nerelerdeydin" in str(m.get("content")) for m in reqs[1]["messages"]), "draft not fed back"


def test_honest_answer_after_note_is_spoken():
    def script(kw, n):
        return Msg("Kapattım.") if n == 1 else Msg("Henüz kapatmadım; açık dosyayı kaydedeyim mi önce?")

    j, reqs, ran = fake_jarvis(script)
    spoken = []
    out, _ = _turn(j, spoken)
    assert not ran and "Kapattım" not in " ".join(spoken) and out.startswith("Henüz kapatmadım"), (out, spoken)
    assert len(reqs) == 2


def test_stubborn_claim_closes_tools_then_drops_claim_sentences():
    def script(kw, n):
        return Msg("Kapattım. Başka bir şey var mı?")

    j, reqs, ran = fake_jarvis(script)
    spoken = []
    out, _ = _turn(j, spoken)
    assert not ran and len(reqs) == 3, (ran, len(reqs))
    assert [r["tool_choice"] for r in reqs] == ["auto", "auto", "none"], [r["tool_choice"] for r in reqs]
    assert H._bytes(reqs[2]["tools"]) == H._bytes(j.tool_definitions), "closed round keeps the list (cache)"
    assert out == "Başka bir şey var mı?" and spoken == ["Başka bir şey var mı?"], (out, spoken)


def test_claim_after_a_real_tool_is_untouched():
    def script(kw, n):
        return Msg("", [CLOSE]) if n == 1 else Msg("Kapattım.")

    j, reqs, ran = fake_jarvis(script)
    spoken = []
    out, _ = _turn(j, spoken)
    assert out == "Kapattım." and len(reqs) == 2 and not _notes(reqs[1]), (out, len(reqs))


def test_plain_reply_without_claim_is_untouched():
    j, reqs, _ran = fake_jarvis(lambda kw, n: Msg("Hangi pencereyi kastediyorsun?"))
    spoken = []
    out, _ = _turn(j, spoken)
    assert out == "Hangi pencereyi kastediyorsun?" and len(reqs) == 1


def _chunks(text):
    for piece in text.split(" "):
        yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=piece + " "))])


def test_escalated_turn_end_to_end():
    """Chat lane claims -> ClaimGate escalates -> tool lane claims again -> note -> the tool really runs."""
    from core.router import IntentType

    reqs, ran = [], []

    def create(**kw):
        reqs.append(kw)
        n = len(reqs)
        if kw.get("stream"):
            return _chunks("Tamam. Kapattım.")
        if n == 2:
            return SimpleNamespace(choices=[SimpleNamespace(message=Msg("Kapattım."))])
        if n == 3:
            return SimpleNamespace(choices=[SimpleNamespace(message=Msg("", [CLOSE]))])
        return SimpleNamespace(choices=[SimpleNamespace(message=Msg("Kapattım, Not Defteri kapandı."))])

    from core.brain import Jarvis

    j, _reqs, _ran = fake_jarvis(lambda kw, n: Msg(""))
    j._stream_completion = lambda *a, **k: Jarvis._stream_completion(j, *a, **k)   # the real chat-lane stream
    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._execute_tool = lambda name, args, question="", on_approval=None: ran.append(name) or "TAMAM: kapatıldı"
    spoken = []
    route = {"intent": IntentType.CHAT, "needs_tools": False, "query": ASK}
    out, _ = patched(lambda: j._ask_impl(ASK, route_info=route, on_sentence=spoken.append, skip_critic=True))
    assert reqs[0].get("stream") and ran == ["close_app"], (ran, [bool(r.get("stream")) for r in reqs])
    assert spoken == ["Tamam.", "Kapattım, Not Defteri kapandı."], spoken
    assert len(_notes(reqs[2])) == 1
    assert out == "Kapattım, Not Defteri kapandı."


if __name__ == "__main__":
    fails = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_") and callable(f):
            try:
                f()
                print("ok  ", n)
            except Exception as e:  # noqa: BLE001
                import traceback

                traceback.print_exc()
                fails += 1
                print("FAIL", n, repr(e))
    sys.exit(1 if fails else 0)
