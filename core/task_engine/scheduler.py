"""Mission scheduler (step 5 MM2): who holds an active slot, queue order, dependency waits, preemption, restart.

Sole authority over admission (design spec 2026-11-22-adim5-coklu-gorev-design.md sections 3, 5, 8). It persists
nothing of its own: order is derived from Mission fields (`oncelik`, `sira_t`, `depends_on`) and every write goes
through `MissionStore.save` (atomic tmp + fsync + replace; v1 `.bak` before migration). In memory it keeps an index
of the live missions it was given (`submit`/`recover`), so `list()` and admission never glob the store.

Tiers: P0 live foreground turn (not a mission; HAND/approvals only, see resources.py) > P1 Eray "hemen" > P2 Eray >
P3 Lucy's own. FIFO by `sira_t` inside a tier. No aging numbers (ADR-044): lower tiers wait for higher ones by design.
Preemption is cooperative and only downward: when every slot is busy and a P1/P2 mission is ready, the newest P3
holders are told to yield at their next safepoint (`preempt_check`); they wait in `yield_slot`, keeping processes.

Lock order (spec section 9): scheduler `_cv` -> sorted path locks -> HAND. `_cv` is never held while calling out
(store, judge, callbacks, bus, G-SEC reads) and no slot is held across a wait (`yield_slot`).

Restart (Eray 2.15 Q2): `recover()` at startup sorts the stored missions by phase without any model call; after the
greeting `judge_interrupted()` makes ONE batched model call over Eray's interrupted missions, judged by time and task:
momentary requests are dropped, important work resumes from its last verified step (the resume callback re-verifies
a cut step; a re-run passes `red_line` again). Lucy's own interrupted missions stay `yarıda_kaldı` for autonomy.
G-SEC: a Lucy-own mission is admitted only while autonomy is enabled and the kill switch is off (re-checked at every
admission); with the kill switch on nothing resumes.
"""
from __future__ import annotations

import itertools
import json
import logging
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Iterator

from core import config
from core.task_engine.mission import Mission, MissionStore, PhaseError

log = logging.getLogger(__name__)

P0, P1, P2, P3 = 0, 1, 2, 3            # same tiers as resources.py
ESZAMANLI_VARSAYILAN = 2               # engineering limit (ADR-044): API rate / CPU; config key task_engine.max_concurrent
ARKA_LLM_VARSAYILAN = 2                # engineering limit (ADR-044): concurrent background LLM calls; task_engine.bg_llm_concurrent
BEKLEME_ADIMI_SN = config.get("resources.wait_tick_sec")   # engineering limit (ADR-044): cancel/dependency re-check tick

ONCELIK_NEDENI = "öncelik"             # pause reason of a preempted mission (engine writes it; recover reads it)
ERAY_BEKLETTI = "Eray bekletti"        # pause reason of Eray's own pause (engine writes it; recover reads it)
KARARLAR = ("surdur", "vazgec")
_Liste = list                           # the class defines list(); annotations after it use this
_KESILEN = ("planlanıyor", "netleştirme_bekliyor", "onay_bekliyor", "yürütülüyor", "doğrulanıyor")


def _cfg(key: str, default):
    try:
        v = config.get(key, default)
    except (KeyError, ValueError):
        return default
    return default if v is None else v


def is_lucy(m: Mission) -> bool:
    return (m.yetki or {}).get("kaynak") == "lucy_hedefi" or m.oncelik == "kendi"


def tier_of(m: Mission) -> int:
    """Eray's "hemen" lifts any job (also Lucy's, on his word) to P1; Lucy's own is P3; the rest of Eray's P2."""
    if m.oncelik == "hemen":
        return P1
    return P3 if is_lucy(m) else P2


def _default_lucy_ok() -> bool:
    """G-SEC for Lucy-own missions: autonomy flags on and kill switch off. Unreadable = closed."""
    try:
        from core.mind import autonomy
        from soul.safety_shield import is_killed

        return bool(autonomy.enabled()) and not bool(is_killed())
    except ImportError:
        return False


def _default_killed() -> bool:
    try:
        from soul.safety_shield import is_killed

        return bool(is_killed())
    except ImportError:
        return True


def _default_publish(payload: dict) -> None:
    from core.nervous_system import event_bus

    event_bus.publish(event_bus.GOREV, **payload)


@dataclass
class _Waiter:
    mid: str
    seq: int
    ready: bool = False


