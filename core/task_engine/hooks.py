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
- Restart (Eray 2.15 Q2): `ensure` runs `scheduler.recover()` (no model call). Lucy owns her unfinished work:
  `after_greeting()` (and Eray's return, a parent failing, his answer to her question) runs `review_backlog` in the
  background — ONE model call over every open item with its real record; per item she resumes, re-runs (a failed
  parent too, so its dependent proceeds), finishes another way, drops (Eray's drop told once, with the reason) or asks
  Eray once; one line of hers covers the whole review. A resume re-verifies a cut step; every re-run passes `red_line`.
  Durable record per mission (`Mission.geri_bakis`): nothing is raised twice across restarts. Bad judgement -> nothing
  moves, nothing is said.
MM5 wiring (signatures above unchanged):
- ApprovalBroker = the mission approver (`_BrokerApprover.istek`: job named, one open question per channel, sibling
  dedup, None when Eray is away -> F12 `ertele`). `open_approval()` / `answer_approval(qid, result)` let
  mind/bg_events ask it in Lucy's own voice (`approval.converse`); a live-turn question takes the channel
  (`tool_guard.channel_lock` -> `broker.supersede`). A parked mission's answered question resumes it once.
- Scheduler `on_dep_failed` -> Lucy's backlog review (she decides what happens to the waiting job).
- ResultDesk routine results feed urge `haber` and wake her life loop; `untold_news()` puts them in her snapshot and
  she tells them when she wants to, in her own words (`self_act` marks them told only when spoken).
- Kill switch (`on_kill_switch`, soul/safety_shield): every live mission is cancelled, thread-less ones (parked,
  paused / queued after a restart) are closed on record with their questions withdrawn, HAND is released. An
  in-flight planner/worker model call is abandoned on the cancel (`_abandonable`, live-2 A5): the record ends
  `vazgeçildi`, the late reply is discarded.
- Resume (`_resume`, `_resume_parked`, `devam_et`) always goes through scheduler admission (`Engine._baslat`).
"""
from __future__ import annotations

import inspect
import threading
import time
from collections import deque
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any, Callable

from core.budget_pause import PAUSE_PREFIX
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
                      "backlog_judge": None, "review": None, "review_again": False, "broker": None,
                      "broker_dirty": False}
_NOTES: deque = deque(maxlen=_NOTES_MAX)
_ASKS: dict[str, dict] = {}
_RESUMING: set[str] = set()   # missions whose resume is being prepared (one run thread per mission)
_ONAYLI: dict[tuple, Any] = {}   # (mid, arac, ne) -> Eray's answer to a parked mission's question (used once)
_HABER_KIRP = 1200   # engineering bound (ADR-044): untold result text handed to her snapshot (prompt size)
_GOREV_METNI = 600   # engineering bound (ADR-044): a mission goal / reason as it reaches Lucy's reasoning (prompt size)
_NOT_METNI = 1200    # engineering bound (ADR-044): one queued note's text (her review line, a milestone)
_GERI_BAKIS_UFKU_SN = 3 * 86400.0   # engineering (ADR-044): how far back a failed job of Eray's is "recent" for review
_GERI_BAKIS_SINIRI = 12   # engineering (ADR-044): items in one review call (prompt size); the rest join the next one
_SORU_OMRU_SN = 1800.0    # engineering (ADR-044): how long her backlog question stays matchable to Eray's words
_BACKLOG_ASKS: dict[str, tuple[str, str]] = {}   # open backlog question id -> (mission id, state signature)
_SOZ_BEKLIYOR: set[tuple[str, str]] = set()     # (mid, imza) decided this process, its line not yet handed to speech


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
    MM5: the broker takes the approval channel owner (`tool_guard`)."""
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
    if eng is not None:   # the daily LLM budget reset re-runs her backlog review: budget-paused missions continue
        try:
            from core import llm_gateway

            llm_gateway.on_budget_reset(_review_async)
        except ImportError:
            _swallowed()
    tool_guard.set_channel_owner(_kanali_al if eng is not None and broker is not None else None)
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


def build(jarvis, *, store=None, recover: bool = True, sched=None, desk=None, phone=None, **engine_kw):
    """Build and install the one process engine (no flag check; `ensure` is the G-SEC entry). `phone` reaches Eray's
    phone while he is away (`reach.telefon`; only `ensure` passes it, so tests never message him)."""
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

        if eng.planner_llm is None:   # production path (6i): Sonnet plans; Opus only re-plans what the planner calls hard
            from core.budget_pause import scoped_own

            eng.planner_llm = _abandonable(eng, lambda msgs: planner_mod._default_llm(
                msgs, purpose="kendi_plani" if scoped_own() else "mission_planner"), "")
            eng.deep_planner_llm = _abandonable(eng, planner_mod.deep_llm, "")
        else:
            eng.planner_llm = _abandonable(eng, eng.planner_llm, "")
        eng.worker = _abandonable(eng, eng.worker, {"content": "", "tool_calls": []})
        desk = desk or ResultDesk(notifier=_push_note, save=eng.save, phone=phone)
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
            except Exception as exc:  # noqa: BLE001 - re-raised on the mission thread below (visible there too)
                box["e"] = exc
                from core.task_engine import model_wait

                if model_wait.of(exc) is None:
                    _model_log().error("görev model çağrısı hata verdi: %s", type(exc).__name__, exc_info=True)
                # an outage is logged by `model_wait` itself (the mission waits; no traceback per retry)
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
        from core.task_engine import reach

        return build(jarvis, phone=reach.telefon)


def reset_for_tests() -> None:
    set_engine(None)
    with _LOCK:
        t = _S.pop("stable_review", None)
        if t is not None:
            t.cancel()
        _S.update(jarvis=None, greeted=False, backlog_judge=None, review=None, review_again=False, broker_dirty=False)
        _NOTES.clear()
        _ASKS.clear()
        _BACKLOG_ASKS.clear()
        _SOZ_BEKLIYOR.clear()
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


def _active_duplicate(eng, goal: str, task_id: str = ""):
    """Return an already-active root mission matching `task_id` or normalized `goal` (prevents startup review +
    foreground start from running the same job twice)."""
    norm = " ".join(str(goal or "").split()).casefold()
    try:
        candidates = list(eng.store.active())
    except Exception:  # noqa: BLE001
        return None
    for m in candidates:
        if getattr(m, "kind", "") == "alt":
            continue
        if task_id and str(getattr(m, "task_id", "") or "") == str(task_id):
            return m
        if norm and " ".join(str(getattr(m, "goal", "") or "").split()).casefold() == norm:
            return m
    return None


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
    with _LOCK:
        dup = _active_duplicate(eng, goal, str(task_id or ""))
    if dup is not None:
        if task_id:
            commitments.attach_mission(str(task_id), dup.id)
        return (f"Bu görev zaten arka planda devam ediyor -> ID: {dup.id} (iş: {dup.task_id or task_id or '-'}) | "
                f"Durum: {dup.phase}\n[NOT: Aynı iş ikinci kez başlatılmadı; mevcut görevin durumunu "
                "list_background_tasks ile görebilirsin.]")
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


def list_lines(last: int = 10) -> list[str]:
    """Eray's engine missions known to the ledger, for `list_background_tasks` (registry status, read now).

    Every active mission stays listed even when its ledger row is older than the newest `last` rows. Old rows
    already retired from the live store are answered from the ledger / live-file presence instead of parsing the
    expensive done/ archive."""
    eng = _S["engine"]
    if eng is None:
        return []
    from core.mind import commitments
    from core.task_engine.mission import INACTIVE

    items = commitments.mission_items()
    recent = items[-last:] if last > 0 else []
    recent_ids = {str(i.get("gorev_id") or "") for i in recent if i.get("gorev_id")}
    retired = {"yapıldı", "başarısız", "vazgeçildi"}   # terminal ledger states: the mission is inactive and archived
    live = getattr(eng, "_live", None)
    store = getattr(eng, "store", None)
    path_of = getattr(store, "_path", None)
    out, seen = [], set()
    for item in items:
        gid = str(item.get("gorev_id") or "")
        if not gid or gid in seen:
            continue
        recent_row = gid in recent_ids
        known = live.get(gid) if isinstance(live, dict) else None
        known_active = known is not None and known.phase not in INACTIVE
        if not recent_row and str(item.get("status") or "") in retired and not known_active:
            continue
        if not recent_row and not known_active and isinstance(live, dict) and callable(path_of):
            try:
                if not path_of(gid).exists():
                    continue   # done/ only: no live file to read, so don't pull the archive for an old row
            except (OSError, TypeError, ValueError, AttributeError):
                pass
        m = eng.get(gid)
        if m is None or (not recent_row and m.phase in INACTIVE):
            continue
        seen.add(gid)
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


def redirect_job(job_id: str, text: str) -> bool:
    """Route an understood user correction to exactly one live background job's inbox."""
    from core.mind import commitments
    from perception.remote_input import channel_of

    eng = _S["engine"]
    if eng is None or not str(text or "").strip():
        return False
    try:
        job = commitments.job_item(str(job_id or "").strip())
        if not job or job.get("kind") != "gorev" or job.get("status") != commitments.RUNNING:
            return False
        mid = str(job.get("gorev_id") or "")
        mission = eng.get(mid) if mid else None
        if mission is None or mission.task_id != job["id"] or not _eray_mission(mission) or not _thread_alive(eng, mid):
            return False
        accepted = eng.add_note(mid, text, user_channel=channel_of(text))
    except (OSError, TypeError, ValueError, AttributeError, RuntimeError):
        _swallowed()
        return False
    if accepted:
        try:
            commitments.extend(str(job["id"]), text)
        except (OSError, TypeError, ValueError, AttributeError, RuntimeError):
            _swallowed()   # the mission's durable inbox already accepted it
    return accepted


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
        qid = str(getattr(b, "soru_id", "") or "")
        with _LOCK:
            geri = _BACKLOG_ASKS.get(qid)
        if geri is not None:   # her backlog question: his answer goes on record and she decides with it now
            if getattr(b, "ilgili", False) and said and pending.resolve(qid, "cevaplandı"):
                with _LOCK:
                    _BACKLOG_ASKS.pop(qid, None)
                _kaydet(geri[0], {"tur": "cevap", "imza": geri[1], "cevap": said[:_GOREV_METNI], "soru_id": qid})
                _review_async()
                out.append(geri[0])
            continue
        with _LOCK:
            rec = _ASKS.get(qid)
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
    note = {"mid": mid, "is_id": str(payload.get("task_id") or ""),
            "is": str(getattr(m, "goal", "") or "")[:_GOREV_METNI], "kind": str(payload.get("kind") or ""),
            "text": str(payload.get("text") or "")[:_NOT_METNI], "urgent": bool(payload.get("urgent")),
            "final": bool(payload.get("final")), "t": time.time()}
    if payload.get("told"):
        note["told"] = list(payload["told"])   # backlog review: what this line tells about which mission
    _NOTES.append(note)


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
    if desk is not None and desk.mark_told(str(mid)):
        return True
    return _bg_news_told(str(mid))   # a finished background job she held as news (`mind/bg_news`)


def _bg_news_told(mid: str) -> bool:
    try:
        from mind import bg_news
        return bg_news.mark_told(mid)
    except (ImportError, AttributeError):
        _swallowed()
        return False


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


def resume_own(m) -> bool:
    """Lucy decided to continue her own unfinished mission (`autonomy.own_goal`): the same resume path as Eray's
    `devam_et`, G-SEC re-checked by the scheduler admission. Only her own missions; never while the kill switch is on."""
    from core.task_engine.scheduler import is_lucy

    if m is None or not is_lucy(m):
        return False
    if m.phase == "onay_bekliyor" and _S["engine"] is not None and not _thread_alive(_S["engine"], m.id):
        _release_own(_S["engine"], m)   # parked on an approval she never asks for: it is hers to continue, not to copy
    return _resume(m, "Lucy kaldığı yerden sürdürüyor")


def _resume(m, neden: str = "Eray devam dedi (yeniden başlatma sonrası)") -> bool:
    """Q2 / `devam_et` on a cut (`yarıda_kaldı`) or thread-less paused mission: run it again in this process through
    scheduler admission (slot, tier, G-SEC re-check for Lucy's own; `_kos` frees the slot and resources) — the same
    path as `_resume_parked`. The run first re-verifies each interrupted step on the mission's own thread
    (`Engine._kesilenleri_yokla`: a screen check may ask a model; the caller here may be Eray's live reply) and keeps
    the steps (`Engine._plan` resume branch). Never while the kill switch is on."""
    from core.mind import commitments

    from core.task_engine.engine import MissionContext

    eng = _S["engine"]
    if eng is None or m is None or m.phase not in ("yarıda_kaldı", "duraklatıldı") or _killed():
        return False
    with _LOCK:   # the Q2 judge and Eray's devam_et may race: one run thread per mission, never two
        if m.id in _RESUMING or _thread_alive(eng, m.id):
            return False
        _RESUMING.add(m.id)
    try:   # outside the lock: saving and admission may wait on the disk
        baslat = getattr(eng, "_baslat", None)
        live, ctxs = getattr(eng, "_live", None), getattr(eng, "_ctx", None)
        if not callable(baslat) or not isinstance(live, dict) or not isinstance(ctxs, dict):
            return False
        if m.phase == "duraklatıldı":   # Eray's pause from before a restart: it was cut there like any wait
            m.set_phase("yarıda_kaldı", neden)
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
    """Once per process, right after Lucy's opening line: her own speech may start (life loop), and her backlog review
    runs in the background (the greeting never waits on a model call). `wait` (tests) joins it."""
    try:
        from core.mind import self_loop

        self_loop.acilis_bitti()
    except ImportError:
        _swallowed()
    with _LOCK:
        if _S["greeted"] or _S["engine"] is None or _S["scheduler"] is None:
            return None
        _S["greeted"] = True
    try:   # slice 6h: a start right after a crash pays no model call just for starting (a crash loop would pay for every try);
        from tools import launch_guard   # the jobs stay "yarıda_kaldı" until this process proves it lives (12-16 long jobs:
                                         # a job Eray left running must not wait for his return), or the next trigger

        if launch_guard.quiet_start():
            _review_when_stable(judge)
            return None
    except ImportError:
        _swallowed()
    th = _review_async(judge)
    if wait and th is not None:
        th.join()
    return th


def _stable_sec() -> float:
    """How long a process started right after a crash must live before her backlog review runs: the launcher's own
    "this run was not a quick crash" bound (`launch_guard.QUICK_SEC`; a crash loop never reaches it)."""
    try:
        from tools import launch_guard

        return float(launch_guard.QUICK_SEC)
    except (ImportError, AttributeError, TypeError, ValueError):
        return 600.0


def _review_when_stable(judge: Callable | None = None) -> None:
    """12-16 long jobs: after a crash restart her cut jobs are reviewed once the process has lived `_stable_sec()`
    (one model call, the same review as after a normal greeting; she decides per job). Only when something is open."""
    eng = _S["engine"]
    try:
        if eng is None or not any(m.phase == "yarıda_kaldı" and _eray_mission(m) for m in eng.store.live()):
            return
    except Exception:  # noqa: BLE001 - a broken store: nothing to schedule
        _swallowed()
        return
    t = threading.Timer(_stable_sec(), _review_async, args=(judge,))
    t.daemon = True
    t.name = "gorev-kararli-geri-bakis"
    with _LOCK:
        old = _S.get("stable_review")
        if old is not None:
            old.cancel()
        _S["stable_review"] = t
    t.start()


# ---------------------------------------------------------------- Lucy owns her unfinished work (backlog review)
# Triggers: after the greeting, Eray back from an absence, a parent failing under a queued job, Eray answering her
# question. ONE model call (`scheduler.default_backlog_judge`, role `mission_recover`) sees every open item with its
# real record; she decides per item (surdur / yeniden / baska_yolla / birak / sor) and says one line about the whole
# review. Code only executes through the engine's normal paths (admission, G-SEC, red_line) and keeps the durable
# record (`Mission.geri_bakis`) so nothing is raised twice across restarts. Bad / missing judgement: nothing moves,
# nothing is said.
def _review_async(judge: Callable | None = None):
    """Start the review thread, or ask the running one for one more pass (a trigger during a review is not lost)."""
    with _LOCK:
        if _S["engine"] is None or not _S["greeted"]:
            return None
        th = _S["review"]
        if th is not None and th.is_alive():
            _S["review_again"] = True
            return None
        th = threading.Thread(target=_review_loop, args=(judge,), name="gorev-geri-bakis", daemon=True)
        _S["review"] = th
    th.start()
    return th


def _review_loop(judge: Callable | None) -> None:
    while True:
        try:
            review_backlog(judge)
        except Exception:  # noqa: BLE001 - best effort: missions stay as they are on record
            _swallowed()
        with _LOCK:
            if not _S["review_again"]:
                _S["review"] = None
                return
            _S["review_again"] = False


def _tarih(t) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(t)))
    except (TypeError, ValueError, OverflowError, OSError):
        return "?"


