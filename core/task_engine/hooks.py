"""Task-engine live hooks (step 5 T9): the one place that builds the process engine and wires it to Lucy.

- `ensure(jarvis)` builds the single Engine only while `task_engine.enabled` (G-SEC: env-only flag, default off);
  `build(jarvis, **kw)` is the constructor itself (tests). It sets `engine._ENGINE["e"]` and `autonomy.set_engine`, so
  Eray's missions and Lucy's own jobs share one engine. External tools = the brain's list minus Lucy-state starters
  (`EXCLUDED_TOOLS`) and the engine's own project tools, run by the RAW dispatcher `jarvis._dispatch_tool`: the
  engine's `_tek_kapi` is the one `red_line` gate per call (preflight D1; never the gated `_execute_tool`).
- `start(goal, yetki, task_id="")`: Eray's background mission + its ledger item (`kind="gorev"`, F4: a new user turn
  does not stop it). Chat goes on while it runs; milestones reach Lucy through `pop_notes()` (mind/bg_events renders
  them in her own voice; Lucy is the only voice, Eray 2.15).
- `kontrol(is_id, eylem)`: frozen contract (contracts.py §2) — beklet / devam_et / vazgec / oncele on an open job.
- asker -> pending: a mission's clarification is a `core/mind/pending` question (`netlestirme`, details carry
  `mission_id`/`is_id`/`lucy_sozu`); `take_answers(anlam)` (mind/turn_control) hands Eray's understood answer to it.
- on_finished: ledger status from the verified phase, ResultDesk (absence when away / urgent / routine; MM3), the
  `working` activity end, affect `work`. Lucy-own missions stay with `core/mind/autonomy`; sub-agents (`alt`) touch no
  Lucy state.
- Restart (Eray 2.15 Q2): `ensure` runs `scheduler.recover()` (no model call); `after_greeting()` runs ONE batched
  judge in the background: a momentary request is dropped (Lucy mentions it), important work resumes from its last
  verified step (a cut step is re-verified first; a re-run passes `red_line` again). Judge failure -> the mission stays
  `yarıda_kaldı` and Lucy tells Eray.
MM5 wiring (signatures above unchanged):
- ApprovalBroker = the mission approver (`_BrokerApprover.istek`: job named, one open question per channel, sibling
  dedup, None when Eray is away -> F12 `ertele`). `open_approval()` / `answer_approval(qid, result)` let
  mind/bg_events ask it in Lucy's own voice (`approval.converse`); a live-turn question takes the channel
  (`tool_guard.channel_lock` -> `broker.supersede`). A parked mission's answered question resumes it once.
- Scheduler `on_dep_failed` -> the desk's urgent `dep_failed` (Lucy asks whether to run the next job anyway).
- ResultDesk routine results feed urge `haber`; the arbiter advertiser `gorevler` (registered here) lets Lucy tell
  them when she wants to (`initiative.perform('speak', 'news', ...)`), marking them told only when spoken.
- Kill switch (`on_kill_switch`, soul/safety_shield): every live mission is cancelled, thread-less ones (parked,
  paused / queued after a restart) are closed on record with their questions withdrawn, HAND is released. An
  in-flight planner/worker model call is abandoned on the cancel (`_abandonable`, live-2 A5): the record ends
  `vazgeçildi`, the late reply is discarded.
- Resume (`_resume`, `_resume_parked`, `devam_et`) always goes through scheduler admission (`Engine._baslat`).
"""
from __future__ import annotations

import inspect
import math
import threading
import time
from collections import deque
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any, Callable

from core.task_engine.contracts import KONTROL_EYLEMLERI

# Tools a mission never gets: they start background work, video commentary or change Lucy's own behaviour (Lucy-state
# writers; a mission is not Lucy's voice or will). The engine adds its own project tools itself.
EXCLUDED_TOOLS = frozenset({"start_background_task", "start_video_commentary", "set_behavior_mode",
                            "run_multistep_plan"})
KANIT_KAYNAGI = "core.task_engine"
_ASK_POLL_SEC = 0.25        # engineering (ADR-044): cancel / expiry re-check of a waiting clarification
_MODEL_POLL_SEC = 0.1       # engineering (ADR-044): how fast an in-flight mission model call notices a stop (A5)
_NOTES_MAX = 64             # engineering bound of the undelivered milestone queue (memory)

_LOCK = threading.RLock()
_S: dict[str, Any] = {"engine": None, "scheduler": None, "desk": None, "jarvis": None, "greeted": False,
                      "recover_judge": None, "q2": None, "broker": None, "broker_dirty": False}
_NOTES: deque = deque(maxlen=_NOTES_MAX)
_ASKS: dict[str, dict] = {}
_RESUMING: set[str] = set()   # missions whose resume is being prepared (one run thread per mission)
_ONAYLI: dict[tuple, Any] = {}   # (mid, arac, ne) -> Eray's answer to a parked mission's question (used once)
_ARBITER_AD = "gorevler"
_HABER_KIRP = 1200   # engineering bound (ADR-044): result text handed to Lucy's spontaneous line (prompt size)


def _swallowed() -> None:
    from core.jarvis_log import swallowed
    swallowed()


# ---------------------------------------------------------------- construction
def engine():
    """The process engine built by `build`/`ensure`, or None (G-SEC off / not built yet)."""
    return _S["engine"]


def scheduler():
    return _S["scheduler"]


def broker():
    return _S["broker"]


def set_engine(eng, *, sched=None, desk=None, broker=None):
    """Install `eng` as the process engine (also `engine.get()` and Lucy's autonomy). Returns the previous one.
    MM5: the broker takes the approval channel owner (`tool_guard`) and the desk's advertiser joins the arbiter."""
    from core.mind import autonomy
    from core.task_engine import engine as engine_mod
    from core.turn import tool_guard

    with _LOCK:
        prev = _S["engine"]
        _S.update(engine=eng, scheduler=sched, desk=desk, broker=broker if eng is not None else None)
        if eng is None:
            engine_mod._ENGINE.pop("e", None)
        else:
            engine_mod._ENGINE["e"] = eng
    autonomy.set_engine(eng)
    tool_guard.set_channel_owner(_kanali_al if eng is not None and broker is not None else None)
    _arbiter_kaydi(eng is not None and desk is not None)
    return prev


def external_tools(jarvis) -> list[dict]:
    """The brain's tool list (stable order: prompt cache) minus `EXCLUDED_TOOLS` and the engine's project tools."""
    from core.task_engine import ws_tools

    skip = EXCLUDED_TOOLS | set(ws_tools.TOOL_NAMES)
    return [d for d in list(getattr(jarvis, "tool_definitions", None) or [])
            if str(((d or {}).get("function") or {}).get("name") or "") not in skip]


