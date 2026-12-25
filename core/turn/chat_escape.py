"""The chat lane's one tiny escape: «my hands and eyes are needed for this» (live review 2026-12-08, FINDINGS C1).

The chat lane (short prompt, fast, no tool list) used to tell her she has no hands, and when the lane was chosen before
the need was visible ("Bak buldum Reflection Quality, hangisini seçiyim" -> chat) she answered "I cannot see the menu"
and asked Eray what was on his screen for twenty minutes. The lane decision is the understanding's; but she must never
be stuck in a lane whose limits she cannot lift. So the chat-lane request carries ONE minimal tool, `need_hands`: when
she calls it, the SAME turn continues on the tool lane at once (core/brain.py), with the full tool list, the tool
prompt and whatever she already said aloud kept as a fact so she does not repeat or contradict it.

No word of hers decides this: the model chooses the tool, the code only carries the structured signal. The tool is
part of the static chat-lane prefix (cache stable); it is never executed and never reaches the tool lane's list, so it
has no effect class and no red-line meaning (a pure signal).
"""
from __future__ import annotations

NAME = "need_hands"

DEFINITION: dict = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": ("Bu konuşma turunda araç listen kapalı. Cevap için ekrana bakman, bir şeyi okuman, açman ya da "
                        "yapman gerekiyorsa bunu çağır: aynı tur hemen tüm araçlarınla (gözler ve eller) sürer. "
                        "Gerek yoksa çağırma."),
        "parameters": {"type": "object", "properties": {}},
    },
}


def request_kwargs(lean: bool = False, closed: bool = False) -> dict:
    """Extra kwargs of the chat-lane stream: the one tool, auto choice (she may also just answer). `lean` (the lean chat lane,
    `core/turn/lean_context`): her read-only pull hands ride beside it (`core/turn/pull.py`); `closed`: the pull rounds are
    used up, the list stays (a tool round is in the history; cache) but no call can be made."""
    if not lean:
        return {"tools": [DEFINITION], "tool_choice": "auto"}   # off path: byte for byte what it always was
    from core.turn import pull

    # The full chat prompt offers just the escape. The lean one also lists inline reads.
    escape = {**DEFINITION, "function": {
        **DEFINITION["function"],
        "description": ("Bu listede bulunan okuma araçlarını doğrudan kullanabilirsin. Ekrana bakmak, dosya "
                        "açmak, yazmak veya burada olmayan başka bir araç gerekiyorsa bu çağrı aynı turu "
                        "tüm araçlarınla sürdürür."),
    }}
    return {"tools": [escape, *pull.definitions()], "tool_choice": "none" if closed else "auto"}


def chat_lane_only(tools) -> bool:
    """True when a request's whole tool list belongs to the chat lane: the `need_hands` escape and, in the lean chat lane, the
    read-only pull hands (the Claude adapter and the model policy key cache / thinking / model behaviour on it)."""
    from core.turn import pull

    allowed = {NAME, *pull.PULL}
    names = []
    for t in tools or []:
        fn = t.get("function") if isinstance(t, dict) else None
        names.append((fn or {}).get("name") if isinstance(fn, dict) else (t.get("name") if isinstance(t, dict) else None))
    return bool(names) and all(n in allowed for n in names)


is_escape_only = chat_lane_only   # the old name (the escape was once the whole list)


def has_call(delta) -> bool:
    """Does this stream delta carry a `need_hands` call? (Claude adapter: one whole call at the end of the stream; the
    OpenAI-style providers: the name arrives in the first fragment.)"""
    calls = _field(delta, "tool_calls") or []
    if not isinstance(calls, (list, tuple)):
        calls = [calls]
    for tc in calls:
        # A backup brain may return the call in another shape (a plain dict, the name beside / without `function`, a
        # qualified name such as "functions.need_hands" or "need_hands:0"): format work only, no word of hers decides it.
        fn = _field(tc, "function")
        name = _field(fn, "name") if fn is not None else None
        name = name if name is not None else _field(tc, "name")
        if isinstance(name, str) and name.strip().split(":")[0].split(".")[-1] == NAME:
            return True
    return False


def _field(obj, key):
    """`obj.key` for an SDK object, `obj[key]` for a dict (a provider's own shape); None when it has neither."""
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def mark(gate) -> None:
    """Remember on the stream's sentence gate that she asked for her hands."""
    try:
        gate.hands_requested = True
    except (AttributeError, TypeError):   # a gate that cannot carry attributes: the stream simply runs as chat
        pass


def requested(gate) -> bool:
    return bool(getattr(gate, "hands_requested", False))