def _once(now: float, t) -> str:
    try:
        sn = max(0.0, float(now) - float(t))
    except (TypeError, ValueError):
        return "?"
    if sn >= 86400:
        return f"{int(sn // 86400)} gün önce"
    if sn >= 3600:
        return f"{int(sn // 3600)} saat önce"
    return f"{int(sn // 60)} dakika önce"


def _imza(m, pid: str = "", parent=None) -> str:
    """The state an entry is about: phase + the last phase change (+ the blocking parent's phase)."""
    son = m.history[-1] if m.history else {}
    s = f"{m.phase}|{son.get('t', m.updated)}"
    if pid:
        s += f"|{pid}:{parent.phase if parent is not None else 'yok'}"
    return s


def _modeller(m) -> list[str]:
    return [str(k) for k in ((getattr(m, "maliyet", None) or {}).get("model") or {})]


def _planlayici() -> str:
    try:
        from core import model_policy

        p, mdl = model_policy.chain_for("mission_planner")[0]
        return str(mdl or p)
    except (ImportError, IndexError, KeyError, TypeError, ValueError, OSError):
        return ""


def _soru_acik(rec: dict | None) -> bool:
    if not rec:
        return False
    from core.mind import pending

    q = pending.get(str(rec.get("soru_id") or ""))
    return q is not None and q.status == "acik"


