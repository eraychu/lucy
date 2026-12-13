"""Eray's own marks on Lucy's lines (2026-11-29: "çok yapay ve gereksiz uzun" — he judges her lines, nobody else).

His phone (admin tab, "Sözleri" card) lists her recent spoken lines from every path (`memory_gist`: chat answer,
her own initiative, a reaction; a line answering the test driver is labelled) and he marks one with a tap: `yapay`
(artificial) or `iyi` (good), with an optional short note.

- Storage: append-only `data/eray_marks.jsonl` (line, where it came from, its time, the context he saw, his mark,
  his note, when he marked it). Never rewritten.
- How it reaches her: as knowledge in her own memory, not as a knob. `prompt_section()` is a small, capped block
  ("Eray'ın sözlerin hakkındaki işaretleri") of the most recent marks with the line and his note, appended to her
  identity (`soul/persona.identity`), so every speaking path (chat, life loop, live reactions, the diary) reads the
  same thing; it changes only when he marks, so it stays inside the cached stable prefix. What she makes of it is her
  judgement: no filters, no scoring, no prompt rewriting from marks (ADR-043/044).
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime

from core.jarvis_log import swallowed as _swallowed

MARKS = ("yapay", "iyi")
KALDIR = "kaldirildi"   # a removal record: his latest mark on that line no longer stands (append-only file)
_SATIR_MAX = 220      # one marked line in her memory (characters)
_NOT_MAX = 300        # his note as stored
_NOT_ISTEM = 160      # his note in her memory
# Engineering size bound of the block in every prompt (it rides in the cached prefix; marks beyond it stay on disk).
_BOLUM_YAPAY = 8
_BOLUM_IYI = 5
_LOCK = threading.Lock()
_CACHE: dict = {"mtime": None, "text": ""}


def _path():
    from core.data_paths import data_file

    return data_file("JARVIS_ERAY_MARKS_FILE", "eray_marks.jsonl")


def _one(s: object, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def add(line: str, mark: str, note: str = "", source: str = "", said_at: float = 0.0, context: str = "",
        now: float | None = None) -> dict:
    """Append one mark. Raises ValueError on an unknown mark or an empty line."""
    if mark not in MARKS:
        raise ValueError(f"mark: {MARKS}")
    text = _one(line, 600)
    if not text:
        raise ValueError("line is empty")
    row = {"t": round(time.time() if now is None else float(now), 1), "isaret": mark, "soz": text,
           "kaynak": _one(source, 60), "soz_t": round(float(said_at or 0.0), 1), "baglam": _one(context, 400),
           "not": _one(note, _NOT_MAX)}
    p = _path()
    with _LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        _CACHE["mtime"] = None
    return row


def remove(line: str, now: float | None = None) -> dict:
    """Eray takes his mark off a line: a removal record is appended (the file is never rewritten); from then on the
    line has no mark and she no longer reads one. Raises ValueError on an empty line."""
    text = _one(line, 600)
    if not text:
        raise ValueError("line is empty")
    row = {"t": round(time.time() if now is None else float(now), 1), "isaret": KALDIR, "soz": text}
    p = _path()
    with _LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        _CACHE["mtime"] = None
    return row


def _records() -> list[dict]:
    try:
        raw = _path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for x in raw:
        try:
            d = json.loads(x)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("isaret") in (*MARKS, KALDIR) and d.get("soz"):
            out.append(d)
    return out


def all_marks() -> list[dict]:
    return [d for d in _records() if d.get("isaret") in MARKS]


def latest_by_line() -> dict:
    """{line text: his latest mark row} — a re-mark of the same line replaces the earlier one, a removal record takes
    it away (append-only file)."""
    out: dict = {}
    for d in _records():
        if d["isaret"] == KALDIR:
            out.pop(str(d["soz"]), None)
        else:
            out[str(d["soz"])] = d
    return out


def _ne_zaman(t: float, now: float) -> str:
    gun = (datetime.fromtimestamp(now).date() - datetime.fromtimestamp(t).date()).days
    return "bugün" if gun <= 0 else "dün" if gun == 1 else f"{gun} gün önce"


def prompt_section(now: float | None = None) -> str:
    """Her memory of his marks (small, capped; empty when he marked nothing). Cached on the file's mtime."""
    p = _path()
    try:
        mtime = p.stat().st_mtime if p.exists() else 0.0
    except OSError:
        mtime = 0.0
    if now is None and _CACHE["mtime"] == mtime:
        return str(_CACHE["text"])
    t = time.time() if now is None else float(now)
    rows = sorted(latest_by_line().values(), key=lambda d: float(d.get("t") or 0.0), reverse=True)
    yapay = [d for d in rows if d["isaret"] == "yapay"][:_BOLUM_YAPAY]
    iyi = [d for d in rows if d["isaret"] == "iyi"][:_BOLUM_IYI]
    if not yapay and not iyi:
        text = ""
    else:
        def satir(d: dict) -> str:
            note = _one(d.get("not"), _NOT_ISTEM)
            return (f"- «{_one(d['soz'], _SATIR_MAX)}» ({_ne_zaman(float(d.get('t') or t), t)}"
                    + (f"; dedi ki: {note}" if note else "") + ")")

        parts = ["### Eray'ın sözlerin hakkındaki işaretleri",
                 "Eray bazı sözlerini kendisi okuyup işaretledi. Bu onun gözünden nasıl duyulduğun; ne çıkaracağın "
                 "senin kararın."]
        if yapay:
            parts.append("Yapay bulduğu sözlerin:")
            parts += [satir(d) for d in yapay]
        if iyi:
            parts.append("Sevdiği sözlerin:")
            parts += [satir(d) for d in iyi]
        text = "\n".join(parts)
    if now is None:
        _CACHE.update(mtime=mtime, text=text)
    return text


# ---------------------------------------------------------------- the phone list
def _kaynak(rec: dict) -> str:
    tur = str(rec.get("tur") or "")
    if rec.get("test"):
        return "test sürüşüne cevap"
    if tur == "cevap":
        return "sohbet cevabı"
    if tur.startswith("kendiliğinden"):
        return "kendiliğinden"
    return "tepki / olay"


def recent_lines(limit: int = 30) -> list[dict]:
    """Her recent spoken lines (newest first) with where they came from, what Eray said just before, his mark."""
    from core import memory_gist

    try:
        recs = memory_gist._records()
    except (OSError, ValueError, TypeError):
        _swallowed()
        return []
    marks = latest_by_line()
    out: list[dict] = []
    son_eray = ""
    for r in recs:
        if r.get("role") == "user":
            son_eray = _one(r.get("text"), 160)
            continue
        if r.get("role") != "assistant" or not r.get("text"):
            continue
        soz = _one(r.get("text"), 600)
        m = marks.get(soz)
        out.append({"soz": soz, "t": float(r.get("at") or 0.0), "saat": str(r.get("ts") or ""), "kaynak": _kaynak(r),
                    "kanal": str(r.get("kanal") or ""), "onceki": son_eray if _kaynak(r) == "sohbet cevabı" else "",
                    "isaret": (m or {}).get("isaret", ""), "not": (m or {}).get("not", "")})
    return list(reversed(out))[: max(1, int(limit))]
