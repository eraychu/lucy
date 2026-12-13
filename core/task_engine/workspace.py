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

import os
import re
import time
from pathlib import Path

from core.data_paths import devirtualize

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


def _canon(path: str | Path) -> str:
    """Where a path REALLY is, with virtualization mapped back: realpath (junctions/symlinks followed) then devirtualized."""
    return devirtualize(os.path.realpath(str(path)))


def _within(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent.rstrip(os.sep) + os.sep)


def resolve_in(ws: str | Path, rel: str) -> Path:
    """Çalışma klasörüne göreli yolu çöz; dışarı çıkarsa WorkspaceError.

    Both the workspace root and the target are judged the same way (realpath + virtualization mapped back), so a file
    that is inside by both its nominal and its real location is never rejected; `..`, absolute paths elsewhere and
    symlinks/junctions pointing out are. The error carries the facts the caller needs to correct the path."""
    ws_n = Path(ws)
    raw = str(rel or "").strip().strip('"')
    if not raw:
        raise WorkspaceError("boş yol")
    p = Path(raw)
    nominal = p if p.is_absolute() else ws_n / p
    ws_c, target_c = _canon(ws_n), _canon(nominal)
    if not _within(target_c, ws_c):
        raise WorkspaceError(_escape_message(raw, ws_n, nominal, os.path.realpath(str(ws_n)),
                                             os.path.realpath(str(nominal))))
    # Return the path as the process really reaches it (what open() resolves to); containment was proven above.
    return Path(os.path.realpath(str(nominal)))


def _escape_message(raw: str, ws: Path, nominal: Path, ws_c: str, target_c: str) -> str:
    """Facts, not a one-liner: what was checked, where it resolved, the allowed root, and what to do instead."""
    lex = os.path.normcase(os.path.normpath(str(nominal)))
    if os.path.isabs(raw):
        why = "mutlak yol verildi ve çalışma klasörünün dışına çözülüyor"
        todo = "çalışma klasörüne göreli bir yol ver (ör. 'notlar/dosya.md'); mutlak yol kullanma"
    elif ".." in Path(raw).parts and not _within(lex, os.path.normcase(os.path.normpath(str(ws)))):
        why = "'..' ile çalışma klasöründen çıkılıyor"
        todo = "'..' kullanma; yalnız çalışma klasörünün altındaki göreli yolları kullan"
    else:
        why = "yol çalışma klasörü içinde görünüyor ama gerçek konumu dışarıda (sembolik bağ/kavşak dışarı gidiyor)"
        todo = ("o alt klasör bir bağ olabilir: çalışma klasöründe düz bir klasör aç (ör. yeni bir ad) ve oraya yaz; "
                "bağın gittiği yere yazma")
    return (f"çalışma klasörünün dışı: verilen yol '{raw}' → çözümlenen konum '{target_c}'; izin verilen çalışma "
            f"klasörü '{ws_c}' (ham: '{ws}'). Neden: {why}. Ne yapmalı: {todo}.")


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