def stop_reason_of(m) -> str:
    from core.task_engine import stop_reason

    return stop_reason.truthful(m.id, m.failure_reason or "")


def _ozet(m, now: float) -> dict:
    """A mission as the review sees it (also a blocking parent): what, whose, how old, why it stopped, which model."""
    son = m.history[-1] if m.history else {}
    son_t = son.get("son_t") if son.get("phase") == "yarıda_kaldı" and son.get("son_t") else m.updated
    d: dict = {"id": m.id, "is": str(m.goal or "")[:_GOREV_METNI],
               "kimin": "Eray'ın isteği" if _eray_mission(m) else "senin kendi hedefin",
               "acildi": _tarih(m.created), "son_etkinlik": f"{_tarih(son_t)} ({_once(now, son_t)})",
               "asama": m.phase}
    if m.failure_reason:   # never assert "Eray durdurdu" the record cannot prove (old default label)
        from core.task_engine import stop_reason

        d["neden_durdu"] = stop_reason.truthful(m.id, m.failure_reason)[:_GOREV_METNI]
    if m.steps:
        d["adimlar"] = f"{sum(1 for s in m.steps if s.status == 'doğrulandı')}/{len(m.steps)} doğrulandı"
        # 12-16 long jobs: a job that keeps being cut by restarts may be what crashes her (her call: go on, drop, ask)
        kesik = sum(1 for s in m.steps for a in s.attempts if isinstance(a, dict) and a.get("kesildi"))
        if kesik:
            d["kesintiler"] = f"bu iş {kesik} kez Lucy yeniden başlarken yarıda kesildi"
    if m.denenen_yontemler:
        d["denenenler"] = [f"{x.get('ad', '')}: {str(x.get('neden') or '')[:200]}"
                           for x in m.denenen_yontemler[-5:] if isinstance(x, dict)]
    modeller, simdi = _modeller(m), _planlayici()
    if modeller:
        d["calistigi_modeller"] = modeller
        if simdi and simdi not in modeller:
            d["beyin_notu"] = f"Bu iş o gün {', '.join(modeller)} ile çalıştı; görev planlamayı şimdi {simdi} yapıyor."
    if m.phase in ("tamamlandı", "başarısız") and _eray_mission(m):
        d["sonucu_eraya_soylendi"] = bool(getattr(m, "anlatildi", False))
    return d


