"""Kullanıcı alışkanlıkları ve tercihleri (küçük, kalıcı JSON).

Amaç: "operadan aç demediğimde Edge açıyor" gibi davranışları düzeltmek.
- Varsayılan tarayıcı: önce kullanıcının açık tercihi, sonra Windows'un varsayılanı.
- Alışkanlık öğrenme: aynı tarayıcı 5 kez kullanılırsa varsayılan yapılır.
- `summary_line()` sistem istemine eklenir; model doğru aracı seçebilsin.

Dosya: data/preferences.json (git dışı; varsayılanlar kodda). Yol `core.data_paths` kuralıyla çözülür
(`JARVIS_PREFS_FILE`; Lucy'nin süreci dışında geçici dosya). Yazım atomik (`atomic_write_json`).
"""
import copy
import threading
from pathlib import Path

from core.data_paths import atomic_write_json, data_file

BASE_DIR = Path(__file__).resolve().parent.parent
# None = resolve per call through `data_file` (so a CLI's `__main__` can set `JARVIS_REAL_DATA=1` after import);
# tests may assign a fixed path.
PATH: Path | None = None


def _path() -> Path:
    return Path(PATH) if PATH else data_file("JARVIS_PREFS_FILE", "preferences.json")

# 5 kez aynı tarayıcı kullanılırsa "alışkanlık" kabul edilip varsayılan yapılır.
HABIT_THRESHOLD = 5

DISPLAY = {
    "opera-gx": "Opera GX",
    "opera": "Opera",
    "edge": "Edge",
    "chrome": "Chrome",
    "firefox": "Firefox",
}

DEFAULTS = {
    # default="" -> Windows varsayılanı izlenir (os.startfile)
    "browser": {"default": "", "automation": "msedge", "stats": {}},
    # Seslendirme: Fish Audio klonu (Kano). voice_id klon oluşturunca yazılır.
    "tts": {"provider": "fish", "fish_voice_id": "", "fish_state": ""},
    "watch": {
        # AGRESİF/canlı mod: 0,3 sn'de bir fark kontrolü; değişim varsa HEMEN analiz,
        # yoksa en geç 1,5 sn'de tazeleme. Hızlı model (512 px) ~1,45 sn.
        "vision_frames": True,
        # Sistem sesi çalmaya başlayınca izleme kendiliğinden başlasın (mikrofon dinlemesinden bağımsız).
        "auto_start": True,
        "poll_sec": 0.25,
        "frame_interval_sec": 1.0,
        "frame_width": 512,
        "diff_trigger": 0.022,
        "max_frames_per_hour": 1200,
        # Ses patlaması (kahkaha/bağırma/müzik girişi) görüntü değişmese de tepki tetikler.
        "audio_spike": True,
        # Kendiliğinden tepki (canlı ama spam değil)
        "react": True,
    },
}

_LOCK = threading.RLock()
_cache = {"sig": None, "data": None}
# True while the file exists but could not be read (AV / backup lock): `_save` refuses, so a set() never
# overwrites Eray's real prefs (voice-clone id, habits) with defaults + one key. The next access retries.
_unread = {"v": False}
_READ_RETRIES = 3   # engineering: short retries for a transient Windows share lock


def _path_sig():
    p = _path()
    try:
        st = p.stat()
        return (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(p), None)


def _deep_merge(base: dict, extra: dict) -> dict:
    """`base` + `extra`, fully deep-copied: the result never shares a sub-dict with DEFAULTS or the file data."""
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _read_file(p: Path, retries: int = _READ_RETRIES):
    """Raw text, None if missing, or raises OSError after the retries."""
    import time
    for attempt in range(retries):
        try:
            return p.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError:
            if attempt == retries - 1:
                raise
            time.sleep(0.05 * (attempt + 1))
    return None


def _load_locked() -> dict:
    """Cached merged prefs (the live cache — callers inside the lock only, never handed out)."""
    import json
    sig = _path_sig()
    if _cache["data"] is not None and _cache["sig"] == sig:
        return _cache["data"]
    from core import state_schema
    p = _path()
    try:
        raw = _read_file(p, 1 if _unread["v"] else _READ_RETRIES)   # a lasting lock never slows every get()
    except OSError:
        _unread["v"] = True
        return _deep_merge(DEFAULTS, {})   # defaults for readers; not cached, never saved over the file
    data = state_schema.read_json(p, "preferences") if raw is not None else {}
    if not data and raw:
        # read_json returned {} for text we just read: corrupt (read_json kept a .corrupt backup -> saving is
        # safe) or a second, transient read failure (valid non-empty JSON -> stay unread).
        try:
            first = json.loads(raw)
        except ValueError:
            first = None
        if isinstance(first, dict) and first:
            _unread["v"] = True
            return _deep_merge(DEFAULTS, {})
    _unread["v"] = False
    merged = _deep_merge(DEFAULTS, data)
    _cache.update(sig=sig, data=merged)
    return merged


def load() -> dict:
    """Tercihleri döndürür (varsayılanlarla birleşik; bir kopya). Bozuksa varsayılanlar."""
    with _LOCK:
        return copy.deepcopy(_load_locked())


