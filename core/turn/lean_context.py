"""Lean per-turn context (design `.superpowers/sdd/2026-12-14-lean-context/DESIGN.md` §1, slice 1).

Why: the full chat-lane block was 15-21k characters of "everything she might need" (the whole profile, every memory
record, ~6k of consciousness lines, her own last lines...). On Eray's real turns a blind pick preferred the persona-only
prompt over the full one every time. The lean block is the persona + history + the few facts that matter NOW; the rest
comes through the pull hands of later slices.

Switch: `prompt.lean` (env `JARVIS_PROMPT_LEAN`, default ON; `JARVIS_PROMPT_LEAN=0` turns it off). Off = `ContextMixin._build_context` is byte-identical to
before. On, the chat lane gets `build` and the tool lane (not `manage_only`) gets `build_tool` (the same block plus the tool facts, 2026-12-14
slice 5: ~17k characters re-sent on every tool round before); a chat turn that escalates gets it rebuilt (`ReplyContext.enter_tools`).

Two outputs:
- `static_text(jarvis)`: ONE addition to the existing third static system block (no new cache breakpoint): the fixed rules
  that used to ride in every turn's block (honesty rule, feelings rule, the holds' drop instruction, the speech-recognition
  note, the screen-is-background note, the capability inventory) and the "Eray card" (his stable profile + her impressions).
- `build(...)`: the per-turn block, items 1-11 of the design, bounded by `prompt.lean_budget_chars`.

Code here only senses and formats facts; what she does with them is hers (ADR-073).
"""
from __future__ import annotations

from core.jarvis_log import swallowed as _swallowed

# The lean chat lane tells her, as a fact, which look-up hands work inside her answer (`core/turn/pull.py`): the per-turn block no
# longer carries what they return. The line is the full chat-lane line plus this sentence (before its past-work fact).
PULL_FACT = ("Konuşurken doğrudan okuyabilirsin: `memory_lookup` konuşma ve notları, `hatirla` geçmiş günleri "
             "(kendi_hayati içinde tarihli istekler de var), "
             "`defter` kendi sayfalarını, `kendim` sürdürdüğün kararları, `durumum` şimdiki hâlini, isteklerini, "
             "hareketlerini ve yakın eylemlerini gösterir. Bunlar eksiksiz bir düşünce geçmişi sunmaz.")
CHAT_ACK_FACT = (" Sohbette dinlediğini konunun kendisine karşılık vererek göster. Düzeltmede güncel ayrıntıyı "
                 "kullanman yeter. Kendi adına “not ettim” veya “not aldım” demek yazma işlemi bildirmektir. Ancak o "
                 "bilgi için başarılı bir yazma sonucu varsa bunu söyleyebilirsin.")
TRUTH_NOTE = (
    "Bir iş kuyrukta, planlanıyor ya da henüz başlamamışsa onu yürüyormuş gibi anlatma; yalnız gerçekten çalışan adımı "
    "söyle. Eray'ın mikrofonunun açık ya da kapalı olduğunu yalnız gerçekten mikrofonun durumu hakkında bilgi geldiyse "
    "söyle; ekrandaki başka bir simge, pencere ya da ses göstergesi bunu tek başına göstermez."
)
# The records she can see are only part of her history; a missing record is not proof that something never happened.
MEMORY_LIMIT_NOTE = (
    "Eray bir sahneyi anlatırken dinliyorsun. O sahneyi görmüş gibi yeni ayrıntılar veya ortak anılar ekleme. "
    "Hafıza kayıtların eksik olabilir. Sonuçsuz arama bir olayın hiç yaşanmadığını kanıtlamaz. "
    "Dayanağını bulamadığın iddiayı geri alırken tersini de uydurma. Eray'ın hangi kayıtlara "
    "eriştiğini kendi aramandan çıkaramazsın. Fiziksel erişimin yok. Gerçek bir nesneyi kendin tutmuş, taşımış "
    "veya tamir etmiş olamazsın. Böyle bir eylem sorulursa bunu açıkça söyle. Konuşmuş, öneri vermiş olabilirsin."
)
# The honesty rule of the full block points at "the actions recorded above"; the lean block has no action record, it is a look-up.
_KESIN_OLD = "Yalnızca yukarıda GERÇEKTEN kayıtlı eylemleri ve durumları sahiplen."
_KESIN_NEW = "Yalnızca GERÇEKTEN kayıtlı eylemleri ve durumları sahiplen; eylem kaydın `durumum` aracında."
# 2026-12-15 (talk tuning): "bu konuda yetkim yok" is a machine's sentence; on his real turns she echoed the prompt's
# record language back to him ("bende yazılı", "durum satırı"). Same rule, said as a person would; 2026-12-18:
# an unrecorded action is not proof she did not do it — when unsure she says she cannot remember, not "I didn't".
_KESIN_TAIL_OLD = "emin değilsen açıkça 'bunu yapmadım' ya da 'bu konuda yetkim yok' de."
_KESIN_TAIL_NEW = "yapıp yapmadığını hatırlamıyorsan bunu açıkça söyle; kayıtta olmaması yapmadığın anlamına gelmez."
# The bracketed notes (her state, the holds, memory records, the Eray card) are her inner knowledge; spoken aloud as
# "kayıtlarımda yazıyor" they turned a girlfriend into a database (his real turns 11-29..12-08).
INNER_NOTE = ("Köşeli başlıklı notlar (hâlin, tuttukların, hafıza kayıtları, Eray kartı) senin iç bilgindir, bir insanın "
              "aklından geçenler gibi. Konuşurken teknik adları tekrarlaman gerekmez.")
