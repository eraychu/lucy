"""ADR-043 (2026-11-30) — the chat-lane word gate on Lucy's own reply is gone.

History: live test 3 (2026-11-18) added `ClaimGate`: a chat reply with "sildim/kapattım" was cut and the turn re-run in the
tool lane. On 2026-11-30 14:37:12 it fired on «Nasıl fark ettin geldiğimi?» because her answer held "açıldı" in an
innocent sense. The lane is now the understanding's call (`core/turn/pipeline.py` + `LaneGate`); the chat lane's prompt
tells her she has no hands in it. This test pins: the gate class is gone and nothing in the chat path reads her words;
the stream passes every sentence; the prompt carries the fact. (Lane behaviour through the brain: understanding_lane_test.)
`claims_action` itself survives only for the tool-lane net (claims_tool_lane_test) and the live-voice done filter.
"""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core.mind import claims as C  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _chunks(text):
    for piece in text.split(" "):
        yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=piece + " "))])


def main():
    check(not hasattr(C, "ClaimGate"), "the chat-lane word gate no longer exists")
    brain_src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check("ClaimGate" not in brain_src and "mind.claims" not in brain_src, "brain.py does not read her words in the chat lane")

    # The real chat stream through the pass-through sink: every sentence is voiced, the stream is never cut.
    from core.brain import Jarvis
    from core.turn.lane import OpenGate

    spoken = []
    gate = OpenGate(spoken.append)
    text = "Bir saniye bakayım. Kapı açıldı, ayak sesini duydum. Dosyayı sildim diyemem ama. Başka bir şey var mı?"
    fake = SimpleNamespace(client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: _chunks(text)))))
    out = Jarvis._stream_completion(fake, [], gate, None)
    check(len(spoken) == 4 and "açıldı" in spoken[1] and "Başka" in out and not gate.tripped,
          f"the stream is not cut by a word: {spoken}")

    # What the gate used to guard is told to her as a fact in the chat-lane prompt.
    from core.brain_context import CHAT_LANE_LINE
    check("need_hands" in CHAT_LANE_LINE and "bir adım uzakta" in CHAT_LANE_LINE and "hiçbir şey yapmadı" in CHAT_LANE_LINE,
          "chat-lane prompt: hands are one call away (need_hands), nothing done in this reply")
    # 2026-12-13 drive (5/16 "yaptın mı?" disowned): the "nothing done" fact is scoped to THIS reply, never forbids the word
    # of a true answer, and says her earlier replies' work records stay valid; the trail head names THAT reply, not "bu tur".
    from core.brain_context import CHAT_LANE_LINE_NO_ESCAPE, PAST_WORK_FACT
    from core.turn import trail as _trail
    for line in (CHAT_LANE_LINE, CHAT_LANE_LINE_NO_ESCAPE):
        check(PAST_WORK_FACT in line and "«yaptım»" not in line and "Bu turda henüz" not in line,
              "chat-lane 'no hands' fact is scoped to this reply and does not ban «yaptım»")
    check("geçerlidir" in PAST_WORK_FACT and "O cevabımın iş kaydı" in PAST_WORK_FACT
          and _trail.HEAD.startswith("(O cevabımın iş kaydı") and "Bu turun" not in _trail.HEAD,
          "earlier replies' work records stay valid; the trail head names that reply")
    check(CHAT_LANE_LINE.startswith("Doğrudan doğal Türkçe yanıt ver."), "the original instruction is kept")

    # The surviving reading (tool-lane net + live-voice done filter), pinned so a change to it is deliberate.
    for s in ("Dosyayı buldum, siliyorum.", "Silindi.", "Operayı kapattım.", "Tamam, açıyorum.", "Hallettim, gönderildi.",
              "[ifade: sakin] Dosyayı sildim.", "Kestim, susuyorum.", "Geri getirdim, masaüstünde.",
              "Ayarladım, sabah çalacak.", "İptal ettim.", "Listeye ekledim."):
        check(C.claims_action(s), f"tool-lane net still reads: {s!r}")
    for s in ("Sileyim mi?", "Silmemi ister misin?", "Bir saniye, önce bakayım.", "Kalbimi açtın.", "Silgi nerede?",
              "Kapıyı kapattın mı?", "Sana kısa bir şiir yazdım, dinler misin?"):
        check(not C.claims_action(s), f"not a claim: {s!r}")
    print(f"SAHTE EYLEM KAPISI KALDIRILDI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