class MissionScheduler:
    def __init__(self, store: MissionStore | None = None, *, max_concurrent: int | None = None,
                 lucy_ok: Callable[[], bool] | None = None, killed: Callable[[], bool] | None = None,
                 publish: Callable[[dict], None] | None = None,
                 on_dep_failed: Callable[[Mission, str], None] | None = None,
                 tick: float | None = None, clock: Callable[[], float] = time.time):
        self.store = store or MissionStore()
        self.cap = max(1, int(max_concurrent if max_concurrent is not None
                              else _cfg("task_engine.max_concurrent", ESZAMANLI_VARSAYILAN)))
        self._lucy_ok = lucy_ok or _default_lucy_ok
        self._killed = killed or _default_killed
        self._publish = publish or _default_publish
        self._on_dep_failed = on_dep_failed
        self._tick = float(tick if tick is not None else BEKLEME_ADIMI_SN)
        self._clock = clock
        self._cv = threading.Condition(threading.Lock())   # not reentrant: never held while calling out
        self._idx: dict[str, Mission] = {}
        self._final: dict[str, str] = {}      # finished mid -> terminal phase (read by its dependents)
        self._held: set[str] = set()
        self._waiting: dict[str, _Waiter] = {}
        self._why: dict[str, str] = {}
        self._dep_told: set[str] = set()
        self._kesilen: list[str] = []         # Eray missions this restart cut mid-way (judge candidates)
        self._seq = itertools.count()

    # ------------------------------------------------------------------ helpers (no lock)
    def _emit(self, m: Mission) -> None:
        try:
            self._publish({"v": 1, "mid": m.id, "is_id": m.task_id, "durum": m.phase, "kind": m.kind,
                           "oncelik": m.oncelik, "parent_id": m.parent_id})
        except Exception as exc:  # noqa: BLE001 - a bus subscriber must not break scheduling
            log.debug("GOREV publish failed: %s", exc)

    def _save(self, m: Mission) -> None:
        self.store.save(m)

    def _root(self, m: Mission) -> Mission:
        with self._cv:
            return self._idx.get(m.parent_id, m) if m.kind == "alt" and m.parent_id else m

    def _tier(self, m: Mission) -> int:
        return tier_of(self._root(m))   # sub-agents inherit the root's tier

    def _lucy_own(self, m: Mission) -> bool:
        return is_lucy(self._root(m))   # by source, not tier: Eray's "hemen" raises priority, never skips G-SEC

    def _phase_of(self, mid: str) -> str | None:
        with self._cv:
            m = self._idx.get(mid)
            if m is not None:
                return m.phase
            if mid in self._final:
                return self._final[mid]
        other = self.store.load(mid)   # parent not tracked (e.g. finished before this process): one file read
        if other is None:
            return None
        with self._cv:
            if other.phase in ("tamamlandı", "başarısız", "vazgeçildi"):
                self._final[mid] = other.phase
        return other.phase

    def _deps(self, m: Mission) -> tuple[str, str]:
        """('hazir', '') | ('bekle', '') | ('dustu', parent_id)."""
        waiting = False
        for pid in list(m.depends_on):
            ph = self._phase_of(pid)
            if ph in ("başarısız", "vazgeçildi") or ph is None:
                return "dustu", pid
            if ph != "tamamlandı":
                waiting = True
        return ("bekle", "") if waiting else ("hazir", "")

    def _reaches(self, start: list[str], target: str) -> bool:
        seen, stack = set(), list(start)
        while stack:
            cur = stack.pop()
            if cur == target:
                return True
            if cur in seen:
                continue
            seen.add(cur)
            with self._cv:
                node = self._idx.get(cur)
            if node is not None:
                stack.extend(node.depends_on)
        return False

    def _check_dag(self, mid: str, deps: list[str]) -> None:
        if mid in deps:
            raise ValueError(f"görev kendine bağlı olamaz: {mid}")
        for pid in deps:
            if self._phase_of(pid) is None:
                raise ValueError(f"bilinmeyen önceki iş: {pid}")
        if self._reaches(list(deps), mid):
            raise ValueError(f"bağımlılık döngüsü: {mid}")

    def _key(self, w: _Waiter) -> tuple:
        m = self._idx.get(w.mid)
        if m is None:
            return (P3 + 1, 0.0, w.seq)
        root = self._idx.get(m.parent_id, m) if m.kind == "alt" and m.parent_id else m
        return (tier_of(root), float(m.sira_t), w.seq)

    def _may_take(self, w: _Waiter) -> bool:   # under _cv
        free = self.cap - len(self._held)
        if free <= 0:
            return False
        mine = self._key(w)
        ahead = sum(1 for o in self._waiting.values() if o is not w and o.ready and self._key(o) < mine)
        return ahead < free

    # ------------------------------------------------------------------ public: queue
    def submit(self, m: Mission) -> None:
        """Track a new mission (the engine creates it in phase `sırada`). Rejects a dependency cycle (ValueError)."""
        self._check_dag(m.id, list(m.depends_on))
        with self._cv:
            self._idx[m.id] = m
            self._cv.notify_all()
        self._emit(m)

    def acquire(self, mid: str, cancel_event: threading.Event | None = None) -> bool:
        """Block until `mid` may hold an active slot. False = cancelled, unknown, G-SEC closed for a Lucy-own job
        (`why` = "gsec"), or a parent failed with `on_dep_fail="iptal"` (`why` = "bagimlilik:<pid>"). A failed parent
        with "sor" notifies once (`on_dep_failed`) and keeps waiting for Eray's word (`drop_deps` / cancel)."""
        mid = str(mid)
        with self._cv:
            if mid in self._held:
                return True
            self._why.pop(mid, None)
            w = self._waiting.setdefault(mid, _Waiter(mid, next(self._seq)))
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    self._set_why(mid, "iptal")
                    return False
                with self._cv:
                    m = self._idx.get(mid)
                if m is None:
                    self._set_why(mid, "bilinmiyor")
                    return False
                if self._lucy_own(m) and not self._lucy_ok():
                    self._set_why(mid, "gsec")
                    return False
                dep, pid = self._deps(m)
                if dep == "dustu":
                    if m.on_dep_fail == "iptal":
                        self._set_why(mid, f"bagimlilik:{pid}")
                        return False
                    self._tell_dep_failed(m, pid)
                with self._cv:
                    w.ready = dep == "hazir"
                    if w.ready and self._may_take(w):
                        self._held.add(mid)
                        granted = True
                    else:
                        granted = False
                        self._cv.wait(self._tick)
                if granted:
                    return True
        finally:
            with self._cv:
                if self._waiting.get(mid) is w:
                    del self._waiting[mid]
                self._cv.notify_all()

    def _set_why(self, mid: str, why: str) -> None:
        with self._cv:
            self._why[mid] = why

    def _tell_dep_failed(self, m: Mission, pid: str) -> None:
        with self._cv:
            if m.id in self._dep_told:
                return
            self._dep_told.add(m.id)
        if self._on_dep_failed is not None:
            try:
                self._on_dep_failed(m, pid)
            except Exception as exc:  # noqa: BLE001 - the desk/notifier must not break admission
                log.debug("on_dep_failed failed: %s", exc)

    def why(self, mid: str) -> str:
        with self._cv:
            return self._why.get(str(mid), "")

    def holds(self, mid: str) -> bool:
        with self._cv:
            return str(mid) in self._held

    def release(self, mid: str) -> None:
        with self._cv:
            self._held.discard(str(mid))
            self._cv.notify_all()

    @contextmanager
    def yield_slot(self, mid: str, cancel_event: threading.Event | None = None) -> Iterator[None]:
        """Wrap every wait (approval, K17, pause, child, fuse back-off, preemption): the slot is returned during the
        wait and re-acquired after it (priority order). Nested use is a no-op. After exit check `holds(mid)`: False
        means the re-acquire was cancelled or refused (`why`)."""
        mid = str(mid)
        if not self.holds(mid):
            yield
            return
        self.release(mid)
        try:
            yield
        finally:
            self.acquire(mid, cancel_event)

    def preempt_check(self, mid: str) -> bool:
        """At a step safepoint: True = this P3 holder should yield now (wait inside `yield_slot`, reason
        ONCELIK_NEDENI). Only the newest P3 holders, one per ready P1/P2 waiter that has no free slot."""
        mid = str(mid)
        with self._cv:
            if mid not in self._held or len(self._held) < self.cap:
                return False
            m = self._idx.get(mid)
            if m is None or self._key(_Waiter(mid, 0))[0] != P3:
                return False
            higher = sum(1 for w in self._waiting.values() if w.ready and self._key(w)[0] in (P1, P2))
            if not higher:
                return False
            p3 = sorted((h for h in self._held if h in self._idx and self._key(_Waiter(h, 0))[0] == P3),
                        key=lambda h: float(self._idx[h].sira_t), reverse=True)
            return mid in p3[:higher]

    def finish(self, mid: str) -> None:
        """The mission reached a terminal phase: free its slot and drop it from the index (its phase is kept for
        dependents only while some tracked mission still depends on it)."""
        mid = str(mid)
        with self._cv:
            m = self._idx.pop(mid, None)
            self._held.discard(mid)
            self._dep_told.discard(mid)
            if m is not None:
                self._final[mid] = m.phase
            needed = {p for x in self._idx.values() for p in x.depends_on}
            for k in [k for k in self._final if k not in needed]:
                del self._final[k]
            self._cv.notify_all()
        if m is not None:
            self._emit(m)

    def notify(self) -> None:
        """A tracked mission's phase changed (e.g. a parent finished): re-check waiters now."""
        with self._cv:
            self._cv.notify_all()

    # ------------------------------------------------------------------ public: Eray's controls
    def set_priority(self, mid: str, tier: int | str) -> bool:
        """`oncele` → P1 ("hemen"); P2/"normal" returns Eray's job to the normal tier. Saved on the mission."""
        oncelik = {P1: "hemen", P2: "normal", P3: "kendi"}.get(tier, tier) if isinstance(tier, int) else str(tier)
        if oncelik not in ("hemen", "normal", "kendi"):
            raise ValueError(f"bilinmeyen öncelik: {tier!r}")
        with self._cv:
            m = self._idx.get(str(mid))
        if m is None:
            return False
        if oncelik == "normal" and is_lucy(m) and m.oncelik == "hemen":
            oncelik = "kendi"
        m.oncelik = oncelik
        m.touch()
        self._save(m)
        self.notify()
        self._emit(m)
        return True

    def chain(self, mid: str, after_mid: str) -> bool:
        """Run `mid` after `after_mid` (DAG; cycle → ValueError). Only a still-queued mission can be chained."""
        with self._cv:
            m = self._idx.get(str(mid))
        if m is None or m.phase != "sırada" or self.holds(m.id):
            return False
        after_mid = str(after_mid)
        if after_mid in m.depends_on:
            return True
        self._check_dag(m.id, [*m.depends_on, after_mid])
        m.depends_on = [*m.depends_on, str(after_mid)]
        m.touch()
        self._save(m)
        self.notify()
        return True

    def drop_deps(self, mid: str) -> bool:
        """Eray said run it anyway (a parent failed, "sor"): clear the dependency and admit normally."""
        with self._cv:
            m = self._idx.get(str(mid))
            if m is None:
                return False
            self._dep_told.discard(m.id)
        m.depends_on = []
        m.touch()
        self._save(m)
        self.notify()
        return True

    def list(self) -> list[dict]:
        """Tracked missions in START order (stable labels for "ikinciyi"); memory only, no store scan."""
        with self._cv:
            items = sorted(self._idx.values(), key=lambda x: (float(x.created), x.id))
            held, waiting = set(self._held), set(self._waiting)
        out = []
        for m in items:
            out.append({"mid": m.id, "is_id": m.task_id, "is": m.goal[:120], "kim": "Lucy" if is_lucy(m) else "Eray",
                        "durum": m.phase, "oncelik": m.oncelik, "tier": self._tier(m), "kind": m.kind,
                        "parent_id": m.parent_id, "sonra": list(m.depends_on), "slot": m.id in held,
                        "bekliyor": m.id in waiting})
        return out

    # ------------------------------------------------------------------ restart (Eray 2.15 Q2)
    def recover(self) -> dict[str, str]:
        """Startup scan of the live store (replaces `MissionStore.restart_scan`; no model call). Returns
        {mid: outcome}: "sirada" (re-queued; Lucy-own re-checked by G-SEC at admission), "duraklatildi" (paused by
        Eray, stays), "onay" (parked for Eray, F12), "kesildi" (cut mid-way → `yarıda_kaldı`; Eray's ones are judged
        after the greeting). In-flight step markers are kept so the resume verifies a cut step before any re-run."""
        out: dict[str, str] = {}
        kesilen: list[str] = []
        for m in self.store.active():
            ph = m.phase
            # Only Eray's own pause stays paused; any engine wait (preemption, Q1 game/call, K17) was cut mid-way.
            eray_bekletti = ph == "duraklatıldı" and bool(m.history) and \
                str(m.history[-1].get("reason") or "") == ERAY_BEKLETTI
            if ph == "sırada":
                outcome = "sirada"
            elif eray_bekletti:
                outcome = "duraklatildi"
            elif ph == "onay_bekliyor" and m.bekleyen_onaylar:
                outcome = "onay"
            elif ph in _KESILEN or ph == "duraklatıldı":
                m.failure_reason = m.failure_reason or "Lucy yeniden başlatıldı; görev yarıda kaldı"
                son_t = float(m.updated)   # last real activity; set_phase below touches `updated`
                try:
                    m.set_phase("yarıda_kaldı", "yeniden başlatma")
                except PhaseError:
                    continue
                m.history[-1]["son_t"] = son_t   # the Q2 judge measures "how long ago" from this
                outcome = "kesildi"
                if m.kind != "alt" and not is_lucy(m):
                    kesilen.append(m.id)
            else:
                continue
            dirty = outcome == "kesildi"
            if m.processes:
                m.processes = []   # those processes died with the old Lucy process
                dirty = True
            if dirty:
                self._save(m)
            if outcome != "kesildi":
                with self._cv:
                    self._idx[m.id] = m
            out[m.id] = outcome
        with self._cv:
            self._kesilen = kesilen
            self._cv.notify_all()
        return out

    def interrupted(self) -> _Liste[Mission]:
        """Eray missions cut by this restart that are still `yarıda_kaldı` (judge candidates)."""
        with self._cv:
            ids = list(self._kesilen)
        out = []
        for mid in ids:
            m = self.store.load(mid)
            if m is not None and m.phase == "yarıda_kaldı":
                out.append(m)
        return out

    def judge_interrupted(self, judge: Callable[[_Liste[Mission]], dict[str, str]] | None = None, *,
                          resume: Callable[[Mission], bool] | None = None) -> dict[str, str]:
        """After the greeting: ONE batched judge call over this restart's interrupted Eray missions (time + task).
        "vazgec" → `vazgeçildi` (momentary request, stale); "surdur" → `resume(m)` (Engine resume from the last
        verified step; it settles the in-flight marker and re-runs through `red_line`). A missing or unknown verdict,
        a judge error, or no resume callback leaves the mission `yarıda_kaldı` (Lucy can ask). Kill switch → nothing."""
        with self._cv:
            ids, self._kesilen = list(self._kesilen), []   # one judgement per restart
        if not ids or self._killed():
            return {}
        adaylar = [m for m in (self.store.load(mid) for mid in ids) if m is not None and m.phase == "yarıda_kaldı"]
        if not adaylar:
            return {}
        judge = judge or default_recover_judge
        try:
            verdicts = dict(judge(adaylar) or {})
        except Exception as exc:  # noqa: BLE001 - model/provider failure: honest no-op, missions stay as they are
            log.warning("recover judge failed: %s", exc)
            return {m.id: "kaldi" for m in adaylar}
        out: dict[str, str] = {}
        for m in adaylar:
            karar = str(verdicts.get(m.id) or "").strip()
            if karar == "vazgec":
                m.set_phase("vazgeçildi", "yeniden başlatma: anlık istekti, vakti geçti (Q2)")
                m.failure_reason = m.failure_reason or "yeniden başlatma sonrası vakti geçmiş anlık istek"
                self._save(m)
                self._emit(m)
                out[m.id] = "vazgecildi"
            elif karar == "surdur" and resume is not None and not self._killed():
                try:
                    ok = bool(resume(m))
                except Exception as exc:  # noqa: BLE001 - a failed resume leaves the mission interrupted
                    log.warning("resume %s failed: %s", m.id, exc)
                    ok = False
                out[m.id] = "surduruldu" if ok else "kaldi"
            else:
                out[m.id] = "kaldi"
        return out


