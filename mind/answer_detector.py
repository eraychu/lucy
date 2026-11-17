"""Lucy'nin sorduğu soruya cevap penceresi detektörü."""
import time

ANSWER_WINDOW_SEC = 180.0


def awaiting_answer(min_id=0, now=None):
    """Lucy'nin son mesajı yakın zamanda sorulmuş bir soru muydu? O zaman 'evet' yutulmaz."""
    try:
        from memory.database import get_last_message
        last = get_last_message(min_id)
    except Exception:
        return False
    if not last or last.get("role") != "assistant":
        return False
    text = str(last.get("content") or "").strip().rstrip(" .…\"'")
    if not text.endswith("?"):
        return False
    try:
        return (now or time.time()) - float(last.get("ts")) <= ANSWER_WINDOW_SEC
    except (TypeError, ValueError):
        return False