"""Resource coordinator (step 5 MM1): who holds HAND and which paths are read/write-locked across missions.

Sole authority over two shared resources (memory only, never persisted):
- HAND = screen, mouse, keyboard, focus and clipboard. One holder at a time; tiers P0 (live foreground turn) > P1
  (Eray mission "hemen") > P2 (Eray mission) > P3 (Lucy's own). FIFO inside a tier.
- Path read/write locks: many readers or one writer per path; a path conflicts with its ancestors/descendants;
  "*" is exclusive (unparseable mutating shell). Paths inside the mission's own workspace are not locked.

Lock order (design spec section 9): scheduler._lock -> path locks -> HAND. Here paths and HAND are taken together,
atomically, under one internal condition (all-or-nothing; no hold-and-wait). A requester that must wait holds nothing
of its own: it drops its idle sticky lease and waits inside the caller's `waiter` context (the scheduler's
`yield_slot`), so no lock or slot is held across a wait. Nothing here calls out while holding the internal lock.

Sticky lease: after a HAND action a mission (not the live turn) keeps HAND (see-then-click pairs) until its step ends (`drop`), a waiter
of the same or higher tier appears, or the idle watchdog frees it. A revoked holder's next grant carries
`YENIDEN_BAK`. The live turn (P0) waits at most `P0_EL_BEKLEME_SN` for an in-flight action, then sets that lease's
`abort` event (HAND executors check it at chunk boundaries), then gives up honestly.

Eray first (Eray 2.15 Q1): below P0, HAND is taken only when Eray is away or at a typing lull, never during a game or
a call or a fullscreen app. Typing lull = Eray's own last input, measured with `InputLedger`: every Lucy input-injection
site wraps its SendInput/pyautogui call in `own_input()`, so GetLastInputInfo ticks inside those windows are Lucy's
and the rest are Eray's. No global keyboard/mouse hook. Chunked typing uses `InputGuard` to re-check between chunks
(Eray input, foreground window, focused element, abort).

Permission is not decided here (the gate does that); `hold` only orders contention. ADR-044: no behaviour caps;
the numbers below are engineering limits.
"""
from __future__ import annotations

import itertools
import logging
import os
import sys
import threading
import time
from collections import deque
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from typing import Callable, ContextManager, Iterator
from core import config

# ---------------------------------------------------------------- engineering limits
P0_EL_BEKLEME_SN = config.get("resources.p0_wait_sec")      # engineering limit (ADR-044): live turn waits this long for an in-flight action, then aborts it
EL_YAPISKAN_SN = config.get("resources.sticky_sec")       # engineering limit (ADR-044): idle sticky HAND lease watchdog
BEKLEME_ADIMI_SN = config.get("resources.wait_tick_sec")     # engineering limit (ADR-044): wait tick for cancel/abort/watchdog checks
YAZMA_DURAKSAMA_SN = config.get("resources.typing_pause_sec")    # engineering limit (ADR-044): perception threshold for "Eray paused typing"
KENDI_GIRDI_PAYI_SN = config.get("resources.own_input_slack_sec")  # engineering limit (ADR-044): tick slack around Lucy's own injected input windows
KENDI_GIRDI_HALKA = config.get("resources.own_input_ring")      # engineering limit (ADR-044): remembered own-input windows (ring size, memory bound)

P0, P1, P2, P3 = 0, 1, 2, 3
TUR = "tur"                 # holder id of the live foreground turn (P0)
TUM = "*"                   # exclusive path token

HAND_ETKILERI = frozenset({"gui", "gezinme"})      # same facts as brain_exec.K17_ETKILERI
_YAZAN_ETKILER = frozenset({"yerel_yazma", "silme", "komut"})
_PANO_ARACLARI = frozenset({"type_into_ui_element"})  # clipboard paste -> needs HAND
ENGELLI_ETKINLIK = frozenset({"oyun", "görüşme"})

# Runtime text (Turkish, goes into Lucy's tool result).
YENIDEN_BAK = "ekran değişmiş olabilir, yeniden bak"
MESGUL = "ekran ve klavye şu an başka bir işte; biraz sonra yeniden dene"
IC_ICE = "bu iş zaten kaynak tutuyor; iç içe bekleme yapılmaz, adımı yeniden dene"
IPTAL = "iş durduruldu"


@dataclass(frozen=True)
class Need:
    hand: bool = False
    reads: frozenset = frozenset()
    writes: frozenset = frozenset()

    @property
    def empty(self) -> bool:
        return not (self.hand or self.reads or self.writes)


