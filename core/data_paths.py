"""Tek veri yolu çözücü: Lucy'nin kalıcı `data/*.json` dosyaları.

Gerçek `data/` yalnız Lucy'nin kendi süreci (ve onun açtığı alt süreçler) içindir. Sıra:
1. açık ortam değişkeni (`JARVIS_*_FILE`) — testler ve araçlar kendi yolunu verir;
2. `JARVIS_REAL_DATA=1` ya da süreç Lucy'nin giriş noktasından başladıysa (`run_jarvis3d.py`, `main.py`) → `data/<ad>`;
   giriş noktası algılanınca işaret ortama yazılır, alt süreçler miras alır;
3. başka her şey (testler, `python -c`, araç betikleri, test alt süreçleri) → süreç başına geçici klasör.
Böylece hiçbir test ya da deneme Lucy'nin gerçek kayıtlarına (ruh hâli, hayat, istatistik) yazamaz.

Isolated root (2026-11-23 stability #4): `JARVIS_DATA_ROOT` redirects EVERY persistent store of an automated run
(c5_slot, lucy_drive) to a seeded private copy (`core/data_isolation.seed`). It wins over rule 2 and 3 (an explicit
per-store env still wins) and mirrors the repo layout: `<root>/data/*`, `<root>/memory/jarvis.db`,
`<root>/config/.code_state.json`, `<root>/backups/...`, `<root>/LocalAppData/Lucy` (own space), `<root>/LucyProjeleri`.
Lucy's process keeps `real_data()` semantics (she behaves as herself); only the location moves. Secrets (`.env`,
`data/api_token.txt`) are never redirected or copied: they stay where they are, read-only.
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
ROOT_ENV = "JARVIS_DATA_ROOT"


def isolated_root() -> Path | None:
    """The automated run's private data root (`JARVIS_DATA_ROOT`), or None (Eray's normal start)."""
    v = (os.getenv(ROOT_ENV) or "").strip()
    return Path(v) if v else None


def state_path(*parts: str) -> Path:
    """`<root>/<parts>` under an isolated root, else `<repo>/<parts>` (e.g. `state_path("memory", "jarvis.db")`)."""
    r = isolated_root()
    return (r if r is not None else BASE_DIR).joinpath(*parts)


def data_base() -> Path:
    """Directory of Lucy's `data/*` stores: `<root>/data` under an isolated root, else the repo's `data/`."""
    return state_path("data")


def local_appdata() -> Path:
    """`%LOCALAPPDATA%` for Lucy's own trees (own space `Lucy`, `LucyYedek`): `<root>/LocalAppData` under an isolated
    root. Temp folders are NOT moved (they are the machine's, red line 1)."""
    r = isolated_root()
    if r is not None:
        return r / "LocalAppData"
    return Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))


def devirtualize(path: str | Path) -> str:
    """Undo Windows MSIX file virtualization on a RESOLVED path: a process launched under a packaged app (e.g. the
    Claude desktop app) has its `%LOCALAPPDATA%\\X` writes redirected to `%LOCALAPPDATA%\\Packages\\<pkg>\\LocalCache\\
    Local\\X` (same for Roaming). Mapping the redirect back lets "nominal" and "real" views of one file compare equal;
    any other junction/symlink target stays as it is (still an escape). Case-folded, `\\`-normalised."""
    s = os.path.normcase(os.path.normpath(str(path)))
    la = os.environ.get("LOCALAPPDATA") or ""
    if not la:
        return s
    la_n = os.path.normcase(os.path.normpath(la))
    pre = la_n + os.sep + "packages" + os.sep
    if not s.startswith(pre):
        return s
    parts = s[len(pre):].split(os.sep)   # <pkg>, localcache, <local|roaming|locallow>, rest...
    if len(parts) < 3 or parts[1] != "localcache":
        return s
    base = {"local": la_n, "roaming": os.path.join(os.path.dirname(la_n), "roaming"),
            "locallow": os.path.join(os.path.dirname(la_n), "locallow")}.get(parts[2])
    return os.path.join(base, *parts[3:]) if base else s


