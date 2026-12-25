"""Spekülatif sohbet akışının şerit kapısı (ADR-043 A3b; plan §6D).

Sesli turda anlama (~1,6 sn) beyinle PARALEL çalışır. Anlam hazır değilken beyin turu sohbet şeridinde akmaya başlar
(sohbet turunda ek gecikme yok). Bu kapı akışın cümle sarmalayıcısıdır:
- Anlam gelir ve araç / iş yönetimi gerektirirse akış hiçbir cümle söylenmeden kesilir (`escalate`); beyin aynı turu
  araç şeridinde sürdürür.
- Anlam sohbet derse ilk cümle anlamı bekledikten sonra geçer; şerit dinleyiciye bir kez bildirilir (`on_final`).
  Dinleyici turu iptal ederse (söz Lucy'ye değil, yalnız geri bildirim…) hiçbir şey söylenmez (`cancelled`).
- Anlam süresinde gelmezse sohbet sürer (geçici); anlam sonradan iş derse `settle()` / `tripped` turu araç şeridine
  taşır. Şerit kararı yalnız anlamdan gelir: eskiden içteki bir kelime kapısı (`ClaimGate`) cümledeki "açıldı" gibi bir
  sözcükle şeridi çeviriyordu; 2026-11-30'da kaldırıldı (ADR-043). Sohbet şeridinde elin olmadığını model istemi söyler.
Kapı karar vermez; kararı `plan_fn` (yetenek kataloğu) verir. Durum yazmaz.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Callable, Iterator

from core.jarvis_log import swallowed as _swallowed

SETTLE_WAIT_SEC = 8.0   # end of a chat stream whose lane is still provisional: longest wait for the understanding


class OpenGate:
    """Sentence sink of a chat-lane turn whose lane is already settled (understanding said chat, or the caller gave the
    route). It only forwards: it never cuts the stream and never changes the lane. `tripped` is the stream-stop flag
    `_stream_completion` and `brain.ask` read from every gate; for this one it is always False."""

    tripped = False
    hands_requested = False   # she called the chat lane's `need_hands` escape (core/turn/chat_escape.py)
    pulled = 0                # look-ups she ran inline this turn (core/turn/pull.stream notes them)
    pull_calls = None         # the look-up call being assembled by the running stream round (core/turn/pull.Calls)

    def __init__(self, on_sentence: Callable[[str], None]):
        self._on_sentence = on_sentence
        self.passed = 0
        self.said: list[str] = []   # every sentence handed to the speaker this turn (`said_text`)

    def __call__(self, sentence: str) -> None:
        self._on_sentence(sentence)
        self.passed += 1
        self.said.append(sentence)

    def prefetch(self, sentence: str) -> None:
        """A sentence held by the `LaneGate` around this sink: let the sink buy its voice early (never speaks)."""
        fn = getattr(self._on_sentence, "prefetch", None)
        if callable(fn):
            fn(sentence)


class LaneGate:
    def __init__(self, inner: Callable[[str], None], anlam_box: dict, *, deadline: float,
                 plan_fn: Callable, on_final: Callable[[str], bool] | None = None):
        self._inner = inner
        self._box = anlam_box
        self._deadline = self.source_deadline = deadline
        self._plan_fn = plan_fn
        self._on_final = on_final
        self.decided = False
        self.plan = None
        self.lane = "chat"
        self.escalate = False
        self.cancelled = False
        self.hands_requested = False   # she called the chat lane's `need_hands` escape (core/turn/chat_escape.py)
        self.passed = 0
        self.said: list[str] = []   # every sentence handed on to the speaker this turn (`said_text`)
        self.pulled = 0             # look-ups she ran inline this turn (core/turn/pull.stream)
        self.pull_calls = None      # the look-up call the running stream round is assembling (core/turn/pull.Calls)
        from core.turn import verdict as _verdict

        self._verdict = _verdict.of(anlam_box)   # lean: the turn's one verdict (core/turn/verdict.py); None = today's waits
        self.effort = ""       # level the running stream was asked for (core/turn/effort.py); "" = unknown
        self._rethink: str | None = None   # chat lane, understanding wants more thought: redo the unspoken stream at this level
        self.provider = None
        self.same_effort = False
        self.view = None
        self.stop_event = None
        self.source_context: str | None = None
        self.refresh = ""
        self._source_refresh = False   # refresh came from a real source reading (not only a late hearing correction)
        self._late = False   # the deadline passed with no understanding: chat was only PROVISIONAL (see _resolve)

    def _answering(self) -> bool:
        """She is already answering inline: a sentence went to the speaker, or a look-up is running / ran (lean)."""
        calls = self.pull_calls
        return bool(self.passed or self.pulled or (calls is not None and getattr(calls, "started", False)))

    def _takes_over(self) -> bool:
        """The verdict's lane is not chat: does it take this turn over? Off the lean path always (today's rule). Lean: a
        request that needs a hand the chat lane cannot offer inline always does; a recall she is answering from her own
        look-ups does not (the redo of her inline answer in the tool lane was the slice-2 smoke's bug; `core/turn/verdict.py`)."""
        if self._verdict is None:
            return True
        from core.turn import verdict as _verdict

        return _verdict.needs_hands(self.plan, self._answering())

    def _resolve(self, wait: bool) -> None:
        if self.stop_event is not None and self.stop_event.is_set():
            return
        late = self._late
        if self.decided and not late:
            return
        ev = self._box["ev"]
        if not ev.is_set():
            if not wait or late:
                return
            while not ev.is_set():
                if self.stop_event is not None and self.stop_event.is_set():
                    return
                deadline = self.source_deadline if self.source_context is not None else self._deadline
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                ev.wait(min(left, 0.05) if self.stop_event is not None else left)
        anlam = self._box.get("anlam") if ev.is_set() else None
        self.plan = self._plan_fn(anlam) if anlam is not None else None
        self.lane = self.plan.lane if self.plan is not None else "chat"
        if late:
            # Understanding arrived AFTER the deadline let the chat stream start (it takes 3-4 s now; the wait is 3 s).
            # What was said stays said, but work that was asked for is never left as a tool-less chat answer
            # (19:30 / 19:31 on 2026-11-29: "Bunu hemen yazıyorum" and nothing done): escalate, the brain continues
            # the same turn in the tool lane. A chat verdict changes nothing (the listener already had its answer).
            self._late = False
            if self.lane != "chat":
                if self._takes_over():
                    self.escalate = True
                else:
                    self.lane = "chat"   # lean: she is answering inline; the turn stays hers (`need_hands` is her way to hands)
            return
        self.decided = True
        self._late = not ev.is_set()   # timed out: provisional chat, re-read when the understanding lands
        if self._late and self._verdict is not None:
            self._verdict.note_late()   # the turn's one late flag (the loop's `_late_verdict` / `_late_unclear` read it)
        if self.lane != "chat" and not self._takes_over():
            self.lane = "chat"       # lean: a recall she is already answering from her own look-ups
        if self.lane != "chat":
            self.escalate = True     # araç şeridini beyin bildirir (geçişten sonra)
            return
        if self._on_final is not None and self._on_final("chat") is False:
            self.cancelled = True
            return
        if (self.source_context is not None and not self._answering() and not self.hands_requested
                and ev.is_set() and getattr(anlam, "kime", "") == "lucy"):
            from core.understanding import turn_facts

            source = turn_facts.source_reading(anlam)
            # A similar quote in old memory does not prove this turn used the new source.
            provisional = self.view is not None and not self.view.settled
            fresh = bool(source and (provisional or source not in self.source_context))
            refresh = turn_facts.meaning_line(anlam) if fresh else ""
            self._source_refresh = bool(refresh)
            update = self._box.get("job_update")
            if update and (provisional or update not in self.source_context):
                refresh = "\n".join(part for part in (refresh, update) if part)
            hearing = self._box.get("hearing_line")
            if isinstance(hearing, str) and hearing and self._box.get("input_source") != "yazi" and (
                    provisional or hearing not in self.source_context):
                refresh = "\n".join(part for part in (refresh, hearing) if part)
            if refresh:
                self.refresh = refresh
        if self.effort and anlam is not None and not self._answering() and not self.hands_requested:
            from core.turn import effort as _effort
            self._rethink = _effort.rethink(anlam, self.effort)
            if self._rethink and not self.refresh and self.provider is not None:
                from core.llm_gateway import same_chat_effort

                if same_chat_effort(self.provider.provider, self.effort, self._rethink):
                    self.same_effort = True
                    self._rethink = None

    def _prefetch(self, sentence: str) -> None:
        """Latency only (ADR-043 intact): the first sentence waits here for the understanding's verdict; its clip is
        synthesized meanwhile and is heard only if the verdict releases the same sentence. No decision is made here."""
        fn = getattr(self._inner, "prefetch", None)
        if not callable(fn):
            return
        try:
            fn(sentence)
        except Exception:  # noqa: BLE001 - a speed-up never stops the turn
            from core.jarvis_log import swallowed

            swallowed()

    def take_rethink(self) -> str | None:
        """The level to redo the stream at (once), or None. Clears the trip it caused."""
        level, self._rethink = self._rethink, None
        if level:
            self.effort = level
        return level

    def settle(self, timeout: float = SETTLE_WAIT_SEC) -> None:
        """The chat stream is over. If the lane is still only provisional (understanding was late) or undecided, wait for
        the understanding (bounded; it releases its box even when it fails) and resolve now: work that was asked for
        must not end as a chat answer. Costs nothing on the usual turn (already decided by the first sentence)."""
        if self.decided and not self._late:
            return
        if self.stop_event is not None and self.stop_event.is_set():
            return
        ev = self._box["ev"]
        if not ev.is_set():
            if self.source_context is not None:
                while not ev.is_set():
                    if self.stop_event is not None and self.stop_event.is_set():
                        return
                    left = self.source_deadline - time.monotonic()
                    if left <= 0:
                        break
                    ev.wait(min(left, 0.05) if self.stop_event is not None else left)
            elif self._verdict is not None:
                self._verdict.wait_settle(timeout)   # lean: what is left of the turn's one settle horizon, not a fresh timer
            else:
                ev.wait(timeout)
        if ev.is_set():
            self._resolve(wait=False)

    @property
    def tripped(self) -> bool:
        """Akış kesilmeli mi? (`_stream_completion` her parçada bakar.) Anlam geldiyse hemen karar verilir."""
        if self.stop_event is not None and self.stop_event.is_set():
            return True
        if (not self.decided or self._late) and self._box["ev"].is_set():
            self._resolve(wait=False)
        return self.escalate or self.cancelled or bool(self._rethink or self.refresh) \
            or bool(getattr(self._inner, "tripped", False))

    def __call__(self, sentence: str) -> None:
        if self.tripped:
            return
        if not self.decided and not self._box["ev"].is_set():
            self._prefetch(sentence)   # held for the verdict: its voice is bought meanwhile (played only if released)
        self._resolve(wait=True)
        if self.stop_event is not None and self.stop_event.is_set():
            return
        if self.escalate or self.cancelled or self._rethink or self.refresh:
            return
        self._inner(sentence)
        if not getattr(self._inner, "tripped", False):
            self.passed += 1
            self.said.append(sentence)


def spoken_chat(brain, messages, idx, gate, cancel_event, cancelled, question, *, lean, drafting, view=None):
    """Refresh a still-unspoken draft once when its source arrived after context assembly."""
    from core.brain_prompt import _put_dynamic, _set_effort
    from core.llm_gateway import observe_chat_provider
    from core.turn import effort, pull, telemetry, voice_draft

    def stream():
        if drafting:
            with telemetry.span("voice_draft"):
                return voice_draft.stream(brain, messages, gate, cancel_event)
        if lean:
            return pull.stream(brain, messages, gate, cancel_event, question), None
        return brain._stream_completion(messages, gate, cancel_event), None

    with observe_chat_provider() as provider:
        if isinstance(gate, (OpenGate, LaneGate)):
            gate.view = view
            gate.dynamic_index = idx
        if isinstance(gate, LaneGate):
            gate.source_context = messages[idx].get("content", "")
            gate.stop_event = cancel_event
            gate.provider = provider
        answer, draft = stream()
    if isinstance(gate, LaneGate) and not gate.decided and not cancelled():
        gate.settle()
    level = gate.take_rethink() if hasattr(gate, "take_rethink") else None
    refresh = getattr(gate, "refresh", "")
    refused = (draft is not None and pull.refused(draft)) or getattr(gate, "refused", False)
    if refused:
        gate.refused = True
    if view is not None and isinstance(gate, LaneGate):
        reason = ("cancel" if cancelled() or gate.cancelled else "refused" if refused else "tool" if gate.escalate
                  or gate.hands_requested else "job_update" if refresh and gate._box.get("job_update")
                  else "source" if gate._source_refresh else "hearing" if refresh
                  else "effort" if level else "same_effort" if gate.same_effort else "keep")
        view.resolution(reason)
    if ((level or refresh) and not refused and not cancelled() and not gate.cancelled and not gate.escalate
            and not (draft is not None and gate.hands_requested)):
        # A discarded stream cannot send its proposed call into the fresh one.
        gate.hands_requested = False
        content = view.sync("refresh") if view is not None else gate.source_context
        if refresh:
            level = effort.at_least(level or messages[idx].get(effort.MARK, "low"), "high")
            gate.refresh = ""
            if view is None:
                content += "\n\n" + refresh
            if lean and getattr(gate, "_source_refresh", False) and not gate._box.get("job_update"):
                content += "\nBu cevapta henüz bir yazma işlemi olmadı. Konuşmadaki düzeltme yalnızca anlamı değiştirir. İşlem sorulmadıkça konunun kendisinde kal."
        _put_dynamic(messages, idx, content)
        if level:
            _set_effort(messages, idx, level)
        answer, draft = stream()
        if draft is not None and pull.refused(draft):
            gate.refused = True
    return answer, draft


def said_text(gate) -> str:
    """What this turn's sentence gate really handed to the speaker (a joined string, "" = nothing). The record of what
    she said aloud, whichever way the turn ends (chat answer, tool-lane switch, early return)."""
    return " ".join(str(s) for s in (getattr(gate, "said", None) or []) if str(s).strip())


SPEAK_WAIT_SEC = 3.0   # sesli tur: ilk cümle anlamı en fazla bu kadar bekler (ses döngüsünün kapısıyla aynı)
TEXT_WAIT_SEC = 4.0    # akışsız yol (yazılı/telefon): şerit kararı için anlam en fazla bu kadar beklenir


def preparation_wait(box, *, streaming):
    """The desktop streams to a sentence callback even for text. Use the input door, not playback.

    The desktop's first sentence already waits for source resolution. Spend the same
    interval before dispatch so that a late reading need not discard a paid draft.
    A caller without the shared verdict keeps the original text window.
    """
    if not streaming:
        return TEXT_WAIT_SEC
    if not box or box.get("input_source") != "yazi":
        return 0.0
    start = box.get("started_at")
    now = time.monotonic()
    elapsed = max(0.0, now - start) if isinstance(start, (int, float)) else 0.0
    one = box.get("verdict")
    if one is not None:
        return max(0.0, min(SETTLE_WAIT_SEC - elapsed, one.settle_deadline - now))
    return max(0.0, TEXT_WAIT_SEC - elapsed)


def _asked_for_work(anlam) -> bool:
    """A turn addressed to Lucy that carries a job control which did not happen (structure of the Anlam + what
    `apply_changes` really got; no words)."""
    from core.turn.interruption import unmet_controls
    from core.understanding.turn import decide_turn

    return decide_turn(anlam) == "cevap" and bool(unmet_controls(anlam))


def _bare_continue(anlam) -> bool:
    """«devam et» addressed to Lucy with no job named (the speech-resume reading, `decide_turn` == "devam", reaches a
    plan only when there was nothing cut off to resume)."""
    from core.understanding.turn import decide_turn

    return anlam is not None and decide_turn(anlam) == "devam"


def turn_plan(anlam, peek: bool = False):
    """Anlamdan tur planı: yetenek kataloğu + açık işin devamı (Lucy'nin netleştirme sorusu cevaplandıysa; işin
    defter kimliği planda taşınır). `peek`: yan etkisiz bakış (soru kapanmaz; yazılı modun şerit seçimi)."""
    from core.mind import commitments
    from core.understanding.capabilities import (control_plan, followup_plan, plan_for, resume_choice_plan,
                                                  resume_plan)

    base = plan_for(anlam)
    follow = commitments.followup_for(anlam, peek=peek) if base is not None else None
    if follow is None:
        if base is not None and base.lane == "chat" and _asked_for_work(anlam):
            # Eray's job control (devam_et / oncele / beklet) that the task engine did not do. The chat lane has no
            # hands and its hint never reaches the brain, so it must not be the lane that answers: carry the job on
            # as a real work turn (same ledger item), or report the truth from the tool lane.
            from core.turn.interruption import resume_item

            item = resume_item(anlam)
            return resume_plan(item) if item is not None else (control_plan(anlam) or base)
        if base is not None and base.lane == "chat" and _bare_continue(anlam):
            # «devam et» with no job named and nothing of hers cut off (else the voice loop never asks for a plan):
            # the open jobs are the referent. One -> that job; several -> a work turn that decides or asks.
            jobs = commitments.resumable_jobs()
            if len(jobs) == 1:
                return resume_plan(jobs[0])
            if jobs:
                return resume_choice_plan(jobs)
        return lean_recall(base, anlam)
    return followup_plan(str(follow.get("goal") or ""), str(follow.get("ek") or ""), base,
                         job_id=str(follow.get("id") or ""), kanal=str(follow.get("kanal") or ""))


def lean_recall(base, anlam):
    """`prompt.lean`: a plan whose only work is the memory family ("what did we do yesterday", "keep this in mind") is a chat-lane turn:
    her look-up hands (`core/turn/pull.py`) answer a recall inline, and a write (`remember_fact`, forgetting one record) is one
    `need_hands` away, which opens the full tool lane with the family hint and scope kept (the plan keeps its families). The
    plan stays on the tool lane when the work is anything else, or carries a start order, a job control, a held-drop question or
    a follow-up. Structure only (no word of his sentence decides); off = the plan as it was."""
    if base is None or base.lane != "tool" or tuple(base.families) != ("bellek",) or base.continuing or base.prefetch or base.order:
        return base
    try:
        from core.turn import lean_context
        if not lean_context.enabled():
            return base
        from core.understanding.capabilities import _control_hints, _order_hints
        from core.understanding.turn import held_drop
        if _control_hints(anlam) or _order_hints(anlam) or held_drop(anlam):
            return base
        import dataclasses
        return dataclasses.replace(base, lane="chat")
    except Exception:  # noqa: BLE001 - a plan refinement never breaks a turn: the tool lane stays
        _swallowed()
        return base


def _peek_plan(anlam):
    """The stream gate's plan: a pending clarification is only LOOKED at here (it may be resolved from the stream thread, even
    after the chat line was spoken, and the turn can still end without proceeding); `consume_followup` closes it when the turn
    really goes on (review T6, other 1)."""
    return turn_plan(anlam, peek=True)


def consume_followup(plan, anlam) -> None:
    """The turn that answers a pending clarification really proceeds (the lane listener accepted it): the question closes now
    (`commitments.followup_for` with `peek=False`). A plan that is no follow-up changes nothing."""
    if anlam is None or plan is None or not getattr(plan, "continuing", False):
        return
    from core.mind import commitments

    commitments.followup_for(anlam)


def note_followup_door(plan) -> None:
    """A follow-up turn (the answer to a clarification) continues the FIRST request: it runs under the stricter of its own
    door (`eray_turn` read it from the answer's words, "evet" by voice) and the door the first request came in by. An HTTP /
    phone request answered by voice must not shed the HTTP door's core-write block (review S1). The box is the calling
    thread's own (the turn's brain thread)."""
    door = str(getattr(plan, "kanal", "") or "")
    if not door:
        return
    from core.turn import provenance

    provenance.raise_door(door)


def wrap_speculative(gate, plan, anlam_box, on_lane):
    """Plan spekülatifse (anlam henüz yok) akış kapısını `LaneGate` ile sarar; değilse kapı aynen döner."""
    if anlam_box is None or not getattr(plan, "speculative", False):
        return gate
    t0 = time.monotonic() - float(getattr(plan, "secs", 0.0) or 0.0)
    from core.turn import verdict as _verdict

    one = _verdict.of(anlam_box)   # the horizon starts with understanding
    # Wait inside the existing settle window, never start a second clock for a late first sentence.
    deadline = one.speak_deadline if one is not None else t0 + SPEAK_WAIT_SEC
    wrapped = LaneGate(gate, anlam_box, deadline=deadline, plan_fn=_peek_plan, on_final=on_lane)
    wrapped.source_deadline = one.settle_deadline if one is not None else t0 + SETTLE_WAIT_SEC
    return wrapped


def escalated_plan(plan, gate):
    """Sohbet akışı araç şeridine geçti (anlam araç dedi): tur planı da güncellenir.
    Görev defteri işi bu plandan açar (`start_agent_audit` → `commitments.begin`; devam edilen işin kimliği
    `capability.job_id`); eskiden spekülatif sohbet planı kalıyordu ve tırmanan sesli araç turları deftere yazılmıyordu."""
    import dataclasses

    cap = gate.plan if getattr(gate, "escalate", False) and getattr(gate, "plan", None) is not None else None
    notes = tuple(plan.notes)
    if cap is not None and cap.continuing:
        notes += (f"açık işin devamı: {cap.query[:60]}",)
    return dataclasses.replace(plan, lane=cap.lane if cap is not None else "tool", speculative=False,
                               capability=cap if cap is not None else plan.capability, notes=notes)


@contextmanager
def commit_on_error(gate, commit_user: Callable[[], None], text: str = "") -> Iterator[None]:
    """Sohbet akışını sarar. Sağlayıcı hata verirse (düşme, zaman aşımı, kaçak döngü sigortası) ve kapı sözü iptal
    etmediyse söz Lucy'yeydi: spekülatif turda da geçmişe/öğrenmeye yazılır (hata avı Y2-3; eskiden kayboluyordu,
    "duydun mu?" dediğinde Lucy'nin kaydı yoktu). Hata çağırana aynen iletilir."""
    try:
        yield
    except BaseException:
        if _addressed_to_lucy(gate, text):
            commit_user()
        raise


def _addressed_to_lucy(gate, text: str = "") -> bool:
    """Hata yolunda söz Lucy'ye miydi? Tur 3 #4: sağlayıcı ilk cümleden önce düşerse spekülatif kapı henüz karar
    vermemiştir; anlam beklenir (kapının kendi süresiyle sınırlı). Karar YALNIZ `kime` + iptalden: anlam sözü başkasına
    sayıyorsa ya da dinleyici turu iptal ettiyse yazılmaz ("başkasına söylenen yazılmaz"); anlam süresinde gelmezse
    sohbet yolundaki gibi söz Lucy'ye sayılır. Tur 4 #1: tur planı (`plan_fn` → `commitments.followup_for`) burada
    ÇALIŞMAZ — başarısız tur Eray'ın netleştirme cevabını tüketmesin (soru açık kalır, tekrar edince iş sürer) ve plan
    hatası Lucy'ye söylenen sözü düşürmesin. Dinleyiciye (`on_final`, döngünün tur kararı; plan değil) bir kez sorulur."""
    if isinstance(gate, LaneGate):
        ev = gate._box["ev"]
        if not gate.decided and not ev.is_set():
            ev.wait(max(0.0, gate._deadline - time.monotonic()))
        if not gate.decided and not gate.cancelled and gate._on_final is not None:
            try:
                if gate._on_final("chat") is False:
                    gate.cancelled = True
            except Exception:  # noqa: BLE001 — dinleyici yanıt veremedi: karar `kime`den
                from core.jarvis_log import swallowed

                swallowed()
        anlam = gate._box.get("anlam") if ev.is_set() else None
        from core.turn import chat_escape

        if chat_escape.foreign_words(anlam, text):   # the same rule as the normal path's `_foreign`; the words' door: typed is hers (SF5)
            return False
    return not getattr(gate, "cancelled", False)


# The cancelled-turn MARK `ask` returns (`brain.CANCEL_LINE`): a marker for the ledger and the lane, never a sentence of
# hers. A readable bracket label so that, should it ever leak into a log, nobody mistakes it for something she said.
CANCEL_MARK = "[turn-cancelled]"


def tags_only(answer) -> bool:
    """Cevap yalnız etiketlerden mi oluşuyor ("[ifade: sakin]", "[SESSIZ]")? Lucy susmayı seçti: boş söz (D-3).
    Biçim işi (etiket temizliği), anlam yorumu değil."""
    from core.turn.display import visible

    text = str(answer or "")
    return bool(text.strip()) and not visible(text)


def tool_policy(message: str, capability, anlam_box) -> tuple[dict | None, bool]:
    """Turun araç İPUCU planı ve kaynağı: (plan, kelimeden_mi). Step 5 T8: plan asla araç listesini süzmez (her
    şerit aynı tam listeyi gönderir, §19A); yalnız geç ipucu mesajına (`tool_policy.hint_block`) ve anlamdan gelen ön
    çalıştırmaya (`prefetch`) kaynak olur. Anlamdan (A3b) → (plan, False); anlam alınamadıysa (None, False) (beyin
    kendisi anlar, kelime kuralı yok); anlam kutusu olmayan eski çağıranlar (Lucy'nin kendi metinleri) → kelime ipucu,
    (advice, True): kelime yolu hiçbir aracı çalıştırmaz (ön çalıştırma yok).

    Adım 4 köken: araç döngüsü bu noktadan, ilk araçtan önce başlar ve plan artık kesindir (sesli turda anlam beyinle
    paralel netleşir, tur başında yoktu). Kullanıcı turunun SAHİBİ iş parçacığında turun Eray yetkisine anlaşılan istek
    ve aileler eklenir (`provenance.understood`; Lucy'nin / kökensiz tura yetki eklenmez)."""
    if capability is not None:
        st = getattr(_TURN, "state", None)
        if st is not None and st["owner"] == threading.get_ident():
            from core.turn import provenance

            provenance.understood(str(getattr(capability, "query", "") or ""),
                                  tuple(getattr(capability, "families", ()) or ()))
        return capability.as_policy(), False
    if anlam_box is not None:
        return None, False
    from core import tool_policy as _tpol

    return _tpol.advice(message), True


# Bir kullanıcı turunun (beyin `ask`) görev defteri işi: tur başında açılır, `ask` dönünce bir kez kapanır. Beynin iç
# düzeltme turları (`_ask_impl` özyinelemesi) aynı işin parçasıdır: yeni iş açmaz, araç sonuçları bu işe sayılır.
# Tur 8 N1: tur durumu (`_TURN.state`) YALNIZ `ask` sarmalayıcısında kurulur (`begin_turn`). `ask`'sız iş parçacıkları
# (arka plan görevi, zamanlayıcı ve onların düzeltme turları) iş açmaz, süren kullanıcı işini düşürmez. Paralel araç
# havuzu turun durumunu taşır (`pooled`) ama sahibi değildir. `_OWNERS`: iş parçacığı → turun defter işi (tur kimliği).
_TURN = threading.local()
_OWNERS: dict[int, str] = {}
# The turn's FINAL answer once it is composed and saved but not yet spoken (live review 2026-12-08: saved 11:32:10, spoken
# 11:32:24): job tid -> the answer text. The one authority for "is her answer written?"; the live voice reads it from its
# own thread (`live_voice`), so it is keyed by the ledger job's task id, not kept in the thread-local turn state. Cleared
# by `end_turn`.
_COMPOSED: dict[str, str] = {}


def begin_turn() -> bool:
    """Kullanıcı turu (beyin `ask`) başladı: bu iş parçacığı turun sahibi olur. Aynı iş parçacığında iç içe `ask`
    (aynı tur) sahip değildir → False; `end_turn`'e `owner` olarak verilir."""
    if getattr(_TURN, "state", None) is not None:
        return False
    _TURN.state = {"owner": threading.get_ident(), "job_tid": "", "tids": []}
    return True


def in_user_turn() -> bool:
    """Bu iş parçacığı bir kullanıcı turunun (beyin `ask`, ya da onun paralel araç havuzu) içinde mi? Arka plan
    görevi / zamanlayıcı iş parçacıklarında False: oradaki araç çağrısı Eray'ın isteği sayılmaz."""
    return getattr(_TURN, "state", None) is not None


def current_task() -> str:
    """Use the turn carried into tool workers, including pooled calls."""
    return str((getattr(_TURN, "state", None) or {}).get("job_tid") or "")


def turn_task(thread) -> str:
    """O iş parçacığındaki kullanıcı turunun defter işinin tur kimliği ya da "". Araya giren söz süren işi kesilen
    turun KENDİ işinden bulur (`commitments.running_id(task_id)`), "en yeni çalışıyor" işinden değil."""
    ident = getattr(thread, "ident", None)
    return _OWNERS.get(ident, "") if ident is not None else ""


def mark_answer_composed(answer: str, tid: str | None = None) -> None:
    """The turn's final answer is written (called by the brain right before it saves it to the history). `tid`: the ledger
    job (default: the job of this thread's own user turn). A turn without a ledger job marks nothing: nobody asks about it."""
    st = getattr(_TURN, "state", None)
    key = str(tid if tid is not None else (st["job_tid"] if st is not None and st["owner"] == threading.get_ident() else ""))
    text = str(answer or "").strip()
    if key and text:
        _COMPOSED[key] = text


def composed_answer(tid: str) -> str:
    """The final answer text of the ledger job `tid` once it is composed and not yet closed ("" before / for no job)."""
    return _COMPOSED.get(str(tid or ""), "")


def cancel_set(args, kwargs) -> bool:
    """Tur iptal edildi mi: DURUM olarak (`cancel_event`, `_ask_impl`'in 4. konumsal argümanı), cevap metniyle değil.
    Tur 8 N2: denetim notu eklenince cevap `CANCEL_LINE`e eşit olmuyordu, durdurulan iş "yapıldı" yazılıyordu."""
    ev = kwargs.get("cancel_event", args[3] if len(args) > 3 else None)
    return bool(ev is not None and ev.is_set())


def pooled(fn, jarvis):
    """Paralel araç havuzu: havuz iş parçacığı turun denetim kimliğini ve kullanıcı turunu taşır (tur 8 N3: kimlik
    thread-local olduğundan havuzda boştu; araç sonuçları işe sayılmıyor, tur başında açılan iş siliniyordu). Havuz
    turun sahibi değildir: iş açmaz, turu kapatmaz. Tur 12 R12-2: dış içerik korumasının kutusu da taşınır (havuzda
    okunan web/dosya içeriği turun sonraki riskli yazmalarına onay sordurur). Adım 4: taşınan kutu köken kutusudur
    (`provenance`: turun yetkisi + havuzda okunan içeriğin izi tura yazılır)."""
    from core import latency
    from core.turn import provenance
    from core.turn import telemetry

    tid, state, guard = getattr(jarvis, "_agent_task_id", ""), getattr(_TURN, "state", None), provenance.carry()
    voice_turn_id = latency.current_voice_turn_id()
    telemetry_ctx = telemetry.capture_context()

    def run(arg):
        jarvis._agent_task_id, _TURN.state = tid, state
        provenance.adopt(guard)
        try:
            with telemetry.bind_context(telemetry_ctx), latency.voice_scope(voice_turn_id):
                return fn(arg)
        finally:
            jarvis._agent_task_id, _TURN.state = "", None
            provenance.adopt(None)

    return run


def start_agent_audit(message: str, voice_mode: bool, plan=None) -> str:
    """Araç şeridinde ajan denetimi (observer + tur kimliği). Tur kimliği ya da "" döner.

    Tur 7: araç şeridi turu BAŞINDA görev defterine iş açılır (`commitments.begin`; devam turunda planın taşıdığı
    asıl işin kimliğiyle — yeni iş açılmaz). Sonuç tur bitince bu işin tur kimliğiyle yazılır (`end_turn`). Tur 8:
    iş YALNIZ kullanıcı turunun sahibi iş parçacığında ve turun ilk denetiminde açılır (iç düzeltme turu, havuz,
    arka plan görevi açmaz)."""
    try:
        from core import agent_events
        from core.agents import observer

        observer.attach()
        task_id = agent_events.new_task_id("turn")
        agent_events.emit("task_started", task_id=task_id, goal=str(message)[:200], voice=bool(voice_mode))
    except Exception:  # noqa: BLE001 — denetim kurulamazsa tur yine yürür
        from core.jarvis_log import swallowed

        swallowed()
        return ""
    st = getattr(_TURN, "state", None)
    if st is None:   # kullanıcı turu değil (arka plan / zamanlayıcı): defter işi yok
        return task_id
    first = not st["tids"]
    st["tids"].append(task_id)
    cap = getattr(plan, "capability", None)
    if first and getattr(plan, "lane", "") == "tool" and st["owner"] == threading.get_ident() \
            and not getattr(cap, "no_job", False):   # no_job: a report on a control that did not happen opens no job
        from core.mind import commitments

        if commitments.begin(str(message), task_id=task_id, job_id=str(getattr(cap, "job_id", "") or "")):
            st["job_tid"] = task_id
            _OWNERS[st["owner"]] = task_id
    return task_id


def _last_verdict(agent_events, tids: list) -> dict | None:
    ids = set(tids)
    verdicts = [e for e in agent_events.recent(200, kind="critic_verdict") if e.get("task_id") in ids]
    return verdicts[-1] if verdicts else None


def _verdict_statuses(agent_events, tids: list) -> list[str]:
    """Denetimin son kararı reddettiyse ya da değişiklik geri alındıysa sonuç doğrulanmamıştır (tur 8 N2). İstisna: son
    karar yalnız "çalıştırılıp görülmedi" itirazıdır (`unverified`, kanıtta işin yanlış olduğunu gösteren bir şey yok) ve
    değişiklik geri alınmadıysa iş vardır, başarısız sayılmaz (`turn_unrun`)."""
    ids = set(tids)
    last = _last_verdict(agent_events, tids)
    out = []
    if last and not last.get("accepted", True) and not last.get("skipped") and not last.get("unverified"):
        out.append("unverified")
    if any(e.get("task_id") in ids for e in agent_events.recent(200, kind="recovery_rollback")):
        out.append("unverified")
    return out


def turn_unrun(agent_events, tids: list) -> bool:
    """The turn's final critic verdict objected ONLY that the result was not run / seen, and nothing was rolled back:
    the work exists, it just was not tried (a "done, untried" job, never a failed one)."""
    ids = set(tids)
    last = _last_verdict(agent_events, tids)
    return bool(last and not last.get("accepted", True) and not last.get("skipped") and last.get("unverified")
                and not any(e.get("task_id") in ids for e in agent_events.recent(200, kind="recovery_rollback")))


_FAILED = ("error", "empty", "timeout", "blocked", "unverified")   # a tool hiccup; "denied" is Eray's refusal: it stays


def final_statuses(events: list, accepted: bool) -> list[str]:
    """Tool statuses of the whole turn (`events` = [(tool, status)] in order, recovery rounds included) as the turn's
    FINAL state. A failed or refused call is history when the turn went on and got an effect done AFTER it (the gate
    refused one command, the next one moved the files) AND the critic's last verdict accepted the result: the critic
    saw those failed calls as evidence and still accepted the answer. Without that accepted verdict (rejected, skipped,
    no critic) every status stands as before. Read-only successes (a look at the folder) do not supersede a failed
    action."""
    names_ok = [i for i, (n, s) in enumerate(events) if s == "ok" and _effectful(n)]
    cut = names_ok[-1] if (accepted and names_ok) else -1
    return [s for i, (_n, s) in enumerate(events) if not (i < cut and s in _FAILED)]


def _effectful(name) -> bool:
    from core.agents import critic

    return bool(critic._side_effect(name)) and str(name or "").strip().lower() not in critic.INPUT_STEPS   # a click only prepares


def end_turn(answer, ok: bool, cancelled: bool = False, owner: bool = True) -> None:
    """Kullanıcı turu bitti (beyin `ask` her çıkış yolu; `owner`: `begin_turn` sonucu, iç `ask` kapatmaz): tur başında
    açılan iş sonucuyla kapanır — tur kimliğiyle, YALNIZ o iş. Sonuç: cevap + turdaki (iç düzeltme turları dahil) araç
    sonuçları + denetim kararı; hata → başarısız; iptal → durduruldu. "çalışıyor"da iş kalmaz."""
    if not owner:
        return
    st = getattr(_TURN, "state", None)
    _TURN.state = None
    if st is None:
        return
    _OWNERS.pop(st["owner"], None)
    tid, tids = st["job_tid"], list(st["tids"])
    if not tid:
        return
    _COMPOSED.pop(tid, None)
    # "durum" notes the brain never read stay in the box: the loop that pushed them settles them at its turn close
    # (`addenda.settle_notes`: it needs to know which of them nobody answered).
    try:
        from core import agent_events
        from core.mind import commitments

        events = [(str(e.get("name") or ""), str(e.get("status") or ("ok" if e.get("ok") else "error")))
                  for t in tids for e in agent_events.recent(50, task_id=t, kind="tool_finished")]
        last = _last_verdict(agent_events, tids)
        unrun = turn_unrun(agent_events, tids)
        statuses = final_statuses(events, unrun or bool(last and last.get("accepted") and not last.get("skipped")))
        statuses += _verdict_statuses(agent_events, tids)
        commitments.on_turn_done("", str(answer or ""), statuses + ([] if ok else ["error"]), task_id=tid,
                                 cancelled=cancelled, unrun=unrun)
    except Exception:  # noqa: BLE001 — defter yazılamazsa (ya da hata yolunda) asıl sonuç/hata örtülmesin
        from core.jarvis_log import swallowed

        swallowed()