@dataclass
class Grant:
    ok: bool
    note: str = ""
    wait: str = ""          # "" | "etkinlik" (game/call/fullscreen) | "k17" | "mesgul" | "iptal"
    abort: threading.Event | None = None   # HAND lease abort; executors check it at chunk boundaries


@dataclass
class _Lease:
    mid: str
    tier: int
    depth: int = 0
    last: float = 0.0
    abort: threading.Event = field(default_factory=threading.Event)

    @property
    def inflight(self) -> bool:
        return self.depth > 0


@dataclass
class _Waiter:
    seq: int
    mid: str
    tier: int
    need: Need


# ---------------------------------------------------------------- Lucy's own input vs Eray's input
def _default_input_age() -> float:
    from core import presence

    return float(presence.input_idle_seconds())


class InputLedger:
    """Separates Eray's input from Lucy's injected input without a global hook.

    `own()` stamps a window around every injected event; `sample()` reads the OS last-input time and keeps it as
    Eray's only when it falls outside Lucy's windows (with slack). Limitation: Eray input fully inside one of Lucy's
    windows is masked, so callers type in short chunks and re-check between them (`InputGuard`)."""

    def __init__(self, input_age: Callable[[], float] | None = None, clock: Callable[[], float] = time.monotonic,
                 slack: float = KENDI_GIRDI_PAYI_SN, ring: int = KENDI_GIRDI_HALKA):
        self._age = input_age or _default_input_age
        self._clock = clock
        self._slack = slack
        self._lock = threading.Lock()
        self._windows: deque = deque(maxlen=ring)
        self._open: dict[int, float] = {}
        self._ids = itertools.count(1)
        self._eray_t = 0.0      # 0 = not seen yet

    def _is_own(self, t: float) -> bool:
        s = self._slack
        if any(t >= start - s for start in self._open.values()):
            return True
        return any(start - s <= t <= end + s for start, end in self._windows)

    def sample(self) -> None:
        try:
            age = max(0.0, float(self._age()))
        except (ImportError, OSError, AttributeError, ValueError, TypeError):
            return
        t = self._clock() - age
        with self._lock:
            if not self._is_own(t) and t > self._eray_t:
                self._eray_t = t

    @contextmanager
    def own(self) -> Iterator[None]:
        self.sample()   # record Eray's latest tick before Lucy's input overwrites it
        k = next(self._ids)
        with self._lock:
            self._open[k] = self._clock()
        try:
            yield
        finally:
            end = self._clock()
            with self._lock:
                start = self._open.pop(k, end)
                self._windows.append((start, end))

    def eray_last(self) -> float:
        self.sample()
        with self._lock:
            return self._eray_t

    def eray_idle(self) -> float:
        """Seconds since Eray's own last keyboard/mouse input (inf if none seen this run)."""
        t = self.eray_last()
        return float("inf") if not t else max(0.0, self._clock() - t)

    def eray_since(self, t0: float) -> bool:
        return self.eray_last() > t0


LEDGER = InputLedger()


def own_input() -> ContextManager[None]:
    """Wrap every Lucy SendInput/pyautogui/keybd_event/mouse_event call: `with own_input(): pyautogui.click(x, y)`."""
    return LEDGER.own()


def eray_input_idle() -> float:
    return LEDGER.eray_idle()


def _default_foreground():
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        return int(ctypes.windll.user32.GetForegroundWindow() or 0)
    except (OSError, AttributeError):
        return None


ERAY_DOKUNDU = "Eray klavyeye/fareye dokundu; ekran işini bıraktım"


def _pick_sense(sense):
    """The hand sense a guard reads: an explicit object, None (= old ledger tick), or "auto" = the process-wide sense
    when it is up (else None)."""
    if sense != "auto":
        return sense or None
    try:
        from perception import hand_sense

        return hand_sense.SENSE if hand_sense.ensure() else None
    except Exception:  # noqa: BLE001 — unavailable sense = old behaviour
        logging.getLogger(__name__).debug("hand sense unavailable", exc_info=True)
        return None