_VIRT: dict = {"done": False, "info": None}


def file_virtualization(refresh: bool = False) -> dict | None:
    """Is this process's `%LOCALAPPDATA%` redirected (Windows MSIX file virtualization: Lucy launched as a child of a
    packaged app such as the Claude desktop app has her AppData writes sent to `...\\Packages\\<pkg>\\LocalCache\\Local`)?
    None = no redirect (or no AppData). Else `{"nominal_root", "actual_root", "msix"}` for her own space `Lucy`.
    Probed once per process with a throw-away folder directly under `%LOCALAPPDATA%` (never inside her own space)."""
    if _VIRT["done"] and not refresh:
        return _VIRT["info"]
    info = None
    probe = None
    try:
        la = local_appdata()
        probe = la / f"_lucy_probe_{os.getpid()}"
        probe.mkdir(parents=True, exist_ok=True)
        f = probe / "p.txt"
        f.write_text("x", encoding="utf-8")
        real = os.path.realpath(str(f))
        if os.path.normcase(real) != os.path.normcase(str(f)):
            actual_la = os.path.dirname(os.path.dirname(real))
            info = {"nominal_root": str(la / "Lucy"), "actual_root": os.path.join(actual_la, "Lucy"),
                    "msix": devirtualize(real) == os.path.normcase(os.path.normpath(str(f)))}
    except (OSError, ImportError):
        info = None
    finally:
        if probe is not None:
            shutil.rmtree(probe, ignore_errors=True)
    _VIRT["done"], _VIRT["info"] = True, info
    return info


def virtualization_line() -> str:
    """One Turkish fact line for Lucy's context ("" when nothing is redirected)."""
    v = file_virtualization()
    if not v:
        return ""
    return (f"kendi alanın şu an yönlendirilmiş bir konumda: {v['actual_root']} (görünen yol {v['nominal_root']}); "
            "süreç paketli bir uygulamanın altından başlatıldı, dosyalar normal klasörde değil o konumda duruyor")


def automated_tag() -> str:
    """`auto:<run>` while an isolated root is set (log lines of automated runs are tagged), else ""."""
    r = isolated_root()
    if r is None:
        return ""
    name = r.parent.name if r.name.lower() == "data" and r.parent.name else r.name
    return f"auto:{name or 'run'}"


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
    """`env` ayarlıysa onu, izole kökte `<root>/data/<name>`'i, Lucy'nin sürecindeyse `data/<name>`'i, değilse süreç
    başına geçici bir yolu döndürür."""
    val = os.getenv(env)
    if val:
        return Path(val)
    if isolated_root() is not None:
        return data_base() / name
    if real_data():
        return BASE_DIR / "data" / name
    d = _pid_dir()
    if d not in _MADE_DIRS:   # mkdir once per dir: data_file() sits on hot paths (preferences.get per config read)
        d.mkdir(parents=True, exist_ok=True)
        _MADE_DIRS.add(d)
    return d / name


def env_set(name: str) -> bool:
    """Is the isolation switch `name` set (non-empty)? For the test-isolation switches that are not settings
    (`core/metrics` ledger ownership); real settings go through `core/config`."""
    return bool(os.getenv(name))


def log_dir() -> Path:
    """Where the logs go. `JARVIS_LOG_DIR` if set (run_all gives each test its own); Lucy's own run (or an isolated
    automated run, whose lines are tagged) -> the repo's `logs/`; anything else (a test run alone, a tool, `python -c`)
    -> a per-process scratch dir, so nothing but Lucy can ever write into the real logs (2026-11-29: tests had left
    "beyin çöktü" / "patladı" lines in them). Same rule as `data_file`."""
    v = os.getenv("JARVIS_LOG_DIR")
    if v:
        return Path(v)
    if isolated_root() is not None or real_data():
        return BASE_DIR / "logs"
    return _pid_dir() / "logs"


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
