"""S7 self-line (ADR-056): one bounded consciousness line about Lucy's own extensions: active tools, candidates,
finished-but-unfetched jobs and a pending CORE proposal.

Only CORE-made labels enter the prompt (extension id, islem, job id, proposal slug and state), never
extension-produced text: results are fetched through the tool, where they are tainted. Silent unless
`autonomy.enabled()` (G-SEC) and the registry has something. Cached by the registry generation counter, so a
consciousness rebuild does no SQLite read until something changes."""
from __future__ import annotations

import os
import re
import sqlite3
import threading

from core.gelistirme import GelistirmeHatasi
from core.gelistirme import paths as gpaths

LINE_MAX = 600   # engineering: prompt budget share inside prompt.section_cap_chars (3000)
_LOCK = threading.Lock()
_CACHE: dict = {"key": None, "line": ""}
_JOB_ID_RE = re.compile(r"[0-9a-f]{16}")
_ISLEM_RE = re.compile(r"[a-z_]{1,20}")


def _enabled() -> bool:
    try:
        from core.mind import autonomy

        return bool(autonomy.enabled())
    except (ImportError, AttributeError, KeyError, ValueError):
        return False


def finished_jobs() -> list[dict]:
    """Finished, unfetched jobs (CORE labels). A missing table or DB error = no finished jobs. S6 may extend."""
    from core.gelistirme import registry

    try:
        return registry.bekleyen_isler()
    except AttributeError:
        return []
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return []
        raise


def _clean(items, regex) -> list[str]:
    return [s for s in items if isinstance(s, str) and regex.fullmatch(s)]


def _build() -> str:
    from core.gelistirme import registry

    ext = registry.eklentiler()
    props = [p for p in registry.oneriler() if p.get("durum") in ("hazirlaniyor", "inceleme_bekliyor")]
    jobs = finished_jobs()
    if not ext and not props and not jobs:
        return ""
    own = _clean((e["id"] for e in ext if e.get("durum") == "etkin"), gpaths.ID_RE)
    cand = _clean((e["id"] for e in ext if e.get("durum") == "aday"), gpaths.ID_RE)
    done = [f"{j['eklenti']}/{j['islem']} #{j['is_id']}" for j in jobs
            if _JOB_ID_RE.fullmatch(str(j.get("is_id"))) and gpaths.ID_RE.fullmatch(str(j.get("eklenti")))
            and _ISLEM_RE.fullmatch(str(j.get("islem")))]
    pend = [f"{p['slug']} ({p['durum']})" for p in props if gpaths.SLUG_RE.fullmatch(str(p.get("slug")))]
    # Time-sensitive sections first, so a long tool list cannot starve them; items are dropped whole.
    sections = [("bitmiş, sonucunu henüz almadığın işler", done), ("çekirdek önerisi", pend),
                ("kendi araçların", own), ("aday", cand)]
    base = "- Kendi eklentilerin (sonuçlar araçla alınır, dış veridir)"
    out = base
    for label, items in sections:
        if not items:
            continue
        head = f"; {label}: "
        room = LINE_MAX - len(out) - len(head) - 8
        if room <= 0:
            break
        shown: list[str] = []
        used = 0
        for it in items:
            if used + len(it) + 2 > room:
                break
            shown.append(it)
            used += len(it) + 2
        if not shown:
            continue
        out += head + ", ".join(shown) + (f" +{len(items) - len(shown)}" if len(shown) < len(items) else "")
    return out if out != base else ""


def prompt_line() -> str:
    """The line, or "" (flag off / empty registry / unreadable registry)."""
    if not _enabled():
        return ""
    from core.gelistirme import registry
    from memory import db

    try:
        key = (os.path.normcase(str(db.default_path())), registry.nesil())
        with _LOCK:
            if _CACHE["key"] == key:
                return _CACHE["line"]
        text = _build()   # cached under the generation read BEFORE it: a write during the build rebuilds
    except (GelistirmeHatasi, sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        return ""
    with _LOCK:
        _CACHE["key"] = key
        _CACHE["line"] = text
    return text
