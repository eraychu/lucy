"""Görev çalışma klasörü + yol korumaları (ADR-041).

- Kök: `task_engine.workspace_root` ya da gerçek Belgeler klasörü altında `LucyProjeleri` (OneDrive yönlendirmesi
  `tools/known_folders` ile doğru çözülür). Her görev kendi `<ad>-<tarih>` klasörünü alır; geri alma birimi klasörün
  kendisidir (geri dönüşüm kutusu).
- `resolve_in`: proje araçlarının her yolu çalışma klasörüne göreli çözülür; dışarı çıkış (`..`, mutlak yol, sembolik
  bağ) reddedilir.
- `is_core_path`: Jarvis deposunun kendisi (data/ ve logs/ dışındaki her şey) — "Lucy'nin ürettiği kod CORE'a doğrudan
  girmez" kuralının kodu (CLAUDE.md; ADR-041). Somut tehdit T1: göreli yollar bugün depoya çözülüyordu.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
WRITABLE_REPO_DIRS = ("data", "logs")
_TR = str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosuCGIOSUaiu")


class WorkspaceError(ValueError):
    """Yol çalışma klasörünün dışına çıkıyor ya da geçersiz."""


def root() -> Path:
    from core import data_paths

    if data_paths.isolated_root() is not None:   # automated run: never Eray's Documents/LucyProjeleri
        return data_paths.state_path("LucyProjeleri")
    try:
        from core import config

        custom = str(config.get("task_engine.workspace_root") or "").strip()
    except ImportError:
        custom = ""
    if custom:
        return Path(custom).expanduser()
    from tools.known_folders import known_folder

    return Path(known_folder("documents")) / "LucyProjeleri"


def slugify(goal: str, limit: int = 40) -> str:
    s = str(goal or "").translate(_TR).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    s = s[:limit].rstrip("-")
    return s or "proje"


def create(goal: str, base: Path | None = None, now: float | None = None) -> Path:
    """Görev için yeni, boş çalışma klasörü (aynı ad varsa -2, -3 …).

    MM2: several missions may start at once. `mkdir(exist_ok=False)` is the atomic claim (no exists()-then-mkdir
    race); a name taken meanwhile moves on to the next suffix."""
    base = Path(base) if base is not None else root()
    base.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d", time.localtime(now if now is not None else time.time()))
    name = f"{slugify(goal)}-{stamp}"
    n = 1
    while True:
        path = base / (name if n == 1 else f"{name}-{n}")
        try:
            path.mkdir(exist_ok=False)
            return path
        except FileExistsError:
            n += 1


def resolve_in(ws: str | Path, rel: str) -> Path:
    """Çalışma klasörüne göreli yolu çöz; dışarı çıkarsa WorkspaceError."""
    ws_r = Path(ws).resolve()
    raw = str(rel or "").strip().strip('"')
    if not raw:
        raise WorkspaceError("boş yol")
    p = Path(raw)
    target = (p if p.is_absolute() else ws_r / p).resolve()
    if target != ws_r and not target.is_relative_to(ws_r):
        raise WorkspaceError(f"çalışma klasörünün dışı: {raw}")
    return target


def is_core_path(path: str | Path) -> bool:
    """Jarvis deposunun kod/varlık kısmı mı? (data/ ve logs/ yazılabilir kalır.)"""
    try:
        p = Path(path).resolve()
    except OSError:
        return False
    base = BASE_DIR.resolve()
    if p != base and not p.is_relative_to(base):
        return False
    rel = p.relative_to(base).parts
    return not (rel and rel[0].lower() in WRITABLE_REPO_DIRS)