CARD_NOTE = ("[ERAY KARTI — onu tanıdığın kalıcı bilgiler; arka plan, konuşulan şeye değmeyen söze girmez]")
GIST_MAX = 700   # engineering: the previous conversation's last lines at a session's start (full block: ~1.2k)


def chat_lane_line(chat_escape: bool = True) -> str:
    """The lean chat lane's instruction line: today's line (`brain_context.CHAT_LANE_LINE`) plus the pull hands as a fact. A
    request without the chat-lane tools (`chat_escape` False) carries no hands at all: today's no-escape line."""
    from core import brain_context as bc

    if not chat_escape:
        return bc.CHAT_LANE_LINE_NO_ESCAPE
    line = bc.CHAT_LANE_LINE.removesuffix(bc.PAST_WORK_FACT).rstrip()
    return line + " " + PULL_FACT + " " + bc.PAST_WORK_FACT + CHAT_ACK_FACT


def enabled() -> bool:
    try:
        from core import config

        return bool(config.get("prompt.lean"))
    except Exception:  # noqa: BLE001 — a config read never breaks a turn
        _swallowed()
        return False


def use(needs_tools: bool, manage_only: bool) -> bool:
    """Is THIS turn built lean: the switch is on and it is a chat-lane turn."""
    return bool(not needs_tools and not manage_only and enabled())


def use_tool(needs_tools: bool, manage_only: bool) -> bool:
    """Is THIS turn's tool lane built lean: the switch is on and it is a tool-lane turn (the manage lane keeps its own block)."""
    return bool(needs_tools and not manage_only and enabled())


# ---------------------------------------------------------------- static part
def static_text(jarvis) -> str:
    """The lean prompt's addition to the static system prompt (said once, cached with the rest of the third block)."""
    from core import brain_context as bc

    out: list[str] = []
    try:
        from core.self_state import KESIN_KURAL

        out.append(KESIN_KURAL.replace(_KESIN_OLD, _KESIN_NEW).replace(_KESIN_TAIL_OLD, _KESIN_TAIL_NEW))
    except Exception:  # noqa: BLE001 — a rule that cannot be read is left out, never breaks a turn
        _swallowed()
    try:
        from soul.affect.snapshot import FEELINGS_RULE

        out.append(FEELINGS_RULE.removeprefix("- "))
    except Exception:  # noqa: BLE001
        _swallowed()
    try:
        from core.mind.rapport import HOLD_HANDS

        out.append(HOLD_HANDS)
    except Exception:  # noqa: BLE001
        _swallowed()
    try:
        from core.self_knowledge import ASR_NOTE

        out.append(ASR_NOTE)
    except Exception:  # noqa: BLE001
        _swallowed()
    out.append(bc.SCREEN_BACKGROUND_NOTE)
    out.append(TRUTH_NOTE)
    out.append(MEMORY_LIMIT_NOTE)
    # 2026-12-15: the capability inventory ("Sürüm v0.11.6 | Toplam 100 araç ...") left the lean prompt: a version and a
    # tool count are nothing a person knows about herself, and the tool lane lists its real tools anyway.
    out.append(INNER_NOTE)
    text = "[SABİT BİLGİLER — her turda geçerli]\n" + "\n".join(out)
    try:
        from memory import retrieval

        card = retrieval.profile_card()
        if card:
            text += "\n\n" + card
    except Exception:  # noqa: BLE001 — no profile store (unit setups): no card
        _swallowed()
    try:   # her impressions of him (they shape how she treats him): static, they change rarely
        from core.mind import rapport

        imp = rapport.prompt_line(requests=False)
        if imp:
            text += "\n\n" + imp
    except Exception:  # noqa: BLE001
        _swallowed()
    return text