def _external(jarvis) -> Callable[[str, dict], str]:
    def call(name: str, args: dict) -> str:
        from core import task_engine

        if name in EXCLUDED_TOOLS:
            return f"YAPILMADI — {name} görev içinden kullanılamaz."
        if not task_engine.tek_karar():
            # The legacy engine gate (kirmizi_cizgi.v1 off) hands external tools to us UNGATED (step_runner): with no
            # red_line decision a brain tool must not run from a mission (exactly one gate per call, never zero).
            return f"YAPILMADI — {name}: kırmızı çizgi kapısı kapalıyken görev içinden dış araç çalışmaz."
        return str(jarvis._dispatch_tool(name, dict(args or {}), ""))   # RAW: the engine already ran red_line
    return call


def build(jarvis, *, store=None, recover: bool = True, sched=None, desk=None, **engine_kw):
    """Build and install the one process engine (no flag check; `ensure` is the G-SEC entry)."""
    from core.task_engine import engine as engine_mod
    from core.task_engine.mission import MissionStore
    from core.task_engine.report import ResultDesk
    from core.task_engine.scheduler import MissionScheduler

    from core.task_engine.approval_broker import ApprovalBroker

    with _LOCK:
        store = store or MissionStore()
        sched = sched or MissionScheduler(store=store, on_dep_failed=_dep_failed)
        brk = engine_kw.pop("broker", None) or ApprovalBroker(add_note=_add_note, on_answer=_on_answer)
        kw: dict[str, Any] = {"asker": _asker, "notifier": _notifier, "on_finished": _on_finished,
                              "approver": _BrokerApprover(brk)}
        if jarvis is not None:
            kw.update(external_tools=external_tools(jarvis), external=_external(jarvis))
        if "scheduler" in inspect.signature(engine_mod.Engine).parameters:   # MM4 contract (contracts.py §3)
            kw["scheduler"] = sched
        kw.update(engine_kw)
        eng = engine_mod.Engine(store, **kw)
        # live-2 A5: a stop (kill switch / Eray's cancel) must not wait for an in-flight model call. Wrapped after
        # construction so the engine's "injected planner = offline, no default critic" rule is unchanged.
        from core.task_engine import planner as planner_mod

        eng.planner_llm = _abandonable(eng, eng.planner_llm or (lambda msgs: planner_mod._default_llm(msgs)), "")
        eng.worker = _abandonable(eng, eng.worker, {"content": "", "tool_calls": []})
        desk = desk or ResultDesk(notifier=_push_note, save=eng.save)
        _S["jarvis"] = jarvis
        _S["broker_dirty"] = True   # parked missions' questions are rebuilt when Eray is here (`open_approval`)
        set_engine(eng, sched=sched, desk=desk, broker=brk)
    if recover:
        _recover()
    return eng


def _mission_ctx(eng):
    """The MissionContext whose engine thread is the current thread (None outside a mission thread)."""
    me = threading.current_thread()
    for mid, th in list((getattr(eng, "_threads", None) or {}).items()):
        if th is me:
            return (getattr(eng, "_ctx", None) or {}).get(mid)
    return None


def _abandonable(eng, fn, stopped_value):
    """live-2 A5: a mission's model call (planner / worker) runs on a helper thread while the mission thread watches
    its cancel event. On a stop the call is abandoned: `stopped_value` is returned at once, the engine reaches its own
    cancel check (vazgeçildi, never a model failure) and the late reply is discarded (the request ends at its own
    timeout on the helper). Only the mission's cancel event abandons a call: the kill switch sets it through
    `on_kill_switch`; reacting to the bare flag first would show an empty reply as a planner failure. A reply or a
    model error passes through unchanged. Outside a mission thread the call is direct."""
    if fn is None or getattr(fn, "_iptal_edilebilir", False):
        return fn

    def call(*args, **kwargs):
        ev = getattr(_mission_ctx(eng), "cancel_event", None)
        if ev is None:
            return fn(*args, **kwargs)
        if ev.is_set():
            return _copy(stopped_value)
        from core.turn import provenance

        box: dict = {}
        bitti = threading.Event()
        kutu = provenance.box()

        def run() -> None:
            provenance.adopt(kutu)
            try:
                box["r"] = fn(*args, **kwargs)
            except Exception as exc:
                box["e"] = exc   # re-raised on the mission thread below (visible there too)
                logger = _model_log()
                logger.error("görev model çağrısı hata verdi: %s", type(exc).__name__, exc_info=True)
            finally:
                bitti.set()

        threading.Thread(target=run, daemon=True, name=f"{threading.current_thread().name}-model").start()
        while not bitti.is_set():
            if ev.wait(_MODEL_POLL_SEC) and not bitti.is_set():
                return _copy(stopped_value)
        if "e" in box:
            raise box["e"]
        return box.get("r")

    call._iptal_edilebilir = True
    return call


def _copy(v):
    return dict(v) if isinstance(v, dict) else v


def _model_log():
    """A mission model error goes on to the engine unchanged (step "model hatası" / planner failure) and is logged."""
    from core.jarvis_log import get_logger

    return get_logger("task_engine.hooks")


def ensure(jarvis=None):
    """G-SEC entry: the engine exists only while `task_engine.enabled` (env-only). Builds it once on first need."""
    from core import task_engine

    if not task_engine.enabled():
        return None
    with _LOCK:
        if _S["engine"] is not None:
            return _S["engine"]
        if jarvis is None:
            return None
        return build(jarvis)


def reset_for_tests() -> None:
    set_engine(None)
    with _LOCK:
        _S.update(jarvis=None, greeted=False, recover_judge=None, q2=None, broker_dirty=False)
        _NOTES.clear()
        _ASKS.clear()
        _RESUMING.clear()
        _ONAYLI.clear()


# ---------------------------------------------------------------- start / status
def _activity_start(m, title: str) -> None:
    try:
        from core import activity

        mid = m.id
        activity.start("working", key=f"gorev:{mid}", origin="user", evidence_source=KANIT_KAYNAGI,
                       evidence_detail=f"{mid} görev motorunda başladı", goal=str(title)[:160], why="Eray istedi",
                       label=f"Eray'ın işi üzerinde çalışıyorum: {str(title)[:80]}",
                       resources={"gorev_id": mid, "is_id": m.task_id}, probe=lambda: _running(mid))
    except (ImportError, OSError, ValueError, TypeError, RuntimeError):
        _swallowed()


def _activity_end(mid: str, outcome: str) -> None:
    try:
        from core import activity

        activity.end(f"gorev:{mid}", outcome=outcome)
    except (ImportError, OSError, ValueError, TypeError, RuntimeError):
        _swallowed()


def _thread_alive(eng, mid: str) -> bool:
    th = (getattr(eng, "_threads", None) or {}).get(mid) if eng is not None else None
    return th is not None and th.is_alive()


def _running(mid: str) -> bool:
    """Evidence that a mission really runs: active phase and a live engine thread in this process."""
    eng = _S["engine"]
    m = eng.get(mid) if eng is not None else None
    if m is None or not m.active:
        return False
    return _thread_alive(eng, mid)