def said_note(spoken: str, now=None) -> str:
    """The fact for the tool lane's dynamic block: what she already said aloud in this turn before reaching for her hands,
    word for word, and when. A fact only (no instruction: what she does with it is hers; live review 2026-12-08, note).
    `now`: a datetime (default: the current time)."""
    from datetime import datetime

    spoken = " ".join(str(spoken or "").split())
    if not spoken:
        return ""
    when = (now or datetime.now()).strftime("%H:%M")
    return (f"[BU TURDA ZATEN SÖYLEDİN] Bu turda, ellerini kullanmaya geçmeden önce Eray'a sesli şunu söyledin ve o duydu "
            f"(saat {when}): «{spoken}».")


def unshown_note(written: str) -> str:
    """The typed / API turn's counterpart of `said_note`: nothing is spoken before the answer there, so the words she wrote
    beside her `need_hands` call were never shown to Eray. A fact only; she may use them in her answer or not."""
    written = " ".join(str(written or "").split())
    if not written:
        return ""
    return ("[BU TURDA YAZDIN AMA GÖSTERİLMEDİ] Bu turda, ellerini kullanmaya geçmeden önce şunu yazdın ama yazılı turda "
            f"cevap yalnız sonunda gösterilir; Eray bunu henüz görmedi: «{written}».")


def _one(anlam_box):
    """The lean turn's one verdict (`core/turn/verdict.py`) carried by the box, or None (switch off)."""
    from core.turn import verdict as _verdict

    return _verdict.of(anlam_box)


def _wait_arrival(anlam_box, seconds: float) -> None:
    """Wait for the understanding up to `seconds` (the old wait); lean: bounded by what is left of the turn's one settle
    horizon, so the hold check, the addressee check and the hand verdict never stack three fresh timers."""
    one = _one(anlam_box)
    if one is not None:
        one.wait_settle(seconds)
    else:
        anlam_box["ev"].wait(seconds)


def verdict(anlam_box, wait=None, message: str = "") -> str:
    """May her `need_hands` take effect? (security fix round 1, 2026-12-08). The escape opens tools on a turn whose lane was
    chosen as chat, possibly before the understanding decided that the words were for her at all, so it only counts when
    the understanding says so:
    - "ok": no understanding box at all (today only the critic's recovery turn, which keeps the outer turn's provenance
      box, taint and door, and the dev tool `tools/computer_eval.py`; initiative, will and own-life never call `ask`. A new
      caller without a box gets hands here: give it a box or its own check), or the understanding arrived, is not None
      and reads the words as addressed to her and answerable (`decide_turn` == "cevap"), or the understanding failed on
      a non-voice door (`qt`/`http`/phone — zero ambient-audio risk; caller still marks scope unknown);
    - "ignore": the understanding says the words were not for her / are to be ignored (feedback, sleep, quick action...);
    - "clarify": the words are for her but unclear (`decide_turn` == "netlestir"): no hands, no work; the voice loop asks
      Eray (mind/dialog_loop). It is NOT "not for her": what she already said aloud is recorded, never dropped;
    - "undecided": on a voice (`ses`) turn (or unknown channel), the understanding has not arrived within the existing
      understanding timeout (`lane.SETTLE_WAIT_SEC`), or failed (None): the turn stays a chat answer (fail closed; hands
      are never opened on spoken words nobody understood).
    `wait`: seconds to wait for an understanding that has not arrived yet (None = the existing timeout; 0 = do not wait,
    e.g. when `LaneGate.settle` has just waited for it)."""
    if anlam_box is None:
        return "ok"
    from core.turn import lane

    ev = anlam_box["ev"]
    one = _one(anlam_box)
    if not ev.is_set():
        if one is not None:   # lean: the turn's one settle horizon (core/turn/verdict.py), never a fresh 8 s
            one.wait_settle(None if wait is None else max(0.0, float(wait)))
        else:
            ev.wait(lane.SETTLE_WAIT_SEC if wait is None else max(0.0, float(wait)))
    anlam = anlam_box.get("anlam") if ev.is_set() else None
    if anlam is None:
        if message:
            try:
                from perception import remote_input

                if remote_input.channel_of(message) != "ses":
                    return "ok"
            except Exception:  # noqa: BLE001 — fail closed when channel cannot be checked
                from core.jarvis_log import swallowed

                swallowed()
        return "undecided"
    from core.understanding.turn import decide_turn

    kind = one.kind() if one is not None else decide_turn(anlam)   # lean: the one decided kind
    if kind == "cevap":
        return "ok"
    return "clarify" if kind == "netlestir" else "ignore"


