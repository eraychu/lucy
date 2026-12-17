"""Beyin yardımcıları (Faz 8): bağlam bütçesi, prompt sürümü, araç argümanı, gecikme işareti.

`core/brain.py` boyut korkuluğu (< 1600 satır) altında kalsın diye ayrı modülde; `core.brain`
bu adları içe aktarıp yeniden dışa verir (eski içe aktarmalar çalışır).
"""
from __future__ import annotations

import json
import time
from contextlib import contextmanager

from core.jarvis_log import swallowed as _swallowed
from core.turn import effort as _effort


def _put_dynamic(messages: list, idx, content: str):
    """Dinamik sistem bloğunu (saat, bilinç, bellek, araç ipucu) yerleştirir ya da yerinde günceller → konum.

    Hep son kullanıcı mesajından SONRA durur: statik önek + geçmiş + kullanıcı turlar arası bayt bayt aynı kalır
    (DeepSeek önek önbelleği, Claude istem önbelleği); Claude bağdaştırıcısı onu konuşma içi sistem mesajı tutar.
    """
    if not content:
        return idx
    msg = {"role": "system", "content": content}
    if idx is not None:
        if _effort.MARK in messages[idx]:   # the turn's effort level rides on this block (core/turn/effort.py)
            msg[_effort.MARK] = messages[idx][_effort.MARK]
        messages[idx] = msg
        return idx
    messages.append(msg)
    return len(messages) - 1


def _set_effort(messages: list, idx, level: str):
    """Put the turn's effort level on the dynamic block (a bare marker message when there is none) → its index."""
    if idx is None:
        messages.append(_effort.marker(level))
        return len(messages) - 1
    messages[idx][_effort.MARK] = level
    return idx


def _fit_budget(sections, budget, section_cap, protect=()):
    """Dinamik bağlam bütçesi: tek bölüm `section_cap`'i, toplam `budget`'ı aşmasın.

    Bölüm atılmaz, kuyruğu kısaltılır (en uzundan başlayarak); `protect` içindekilere ve kısa
    bölümlere (≤400) dokunulmaz. Dönüş: (bölümler, kısaltılan bölüm sayısı).
    Kesim satır (yoksa cümle) sınırında yapılır: yarım kalan bir bilgi satırı modele yanlış bir gerçek gibi gelmesin.
    2026-12-08: the suffix length was not counted, so every cut left the total 14 characters over budget and the loop
    re-cut the same section 50 times (log: "50 bölüm kısaltıldı" on every turn)."""
    keep = set(protect)
    suffix = " …(kısaltıldı)"

    def cut(s: str, n: int) -> str:
        n = max(0, n - len(suffix))
        head = s[:n]
        for sep in ("\n", ". "):
            j = head.rfind(sep)
            if j >= n * 0.6:
                head = head[:j + (1 if sep == ". " else 0)]
                break
        return head.rstrip() + suffix

    out = [s if (s in keep or len(s) <= section_cap) else cut(s, section_cap) for s in sections]
    cut_idx = {i for i, (a, b) in enumerate(zip(sections, out)) if a is not b}
    total = sum(len(s) for s in out)
    while total > budget:
        cands = [(len(s), i) for i, s in enumerate(out) if sections[i] not in keep and len(s) > 400]
        if not cands:
            break
        ln, i = max(cands)
        new_len = max(400, ln - (total - budget))
        if new_len >= ln:
            break
        src = sections[i]   # always cut from the original text, so a section is never re-suffixed
        out[i] = cut(src, new_len)
        cut_idx.add(i)
        total = sum(len(s) for s in out)
    return out, len(cut_idx)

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