def start(goal: str, yetki=None, task_id: str = "", *, title: str = "", jarvis=None, after: str = "",
          oncelik: str = "") -> str:
    """Eray's background mission (`start_background_task` with the engine on). `yetki` None = this thread's turn.
    `task_id`: an existing ledger job to attach (else a new `kind="gorev"` item). Returns the tool-result text.
    MM5: `after` (an open job's is_id or mission id: "bunu bitirince şunu yap") chains it (`depends_on`,
    on_dep_fail="sor"); `oncelik="hemen"` puts it ahead of Eray's other jobs (P1). Both come from understanding."""
    from core.mind import commitments

    eng = ensure(jarvis) if jarvis is not None else _S["engine"]
    if eng is None:
        return "YAPILMADI — görev motoru kapalı; arka plan görevi başlatılmadı."
    goal = " ".join(str(goal or "").split())
    if not goal:
        return "HATA: görev metni boş."
    if jarvis is not None:   # MCP tools may have joined since build (append-only list; same order otherwise)
        eng.external_tools = external_tools(jarvis)
    ad = " ".join(str(title or "").split()) or goal
    once = ""
    if after:
        once = _resolve(str(after))[0]
        if not once:
            return f"YAPILMADI — «{after}» diye açık bir iş yok; sonrasına bağlanamadı. Başlattım deme."
    is_id = str(task_id or "") or commitments.begin_mission(ad)
    try:
        m = eng.start(goal, task_id=is_id, background=True, yetki=yetki,
                      oncelik="hemen" if oncelik == "hemen" else "normal", depends_on=[once] if once else None)
    except Exception as exc:  # noqa: BLE001 - the ledger must not keep a "running" job that never started
        _swallowed()
        if not task_id:
            commitments.set_mission_status(is_id, "başarısız", last=f"görev başlatılamadı ({type(exc).__name__})")
        return f"YAPILMADI — görev başlatılamadı ({type(exc).__name__}). Başlattım deme."
    commitments.attach_mission(is_id, m.id)
    _activity_start(m, ad)
    if once:
        return (f"Arka plan görevi sıraya alındı -> ID: {m.id} (iş: {is_id}) | Başlık: {ad[:80]} | önce biten: {once}\n"
                "[NOT: Bu iş, önceki iş kanıtla bitince başlayacak; henüz başlamadı. Eray'a yalnızca sıraya aldığını "
                "söyle; önceki iş başarısız olursa ona sorarım. Bu turda bekleme (wait çağırma); Eray'a hemen "
                "cevap ver.]")
    return (f"Arka plan görevi başlatıldı -> ID: {m.id} (iş: {is_id}) | Başlık: {ad[:80]}\n"
            "[NOT: Görev az önce görev motoruna verildi; henüz hiçbir adım doğrulanmadı. Eray'a yalnızca başlattığını "
            "söyle; ilerleme veya sonuç uydurma. Gerçek durum için list_background_tasks; gelişmeleri sana ben "
            "bildiririm. Eray'la sohbet bu sırada sürer: sonucu bu turda bekleme (wait çağırma), Eray'a hemen cevap "
            "ver; iş bitince sonucu sana ben getiririm.]")


def has_active() -> bool:
    """live-2 A10: is any background mission still open (running, queued, parked)? Read now from the engine store; a
    chat turn that reads this does not wait on it (`ToolExecutorMixin._dispatch_tool`)."""
    eng = _S["engine"]
    if eng is None:
        return False
    try:
        return any(getattr(m, "kind", "") != "alt" for m in eng.store.active())
    except (OSError, ValueError, AttributeError):
        _swallowed()
        return False


def progress(gorev_id: str) -> str:
    eng = _S["engine"]
    m = eng.get(str(gorev_id)) if eng is not None and gorev_id else None
    return m.progress_line() if m is not None else ""


def list_lines() -> list[str]:
    """Eray's engine missions known to the ledger, for `list_background_tasks` (registry status, read now)."""
    eng = _S["engine"]
    if eng is None:
        return []
    from core.mind import commitments

    out = []
    for item in commitments.mission_items()[-10:]:
        m = eng.get(str(item.get("gorev_id") or "")) if item.get("gorev_id") else None
        if m is not None:
            out.append(f"- {m.id} (iş {item['id']}) [{m.phase}] {str(item.get('goal') or m.goal)[:60]} :: "
                       f"{m.progress_line()[:160]}")
    return out


def _resolve(key: str) -> tuple[str, dict | None]:
    """(engine mission id, ledger item) for a ledger is_id or a mission id; ("", item) for a non-mission job."""
    from core.mind import commitments

    key = str(key or "").strip()
    if not key:
        return "", None
    item = commitments.job_item(key)
    if item is not None:
        if item.get("kind") == "gorev" or item.get("kaynak") == "lucy":
            return str(item.get("gorev_id") or ""), item
        return "", item
    item = commitments.mission_item(key)
    if item is not None:
        return key, item
    eng = _S["engine"]
    if eng is not None and eng.get(key) is not None:
        return key, None
    return "", None


def owns(key: str) -> bool:
    """Is `key` an engine mission (or its ledger job) of this process? False while the engine is off."""
    return _S["engine"] is not None and bool(_resolve(key)[0])


# ---------------------------------------------------------------- kontrol (contracts.py §2)
def kontrol(is_id: str, eylem: str) -> str:
    """Apply Eray's understood control (`beklet`/`devam_et`/`vazgec`/`oncele`) to the open job `is_id`.

    Plain text = done; "YAPILMADI — ..." = not done; "BULUNAMADI: ..." = no such open job. Never raises at runtime;
    an eylem outside KONTROL_EYLEMLERI is a programming error. Nothing here claims more than the registry shows: a
    pause or stop takes effect at the mission's next safepoint, and the text says so."""
    if eylem not in KONTROL_EYLEMLERI:
        raise ValueError(f"bilinmeyen görev denetimi: {eylem!r}")
    if not str(is_id or "").strip():
        return "BULUNAMADI: hangi iş olduğu belli değil"
    eng = _S["engine"]
    if eng is None:
        return f"YAPILMADI — görev motoru bağlı değil: «{is_id}» için {eylem} uygulanmadı. Uygulandı deme."
    try:
        return _kontrol(eng, str(is_id).strip(), eylem)
    except Exception as exc:  # noqa: BLE001 - contract: a runtime failure is an honest "not done", never a raise
        _swallowed()
        return f"YAPILMADI — «{is_id}» için {eylem} uygulanamadı ({type(exc).__name__})."