class InputGuard:
    """Chunked typing/clicking re-check: `g = InputGuard(...)`; per chunk `why = g.check()`; if why: stop; else
    `with g.inject(): send(chunk)`. Abort reasons: cancel/abort event, Eray input since the guard began, foreground
    window changed, focused element changed. UIA patterns and Playwright CDP do not need this (no input tick).

    Eray's input: with the hand sense available (`perception.hand_sense`, physical Raw Input) only DELIBERATE physical
    input since the guard began counts (a key, button, wheel, or a move above the noise floor); mouse drift never does.
    Without the sense (flag off, not Windows, registration failed; or `sense=None`) the old one-timestamp ledger tick
    is used unchanged. `sense="auto"` picks the process-wide sense; tests pass a fake or None."""

    def __init__(self, ledger: InputLedger | None = None, *, cancel_event: threading.Event | None = None,
                 abort: threading.Event | None = None, foreground: Callable[[], object] | None = None,
                 focused: Callable[[], object] | None = None, sense: object = "auto"):
        self._ledger = ledger or LEDGER
        self._sense = _pick_sense(sense)
        self._st0 = self._sense.now() if self._sense is not None else 0.0
        self._events = [e for e in (cancel_event, abort) if e is not None]
        self._fg = foreground or _default_foreground
        self._focused = focused
        self._t0 = self._ledger._clock()
        self._ledger.sample()
        self._fg0 = self._fg()
        self._focus0 = focused() if focused else None

    def check(self) -> str:
        if any(e.is_set() for e in self._events):
            return IPTAL
        if self._eray_touched():
            return ERAY_DOKUNDU
        if self._fg() != self._fg0:
            return "ön pencere değişti; ekran işini bıraktım"
        if self._focused is not None and self._focused() != self._focus0:
            return "odak başka bir öğeye geçti; ekran işini bıraktım"
        return ""

    def _eray_touched(self) -> bool:
        sense = self._sense
        if sense is not None:
            try:
                h = sense.since(self._st0)
                if h.available:
                    return bool(sense.deliberate(h))
            except Exception:  # noqa: BLE001 — a sense failure falls back to the ledger tick, never raises
                logging.getLogger(__name__).debug("hand sense read failed; ledger tick used", exc_info=True)
        return self._ledger.eray_since(self._t0)

    def inject(self) -> ContextManager[None]:
        return self._ledger.own()


# ---------------------------------------------------------------- Eray-first gate (Q1)
def _default_away() -> bool:
    from core import presence

    return bool(presence.is_away())


def eray_activity() -> tuple[str, bool]:
    """Public accessor (MM4, X15): (Eray's activity, fullscreen) from the perception loop's last reading
    (`initiative.work_activity` / `last_context`; read-only, no new sensing)."""
    from core.mind import initiative

    act = str(initiative.work_activity() or initiative.current_activity() or "")
    return act, bool(getattr(initiative.last_context(), "fullscreen", False))


_default_activity = eray_activity


def eray_gate(*, away: Callable[[], bool] | None = None, activity: Callable[[], tuple[str, bool]] | None = None,
              idle: Callable[[], float] | None = None, lull: float = YAZMA_DURAKSAMA_SN) -> tuple[str, str]:
    """Can a background mission use HAND now? -> ("", "") yes; (note, "etkinlik") not during game/call/fullscreen;
    (note, "lull") wait for a typing pause."""
    try:
        if (away or _default_away)():
            return "", ""
    except (ImportError, AttributeError, OSError):
        pass
    try:
        act, full = (activity or _default_activity)()
    except (ImportError, AttributeError, OSError):
        act, full = "", False
    if act in ENGELLI_ETKINLIK or full:
        ne = {"oyun": "oyunda", "görüşme": "görüşmede"}.get(act, "tam ekran bir şeyde")
        return (f"YAPILMADI — bekliyor: Eray {ne}; o sürerken arka plan işim ekranı, fareyi, klavyeyi kullanmaz. "
                "Ekransız yoldan (dosya, ağ, pencere açmayan komut) sürdür; bu adım sonra yeniden denenecek."), "etkinlik"
    if (idle or eray_input_idle)() < lull:
        return "Eray yazıyor; ekran işi bir duraklama bekliyor", "lull"
    return "", ""


# ---------------------------------------------------------------- coordinator
def _default_effect(name: str, args: dict) -> str | None:
    from core.redline import effects

    return effects.of(name, args)


def _default_targets(name: str, args: dict, eff: str | None) -> tuple[frozenset, frozenset]:
    """Paths from `core.redline.hedefler` (MM4). Until it exists, a mutating tool locks "*" (fail-closed)."""
    try:
        from core import redline

        fn = getattr(redline, "hedefler")
    except (ImportError, AttributeError):
        fn = None
    if fn is not None:
        reads, writes = fn(name, args)
        return frozenset(reads or ()), frozenset(writes or ())
    return frozenset(), (frozenset({TUM}) if eff in _YAZAN_ETKILER else frozenset())