# ---------------------------------------------------------------- per-turn block
def _cap_tail(text: str, cap: int) -> str:
    """`text` (header line + lines, oldest first) cut to `cap` characters keeping the header and the NEWEST lines."""
    if len(text) <= cap:
        return text
    head, _nl, rest = text.partition("\n")
    keep: list[str] = []
    room = cap - len(head) - 1
    for ln in reversed(rest.splitlines()):
        if len(ln) + 1 > room:
            break
        keep.append(ln)
        room -= len(ln) + 1
    return head + "\n" + "\n".join(reversed(keep)) if keep else ""


def _screen_section() -> str:
    """Item 2: what is on screen now (the screen-state authority's line, never cut) or, without one, the foreground title."""
    from core import brain_context as bc
    from perception import screen_state

    line = screen_state.prompt_line()
    bc._dis_veri_izi("ekran_durumu", line)
    if line:
        return line
    try:   # no screen authority yet: the title only, said as a title (she has not seen the screen)
        from tools.window_state import foreground_title

        title = str(foreground_title() or "")[:120]
    except Exception:  # noqa: BLE001
        _swallowed()
        title = ""
    if title:
        return (f"[EKRAN] Ön plandaki pencerenin başlığı «{title}» (yalnız başlık; ekranın içini görmedin, görmek için "
                "bakman gerekir).")
    return ""


def _presence_section(screen_known: bool) -> str:
    """Item 3 [ORTAM]: what Eray is doing, whether he is at the machine, what she overheard that was not said to her."""
    lines: list[str] = []
    try:
        from core.mind import initiative

        d = initiative.describe()
        title = f" ({str(d['title'])[:60]})" if d.get("title") and not screen_known else ""
        lines.append(f"- Eray şu an: {d['activity']}{title}")
    except Exception:  # noqa: BLE001
        _swallowed()
    try:
        from core import presence

        pl = presence.prompt_line()
        if pl:
            lines.append(pl)
    except Exception:  # noqa: BLE001
        _swallowed()
    try:   # who may hear him besides her (a call sensed from the audio sessions, a person he named): a fact she weighs
        from core.presence import company

        with_him = company.fact_line()
        if with_him:
            lines.append(with_him)
    except Exception:  # noqa: BLE001
        _swallowed()
    try:   # words she heard that were not said to her (a guest, a call, Eray to himself): a fact, never a request
        from core.understanding import overheard

        beside = overheard.fact_line()
        if beside:
            lines.append(beside)
    except Exception:  # noqa: BLE001
        _swallowed()
    return "[ORTAM]\n" + "\n".join(lines) if lines else ""


def _holds_section() -> str:
    try:
        from core.mind import rapport

        return "\n".join(rapport.standing_lines(short=True))
    except Exception:  # noqa: BLE001 — a fact source never breaks a turn
        _swallowed()
        return ""