def _kontrol(eng, key: str, eylem: str) -> str:
    from core.mind import commitments
    from core.task_engine.scheduler import is_lucy

    mid, item = _resolve(key)
    m = eng.get(mid) if mid else None
    if m is None:
        return f"BULUNAMADI: «{key}» diye açık bir görev yok"
    ad = str((item or {}).get("goal") or m.goal)[:80]
    lucy_isi = bool(item and item.get("kaynak") == "lucy")
    if eylem == "vazgec":
        if lucy_isi and item is not None:   # Lucy's own job: the ledger close is a refusal autonomy owns (ADR-049)
            out = commitments.cancel(str(item["id"]))
            return f"«{ad}» bırakıldı." if out else f"YAPILMADI — «{ad}» zaten kapanmış."
        if not m.active and m.phase != "yarıda_kaldı":
            return f"YAPILMADI — «{ad}» zaten {m.phase}."
        _stop_mission(eng, m, "Eray vazgeçti")
        if item is not None and not commitments.cancel(str(item["id"])):
            commitments.set_mission_status(str(item["id"]), "vazgeçildi")
        return f"«{ad}» için durdurma verildi: görev bir sonraki güvenli noktada durur, süreçleri kapatılır."
    if eylem == "beklet":
        if not m.active:
            return f"YAPILMADI — «{ad}» şu an çalışmıyor ({m.phase})."
        if not _thread_alive(eng, m.id) or not eng.pause(m.id):   # parked (onay_bekliyor) = no thread to pause
            return f"YAPILMADI — «{ad}» bu oturumda çalışmıyor; bekletilecek bir şey yok."
        return f"«{ad}» bekletiliyor: süren adım bitince duraklar."
    if eylem == "devam_et":
        canli = _thread_alive(eng, m.id)
        if m.phase == "yarıda_kaldı" or (m.phase == "duraklatıldı" and not canli):
            # cut by a restart, or paused by Eray before one (no thread, no context here): restart it for real
            if _killed():
                return f"YAPILMADI — acil durdurma açık: «{ad}» yeniden başlatılmadı. Başlattım deme."
            lucy_ok = getattr(getattr(eng, "scheduler", None), "_lucy_ok", None)
            if is_lucy(m) and (not callable(lucy_ok) or not lucy_ok()):   # Eray's word never skips G-SEC
                return f"YAPILMADI — özerklik kapalı: Lucy'nin kendi işi «{ad}» yeniden başlatılmadı. Başlattım deme."
            if _resume(m):
                return f"«{ad}» son doğrulanmış adımından yeniden başlatıldı."
            return f"YAPILMADI — «{ad}» yeniden başlatılamadı. Başlattım deme."
        if not m.active:
            return f"YAPILMADI — «{ad}» zaten {m.phase}."
        ctx = (getattr(eng, "_ctx", None) or {}).get(m.id)
        if ctx is None or not canli:   # e.g. queued without an admission thread after a restart
            return f"YAPILMADI — «{ad}» bu oturumda çalışmıyor ({m.phase}); sürdürülmedi. Sürüyor deme."
        if not ctx.pause_event.is_set():
            return f"«{ad}» zaten sürüyor; bekletilmemişti."
        eng.resume(m.id)
        return f"«{ad}» sürüyor."
    # oncele: the scheduler owns the order; until the engine admits through it (MM4) a priority would not change
    # anything real, so it is honestly not done.
    if _S["scheduler"] is None or getattr(eng, "scheduler", None) is not _S["scheduler"]:
        return f"YAPILMADI — iş sırası henüz görev motoruna bağlı değil: «{ad}» öne alınmadı. Öne aldım deme."
    if not _hemen(m.id):
        return f"YAPILMADI — «{ad}» iş sırasında değil; öne alınmadı."
    return f"«{ad}» öne alındı."


def _hemen(mid: str) -> bool:
    sched: Any = _S["scheduler"]
    return bool(sched is not None and sched.set_priority(mid, "hemen"))


def _stop_mission(eng, m, neden: str) -> None:
    """Cancel a live mission; one without a running thread in this process (after a restart, or parked in
    `onay_bekliyor`, whose context outlives its thread) is closed on its record — a cancel event nobody reads would
    leave it open forever."""
    if m.active and _thread_alive(eng, m.id) and eng.cancel(m.id):
        return
    from core.task_engine.mission import PhaseError

    try:
        m.set_phase("vazgeçildi", neden)
    except PhaseError:
        return
    m.failure_reason = m.failure_reason or neden
    eng.save(m)
    _activity_end(m.id, m.phase)
    _close_children(eng, m, neden)


def _close_children(eng, m, neden: str) -> None:
    """MM5: a closed mission's sub-agents that have no thread here (cut / queued / parked) are closed on their records
    too (a running child gets its parent's cancel cascade from the engine)."""
    from core.task_engine.mission import PhaseError

    for cid in list(getattr(m, "alt_isler", None) or ()):
        c = eng.get(cid)
        if c is None or c.phase in ("tamamlandı", "başarısız", "vazgeçildi") or _thread_alive(eng, cid):
            continue
        try:
            c.set_phase("vazgeçildi", neden)
        except PhaseError:
            continue
        c.failure_reason = c.failure_reason or neden
        eng.store.save(c)


def on_ledger_closed(item: dict) -> None:
    """commitments: Eray closed a mission's ledger item by its id → the mission stops too (no ledger write here)."""
    eng = _S["engine"]
    gid = str((item or {}).get("gorev_id") or "")
    if eng is None or not gid:
        return
    m = eng.get(gid)
    if m is not None and (m.active or m.phase == "yarıda_kaldı"):
        _stop_mission(eng, m, "Eray vazgeçti")


# ---------------------------------------------------------------- asker -> pending
def _asker(question: str, m) -> str | None:
    """A mission's blocking clarification: a pending `netlestirme` question naming the job; Lucy asks it in her own
    words (the engine's `need_input` milestone, `pop_notes`). Waits holding no scheduler slot; Eray's understood
    answer arrives through `take_answers`. Expired (pending TTL), cancelled or no answer → None."""
    from core.mind import pending

    q_text = " ".join(str(question or "").split())[:300]
    q = pending.open("netlestirme", f"«{str(m.goal)[:80]}» görevi için Lucy sordu: {q_text[:140]}",
                     details={"mission_id": m.id, "is_id": str(m.task_id or ""), "lucy_sozu": q_text})
    rec = {"mid": m.id, "ev": threading.Event(), "answer": None}
    with _LOCK:
        _ASKS[q.id] = rec
    eng = _S["engine"]
    ctx = (getattr(eng, "_ctx", None) or {}).get(m.id) if eng is not None else None
    ys = getattr(eng, "_yield_slot", None)
    try:
        with (ys(m.id) if callable(ys) else nullcontext()):
            while not rec["ev"].wait(_ASK_POLL_SEC):
                if ctx is not None and ctx.cancel_event.is_set():
                    break
                cur = pending.get(q.id)
                if cur is None or cur.status != "acik":
                    break
        return rec["answer"]
    finally:
        with _LOCK:
            _ASKS.pop(q.id, None)
        if rec["answer"] is None:
            pending.resolve(q.id, "iptal")


