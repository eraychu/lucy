"""Tek veri yolu çözücü: Lucy'nin kalıcı `data/*.json` dosyaları.

Gerçek `data/` yalnız Lucy'nin kendi süreci (ve onun açtığı alt süreçler) içindir. Sıra:
1. açık ortam değişkeni (`JARVIS_*_FILE`) — testler ve araçlar kendi yolunu verir;
2. `JARVIS_REAL_DATA=1` ya da süreç Lucy'nin giriş noktasından başladıysa (`run_jarvis3d.py`, `main.py`) → `data/<ad>`;
   giriş noktası algılanınca işaret ortama yazılır, alt süreçler miras alır;
3. başka her şey (testler, `python -c`, araç betikleri, test alt süreçleri) → süreç başına geçici klasör.
Böylece hiçbir test ya da deneme Lucy'nin gerçek kayıtlarına (ruh hâli, hayat, istatistik) yazamaz.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
_ENTRYPOINTS = {"run_jarvis3d.py", "main.py"}


def _argv0() -> Path | None:
    try:
        return Path(sys.argv[0]).resolve()
    except (OSError, ValueError, IndexError):
        return None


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


def data_file(env: str, name: str) -> Path:
    """`env` ayarlıysa onu, Lucy'nin sürecindeyse `data/<name>`'i, değilse süreç başına geçici bir yolu döndürür."""
    val = os.getenv(env)
    if val:
        return Path(val)
    if real_data():
        return BASE_DIR / "data" / name
    d = Path(tempfile.gettempdir()) / "lucy_test_data" / str(os.getpid())
    d.mkdir(parents=True, exist_ok=True)
    return d / name
