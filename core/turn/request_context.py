"""Conversation history, model request assembly and turn feedback for core.brain."""
from core.jarvis_log import swallowed as _swallowed
from core.brain_util import _clean_dsml_leak, tool_markup_start as _tool_markup_start
from core.turn import trail as _turn_trail

HISTORY_MSG_CAP = 6000 # eski geçmiş mesajı başına karakter (son mesaj kesilmez); 2000 kesiyordu uzun açıklamaları


def _say_fact(fact: str) -> str:
    """Her own words for something that happened in the turn: the ONE speech path (`core/live_voice`, the same
    identity as chat) gets the FACT and words it; no canned sentence. "" = she says nothing (the model was silent or
    unreachable); the turn then ends without a line, never with a made-up one."""
    try:
        from core import live_voice

        return str(live_voice.generate_live_reaction(fact) or "").strip()
    except Exception:  # noqa: BLE001 — the voice path is foreign code (model, network); silence is the safe answer
        _swallowed()
        return ""


def _log_silent_turn() -> None:
    """No usable model text even after retry."""
    try:
        from core.system_log import system_log

        system_log("warning", "brain", "Model iki denemede de yanıt üretemedi.", echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _prev_user_text(recent_history, message):
    """Son kullanıcı mesajı (şimdiki hariç) — kısa devam sorularında bellek sorgusuna eklenir."""
    return next((str(m.get("content") or "") for m in reversed(recent_history or [])
                 if m.get("role") == "user" and str(m.get("content") or "").strip() != str(message).strip()), "")


def _sanitize_history(history, with_trail=False):
    """`with_trail`: the model's own chat history shows her record of what her hands did after the reply (`core/turn/trail`)."""
    cleaned = []
    n = len(history)
    # The worker writes a tagged internal summary in the same table. It is neither a delivery
    # receipt nor the last spoken reply. Preserve its origin before stripping performance tags.
    reports = {j for j, row in enumerate(history) if row.get("role") == "assistant"
               and str(row.get("content") or "").startswith("[Arka Plan Özeti] ")}
    last_assistant = next((j for j in range(n - 1, -1, -1)
                           if j not in reports and history[j].get("role") == "assistant"), -1)
    for i, item in enumerate(history):
        content = str(item.get("content") or "")
        if _tool_markup_start(content) >= 0:
            content = _clean_dsml_leak(content)
            if not content:
                continue
        if item.get("role") == "assistant" and "[" in content:
            # Geçmişteki [anim]/[pause]/[Arka Plan Özeti] etiketleri modele kalıp örneği oluyordu
            # (son 20 turun neredeyse hepsi "[anim: eğil, ifade: utangaç] [pause]" ile başladı).
            from core.turn.display import visible
            content = visible(content)
            if content and i in reports:
                content = "(İç işçi kaydı. Bu satır Eray’a söylenmedi, bildirim kanıtı yok.) " + content
            if not content:
                continue
        # Only the words being answered (a final USER row) stay whole. A spoken (speculative) turn's window ends on her
        # previous reply (the user's words are appended later): left whole here and capped next turn, a >cap reply changed
        # the cached history bytes and the next request re-wrote the history (CACHE_RC 2026-12-13). Same text a typed turn sees.
        if (i < n - 1 or item.get("role") != "user") and len(content) > HISTORY_MSG_CAP:
            content = content[:HISTORY_MSG_CAP] + " …(kısaltıldı)"
        if with_trail and item.get("trail") and item.get("role") == "assistant":
            if i == last_assistant or not _turn_trail.is_no_action(item["trail"]):
                content = _turn_trail.for_context(content, item["trail"])
        cleaned.append({"role": item["role"], "content": content})
    return cleaned


def _closed_tools(tool_defs) -> dict:
    """Request kwargs for a round that must not call tools: the SAME list stays (prompt-prefix cache, T8) with
    tool_choice none. No list (chat lane) -> nothing."""
    return {"tools": tool_defs, "tool_choice": "none"} if tool_defs else {}


def _all_ok(statuses) -> bool:
    """Every tool result of the turn classified ok (`core.tool_result`); no call -> False."""
    return bool(statuses) and all(st == "ok" for st in statuses)


def _control_facts(anlam_box, cap_plan=None, have: str = "") -> list[str]:
    """The real outcome of a job control Eray asked for (beklet/devam_et/oncele, `turn.interruption.apply_changes`) as a
    fact in EVERY lane (eval 2026-12-13 i2: a chat-lane turn that reached for its hands never heard the control was not
    applied and said "erteledim"). Lines the turn's plan hint (a tool-lane plan carries them) or `have` already hold are
    not repeated. [] without a landed understanding."""
    if anlam_box is None or not anlam_box["ev"].is_set() or anlam_box.get("anlam") is None:
        return []
    try:
        from core.understanding.capabilities import control_facts
        lines = control_facts(anlam_box["anlam"])
    except ImportError:
        _swallowed()
        return []
    if anlam_box.get("job_update"):
        lines = [*lines, anlam_box["job_update"]]
    held = f"{getattr(cap_plan, 'hint', '') or ''}\n{have}"
    return [ln for ln in lines if ln and ln not in held]


def _system_message(parts: list) -> dict:
    """The turn's static system prompt. Without Eray's marks it is the one plain message it always was (identity + lane
    line + voice mode + body directive). With marks it carries text parts [identity] [marks: own 1 h cache segment]
    [the rest]: the marks used to sit inside the 1 h identity block, so every new mark re-wrote the whole ~10k-token
    prefix at 2x; now only the small marks segment is re-written (the shape the life loop and the live reactions use:
    `soul.persona.identity(marks=False)` + `marks_section()`). Other providers get it as plain text (the gateway strips
    the cache mark). The rest (~1.9k tokens, stable per lane) ends its own breakpoint too (capped to the prefix TTL by the
    adapter): without one it was cached only through the history breakpoint, so every history-window reset (~every 5
    turns) and a session's first turn re-billed it (CACHE_RC 2026-12-13). Chat lane: 4 breakpoints exactly."""
    try:
        from soul import persona
        marks = persona.marks_section()
    except Exception:  # noqa: BLE001 — her marks are bookkeeping for the prompt: without them she still answers
        _swallowed()
        marks = ""
    if not marks:
        return {"role": "system", "content": "\n\n".join(parts)}
    rest = "\n\n".join(p for p in parts[1:] if p)
    blocks = [{"type": "text", "text": parts[0]}, {"type": "text", "text": marks, "_lucy_cache": "1h"}]
    if rest:
        blocks.append({"type": "text", "text": rest, "_lucy_cache": "1h"})
    return {"role": "system", "content": blocks}


def _first_stream_no_think(dyn_msg: dict) -> None:
    """Opt-in (`llm.chat_first_stream_no_think`, default OFF since eval 2026-12-13 a4): mark the chat stream "no up-front
    thinking"; the Claude adapter turns it into `thinking: between_tools` (plain chat stream only, effort `low`). Default:
    no mark, so the first stream runs adaptive thinking at the turn's effort (`low` for `az` / no understanding yet): the
    model itself thinks briefly when a question needs it (numbers, logic) and skips it for small talk. An `orta`/`derin`
    turn still redoes the stream at medium/high (core/turn/effort.py). Other providers never see the mark."""
    try:
        from core import config as _cfg
        if _cfg.get("llm.chat_first_stream_no_think"):
            dyn_msg["_lucy_think"] = "off"
    except Exception:  # noqa: BLE001 — a config read never breaks a turn
        _swallowed()


def _note_stream_usage(chunk) -> None:
    """The stream's last chunk carries the call's token usage (cache hit / write / thinking): into the turn's latency
    record (measurement only; `core.latency.note_usage`)."""
    usage = getattr(chunk, "usage", None)
    if usage is None:
        return
    try:
        from core import latency
        latency.note_usage(usage)
    except Exception:  # noqa: BLE001 — latency bookkeeping never breaks a turn
        _swallowed()