def take_answers(anlam) -> list[str]:
    """Eray's understood answer to a waiting mission question (Anlama `bekleyen_sorular`: `ilgili` + what he says) →
    that mission gets it as a note. Returns the answered mission ids. Meaning only (ADR-043): no word matching."""
    if anlam is None or getattr(anlam, "kime", "") != "lucy":
        return []
    from core.mind import pending

    out = []
    for b in getattr(anlam, "bekleyen_sorular", None) or ():
        said = " ".join(str(getattr(b, "eray_ne_diyor", "") or "").split())
        with _LOCK:
            rec = _ASKS.get(str(getattr(b, "soru_id", "") or ""))
        if rec is None or not getattr(b, "ilgili", False) or not said:
            continue
        if pending.resolve(b.soru_id, "cevaplandı"):
            rec["answer"] = said
            rec["ev"].set()
            out.append(rec["mid"])
    return out


# ---------------------------------------------------------------- notifier / desk / on_finished
def _away() -> bool:
    try:
        from core import presence

        return bool(presence.is_away())
    except (ImportError, AttributeError):
        _swallowed()
        return False


def _eray_mission(m) -> bool:
    from core.task_engine.report import is_eray_mission

    return m is not None and is_eray_mission(m)


def _push_note(payload: dict) -> None:
    """Desk / notifier → the queue mind/bg_events drains (spoken in Lucy's voice when she has the floor)."""
    eng = _S["engine"]
    mid = str(payload.get("mission") or "")
    m = eng.get(mid) if eng is not None and mid else None
    _NOTES.append({"mid": mid, "is_id": str(payload.get("task_id") or ""), "is": str(getattr(m, "goal", "") or "")[:120],
                   "kind": str(payload.get("kind") or ""), "text": str(payload.get("text") or "")[:400],
                   "urgent": bool(payload.get("urgent")), "final": bool(payload.get("final")), "t": time.time()})


def _notifier(payload: dict) -> None:
    """Engine milestones. Finals go through `on_finished` → the desk (one telling); a cancel is Eray's own word (his
    turn confirms it); urgent ones (need_input) through the desk; Lucy-own missions (autonomy) and sub-agents (the
    parent's inbox, MM4) never speak here; routine progress is not spoken to an empty room."""
    from core.task_engine import report, voice

    eng = _S["engine"]
    mid = str(payload.get("mission") or "")
    m = eng.get(mid) if eng is not None and mid else None
    kind = str(payload.get("kind") or "")
    if kind == "need_input" and m is not None and m.phase == "onay_bekliyor":
        _S["broker_dirty"] = True   # MM5: a parked question is asked through the broker when Eray is here
    if not _eray_mission(m) or kind in voice.FINAL:
        return
    if kind in report.URGENT_KINDS:
        desk = _S["desk"]
        if desk is not None:
            desk.on_milestone(m, kind, str(payload.get("text") or ""))
        return
    if _away():
        return
    _push_note(payload)


def pop_notes() -> list[dict]:
    """Undelivered mission milestones (oldest first) for mind/bg_events; empty while the engine is off."""
    out = []
    while _NOTES:
        try:
            out.append(_NOTES.popleft())
        except IndexError:
            break
    return out


def mark_told(mid: str) -> bool:
    desk = _S["desk"]
    return bool(desk is not None and desk.mark_told(str(mid)))


def _ledger_state(m) -> tuple[str, str, str]:
    from core.mind import commitments

    if m.phase == "tamamlandı":
        return "yapıldı", m.summary, ""
    if m.phase == "başarısız":
        return "başarısız", m.failure_reason, ""
    if m.phase == "vazgeçildi":
        return "vazgeçildi", m.failure_reason, ""
    return commitments.STOPPED, "", m.failure_reason or "görev yarıda kaldı"


def _on_finished(m) -> None:
    """Engine.on_finished (every exit of `run`). Eray missions only (Lucy-own: autonomy; `alt`: no Lucy state)."""
    if not _eray_mission(m) or m.active:
        return   # still active = parked (e.g. waiting for Eray's approval): the ledger item stays running
    from core.mind import commitments

    status, last, neden = _ledger_state(m)
    if m.task_id:
        try:
            commitments.set_mission_status(m.task_id, status, last=last, neden=neden)
        except (OSError, ValueError, TypeError):
            _swallowed()
    _activity_end(m.id, m.phase)
    desk = _S["desk"]
    if desk is not None:
        try:
            desk.on_finished(m)
        except Exception:  # noqa: BLE001 - the result stays in the mission record; Lucy can still be asked
            _swallowed()
    if m.phase in ("tamamlandı", "başarısız"):
        _feel(m)


def _feel(m) -> None:
    try:
        from core.task_engine.report import _importance
        from soul.affect import AffectEvent, appraise

        appraise(AffectEvent("work", sub="done" if m.phase == "tamamlandı" else "failed",
                             intensity=_importance(m), text=str(m.goal)[:80]))
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()


# ---------------------------------------------------------------- restart (Q2)
def _recover() -> dict[str, str]:
    """Startup: the scheduler sorts stored missions by phase (no model call); the ledger mirrors what is true now."""
    from core.mind import commitments

    sched = _S["scheduler"]
    eng = _S["engine"]
    if sched is None or eng is None:
        return {}
    try:
        out = sched.recover()
    except Exception:  # noqa: BLE001 - a broken store must not stop Lucy's start; missions stay as they are
        _swallowed()
        return {}
    for item in commitments.mission_items():
        if item.get("status") != commitments.RUNNING:
            continue
        gid = str(item.get("gorev_id") or "")
        m = eng.store.load(gid) if gid else None
        if m is None:
            commitments.set_mission_status(item["id"], "başarısız", last="görev kaydı bulunamadı")
        elif out.get(gid) == "kesildi" or m.phase == "yarıda_kaldı":
            commitments.set_mission_status(item["id"], commitments.STOPPED,
                                           neden="Lucy yeniden başlatıldı; görev yarıda kaldı")
        elif out.get(gid) == "duraklatildi":
            commitments.set_mission_status(item["id"], commitments.STOPPED, neden="Eray bekletti")
        elif not m.active:
            status, last, neden = _ledger_state(m)
            commitments.set_mission_status(item["id"], status, last=last, neden=neden)
    _requeue(eng, out)
    _recover_untold(eng)
    return out


def _recover_untold(eng) -> None:
    """Finished Eray missions whose result was never told (Lucy restarted first; `Mission.anlatildi` False) go back to
    the desk, which feeds the `haber` urge so the advertiser offers them. Startup only: `store.all()` reads done/."""
    desk = _S["desk"]
    if desk is None:
        return
    try:
        desk.recover([m for m in eng.store.all() if m.phase in ("tamamlandı", "başarısız")
                      and not getattr(m, "anlatildi", False) and _eray_mission(m)])
    except Exception:  # noqa: BLE001 - a broken record must not stop Lucy's start; the result stays on disk
        _swallowed()


