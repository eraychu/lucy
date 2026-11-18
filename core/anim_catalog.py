"""Animasyon kataloğu okuyucu — ADR-021 (Aşama 5a). Tek üst bilgi kaynağı: `frontend/animations/catalog.json`.

Katalog `python -m tools.anim_catalog_build` ile pak + JS tablolarından türetilir. Bu modül yalnız OKUR; davranış
değiştirmez. Gelecekte Body Director (5b) ve "tepki projesi" (5e) klip seçimini buradan yapar:
`clips_for(pose="oturuyor", layer="upper")` → oturuyorken oynatılabilecek üst gövde jestleri.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

CATALOG = Path(__file__).resolve().parent.parent / "frontend" / "animations" / "catalog.json"


@lru_cache(maxsize=1)
def load() -> dict:
    try:
        return json.loads(CATALOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"clips": {}}


def clips() -> dict:
    return dict(load().get("clips") or {})


def get(key: str) -> dict | None:
    return clips().get(key)


def by_role(role: str) -> list[str]:
    return sorted(k for k, c in clips().items() if role in (c.get("roles") or []))


def clips_for(pose: str = "", layer: str = "", loop: bool | None = None) -> list[str]:
    """Başlangıç ve bitiş pozu `pose` olan (geçiş değil), istenen katman/döngüdeki klipler."""
    out = []
    for k, c in clips().items():
        if pose and not (c.get("pose_start") == pose and c.get("pose_end") == pose):
            continue
        if layer and c.get("layer") != layer:
            continue
        if loop is not None and bool(c.get("loop")) != loop:
            continue
        out.append(k)
    return sorted(out)


def transitions(from_pose: str, to_pose: str) -> list[str]:
    """Pozlar arası geçiş klipleri (ör. ayakta → oturuyor)."""
    return sorted(k for k, c in clips().items()
                  if c.get("pose_start") == from_pose and c.get("pose_end") == to_pose and from_pose != to_pose)
