"""ActivityMachine — Lucy'nin "şu an ne yapıyorum / neden" kaydının saf otoritesi.

Saf Python; Qt/ağ/disk yok (kalıcılık ve olay yayını `core/activity/__init__.py` kapısında).

İlke: KAYIT ≠ GERÇEKLİK. Bir etkinlik yalnız kaynağından gelen bir KANITLA başlar. Kanıt
`evidence_ttl` süresince tazelenmezse kaynağına yeniden sorulur (probe); doğrulanamazsa etkinlik
"kanıt kayboldu" sonucuyla biter. Lucy bir etkinliğin sürdüğünü varsaymaz.

Eşzamanlılık: aynı anda birden çok etkinlik kayıtlı olabilir.
  * focus katmanı: en yüksek öncelikli (eşitlikte user > self > system, sonra en yeni) ODAKTIR;
    diğer focus etkinlikleri DURAKLATILMIŞTIR ve odak bitince kendiliğinden devam eder.
  * background katmanı: odağı etkilemeden eşzamanlı yürür.
Durumlar (focus/paused/background) türetilir; elle duraklatma defteri tutulmaz → kopya durum yok.

Olay sözleşmesi (v1) — her değişiklik için bir sözlük; kapı bunu `activity.changed` olarak yayınlar:
    {"v": 1, "change": "started|ended|paused|resumed", "activity": {...}, "focus": {...}|None,
     "prev_focus": "<kind>"|None, "outcome": "<bitiş nedeni>", "ts": <wall time>}
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from core.activity.registry import get_kind

ORIGINS = {"system": 0, "self": 1, "user": 2}
EVENT_VERSION = 1
HISTORY_MAX = 50
_PROBE_ERRORS = (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError, ImportError)


@dataclass(frozen=True)
class Evidence:
    source: str          # kanıtın kaynağı (ör. "tools.video", "user.activity", "core.tasks")
    detail: str = ""     # insan okunur ayrıntı
    at: float = 0.0      # son doğrulama zamanı (makine saati)


@dataclass(frozen=True)
class Decision:
    accepted: bool
    key: str
    reason: str


@dataclass
class Activity:
    id: str
    key: str
    kind: str
    origin: str
    label: str
    goal: str
    why: str
    priority: int
    layer: str
    started_at: float                       # duvar saati
    evidence: Evidence
    resources: dict[str, Any] = field(default_factory=dict)
    probe: Callable[[], bool] | None = field(default=None, repr=False, compare=False)

    def to_dict(self, state: str, now: float) -> dict[str, Any]:
        return {
            "id": self.id, "key": self.key, "kind": self.kind, "label": self.label,
            "origin": self.origin, "goal": self.goal, "why": self.why,
            "priority": self.priority, "layer": self.layer, "state": state,
            "started_at": self.started_at,
            "evidence": {"source": self.evidence.source, "detail": self.evidence.detail,
                         "age_sec": round(max(0.0, now - self.evidence.at), 1)},
            "resources": dict(self.resources),
        }


@dataclass
class ActivityMachine:
    clock: Callable[[], float] = field(default=time.monotonic, repr=False)
    wall: Callable[[], float] = field(default=time.time, repr=False)
    items: dict[str, Activity] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)
    seq: int = 0
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    # ---- değişiklikler (olay listesi döner; yayın kapının işi) ----
    def start(self, kind: str, *, evidence_source: str, evidence_detail: str = "",
              key: str = "", origin: str = "system", goal: str = "", why: str = "",
              label: str = "", resources: dict[str, Any] | None = None,
              probe: Callable[[], bool] | None = None,
              priority: int | None = None) -> tuple[Decision, list[dict[str, Any]]]:
        """Kanıtla bir etkinlik başlat. Aynı `key` zaten kayıtlıysa yalnız kanıtı tazelenir (olay yok)."""
        kind = str(kind or "").strip().lower()
        key = str(key or kind)
        spec = get_kind(kind)
        if spec is None:
            return Decision(False, key, f"bilinmeyen etkinlik türü {kind!r}"), []
        if kind == "resting":
            return Decision(False, key, "dinlenme bir etkinlik değil, varsayılan durumdur"), []
        if not str(evidence_source or "").strip():
            return Decision(False, key, "kanıtsız etkinlik başlatılamaz"), []
        if origin not in ORIGINS:
            return Decision(False, key, f"geçersiz köken {origin!r}"), []
        with self._lock:
            now = self.clock()
            existing = self.items.get(key)
            if existing is not None:
                existing.evidence = Evidence(str(evidence_source), str(evidence_detail or existing.evidence.detail), now)
                if probe is not None:
                    existing.probe = probe
                return Decision(True, key, "zaten sürüyor; kanıt tazelendi"), []
            before = self._states()
            self.seq += 1
            self.items[key] = Activity(
                id=f"{kind}-{self.seq}", key=key, kind=kind, origin=origin,
                label=str(label or spec.label), goal=str(goal or "")[:200], why=str(why or "")[:200],
                priority=int(spec.priority if priority is None else priority), layer=spec.layer,
                started_at=self.wall(), evidence=Evidence(str(evidence_source), str(evidence_detail or ""), now),
                resources=dict(resources or {}), probe=probe)
            return Decision(True, key, "başladı"), self._diff(before, started={key})

    def touch(self, key: str, detail: str | None = None) -> bool:
        """Kayıtlı etkinliğin kanıtını tazele (kaynak hâlâ doğruluyor). Yoksa False."""
        with self._lock:
            a = self.items.get(str(key))
            if a is None:
                return False
            a.evidence = Evidence(a.evidence.source, a.evidence.detail if detail is None else str(detail), self.clock())
            return True

    def end(self, key: str, outcome: str = "bitti") -> list[dict[str, Any]]:
        with self._lock:
            if str(key) not in self.items:
                return []
            before = self._states()
            ended = self.items.pop(str(key))
            return self._diff(before, ended={ended.key: (ended, str(outcome or "bitti"))})

    def verify(self) -> list[dict[str, Any]]:
        """Bayat kanıtları kaynağına sor; doğrulanamayanları bitir."""
        with self._lock:
            now = self.clock()
            stale = [a for a in self.items.values()
                     if now - a.evidence.at > self._ttl(a)]
        lost: dict[str, str] = {}
        for a in stale:   # probe kilit DIŞINDA çağrılır (kaynak kendi kilidini alabilir)
            ok, why = False, "kanıt süresi doldu"
            if a.probe is not None:
                try:
                    ok = bool(a.probe())
                    why = "kanıt kayboldu"
                except _PROBE_ERRORS as exc:
                    ok, why = False, f"kanıt doğrulanamadı: {type(exc).__name__}"
            if ok:
                self.touch(a.key)
            else:
                lost[a.key] = why
        events: list[dict[str, Any]] = []
        for key, why in lost.items():
            events.extend(self.end(key, why))
        return events

    # ---- okuma ----
    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            now = self.clock()
            states = self._states()
            items = [self.items[k].to_dict(s, now) for k, s in states.items()]
            focus = next((x for x in items if x["state"] == "focus"), None)
            return {"focus": focus,
                    "paused": [x for x in items if x["state"] == "paused"],
                    "background": [x for x in items if x["state"] == "background"],
                    "count": len(items)}

    def recent(self, n: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            return list(self.history[-max(1, int(n)):])

    def reset(self) -> None:
        with self._lock:
            self.items.clear()

    # ---- iç ----
    def _ttl(self, a: Activity) -> float:
        spec = get_kind(a.kind)
        return float(spec.evidence_ttl) if spec is not None else 15.0

    def _focus_order(self) -> list[Activity]:
        fs = [a for a in self.items.values() if a.layer == "focus"]
        return sorted(fs, key=lambda a: (a.priority, ORIGINS.get(a.origin, 0), a.started_at), reverse=True)

    def _states(self) -> dict[str, str]:
        order = self._focus_order()
        out = {a.key: ("focus" if i == 0 else "paused") for i, a in enumerate(order)}
        out.update({a.key: "background" for a in self.items.values() if a.layer != "focus"})
        return out

    def _diff(self, before: dict[str, str], *, started: set[str] | None = None,
              ended: dict[str, tuple[Activity, str]] | None = None) -> list[dict[str, Any]]:
        now, ts = self.clock(), self.wall()
        after = self._states()
        prev_focus_key = next((k for k, s in before.items() if s == "focus"), None)
        prev_focus_kind = None
        if prev_focus_key is not None:
            pf = self.items.get(prev_focus_key) or (ended or {}).get(prev_focus_key, (None, ""))[0]
            prev_focus_kind = pf.kind if pf is not None else None
        focus_key = next((k for k, s in after.items() if s == "focus"), None)
        focus = self.items[focus_key].to_dict("focus", now) if focus_key else None

        def ev(change: str, act: dict[str, Any], outcome: str = "") -> dict[str, Any]:
            return {"v": EVENT_VERSION, "change": change, "activity": act, "focus": focus,
                    "prev_focus": prev_focus_kind, "outcome": outcome, "ts": ts}

        events: list[dict[str, Any]] = []
        for key, (act, outcome) in (ended or {}).items():
            events.append(ev("ended", act.to_dict("ended", now), outcome))
        for key in started or set():
            events.append(ev("started", self.items[key].to_dict(after[key], now)))
        for key, st in after.items():
            if key in (started or set()) or key not in before:
                continue
            if before[key] == "focus" and st == "paused":
                events.append(ev("paused", self.items[key].to_dict(st, now)))
            elif before[key] == "paused" and st == "focus":
                events.append(ev("resumed", self.items[key].to_dict(st, now)))
        for e in events:
            a = e["activity"]
            self.history.append({"ts": ts, "change": e["change"], "kind": a["kind"], "key": a["key"],
                                 "origin": a["origin"], "goal": a["goal"], "outcome": e["outcome"],
                                 "evidence": a["evidence"]["source"]})
        if len(self.history) > HISTORY_MAX:
            del self.history[:-HISTORY_MAX]
        return events
