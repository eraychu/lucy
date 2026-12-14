"""Geriye uyum proxy — bilinç anlık görüntüsü yetkisi `core.nervous_system.consciousness`'dedir."""
from __future__ import annotations

from core.nervous_system.consciousness import (
    ConsciousnessSnapshot,
    _collect,
    prompt_block as _ns_prompt_block,
    lean_lines as lean_lines,
    inner_voice_context as _ns_inner_voice_context,
    snapshot as _ns_snapshot,
)


def snapshot() -> dict:
    """Geriye uyum: anlık görüntüyü dict olarak döndür.

    Yeni kodlar için:
        from core.nervous_system.consciousness import snapshot
        snap = snapshot()  # → ConsciousnessSnapshot
    """
    return _ns_snapshot().raw


def prompt_block() -> str:
    """Geriye uyum: bilinç bloğu (max 2400 karakter)."""
    return _ns_prompt_block()


def inner_voice_context(kind: str, region: str = "", intensity: float = 0.5,
                        extra: str = "") -> tuple[str, str]:
    """Geriye uyum: iç ses sistemi + kullanıcı istemi."""
    return _ns_inner_voice_context(kind, region, intensity, extra)


# ── thin delegates (RepeatGuard'a yönlendirme) ──────────────────────

def note_line(text: str) -> None:
    """Geriye uyum: Lucy cümlesini tekrar hafızasına (RepeatGuard) yaz."""
    from core.mind.repeat_guard import guard

    guard().remember(text, "legacy")


def _history_lines(limit: int = 40) -> list[str]:
    try:
        from memory.database import get_history

        rows = get_history(limit=max(12, limit), min_id=0)
    except Exception:
        return []
    import re
    _tag_re = re.compile(r"\[[^\[\]\n]{1,80}\]")
    def _clean(text: str) -> str:
        t = " ".join(str(text or "").split())
        t = _tag_re.sub(" ", t)
        return " ".join(t.split())[:220]
    out = []
    for item in rows:
        if str(item.get("role") or "") != "assistant":
            continue
        text = _clean(str(item.get("content") or ""))
        if not text or text.startswith("[Arka Plan Özeti]"):
            continue
        out.append(text)
    return out


def recent_lines(limit: int = 10) -> list[str]:
    """Son N tekil Lucy cümlesi (en eski → en yeni): sohbet geçmişi + RepeatGuard hafızası."""
    from core.mind.repeat_guard import guard
    import re
    _tag_re = re.compile(r"\[[^\[\]\n]{1,80}\]")
    _word_re = re.compile(r"[0-9a-zçğıöşü]+")

    def _clean(text: str) -> str:
        t = " ".join(str(text or "").split())
        t = _tag_re.sub(" ", t)
        return " ".join(t.split())[:220]

    def _norm(text: str) -> str:
        return _clean(text).casefold()

    merged = _history_lines(limit * 3) + guard().recent(limit * 3)
    seen: set[str] = set()
    out: list[str] = []
    for raw in merged:
        t = _clean(raw)
        key = _norm(t)
        if not t or key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out[-max(1, int(limit)):]


def too_similar(text: str, limit: int = 10) -> bool:
    """Geriye uyum: karar RepeatGuard'da."""
    from core.mind.repeat_guard import guard

    return not guard().check(text).ok


__all__ = [
    "ConsciousnessSnapshot",
    "snapshot",
    "prompt_block",
    "inner_voice_context",
    "note_line",
    "recent_lines",
    "too_similar",
]