"""Lucy'nin zihni — konuşma ve iç durum için TEK kapı.

Dışarıdan yalnız buradan erişilir:

    from core import mind
    snap = mind.snapshot()              # tur başına tek, değişmez anlık görüntü
    mind.say(intent, produce, deliver)  # kendiliğinden konuşma (VoiceGate)
    mind.remember(text, source)         # Lucy'nin söylediği her cümle -> tekrar hafızası
    mind.guard().check(text)            # RepeatGuard
    mind.actions.pending/confirm(...)   # doğrulanmış eylem defteri

Ruh hali ekseni (`core.mood`), kimlik (`core.persona`) ve kullanıcı kuralı
yorumlayıcı (`core.self_control`) alt modül olarak kalır; snapshot onları okur.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.mind import action_ledger as actions
from core.mind.repeat_guard import RepeatGuard, Verdict, guard
from core.mind.voice_gate import SayResult, remember, say


@dataclass(frozen=True)
class MindSnapshot:
    """Bir tur boyunca değişmeyen zihin durumu (LLM'e verilen tek kaynak)."""
    pose: str
    emotion: str
    label: str
    mood_line: str
    axes: dict = field(default_factory=dict)
    physical: dict = field(default_factory=dict)
    ledge: dict = field(default_factory=dict)
    inner_lines: tuple = ()
    recent_lines: tuple = ()
    actions: dict = field(default_factory=dict)
    activity: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict, repr=False)


def snapshot() -> MindSnapshot:
    from core import consciousness

    d = consciousness.snapshot()
    return MindSnapshot(
        pose=str(d.get("pose") or "standing"),
        emotion=str(d.get("emotion") or "neutral"),
        label=str(d.get("label") or "neutral"),
        mood_line=str(d.get("mood_line") or ""),
        axes=dict(d.get("axes") or {}),
        physical=dict(d.get("physical") or {}),
        ledge=dict(d.get("ledge") or {}),
        inner_lines=tuple(d.get("inner_lines") or ()),
        recent_lines=tuple(d.get("recent_lines") or ()),
        actions=actions.snapshot(),
        activity=dict(d.get("activity") or {}),
        raw=d,
    )


__all__ = ["MindSnapshot", "snapshot", "say", "remember", "guard", "RepeatGuard",
           "Verdict", "SayResult", "actions"]