def _save(data: dict, force: bool = False) -> bool:
    """Writes `data` atomically and caches a private copy. Call with `_LOCK` held. Refuses (False) while the
    existing file is unread, unless `force` (reset)."""
    from core import state_schema
    if _unread["v"] and not force:
        return False
    data = copy.deepcopy(data)
    try:
        atomic_write_json(_path(), state_schema.stamp("preferences", data), indent=1)
    except (OSError, TypeError, ValueError):
        return False
    _cache.update(sig=_path_sig(), data=data)
    return True


def get(dotted: str, default=None):
    """`get("browser.default")` / `get("watch.frame_interval_sec")`. Returns a copy for dict/list values."""
    with _LOCK:
        node = _load_locked()
        for part in str(dotted or "").split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return copy.deepcopy(node)


def set(dotted: str, value) -> bool:
    parts = [p for p in str(dotted or "").split(".") if p]
    if not parts:
        return False
    with _LOCK:
        data = load()
        node = data
        for part in parts[:-1]:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
        node[parts[-1]] = copy.deepcopy(value)
        return _save(data)


def reset() -> bool:
    with _LOCK:
        return _save(_deep_merge(DEFAULTS, {}), force=True)


# ------------------------------------------------------------------ tarayıcı
def normalize_browser(value: str) -> str:
    low = (value or "").strip().lower()
    if not low:
        return ""
    # "opera-gx" (tireli) de GX sayılmalı; önce bu kontrol edilmezse "opera"ya düşüyordu.
    if "opera gx" in low or "operagx" in low or "opera-gx" in low:
        return "opera-gx"
    if "opera" in low:
        return "opera"
    if "edge" in low or "msedge" in low:
        return "edge"
    if "chrome" in low:
        return "chrome"
    if "firefox" in low:
        return "firefox"
    return ""


def detect_system_browser() -> str:
    """Windows'un http varsayılan tarayıcısını (ProgId -> ad) tahmin eder."""
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice",
        ) as key:
            progid, _ = winreg.QueryValueEx(key, "ProgId")
    except Exception:
        return ""
    low = str(progid or "").lower()
    for name, token in (("opera-gx", "opera gx"), ("opera", "opera"), ("edge", "msedge"),
                        ("chrome", "chrome"), ("firefox", "firefox")):
        if token in low:
            return name
    return ""


def effective_browser(explicit: str = "") -> str:
    """Açık istek > kullanıcı tercihi > Windows varsayılanı. "" = sistem (os.startfile)."""
    name = normalize_browser(explicit)
    if name:
        return name
    name = normalize_browser(get("browser.default", "") or "")
    if name:
        return name
    return detect_system_browser()


def remember_browser(name: str) -> str:
    """Kullanımı sayar. Alışkanlık eşiği aşılırsa varsayılanı günceller.

    Dönen metin: varsayılan değiştiyse kısa bilgi, aksi halde "".
    """
    name = normalize_browser(name)
    if not name:
        return ""
    with _LOCK:
        data = load()
        stats = data.setdefault("browser", {}).setdefault("stats", {})
        stats[name] = int(stats.get(name, 0) or 0) + 1
        current = normalize_browser(data["browser"].get("default", "") or "")
        learned = ""
        if stats[name] >= HABIT_THRESHOLD and current != name:
            data["browser"]["default"] = name
            learned = f"Bundan sonra varsayılan tarayıcım {DISPLAY.get(name, name)}."
        _save(data)
    return learned


def note_explicit_browser(name: str) -> str:
    """Kullanıcı 'operadan aç' derse tercihi ANINDA günceller (alışkanlık beklemez)."""
    name = normalize_browser(name)
    if not name:
        return ""
    with _LOCK:
        data = load()
        stats = data.setdefault("browser", {}).setdefault("stats", {})
        stats[name] = int(stats.get(name, 0) or 0) + 1
        changed = normalize_browser(data["browser"].get("default", "") or "") != name
        data["browser"]["default"] = name
        _save(data)
    return f"Tamam, bundan sonra {DISPLAY.get(name, name)} kullanacağım." if changed else ""


def summary_line() -> str:
    """Sistem istemine eklenecek tek satır (modelin doğru aracı seçmesi için)."""
    data = load()
    browser = effective_browser()
    label = DISPLAY.get(browser, browser)
    stats = (data.get("browser") or {}).get("stats") or {}
    if not label:
        return ""
    parts = [f"Eray'ın varsayılan tarayıcısı: {label}."]
    top = sorted(((n, int(c or 0)) for n, c in stats.items()), key=lambda x: -x[1])[:2]
    if top:
        parts.append("Tarayıcı alışkanlığı: " + ", ".join(
            f"{DISPLAY.get(n, n)} {c} kez" for n, c in top if c > 0) + ".")
    parts.append("Site/video AÇMAK için `open_target` kullan; `browser_open` yalnızca sayfa içinde işlem gerekiyorsa.")
    return " ".join(parts)