def _default_canon(p: str) -> str:
    try:
        from core.redline import paths

        fn = getattr(paths, "canon")
        return str(fn(p))
    except (ImportError, AttributeError):
        return os.path.normcase(os.path.abspath(os.path.expanduser(str(p))))


def _default_holder_change() -> None:
    try:
        from tools import browser

        fn = getattr(browser, "forget_dom")
    except (ImportError, AttributeError):
        return
    fn()


def _under(child: str, parent: str) -> bool:
    if child == parent:
        return True
    base = parent.rstrip("/\\")
    return child.startswith(base + "\\") or child.startswith(base + "/")


def _conflict(a: str, b: str) -> bool:
    return a == TUM or b == TUM or _under(a, b) or _under(b, a)


class ResourceCoordinator:
    def __init__(self, *, effect_of: Callable | None = None, targets: Callable | None = None,
                 canon: Callable[[str], str] | None = None, gate: Callable[[], tuple[str, str]] | None = None,
                 on_holder_change: Callable[[], None] | None = None, clock: Callable[[], float] = time.monotonic,
                 p0_wait: float = P0_EL_BEKLEME_SN, sticky_idle: float = EL_YAPISKAN_SN,
                 tick: float = BEKLEME_ADIMI_SN):
        self._effect_of = effect_of or _default_effect
        self._targets = targets or _default_targets
        self._canon = canon or _default_canon
        self._gate = gate or eray_gate
        self._on_change = on_holder_change or _default_holder_change
        self._clock = clock
        self._p0_wait = p0_wait
        self._sticky_idle = sticky_idle
        self._tick = tick
        self._cv = threading.Condition(threading.Lock())
        self._rd: dict[str, dict[str, int]] = {}
        self._wr: dict[str, dict[str, int]] = {}
        self._hand: _Lease | None = None
        self._last_holder = ""
        self._revoked: set[str] = set()
        self._waiters: list[_Waiter] = []
        self._seq = itertools.count(1)

    # ------------------------------------------------ needs
    def need(self, name: str, args: dict | None = None, workspace: str | None = None) -> Need:
        a = args if isinstance(args, dict) else {}
        n = str(name or "")
        eff = self._effect_of(n, a)
        hand = eff in HAND_ETKILERI or n in _PANO_ARACLARI or (n == "proje_calistir" and bool(a.get("detached")))
        reads, writes = self._targets(n, a, eff)
        ws = self._canon(workspace) if workspace else ""

        def keep(paths) -> frozenset:
            out = set()
            for p in paths:
                if p != TUM and workspace and not os.path.isabs(str(p)):
                    p = os.path.join(str(workspace), str(p))   # a workspace tool's relative path is inside it
                c = TUM if p == TUM else self._canon(p)
                if c != TUM and ws and _under(c, ws):
                    continue
                out.add(c)
            return frozenset(out)

        w = keep(writes)
        return Need(hand=hand, reads=keep(reads) - w, writes=w)

    # ------------------------------------------------ internal state (call under self._cv)
    def _holds_any(self, mid: str) -> bool:
        if self._hand is not None and self._hand.mid == mid and self._hand.inflight:
            return True
        return any(mid in h for h in self._rd.values()) or any(mid in h for h in self._wr.values())

    def _paths_free(self, mid: str, need: Need) -> bool:
        for w in need.writes:
            for table in (self._rd, self._wr):
                for p, holders in table.items():
                    if _conflict(w, p) and any(m != mid for m in holders):
                        return False
        for r in need.reads:
            for p, holders in self._wr.items():
                if _conflict(r, p) and any(m != mid for m in holders):
                    return False
        return True

    def _expire_sticky(self) -> None:
        h = self._hand
        if h is not None and not h.inflight and self._clock() - h.last >= self._sticky_idle:
            self._hand = None
            self._cv.notify_all()

    def _first_ready(self) -> _Waiter | None:
        ready = [w for w in self._waiters if w.need.hand and self._paths_free(w.mid, w.need)]
        return min(ready, key=lambda w: (w.tier, w.seq)) if ready else None

    def _hand_free_for(self, me: _Waiter) -> bool:
        self._expire_sticky()
        h = self._hand
        if h is not None and h.mid == me.mid:
            return True
        best = self._first_ready()
        if best is not None and best is not me and (best.tier, best.seq) < (me.tier, me.seq):
            return False
        if h is None:
            return True
        return not h.inflight and me.tier <= h.tier   # revoke an idle sticky lease for an equal/higher tier

    def _can_take(self, me: _Waiter) -> bool:
        return self._paths_free(me.mid, me.need) and (not me.need.hand or self._hand_free_for(me))

    def _take(self, me: _Waiter) -> tuple[Grant, bool]:
        mid, need = me.mid, me.need
        for table, paths in ((self._rd, need.reads), (self._wr, need.writes)):
            for p in paths:
                holders = table.setdefault(p, {})
                holders[mid] = holders.get(mid, 0) + 1
        if not need.hand:
            return Grant(ok=True), False
        note, changed = "", False
        h = self._hand
        if h is None or h.mid != mid:
            if h is not None:
                self._revoked.add(h.mid)
            h = self._hand = _Lease(mid=mid, tier=me.tier)
            changed = bool(self._last_holder) and self._last_holder != mid
            self._last_holder = mid
            if mid in self._revoked:
                self._revoked.discard(mid)
                note = YENIDEN_BAK
        h.depth += 1
        return Grant(ok=True, note=note, abort=h.abort), changed

    def _untake(self, mid: str, need: Need) -> None:
        for table, paths in ((self._rd, need.reads), (self._wr, need.writes)):
            for p in paths:
                holders = table.get(p)
                if not holders or mid not in holders:
                    continue
                holders[mid] -= 1
                if holders[mid] <= 0:
                    del holders[mid]
                if not holders:
                    del table[p]
        h = self._hand
        if need.hand and h is not None and h.mid == mid and h.depth > 0:
            h.depth -= 1
            if h.depth == 0:
                h.last = self._clock()
                h.abort.clear()
                if h.tier == P0 or any(w.mid != mid and w.need.hand and w.tier <= h.tier for w in self._waiters):
                    # The live turn keeps no sticky lease (it has no step end and outranks everyone anyway);
                    # no sticky renewal while an equal/higher-tier waiter exists.
                    self._hand = None
        self._cv.notify_all()

    # ------------------------------------------------ public
    @contextmanager
    def hold(self, mid: str, tier: int, need: Need, cancel_event: threading.Event | None = None, *,
             k17: Callable[[], str] | None = None,
             waiter: Callable[[], ContextManager] | None = None, handed: bool = False) -> Iterator[Grant]:
        """Acquire need's paths + HAND all-or-nothing; yields a Grant (check `.ok`). Waits run inside `waiter()` (the
        scheduler's yield_slot) with nothing held. `k17` re-reads the K17 fact after HAND is acquired (no TOCTOU).
        `handed`: Eray handed the screen over (a play session he asked for), so only the "Eray is in a game /
        fullscreen / typing" gate is skipped; tiers, FIFO, the sticky lease and P0 preemption are unchanged."""
        g = self._acquire(str(mid), int(tier), need, cancel_event, k17, waiter, handed)
        try:
            yield g
        finally:
            if g.ok:
                with self._cv:
                    self._untake(str(mid), need)

    def _acquire(self, mid, tier, need, cancel_event, k17, waiter, handed: bool = False) -> Grant:
        if need.empty:
            return Grant(ok=True)
        wctx = waiter or nullcontext
        cancelled = (lambda: cancel_event.is_set()) if cancel_event is not None else (lambda: False)
        gated = need.hand and tier != P0 and not handed
        me = _Waiter(seq=next(self._seq), mid=mid, tier=tier, need=need)
        with self._cv:
            self._waiters.append(me)
        try:
            while True:
                if cancelled():
                    return Grant(ok=False, note=IPTAL, wait="iptal")
                if gated:
                    note, kind = self._gate()
                    if kind == "etkinlik":
                        return Grant(ok=False, note=note, wait="etkinlik")
                    if kind == "lull":
                        with wctx():
                            while not cancelled() and self._gate()[1] == "lull":
                                if cancel_event is not None:
                                    cancel_event.wait(self._tick)
                                else:
                                    time.sleep(self._tick)
                        continue
                g, changed, must_wait = self._try_take(me)
                if g is None and not must_wait:
                    return Grant(ok=False, note=IC_ICE, wait="mesgul")
                if g is None:
                    g = self._wait_take(me, wctx, cancelled)
                    if g is None:
                        continue
                    if not g.ok:
                        return g
                    changed = g.wait == "_changed"
                    g.wait = ""
                # Taken: anything raising before `return g` must give the take back, else HAND/path holds leak
                # forever (hold()'s finally never runs because _acquire never returned a grant).
                held = True
                try:
                    if changed:
                        self._on_change_safe()
                    if need.hand:
                        why = k17() if k17 is not None else ""
                        if why:
                            held = False
                            self._give_back(mid, need)
                            return Grant(ok=False, note=why, wait="k17")
                        if gated:
                            note, kind = self._gate()
                            if kind:
                                held = False
                                self._give_back(mid, need)
                                if kind == "etkinlik":
                                    return Grant(ok=False, note=note, wait="etkinlik")
                                continue
                except BaseException:
                    if held:
                        self._give_back(mid, need)
                    raise
                return g
        finally:
            with self._cv:
                if me in self._waiters:
                    self._waiters.remove(me)
                self._cv.notify_all()

    def _give_back(self, mid: str, need: Need) -> None:
        with self._cv:
            self._untake(mid, need)
            h = self._hand
            if h is not None and h.mid == mid and not h.inflight:
                self._hand = None
                self._cv.notify_all()

    def _try_take(self, me: _Waiter) -> tuple[Grant | None, bool, bool]:
        """-> (grant, holder_changed, must_wait). must_wait False = nested request that cannot wait."""
        with self._cv:
            if self._can_take(me):
                g, changed = self._take(me)
                return g, changed, False
            if self._holds_any(me.mid):
                return None, False, False
            h = self._hand
            if h is not None and h.mid == me.mid and not h.inflight:
                self._hand = None                 # hold nothing while waiting
                self._revoked.add(me.mid)
                self._cv.notify_all()
            return None, False, True

    def _wait_take(self, me: _Waiter, wctx, cancelled) -> Grant | None:
        """Wait (inside the caller's waiter, nothing held) until the need looks takeable; None = retry the loop."""
        started = self._clock()
        aborted = False
        with wctx():
            with self._cv:
                while True:
                    if cancelled():
                        return Grant(ok=False, note=IPTAL, wait="iptal")
                    if self._can_take(me):
                        if wctx is nullcontext:
                            g, changed = self._take(me)
                            if changed:
                                g.wait = "_changed"
                            return g
                        return None
                    if me.tier == P0 and me.need.hand:
                        waited = self._clock() - started
                        h = self._hand
                        if waited >= self._p0_wait and h is not None and h.inflight and not aborted:
                            h.abort.set()
                            aborted = True
                        if waited >= 2 * self._p0_wait:
                            return Grant(ok=False, note=MESGUL, wait="mesgul")
                    self._cv.wait(self._tick)

    def _on_change_safe(self) -> None:
        try:
            self._on_change()
        except Exception:   # best-effort callout (e.g. a Playwright Error from forget_dom) must never escape
            logging.getLogger(__name__).warning("on_holder_change failed", exc_info=True)

    def drop(self, mid: str) -> None:
        """Release mid's idle sticky HAND lease (step end, before any wait, mission end)."""
        with self._cv:
            h = self._hand
            if h is not None and h.mid == str(mid) and not h.inflight:
                self._hand = None
                self._cv.notify_all()

    def abort_hand(self) -> None:
        """Kill switch: abort the in-flight HAND action at its next chunk boundary and free an idle lease."""
        with self._cv:
            h = self._hand
            if h is None:
                return
            if h.inflight:
                h.abort.set()
            else:
                self._hand = None
            self._cv.notify_all()

    def eray_engeli(self) -> str:
        """The Eray-first fact for background HAND use right now: "etkinlik" (game/call/fullscreen), "lull" (typing)
        or "" (free / away). Read-only; the engine waits on "etkinlik" instead of retrying a screen step."""
        try:
            return str(self._gate()[1] or "")
        except (ImportError, AttributeError, OSError):
            return ""

    def snapshot(self) -> dict:
        with self._cv:
            self._expire_sticky()
            h = self._hand
            return {
                "hand": None if h is None else {"mid": h.mid, "tier": h.tier, "inflight": h.inflight},
                "reads": {p: sorted(m) for p, m in self._rd.items()},
                "writes": {p: sorted(m) for p, m in self._wr.items()},
                "waiting": [(w.mid, w.tier) for w in sorted(self._waiters, key=lambda w: (w.tier, w.seq))],
            }


_COORD: list = []
_COORD_LOCK = threading.Lock()


def coordinator() -> ResourceCoordinator:
    """The process-wide coordinator (engine default when no `resources=` kwarg; the live turn's P0 hold uses the
    same one, MM5). Memory only."""
    with _COORD_LOCK:
        if not _COORD:
            _COORD.append(ResourceCoordinator())
        return _COORD[0]
