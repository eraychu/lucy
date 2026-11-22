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
MM4/MM5 add scheduler admission, the ApprovalBroker and the arbiter wiring here, keeping these signatures.
"""
from __future__ import annotations

import inspect
import threading
import time
from collections import deque
from contextlib import nullcontext
from typing import Any, Callable

from core.task_engine.contracts import KONTROL_EYLEMLERI

# Tools a mission never gets: they start background work, video commentary or change Lucy's own behaviour (Lucy-state
# writers; a mission is not Lucy's voice or will). The engine adds its own project tools itself.
EXCLUDED_TOOLS = frozenset({"start_background_task", "start_video_commentary", "set_behavior_mode",
                            "run_multistep_plan"})
KANIT_KAYNAGI = "core.task_engine"
_ASK_POLL_SEC = 0.25        # engineering (ADR-044): cancel / expiry re-check of a waiting clarification
_NOTES_MAX = 64             # engineering bound of the undelivered milestone queue (memory)

_LOCK = threading.RLock()
_S: dict[str, Any] = {"engine": None, "scheduler": None, "desk": None, "jarvis": None, "greeted": False,
                      "recover_judge": None, "q2": None}
_NOTES: deque = deque(maxlen=_NOTES_MAX)
_ASKS: dict[str, dict] = {}
_RESUMING: set[str] = set()   # missions whose resume is being prepared (one run thread per mission)


def _swallowed() -> None:
    from core.jarvis_log import swallowed
    swallowed()


# ---------------------------------------------------------------- construction
def engine():
    """The process engine built by `build`/`ensure`, or None (G-SEC off / not built yet)."""
    return _S["engine"]


def scheduler():
    return _S["scheduler"]


def set_engine(eng, *, sched=None, desk=None):
    """Install `eng` as the process engine (also `engine.get()` and Lucy's autonomy). Returns the previous one."""
    from core.mind import autonomy
    from core.task_engine import engine as engine_mod

    with _LOCK:
        prev = _S["engine"]
        _S.update(engine=eng, scheduler=sched, desk=desk)
        if eng is None:
            engine_mod._ENGINE.pop("e", None)
        else:
            engine_mod._ENGINE["e"] = eng
    autonomy.set_engine(eng)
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

    with _LOCK:
        store = store or MissionStore()
        sched = sched or MissionScheduler(store=store)
        kw: dict[str, Any] = {"asker": _asker, "notifier": _notifier, "on_finished": _on_finished}
        if jarvis is not None:
            kw.update(external_tools=external_tools(jarvis), external=_external(jarvis))
        if "scheduler" in inspect.signature(engine_mod.Engine).parameters:   # MM4 contract (contracts.py §3)
            kw["scheduler"] = sched
        kw.update(engine_kw)
        eng = engine_mod.Engine(store, **kw)
        desk = desk or ResultDesk(notifier=_push_note, save=eng.save)
        _S["jarvis"] = jarvis
        set_engine(eng, sched=sched, desk=desk)
    if recover:
        _recover()
    return eng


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
        _S.update(jarvis=None, greeted=False, recover_judge=None, q2=None)
        _NOTES.clear()
        _ASKS.clear()
        _RESUMING.clear()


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


def start(goal: str, yetki=None, task_id: str = "", *, title: str = "", jarvis=None) -> str:
    """Eray's background mission (`start_background_task` with the engine on). `yetki` None = this thread's turn.
    `task_id`: an existing ledger job to attach (else a new `kind="gorev"` item). Returns the tool-result text."""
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
    is_id = str(task_id or "") or commitments.begin_mission(ad)
    try:
        m = eng.start(goal, task_id=is_id, background=True, yetki=yetki)
    except Exception as exc:  # noqa: BLE001 - the ledger must not keep a "running" job that never started
        _swallowed()
        if not task_id:
            commitments.set_mission_status(is_id, "başarısız", last=f"görev başlatılamadı ({type(exc).__name__})")
        return f"YAPILMADI — görev başlatılamadı ({type(exc).__name__}). Başlattım deme."
    commitments.attach_mission(is_id, m.id)
    _activity_start(m, ad)
    return (f"Arka plan görevi başlatıldı -> ID: {m.id} (iş: {is_id}) | Başlık: {ad[:80]}\n"
            "[NOT: Görev az önce görev motoruna verildi; henüz hiçbir adım doğrulanmadı. Eray'a yalnızca başlattığını "
            "söyle; ilerleme veya sonuç uydurma. Gerçek durum için list_background_tasks; gelişmeleri sana ben "
            "bildiririm. Eray'la sohbet bu sırada sürer.]")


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
        if m.phase == "yarıda_kaldı":
            if _resume(m):
                return f"«{ad}» son doğrulanmış adımından yeniden başlatıldı."
            return f"YAPILMADI — «{ad}» yeniden başlatılamadı."
        if not m.active:
            return f"YAPILMADI — «{ad}» zaten {m.phase}."
        ctx = (getattr(eng, "_ctx", None) or {}).get(m.id)
        if ctx is None or not ctx.pause_event.is_set():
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
    return out


def _resume(m) -> bool:
    """Q2 / `devam_et` on a cut mission: re-verify each interrupted step first (no code runs here: a code-running check
    counts as not verified, so that step re-runs as a new attempt through `red_line`), then run it again in this
    process; the planner keeps the verified steps (`apply_plan(keep_done)`)."""
    from core.mind import commitments
    from core.task_engine import verify

    from core.task_engine.engine import MissionContext

    eng = _S["engine"]
    if eng is None or m is None or m.phase != "yarıda_kaldı":
        return False
    with _LOCK:   # the Q2 judge and Eray's devam_et may race: one run thread per mission, never two
        if m.id in _RESUMING or _thread_alive(eng, m.id):
            return False
        _RESUMING.add(m.id)
    try:   # the checks run outside the lock (a check may wait on the disk / network)
        for step in m.interrupted_steps():
            res = verify.run_all(step.checks, m.workspace, verify.VerifyContext())
            m.settle_interrupted(step, bool(res) and all(ok is True for _c, ok, _d in res))
        m.failure_reason = ""
        eng.store.save(m)
        th = threading.Thread(target=eng.run, args=(m.id,), name=f"gorev-{m.id}", daemon=True)
        ctxs, threads = getattr(eng, "_ctx", None), getattr(eng, "_threads", None)
        if isinstance(ctxs, dict):   # fresh context BEFORE the thread: a "dur" arriving now is not lost (Engine.start)
            ctxs[m.id] = MissionContext(eng, m)
        if isinstance(threads, dict):   # the engine's thread registry (activity / autonomy probes read it)
            threads[m.id] = th
        if m.task_id:   # before the thread: a fast finish must not be overwritten by a late "running"
            commitments.set_mission_status(m.task_id, commitments.RUNNING)
        th.start()
    finally:
        with _LOCK:
            _RESUMING.discard(m.id)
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
