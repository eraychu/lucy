"""Bekleyen Sorular otoritesi — Lucy'nin açık soruları TEK yerde (ADR-043).

Onay soruları, netleştirme soruları, Lucy'nin kendi önerileri ve ileride Görev Motoru'nun soruları burada tutulur.
Türler (`KINDS`): `onay` (mind/approval), `netlestirme` (core/mind/commitments), `oneri` (core/mind/will: Lucy kendi
isteğini önerdi; Eray'ın cevabı Anlama `oneri_cevabi`yla, kanıtla okunur; öneri bir izin sorusu DEĞİLDİR — kabul hiçbir
işi başlatmaz). Görev motorunun soruları (Step 5 T9/MM3) yeni tür açmaz: netleştirme (`hooks` asker) ve onay
(`approval_broker`) `details.mission_id`/`is_id` taşır; Anlama işi kimliğiyle görür. Anlama her sözü bu kayıtla
eşleştirir: "evet" neye evet, "ne için lazım?" hangi soruya soru — böylece belli olur. Kapanmış ya da süresi dolmuş
bir soru sonradan bir sözle yeniden açılmaz.
"""
from __future__ import annotations

import itertools
import threading
import time
from dataclasses import dataclass, field

_LOCK = threading.Lock()
_SEQ = itertools.count(1)
_Q: dict[str, "PendingQuestion"] = {}
DEFAULT_TTL_SEC = 180.0
KINDS = ("onay", "netlestirme", "oneri")


@dataclass
class PendingQuestion:
    id: str
    kind: str
    about: str
    details: dict = field(default_factory=dict)
    created_at: float = 0.0
    expires_at: float = 0.0
    status: str = "acik"          # acik | kapandi | zaman_asimi
    outcome: str = ""

    def brief(self) -> dict:
        # T9: `is_id` — a mission's question names its job (understanding sees which job it is about)
        return {"soru_id": self.id, "tur": self.kind, "ne_icin": self.about,
                **{k: v for k, v in self.details.items()
                   if k in ("neden", "geri_alinabilir", "istek", "lucy_sozu", "is_id")}}


def _expire(now: float) -> None:
    for q in _Q.values():
        if q.status == "acik" and now >= q.expires_at:
            q.status = "zaman_asimi"


def open(kind: str, about: str, details: dict | None = None, ttl_sec: float = DEFAULT_TTL_SEC,  # noqa: A001
         now: float | None = None) -> PendingQuestion:
    t = time.time() if now is None else float(now)
    with _LOCK:
        qid = f"Q{next(_SEQ)}"
        q = PendingQuestion(id=qid, kind=str(kind), about=str(about), details=dict(details or {}),
                            created_at=t, expires_at=t + float(ttl_sec))
        _Q[qid] = q
        if len(_Q) > 200:  # eski kapalı kayıtlar birikmesin
            for k in [k for k, v in _Q.items() if v.status != "acik"][:100]:
                _Q.pop(k, None)
    return q


def get(qid: str) -> PendingQuestion | None:
    with _LOCK:
        return _Q.get(qid)


def get_open(now: float | None = None) -> list[PendingQuestion]:
    t = time.time() if now is None else float(now)
    with _LOCK:
        _expire(t)
        return [q for q in _Q.values() if q.status == "acik"]


def resolve(qid: str, outcome: str, now: float | None = None) -> bool:
    t = time.time() if now is None else float(now)
    with _LOCK:
        _expire(t)
        q = _Q.get(qid)
        if q is None or q.status != "acik":
            return False
        q.status, q.outcome = "kapandi", str(outcome)
        return True


def reset_for_tests() -> None:
    with _LOCK:
        _Q.clear()