def foreign_words(anlam, text: str = "") -> bool:
    """The ONE rule for "these words are not Eray's to record" (the overheard rule of `core/understanding/overheard.note`,
    review T6 other 2): the understanding read SPOKEN words as not clearly said to her (`kime` is not "lucy": a guest, the TV,
    himself, or unclear to whom). Such words never become his history row, are never learned from and never carry his
    authority; they live in the `overheard` record (with their addressee), so words that MIGHT be for her are not lost, and
    she may still answer them. Typed / phone text (door other than "ses") is always hers. Not understood (`anlam` None): False
    (nothing is known). The confident-other cut (`decide_turn` == "yok_say", `OTHER_MIN_CONF`) is a different question (is the
    TURN dropped?) and stays in the turn decision."""
    if anlam is None or str(getattr(anlam, "kime", "lucy") or "lucy") == "lucy":
        return False
    if text:
        try:
            from perception import remote_input

            if remote_input.channel_of(text) != "ses":
                return False
        except (ImportError, AttributeError, TypeError, ValueError):
            pass   # unreadable door registry: the words stay foreign (never upgraded to his)
    return True


def not_for_her(anlam_box, text: str = "", wait: float = 0.0) -> bool:
    """Has the understanding ARRIVED and does `foreign_words` say the words were not clearly said to her? Such words are never
    Eray's history row nor learned from, even when she had already spoken a provisional chat line before the understanding
    landed. No box / not arrived / failed: False (nothing is known). `wait`: seconds to wait for an understanding that has not
    arrived yet (0 = none; a turn about to COMMIT the words as his, e.g. after a cancel, passes `lane.SETTLE_WAIT_SEC`)."""
    if anlam_box is None:
        return False
    if not anlam_box["ev"].is_set() and wait > 0:
        _wait_arrival(anlam_box, wait)
    if not anlam_box["ev"].is_set():
        return False
    return foreign_words(anlam_box.get("anlam"), text)


def said_to_her(anlam_box, text: str = "", wait: float = 0.0, no_box: bool = True) -> bool:
    """The ONE positive check "these words were said to her by Eray" (review W1 MF1/MF2; T6c M-A). Authority-bearing writes
    (her hold tags, the turn's Eray authority) need it, the opposite of `not_for_her` (which is True only when the
    understanding has ARRIVED and says "not hers": nothing known counts as hers there, which is right for recording a row
    but not for letting a line change what Eray asked of her). True for typed / phone text (door other than "ses": it is
    not ambient audio), or for a spoken line once the understanding has arrived with `kime == "lucy"`. False for a guest, the
    TV, himself, unclear to whom, a failed / not yet arrived understanding, or an unreadable door registry (fail closed).
    `wait`: seconds to wait for an understanding that has not arrived (a tag about to be applied passes
    `lane.SETTLE_WAIT_SEC`). `no_box`: the answer for a spoken line that has no understanding box at all (today only the
    dev tools and the critic's recovery turn; True keeps them as they were, a live interjection line passes False)."""
    try:
        from perception import remote_input

        if remote_input.channel_of(text) != "ses":
            return True
    except (ImportError, AttributeError, TypeError, ValueError):
        return False
    if anlam_box is None:
        return bool(no_box)
    ev = anlam_box["ev"]
    if not ev.is_set() and wait > 0:
        _wait_arrival(anlam_box, wait)
    if not ev.is_set():
        return False
    anlam = anlam_box.get("anlam")
    return anlam is not None and str(getattr(anlam, "kime", "") or "") == "lucy"


def save_unsure(anlam_box, text: str, save) -> bool:
    """She answers or acts on SPOKEN words whose addressee the understanding left unclear (`kime` == "belirsiz": not "baska" /
    "kendi", and the turn decision is not "yok_say"): her history must agree with what she did, so the words are saved as a
    user row MARKED with the addressee fact (`overheard.unsure_row`: her prompt reads "you were not sure this was said to
    you"), and the `overheard` record stops calling them "not a request to you". They stay out of learning and carry nobody's
    authority (`foreign_words` is still the rule for both). `save(role, content)`: the history writer. True = row saved
    (T6b SF1). A mutter ("kendi") that reached her turn (alone in the room, O1 `turn._hers_in_the_room`) gets the same
    marked row. Words said to someone else, or self-talk while others hear him, keep today's rule: no row."""
    if anlam_box is None or not anlam_box["ev"].is_set():
        return False
    anlam = anlam_box.get("anlam")
    if not foreign_words(anlam, text) or str(getattr(anlam, "kime", "")) not in ("belirsiz", "kendi"):
        return False
    from core.understanding import overheard
    from core.understanding.turn import decide_turn

    if decide_turn(anlam) == "yok_say":
        return False
    save("user", overheard.unsure_row(text))
    overheard.acted_on(text)
    return True


def note_scope(cap_plan) -> None:
    """The turn escaped into the tool lane through `need_hands`. If its understanding carries real capability families they
    stay (they reach the turn's authority through `lane.tool_policy`); with none, the scope is marked UNKNOWN on the turn's
    provenance box, so the red-line gate sends a state-changing call to the judge once content has been seen, instead
    of running with the scope check silently off (an empty family list means "no check", which is wrong for a turn that
    was never scoped)."""
    if tuple(getattr(cap_plan, "families", ()) or ()):
        return
    from core.turn import provenance

    provenance.mark_scope_unknown()
