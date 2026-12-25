"""Beyin arka plan ajanı + denetim: `AgentLoopMixin.run_background_task` (arka plan araç döngüsü) ve
`_verify_and_recover` (Critic + sınırlı Recovery + geri alma); critic kapsamı `_is_action_tool`.

`core/brain.py`'den BİREBİR taşındı (Task 0, 2026-11-20; C grubu korkuluğu, ast.dump eşitliği doğrulandı).
`self` alanları `Jarvis`'indir: client, tool_definitions, _agent_task_id, _execute_tool, _ask_impl.
"""
import contextlib
import contextvars
import json
import time

from core import tool_result as _tool_result
from core.agents import action_scope as _action_scope
from core.jarvis_log import get_logger, swallowed as _swallowed
from core.brain_context import _now_context
from core import loop_fuse as _loop_fuse
from core.tasks import BackgroundTaskFailure
from core.brain_prompts import BASE_SYSTEM_PROMPT, TOOL_SYSTEM_ADDON
from core.brain_util import _clean_dsml_leak, fused_call
from core.turn import provenance as _provenance, tool_guard as _tool_guard
from core.turn import activity_label
from core.turn import telemetry as _telemetry
from memory.database import save_message

_log = get_logger("critic")

_RECOVERY_TASK = contextvars.ContextVar("lucy_recovery_task_id", default=None)


@contextlib.contextmanager
def _recovery_scope(task_id: str):
    """Mark an actual nested recovery retry and carry the outer task id."""
    token = _RECOVERY_TASK.set(str(task_id or ""))
    try:
        yield
    finally:
        _RECOVERY_TASK.reset(token)


def _recovery_keep_task_id(existing: str) -> bool:
    """Keep a nonempty outer task id only inside an actual recovery retry."""
    return bool(existing) and existing == _RECOVERY_TASK.get()

# A background job cannot chain new work of its own (new background task / video commentary / multi-step plan). Step 5
# T8: the tools stay in the (full, fixed-order) list for the prompt-prefix cache; the call is refused when it runs.
_BG_ZINCIR_ARACLARI = frozenset({"start_background_task", "start_video_commentary", "run_multistep_plan"})
_BG_ZINCIR_RET = ("YAPILMADI — arka plan görevi kendi içinden yeni arka plan görevi, video yorumu ya da çok adımlı "
                  "plan başlatamaz; bu adımı görevin içinde kendin yap.")


def _gorev_istemi_kirli(task_prompt) -> None:
    """Adım 4 Görev 8 (çizgi 3): görevin istemi devralınan içerik izinden TÜREMİŞSE (sayfanın/ekranın talimatı göreve
    taşınmış olabilir) görev kutusu kirli başlar — görev adımlarında kapsam/toplu/çekirdek denetimi de çalışır. Yalnız
    `kirmizi_cizgi.v1` açıkken (eski yolda `seen()` onay kararıdır; değişmez). Görev kutusunda (`task_scoped`) çağrılır."""
    try:
        from core import config

        if not config.get("kirmizi_cizgi.v1"):
            return
    except (ImportError, KeyError, ValueError):
        return
    if _provenance.derived(str(task_prompt or "")):
        _provenance.note_content("gorev_istemi", "")


def _is_action_tool(name: str) -> bool:
    """Araç yan etki yaratıyor mu? (critic yalnız bunlarda çalışsın) — liste tek kaynakta: `core.agents.action_scope`
    (CT1 B7; uzlaşma da aynı listeyi kullanır)."""
    return _action_scope.is_action_tool(name)


