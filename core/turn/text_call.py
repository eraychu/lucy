"""A tool call the model WROTE AS TEXT instead of calling it (2026-12-15).

DeepSeek on the chat lane has only `need_hands` (and her pull hands); asked for work it often writes the call it wants
(`windows`, `list_dir`) as DSML or a tag. Eray saw such text and nothing was done. Recognition is format work on the
model's output (`core/brain_util.tool_markup_start`), not a reading of her words:
- chat stream: her words before the markup stand, the markup is not said, and the turn goes on in the tool lane as if she
  had called `need_hands` (`escalate`);
- tool lane: the text ran nothing, so one more round with that fact (`nudge`), once per turn.
"""
from core.brain_util import _clean_dsml_leak, tool_markup_start

NUDGE = ("[ARAÇ] Son mesajında bir aracı metin olarak yazdın; metin hiçbir aracı çalıştırmaz, bu yüzden hiçbir şey "
         "yapılmadı. Yapmak istiyorsan aracı gerçek araç çağrısıyla çağır; istemiyorsan Eray'a düz cümleyle cevap ver.")


def written(text) -> bool:
    return tool_markup_start(text) >= 0


def escalate(gate) -> None:
    """Chat stream: the written call means she reached for her hands."""
    from core.turn import chat_escape

    chat_escape.mark(gate)
    print("[ANLAM] metne yazılmış araç çağrısı: elleri istedi sayıldı (araç şeridi)")


def nudge(messages: list, raw_text: str) -> None:
    """Tool lane: her words before the markup are kept as hers, then the fact that nothing ran."""
    said = _clean_dsml_leak(raw_text)
    if said:
        messages.append({"role": "assistant", "content": said})
    messages.append({"role": "system", "content": NUDGE})
    print("[ARAÇ] metne yazılmış araç çağrısı: gerçek çağrı için bir tur daha")