# ---------------------------------------------------------------- default Q2 judge (one model call)
_JUDGE_SYSTEM = (
    "Lucy yeniden başlatıldı; Eray'ın bazı işleri yarıda kaldı. Her iş için zamana ve işin kendisine bakarak karar "
    "ver: o anlık bir istekse ve vakti geçtiyse (ör. bir şeyi o an açmak, kısa bir bakış) 'vazgec'; hâlâ anlamlı, "
    "önemli bir işse (ör. süren bir araştırma, yarım bir proje) 'surdur' — iş son doğrulanmış adımından devam eder. "
    "Emin değilsen o işi listeye koyma (Lucy Eray'a sorar). YALNIZ JSON döndür: "
    '{"kararlar": [{"id": "M1", "karar": "surdur"|"vazgec", "neden": "kısa"}]}')


def recover_messages(missions: list[Mission], now: float | None = None) -> list[dict]:
    now = time.time() if now is None else now
    lines = []
    for m in missions:
        last = m.history[-1] if m.history else {}
        son_t = last.get("son_t") if last.get("phase") == "yarıda_kaldı" else None
        dk = max(0, int((now - float(son_t if son_t is not None else m.updated)) // 60))
        done = sum(1 for s in m.steps if s.status == "doğrulandı")
        lines.append(json.dumps({"id": m.id, "is": m.goal[:300], "kesileli_dk": dk,
                                 "adim": f"{done}/{len(m.steps)} doğrulandı", "durum": m.progress_line()[:160]},
                                ensure_ascii=False))
    return [{"role": "system", "content": _JUDGE_SYSTEM}, {"role": "user", "content": "\n".join(lines)}]


def parse_verdicts(raw: str, ids: set[str]) -> dict[str, str]:
    try:
        d = json.loads(raw or "")
    except ValueError:
        return {}
    items = d.get("kararlar") if isinstance(d, dict) else None
    out: dict[str, str] = {}
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and str(it.get("id")) in ids and it.get("karar") in KARARLAR:
            out[str(it["id"])] = str(it["karar"])
    return out


def default_recover_judge(missions: list[Mission], *, llm: Callable[[list[dict]], str] | None = None,
                          now: float | None = None) -> dict[str, str]:
    """`mission_recover` role (profile from T4b). One call for the whole batch; invalid output → {} (all stay)."""
    if not missions:
        return {}
    msgs = recover_messages(missions, now)
    if llm is None:
        from core.llm_gateway import create

        r = create("mission_recover", messages=msgs, temperature=0.0, max_tokens=800,
                   response_format={"type": "json_object"})
        raw = str(r.choices[0].message.content or "")
    else:
        raw = llm(msgs)
    return parse_verdicts(raw, {m.id for m in missions})


# ---------------------------------------------------------------- background LLM slots (foreground first)
class LlmSlots:
    """Background LLM calls take a slot (engineering cap); the foreground (Eray's live turn) never waits and, while it
    has a call in flight, new background calls wait. A provider 429 on a background purpose cools only background
    calls (`cool_background`, engineering back-off) - the foreground is untouched."""

    def __init__(self, background: int | None = None, *, tick: float | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.cap = max(1, int(background if background is not None
                              else _cfg("task_engine.bg_llm_concurrent", ARKA_LLM_VARSAYILAN)))
        self._tick = float(tick if tick is not None else BEKLEME_ADIMI_SN)
        self._clock = clock
        self._cv = threading.Condition(threading.Lock())
        self._fg = 0
        self._bg = 0
        self._cool_until = 0.0

    @contextmanager
    def slot(self, foreground: bool, cancel_event: threading.Event | None = None) -> Iterator[bool]:
        """Yields True when the call may run; False only for a cancelled background wait (do not call)."""
        if foreground:
            with self._cv:
                self._fg += 1
            try:
                yield True
            finally:
                with self._cv:
                    self._fg -= 1
                    self._cv.notify_all()
            return
        ok = False
        with self._cv:
            while not (cancel_event is not None and cancel_event.is_set()):
                if self._fg == 0 and self._bg < self.cap and self._clock() >= self._cool_until:
                    self._bg += 1
                    ok = True
                    break
                self._cv.wait(self._tick)
        try:
            yield ok
        finally:
            if ok:
                with self._cv:
                    self._bg -= 1
                    self._cv.notify_all()

    def cool_background(self, seconds: float) -> None:
        with self._cv:
            self._cool_until = max(self._cool_until, self._clock() + max(0.0, float(seconds)))
            self._cv.notify_all()

    def snapshot(self) -> dict:
        with self._cv:
            return {"fg": self._fg, "bg": self._bg, "cap": self.cap,
                    "cooling": max(0.0, self._cool_until - self._clock())}


_SLOTS: list[LlmSlots] = []
_SLOTS_LOCK = threading.Lock()


def llm_slots() -> LlmSlots:
    """Process-wide background LLM slots (adopted by the gateway/engine in MM4/T9)."""
    with _SLOTS_LOCK:
        if not _SLOTS:
            _SLOTS.append(LlmSlots())
        return _SLOTS[0]