def _last_conversation(jarvis) -> list[str]:
    """Item 9: the bounded, dated digest of the latest conversation (stance, scope, changes and uncertainty kept whole;
    no separate pointer repeating it), and the gist's tail only while this session is young."""
    out: list[str] = []
    try:
        from memory.sessions import SESSION_DIGEST_MAX, format_session_context

        digest = format_session_context(1, max_chars=SESSION_DIGEST_MAX)
        if digest:
            out.append(digest)
    except Exception:  # noqa: BLE001
        _swallowed()
    try:   # the gist's only unique value is the tail from before a restart (same rule as the full block)
        from core.memory_gist import _SNIPPET_LINES, snippet as _gist
        from memory.database import get_history

        _min_id = getattr(jarvis, "_session_min_id", None)
        if _min_id is None or len(get_history(limit=_SNIPPET_LINES, min_id=_min_id)) < _SNIPPET_LINES:
            g = _gist()
            if g:
                out.append(_cap_tail(g, GIST_MAX))
    except Exception:  # noqa: BLE001
        _swallowed()
    return out


def memory_fact(anlam) -> str:
    """The plan-time reroute of a memory-only request to this chat lane (`lane.lean_recall`) drops the tool lane's family hint, so the
    block states it as a fact: a look-up is her pull hands; keeping something in mind or forgetting a record is a write, which only
    `need_hands` opens, and 'kept in mind' is said only on a recorded write. '' when the reading names no memory work."""
    if anlam is None:
        return ""
    try:
        from core.understanding.capabilities import CATALOG, plan_for

        plan = plan_for(anlam)
        if plan is None or "bellek" not in plan.families:
            return ""
        return ("[BELLEK İŞİ] Anlama bu sözü belleğinle ilgili okudu. Geçmişe ya da bir ayrıntıya bakmak için kayıtlarına bakma "
                "araçların bu turda hemen çalışır; bir şeyi aklında tutmak ya da tek bir kaydı unutmak yazmaktır, onu yalnız "
                "`need_hands` açar. " + CATALOG["bellek"].ipucu)
    except Exception:  # noqa: BLE001 - a fact source never breaks a turn
        _swallowed()
        return ""


def channel_fact(voice_mode: bool, anlam_box=None) -> str:
    source = (anlam_box or {}).get("input_source")
    spoken = source == "voice" if source in ("voice", "yazi") else voice_mode
    return ("Eray sesli konuşuyor. Sözlerinin dökümü ve varsa ses düzeyi gözlemi elinde. "
            "Tonlaması bilinmiyor." if spoken else "Girdi: yazılı mesaj.")


def inner_state() -> list[str]:
    """Read the same live sources as durumum. No journal scan, mutation or new model call."""
    from core.mind import private_voice, self_loop, will

    lines: list[str] = []
    try:
        # 'at' changes when a desire is refreshed. It is not a creation date.
        import time

        for wish in will.view():
            status = {"muzakere": "konuşuluyor", "onerildi": "önerdin",
                      "ertelendi": "ertelendi"}.get(wish["durum"], "içinden geçti")
            if wish.get("reddedildi"):
                status += ", reddedildi"
            stamp = wish.get("ilk_kayit")
            if stamp:
                status += time.strftime(", ilk kayıt %d.%m.%Y %H:%M", time.localtime(stamp))
            elif wish.get("at"):
                status += time.strftime(", son güncelleme %d.%m.%Y %H:%M", time.localtime(wish["at"]))
            line = f"- Etkin isteğin ({status}): «{wish['metin']}»"
            if len("\n".join([*lines, line])) > will.BOLUM_SINIRI:
                lines.append("- Diğer istekler kısa görünüme sığmadı.")
                break
            lines.append(line)
    except (OSError, KeyError, ValueError, TypeError, OverflowError):
        _swallowed()
    try:
        lines.extend(private_voice.prompt_lines())
    except (OSError, KeyError, ValueError, TypeError):
        _swallowed()
    try:
        act = self_loop.prompt_line()
        if act:
            lines.append(act)
    except (OSError, KeyError, ValueError, TypeError):
        _swallowed()
    return ["[Şu anki izler, talimat veya geçmişin tamamı değil]\n" + "\n".join(lines)] if lines else []


