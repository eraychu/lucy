"""Görev (mission) ve adım veri yapısı, durum makinesi, JSON deposu (ADR-041).

Bir görevin TEK otoritesi kendi `data/missions/<id>.json` dosyasıdır (şema sürümlü; veritabanı şeması değişmez —
ADR-022 açık). `TaskRecord.progress` ve görev defteri bu nesneden türetilir, kopya durum tutmaz.

Başarı yalnız `evidence` (doğrulayıcı çıktısı) ile kanıtlanır; modelin "bitti" cümlesi hiçbir alana başarı yazmaz.

Schema 2 (step 5 T4a, X10: ONE bump for step 5 + multi-mission): scheduling fields (`kind`, `parent_id`, `alt_isler`,
`oncelik`, `sira_t`, `depends_on`, `on_dep_fail`, phase `sırada`), loop fuse state (`fuse`), replanning memory
(`denenen_yontemler`, `arastirma`, `elestiri`, `maliyet`, `bilinen_eksikler`, `beceri_ref`), `anlatildi`, and a
per-step in-flight marker (`Step.inflight`) so a resume after restart never blindly re-runs a half-done step.
Files: live missions in `<root>/`, terminal ones in `<root>/done/` (one `os.replace`), root via `core.data_paths`.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import shutil
import threading
import time
import weakref
from dataclasses import asdict, dataclass, field
from pathlib import Path

from core import data_paths

SCHEMA_VERSION = 2
BASE_DIR = Path(__file__).resolve().parent.parent.parent
_LOCKS: weakref.WeakValueDictionary[str, threading.RLock] = weakref.WeakValueDictionary()
_LOCKS_GUARD = threading.Lock()


def _shared_lock(root: Path) -> threading.RLock:
    """One RLock per canonical root in this process (instances share it; entries vanish with their users)."""
    key = os.path.normcase(os.path.realpath(str(root)))
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _LOCKS[key] = lock
        return lock

PHASES = ("sırada", "planlanıyor", "netleştirme_bekliyor", "onay_bekliyor", "yürütülüyor", "doğrulanıyor", "duraklatıldı",
          "tamamlandı", "başarısız", "vazgeçildi", "yarıda_kaldı")
TERMINAL = frozenset({"tamamlandı", "başarısız", "vazgeçildi"})
INACTIVE = TERMINAL | {"yarıda_kaldı"}   # yarıda kalan görev Eray isterse yeniden planlanabilir
_TRANSITIONS: dict[str, set[str]] = {
    # queued (MM2): no side effect has happened yet; admission → planning, or parent failed / Eray gave up
    "sırada": {"planlanıyor", "vazgeçildi", "başarısız", "yarıda_kaldı"},
    "planlanıyor": {"netleştirme_bekliyor", "onay_bekliyor", "yürütülüyor", "başarısız", "vazgeçildi", "yarıda_kaldı"},
    "netleştirme_bekliyor": {"planlanıyor", "yürütülüyor", "vazgeçildi", "yarıda_kaldı"},
    "onay_bekliyor": {"planlanıyor", "yürütülüyor", "doğrulanıyor", "başarısız", "vazgeçildi", "yarıda_kaldı"},
    "yürütülüyor": {"doğrulanıyor", "onay_bekliyor", "netleştirme_bekliyor", "duraklatıldı", "planlanıyor",
                    "başarısız", "vazgeçildi", "yarıda_kaldı"},
    "doğrulanıyor": {"tamamlandı", "başarısız", "yürütülüyor", "planlanıyor", "onay_bekliyor", "vazgeçildi",
                     "yarıda_kaldı"},
    "duraklatıldı": {"yürütülüyor", "planlanıyor", "vazgeçildi", "yarıda_kaldı"},
    "yarıda_kaldı": {"planlanıyor", "vazgeçildi"},
}
# "onay_bekliyor" (Görev 9, F12): adımın çizgi işi Eray dönünce sorulacak (ertelendi); görev öteki adımlarla sürer.
STEP_STATES = ("bekliyor", "çalışıyor", "doğrulandı", "başarısız", "atlandı", "onay_bekliyor")
KINDS = ("gorev", "alt")                       # mission / sub-agent (MM4)
ONCELIK = ("hemen", "normal", "kendi")         # tiers P1 > P2 Eray > P3 Lucy-own (MM2 §5)
ON_DEP_FAIL = ("sor", "iptal")


class PhaseError(ValueError):
    """İzin verilmeyen durum geçişi (ör. tamamlanmış görevi yeniden yürütmek)."""


@dataclass
class Check:
    kind: str
    params: dict = field(default_factory=dict)
    desc: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> Check:
        return cls(kind=str(d.get("kind") or ""), params=dict(d.get("params") or {}), desc=str(d.get("desc") or ""))


@dataclass
class Step:
    idx: int
    title: str
    intent: str = ""
    tool_hints: list = field(default_factory=list)
    checks: list = field(default_factory=list)       # [Check]
    attempts: list = field(default_factory=list)     # [{t, ok, summary, statuses, kesildi?}]
    status: str = "bekliyor"
    # In-flight marker: {t, deneme} written to disk BEFORE a run starts, cleared only when its attempt is recorded.
    # Present after a restart = the run was cut mid-way (side effects may have happened) → `settle_interrupted`.
    inflight: dict | None = None
    # MM4 fan-out step (planner `"tur": "dagit"`): [{baslik, hedef, basari_olcutleri: [check dict], mid}] — one
    # depth-1 sub-agent per item; `mid` = the child mission once spawned. Empty = ordinary step.
    alt_isler: list = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict) -> Step:
        inflight = d.get("inflight")
        return cls(idx=int(d.get("idx") or 0), title=str(d.get("title") or ""), intent=str(d.get("intent") or ""),
                   tool_hints=[str(x) for x in (d.get("tool_hints") or [])],
                   checks=[Check.from_dict(c) for c in (d.get("checks") or [])],
                   attempts=list(d.get("attempts") or []), status=str(d.get("status") or "bekliyor"),
                   inflight=dict(inflight) if isinstance(inflight, dict) else None,
                   alt_isler=[dict(x) for x in (d.get("alt_isler") or []) if isinstance(x, dict)])


@dataclass
class Mission:
    id: str
    goal: str
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    phase: str = "planlanıyor"
    understanding: str = ""
    assumptions: list = field(default_factory=list)
    open_questions: list = field(default_factory=list)
    method: dict = field(default_factory=dict)        # {chosen, why, alternatives:[{name, pro, con}]}
    success_criteria: list = field(default_factory=list)   # [Check]
    steps: list = field(default_factory=list)              # [Step]
    cursor: int = 0
    replans: int = 0
    workspace: str = ""
    processes: list = field(default_factory=list)          # [pid] — iptalde öldürülür
    grants: dict = field(default_factory=dict)             # "sınıf|hedef" -> True/False (görev içi onay/ret belleği)
    inbox: list = field(default_factory=list)              # [{t, text, applied}]
    evidence: list = field(default_factory=list)           # [{t, check, ok, detail}] — YALNIZ doğrulayıcı çıktısı
    history: list = field(default_factory=list)            # [{t, phase, reason}]
    untrusted: bool = False                                # eski yol: görevde dış içerik okundu → çalıştırma R2
    # Adım 4 Görev 9 (`kirmizi_cizgi.v1`): görevin köken kaydı — `red_line` kararının yetkisi ve izi bunlardan.
    # `yetki`: `provenance.Yetki.as_dict()` (başlatan turdan, BAŞLATMA anında) ya da None (kökensiz). `koken`: görev
    # kutusunun devir kaydı (`provenance.handoff`: kirlilik, kaynaklar, parmak izleri, taşıma örtüsü; ham içerik YOK).
    # `bekleyen_onaylar`: Eray dönünce sorulacak çizgi işleri [{t, adim, arac, ne, neden, cizgi}] (ham argüman YOK).
    yetki: dict | None = None
    koken: dict = field(default_factory=dict)
    bekleyen_onaylar: list = field(default_factory=list)
    task_id: str = ""
    summary: str = ""
    failure_reason: str = ""
    # --- schema 2: scheduling (MM2/MM4; order is derived from these, the scheduler persists nothing of its own)
    kind: str = "gorev"                                    # KINDS
    parent_id: str = ""                                    # root mission of a sub-agent
    alt_isler: list = field(default_factory=list)          # [mid] sub-agents
    oncelik: str = "normal"                                # ONCELIK
    sira_t: float = field(default_factory=time.time)       # queue time (FIFO inside a tier)
    depends_on: list = field(default_factory=list)         # [mid] DAG parents
    on_dep_fail: str = "sor"                               # ON_DEP_FAIL
    anlatildi: bool = False                                # result already told to Eray
    # --- schema 2: loop fuse + replanning memory (T4b)
    fuse: dict = field(default_factory=dict)               # `loop_fuse.Fuse.state()`
    denenen_yontemler: list = field(default_factory=list)  # [{ad, iz, neden, t}] tried methods
    arastirma: dict = field(default_factory=dict)
    elestiri: list = field(default_factory=list)           # mission_critic verdicts
    maliyet: dict = field(default_factory=dict)            # token/cost ledger (visibility, not a cap)
    bilinen_eksikler: list = field(default_factory=list)
    beceri_ref: str = ""
    # Lucy's backlog review of this mission (hooks.review_backlog): durable record of what she decided, what she told
    # Eray and asked him, and his answer — [{t, tur: karar|soylendi|soru|cevap, imza, ...}]. `imza` = the state the
    # entry was about, so a restart never re-raises the same thing. Additive field (missing = []).
    geri_bakis: list = field(default_factory=list)
    # 6i: the planner's own statement of the task's difficulty ("routine" | "hard" | "" = not stated). It picks the
    # model of the end critic (and whether the plan was redone on the deep model); no role -> Opus table.
    zorluk: str = ""
    # 12-16 long jobs: an open model outage this mission waits on ({tur, neden, t}; empty = none). Additive field.
    model_bekleme: dict = field(default_factory=dict)
    # 12-20 spine v2: persisted visual-motor play context (working_memory, spatial, verified steps). Additive field.
    oyun_hafiza: dict = field(default_factory=dict)
    schema_version: int = SCHEMA_VERSION

    # ------------------------------------------------------------------ durum
    def set_phase(self, new: str, reason: str = "") -> None:
        if new not in PHASES:
            raise PhaseError(f"bilinmeyen aşama: {new}")
        if new == self.phase:
            return
        if new not in _TRANSITIONS.get(self.phase, set()):
            raise PhaseError(f"{self.phase} → {new} geçişine izin yok")
        self.phase = new
        self.history.append({"t": time.time(), "phase": new, "reason": str(reason)[:200]})
        self.touch()

    def touch(self) -> None:
        self.updated = time.time()

    @property
    def active(self) -> bool:
        return self.phase not in INACTIVE

    @property
    def sigorta(self) -> str | None:
        """"dur" when the mission's loop fuse was tripped (persisted `fuse` state), else None (derived, no copy)."""
        t = (self.fuse or {}).get("tripped") if isinstance(self.fuse, dict) else None
        return "dur" if isinstance(t, dict) and t.get("karar") == "dur" else None

    @property
    def current_step(self) -> Step | None:
        return self.steps[self.cursor] if 0 <= self.cursor < len(self.steps) else None

    # ------------------------------------------------------------------ in-flight step marker
    def begin_step(self, step: Step) -> None:
        """Mark a run of `step` as started. The caller saves BEFORE the run so a crash leaves the marker on disk."""
        step.status = "çalışıyor"
        step.inflight = {"t": time.time(), "deneme": len(step.attempts) + 1}
        self.touch()

    def record_attempt(self, step: Step, attempt: dict) -> None:
        """Record the finished run's outcome; the only normal way the in-flight marker is cleared."""
        step.attempts.append({"t": time.time(), **attempt})
        step.inflight = None
        self.touch()

    def interrupted_steps(self) -> list[Step]:
        return [s for s in self.steps if s.inflight is not None]

    def settle_interrupted(self, step: Step, verified: bool) -> None:
        """Resume after restart (Q2): the caller first runs the step's verifier. Passed → the step counts as done
        and is NOT re-run. Not passed → the cut run is recorded (`kesildi`) and the step waits; a re-run is a new,
        deliberate attempt that passes `red_line` again (and the worker sees that a partial run happened)."""
        mark = step.inflight or {}
        step.inflight = None
        step.attempts.append({"t": time.time(), "ok": bool(verified), "kesildi": True, "deneme": mark.get("deneme"),
                              "summary": "yeniden başlatmada yarım kalan çalışma"
                                         + (" doğrulandı" if verified else " doğrulanamadı")})
        if verified:
            step.status = "doğrulandı"
            if self.cursor == step.idx:
                self.cursor += 1
        else:
            step.status = "bekliyor"
        self.touch()

    # ------------------------------------------------------------------ kanıt / onay / not
    def add_evidence(self, check: Check | dict | str, ok: bool | None, detail: str = "") -> None:
        name = check.kind if isinstance(check, Check) else (check.get("kind") if isinstance(check, dict) else str(check))
        self.evidence.append({"t": time.time(), "check": str(name), "ok": ok, "detail": str(detail)[:300]})
        del self.evidence[:-60]
        self.touch()

    def last_evidence(self) -> dict | None:
        return self.evidence[-1] if self.evidence else None

    @staticmethod
    def grant_key(kind: str, target: str = "") -> str:
        return f"{kind}|{target}"

    def granted(self, kind: str, target: str = "") -> bool | None:
        """Görev içinde daha önce verilmiş karar: True (onay), False (ret — yeniden sorulmaz), None (sorulmadı)."""
        for key in (self.grant_key(kind, target), self.grant_key(kind, "*")):
            if key in self.grants:
                return bool(self.grants[key])
        return None

    def remember_grant(self, kind: str, target: str, ok: bool) -> None:
        self.grants[self.grant_key(kind, target)] = bool(ok)
        self.touch()

    def add_note(self, text: str, *, user_channel: str = "") -> None:
        text = str(text or "").strip()
        if text:
            note = {"t": time.time(), "text": text, "applied": False}
            if user_channel:
                note["user_channel"] = user_channel
            self.inbox.append(note)
            self.touch()

    def pending_notes(self) -> list[str]:
        return [n["text"] for n in self.inbox if not n.get("applied")]

    def mark_notes_applied(self, records: list[dict] | None = None) -> None:
        for n in (self.inbox if records is None else records):
            n["applied"] = True
        self.touch()

    # ------------------------------------------------------------------ özet
    def progress_line(self) -> str:
        """Tek satırlık durum: "ne durumda?" cevabının ve TaskRecord.progress'in tek kaynağı."""
        n = len(self.steps)
        step = self.current_step
        ev = self.last_evidence()
        ev_txt = f" | son kanıt: {ev['check']} {'✓' if ev['ok'] else '✗'} {ev['detail'][:60]}" if ev else ""
        if self.phase == "sırada":
            after = f" (önce: {', '.join(self.depends_on)})" if self.depends_on else ""
            return f"sırada: sıramı bekliyorum{after}"
        if self.phase in ("planlanıyor",):
            return "Planlıyorum: yöntemleri karşılaştırıyorum"
        if self.phase in TERMINAL or self.phase == "yarıda_kaldı":
            tail = self.failure_reason if self.phase != "tamamlandı" else self.summary
            return f"{self.phase}: {tail[:120]}".rstrip(": ")
        if self.phase == "onay_bekliyor" and self.bekleyen_onaylar:
            ne = "; ".join(str(b.get("ne") or "") for b in self.bekleyen_onaylar[-2:])
            return f"onay_bekliyor: Eray'ın onayını bekleyen {len(self.bekleyen_onaylar)} iş ({ne[:120]})"
        bekle = f" | model bekleniyor: {self.model_bekleme.get('neden', '')[:80]}" if self.model_bekleme else ""
        if step is None:
            return f"{self.phase}{bekle}{ev_txt}"
        return f"{self.phase} — adım {step.idx + 1}/{n}: {step.title[:60]}{bekle}{ev_txt}"

    # ------------------------------------------------------------------ JSON
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Mission:
        if int(d.get("schema_version") or 0) > SCHEMA_VERSION:
            raise ValueError(f"görev şeması daha yeni: {d.get('schema_version')}")
        known = {f for f in cls.__dataclass_fields__}
        data = {k: v for k, v in d.items() if k in known}
        data["success_criteria"] = [Check.from_dict(c) for c in (d.get("success_criteria") or [])]
        data["steps"] = [Step.from_dict(s) for s in (d.get("steps") or [])]
        data["schema_version"] = SCHEMA_VERSION
        # schema 1 → 2: missing fields take dataclass defaults; queue time = creation; enums fall back to defaults
        if "sira_t" not in d:
            data["sira_t"] = float(d.get("created") or time.time())
        for name, allowed in (("kind", KINDS), ("oncelik", ONCELIK), ("on_dep_fail", ON_DEP_FAIL)):
            if name in data and data[name] not in allowed:
                del data[name]
        if "yetki" not in d:
            # Görev 9 öncesi kayıt (köken alanı yok): görevi yalnız Eray'ın isteği açabiliyordu → `eray_istegi`
            # (istek = görevin hedefi); iz eski kirli bayrağından (`untrusted`). Ek alan; var olan veri değişmez.
            from core.turn import provenance

            data["yetki"] = provenance.eray(str(d.get("goal") or "")).as_dict()
            data["koken"] = {"seen": bool(d.get("untrusted"))}
        return cls(**data)


