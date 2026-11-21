"""Görev (mission) ve adım veri yapısı, durum makinesi, JSON deposu (ADR-041).

Bir görevin TEK otoritesi kendi `data/missions/<id>.json` dosyasıdır (şema sürümlü; veritabanı şeması değişmez —
ADR-022 açık). `TaskRecord.progress` ve görev defteri bu nesneden türetilir, kopya durum tutmaz.

Başarı yalnız `evidence` (doğrulayıcı çıktısı) ile kanıtlanır; modelin "bitti" cümlesi hiçbir alana başarı yazmaz.
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

SCHEMA_VERSION = 1
BASE_DIR = Path(__file__).resolve().parent.parent.parent

PHASES = ("planlanıyor", "netleştirme_bekliyor", "onay_bekliyor", "yürütülüyor", "doğrulanıyor", "duraklatıldı",
          "tamamlandı", "başarısız", "vazgeçildi", "yarıda_kaldı")
TERMINAL = frozenset({"tamamlandı", "başarısız", "vazgeçildi"})
INACTIVE = TERMINAL | {"yarıda_kaldı"}   # yarıda kalan görev Eray isterse yeniden planlanabilir
_TRANSITIONS: dict[str, set[str]] = {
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
MAX_REPLANS = 2
MAX_STEP_ATTEMPTS = 2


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
    attempts: list = field(default_factory=list)     # [{t, ok, summary, statuses}]
    status: str = "bekliyor"

    @classmethod
    def from_dict(cls, d: dict) -> Step:
        return cls(idx=int(d.get("idx") or 0), title=str(d.get("title") or ""), intent=str(d.get("intent") or ""),
                   tool_hints=[str(x) for x in (d.get("tool_hints") or [])],
                   checks=[Check.from_dict(c) for c in (d.get("checks") or [])],
                   attempts=list(d.get("attempts") or []), status=str(d.get("status") or "bekliyor"))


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
    def current_step(self) -> Step | None:
        return self.steps[self.cursor] if 0 <= self.cursor < len(self.steps) else None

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

    def add_note(self, text: str) -> None:
        text = str(text or "").strip()
        if text:
            self.inbox.append({"t": time.time(), "text": text[:500], "applied": False})
            self.touch()

    def pending_notes(self) -> list[str]:
        return [n["text"] for n in self.inbox if not n.get("applied")]

    def mark_notes_applied(self) -> None:
        for n in self.inbox:
            n["applied"] = True
        self.touch()

    # ------------------------------------------------------------------ özet
    def progress_line(self) -> str:
        """Tek satırlık durum: "ne durumda?" cevabının ve TaskRecord.progress'in tek kaynağı."""
        n = len(self.steps)
        step = self.current_step
        ev = self.last_evidence()
        ev_txt = f" | son kanıt: {ev['check']} {'✓' if ev['ok'] else '✗'} {ev['detail'][:60]}" if ev else ""
        if self.phase in ("planlanıyor",):
            return "Planlıyorum: yöntemleri karşılaştırıyorum"
        if self.phase in TERMINAL or self.phase == "yarıda_kaldı":
            tail = self.failure_reason if self.phase != "tamamlandı" else self.summary
            return f"{self.phase}: {tail[:120]}".rstrip(": ")
        if self.phase == "onay_bekliyor" and self.bekleyen_onaylar:
            ne = "; ".join(str(b.get("ne") or "") for b in self.bekleyen_onaylar[-2:])
            return f"onay_bekliyor: Eray'ın onayını bekleyen {len(self.bekleyen_onaylar)} iş ({ne[:120]})"
        if step is None:
            return f"{self.phase}{ev_txt}"
        return f"{self.phase} — adım {step.idx + 1}/{n}: {step.title[:60]}{ev_txt}"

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
        if "yetki" not in d:
            # Görev 9 öncesi kayıt (köken alanı yok): görevi yalnız Eray'ın isteği açabiliyordu → `eray_istegi`
            # (istek = görevin hedefi); iz eski kirli bayrağından (`untrusted`). Ek alan; var olan veri değişmez.
            from core.turn import provenance

            data["yetki"] = provenance.eray(str(d.get("goal") or "")).as_dict()
            data["koken"] = {"seen": bool(d.get("untrusted"))}
        return cls(**data)


class MissionStore:
    """Görev başına bir JSON dosyası (atomik yazım). Kök: `JARVIS_MISSIONS_DIR` ya da `data/missions`."""

    def __init__(self, root: str | Path | None = None):
        self.root = Path(root or os.environ.get("JARVIS_MISSIONS_DIR") or (BASE_DIR / "data" / "missions"))
        self._lock = threading.RLock()

    def _path(self, mid: str) -> Path:
        return self.root / f"{mid}.json"

    def new_id(self) -> str:
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            nums = [int(p.stem[1:]) for p in self.root.glob("M*.json") if p.stem[1:].isdigit()]
            return f"M{max(nums, default=0) + 1}"

    def create(self, goal: str) -> Mission:
        with self._lock:
            m = Mission(id=self.new_id(), goal=str(goal).strip()[:500])
            m.history.append({"t": time.time(), "phase": m.phase, "reason": "görev açıldı"})
            self.save(m)
            return m

    def save(self, m: Mission) -> None:
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self._path(m.id).with_suffix(".tmp")
            tmp.write_text(json.dumps(m.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self._path(m.id))

    def load(self, mid: str) -> Mission | None:
        try:
            return Mission.from_dict(json.loads(self._path(mid).read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return None

    def all(self) -> list[Mission]:
        out = []
        for p in sorted(self.root.glob("M*.json")) if self.root.exists() else []:
            m = self.load(p.stem)
            if m is not None:
                out.append(m)
        return out

    def active(self) -> list[Mission]:
        return [m for m in self.all() if m.active]

    def restart_scan(self) -> list[Mission]:
        """Açılışta: bitmemiş görevler `yarıda_kaldı` olur. Yan etkili adımlar kendiliğinden yeniden çalıştırılmaz
        (tam devam ADR-019'da); Lucy durumu söyleyip devam etmeyi önerir."""
        changed = []
        for m in self.active():
            if m.phase == "onay_bekliyor" and m.bekleyen_onaylar:
                continue   # Görev 9 (F12): çalışmayan, Eray'ın onayını bekleyen görev KALICI bekler (yarıda kalmadı)
            m.failure_reason = m.failure_reason or "Lucy yeniden başlatıldı; görev yarıda kaldı"
            m.processes = []
            m.set_phase("yarıda_kaldı", "yeniden başlatma")
            self.save(m)
            changed.append(m)
        return changed