def build(jarvis, message, *, voice_mode, memory_context, interrupted_context, anlam_box=None, head=(), reading=True, tool=False) -> list[str]:
    """The lean per-turn block as sections (the caller joins them with a blank line). Protected from the budget cut: the
    presence section, the holds, the screen line, and `head` (the tool lane's own facts, `tool_head`). [SOHBET AKIŞI] precedes any source reading
    and is never cut. `reading` False: the caller adds the reading of the sentence itself (the tool lane does). `tool`: the tool lane's memory text."""
    from core import brain_context as bc
    from core import config as _cfg

    sections: list[str] = list(head)
    protect: list[str] = list(head)

    sections.append(bc._now_context())                                                        # 1
    if not tool or (anlam_box or {}).get("input_source"):
        sections.append(channel_fact(voice_mode, anlam_box))
    # Speculative chat starts before the reading. A screen request escalates and
    # rebuilds with the current evidence in build_tool. Don't prime small talk
    # with window titles, including the duplicate in initiative.describe().
    watching = bc.watch_context()
    meaning = anlam_box.get("anlam") if anlam_box and anlam_box["ev"].is_set() else None
    chat_only = (not tool and not watching and anlam_box is not None
                 and (meaning is None or (getattr(meaning, "kime", "") == "lucy"
                                         and not getattr(meaning, "hedefler", ()))))
    screen = "" if chat_only else _screen_section()                                          # 2
    if screen:
        sections.append(screen)
        protect.append(screen)
    ortam = _presence_section(chat_only or bool(screen))                                      # 3
    if ortam:
        sections.append(ortam)
        protect.append(ortam)
    source_reading = ""
    try:   # 4: this sentence's reading, when the understanding has arrived (a non-lucy addressee is stated as a fact too)
        if reading and anlam_box is not None and anlam_box["ev"].is_set():
            from core.understanding import turn_facts

            read_line = turn_facts.meaning_line(anlam_box.get("anlam"), lean=True)
            if read_line:
                if anlam_box.get("input_source") == "yazi" or turn_facts.source_reading(anlam_box.get("anlam")):
                    source_reading = read_line
                else:
                    sections.append(read_line)
            mem_fact = memory_fact(anlam_box.get("anlam"))
            if mem_fact:
                sections.append(mem_fact)
    except Exception:  # noqa: BLE001
        _swallowed()
    try:                                                                                      # 5, 6
        from core import consciousness

        own = consciousness.lean_lines()
        if own:
            sections.append("\n".join(own))
    except Exception:  # noqa: BLE001
        _swallowed()
    sections.extend(inner_state())
    holds = _holds_section()                                                                  # 7
    if holds:
        sections.append(holds)
        protect.append(holds)
    if memory_context:                                                                        # 8
        try:
            from memory import retrieval

            mem = retrieval.take_lean(message, tool)
            if mem:
                sections.append(mem)
        except Exception:  # noqa: BLE001
            _swallowed()
    sections.extend(_last_conversation(jarvis))                                               # 9

    # 10: only when non-empty
    try:
        from core.nervous_system import consciousness as _ns

        fails = _ns.failures_line()
        if fails:
            sections.append(fails)
    except Exception:  # noqa: BLE001
        _swallowed()
    tlist: list = []
    missions = ""
    task_index = None
    try:
        tlist = bc.task_records(jarvis)
        missions = bc.mission_records_context(3)
        tasks_block = bc.combine_task_blocks(bc.background_tasks_context(tlist, 3), missions)
    except Exception:  # noqa: BLE001
        _swallowed()
        tasks_block = ""
    if tasks_block:
        task_index = len(sections)
        sections.append(tasks_block)
    for piece in (bc.jobs_context(jarvis, 3), bc.interrupted_line(interrupted_context), watching):
        if piece:
            sections.append(piece)
    try:   # what the microphone heard and the understanding read (third-party words stay traced, as in the full block)
        from core.understanding import overheard, turn_facts

        for piece in (turn_facts.hearing_for(message, anlam_box), turn_facts.unread_line(message)):
            if piece:
                sections.append(piece)
        bc._dis_veri_izi("duyulan_ses", overheard.quoted_texts(), kapsam=True)
        bc._dis_veri_izi("duyulan_ses", overheard.texts(), kapsam=False)
        bc._dis_veri_izi("duyulan_ses", turn_facts.unread_texts(), kapsam=True)
    except Exception:  # noqa: BLE001
        _swallowed()
    for piece in (bc.watch_audio(), bc.avoid_line()):
        if piece:
            sections.append(piece)

    flow = bc.flow_note(jarvis)                                                               # 11
    if flow:
        sections.append(flow)
        protect.append(flow)
    # Keep the current question's interpretation separate from older summaries and job records.
    if source_reading:
        sections.append(source_reading)
        protect.append(source_reading)
    try:
        before = sum(len(s) for s in sections)
        lean_budget = _cfg.get("prompt.lean_budget_chars")
        section_cap = _cfg.get("prompt.section_cap_chars")
        budget = lean_budget - 2 * max(0, len(sections) - 1)
        fitted, cut = bc._fit_budget(sections, budget, section_cap, protect=tuple(protect))
        # The compact active-task summary exists only when the normal output was really cut. On a cut, keep every
        # active task (id, status, short title) and the mission record whole, then spend what is left on full details.
        if task_index is not None and fitted[task_index] != sections[task_index]:
            active = bc.active_tasks_summary(tlist)
            recent = bc.recent_tasks_context(tlist, 3)
            replacement, new_protect = [], list(protect)
            for part, protected in ((active, True), (recent, False), (missions, True)):
                if part:
                    replacement.append(part)
                    if protected:
                        new_protect.append(part)
            if replacement:
                new_sections = sections[:task_index] + replacement + sections[task_index + 1:]
                new_budget = lean_budget - 2 * max(0, len(new_sections) - 1)
                fitted, cut = bc._fit_budget(new_sections, new_budget, section_cap, protect=tuple(new_protect))
        sections = fitted
        if cut:
            from core.system_log import system_log

            system_log("info", "prompt", f"yalın bağlam {before} → {sum(len(s) for s in sections)} karakter "
                                         f"({cut} bölüm kısaltıldı)")
    except Exception:  # noqa: BLE001
        _swallowed()
    return sections