def _critic_needless(tid: str, anlam_box=None, used=(), calls=None, peek: bool = False) -> bool:
    """CT1 B8 (vizyon §19A: kalite kısılmaz, israf kesilir): turun her yan etkili aracı kendi sonucunu doğruladıysa
    ("(doğrulandı)"), beynin çağırdığı her yan etkili araç bu kanıtta varsa, Anlama'nın hedefleri doğrulanmış eylem
    sayısını aşmıyorsa ve gözlemci bu görev için anomali görmediyse denetçi turu israftır → True (atla; ölçüye
    `critic_skipped` + log). Anlam yoksa ya da kanıt okunamazsa False (denetçi bugünkü gibi çalışır).
    `peek`: the same answer with no side effect (no log, no metric, no journal cleanup): the voiced-round check before a
    round (`core/turn/answer_stream.py`); the turn's one real ask stays at the loop exit."""
    if not tid:
        return False
    try:
        from core import agent_events
        from core.agents import critic, observer

        anlam = anlam_box.get("anlam") if anlam_box is not None and anlam_box["ev"].is_set() else None
        goals = len(getattr(anlam, "hedefler", None) or ()) if anlam is not None else 0
        obs = observer.summary(tid)
        # `calls` (chat loop, full result texts): hands state lines and tools' own stamps count as proof
        # (critic.evidence_turn); else the event-preview rule of CT1 B8.
        if not (calls is not None and critic.evidence_turn(calls, obs, goals=goals)):
            tools = agent_events.recent(200, task_id=tid, kind="tool_finished")   # tur boyu kanıt (mühendislik tavanı)
            if not critic.verified_turn(tools, obs, goals=goals, used=used):
                return False
    except (ImportError, AttributeError, TypeError, ValueError, KeyError, RuntimeError):
        _swallowed()
        return False
    if peek:
        return True
    _log.info("[DENETİM] atlandı: doğrulanmış araç sonuçları")
    try:
        from core import metrics as _metrics
        _metrics.add_stage("critic_skipped", 0)
    except (ImportError, AttributeError, TypeError, ValueError, OSError):
        _swallowed()
    try:   # kabul edilen görevdeki gibi: geri alma yedekleri temizlenir (disk şişmesin)
        from memory import agent_journal
        agent_journal.cleanup(tid)
    except (ImportError, AttributeError, TypeError, ValueError, OSError):
        _swallowed()
    return True