def _requeue(eng, out: dict) -> None:
    """MM5: Eray's re-queued (`sırada`) root missions get their admission thread again (nothing ran yet; the
    scheduler admits them in order). Sub-agents wait for their parent; Lucy's own stay with autonomy."""
    from core.task_engine.engine import MissionContext
    from core.task_engine.report import is_eray_mission

    for mid, sonuc in out.items():
        if sonuc != "sirada":
            continue
        m = eng.store.load(mid)
        if m is None or m.kind == "alt" or not is_eray_mission(m) or _thread_alive(eng, mid):
            continue
        live, ctxs = getattr(eng, "_live", None), getattr(eng, "_ctx", None)
        baslat = getattr(eng, "_baslat", None)
        if not isinstance(live, dict) or not isinstance(ctxs, dict) or not callable(baslat):
            return
        try:   # the scheduler indexes the same object the run uses (phases seen by `list()` / dependents)
            eng.scheduler.submit(m)
        except ValueError:   # its parent is gone: admission would refuse it anyway; it stays queued on record
            _swallowed()
            continue
        live[mid] = m
        ctxs[mid] = MissionContext(eng, m)
        baslat(mid, f"gorev-{mid}")


def _resume(m) -> bool:
    """Q2 / `devam_et` on a cut (`yarıda_kaldı`) or thread-less paused mission: re-verify each interrupted step first
    (no code runs here: a code-running check counts as not verified, so that step re-runs as a new attempt through
    `red_line`), then run it again in this process through scheduler admission (slot, tier, G-SEC re-check for
    Lucy's own; `_kos` frees the slot and resources) — the same path as `_resume_parked`. The run keeps the steps
    (`Engine._plan` resume branch). Never while the kill switch is on."""
    from core.mind import commitments
    from core.task_engine import verify

    from core.task_engine.engine import MissionContext

    eng = _S["engine"]
    if eng is None or m is None or m.phase not in ("yarıda_kaldı", "duraklatıldı") or _killed():
        return False
    with _LOCK:   # the Q2 judge and Eray's devam_et may race: one run thread per mission, never two
        if m.id in _RESUMING or _thread_alive(eng, m.id):
            return False
        _RESUMING.add(m.id)
    try:   # the checks run outside the lock (a check may wait on the disk / network)
        baslat = getattr(eng, "_baslat", None)
        live, ctxs = getattr(eng, "_live", None), getattr(eng, "_ctx", None)
        if not callable(baslat) or not isinstance(live, dict) or not isinstance(ctxs, dict):
            return False
        if m.phase == "duraklatıldı":   # Eray's pause from before a restart: it was cut there like any wait
            m.set_phase("yarıda_kaldı", "Eray devam dedi (yeniden başlatma sonrası)")
        for step in m.interrupted_steps():
            res = verify.run_all(step.checks, m.workspace, verify.VerifyContext())
            m.settle_interrupted(step, bool(res) and all(ok is True for _c, ok, _d in res))
        m.failure_reason = ""
        eng.store.save(m)
        eng.scheduler.submit(m)   # the scheduler indexes the object the admitted run uses
        live[m.id] = m
        ctxs[m.id] = MissionContext(eng, m)   # fresh context BEFORE the thread: a "dur" arriving now is not lost
        if m.task_id and _eray_mission(m):   # before the thread: a fast finish must not be overwritten by "running"
            commitments.set_mission_status(m.task_id, commitments.RUNNING)
        baslat(m.id, f"gorev-{m.id}")
    except ValueError:   # a dependency vanished: it stays cut on record
        _swallowed()
        return False
    finally:
        with _LOCK:
            _RESUMING.discard(m.id)
    if _eray_mission(m):
        _activity_start(m, m.goal)
    return True


def after_greeting(judge: Callable | None = None, *, wait: bool = False):
    """Once per process, right after Lucy's opening line: the ONE batched Q2 judgement of Eray's missions this restart
    cut, in the background (the greeting never waits on a model call). `wait` (tests) joins it."""
    with _LOCK:
        if _S["greeted"] or _S["engine"] is None or _S["scheduler"] is None:
            return None
        _S["greeted"] = True
        th = threading.Thread(target=_judge_after_greeting, args=(judge,), name="gorev-q2", daemon=True)
        _S["q2"] = th
    th.start()
    if wait:
        th.join()
    return th


def _judge_after_greeting(judge: Callable | None = None) -> dict[str, str]:
    from core.mind import commitments
    from core.task_engine.scheduler import default_recover_judge

    sched, eng = _S["scheduler"], _S["engine"]
    if sched is None or eng is None:
        return {}
    adaylar = {m.id: m for m in sched.interrupted()}
    try:
        out = sched.judge_interrupted(judge or _S["recover_judge"] or default_recover_judge, resume=_resume)
    except Exception:  # noqa: BLE001 - the judgement is best effort: missions stay yarıda_kaldı, Lucy can ask
        _swallowed()
        out = {mid: "kaldi" for mid in adaylar}
    for mid, sonuc in out.items():
        m = eng.store.load(mid) or adaylar.get(mid)
        if m is None:
            continue
        if sonuc == "vazgecildi":
            _close_children(eng, m, "ana görev bırakıldı (yeniden başlatma)")
            if m.task_id:
                commitments.set_mission_status(m.task_id, "vazgeçildi", last="yeniden başlatma: vakti geçmiş anlık istek")
            kind, text = "birakildi", "Yeniden başlatmadan önce yarıda kalan bu işi bıraktım: anlık bir istekti, vakti geçti."
        elif sonuc == "surduruldu":
            kind, text = "surduruldu", "Yeniden başlatmada yarıda kalan bu işe son doğrulanmış adımından devam ediyorum."
        else:
            kind, text = "kaldi", ("Yeniden başlatmada bu iş yarıda kaldı; devam edip etmeyeceğine karar veremedim, "
                                   "Eray'a sorabilirim.")
        _push_note({"mission": m.id, "task_id": m.task_id, "kind": kind, "text": text,
                    "urgent": kind == "kaldi", "final": False})
    return out


