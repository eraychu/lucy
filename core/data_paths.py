"""Tek veri yolu çözücü: Lucy'nin kalıcı `data/*.json` dosyaları.

Gerçek `data/` yalnız Lucy'nin kendi süreci (ve onun açtığı alt süreçler) içindir. Sıra:
1. açık ortam değişkeni (`JARVIS_*_FILE`) — testler ve araçlar kendi yolunu verir;
2. `JARVIS_REAL_DATA=1` ya da süreç Lucy'nin giriş noktasından başladıysa (`run_jarvis3d.py`, `main.py`) → `data/<ad>`;
   giriş noktası algılanınca işaret ortama yazılır, alt süreçler miras alır;
3. başka her şey (testler, `python -c`, araç betikleri, test alt süreçleri) → süreç başına geçici klasör.
Böylece hiçbir test ya da deneme Lucy'nin gerçek kayıtlarına (ruh hâli, hayat, istatistik) yazamaz.
"""
from __future__ import annotations

import atexit
import contextlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
_ENTRYPOINTS = {"run_jarvis3d.py", "main.py"}


_ARGV0: dict[str, Path | None] = {}   # resolve() is slow on Windows and this runs per data_file() call


def _argv0() -> Path | None:
    try:
        raw = sys.argv[0]
    except IndexError:
        return None
    if raw not in _ARGV0:   # keyed by the raw string, so a later sys.argv change is still honoured
        try:
            _ARGV0[raw] = Path(raw).resolve()
        except (OSError, ValueError):
            return None
    return _ARGV0[raw]


def under_tests() -> bool:
    """Süreç bir test betiğinden mi başladı (`tests/` altındaki `*_test.py`)."""
    a = _argv0()
    return bool(a) and a.parent == BASE_DIR / "tests" and a.stem.endswith("_test")


def real_data() -> bool:
    """Gerçek `data/` kullanılsın mı: yalnız Lucy'nin süreci (giriş noktası ya da onun miras bıraktığı işaret)."""
    if os.getenv("JARVIS_REAL_DATA") == "1":
        return True
    a = _argv0()
    if a is not None and a.parent == BASE_DIR and a.name in _ENTRYPOINTS:
        os.environ["JARVIS_REAL_DATA"] = "1"   # Lucy'nin açtığı alt süreçler de gerçek veriyi görsün
        return True
    return False


def _pid_dir() -> Path:
    return Path(tempfile.gettempdir()) / "lucy_test_data" / str(os.getpid())


def _cleanup_pid_dir() -> None:
    """At exit remove THIS process's scratch dir. Never in a real-data process; never another pid's dir."""
    with contextlib.suppress(Exception):  # an exit hook must never raise
        if real_data():
            return
        shutil.rmtree(_pid_dir(), ignore_errors=True)


atexit.register(_cleanup_pid_dir)


_MADE_DIRS: set[Path] = set()   # writers still mkdir parents (atomic_write_text), so a removed dir is harmless


def data_file(env: str, name: str) -> Path:
    """`env` ayarlıysa onu, Lucy'nin sürecindeyse `data/<name>`'i, değilse süreç başına geçici bir yolu döndürür."""
    val = os.getenv(env)
    if val:
        return Path(val)
    if real_data():
        return BASE_DIR / "data" / name
    d = _pid_dir()
    if d not in _MADE_DIRS:   # mkdir once per dir: data_file() sits on hot paths (preferences.get per config read)
        d.mkdir(parents=True, exist_ok=True)
        _MADE_DIRS.add(d)
    return d / name


def data_dir(env: str, name: str) -> Path:
    """Directory counterpart of `data_file`: `env` if set, `data/<name>/` in Lucy's process, else a per-process
    scratch dir. The directory exists on return."""
    d = data_file(env, name)
    if d not in _MADE_DIRS:
        d.mkdir(parents=True, exist_ok=True)
        _MADE_DIRS.add(d)
    return d


def atomic_write_text(path: Path | str, text: str, encoding: str = "utf-8") -> None:
    """`path`'e yarım dosya bırakmadan yazar: benzersiz geçici dosya + fsync + `os.replace`.

    Geçici ad süreç ve çağrı başına benzersizdir (aynı dosyaya eşzamanlı iki yazıcı birbirinin `.tmp`'sini ezmez).
    Windows'ta hedefi kısa süre tutan bir süreç (antivirüs, dizinleyici) `os.replace`'i düşürebilir; birkaç kez
    yeniden denenir. Başaramazsa geçici dosya silinir ve `OSError` yükselir — çağıran ne yapacağına karar verir.
    """
    import time
    import uuid

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding=encoding, newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(5):
            try:
                os.replace(tmp, p)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def atomic_write_json(path: Path | str, obj: object, **dumps_kwargs) -> None:
    """`obj`'yi JSON olarak `atomic_write_text` ile yazar (`ensure_ascii=False` varsayılan)."""
    import json

    dumps_kwargs.setdefault("ensure_ascii", False)
    atomic_write_text(path, json.dumps(obj, **dumps_kwargs))