def _item(m, tur: str, pid: str, parent, imza: str, hepsi: list, now: float) -> dict:
    d = _ozet(m, now)
    kesik = ("bugünkü LLM bütçesi bitti diye bilerek durdu; gün dönünce bıraktığı adımdan sürdürülebilir"
             if str(m.failure_reason or "").startswith(PAUSE_PREFIX)
             else "yarıda kaldı (Lucy yeniden başlatıldı ya da iş kesildi)")
    d["durum"] = {"kesik": kesik,
                  "bekleyen": "sırada; bağlı olduğu iş bitmediği için hiç başlamadı",
                  "basarisiz": "başarısız oldu",
                  "anlatilmadi": "bu işi bırakmaya karar vermiştin ama Eray'a henüz söyleyemedin"}[tur]
    istek = str((m.yetki or {}).get("istek") or "")
    if _eray_mission(m) and istek and istek != m.goal:
        d["eray_sozu"] = istek[:_GOREV_METNI]
    if pid:
        d["bagli_oldugu_is"] = _ozet(parent, now) if parent is not None else {"id": pid, "asama": "kaydı yok"}
    ayni = [o for o in hepsi if o.id not in (m.id, pid) and o.goal == m.goal and o.kind != "alt"]
    if ayni:
        d["ayni_isin_baska_calismalari"] = {"kac_kez": len(ayni), "son": [
            {"id": o.id, "asama": o.phase, "tarih": _tarih(o.created), "neden": stop_reason_of(o)[:200]}
            for o in sorted(ayni, key=lambda o: o.created)[-5:]]}
    kayit = [k for k in (m.geri_bakis or []) if isinstance(k, dict)]
    soylenen = [{"ne": k.get("ne", ""), "tarih": _tarih(k.get("t"))} for k in kayit if k.get("tur") == "soylendi"]
    if soylenen:
        d["eraya_soylediklerin"] = soylenen[-5:]
    kararlar = [{"karar": k.get("karar"), "neden": k.get("neden", ""), "tarih": _tarih(k.get("t"))}
                for k in kayit if k.get("tur") == "karar"]
    if kararlar:
        d["onceki_kararlarin"] = kararlar[-3:]
    soru = next((k for k in reversed(kayit) if k.get("tur") == "soru" and k.get("imza") == imza), None)
    if soru is not None:
        cevap = next((k for k in reversed(kayit) if k.get("tur") == "cevap" and k.get("imza") == imza), None)
        d["eraya_sordun"] = {"soru": soru.get("soru", ""), "tarih": _tarih(soru.get("t")),
                             "cevap": (cevap or {}).get("cevap") or "cevap gelmedi"}
    return d