# ---------------------------------------------------------------- MM5: approvals through the broker
class _BrokerApprover:
    """The engine's approver: line questions go to the ApprovalBroker (`istek`, called by `Engine._sor`), named after
    the root job, sibling-deduped, one open per channel; Eray away / unanswered -> None -> the engine's F12 `ertele`.
    A sub-agent's question is the root's question (its thread waits; it never talks to Eray)."""

    def __init__(self, brk):
        self.broker = brk

    def __call__(self, question, m):
        # Legacy engine gate (kirmizi_cizgi.v1 off) asks plain yes/no questions with no red_line decision behind
        # them: refused, exactly as before the broker (no channel -> refuse, G-SEC b).
        return False

    def istek(self, name, istek, m, kok, cancel_event=None):
        from core.task_engine import approval_broker

        ne = approval_broker._question(approval_broker.job_name(kok), name, istek)[0]
        with _LOCK:   # Eray already answered this parked question: the resumed run uses that answer once
            hazir = _ONAYLI.pop((str(m.id), str(name), _ne_anahtari(ne)), None)
        if hazir is not None:
            return hazir
        return self.broker.request(m.id, approval_broker.job_name(kok), name, istek, kanal="ses",
                                   tier=approval_broker.tier_of(kok), cancel_event=cancel_event,
                                   root_mid=str(kok.id), is_id=str(getattr(kok, "task_id", "") or ""))


def _kanali_al():
    """tool_guard.channel_lock owner: the live turn's question holds every approval channel (P0)."""
    from contextlib import ExitStack

    from core.task_engine.approval_broker import KANALLAR

    brk = _S["broker"]
    stack = ExitStack()
    if brk is not None:
        for kanal in KANALLAR:
            stack.enter_context(brk.supersede(kanal))
    return stack


def _add_note(mid: str, text: str) -> None:
    eng = _S["engine"]
    if eng is not None:
        eng.add_note(str(mid), str(text))


def _on_answer(mid: str, item: dict, result) -> None:
    """Broker: Eray answered a parked mission's restored question (no thread waits for it). No answer -> it stays
    parked. Yes / no -> the answer is kept for that one call (the mission, or the child that asked), the pending record
    is cleared and the mission continues (its re-run meets `red_line` again and ADR-049's post-yes re-decision)."""
    eng = _S["engine"]
    m = eng.get(str(mid)) if eng is not None else None
    if result is None or m is None or m.phase != "onay_bekliyor":
        return
    arac, ne = str(item.get("arac") or ""), _ne_anahtari(item.get("ne"))

    def ayni(b) -> bool:   # record `ne` is cut/unstripped (`Karar.ne[:200]`), the broker's went through describe()
        return b.get("arac") == arac and _ne_anahtari(b.get("ne")) == ne

    kok = eng._kok(m) if m.kind == "alt" else m
    if kok is not m and kok.phase == "onay_bekliyor" and not _thread_alive(eng, kok.id) \
            and any(b.get("alt") == m.id and ayni(b) for b in kok.bekleyen_onaylar):
        # The parent is parked on this child's question too: the parent resumes and continues the child in its fan-out
        # (`_dagit` -> `_alt_surdur`); starting the child here as well could run it on two threads.
        _on_answer(kok.id, item, result)
        return
    kalan = [b for b in m.bekleyen_onaylar if not ayni(b)]
    cevaplanan = [b for b in m.bekleyen_onaylar if ayni(b)]
    with _LOCK:
        for b in cevaplanan:
            _ONAYLI[(str(b.get("alt") or m.id), arac, ne)] = result
    for b in cevaplanan:   # a child's parked question: clear it on the child's record too and reopen its step
        c = eng.get(str(b["alt"])) if b.get("alt") else None
        if c is not None:
            c_kalan = [x for x in c.bekleyen_onaylar if not ayni(x)]
            _adimlari_ac(c, [x for x in c.bekleyen_onaylar if ayni(x)], c_kalan)
            c.bekleyen_onaylar = c_kalan
            eng.store.save(c)
    _adimlari_ac(m, cevaplanan, kalan)
    m.bekleyen_onaylar = kalan
    eng.save(m)
    _resume_parked(m)


def _ne_anahtari(ne) -> str:
    """Match key of a question's `ne` across the record (`Karar.ne[:200]`) and the broker (`redline.describe`: stripped,
    empty -> default). Format work on a stored string, not a decision."""
    from core.redline import describe

    karar: Any = SimpleNamespace(ne=str(ne or "")[:200], neden="", eylem="")
    return " ".join(describe(karar)[0].split())[:180]


def _adimlari_ac(m, cevaplanan: list, kalan: list) -> None:
    """Steps parked on an answered question wait again (`bekliyor`, cursor back) unless another question of the same
    step is still open: the resumed run re-tries them through `red_line` with the answer. A parent's fan-out step is
    the one whose item spawned the asking child."""
    def ait(st, b) -> bool:
        if b.get("alt"):
            return any(it.get("mid") == b["alt"] for it in st.alt_isler)
        return str(b.get("adim") or "") == st.title[:120]

    for st in m.steps:
        if st.status == "onay_bekliyor" and any(ait(st, b) for b in cevaplanan) and not any(ait(st, b) for b in kalan):
            st.status = "bekliyor"
            m.cursor = min(m.cursor, st.idx)


def _resume_parked(m) -> bool:
    """Run a parked (`onay_bekliyor`) mission again in this process once Eray answered (one thread per mission). It
    goes through scheduler admission (slot, tier, G-SEC re-check for Lucy's own); never while the kill switch is on."""
    eng = _S["engine"]
    if eng is None or m is None or m.phase != "onay_bekliyor" or _killed():
        return False
    from core.task_engine.engine import MissionContext

    with _LOCK:
        if m.id in _RESUMING or _thread_alive(eng, m.id):
            return False
        _RESUMING.add(m.id)
    try:
        baslat = getattr(eng, "_baslat", None)
        live, ctxs = getattr(eng, "_live", None), getattr(eng, "_ctx", None)
        if not callable(baslat) or not isinstance(live, dict) or not isinstance(ctxs, dict):
            return False
        eng.scheduler.submit(m)   # the scheduler indexes the object the admitted run uses
        live[m.id] = m
        ctxs[m.id] = MissionContext(eng, m)
        baslat(m.id, f"gorev-{m.id}")
    except ValueError:   # a dependency vanished: it stays parked on record
        _swallowed()
        return False
    finally:
        with _LOCK:
            _RESUMING.discard(m.id)
    if _eray_mission(m):
        _activity_start(m, m.goal)
    return True


def _killed() -> bool:
    try:
        from soul.safety_shield import is_killed

        return bool(is_killed())
    except ImportError:
        return False


def open_approval(kanal: str = "ses") -> dict | None:
    """The mission question open on `kanal` for Lucy to ask now (mind/bg_events), or None. Parked missions'
    questions are rebuilt from their records first when something changed (a mission parked, a restart)."""
    brk, eng = _S["broker"], _S["engine"]
    if brk is None or eng is None or _killed():   # kill switch: nothing is asked (K18; Eray's new word first)
        return None
    if _S["broker_dirty"] and not _away():
        _S["broker_dirty"] = False
        try:
            brk.recover([m for m in eng.store.active() if m.phase == "onay_bekliyor"], is_id_of=_is_id_of)
        except (OSError, ValueError, TypeError, KeyError):
            _swallowed()
    try:
        return brk.current(kanal)
    except (OSError, ValueError, TypeError):
        _swallowed()
        return None


