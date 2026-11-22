"""ApprovalBroker (step 5 MM3): which mission approval question is open to Eray, one per channel.

Single authority for the ORDER of mission approval questions; it never speaks and never listens (Lucy is the only
voice, Eray 2.15). It opens the one question being asked as `core/mind/pending` (`kind="onay"`, details carry
`mission_id`/`is_id`/`kanal`/`lucy_sozu`); VoiceGate (MM5) speaks it when Lucy has the floor, the dialog loop's
Understanding reads Eray's answer against that pending question and calls `resolve(qid, result)`.

No persisted state of its own: the durable record is each mission's `bekleyen_onaylar` (F12). `recover(missions)`
rebuilds the queue from those on start/recover, so a restart neither loses nor doubles a question.

Order: tier (P0 foreground > P1 `hemen` > P2 Eray mission > P3 Lucy's own) then FIFO by queue time. Dedup key
`(root_mid, arac, ne)`: siblings asking the same thing share one question, the answer fans out. A foreground
question supersedes the open mission question (`supersede(kanal)`: withdrawn and requeued; no lock is held across an
answer wait). Unanswered (the pending question expired) or Eray away -> `None` -> the engine's existing `ertele` path.
`ApprovalResult.extra` goes to the named mission (`add_note`), never to the foreground box.
"""
from __future__ import annotations

import itertools
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Callable

TIERS = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
KANALLAR = ("ses", "metin")
# Waiting threads re-check cancel/expiry this often. Engineering poll (ADR-044), not a behaviour clock.
_POLL_SEC = 0.25

_SEQ = itertools.count(1)


def tier_of(m) -> str:
    """Mission tier from its record (design §5): Lucy's own -> P3, `hemen` -> P1, other Eray missions -> P2."""
    if str((getattr(m, "yetki", None) or {}).get("kaynak") or "") == "lucy_hedefi":
        return "P3"
    return "P1" if str(getattr(m, "oncelik", "") or "") == "hemen" else "P2"


def job_name(m) -> str:
    """The job's name as Eray knows it (the goal, trimmed for a spoken question)."""
    g = " ".join(str(getattr(m, "goal", "") or "").split())
    return g if len(g) <= 60 else g[:59] + "…"


@dataclass
class _Waiter:
    mid: str
    done: threading.Event = field(default_factory=threading.Event)
    result: Any = None


@dataclass
class _Entry:
    key: tuple
    mids: list
    title: str
    arac: str
    ne: str
    neden: str
    kanal: str
    tier: int
    sira: float
    seq: int
    soru: str
    is_id: str = ""
    restored: bool = False
    waiters: list = field(default_factory=list)
    qid: str = ""

    def order(self) -> tuple:
        return (self.tier, self.sira, self.seq)

    def info(self) -> dict:
        return {"soru_id": self.qid, "mission_id": self.mids[0] if self.mids else "", "missions": list(self.mids),
                "is_id": self.is_id, "is_adi": self.title, "kanal": self.kanal, "soru": self.soru,
                "arac": self.arac, "ne": self.ne}


def _pending():
    from core.mind import pending
    return pending


def _default_present() -> bool:
    try:
        from core import presence
        return not presence.is_away()
    except (ImportError, AttributeError):
        from core.jarvis_log import swallowed
        swallowed()
        return True


def _question(title: str, name: str, istek) -> tuple[str, str, str]:
    """(ne, neden, job-named question). Text comes only from `Karar.ne`/`neden` via `mind/approval` (no raw args)."""
    from mind import approval
    ne = approval.describe(name, istek)
    neden = approval.why(name, istek)
    soru = approval.question(name, istek)
    return ne, neden, (f"«{title}» için: {soru}" if title else soru)