def _parked_for_eray(eng) -> list:
    """Missions parked on Eray's approval whose question may be put to him. Lucy's OWN work is never among them
    (2026-11-29: her archive job M63 sat in `onay_bekliyor` for four hours and re-asked at every start): she does
    not wait on Eray for her own goal. Such a mission is released to `yarıda_kaldı` with a reason she can read, so
    her backlog review resumes it another way or drops it."""
    from core.task_engine.scheduler import is_lucy

    out = []
    for m in eng.store.active():
        if m.phase != "onay_bekliyor":
            continue
        if not is_lucy(m):
            out.append(m)
            continue
        _release_own(eng, m)
    return out


def _release_own(eng, m) -> None:
    """Her own mission parked on an approval nobody will give (she does not ask Eray for her own goal): released to
    `yarıda_kaldı` WITH what stopped it (the pending record's words), so the reason reaches her notebook and her next
    plan instead of a bare "no approval" (6g: M63 sat there and a copy mission M64 was opened for the same wish)."""
    bekleyen = [b for b in (m.bekleyen_onaylar or []) if isinstance(b, dict)]
    ne = "; ".join(sorted({f"{b.get('ne')} ({b.get('neden')})" if b.get("neden") else str(b.get("ne") or "")
                           for b in bekleyen if b.get("ne")}))[:300]
    m.bekleyen_onaylar = []
    m.phase = "yarıda_kaldı"
    m.failure_reason = ("kendi işimde Eray'a sormam: onay isteyen adımı yapmadım; başka yoldan denerim ya da bırakırım"
                        + (f". Onay isteyen: {ne}" if ne else ""))
    try:
        eng.store.save(m)
    except (OSError, ValueError, TypeError):
        _swallowed()


