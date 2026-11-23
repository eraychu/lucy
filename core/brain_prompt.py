"""Beyin yardımcıları (Faz 8): bağlam bütçesi, prompt sürümü, araç argümanı, gecikme işareti.

`core/brain.py` boyut korkuluğu (< 1600 satır) altında kalsın diye ayrı modülde; `core.brain`
bu adları içe aktarıp yeniden dışa verir (eski içe aktarmalar çalışır).
"""
from __future__ import annotations

import json
import time
from contextlib import contextmanager

from core.jarvis_log import swallowed as _swallowed

def _fit_budget(sections, budget, section_cap, protect=()):
    """Dinamik bağlam bütçesi: tek bölüm `section_cap`'i, toplam `budget`'ı aşmasın.

    Bölüm atılmaz, kuyruğu kısaltılır (en uzundan başlayarak); `protect` içindekilere ve kısa
    bölümlere (≤400) dokunulmaz. Dönüş: (bölümler, kısaltılan bölüm sayısı).
    """
    keep = set(protect)
    out = [s if (s in keep or len(s) <= section_cap) else s[:section_cap] + " …(kısaltıldı)" for s in sections]
    trimmed = sum(1 for a, b in zip(sections, out) if a is not b)
    total = sum(len(s) for s in out)
    guard = 0
    while total > budget and guard < 50:
        guard += 1
        cands = [(len(s), i) for i, s in enumerate(out) if s not in keep and len(s) > 400]
        if not cands:
            break
        ln, i = max(cands)
        new_len = max(400, ln - (total - budget))
        out[i] = out[i][:new_len] + " …(kısaltıldı)"
        trimmed += 1
        total = sum(len(s) for s in out)
    return out, trimmed

_SEEN_PROMPTS: set[str] = set()


def prompt_version(system_content: str) -> str:
    """Statik sistem prompt'unun (persona + şerit eklentileri) kısa parmak izi."""
    import hashlib
    return hashlib.sha1((system_content or "").encode("utf-8")).hexdigest()[:8]


def _note_prompt_version(system_content: str) -> str:
    """Tur kaydına `prompt_v` ekler; yeni bir sürüm ilk kez görülünce system.log'a yazar.
    Davranış değişince 'hangi prompt'la oldu?' sorusu buradan cevaplanır."""
    v = prompt_version(system_content)
    try:
        from core import latency
        latency.annotate(prompt_v=v)
        if v not in _SEEN_PROMPTS:
            _SEEN_PROMPTS.add(v)
            from core.system_log import system_log
            first = (system_content or "").strip().splitlines()[0][:80] if system_content else ""
            system_log("info", "prompt", f"sürüm {v} ({len(system_content)} karakter): {first}")
    except Exception:
        _swallowed()
    return v


@contextmanager
def _lat_span(name: str):
    """Open duration `<name>_ms` in the turn's latency record (measurement only; never raises)."""
    t = time.perf_counter()
    try:
        yield
    finally:
        try:
            from core import latency
            latency.record(name, (time.perf_counter() - t) * 1000)
        except Exception:
            _swallowed()


def _lat_mark(name: str) -> None:
    try:
        from core import latency
        latency.mark_once(name)
    except Exception:
        _swallowed()

def _safe_tool_args(raw) -> dict:
    """Model'in araç argümanı JSON'u bozuksa turu düşürme: boş sözlük (onay kapısı yine çalışır)."""
    try:
        val = json.loads(raw or "{}")
        return val if isinstance(val, dict) else {}
    except (ValueError, TypeError):
        return {}
