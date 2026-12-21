"""Read a small status change near an invoked button, inside the existing UIA worker."""
from __future__ import annotations

import time

from core import tool_result
from core.jarvis_log import swallowed as _swallowed


def snapshot(tgt):
    """Static labels only. A partial scan, ambiguous identity or provider error gives no evidence."""
    try:
        deadline = time.monotonic() + 0.20
        parent = tgt.elem.GetParentControl()
        if parent.ProcessId != tgt.pid or parent.ClassName == "#32769":
            return None
        parent_id = tuple(parent.GetRuntimeId())
        if not parent_id:
            return None
        labels = {}
        child = parent.GetFirstChildControl()
        for _ in range(32):
            if time.monotonic() > deadline:
                return None
            if child is None:
                return labels
            if (child.ControlTypeName == "TextControl" and child.ProcessId == tgt.pid
                    and not child.IsPassword and not child.IsOffscreen):
                rid = tuple(child.GetRuntimeId())
                key = (parent_id, rid)
                if not rid or key in labels:
                    return None
                # UIA IDs are signed. An empty label can become a status after Invoke.
                text = " ".join(child.Name.split())
                if len(text) > 160:
                    return None
                labels[key] = text
            child = child.GetNextSiblingControl()
    except Exception:  # noqa: BLE001 - optional readback cannot interrupt the hand
        _swallowed()
    return None


def observation(before, after) -> str:
    if not before or not after or before.keys() != after.keys():
        return ""
    changed = [text for key, text in after.items() if before[key] != text]
    if len(changed) != 1 or not changed[0]:
        return ""
    return (f"{tool_result.SIBLING_FEEDBACK_PREFIX} Düğmenin durumu aynı. Tıklamayı tekrarlama. "
            f"Yeni metni hedefle karşılaştır, yalnız sonuç uygunsa ilerle. Penceredeki yeni metin: «{changed[0]}»")