def _backlog(eng, now: float) -> list[dict]:
    """Every open item worth her judgement, newest activity first: cut, queued behind a failed / missing / cut parent,
    Eray's recent failures (not re-run since), and Eray's drops she has not been able to tell yet. An item she
    already decided in this same state, or whose question is open now, is not raised again."""
    from core.task_engine.scheduler import is_lucy

    hepsi = eng.store.all()
    by_id = {m.id: m for m in hepsi}
    out: list[dict] = []
    for m in hepsi:
        if m.kind == "alt" or (_thread_alive(eng, m.id) and m.phase != "sırada"):
            continue
        if is_lucy(m):
            continue   # her own cut work is hers to resume or drop in her life loop (one mind), never auto-restarted
        tur, pid, parent, birakti = "", "", None, None
        kayit = [k for k in (m.geri_bakis or []) if isinstance(k, dict)]
        if m.phase == "yarıda_kaldı":
            tur = "kesik"
        elif m.phase == "sırada":
            pid = next((p for p in m.depends_on if by_id.get(p) is None
                        or by_id[p].phase in ("başarısız", "vazgeçildi", "yarıda_kaldı")), "")
            parent, tur = by_id.get(pid), "bekleyen" if pid else ""
        elif m.phase in ("başarısız", "vazgeçildi") and _eray_mission(m) and now - float(m.updated) <= _GERI_BAKIS_UFKU_SN:
            birakti = next((k for k in reversed(kayit) if k.get("tur") == "karar" and k.get("karar") == "birak"), None)
            if birakti is not None:
                if not any(k.get("tur") == "soylendi" and k.get("imza") == birakti.get("imza") for k in kayit):
                    tur = "anlatilmadi"
            elif m.phase == "başarısız" and not any(o.goal == m.goal and o.created > m.created for o in hepsi):
                tur = "basarisiz"
        if not tur:
            continue
        imza = str(birakti.get("imza")) if tur == "anlatilmadi" and birakti is not None else _imza(m, pid, parent)
        ayni = [k for k in kayit if k.get("imza") == imza]
        if tur != "anlatilmadi" and any(k.get("tur") == "karar" and k.get("karar") != "sor" for k in ayni):
            continue   # decided in this very state: nothing changed since
        if _soru_acik(next((k for k in reversed(ayni) if k.get("tur") == "soru"), None)):
            continue   # her question is open now: not raised again
        if (m.id, imza) in _SOZ_BEKLIYOR:
            continue   # decided moments ago; her line about it is still on its way
        out.append({"mid": m.id, "tur": tur, "pid": pid, "imza": imza, "t": float(m.updated),
                    "item": _item(m, tur, pid, parent, imza, hepsi, now)})
    parents = {p for m in hepsi if m.phase == "sırada" for p in m.depends_on}
    out = [c for c in out if not (c["tur"] == "basarisiz" and c["mid"] in parents)]   # judged through its dependent
    out.sort(key=lambda c: c["t"], reverse=True)
    return out[:_GERI_BAKIS_SINIRI]


def review_backlog(judge: Callable | None = None, *, now: float | None = None) -> dict[str, str]:
    """ONE review pass. Returns {mid: outcome} of what was really done; speaks only if something was."""
    from core.task_engine.scheduler import default_backlog_judge, parse_review

    eng, sched = _S["engine"], _S["scheduler"]
    if eng is None or sched is None or _killed():
        return {}
    now = time.time() if now is None else float(now)
    try:
        adaylar = _backlog(eng, now)
    except (OSError, ValueError, TypeError, AttributeError):
        _swallowed()
        return {}
    if not adaylar:
        return {}
    judge = judge or _S["backlog_judge"] or default_backlog_judge
    try:
        karar = parse_review(judge([c["item"] for c in adaylar]), {c["mid"] for c in adaylar})
    except Exception:  # noqa: BLE001 - model/provider failure: honest no-op, items stay, nothing is said
        _swallowed()
        return {}
    if karar is None:
        return {}
    soz = karar["soz"]
    out: dict[str, str] = {}
    told: list[dict] = []
    for c in adaylar:
        v = karar["kararlar"].get(c["mid"])
        if v is None or _killed():
            continue
        try:
            sonuc = _uygula(eng, sched, c, v, soz)
        except Exception:  # noqa: BLE001 - one item failing to apply leaves it as it is; the others go on
            _swallowed()
            sonuc = ""
        if not sonuc:
            continue
        out[c["mid"]] = sonuc
        ne = f"{v['karar']}: {v['neden'] or v['yaklasim'] or v['soru']}"[:300]
        told.append({"mid": c["mid"], "imza": c["imza"], "ne": ne, "soru": v["soru"] if v["karar"] == "sor" else ""})
    if out and soz:
        with _LOCK:
            _SOZ_BEKLIYOR.update((t["mid"], t["imza"]) for t in told)
        _push_note({"mission": "", "kind": "geri_bakis", "text": soz, "urgent": True, "final": False, "told": told})
    return out


