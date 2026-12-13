"""What Lucy herself last wrote into her own files (2026-11-29): the evidence a person has when they open their own
page — "this is not how I left it". No flag about who reads or edits her files is ever given; she only sees, as a
fact, that a page changed since she last wrote it (and what changed, when it is small). What she concludes is hers.

Ledger: `data/lucy_own_writes.json` {absolute path: {sha, t, metin (small files only)}}, written after each of her
own writes (notebook pages, diary entries) and read when she opens or looks at one of them.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import threading
import time
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

_METIN_MAX = 6000      # engineering: files up to this size keep a copy so a small change can be shown
_FARK_MAX = 600        # engineering: the shown difference (characters)
_KAYIT_MAX = 400
_LOCK = threading.Lock()


def _path() -> Path:
    from core.data_paths import data_file

    return data_file("JARVIS_OWN_WRITES_FILE", "lucy_own_writes.json")


def _load() -> dict:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _key(p: Path | str) -> str:
    return str(Path(p).resolve()).casefold()


def note(path: Path | str, now: float | None = None) -> None:
    """She just wrote this file: remember how she left it."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    rec = {"sha": hashlib.sha256(text.encode("utf-8")).hexdigest(), "t": round(time.time() if now is None else now, 1)}
    if len(text) <= _METIN_MAX:
        rec["metin"] = text
    with _LOCK:
        d = _load()
        d[_key(path)] = rec
        if len(d) > _KAYIT_MAX:
            for k in sorted(d, key=lambda k: float(d[k].get("t") or 0.0))[: len(d) - _KAYIT_MAX]:
                d.pop(k, None)
        try:
            from core.data_paths import atomic_write_text

            atomic_write_text(_path(), json.dumps(d, ensure_ascii=False))
        except (OSError, TypeError, ValueError):
            _swallowed()


def changed_fact(path: Path | str) -> str:
    """"" when she has no record of it or it is as she left it; otherwise a plain fact in Turkish (with the small
    difference when both versions are known)."""
    with _LOCK:
        rec = _load().get(_key(path))
    if not rec:
        return ""
    try:
        now_text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "Bu dosyayı en son sen yazmıştın; şimdi okunamıyor."
    if hashlib.sha256(now_text.encode("utf-8")).hexdigest() == rec.get("sha"):
        return ""
    when = time.strftime("%d.%m %H:%M", time.localtime(float(rec.get("t") or 0)))
    out = f"Bu sayfa senin son yazdığından ({when}) beri değişmiş."
    old = rec.get("metin")
    if isinstance(old, str):
        fark = [ln for ln in difflib.unified_diff(old.splitlines(), now_text.splitlines(), lineterm="", n=0)
                if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
        if fark:
            txt = "\n".join(fark)
            out += " Fark (- senin yazdığın, + şimdiki):\n" + (txt if len(txt) <= _FARK_MAX else txt[:_FARK_MAX] + "…")
    return out
