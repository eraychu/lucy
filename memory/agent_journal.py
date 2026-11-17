"""Ajan günlüğü — dosya değişikliklerinden önce anlık görüntü ve geri alma.

Amaç: Recovery yanlış giden bir denemeyi geri alabilsin. Her anlık görüntü
`backups/agent_undo/<task_id>/` altına kopyalanır; eşleme `_map.json`'da tutulur.
"""
import json
import shutil
import time
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

BASE = Path(__file__).resolve().parent.parent / "backups" / "agent_undo"


def _task_dir(task_id: str) -> Path:
    safe = "".join(c for c in (task_id or "misc") if c.isalnum() or c in "-_")[:40] or "misc"
    return BASE / safe


def _load_map(task_dir: Path) -> list:
    try:
        data = json.loads((task_dir / "_map.json").read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_map(task_dir: Path, entries: list) -> None:
    try:
        task_dir.mkdir(parents=True, exist_ok=True)
        (task_dir / "_map.json").write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        _swallowed()


def snapshot(path: str, task_id: str = "") -> str | None:
    """Dosyanın mevcut hâlini yedekler. Dosya yoksa (yeni oluşturulacaksa) None döner."""
    try:
        src = Path(path)
        if not src.exists() or not src.is_file():
            return None
        tdir = _task_dir(task_id)
        tdir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%H%M%S")
        dest = tdir / f"{stamp}_{len(_load_map(tdir)):02d}_{src.name}"
        shutil.copy2(src, dest)
        entries = _load_map(tdir)
        entries.append({"orig": str(src), "backup": dest.name, "at": stamp})
        _save_map(tdir, entries)
        return str(dest)
    except Exception:
        _swallowed()
        return None


def touched(task_id: str) -> int:
    return len(_load_map(_task_dir(task_id)))


def rollback(task_id: str) -> int:
    """Görevde yedeklenen dosyaları son hâllerine döndürür. Kaç dosyanın geri alındığını döndürür."""
    tdir = _task_dir(task_id)
    entries = _load_map(tdir)
    restored = 0
    for entry in reversed(entries):
        try:
            dest = Path(entry["orig"])
            backup = tdir / entry["backup"]
            if backup.is_file():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup, dest)
                restored += 1
        except Exception:
            _swallowed()
    if restored:
        try:
            (tdir / "_map_done.json").write_text(
                json.dumps({"rolled_back": restored, "at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            _swallowed()
    return restored


def cleanup(task_id: str) -> None:
    """Başarılı görevden sonra yedekleri sil (disk şişmesin)."""
    try:
        tdir = _task_dir(task_id)
        if tdir.is_dir():
            shutil.rmtree(tdir, ignore_errors=True)
    except Exception:
        _swallowed()