def _kaydet(mid: str, rec: dict) -> None:
    eng = _S["engine"]
    m = eng.get(mid) if eng is not None else None
    if m is None:
        return
    m.geri_bakis = [*(m.geri_bakis or []), {"t": time.time(), **rec}]
    eng.save(m)


def _uygula(eng, sched, c: dict, v: dict, soz: str) -> str:
    """Execute one verdict through the engine's own paths. '' = nothing done (the item stays as it is on record)."""
    m = eng.get(c["mid"])
    if m is None:
        return ""
    pid = c["pid"]
    parent = eng.get(pid) if pid else None
    if c["tur"] != "anlatilmadi" and _imza(m, pid, parent) != c["imza"]:
        return ""   # it moved while she was thinking: the next review sees the new state
    karar, eray = v["karar"], _eray_mission(m)
    if not eray:   # her own goal: resume or let go, G-SEC re-checked; autonomy keeps its identity (no new mission)
        lucy_ok = getattr(sched, "_lucy_ok", None)
        if karar not in ("surdur", "birak") or (karar == "surdur" and (not callable(lucy_ok) or not lucy_ok())):
            return ""
    if karar == "birak" and eray and not soz:
        return ""   # dropping Eray's wish is told to him with its reason; no line, no drop
    if karar == "sor" and (not v["soru"] or not soz or not eray or any(
            k.get("tur") == "soru" and k.get("imza") == c["imza"] for k in (m.geri_bakis or []) if isinstance(k, dict))):
        return ""   # asked once already in this state: she does not ask again (the record shows her it went unanswered)
    if karar == "baska_yolla" and not v["yaklasim"]:
        return ""
    sonuc = ""
    tur = c["tur"]
    if karar == "sor":
        sonuc = "sor"
    elif karar == "birak":
        if tur in ("kesik", "bekleyen"):
            neden = f"Lucy bıraktı: {v['neden']}"[:200]
            if not _thread_alive(eng, m.id):
                m.failure_reason = neden   # her reason replaces the old "cut by a restart" on record
            _stop_mission(eng, m, neden)
            if eray and m.task_id:
                _ledger(m.task_id, "vazgeçildi", f"Lucy bıraktı: {v['neden']}")
        sonuc = "birakildi"
    elif tur == "bekleyen" and karar == "surdur":
        sonuc = "bagimsiz" if sched.drop_deps(m.id) else ""
    elif tur == "bekleyen" and karar == "baska_yolla":
        ust = parent.failure_reason if parent is not None else "kaydı yok"
        m.denenen_yontemler = [*m.denenen_yontemler, {
            "ad": f"bağlı olduğu iş ({pid}) {parent.phase if parent is not None else 'kayıp'}", "iz": "",
            "neden": f"{ust}; Lucy'nin yolu: {v['yaklasim']}"[:_GOREV_METNI], "t": time.time()}]
        eng.save(m)
        sonuc = "baska_yolla" if sched.drop_deps(m.id) else ""
    elif tur == "bekleyen":   # yeniden: re-run the failed parent; this job follows it
        if parent is None:
            return ""
        if parent.phase == "yarıda_kaldı":
            sonuc = "ust_surduruldu" if _resume(parent) else ""
        else:
            yeni = _retry(eng, parent, v["yaklasim"])
            sonuc = "ust_yeniden" if yeni is not None and sched.replace_dep(m.id, parent.id, yeni.id) else ""
    elif tur == "kesik" and karar == "surdur":
        if _active_duplicate(eng, m.goal, m.task_id) is not None:
            return ""   # foreground start() or another resume already started an active copy
        sonuc = "surduruldu" if _resume(m) else ""
    else:   # yeniden / baska_yolla on a cut or failed job, surdur on a failed one: a fresh run that knows the past
        if _active_duplicate(eng, m.goal, m.task_id) is not None:
            return ""   # foreground start() already started an active copy while review was thinking
        yeni = _retry(eng, m, v["yaklasim"])
        if yeni is None:
            return ""
        if tur == "kesik":
            _stop_mission(eng, m, f"yeniden denendi: {yeni.id}")
        for x in list(sched.list()):
            if m.id in x.get("sonra", ()):
                sched.replace_dep(x["mid"], m.id, yeni.id)
        sonuc = f"yeniden:{yeni.id}"
    if sonuc:
        _kaydet(m.id, {"tur": "karar", "imza": c["imza"], "karar": karar, "neden": v["neden"],
                       "yaklasim": v["yaklasim"], "sonuc": sonuc})
    return sonuc


