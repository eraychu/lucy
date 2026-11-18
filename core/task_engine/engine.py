"""Görev Motoru yöneticisi: planla → yürüt → adım doğrula → (2. deneme → yeniden plan) → son doğrulama → bildir.

ADR-041 S4. Dış dünya bağlantıları kanca olarak verilir (S5/S6'da gerçek ses kanalına bağlanır; testte sahte):
    approver(soru, görev) -> True/False/None   None = şu an cevap yok (Eray yok/sessiz) → görev bekler, ret SAYILMAZ
    asker(soru, görev) -> str|None            netleştirme sorusu
    notifier(yük)                             kilometre taşı (voice.VoicePolicy süzer)
    on_progress(görev, satır)                 tek satırlık durum (TaskRecord.progress / etkinlik ayrıntısı)
    on_finished(görev)                        öğrenme/özet/duygu (S7)
Onay kanalı hiç yoksa (approver=None) korunan işler REDDEDİLİR (G-SEC ölçüt b).

Başarı yalnız doğrulayıcı kanıtıyla: adım kontrolleri ve son başarı ölçütleri `verify.py`'den geçmeden hiçbir şey
"tamamlandı" olmaz; işçinin cümlesi kanıt sayılmaz.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

from core.task_engine import planner, step_runner, verify, voice, workspace, ws_tools
from core.task_engine.mission import MAX_REPLANS, MAX_STEP_ATTEMPTS, Mission, MissionStore, PhaseError
from core.task_engine.proc import kill_tree

VISIBLE_TOOLS = {"proje_editorde_ac", "proje_tarayicida_ac"}
UNTRUSTED_EXTERNAL = {"web_search", "browser_open", "browser_state", "read_file", "see_screen"}
RUN_QUESTION = ("Yazdığım kodu bu görev boyunca çalıştırıp denememe izin veriyor musun? "
                "(Görev başına bir kez soruyorum; kod yalnız proje klasöründe çalışır.)")


class MissionContext:
    """Araçların ve doğrulayıcıların gördüğü görev bağlamı."""

    def __init__(self, engine: Engine, m: Mission):
        self.engine = engine
        self.mission = m
        self.cancel_event = threading.Event()
        self.pause_event = threading.Event()
        self.run_free = engine.run_free

    @property
    def workspace(self) -> Path | None:
        return Path(self.mission.workspace) if self.mission.workspace else None

    @property
    def untrusted(self) -> bool:
        return bool(self.mission.untrusted)

    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def paused(self) -> bool:
        return self.pause_event.is_set()

    def on_spawn(self, pid: int) -> None:
        self.mission.processes.append(int(pid))
        self.engine.save(self.mission)

    def gate(self, risk: str, name: str, args: dict) -> bool:
        return self.engine.gate(self, risk, name, args)


class Engine:
    def __init__(self, store: MissionStore | None = None, *, planner_llm=None, worker=None,
                 approver: Callable[[str, Mission], bool | None] | None = None,
                 asker: Callable[[str, Mission], str | None] | None = None,
                 notifier: Callable[[dict], None] | None = None,
                 on_progress: Callable[[Mission, str], None] | None = None,
                 on_finished: Callable[[Mission], None] | None = None,
                 env_text: str | None = None, skills_fn: Callable[[str], str] | None = None,
                 ws_base: str | Path | None = None, run_free: bool | None = None, max_minutes: float | None = None,
                 retry_sec: float = 30.0, wait_tries: int = 20, voice_policy: voice.VoicePolicy | None = None,
                 external_tools: list[dict] | None = None, external: Callable[[str, dict], str] | None = None):
        self.store = store or MissionStore()
        self.planner_llm = planner_llm
        self.worker = worker or step_runner.default_worker
        self.approver, self.asker, self.notifier = approver, asker, notifier
        self.on_progress, self.on_finished = on_progress, on_finished
        self._env_text = env_text
        self.skills_fn = skills_fn
        self.ws_base = ws_base
        self.run_free = bool(self._cfg("task_engine.run_free", False) if run_free is None else run_free)
        self.max_minutes = float(max_minutes if max_minutes is not None else self._cfg("task_engine.max_minutes", 30.0))
        self.retry_sec, self.wait_tries = float(retry_sec), int(wait_tries)
        self.voice = voice_policy or voice.VoicePolicy()
        self.external_tools = list(external_tools or [])
        self.external = external
        self._lock = threading.RLock()
        self._live: dict[str, Mission] = {}
        self._ctx: dict[str, MissionContext] = {}
        self._threads: dict[str, threading.Thread] = {}

    @staticmethod
    def _cfg(key: str, default):
        try:
            from core import config

            v = config.get(key)
            return default if v is None else v
        except ImportError:
            return default

    # ------------------------------------------------------------------ dış arayüz
    def start(self, goal: str, task_id: str = "", background: bool = True) -> Mission:
        m = self.store.create(goal)
        m.task_id = task_id
        self.save(m)
        self._live[m.id] = m
        self._ctx[m.id] = MissionContext(self, m)   # iş parçacığı başlamadan gelen "dur" kaybolmasın
        if background:
            th = threading.Thread(target=self.run, args=(m.id,), name=f"gorev-{m.id}", daemon=True)
            self._threads[m.id] = th
            th.start()
        return m

    def get(self, mid: str) -> Mission | None:
        return self._live.get(mid) or self.store.load(mid)

    def status(self, mid: str) -> str:
        m = self.get(mid)
        return m.progress_line() if m else "BULUNAMADI: böyle bir görev yok"

    def cancel(self, mid: str) -> bool:
        ctx = self._ctx.get(mid)
        if ctx is None:
            return False
        ctx.cancel_event.set()
        ctx.pause_event.clear()
        return True

    def pause(self, mid: str) -> bool:
        ctx = self._ctx.get(mid)
        if ctx is None:
            return False
        ctx.pause_event.set()
        return True

    def resume(self, mid: str) -> bool:
        ctx = self._ctx.get(mid)
        if ctx is None:
            return False
        ctx.pause_event.clear()
        return True

    def add_note(self, mid: str, text: str) -> bool:
        with self._lock:
            m = self.get(mid)
            if m is None or not m.active:
                return False
            m.add_note(text)
            self.save(m)
            return True

    def join(self, mid: str, timeout: float | None = None) -> None:
        th = self._threads.get(mid)
        if th is not None:
            th.join(timeout)

    # ------------------------------------------------------------------ yardımcılar
    def save(self, m: Mission) -> None:
        with self._lock:
            self.store.save(m)

    def _progress(self, m: Mission) -> None:
        self.save(m)
        if self.on_progress is not None:
            self.on_progress(m, m.progress_line())

    def _notify(self, m: Mission, kind: str, text: str) -> None:
        payload = self.voice.milestone(m, kind, text)
        if payload is not None and self.notifier is not None:
            self.notifier(payload)

    def _phase(self, m: Mission, phase: str, reason: str = "") -> None:
        try:
            m.set_phase(phase, reason)
        except PhaseError:
            if phase in ("başarısız", "vazgeçildi"):   # son durumlara her yerden düşülebilmeli
                m.phase = phase
                m.history.append({"t": time.time(), "phase": phase, "reason": f"zorunlu: {reason}"[:200]})
            else:
                raise
        self._progress(m)

    def _wait(self, ctx: MissionContext, secs: float) -> bool:
        """`secs` bekle; iptal edilirse False."""
        return not ctx.cancel_event.wait(secs)

    def _ask_yes_no(self, ctx: MissionContext, question: str) -> bool:
        m = ctx.mission
        if self.approver is None:
            return False   # onay kanalı yok → ret (G-SEC b)
        prev = m.phase
        for i in range(max(1, self.wait_tries)):
            ans = self.approver(question, m)
            if ans is not None:
                if m.phase == "onay_bekliyor":
                    self._phase(m, prev if prev != "onay_bekliyor" else "yürütülüyor", "cevap geldi")
                return bool(ans)
            if i == 0:
                self._phase(m, "onay_bekliyor", "Eray'ın onayı bekleniyor")
                self._notify(m, "need_input", f"Onayın gerekiyor: {question}")
            if not self._wait(ctx, self.retry_sec):
                return False
        return False

    def gate(self, ctx: MissionContext, risk: str, name: str, args: dict) -> bool:
        m = ctx.mission
        if risk in ("R0", "R1"):
            return True
        if risk == "RUN":
            prior = m.granted("calistir", "*")
            if prior is not None:
                return prior
            ok = self._ask_yes_no(ctx, RUN_QUESTION)
            m.remember_grant("calistir", "*", ok)
            self.save(m)
            return ok
        if risk == "R2":
            target = str(args.get("package") or args.get("file") or " ".join(map(str, args.get("command") or []))
                         or name)[:80]
            if m.granted(name, target) is False:
                return False   # ret hatırlanır; başka sözcüklerle yeniden sorulmaz
            why = ws_tools.run_reason(ctx, args) if name == "proje_calistir" else ""
            what = {"proje_paket_kur": f"'{target}' paketini bu projeye indirip kurmak",
                    "proje_calistir": f"kodu çalıştırmak ({target})"}.get(name, f"{name} ({target})")
            ok = self._ask_yes_no(ctx, f"{what} istiyorum{f' — {why}' if why else ''}. Onaylıyor musun?")
            if not ok:
                m.remember_grant(name, target, False)
                self.save(m)
            return ok
        return False   # R3/R4 görev motorunda yok

    def _vctx(self, ctx: MissionContext) -> verify.VerifyContext:
        def allow_run(argv: list) -> bool:
            args = {"command": list(argv)}
            return self.gate(ctx, ws_tools.run_risk(args, ctx), "proje_calistir", args)
        return verify.VerifyContext(allow_run=allow_run, cancel_event=ctx.cancel_event, on_spawn=lambda _p: None)

    def _external(self, ctx: MissionContext):
        if self.external is None:
            return None

        def call(name: str, args: dict) -> str:
            if name in UNTRUSTED_EXTERNAL:
                ctx.mission.untrusted = True   # dış içerik okundu → bu görevde kod çalıştırma R2
            return self.external(name, args) if self.external else ""
        return call

    def _env(self) -> str:
        if self._env_text is None:
            from core.task_engine import env_probe

            return env_probe.probe().summary()
        return self._env_text

    # ------------------------------------------------------------------ planlama
    def _plan(self, ctx: MissionContext, replan_context: str = "", ask: bool = True) -> bool:
        m = ctx.mission
        first = not m.steps
        if m.phase != "planlanıyor":
            self._phase(m, "planlanıyor", "yeniden plan" if not first else "plan")
        skills = self.skills_fn(m.goal) if self.skills_fn else ""
        r = planner.make_plan(m.goal, env_text=self._env(), tools_text=self._tools_text(), skills_text=skills,
                              notes=tuple(m.pending_notes()), replan_context=replan_context, llm=self.planner_llm)
        if r.plan is None:
            m.failure_reason = f"uygulanabilir bir plan çıkaramadım ({r.error[:160]})"
            self._fail(ctx)
            return False
        planner.apply_plan(m, r.plan, keep_done=not first)
        m.mark_notes_applied()
        if m.open_questions and ask:
            self._phase(m, "netleştirme_bekliyor", "engelleyici soru")
            q = " ".join(m.open_questions[:2])
            self._notify(m, "need_input", f"Başlamadan sormam gereken: {q}")
            ans = self.asker(q, m) if self.asker else None
            if not ans:
                m.failure_reason = f"netleştirme cevabı alınamadı: {q}"
                self._fail(ctx)
                return False
            m.add_note(f"Eray'ın cevabı ({q}): {ans}")
            self._phase(m, "planlanıyor", "cevapla yeniden plan")
            m.steps = []
            return self._plan(ctx, replan_context, ask=False)
        self._phase(m, "yürütülüyor", "plan hazır")
        if first:
            self._notify(m, "plan", voice.plan_text(m))
        return True

    def _tools_text(self) -> str:
        from core.tool_registry import REGISTRY

        ext = "\n".join(f"- {d['function']['name']}: {d['function'].get('description', '')[:120]}"
                        for d in self.external_tools)
        return REGISTRY.describe(ws_tools.TOOL_NAMES) + (("\n" + ext) if ext else "")

    # ------------------------------------------------------------------ yürütme
    def _fail(self, ctx: MissionContext) -> None:
        m = ctx.mission
        self._phase(m, "başarısız", m.failure_reason)
        self._notify(m, "failed", voice.failed_text(m))

    def _cancel(self, ctx: MissionContext) -> str:
        m = ctx.mission
        m.failure_reason = "Eray durdurdu"
        self._phase(m, "vazgeçildi", "iptal")
        self._notify(m, "cancelled", "Görevi durdurdum; yarım kalan dosyalar klasörde duruyor.")
        return "cancelled"

    def _wait_pause(self, ctx: MissionContext) -> bool:
        m = ctx.mission
        prev = m.phase
        self._phase(m, "duraklatıldı", "Eray bekletti")
        while ctx.paused() and not ctx.cancelled():
            time.sleep(0.2)
        if ctx.cancelled():
            return False
        self._phase(m, prev if prev in ("yürütülüyor",) else "yürütülüyor", "devam")
        return True

    def _replan(self, ctx: MissionContext, context: str, kind: str = "problem") -> bool:
        m = ctx.mission
        m.replans += 1
        self._notify(m, kind, f"Takıldım, yöntemi değiştiriyorum: {context[:200]}")
        tried = f"Denenen yöntem: {m.method.get('chosen', '')}. " + context
        return self._plan(ctx, replan_context=tried, ask=False)

    def _execute(self, ctx: MissionContext, deadline: float) -> str:
        m = ctx.mission
        prev = [f"{s.title}: {s.attempts[-1].get('summary', '')}" for s in m.steps
                if s.status == "doğrulandı" and s.attempts]
        while m.cursor < len(m.steps):
            if ctx.cancelled():
                return self._cancel(ctx)
            if ctx.paused() and not self._wait_pause(ctx):
                return self._cancel(ctx)
            if time.monotonic() > deadline:
                m.failure_reason = f"süre doldu ({self.max_minutes:g} dk)"
                self._fail(ctx)
                return "failed"
            if m.pending_notes():   # Eray'ın ek isteği: adım sınırında plana katılır
                if not self._plan(ctx, replan_context="Eray yeni istek ekledi (aşağıdaki notlar).", ask=False):
                    return "failed"
                self._notify(m, "progress", "Eklediğin isteği plana kattım.")
                continue
            step = m.current_step
            if step is None:
                break
            step.status = "çalışıyor"
            self._progress(m)
            failure, attempt = "", 0
            while attempt < MAX_STEP_ATTEMPTS:
                out = step_runner.run_step(m, step, ctx, self.worker, prev_summaries=prev, last_failure=failure,
                                           tool_names=ws_tools.TOOL_NAMES, external_tools=self.external_tools,
                                           external=self._external(ctx))
                if out.stopped == "iptal" or ctx.cancelled():
                    return self._cancel(ctx)
                if out.stopped == "duraklat":
                    if not self._wait_pause(ctx):
                        return self._cancel(ctx)
                    continue
                attempt += 1
                results = verify.run_all(step.checks, m.workspace, self._vctx(ctx))
                for c, ok, d in results:
                    m.add_evidence(c, ok, d)
                passed = bool(results) and all(ok is True for _c, ok, _d in results)
                step.attempts.append({"t": time.time(), "ok": passed, "summary": out.summary[:300],
                                      "statuses": out.statuses[-12:], "stopped": out.stopped})
                if passed:
                    step.status = "doğrulandı"
                    prev.append(f"{step.title}: {out.summary[:200]}")
                    if any(n in VISIBLE_TOOLS and st == "ok" for n, st in out.statuses):
                        self._notify(m, "visible", f"{step.title} — görünür sonuç hazır")
                    m.cursor += 1
                    self._progress(m)
                    break
                failure = "; ".join(f"{getattr(c, 'kind', c)}: {d}" for c, ok, d in results if ok is not True)
                if out.summary:
                    failure += f" | işçinin özeti: {out.summary[:200]}"
                self._progress(m)
            else:
                step.status = "başarısız"
                if m.replans < MAX_REPLANS:
                    if not self._replan(ctx, f"'{step.title}' adımı {MAX_STEP_ATTEMPTS} denemede doğrulanamadı: {failure}"):
                        return "failed"
                    continue
                m.failure_reason = f"'{step.title}' adımı doğrulanamadı ({failure[:200]})"
                self._fail(ctx)
                return "failed"
        return "ok"

    def _final_verify(self, ctx: MissionContext) -> tuple[bool, str]:
        m = ctx.mission
        self._phase(m, "doğrulanıyor", "son ölçütler")
        results = verify.run_all(m.success_criteria, m.workspace, self._vctx(ctx))
        for c, ok, d in results:
            m.add_evidence(c, ok, d)
        failed = [f"{getattr(c, 'kind', c)}: {d}" for c, ok, d in results if ok is not True]
        return (bool(results) and not failed), "; ".join(failed)

    def run(self, mid: str) -> Mission:
        m = self.store.load(mid)
        if m is None:
            raise KeyError(mid)
        self._live[mid] = m
        ctx = self._ctx.setdefault(mid, MissionContext(self, m))
        ctx.mission = m
        deadline = time.monotonic() + self.max_minutes * 60.0
        try:
            if not m.workspace:
                m.workspace = str(workspace.create(m.goal, base=Path(self.ws_base) if self.ws_base else None))
                self._progress(m)
            if not self._plan(ctx):
                return m
            while True:
                if self._execute(ctx, deadline) != "ok":
                    break
                ok, why = self._final_verify(ctx)
                if ok:
                    m.summary = f"{m.method.get('chosen', '')}: {len(m.steps)} adım doğrulandı"
                    self._phase(m, "tamamlandı", "tüm ölçütler geçti")
                    self._notify(m, "done", voice.done_text(m))
                    break
                if m.replans >= MAX_REPLANS:
                    m.failure_reason = f"son kontroller geçmedi ({why[:200]})"
                    self._fail(ctx)
                    break
                if not self._replan(ctx, f"Adımlar bitti ama son ölçütler geçmedi: {why}"):
                    break
        except Exception as exc:  # noqa: BLE001 — motor çökmesi görevi yarım bırakmamalı: dürüst başarısızlık
            m.failure_reason = f"iç hata: {type(exc).__name__}: {str(exc)[:160]}"
            self._fail(ctx)
        finally:
            if m.phase != "tamamlandı":
                for pid in m.processes:
                    kill_tree(pid)
            self.save(m)
            if self.on_finished is not None:
                self.on_finished(m)
        return m


_ENGINE: dict[str, Any] = {}


def get(**hooks) -> Engine:
    """Süreç başına tek motor (S5'te beyin kancalarıyla kurulur)."""
    if "e" not in _ENGINE:
        _ENGINE["e"] = Engine(**hooks)
    return _ENGINE["e"]
