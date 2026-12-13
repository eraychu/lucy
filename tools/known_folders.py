"""Windows'un GERÇEK bilinen klasörleri (Masaüstü, Belgeler, İndirilenler).

Canlı test 2026-11-18: Eray'ın masaüstü OneDrive'a taşınmış (`C:\\Users\\Eraychu\\OneDrive\\Desktop`); Lucy "masaüstü"nü
`Path.home()/"Desktop"` (eski, neredeyse boş klasör) sanıyordu → "api.txt yok" dedi, silme hep boşa gitti.
`SHGetKnownFolderPath` her zaman doğru yeri verir (OneDrive yönlendirmesi, taşınmış klasörler). Yalnız ctypes.
"""
from __future__ import annotations

import os
import sys
import uuid
from functools import lru_cache
from pathlib import Path

FOLDER_IDS = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
}
LEGACY = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads"}
TR_NAMES = {"desktop": "Masaüstü", "documents": "Belgeler", "downloads": "İndirilenler"}


def _shell_known_folder(guid: str) -> str:
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes

    buf = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    out = ctypes.c_wchar_p()
    shell32 = ctypes.WinDLL("shell32")   # private: argtypes must not leak to the process-wide windll.shell32
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE,
                                             ctypes.POINTER(ctypes.c_wchar_p)]
    try:
        if shell32.SHGetKnownFolderPath(ctypes.byref(buf), 0, None, ctypes.byref(out)) != 0:
            return ""
        return str(out.value or "")
    except OSError:
        return ""
    finally:
        if out:
            ctypes.windll.ole32.CoTaskMemFree(out)


@lru_cache(maxsize=8)
def known_folder(name: str) -> Path:
    """'desktop' | 'documents' | 'downloads' → gerçek yol (bulunamazsa ev klasörü altındaki eski ad)."""
    key = str(name or "").lower()
    env = os.getenv(f"JARVIS_KNOWN_{key.upper()}")   # testler için
    if env:
        return Path(env)
    found = _shell_known_folder(FOLDER_IDS.get(key, "")) if key in FOLDER_IDS else ""
    return Path(found) if found else Path.home() / LEGACY.get(key, key)


def remap_legacy(path: Path) -> Path:
    """`C:\\Users\\X\\Desktop\\a.txt` gibi ESKİ konumdaki yol gerçek klasörde varsa oraya çevrilir."""
    try:
        p = Path(path)
        for key, legacy in LEGACY.items():
            old_root = (Path.home() / legacy).resolve()
            real_root = known_folder(key).resolve()
            if old_root == real_root:
                continue
            try:
                rest = p.resolve().relative_to(old_root)
            except ValueError:
                continue
            candidate = real_root / rest
            if not p.exists() and (candidate.exists() or not str(rest) or str(rest) == "."):
                return candidate
        return p
    except OSError:
        return Path(path)


def prompt_line() -> str:
    parts = [f"{TR_NAMES[k]} = {known_folder(k)}" for k in ("desktop", "documents", "downloads")]
    return ("GERÇEK KLASÖRLER (Eray'ın bilgisayarı; eski `C:\\Users\\...\\Desktop` değil): " + "; ".join(parts) + ".")