def _ledger(is_id: str, status: str, last: str = "") -> None:
    try:
        from core.mind import commitments

        commitments.set_mission_status(is_id, status, last=last[:_GOREV_METNI])
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _retry(eng, old, yaklasim: str = ""):
    """Re-run `old` as a NEW mission with the same goal, authority and taint (`yetki` + `koken` carried; taint never
    drops), the earlier attempt in `denenen_yontemler` so the first plan avoids the same path. Admission, G-SEC and
    red_line apply as for any job. The ledger item follows the new run. Returns it, or None."""
    from core.mind import commitments
    from core.turn import provenance

    y = provenance._yetki_from(old.yetki)
    onceki = [dict(d) for d in (old.denenen_yontemler or []) if isinstance(d, dict)]
    neden = str(old.failure_reason or old.phase)
    if yaklasim:
        neden += f" — Lucy'nin bu seferki yaklaşımı: {yaklasim}"
    onceki.append({"ad": f"önceki deneme ({old.id}, {_tarih(old.updated)}, {', '.join(_modeller(old)) or '?'})",
                   "iz": "", "neden": neden[:_GOREV_METNI], "t": time.time()})
    try:
        with provenance.task_scope(y, inherited=provenance.restore(old.koken)):
            m = eng.start(old.goal, task_id=old.task_id, background=True, yetki=y,
                          oncelik=old.oncelik if old.oncelik in ("hemen", "normal") else "normal",
                          on_dep_fail=old.on_dep_fail, onceki=onceki)
    except (ValueError, OSError, TypeError):
        _swallowed()
        return None
    if old.task_id and _eray_mission(m):
        commitments.attach_mission(old.task_id, m.id)
        _ledger(old.task_id, commitments.RUNNING)
        _activity_start(m, m.goal)
    return m


def review_told(note: dict) -> None:
    """mind/bg_events handed her review line to speech: each item it covers is told (durable, per state); a question
    becomes ONE open pending question (Eray's understood answer reaches `take_answers`)."""
    from core.mind import pending

    eng = _S["engine"]
    for t in (note or {}).get("told") or ():
        mid, imza = str(t.get("mid") or ""), str(t.get("imza") or "")
        with _LOCK:
            _SOZ_BEKLIYOR.discard((mid, imza))
        m = eng.get(mid) if eng is not None and mid else None
        if m is None:
            continue
        recs = [{"t": time.time(), "tur": "soylendi", "imza": imza, "ne": str(t.get("ne") or "")}]
        soru = str(t.get("soru") or "")
        if soru:
            q = pending.open("netlestirme", f"«{str(m.goal)[:300]}» işi için Lucy sordu: {soru}",
                             details={"mission_id": m.id, "is_id": str(m.task_id or ""), "lucy_sozu": soru},
                             ttl_sec=_SORU_OMRU_SN)
            with _LOCK:
                _BACKLOG_ASKS[q.id] = (m.id, imza)
            recs.append({"t": time.time(), "tur": "soru", "imza": imza, "soru": soru, "soru_id": q.id})
        m.geri_bakis = [*(m.geri_bakis or []), *recs]
        eng.save(m)


def _on_presence(**payload) -> None:
    """Eray came back after an absence: she looks over her open work again (what changed while he was away)."""
    if str(payload.get("old") or "") == "away" and str(payload.get("new") or "") not in ("", "away"):
        _review_async()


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
            brk.recover(_parked_for_eray(eng), is_id_of=_is_id_of)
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


# ---------------------------------------------------------------- MM5: dependency failure, untold results
def _dep_failed(m, pid: str) -> None:
    """Scheduler: a job `m` waits on failed `pid` with on_dep_fail="sor" -> Lucy looks at her open work and decides
    (re-run the parent, go another way, drop it, or ask Eray once). Before the greeting the start review covers it."""
    _review_async()


def untold_news() -> list[dict]:
    """Finished jobs of Eray's she has not told him about yet (`yol` `haber`): [{mid, is_adi, text}] (data, not her
    words), bounded. Her life loop's snapshot reads it; she tells them when she wants to."""
    desk = _S["desk"]
    out: list[dict] = []
    total = 0
    try:
        from mind import bg_news   # finished background jobs she holds as news (routine results; no mission record)
        bg = bg_news.untold()
    except (ImportError, AttributeError):
        _swallowed()
        bg = []
    for x in bg + (desk.untold() if desk is not None else []):
        if x.get("yol", "haber") != "haber":
            continue
        text = str(x.get("text") or "")
        total += len(text)
        if out and total > _HABER_KIRP:
            break
        out.append({"mid": str(x.get("mid") or ""), "is_adi": str(x.get("is_adi") or ""), "text": text[:_HABER_KIRP]})
    return out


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
            brk.recover(_parked_for_eray(eng), is_id_of=_is_id_of)
        except (OSError, ValueError, TypeError, KeyError):
            _swallowed()
    if n:
        try:
            from core.system_log import system_log

            system_log("warning", "gorev", f"acil durdurma ({reason or '?'}): {n} görev durduruldu", echo_console=False)
        except (ImportError, OSError):
            _swallowed()
    return n


try:   # Eray's return after an absence -> her backlog review (`_on_presence`; no-op while the engine is off)
    from core import bus as _bus

    _bus.subscribe(_bus.PRESENCE_CHANGED, _on_presence, module="task_engine.hooks")
except (ImportError, AttributeError, ValueError):
    _swallowed()
