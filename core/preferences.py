"""Kullanıcı alışkanlıkları ve tercihleri (küçük, kalıcı JSON).

Amaç: "operadan aç demediğimde Edge açıyor" gibi davranışları düzeltmek.
- Varsayılan tarayıcı: önce kullanıcının açık tercihi, sonra Windows'un varsayılanı.
- Alışkanlık öğrenme: aynı tarayıcı 5 kez kullanılırsa varsayılan yapılır.
- `summary_line()` sistem istemine eklenir; model doğru aracı seçebilsin.

Dosya: data/preferences.json (atomik yazım: önce .tmp, sonra os.replace).
"""
import json
import os
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PATH = BASE_DIR / "data" / "preferences.json"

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
        "react_min_gap_sec": 25,
        "react_max_per_10min": 6,
        "react_max_per_hour": 90,
    },
}

_LOCK = threading.RLock()
_cache = {"sig": None, "data": None}


def _path_sig():
    try:
        st = PATH.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _deep_merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    """Tercihleri döndürür (varsayılanlarla birleşik). Bozuksa varsayılanlar."""
    sig = _path_sig()
    with _LOCK:
        if _cache["data"] is not None and _cache["sig"] == sig:
            return _cache["data"]
        data = {}
        try:
            raw = json.loads(PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = raw
        except Exception:
            data = {}
        merged = _deep_merge(DEFAULTS, data)
        _cache.update(sig=sig, data=merged)
        return merged


def _save(data: dict) -> bool:
    try:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, PATH)
        _cache.update(sig=_path_sig(), data=data)
        return True
    except Exception:
        return False


def get(dotted: str, default=None):
    """`get("browser.default")` / `get("watch.frame_interval_sec")`."""
    node = load()
    for part in str(dotted or "").split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def set(dotted: str, value) -> bool:
    parts = [p for p in str(dotted or "").split(".") if p]
    if not parts:
        return False
    data = load()
    node = data
    for part in parts[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[parts[-1]] = value
    return _save(data)


def reset() -> bool:
    return _save(_deep_merge(DEFAULTS, {}))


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