# ---------------------------------------------------------------- tool lane
def tool_head(jarvis, message, *, voice_mode, routed_query) -> list[str]:
    """What the tool lane needs beside the lean block (design: every tool round re-sent the full 17k block): the runtime summary, her
    habits (default browser...), the past-experience hint, the saved skills, the spoken-answer note and the cleaned intent. The plan's
    family hint and the turn's control facts are added by the brain after the build, as before."""
    from core import brain_context as bc

    out: list[str] = []
    try:
        out.append(bc.get_runtime_summary(jarvis.available_tools))
        out.append(bc.format_self_awareness_context(message, jarvis.available_tools))
    except Exception as error:  # noqa: BLE001 — a fact source never breaks a turn
        print(f"LUCY ÖZ FARKINDALIK UYARISI > {error}")
    try:
        from core import preferences

        line = preferences.summary_line()
        out.append(f"[ALIŞKANLIKLAR] {line}" if line else "")
    except Exception:  # noqa: BLE001
        _swallowed()
    try:
        out.append(bc.format_skills_context(message))
    except Exception:  # noqa: BLE001
        _swallowed()
    if voice_mode:   # the tool lane's answer comes after long tool results: the spoken form is said next to it too
        out.append(bc.VOICE_TOOL_ANSWER_NOTE)
    if routed_query and routed_query != message.strip():
        out.append(f"[NİYET İPUCU]: Temiz görev/arama odağı -> {routed_query}")
    return [x for x in out if x]


def build_tool(jarvis, message, *, voice_mode, memory_context, interrupted_context, routed_query, anlam_box=None) -> list[str]:
    """The tool lane's lean per-turn block: the chat lane's lean block (time, screen, presence, body, holds, top records, last
    conversation pointer, open jobs and tasks, failures, [SOHBET AKIŞI]) plus `tool_head`. The sentence's reading is the brain's
    to add (`reading=False`). Memories, diary, state and past sessions are her read hands (`memory_lookup`, `hatirla`, `durumum`)."""
    return build(jarvis, message, voice_mode=voice_mode, memory_context=memory_context, interrupted_context=interrupted_context,
                 head=tool_head(jarvis, message, voice_mode=voice_mode, routed_query=routed_query), reading=False,
                 tool=True, anlam_box=anlam_box)