def _one_line(text, n: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def _rejection_findings(verdict, llm_view) -> str:
    """The reviewers' OWN finding text (critic reasons / missing evidence / observer reason), as they wrote it."""
    parts = []
    if verdict is not None:
        parts += [_one_line(r, 160) for r in (getattr(verdict, "reasons", None) or []) if str(r or "").strip()][:3]
        miss = _one_line(getattr(verdict, "missing", "") or "", 200)
        if miss:
            parts.append(f"eksik kanıt: {miss}")
    if llm_view:
        why = _one_line(llm_view.get("reason") or "", 160)
        if why:
            parts.append(f"gözlemci: {why}")
    return "; ".join(parts)


def _rejection_fact(goal, draft, findings: str, restored: int, unrun: bool, hands: str) -> str:
    """The rejection as FACTS for her own words (ADR-073: code states what happened, she decides what to say)."""
    lines = ["Denetim sonucu (gerçek): az önceki cevap taslağın denetimden geçmedi.",
             f"Eray'ın isteği: «{_one_line(goal, 300)}»",
             f"Taslağın iddiası: «{_one_line(draft, 400)}»"]
    if findings:
        lines.append(f"Denetçilerin bulgusu: {findings}")
    if hands:
        lines.append(f"Elimdeki araçların bu turda gerçekte döndürdükleri: {hands}")
    if unrun:
        lines.append("Denetçinin tek itirazı işin çalıştırılıp görülmemesi; işin yanlış olduğunu gösteren bir şey yok, dosyalar yerinde.")
    if restored:
        lines.append(f"Bu turda yaptığın {restored} dosya değişikliği geri alındı.")
    return " ".join(lines)


def _recompose_after_rejection(goal, draft, verdict, llm_view, restored, unrun, calls=None, tools=None) -> str:
    """CLAIM_AUDIT cause 3: on a critic rejection / observer abort the draft is NOT voiced as it stands and no canned note is
    glued to it. She is given the rejection as a fact and words her reply herself: ONE call on her speech path (`live_voice`,
    the same identity and context as chat; the `_say_fact` path), no tools, no new loop. Fallback when that call gives no words
    (budget fuse, provider down, she chose silence): the draft's claim is dropped and the reviewers' own finding text stands
    as a plain fact ("Doğrulanamadı: ..."); with no finding at all, nothing (silence is allowed, a made-up line is not)."""
    findings = _rejection_findings(verdict, llm_view)
    hands = ""
    try:
        from core.turn import trail

        hands = trail.build(list(calls or ()) + trail.peek_inner()) if calls else ""
    except Exception:  # noqa: BLE001 — no calls / trail unavailable: the events below
        _swallowed()
    if not hands and tools:
        hands = "; ".join(f"{e.get('name')}: {e.get('status') or ('ok' if e.get('ok', True) else 'error')}"
                          for e in list(tools)[-8:] if isinstance(e, dict) and e.get("name"))
    fact = _rejection_fact(goal, draft, findings, int(restored or 0), bool(unrun), hands)
    line = ""
    try:
        from core import live_voice

        line = str(live_voice.generate_live_reaction(fact) or "").strip()
    except Exception:  # noqa: BLE001 — the speech path is foreign code (model, network): the fallback below
        _swallowed()
    if line:
        return line
    _log.warning("[DENETİM] reddedilen cevap için söz üretilemedi; taslak söylenmez, yalnız bulgu: %s", findings[:120] or "(yok)")
    if not findings:
        return ""
    return f"Doğrulanamadı: {findings}" + (f" ({int(restored)} dosya değişikliği geri alındı.)" if restored else "")


class AgentLoopMixin:
    """Jarvis'in arka plan görev döngüsü ve cevap denetimi."""

    def _verify_and_recover(self, goal, answer, scope="standard", cancel_event=None, voice_mode=False, on_approval=None,
                            outcome=None, calls=None, facts=None):
        """Cevabı Critic'e denetletir; reddedilirse Recovery ile en fazla N kez yeniden dener. Düzeltme turu çağıranın
        onay kanalını kullanır (tur 12 R12-1; kanal yoksa `_ask_impl` reddeder, konsola düşmez).
        `calls` ([(name, args, result)] of the turn): the facts of what her hands did, for the rejection fact.
        `facts`: what the system itself did or did not do this turn (job controls, `brain._control_facts`): critic evidence.
        `outcome` (dict, T14-lite): "accepted" = the critic's last verdict really accepted the work (not a skipped
        verdict, no observer abort, not stopped); left unset when the critic did not run (disabled / unavailable)."""
        try:
            from core import agent_events
            from core.agents import critic, recovery, observer
            from core.model_policy import scope_settings
        except Exception:
            return answer

        sc = scope_settings()
        if not sc.get("critic_enabled", True):
            return answer
        tid = getattr(self, "_agent_task_id", "")
        attempts = 0
        verdict = None
        deadline = time.monotonic() + float(
            sc.get("full_deadline_sec" if scope == "full" else "standard_deadline_sec") or 120
        )
        budget = float(sc.get("full_token_budget" if scope == "full" else "standard_token_budget") or 0)
        spent_tokens = 0

        llm_view = None
        tools, reconciled = [], False

        def _stop():   # tur 9 R9-4: "dur" denetim/düzeltme sırasında geldi → yeni denetim, düzeltme, geri alma yok
            return bool(cancel_event and cancel_event.is_set())
        while not _stop():
            obs = observer.summary(tid) if tid else {}
            if facts:
                obs = {**obs, "facts": list(facts)}
            if tid and llm_view is None:
                # Observer AI: YALNIZ anomali varsa, görev başına tek çağrı; denetçi atlanan turlarda bu yola hiç girilmez.
                # Anomali yoksa None döner (0 ms / 0 $). Hata olursa fail-open: None.
                try:
                    llm_view = observer.second_opinion(tid, goal, answer, scope)
                except Exception:
                    _swallowed()
                if llm_view:
                    obs["llm"] = llm_view
            observer_abort = bool(llm_view and llm_view.get("verdict") == "abort")
            tools = agent_events.recent(14, task_id=tid, kind="tool_finished") if tid else []
            agent_events.emit("critic_started", task_id=tid, attempt=attempts + 1)
            _t_crit = time.monotonic()
            with _telemetry.span("critic", task_id=tid):
                verdict = critic.evaluate(goal=goal, answer=answer, observation=obs, tool_log=tools, calls=calls)
                # CT1 B7: gözlemci "kanıtsız" derken denetçi kabul edemez — her denetimde (kanıt her turda taze okunur;
                # ret yalnız son eylemin gerçek kanıt eksiğinde; döngüyü `should_retry` sınırı keser).
                _raw_verdict = verdict
                verdict = critic.reconcile(verdict, llm_view, tools)
                reconciled = verdict is not _raw_verdict
            try:
                from core import metrics as _metrics
                _metrics.add_stage("critic", time.monotonic() - _t_crit)
            except Exception:
                _swallowed()
            agent_events.emit("critic_verdict", task_id=tid, attempt=attempts + 1, **verdict.as_dict())
            if recovery.is_wording(verdict) and not observer_abort and not _stop():
                # The work is fine, only the answer's form is wrong: one cheap rewrite, no tool round, no new critic.
                _t_rw = time.monotonic()
                fixed = recovery.rephrase(goal, answer, verdict)
                try:
                    from core import metrics as _metrics
                    _metrics.add_stage("rephrase", time.monotonic() - _t_rw)
                except (ImportError, AttributeError, TypeError, ValueError, OSError):
                    _swallowed()
                agent_events.emit("rephrase_done", task_id=tid, ok=bool(fixed))
                if fixed:
                    answer = fixed
                break   # rewritten (or the rewrite failed and the original stands): never a tool round for style
            if verdict.accepted or observer_abort or _stop() or not recovery.should_retry(verdict, attempts, scope):
                if observer_abort and not verdict.accepted:
                    agent_events.emit("recovery_skipped", task_id=tid, reason="observer_abort")
                break
            if time.monotonic() > deadline:
                agent_events.emit("recovery_skipped", task_id=tid, reason="deadline")
                break
            if budget and spent_tokens >= budget:
                agent_events.emit("recovery_skipped", task_id=tid, reason="token_budget")
                break
            attempts += 1
            agent_events.emit("recovery_started", task_id=tid, attempt=attempts, hint=verdict.fix_hint)
            retry_prompt = recovery.build_prompt(goal, answer, verdict)
            _t_rec = time.monotonic()
            _prev_tid = getattr(self, "_agent_task_id", "")
            try:
                # Düzeltme turu: aynı araç döngüsü, denetim tekrar açılmasın (sonsuz döngü koruması).
                # Aynı tur: gecikme saati dış ask'ta (iç ask turu erken kapatmasın).
                with _telemetry.span("recovery", task_id=tid), _recovery_scope(tid), _telemetry.attempt_scope():
                    new_answer = getattr(self, "_ask_impl", self.ask)(
                        retry_prompt,
                        cancel_event=cancel_event,
                        voice_mode=voice_mode,
                        skip_critic=True,
                        on_approval=on_approval,
                    )
            except Exception as exc:
                try:
                    from core import metrics as _metrics
                    _metrics.add_stage("recovery", time.monotonic() - _t_rec)
                except Exception:
                    _swallowed()
                agent_events.emit("recovery_failed", task_id=tid, error=f"{type(exc).__name__}: {exc}"[:150])
                break
            finally:
                self._agent_task_id = _prev_tid
            try:
                from core import metrics as _metrics
                _metrics.add_stage("recovery", time.monotonic() - _t_rec)
            except Exception:
                _swallowed()
            if new_answer:
                answer = new_answer
                spent_tokens += len(retry_prompt) // 3  # kaba tahmin (bütçe freni için)
                agent_events.emit("recovery_finished", task_id=tid, attempt=attempts, answer_len=len(str(answer)))

        if outcome is not None and verdict is not None:
            outcome["accepted"] = bool((verdict.accepted or recovery.is_wording(verdict)) and not verdict.skipped
                                       and not observer_abort and not _stop())
        if _stop():   # durdurulan işte geri alma BAŞLAMAZ (yedekler kalır); not kaydedilmez (_ask_impl → CANCEL_LINE)
            return answer
        restored = 0
        rejected = verdict is not None and not verdict.accepted and not verdict.skipped \
            and not recovery.is_wording(verdict)   # a wording objection never rolls the work back or adds a doubt note
        if rejected or observer_abort:
            # Denetim reddetti (veya Observer AI "dur" dedi): değiştirilen dosyaları geri al. CT1 B7: yalnız uzlaşmadan
            # doğan redde son eylem `ok` ise geri alma yok (iş yapılmış; yalnız kurtarma denendi).
            keep = reconciled and not observer_abort and critic.action_ok(critic.last_action(tools))
            # The critic's only objection is "not run / not seen" (structured `unverified`; nothing says the work is wrong):
            # the files stay; she made it, she just could not prove it works.
            unrun = bool(rejected and not observer_abort and getattr(verdict, "unverified", False))
            keep = keep or unrun
            try:
                from memory import agent_journal
                if not keep and agent_journal.touched(tid):
                    restored = agent_journal.rollback(tid)
                    agent_events.emit("recovery_rollback", task_id=tid, files=restored)
                    _telemetry.emit("journal", task_id=tid, rollback=True, count=restored, journal_ok=True)
            except Exception:
                _swallowed()
            # A rejected answer is never voiced as it stands, and never with a canned note (CLAIM_AUDIT cause 3): she gets the
            # rejection as a FACT and words her own reply (`_recompose_after_rejection`: one call, no tools, no new loop).
            answer = _recompose_after_rejection(
                goal=goal, draft=answer, verdict=verdict if rejected else None, llm_view=llm_view if observer_abort else None,
                restored=restored, unrun=unrun, calls=calls, tools=tools)
        else:
            # Başarılı görev: yedekleri temizle (disk şişmesin).
            try:
                from memory import agent_journal
                agent_journal.cleanup(tid)
            except Exception:
                _swallowed()
        return answer

    @_provenance.task_scoped   # köken kutusu görev başına (eşzamanlı tur sıfırlamaz; R12-2)
    def run_background_task(
        self,
        task_prompt,
        cancel_event=None,
        on_status_update=None,
        on_approval=None,
        provenance=None,   # başlatan turun yetkisi + izi (`provenance.handoff`; R13-1 — task_scoped okur)
    ):
        def _set_status(txt):
            if on_status_update is not None:
                try:
                    on_status_update(txt)
                except Exception:
                    _swallowed()

        _gorev_istemi_kirli(task_prompt)   # Görev 8: içerikten türemiş istem → görev kirli başlar (köken devri R13-1)
        # Bu görev kendi thread'inde çalışır; task_id thread-local olduğu için eşzamanlı
        # sohbetin denetim/ölçüm kimliğini ezmez (S3).
        try:
            from core import agent_events
            self._agent_task_id = agent_events.new_task_id("bg")
            agent_events.emit("task_started", task_id=self._agent_task_id,
                              goal=str(task_prompt)[:200], background=True)
        except Exception:
            _swallowed()
        _await = getattr(self, "_await_mcp", None)
        if _await is not None:
            _await()   # C7: a job fired right after boot also gets the computer tools (bounded wait)
        # Step 5 T8: the same fixed-order full tool list as every lane (prompt-prefix cache, vision 19A); the job's
        # own chaining tools are refused when called (`_BG_ZINCIR_ARACLARI`), never hidden by words.
        bg_tools = self.tool_definitions
        # G-SEC (b): onay kanalı yoksa RET (eskiden Qt penceresinin arkasındaki konsol input()'una düşüyordu).
        on_approval = _tool_guard.approval_channel(on_approval, cancel_event)
        try:
            from core import tool_policy
            _hint = tool_policy.hint_block(tool_policy.advice(task_prompt), bg_tools, _BG_ZINCIR_ARACLARI)
        except Exception:
            _hint = ""
        sys_prompt = (   # static prefix (cached); time and hint go after the task (dynamic block)
            BASE_SYSTEM_PROMPT.strip()
            + "\n\n"
            + TOOL_SYSTEM_ADDON.strip()
            + "\n\n[ARKA PLAN MODU]: Şu an arka planda otonom görev yürütüyorsun. "
            "Planla-Uygula-Doğrula döngüsüyle işi eksiksiz tamamla, sonucu test edip doğrula ve özünü kısa, net biçimde özetle. "
            "Arka planda yeni arka plan görevi, video yorumu ya da çok adımlı plan başlatamazsın; işi kendin yürüt."
        )
        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": task_prompt},
            {"role": "system", "content": "\n\n".join(filter(None, [_now_context(), _hint]))},
        ]
        tool_call_count = 0
        used_tool_names = []
        outcomes = set()
        # Step 5 T3 (ADR-044): no round / tool-call cap; the job ends when the model answers, on cancel, or when the
        # loop fuse sees the same call return the same result with no progress (one closing answer, tools closed).
        fuse = _loop_fuse.Fuse("arka_plan")
        while True:
            if cancel_event and cancel_event.is_set():
                return ""   # cancelled: `BackgroundTaskManager` drops this value (status "cancelled"); no sentence of hers
            _fz = fuse.check()
            req = {
                "messages": messages + ([{"role": "system", "content": _loop_fuse.message(_fz)}] if _fz.dur else []),
                "temperature": 0.4,
            }
            if bg_tools:
                req["tools"] = bg_tools
                req["tool_choice"] = "none" if _fz.dur else "auto"

            resp = self.client.chat.completions.create(**req)
            msg = resp.choices[0].message
            if not msg.tool_calls or _fz.dur:   # fuse stopped: a stray call is not run
                raw_answer = _clean_dsml_leak(msg.content or "")
                incomplete = bool(_fz.dur or not raw_answer)
                ans = raw_answer or (
                    "Arka plan görevi ilerlemeden aynı yolu tekrarladığı için durdu." if _fz.dur
                    else "Görev sonuç metni vermeden sona erdi.")   # a FACT for the report path, not a claim of success
                # Critic yalnız YAN ETKİLİ araçlarda (yazma/silme/powershell...).
                # Video yorumu/okuma görevlerinde critic gereksiz 2-3 sn + yanlış red üretiyordu.
                verification = {}
                if tool_call_count > 0 and any(_is_action_tool(n) for n in used_tool_names):
                    ans = self._verify_and_recover(task_prompt, ans, scope="full", cancel_event=cancel_event,
                                                   outcome=verification, on_approval=on_approval)
                    incomplete = incomplete or verification.get("accepted") is False
                # A nonempty report of failed attempts is not a completed job. No match can be a valid
                # search result. A successful fallback or verified recovery still stands.
                if outcomes and outcomes <= {"error", "blocked", "denied", "timeout", "unverified"}:
                    incomplete = incomplete or verification.get("accepted") is not True
                summary = ans
                if incomplete:
                    attempted = "Araç çağrısı denendi." if tool_call_count else "İşçi araç çağırmadı."
                    summary = f"{attempted} Sonuç doğrulanamadı. İşçi raporu: {ans}"
                save_message("assistant", f"[Arka Plan Özeti] {summary}")
                return BackgroundTaskFailure(ans) if incomplete else ans

            messages.append(msg.model_dump(exclude_none=True))
            for tc in msg.tool_calls:
                if cancel_event and cancel_event.is_set():
                    return ""   # cancelled: `BackgroundTaskManager` drops this value (status "cancelled"); no sentence of hers
                tname = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(args, dict):
                        args = {}
                    _set_status(activity_label.label(tname))   # insan dili; araç adı sızmaz (CT1 B1)
                    if tname in _BG_ZINCIR_ARACLARI:   # refused, not run: not counted as the job's work
                        res_text = _BG_ZINCIR_RET
                    else:
                        tool_call_count += 1
                        used_tool_names.append(tname)
                        res_text = fused_call(fuse, tname, args, lambda n=tname, a=args: self._execute_tool(
                            n,
                            a,
                            question=task_prompt,
                            on_approval=on_approval,
                        ))
                except Exception as exc:
                    res_text = f"Araç hatası: {exc}"
                result = _tool_result.note_finished(getattr(self, "_agent_task_id", ""), tname, res_text)
                if tname not in _BG_ZINCIR_ARACLARI:
                    outcomes.add(result.status)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": res_text,
                })