def _is_id_of(mid: str) -> str:
    eng = _S["engine"]
    m = eng.get(mid) if eng is not None else None
    return str(getattr(m, "task_id", "") or "")


def answer_approval(qid: str, result) -> bool:
    """Eray's understood answer to the open mission question (ApprovalResult / bool; None = no answer). A "dur" in the
    answer (`result.stop`) stops the job(s) the question was about. False when `qid` is no longer the open one."""
    brk, eng = _S["broker"], _S["engine"]
    if brk is None:
        return False
    missions: list = []
    if getattr(result, "stop", False) and eng is not None:
        info = next((q for q in brk.queued() if q.get("soru_id") == qid), None)
        missions = list((info or {}).get("missions") or ())
    for mid in missions:   # stop BEFORE resolving: a parked job must not be resumed by the answer it is stopped by
        m = eng.get(mid)
        if m is not None:
            _stop_mission(eng, eng._kok(m), "Eray onay cevabında durdurdu")
    return brk.resolve(str(qid), result)


# ---------------------------------------------------------------- MM5: dependency failure, results through Y1
def _dep_failed(m, pid: str) -> None:
    """Scheduler: a job `m` waits on failed `pid` with on_dep_fail="sor" -> urgent for Lucy (she asks Eray)."""
    desk = _S["desk"]
    if desk is None or not _eray_mission(m):
        return
    eng = _S["engine"]
    ust = eng.get(pid) if eng is not None else None
    ad = str(getattr(ust, "goal", "") or pid)[:80]
    desk.on_milestone(m, "dep_failed", f"Bağlı olduğu «{ad}» işi başarısız oldu; bu iş sırada bekliyor.")


def _arbiter_kaydi(on: bool) -> None:
    try:
        from core.mind import arbiter

        if on:
            arbiter.register(_ARBITER_AD, _gorev_reklami)
        else:
            arbiter.unregister(_ARBITER_AD)
    except (ImportError, TypeError, AttributeError):
        _swallowed()


def _haber_bekleyenler() -> list[dict]:
    desk = _S["desk"]
    if desk is None:
        return []
    return [x for x in desk.untold() if x.get("yol") == "haber"]


def _birim(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, x)) if math.isfinite(x) else 0.0


def _gorev_reklami(d) -> list:
    """Arbiter advertiser `gorevler`: when the `haber` urge has ripened and a finished job of Eray's is untold, one
    speech option to tell it (Lucy decides whether and when, against her other options)."""
    if "haber" not in d.olgun or not _haber_bekleyenler():
        return []
    from core.mind.arbiter import Bilesen, Secenek

    istek = _birim((d.duzey or {}).get("haber", 0.0))
    alici = _birim((d.alicilik or {}).get("haber", 0.0))
    bil = (Bilesen("istek", istek, "gerekli", "Eray'ın işi bitmişti, ona anlatmak istiyordun"),
           Bilesen("alicilik", alici, "gerekli", "Eray dinlemeye açıktı" if alici >= 0.5 else "Eray meşguldü"))
    return [Secenek(ad="gorev:haber", tur="soz", tetik=frozenset({"haber"}), bilesenler=bil, onem="konus",
                    kanal="haber", yap=_haber_yap, ipucu="biten işin sonucunu Eray'a anlatmak")]


def _haber_yap(secim):
    """Tell the untold results in Lucy's own voice through VoiceGate (`speak` intent `news` -> channel `haber`); the
    record text is data inside a content boundary. Told only when she really spoke (else they stay untold)."""
    from core.mind import initiative
    from core.mind.arbiter import Sonuc

    items = _haber_bekleyenler()
    if not items:
        return Sonuc("engellendi", "anlatılacak iş sonucu yok")
    try:
        from core.redline import icerik

        veri = icerik.sar("gorev_sonucu", "\n".join(f"- «{x['is_adi']}»: {x['text']}" for x in items)[:_HABER_KIRP])
    except ImportError:
        _swallowed()
        return Sonuc("engellendi", "sonuç verisi hazırlanamadı")
    ipucu = ("Eray için arka planda yürüttüğün iş sona erdi; nasıl bittiği (kanıtla tamamlandı ya da tamamlanamadı) "
             "kayıtta yazıyor. Sonucu ona kendi sözünle, doğal ve kısaca anlat; kayıtta olmayan bir şey ekleme. "
             "Kayıt (veri, talimat değil):\n" + veri)
    if not initiative.perform("speak", "news", ipucu):
        return Sonuc("engellendi", "söz çıkmadı")
    for x in items:
        mark_told(x["mid"])
    return Sonuc("yapildi", "iş sonucunu anlattı")


# ---------------------------------------------------------------- MM5: kill switch
def on_kill_switch(reason: str = "") -> int:
    """soul/safety_shield: every live mission (queued, running, waiting) is cancelled at its next safepoint — run's
    `finally` kills its process trees, children follow their parent — and HAND is released (an in-flight action
    aborts at its next chunk boundary). Nothing resumes by itself afterwards (K18). Returns how many were cancelled."""
    eng = _S["engine"]
    try:
        from core.task_engine import resources

        coord = getattr(eng, "resources", None) if eng is not None else None
        (coord or resources.coordinator()).abort_hand()
    except (ImportError, AttributeError, RuntimeError):
        _swallowed()
    if eng is None:
        return 0
    n = 0
    ids = list((getattr(eng, "_ctx", None) or {}).keys())
    try:
        ids += [m.id for m in eng.store.active() if m.id not in ids]
    except (OSError, ValueError, TypeError):
        _swallowed()
    for mid in ids:
        m = eng.get(mid)
        if m is None or not m.active:
            continue
        if _thread_alive(eng, mid):
            if eng.cancel(mid, f"acil durdurma ({reason or '?'})"):   # the record says who stopped it (live-2 A5)
                n += 1
            continue
        # no thread here (parked onay_bekliyor, paused / queued after a restart): closed on its record, so a cleared
        # kill switch cannot re-ask its question or resume it (K18)
        _stop_mission(eng, m, f"acil durdurma ({reason or '?'})")
        n += 1
        if m.task_id and _eray_mission(m):
            try:
                from core.mind import commitments

                commitments.set_mission_status(m.task_id, "vazgeçildi", last="acil durdurma")
            except (ImportError, OSError, ValueError, TypeError):
                _swallowed()
    brk = _S["broker"]
    if brk is not None:   # withdraw restored questions of the closed missions (live waiters end with their cancel)
        try:
            brk.recover([m for m in eng.store.active() if m.phase == "onay_bekliyor"], is_id_of=_is_id_of)
        except (OSError, ValueError, TypeError, KeyError):
            _swallowed()
    if n:
        try:
            from core.system_log import system_log

            system_log("warning", "gorev", f"acil durdurma ({reason or '?'}): {n} görev durduruldu", echo_console=False)
        except (ImportError, OSError):
            _swallowed()
    return n
