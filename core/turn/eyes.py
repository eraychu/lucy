"""Her own eyes: a screen look reaches the brain as the picture itself, not as another model's description.

`see_screen` used to capture the screen and send it to a SEPARATE vision model whose text answer came back as the tool
result (5-13 s, and a number misread: 101 for 150 FPS). When the brain model takes images (the normal case: Sonnet 5.5
/ Opus 5.5) the picture goes into the tool result itself: one model, one look, her own reading of the real pixels. The
text description path stays only for a brain that cannot take images (DeepSeek or a free backup model).

Who decides: `brain_vision_model()` — from the model policy (the first model of the chat chain is a Claude model), the
brain setting and the backup-brain state; no flag to remember.

How the picture travels: a tool returns TEXT through the whole executor (red-line gate, provenance, data boundary,
result classifier); the picture rides beside it in a per-thread box that only the main tool loop opens
(`collecting`). Anywhere else (background agents, the task engine) nobody opens a box, `armed()` is False and
`see_screen` returns the description text as before. The loop then builds the tool message with `tool_message`.

History: a tool exchange lives only inside its turn (`messages` is local to `ask`; what is saved across turns is text), so
a picture is never carried into later turns. Inside a turn the older pictures are replaced by a one-line note
(`trim_old`) once a few have piled up.
"""
from __future__ import annotations

import contextlib
import threading
from typing import Any

from core.jarvis_log import swallowed as _swallowed

# Image limits of the Claude tiers (docs: vision "Resolution and token cost"): (max long edge px, max visual tokens), a
# visual token = one 28x28 patch. Whether the API scales an oversized tool_result image down or rejects it is ASSUMED
# here (the code stays safe either way: it sizes the picture itself, and `tools/vision.capture_for_eyes` also caps the
# encoded size, since a request the API refuses used to cool down the Claude key, security review 2026-12-08 #5).
PATCH = 28
STANDARD_TIER = (1568, 1568)
HIGH_TIER = (2576, 4784)   # Sonnet 5.5, Opus 5.5 and Haiku 5.5 (Opus 4.7 was the first high-resolution model)
_HIGH_TIER_PREFIXES = ("claude-sonnet-5", "claude-opus-5", "claude-haiku-5", "claude-opus-4-7")

KEEP_PICTURES = 2   # engineering/cost: pictures of a turn kept at full size; older ones become a note (a turn rarely looks more)
OLD_NOTE = "[Bu turda bir ekran görüntüsüne baktın; görüntü artık eklenmiyor, gördüklerin yukarıdaki yazıda ve yanıtlarında.]"


def brain_vision_model() -> str:
    """The Claude model the brain's tool lane runs on when it can take images, else "" (text description fallback)."""
    try:
        from core import model_policy

        if not model_policy.brain_sees():   # a Claude brain (first-party or Bedrock: same image blocks) with a usable key
            return ""
        try:
            from core import brain_fallback

            if brain_fallback.state().get("active"):
                return ""   # a backup model is thinking now
        except Exception:
            _swallowed()
        first = model_policy.brain_primary()
        return str(first[1] or "") if first else ""
    except Exception:
        return ""


def tier_for(model: str) -> tuple[int, int]:
    from core.model_policy import claude_family   # a Bedrock id (`eu.anthropic.claude-...`) is the same model

    return HIGH_TIER if claude_family(model).startswith(_HIGH_TIER_PREFIXES) else STANDARD_TIER


def tokens_for(width: int, height: int) -> int:
    return -(-int(width) // PATCH) * -(-int(height) // PATCH)


def fit_size(width: int, height: int, model: str) -> tuple[int, int]:
    """Largest aspect-preserving size within the model's edge and visual-token limits (never upscales)."""
    max_edge, max_tokens = tier_for(model)
    w, h = max(1, int(width)), max(1, int(height))

    def at(scale: float) -> tuple[int, int]:
        return max(1, int(w * scale)), max(1, int(h * scale))

    hi = min(1.0, max_edge / max(w, h))
    if tokens_for(*at(hi)) <= max_tokens:
        return at(hi)
    lo = 0.0
    for _ in range(24):   # the largest scale whose size still fits the token budget
        mid = (lo + hi) / 2
        if tokens_for(*at(mid)) <= max_tokens:
            lo = mid
        else:
            hi = mid
    return at(lo)


# ---- the per-thread picture box (opened by the main tool loop only)
_TL = threading.local()


@contextlib.contextmanager
def collecting():
    """Open a box for the tool call run inside; yields the list the call's pictures land in."""
    prev = getattr(_TL, "box", None)
    box: list[dict] = []
    _TL.box = box
    try:
        yield box
    finally:
        _TL.box = prev


def armed() -> bool:
    return getattr(_TL, "box", None) is not None


def give(b64: str, mime: str = "image/jpeg") -> bool:
    """A tool hands its picture to the loop; False when no loop is collecting (the caller then describes with text)."""
    box = getattr(_TL, "box", None)
    if box is None or not b64:
        return False
    box.append({"b64": b64, "mime": mime or "image/jpeg"})
    return True


def tool_message(tool_call_id: str, text: Any, pictures: list[dict] | None) -> dict:
    """The `role: tool` message of a call: plain text, or text + the pictures it produced (OpenAI parts; the Claude adapter
    turns them into tool_result image blocks, other providers never see them: llm_gateway strips them)."""
    if not pictures:
        return {"role": "tool", "tool_call_id": tool_call_id, "content": text}
    parts: list[dict] = [{"type": "text", "text": str(text or "")}]
    for pic in pictures:
        parts.append({"type": "image_url", "image_url": {"url": f"data:{pic['mime']};base64,{pic['b64']}"}})
    return {"role": "tool", "tool_call_id": tool_call_id, "content": parts}


def _has_picture(msg: Any) -> bool:
    c = msg.get("content") if isinstance(msg, dict) else None
    # a tool result's picture, or the look that rode with the turn (`look_ahead`: a user-turn message, same trimming)
    return msg.get("role") in ("tool", "user") and isinstance(c, list) and any(
        isinstance(p, dict) and p.get("type") == "image_url" for p in c)


def trim_old(messages: list, keep: int = KEEP_PICTURES, batch: int = 0) -> int:
    """Replace the pictures of all but the newest `keep` picture-carrying tool messages by a one-line note. Returns how
    many messages were trimmed. (A change inside the prefix makes the next request re-write what follows it, which is
    why it only happens once pictures have piled up.) `batch` > 0 (Hands v2: a picture after every action): nothing is
    trimmed until more than `keep + batch` pile up, then down to `keep` at once, so the cached prefix stays byte-identical
    between batches instead of changing every step."""
    idx = [i for i, m in enumerate(messages) if _has_picture(m)]
    if batch > 0 and len(idx) <= keep + batch:
        return 0
    trimmed = 0
    for i in idx[:-keep] if keep > 0 else idx:
        old = messages[i]
        text = "\n".join(str(p.get("text") or "") for p in old["content"]
                         if isinstance(p, dict) and p.get("type") == "text")
        messages[i] = {**old, "content": f"{text}\n{OLD_NOTE}".strip()}
        trimmed += 1
    return trimmed
