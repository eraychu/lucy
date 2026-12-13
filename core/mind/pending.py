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

import hashlib
import hmac
import itertools
import secrets
import threading
import time
from dataclasses import dataclass, field

_LOCK = threading.Lock()
_COND = threading.Condition(_LOCK)   # wakes the waiter of a phone answer (`wait_remote`)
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
    # Slice 6j: a question asked on Eray's phone (red line while he is away but reachable there). The binding of ONE ask
    # lives here, next to the question (one authority, no second table): `digest` ties an answer to this question id +
    # its content + this ask round and is erased when an answer is taken in (single use) or the question closes.
    kanal: str = "pc"             # pc | telefon
    digest: str = ""
    cevap: str = ""

    def brief(self) -> dict:
        # T9: `is_id` — a mission's question names its job (understanding sees which job it is about)
        return {"soru_id": self.id, "tur": self.kind, "ne_icin": self.about,
                **{k: v for k, v in self.details.items()
                   if k in ("neden", "geri_alinabilir", "istek", "lucy_sozu", "is_id")}}


def _expire(now: float) -> list:
    """Lazy expiry (caller holds the lock). Returns the phone questions that just ran out: their ask is erased here and
    the caller tells the pages (`_flush`) once it has left the lock."""
    gone = []
    for q in _Q.values():
        if q.status == "acik" and now >= q.expires_at:
            q.status = "zaman_asimi"
            if q.kanal == "telefon":
                q.digest, q.cevap = "", ""
                q.outcome = q.outcome or "zaman_asimi"
                gone.append(q)
    return gone


def _flush(gone: list) -> None:
    for q in gone:
        _notify("kapandi", q)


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
        gone = _expire(t)
        out = [q for q in _Q.values() if q.status == "acik"]
    _flush(gone)
    return out


def resolve(qid: str, outcome: str, now: float | None = None) -> bool:
    t = time.time() if now is None else float(now)
    with _LOCK:
        gone = _expire(t)
        q = _Q.get(qid)
        if q is None or q.status != "acik":
            ok = False
        else:
            ok = True
            q.status, q.outcome = "kapandi", str(outcome)
            if q.kanal == "telefon":
                gone.append(q)
            q.digest, q.cevap = "", ""   # a closed question accepts nothing more
            _COND.notify_all()
    _flush(gone)
    return ok


# ---------------------------------------------------------------- Slice 6j: asking on the phone
# Every page (phone and PC) shows the open phone question from THIS record and drops it when it closes, whoever answered
# (the pages are told through `on_change`; the server registers its broadcast). The answer comes back through
# `submit_remote` only: bound to the one question (id + content digest), single use, dead with the question. Nothing in
# here reads words; the meaning of the answer is the understanding layer's (`mind/approval.converse`).
_LISTENERS: list = []
MAX_REMOTE_TEXT = 600   # engineering: a typed answer, not a document


def on_change(fn) -> None:
    """`fn(event, question)` with event "acildi" (a phone ask is armed / re-armed) or "kapandi" (it closed). Called outside
    the lock; a failing listener never changes a decision."""
    if fn not in _LISTENERS:
        _LISTENERS.append(fn)


def _notify(event: str, q: "PendingQuestion") -> None:
    for fn in list(_LISTENERS):
        try:
            fn(event, q)
        except Exception:  # noqa: BLE001 — a page that cannot be told must not change what Lucy may do
            from core.jarvis_log import swallowed
            swallowed()


def remote_view(q: "PendingQuestion", with_digest: bool = True) -> dict:
    """What a page shows of an open phone question: the SAME text the PC hears (`soru_tam`, never shortened), the real
    reason, the digest to answer with and when it dies. No tool arguments, no evidence. `with_digest=False` (6l): the
    question without the key to answer it — the digest goes only to an authenticated phone session."""
    d = q.details
    out = {"id": q.id, "soru": str(d.get("soru_tam") or d.get("lucy_sozu") or q.about),
           "ne": q.about, "neden": str(d.get("neden") or ""), "bitis": q.expires_at, "kanal": q.kanal}
    if with_digest:
        out["digest"] = q.digest
    return out


def open_count(now: float | None = None) -> int:
    """How many phone asks are open — all a caller without a phone session may learn (6l)."""
    return len(remote_open(now, with_digest=False))


def remote_open(now: float | None = None, with_digest: bool = True) -> list[dict]:
    t = time.time() if now is None else float(now)
    with _LOCK:
        gone = _expire(t)
        out = [remote_view(q, with_digest) for q in _Q.values()
               if q.status == "acik" and q.kanal == "telefon" and q.digest]
    _flush(gone)
    return out


