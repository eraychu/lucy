"""Uzak giriş — telefon/web arayüzünden gelen komutları alma."""
import threading
import time

from core.jarvis_log import swallowed as _swallowed

# 6m (F1/F5): which door a typed text came in by. A text popped from the queue is remembered for a while with its channel:
# "qt" = typed in Lucy's own window (proved the per-process secret, `core/local_session`), "http" = anything else that
# arrived by HTTP/WS (the browser PC page, the phone, the dev driver — even with the API token). The turn's authority reads
# it back (`channel_of`): an HTTP/WS request never lifts the core-write protection, whoever it claims to be. A text that was
# never popped from this queue (spoken through the microphone) is "ses".
_CHANNEL_TTL_SEC = 900.0   # engineering: a turn is long done by then
_CHANNELS: list = []       # [(normalised text, channel, at)]
_LAST: dict = {"kanal": "ses", "at": 0.0}   # the door of the most recent user input (the loop handles one at a time)
_LAST_TTL_SEC = 120.0      # engineering: a turn starts within moments of its input being taken
_CH_LOCK = threading.Lock()


def _norm(text) -> str:
    return " ".join(str(text or "").split()).casefold()


def _note_channel(text: str, kanal: str) -> None:
    now = time.time()
    with _CH_LOCK:
        _CHANNELS.append((_norm(text), kanal, now))
        del _CHANNELS[:-64]
        _LAST["kanal"], _LAST["at"] = kanal, now


def note_voice_input() -> None:
    """Words were heard through the microphone (`voice/listener`): the most recent user input is his voice."""
    with _CH_LOCK:
        _LAST["kanal"], _LAST["at"] = "ses", time.time()


def channel_of(text, now: float | None = None) -> str:
    """"http" | "qt" | "ses" for a turn's text. If the same words came in by HTTP/WS recently the stricter answer wins
    ("http"): a request is never upgraded to Eray's own channel by repeating what he once said."""
    key = _norm(text)
    now = time.time() if now is None else now
    found = set()
    with _CH_LOCK:
        for t, k, at in _CHANNELS:
            if t == key and 0.0 <= now - at <= _CHANNEL_TTL_SEC:
                found.add(k)
    if "http" in found:
        return "http"
    if "qt" in found:
        return "qt"
    with _CH_LOCK:   # the turn's text was reshaped on its way (a wake word cut off …): the latest input's door decides
        last, at = _LAST["kanal"], _LAST["at"]
    if last == "http" and 0.0 <= now - at <= _LAST_TTL_SEC:
        return "http"
    return "ses" if last != "qt" or now - at > _LAST_TTL_SEC else "qt"


def reset_channels_for_tests() -> None:
    with _CH_LOCK:
        _CHANNELS.clear()
        _LAST["kanal"], _LAST["at"] = "ses", 0.0


class QueuedText:
    """Level-triggered wake signal. Only pop_remote_command owns queue entries and their channel."""

    @staticmethod
    def is_set() -> bool:
        import sys

        queue = getattr(sys.modules.get("server"), "remote_queue", None)
        return queue is not None and not queue.empty()


def pop_remote_command(accept=None):
    """Telefon/web arayüzünden gelen yazılı komutu alır (yoksa None). Claude test mode (`core/claudetest`): the queue
    item's channel flag arms exactly this text (dev switch only); any other popped command disarms it.
    `accept` (6l): `fn(item) -> bool`; an item it refuses is put back (kept in order for the normal turn flow, never lost)
    and the next one is tried — the approval wait uses it so chat typed on the phone BEFORE he came back is not taken as
    the PC answer (6m: and so chat that did not come from Lucy's own window is never taken as an approval at all)."""
    try:
        import queue as _queue
        import server
        held = []
        item = None
        try:
            while True:
                cand = server.remote_queue.get_nowait()
                if accept is None or accept(cand):
                    item = cand
                    break
                held.append(cand)
        except _queue.Empty:
            pass
        finally:
            for h in held:
                server.remote_queue.put(h)
        if item is None:
            return None
        text = (item.get("text") or "").strip() or None
        if text:
            server.set_source("phone")
            _note_channel(text, "qt" if item.get("qt") is True and not item.get("remote") else "http")
            if item.get("remote"):
                # From another device: Eray is reachable but away from the PC (not a sign he sat back down).
                try:
                    from core import presence
                    presence.note_remote(text)
                except ImportError:
                    _swallowed()
            if item.get("driver") is True or item.get("test") is True:
                # The test driver / test channel on this PC: not Eray himself, not presence evidence (her own
                # situation knows it was a test, core/self_knowledge).
                try:
                    from core import presence, self_knowledge
                    presence.note_driver(text)
                    self_knowledge.note_driver(text, "test" if item.get("test") is True else "surucu")
                except ImportError:
                    _swallowed()
            from core import claudetest
            if item.get("test") is True:
                claudetest.arm(text)
            else:
                claudetest.disarm()
        return text
    except Exception:
        return None