class ApprovalBroker:
    def __init__(self, *, present: Callable[[], bool] | None = None,
                 announce: Callable[[dict], None] | None = None,
                 add_note: Callable[[str, str], None] | None = None,
                 on_answer: Callable[[str, dict, Any], None] | None = None):
        """`present()`: Eray here (default `core.presence`); `announce(info)`: a question opened (MM5 -> VoiceGate);
        `add_note(mid, text)`: `ApprovalResult.extra` to the mission (Engine.add_note); `on_answer(mid, item, result)`:
        answer for a restored question that has no waiting thread (MM5/T9 resume the parked mission)."""
        self._present = present or _default_present
        self._announce = announce
        self._add_note = add_note
        self._on_answer = on_answer
        self._lock = threading.Lock()
        self._q: list[_Entry] = []
        self._held: dict[str, int] = {}   # kanal -> foreground supersede depth (nesting, not a quota)

    # ------------------------------------------------------------------ mission side
    def request(self, mid: str, title: str, name: str, istek, *, kanal: str = "ses", tier: str = "P2",
                cancel_event: threading.Event | None = None, root_mid: str = "", is_id: str = ""):
        """Queue the question and block until Eray answers it (ApprovalResult/bool), it goes unanswered or Eray is away
        (None -> ertele), or the mission is cancelled (None; tool_guard refuses a cancelled call anyway)."""
        if not self._present():
            return None
        ne, neden, soru = _question(title, name, istek)
        w = _Waiter(mid=str(mid))
        with self._lock:
            key = (str(root_mid or mid), str(name), ne)
            e = next((x for x in self._q if x.key == key), None)
            if e is None:
                e = _Entry(key=key, mids=[w.mid], title=str(title or ""), arac=str(name), ne=ne, neden=neden,
                           kanal=kanal if kanal in KANALLAR else "ses", tier=TIERS.get(tier, TIERS["P2"]),
                           sira=time.time(), seq=next(_SEQ), soru=soru, is_id=str(is_id or ""))
                self._q.append(e)
            else:
                if w.mid not in e.mids:
                    e.mids.append(w.mid)
                e.tier = min(e.tier, TIERS.get(tier, TIERS["P2"]))   # the more urgent sibling sets the place
            e.waiters.append(w)
        self.pump()
        while not w.done.wait(_POLL_SEC):
            if cancel_event is not None and cancel_event.is_set():
                self._withdraw(w)
                return None
            self._expire()
        return w.result

    def recover(self, missions, is_id_of: Callable[[str], str] | None = None) -> None:
        """Rebuild the restored part of the queue from each parked mission's `bekleyen_onaylar` (start/recover).
        Live waiters stay; a restored question no longer in any mission record is withdrawn."""
        found: dict[tuple, _Entry] = {}
        for m in missions or ():
            if getattr(m, "phase", "") != "onay_bekliyor" or not getattr(m, "bekleyen_onaylar", None):
                continue
            mid = str(getattr(m, "id", "") or "")
            root = str(getattr(m, "parent_id", "") or "") or mid
            title = job_name(m)
            for b in m.bekleyen_onaylar:
                if not isinstance(b, dict):
                    continue
                name = str(b.get("arac") or "")
                karar = SimpleNamespace(ne=str(b.get("ne") or ""), neden=str(b.get("neden") or ""), eylem="onay",
                                        cizgi=b.get("cizgi"))
                from core.turn.tool_guard import OnayIstegi
                ne, neden, soru = _question(title, name, OnayIstegi({}, karar))
                key = (root, name, ne)
                e = found.get(key)
                if e is None:
                    e = found[key] = _Entry(key=key, mids=[], title=title, arac=name, ne=ne, neden=neden, kanal="ses",
                                            tier=TIERS[tier_of(m)], sira=float(b.get("t") or 0.0), seq=next(_SEQ),
                                            soru=soru, is_id=(is_id_of(mid) if is_id_of else ""), restored=True)
                if mid not in e.mids:
                    e.mids.append(mid)
        gone: list[str] = []
        with self._lock:
            keep = []
            for e in self._q:
                if e.waiters or e.key in found:
                    if e.key in found:
                        e.restored = True   # record-backed: a cancelled live waiter must not drop it
                        for mid in found[e.key].mids:   # the restored copy may name more siblings now
                            if mid not in e.mids:
                                e.mids.append(mid)
                    found.pop(e.key, None)
                    keep.append(e)
                elif e.qid:
                    gone.append(e.qid)
            keep.extend(found.values())
            self._q = keep
        for qid in gone:
            _pending().resolve(qid, "geri çekildi")
        self.pump()

    # ------------------------------------------------------------------ dialog side
    def current(self, kanal: str = "ses") -> dict | None:
        """The open question on `kanal` (what VoiceGate speaks / Understanding matches), or None."""
        self._expire()
        with self._lock:
            e = next((x for x in self._q if x.kanal == kanal and x.qid), None)
            return e.info() if e else None

    def queued(self) -> list[dict]:
        """Every queued question in asking order (status/context)."""
        with self._lock:
            return [e.info() for e in sorted(self._q, key=_Entry.order)]

    def resolve(self, qid: str, result) -> bool:
        """Eray's understood answer to the open question `qid` (ApprovalResult / bool; None = no answer). Fans out to
        every waiting sibling, routes `extra` to the named missions, then opens the next question. False if `qid` is
        not the open question (closed/expired/superseded: a late answer opens nothing)."""
        with self._lock:
            e = next((x for x in self._q if x.qid and x.qid == qid), None)
            if e is None:
                return False
            self._q.remove(e)
        outcome = "cevap yok" if result is None else ("onay" if result else "yapılmadı")
        _pending().resolve(qid, outcome)
        self._deliver(e, result)
        self.pump()
        return True

    @contextmanager
    def supersede(self, kanal: str = "ses"):
        """A foreground (P0) question takes `kanal`: the open mission question is withdrawn (pending closed) and stays
        at its place in the queue; it is asked again after the foreground question ends. No lock held meanwhile."""
        withdrawn = ""
        with self._lock:
            self._held[kanal] = self._held.get(kanal, 0) + 1
            e = next((x for x in self._q if x.kanal == kanal and x.qid), None)
            if e is not None:
                withdrawn, e.qid = e.qid, ""
        if withdrawn:
            _pending().resolve(withdrawn, "öne geçildi")
        try:
            yield
        finally:
            with self._lock:
                self._held[kanal] = max(0, self._held.get(kanal, 0) - 1)
            self.pump()

    def pump(self) -> None:
        """Open the head question on every free channel (Eray present, no foreground question). Called after each
        change; MM5 also calls it when Eray comes back."""
        if not self._present():
            return
        opened = []
        with self._lock:
            for kanal in KANALLAR:
                if self._held.get(kanal) or any(x.kanal == kanal and x.qid for x in self._q):
                    continue
                cands = sorted((x for x in self._q if x.kanal == kanal), key=_Entry.order)
                if not cands:
                    continue
                e = cands[0]
                q = _pending().open("onay", e.ne, details={
                    "tool": e.arac, "neden": e.neden, "istek": e.title[:200], "lucy_sozu": e.soru[:300],
                    "mission_id": e.mids[0] if e.mids else "", "missions": list(e.mids), "is_id": e.is_id,
                    "kanal": kanal})
                e.qid = q.id
                opened.append(e.info())
        for info in opened:
            if self._announce is not None:
                try:
                    self._announce(info)
                except Exception:  # noqa: BLE001 — announcing is best effort; the question stays open in pending
                    from core.jarvis_log import swallowed
                    swallowed()

    # ------------------------------------------------------------------ internals
    def _expire(self) -> None:
        """An open question whose pending record expired is unanswered: waiters get None (ertele), a restored one
        leaves the queue (it stays in the mission record and is asked again on the next recover)."""
        p = _pending()
        dead = []
        with self._lock:
            for e in self._q:
                if e.qid:
                    q = p.get(e.qid)
                    if q is None or q.status != "acik" or time.time() >= q.expires_at:
                        dead.append(e)
            for e in dead:
                self._q.remove(e)
        for e in dead:
            p.resolve(e.qid, "cevap yok")
            for w in e.waiters:
                w.result = None
                w.done.set()
        if dead:
            self.pump()

    def _withdraw(self, w: _Waiter) -> None:
        qid = ""
        with self._lock:
            e = next((x for x in self._q if w in x.waiters), None)
            if e is None:
                return
            e.waiters.remove(w)
            if not e.waiters and not e.restored:
                self._q.remove(e)
                qid = e.qid
        if qid:
            _pending().resolve(qid, "geri çekildi")
            self.pump()

    def _deliver(self, e: _Entry, result) -> None:
        from core.jarvis_log import swallowed
        extra = tuple(getattr(result, "extra", ()) or ())
        if extra and self._add_note is not None:
            for mid in e.mids:
                for text in extra:
                    try:
                        self._add_note(mid, text)
                    except Exception:  # noqa: BLE001 — a lost note must not lose the approval answer
                        swallowed()
        for w in e.waiters:
            w.result = result
            w.done.set()
        if self._on_answer is None:
            return
        live = {w.mid for w in e.waiters}
        item = {"arac": e.arac, "ne": e.ne, "neden": e.neden}
        for mid in e.mids:   # restored siblings with no waiting thread are resumed through on_answer
            if mid in live:
                continue
            try:
                self._on_answer(mid, item, result)
            except Exception:  # noqa: BLE001 — one mission's resume failure must not drop the siblings' answer
                swallowed()

    def reset_for_tests(self) -> None:
        with self._lock:
            self._q.clear()
            self._held.clear()