def arm_remote(qid: str, content: str, ttl_sec: float = DEFAULT_TTL_SEC, now: float | None = None) -> str:
    """Open (or re-open after Lucy asked again) the phone ask of an open question: a fresh digest over id + content +
    a random nonce, the question lives `ttl_sec` more from now, any earlier unread answer is dropped. Returns the digest
    ("" when the question is not open). Each ask round has its own digest, so an answer to an earlier round can never
    be replayed into a later one."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        gone = _expire(t)
        q = _Q.get(qid)
        if q is None or q.status != "acik":
            digest = ""
        else:
            q.kanal = "telefon"
            q.cevap = ""
            q.expires_at = t + float(ttl_sec)
            q.digest = digest = hashlib.sha256(
                f"{q.id}|{content}|{secrets.token_hex(8)}|{t!r}".encode("utf-8")).hexdigest()[:32]
    _flush(gone)
    if digest and q is not None:   # (a digest exists only when `q` was found; the guard is for the type checker)
        _notify("acildi", q)
    return digest


def submit_remote(qid: str, digest: str, text: str, now: float | None = None) -> tuple[bool, str]:
    """An answer arrives for the phone ask. Accepted ONLY when the question is still open, was asked on the phone, the
    digest is the current ask's and nothing was taken in yet; the digest is spent at once (a replay, a late duplicate or
    an answer for another question / another ask round is refused). (ok, reason) — the reason is for the caller's log
    and the page's hint, never a decision input."""
    t = time.time() if now is None else float(now)
    said = " ".join(str(text or "").replace("\x00", " ").split())[:MAX_REMOTE_TEXT]
    with _LOCK:
        gone = _expire(t)
        q = _Q.get(str(qid or ""))
        if q is None:
            res = (False, "yok")
        elif q.status != "acik":
            res = (False, "kapali")
        elif q.kanal != "telefon" or not q.digest:
            res = (False, "bayat")
        elif not hmac.compare_digest(str(digest or "").encode("utf-8"), q.digest.encode("utf-8")):
            res = (False, "bayat")
        elif not said:
            res = (False, "bos")
        else:
            q.digest, q.cevap = "", said   # single use: the digest is gone the moment the answer is in
            _COND.notify_all()
            res = (True, "")
    _flush(gone)
    return res


STOP = "\x00stop"   # what `wait_remote` returns when the phone's stop ended the wait (never a typed text: NUL)


def submit_remote_open(text: str, now: float | None = None) -> tuple[bool, str]:
    """6l: a typed chat message from an authenticated phone session while exactly one phone ask is open is that ask's
    answer (the server holds the digest; the page need not carry it). It goes through the same understanding as the card's
    answer, so "dur", "vazgeç", "ne için?" all work and nothing is approved unless it is understood as approval for THIS
    question. (ok, reason); not ok when no ask / more than one ask is open (then it stays an ordinary chat message)."""
    with _LOCK:
        open_ = [q for q in _Q.values() if q.status == "acik" and q.kanal == "telefon" and q.digest]
        qid, digest = (open_[0].id, open_[0].digest) if len(open_) == 1 else ("", "")
    if not qid:
        return False, "yok"
    return submit_remote(qid, digest, text, now)


def cancel_remote(now: float | None = None) -> bool:
    """6l: the phone's stop (WS `stop`) ends the open phone ask's wait at once. True when an ask was open."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        gone = _expire(t)
        hit = False
        for q in _Q.values():
            if q.status == "acik" and q.kanal == "telefon" and q.digest:
                q.digest, q.cevap = "", STOP
                hit = True
        if hit:
            _COND.notify_all()
    _flush(gone)
    return hit


def wait_remote(qid: str, timeout: float) -> str:
    """Take the phone answer of `qid` ("" if none arrived within `timeout`; `STOP` if the phone's stop ended the wait).
    Reading it empties the slot."""
    end = time.monotonic() + max(0.0, float(timeout))
    with _COND:
        while True:
            q = _Q.get(qid)
            if q is None or q.status != "acik":
                return ""
            if q.cevap:
                said, q.cevap = q.cevap, ""
                return said
            left = end - time.monotonic()
            if left <= 0:
                return ""
            _COND.wait(min(left, 0.5))


def reset_for_tests() -> None:
    with _LOCK:
        _Q.clear()
