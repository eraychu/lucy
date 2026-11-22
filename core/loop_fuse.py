"""Loop fuse (step 5 T2): one loop / no-progress detector for the brain turn, background tasks, task-engine steps,
missions and research. Frozen interface: `core/task_engine/contracts.py` (FUSE_API); later tasks code against it.

What it is: evidence that the work is going round in circles, never a count of how much work was done (ADR-044: no
round cap, no call cap, no clock). A call repeated with the SAME result and no progress since its last occurrence is a
loop; a state fingerprint seen again with no progress in between is a loop. Any new information (a new call/result
pair, a new state, an explicit `progress()`) resets that evidence.
- `before(tool, args)`  -> "dur" when this exact call already returned the same result twice with no progress since
                           (the call must not run), or when this fuse / an ancestor was tripped; else "devam".
- `after(tool, args, result)` -> "devam" (new info or progress since), "yontem_degistir" (same call, same result,
                           nothing changed: try another way), "dur" (seen again although the fuse said change method).
- `checkpoint(state_fp, method_fp)` -> state-level loop (step end, replan, research result set): a new state is
                           progress; a known state with no progress since: a method's first repeat -> "yontem_degistir",
                           the same method's next repeat -> "dur".
- `progress(kind, key)`, `trip(neden)`, `check()`, `state()` / `Fuse.restore(d)`.

Scope: the fuse never owns the quarantine check. Quarantined-signature repeat blocking (`_KARANTINA_IMZALARI`) stays
in `core/brain_exec._execute_tool_inner` (red line 3; tests/loop_fuse_test.py asserts it fires with the fuse off).

Parent: a child fuse (step -> mission -> ROOT, sub-agent -> root mission) mirrors its call records and progress to
the parent; the caller gets the worst verdict of the chain. A "dur" trips only the fuse the caller holds (the actor in
the loop), never its parent, so a ROOT that sees a cross-mission loop stops that mission, not every sibling. A parent
tripped directly (`trip`) stops all of its children (`check()` walks the ancestors).

Thread safety: one lock per instance (parallel tool pool); a child never holds its lock while calling its parent.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass
from typing import Any

from core.jarvis_log import swallowed as _swallowed

DEVAM, YONTEM_DEGISTIR, DUR = "devam", "yontem_degistir", "dur"
KARARLAR = (DEVAM, YONTEM_DEGISTIR, DUR)
_AGIRLIK = {DEVAM: 0, YONTEM_DEGISTIR: 1, DUR: 2}
PROGRESS_KINDS = frozenset({"kontrol", "adim", "dosya", "bilgi", "hata"})
STATE_VERSION = 1
_RESERVED_ARGS = frozenset({"_gerekce"})   # reasoning field (step 4 T8): a new reason does not make a new call
_IZ_LEN = 16           # engineering limit (ADR-044): hash length of a result trace, not a behaviour cap
_IMZA_LEN = 24         # engineering limit (ADR-044): hash length of a call signature

# Formatting only (ADR-043): volatile parts of a tool result that must not make the same outcome look new.
_MASKS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<hex>"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"), "<tarih>"),
    (re.compile(r"\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b"), "<tarih>"),
    (re.compile(r"\b\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?\b"), "<saat>"),
    (re.compile(r"(?i)\b(?:tmp|temp)[\w-]*\d[\w-]*"), "<gecici>"),
    (re.compile(r"(?i)\bpid\s*[:=]?\s*\d+"), "pid <n>"),
    (re.compile(r"\b[0-9a-fA-F]{12,}\b"), "<hex>"),
    (re.compile(r"\d{4,}"), "<n>"),
)


@dataclass(frozen=True)
class Outcome:
    ok: bool
    status: str
    iz: str


@dataclass(frozen=True)
class Verdict:
    karar: str
    neden: str = ""
    kanit: tuple = ()

    @property
    def devam(self) -> bool:
        return self.karar == DEVAM

    @property
    def dur(self) -> bool:
        return self.karar == DUR


_DEVAM = Verdict(DEVAM)


def _canon(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): _canon(x) for k, x in v.items() if str(k) not in _RESERVED_ARGS}
    if isinstance(v, (list, tuple)):
        return [_canon(x) for x in v]
    if isinstance(v, str):
        s = " ".join(v.split())
        if ("\\" in s or "/" in s) and len(s) < 1024:   # a path: case and separator do not make a new call
            s = s.replace("\\", "/").casefold()
        return s
    return v


def signature(tool: str, args: dict | None) -> str:
    """Canonical call signature: key order, whitespace, path case/separators do not matter; `_gerekce` is dropped."""
    try:
        body = json.dumps(_canon(args or {}), sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        body = str(args)
    raw = f"{str(tool or '').strip().lower()}\n{body}"
    return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:_IMZA_LEN]


def mask(text: str) -> str:
    """Result text with clock/date, long numbers, hex addresses, temp path parts and PIDs masked (formatting only)."""
    s = str(text or "")
    for rx, rep in _MASKS:
        s = rx.sub(rep, s)
    return " ".join(s.split())


def outcome(tool: str, result: Any) -> Outcome:
    """Tool result -> status (`core.tool_result.classify`) + a trace of the masked text."""
    from core import tool_result

    text = str(result if result is not None else "")
    st = tool_result.classify(text, tool).status
    iz = hashlib.sha256(f"{st}\n{mask(tool_result.unwrap(text))}".encode("utf-8", "replace")).hexdigest()[:_IZ_LEN]
    return Outcome(ok=st == "ok", status=st, iz=iz)


def message(v: Verdict) -> str:
    """Model-facing system note for a verdict (not Lucy's words); "" for `devam`."""
    if v.karar == YONTEM_DEGISTIR:
        return ("[SİGORTA] Aynı çağrı aynı sonucu verdi, arada hiçbir şey değişmedi: tekrarlama, yöntemi değiştir "
                f"(başka araç, başka argüman, önce durumu yeniden incele). {v.neden}").strip()
    if v.karar == DUR:
        return ("[SİGORTA] Döngü: aynı yol ilerleme olmadan tekrarlandı, çağrı çalıştırılmadı. Bu yolu bırak; "
                f"elindekiyle dürüstçe bitir ya da neyin takıldığını söyle. {v.neden}").strip()
    return ""


def _worst(*vs: Verdict) -> Verdict:
    best = _DEVAM
    for v in vs:
        if v is not None and _AGIRLIK.get(v.karar, 0) > _AGIRLIK[best.karar]:
            best = v
    return best


class Fuse:
    """Per-scope loop detector (see module doc). `scope` is a label ("tur", "arastirma", "gorev:M12", "alt:M12.1")."""

    def __init__(self, scope: str, *, parent: Fuse | None = None):
        self.scope = str(scope or "")
        self.parent = parent
        self._lock = threading.Lock()
        self._mark = 0                                   # progress sequence (new information events)
        self._calls: dict[str, dict[str, dict]] = {}     # imza -> iz -> {"n": repeats w/o progress, "m": mark}
        self._seen: set[str] = set()                     # progress keys "kind|key"
        self._states: dict[str, dict] = {}               # state_fp -> {"m": mark, "y": {method_fp: repeats}}
        self._tripped: Verdict | None = None

    # ------------------------------------------------------------------ status
    def check(self) -> Verdict:
        """"dur" if this fuse or any ancestor was tripped, else "devam" (cheap; call at loop safepoints)."""
        f: Fuse | None = self
        while f is not None:
            t = f._tripped
            if t is not None:
                return t if f is self else Verdict(DUR, f"üst sigorta ({f.scope}) durdu: {t.neden}".strip(), t.kanit)
            f = f.parent
        return _DEVAM

    @property
    def tripped(self) -> bool:
        return self.check().dur

    def trip(self, neden: str = "") -> Verdict:
        """Stop this fuse (and its children) from outside, e.g. the LLM gateway's RunawayLoop."""
        v = Verdict(DUR, str(neden or "durduruldu"))
        with self._lock:
            if self._tripped is None:
                self._tripped = v
            v = self._tripped
        self._publish(v)
        return v

    def _chain(self) -> list[Fuse]:
        out: list[Fuse] = []
        f: Fuse | None = self
        while f is not None and f not in out:   # a cycle would be a wiring bug; never loop on it
            out.append(f)
            f = f.parent
        return out

    # ------------------------------------------------------------------ calls
    def before(self, tool: str, args: dict | None) -> Verdict:
        st = self.check()
        if st.dur:
            return st
        imza = signature(tool, args)
        v = _worst(*(f._before_own(imza) for f in self._chain()))
        if v.dur:
            return self._trip_with(v)
        return v

    def _before_own(self, imza: str) -> Verdict:
        with self._lock:
            for iz, e in (self._calls.get(imza) or {}).items():
                if e["n"] >= 2 and e["m"] == self._mark:
                    return Verdict(DUR, f"aynı çağrı aynı sonucu {e['n']} kez verdi, ilerleme yok ({self.scope})",
                                   (imza, iz))
        return _DEVAM

    def after(self, tool: str, args: dict | None, result: Any) -> Verdict:
        imza = signature(tool, args)
        try:
            o = outcome(tool, result)
        except Exception:  # noqa: BLE001 — a fuse must never break the tool path; unknown result = new info
            _swallowed()
            return _DEVAM
        v = _worst(*[f._after_own(imza, o.iz) for f in self._chain()])   # list: every ancestor records the call
        if v.dur:
            return self._trip_with(v)
        if not v.devam:
            self._publish(v)
        return v

    def _after_own(self, imza: str, iz: str) -> Verdict:
        with self._lock:
            by_iz = self._calls.setdefault(imza, {})
            e = by_iz.get(iz)
            if e is None:
                self._mark += 1                          # a new (call, result) pair is new information
                by_iz[iz] = {"n": 1, "m": self._mark}
                return _DEVAM
            if e["m"] < self._mark:                      # something changed since its last occurrence
                e["n"], e["m"] = 1, self._mark
                return _DEVAM
            e["n"] += 1
            n = e["n"]
        if n == 2:
            return Verdict(YONTEM_DEGISTIR, f"aynı çağrı aynı sonucu verdi ({self.scope})", (imza, iz))
        return Verdict(DUR, f"yöntem değiştir dendikten sonra aynı çağrı yine aynı sonucu verdi ({self.scope})",
                       (imza, iz))

    # ------------------------------------------------------------------ progress / state
    def progress(self, kind: str, key: str) -> None:
        """Record evidence of progress (kind in PROGRESS_KINDS). Only a key not seen before counts."""
        k = str(kind or "")
        if k not in PROGRESS_KINDS:
            raise ValueError(f"bilinmeyen ilerleme türü: {kind!r}")
        for f in self._chain():
            f._progress_own(f"{k}|{key}")

    def _progress_own(self, pk: str) -> bool:
        with self._lock:
            if pk in self._seen:
                return False
            self._seen.add(pk)
            self._mark += 1
            return True

    def checkpoint(self, state_fp: str, method_fp: str = "") -> Verdict:
        st = self.check()
        if st.dur:
            return st
        sfp, mfp = str(state_fp or ""), str(method_fp or "")
        with self._lock:
            e = self._states.get(sfp)
            if e is None or e["m"] < self._mark:
                if e is None:
                    self._mark += 1                      # a new state is progress
                self._states[sfp] = {"m": self._mark, "y": {}}
                return _DEVAM
            n = e["y"].get(mfp, 0) + 1
            e["y"][mfp] = n
        if n == 1:
            v = Verdict(YONTEM_DEGISTIR, f"aynı duruma ilerleme olmadan dönüldü ({self.scope})", (sfp, mfp))
            self._publish(v)
            return v
        return self._trip_with(Verdict(DUR, f"aynı yöntem aynı duruma yine ilerlemesiz döndü ({self.scope})",
                                       (sfp, mfp)))

    def _trip_with(self, v: Verdict) -> Verdict:
        with self._lock:
            if self._tripped is None:
                self._tripped = v
        self._publish(v)
        return v

    # ------------------------------------------------------------------ persistence
    def state(self) -> dict:
        """JSON-able snapshot (mission record `fuse` field); the parent link is not stored."""
        with self._lock:
            return {"v": STATE_VERSION, "scope": self.scope, "mark": self._mark,
                    "calls": {k: {iz: dict(e) for iz, e in by.items()} for k, by in self._calls.items()},
                    "seen": sorted(self._seen),
                    "states": {k: {"m": e["m"], "y": dict(e["y"])} for k, e in self._states.items()},
                    "tripped": None if self._tripped is None else
                    {"karar": self._tripped.karar, "neden": self._tripped.neden, "kanit": list(self._tripped.kanit)}}

    @classmethod
    def restore(cls, d: dict | None, *, parent: Fuse | None = None, scope: str = "") -> Fuse:
        """Rebuild from `state()`; an empty/unknown dict gives a fresh fuse (a restart never invents a loop)."""
        d = d if isinstance(d, dict) else {}
        f = cls(scope or str(d.get("scope") or ""), parent=parent)
        if d.get("v") != STATE_VERSION:
            return f
        try:
            f._mark = int(d.get("mark") or 0)
            f._calls = {str(k): {str(iz): {"n": int(e["n"]), "m": int(e["m"])} for iz, e in by.items()}
                        for k, by in (d.get("calls") or {}).items()}
            f._seen = {str(x) for x in d.get("seen") or ()}
            f._states = {str(k): {"m": int(e["m"]), "y": {str(a): int(b) for a, b in (e.get("y") or {}).items()}}
                         for k, e in (d.get("states") or {}).items()}
            t = d.get("tripped")
            if isinstance(t, dict) and t.get("karar") == DUR:
                f._tripped = Verdict(DUR, str(t.get("neden") or ""), tuple(t.get("kanit") or ()))
        except (TypeError, ValueError, KeyError, AttributeError):
            _swallowed()
            return cls(f.scope, parent=parent)
        return f

    # ------------------------------------------------------------------ events
    def _publish(self, v: Verdict) -> None:
        try:
            from core.nervous_system import event_bus as bus

            bus.publish(bus.SIGORTA, v=1, kapsam=self.scope, karar=v.karar, neden=v.neden)
        except Exception:  # noqa: BLE001 — telemetry must never break the tool path
            _swallowed()


ROOT = Fuse("kok")   # process-wide total fuse: mission fuses use parent=ROOT (multi-mission design §6.7)