# Pinned before dispatch. No tool argument or window title can select the owner.
live_owner: contextvars.ContextVar[LiveOwner | None] = contextvars.ContextVar("live_mission_owner", default=None)


@dataclass(frozen=True)
class LiveOwner:
    ctx: object
    mid: str
    task_id: str
    revision: float

    def current(self):
        m = self.ctx.mission
        return (m.active and m.id == self.mid and m.task_id == self.task_id
                and m.updated == self.revision and not m.pending_notes()
                and not self.ctx.cancel_event.is_set() and not self.ctx.pause_event.is_set())


class MissionStore:
    """One JSON file per mission (atomic, fsync). Root: explicit, else `data_paths.data_dir("JARVIS_MISSIONS_DIR",
    "missions")` (tests never touch real `data/`). Terminal missions live in `<root>/done/`, so `active()` and the
    restart scan parse only live files. A v1 file is copied to `<id>.v1.bak` before its first v2 write; a corrupt
    file is moved aside to `<id>.corrupt.bak` (kept, never re-parsed)."""

    def __init__(self, root: str | Path | None = None):
        self.root = Path(root) if root else data_paths.data_dir("JARVIS_MISSIONS_DIR", "missions")
        self.done_dir = self.root / "done"
        self._lock = _shared_lock(self.root)
        self._v1: dict[str, Path] = {}   # id -> v1 source file (live or done/) whose backup is not yet written

    def _path(self, mid: str) -> Path:
        return self.root / f"{mid}.json"

    def _done_path(self, mid: str) -> Path:
        return self.done_dir / f"{mid}.json"

    def new_id(self) -> str:
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            # .v1.bak / .corrupt.bak keep their id reserved (a new mission never reuses a set-aside file's id)
            names = [p.name.split(".", 1)[0] for d in (self.root, self.done_dir) if d.exists() for p in d.glob("M*")]
            nums = [int(n[1:]) for n in names if n[1:].isdigit()]
            return f"M{max(nums, default=0) + 1}"

    def create(self, goal: str, **fields) -> Mission:
        """`fields`: schema-2 scheduling fields (`oncelik`, `depends_on`, `kind`, `parent_id`, `on_dep_fail`)."""
        with self._lock:
            m = Mission(id=self.new_id(), goal=str(goal).strip(), **fields)
            m.history.append({"t": time.time(), "phase": m.phase, "reason": "görev açıldı"})
            self.save(m)
            return m

    def save(self, m: Mission) -> None:
        with self._lock:
            live = self._path(m.id)
            src = self._v1.pop(m.id, None)
            if src is not None:
                bak = src.with_suffix(".v1.bak")
                if src.exists() and not bak.exists():
                    shutil.copy2(src, bak)   # verified backup before the migration write (also for a done/ file)
            data_paths.atomic_write_json(live, m.to_dict(), indent=1)
            if m.phase in TERMINAL:
                self._retire(m.id)

    def record_field_readback(self, mid: str, task_id: str, revision: float, *, owner=None) -> bool:
        """Attach one independent observation to the same active version, never complete the mission."""
        if not task_id or not mid.startswith("M") or not mid[1:].isdigit():
            return False
        with self._lock:
            target = self.load(mid)
            if (not target or not target.active or target.id != mid or target.task_id != task_id
                    or target.updated != revision or target.pending_notes()):
                return False
            if owner is not None:
                if not owner.current() or (mid, task_id, revision) != (owner.mid, owner.task_id, owner.revision):
                    return False
                # The engine will save this same instance again at step exit.
                target = owner.ctx.mission
            target.add_evidence("live_control", ok=True, detail="Hedef durumu geri okundu.")
            self.save(target)
            return True

    def _retire(self, mid: str) -> None:
        """Move a terminal mission's file to done/ with one os.replace. On failure (file briefly locked on Windows)
        it stays live; the next `active()` scan retries."""
        self.done_dir.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            os.replace(self._path(mid), self._done_path(mid))

    def _read(self, path: Path) -> Mission | None:
        try:
            raw = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raw = ""   # undecodable bytes: treated as corrupt below (moved aside, kept)
        except OSError:
            return None
        try:
            d = json.loads(raw)
            if not isinstance(d, dict):
                raise ValueError("not an object")
        except ValueError:
            with contextlib.suppress(OSError):
                os.replace(path, path.with_name(f"{path.stem}.corrupt.bak"))
            return None
        try:
            m = Mission.from_dict(d)
        except (ValueError, TypeError, AttributeError):
            return None   # e.g. newer schema: left untouched for the newer code
        if int(d.get("schema_version") or 0) < SCHEMA_VERSION:
            self._v1.setdefault(m.id, path)
        return m

    def load(self, mid: str) -> Mission | None:
        with self._lock:
            # Another store may retire the live file while this reader opens it.
            return self._read(self._path(mid)) or self._read(self._done_path(mid))

    def _live_missions(self) -> list[Mission]:
        out = []
        for p in sorted(self.root.glob("M*.json")) if self.root.exists() else []:
            m = self._read(p)
            if m is None:
                continue
            if m.phase in TERMINAL:   # left behind by a crash between write and move
                self._retire(m.id)
            out.append(m)
        return out

    def all(self) -> list[Mission]:
        """Every mission incl. done/ (history; parses all files — not for hot paths)."""
        with self._lock:
            out = self._live_missions()
            seen = {m.id for m in out}
            for p in sorted(self.done_dir.glob("M*.json")) if self.done_dir.exists() else []:
                if p.stem not in seen:
                    m = self._read(p)
                    if m is not None:
                        out.append(m)
            return out

    def active(self) -> list[Mission]:
        with self._lock:
            return [m for m in self._live_missions() if m.active]

    def live(self) -> list[Mission]:
        """Every mission not in done/ (active ones and the cut `yarıda_kaldı` ones)."""
        with self._lock:
            return self._live_missions()

    def restart_scan(self) -> list[Mission]:
        """Açılışta: bitmemiş görevler `yarıda_kaldı` olur. Yan etkili adımlar kendiliğinden yeniden çalıştırılmaz
        (tam devam ADR-019'da); Lucy durumu söyleyip devam etmeyi önerir. Steps' in-flight markers are kept so the
        resume (MM2 `recover`) verifies a cut step before anything re-runs it. `sırada` stays queued (no side effect
        happened yet; MM2 re-admits it)."""
        changed = []
        for m in self.active():
            if m.phase == "onay_bekliyor" and m.bekleyen_onaylar:
                continue   # Görev 9 (F12): çalışmayan, Eray'ın onayını bekleyen görev KALICI bekler (yarıda kalmadı)
            if m.phase == "sırada":
                continue
            m.failure_reason = m.failure_reason or "Lucy yeniden başlatıldı; görev yarıda kaldı"
            m.processes = []
            m.set_phase("yarıda_kaldı", "yeniden başlatma")
            self.save(m)
            changed.append(m)
        return changed
