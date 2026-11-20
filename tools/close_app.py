"""Uygulama/pencere kapatma aracı — R1 "geri alınabilir yerel işlem" (ADR-030; ARCHITECTURE §5.2).

Önceden pencere kapatmak için ayrı araç yoktu; model `run_powershell Stop-Process -Force` yazıyor, bu da
R2 (süreç öldürme) onayına düşüyordu → Eray "Operayı kapatır mısın?" deyince Lucy onay istedi
(canlı test 2026-11-18). Bu araç:

- pencereyi başlığından ya da süreç adından bulur,
- önce NAZİKÇE kapatır (`WM_CLOSE`; uygulama kaydetme sorusu sorabilir — veri kaybı yok),
- kapanmadıysa ve `force` istendiyse yalnız zorlamasız `taskkill /IM` dener,
- SONUCU DOĞRULAR (ilke 11: komut başarı kanıtı değildir): pencere gerçekten gitti mi?
- Lucy'nin kendi pencereleri ve sistem süreçleri asla kapatılmaz.

Dönüş metni modelin dürüst konuşması içindir: "KAPANDI (doğrulandı)" / "DOĞRULANAMADI" / "BULUNAMADI".
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

from tools.window_state import OWN_TITLE_RE  # Lucy'nin kendi pencereleri: tek kaynak (Dilim 0)

PROTECTED_PROCS = {
    "explorer.exe", "svchost.exe", "csrss.exe", "winlogon.exe", "dwm.exe", "lsass.exe", "services.exe",
    "smss.exe", "wininit.exe", "system", "taskmgr.exe", "searchhost.exe", "startmenuexperiencehost.exe",
    "shellexperiencehost.exe", "textinputhost.exe", "sihost.exe", "ctfmon.exe",
}
VERIFY_SEC = 3.0
_WM_CLOSE = 0x0010

# Konuşma dilindeki adlar → süreç adı ipucu (başlıkta geçmeyebilir).
ALIASES = {
    "opera": ("opera",), "opera gx": ("opera",), "chrome": ("chrome",), "google chrome": ("chrome",),
    "edge": ("msedge",), "firefox": ("firefox",), "spotify": ("spotify",), "discord": ("discord",),
    "not defteri": ("notepad",), "notepad": ("notepad",), "hesap makinesi": ("calculatorapp", "calc"),
    "vs code": ("code",), "vscode": ("code",), "visual studio code": ("code",), "steam": ("steam",),
    "word": ("winword",), "excel": ("excel",), "powerpoint": ("powerpnt",), "telegram": ("telegram",),
    "whatsapp": ("whatsapp",), "vlc": ("vlc",), "dosya gezgini": ("explorer",),
}


def _fold(s: str) -> str:
    return str(s or "").replace("İ", "i").replace("I", "ı").casefold().strip()


def _proc_name(hwnd: int) -> tuple[int, str]:
    if sys.platform != "win32":
        return 0, ""
    import ctypes
    from ctypes import wintypes

    pid = wintypes.DWORD(0)
    ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    try:
        import psutil

        return int(pid.value), psutil.Process(int(pid.value)).name().lower()
    except Exception:  # noqa: BLE001 — süreç o an kapanmış / erişim yok: adsız say
        return int(pid.value), ""


def _own_hwnds() -> set:
    try:
        from body import pet_windows

        return set(pet_windows.get_own_hwnds())
    except ImportError:
        return set()


def find_windows(target: str) -> list[tuple[int, str, str]]:
    """(hwnd, başlık, süreç) — hedefe uyan, kapatılabilir pencereler."""
    from tools.window_state import list_windows

    want = _fold(target)
    if not want:
        return []
    hints = ALIASES.get(want, ())
    own = _own_hwnds()
    me = os.getpid()
    by_proc, by_title = [], []
    for hwnd, title in list_windows().items():
        if hwnd in own or OWN_TITLE_RE.search(title or ""):
            continue
        pid, proc = _proc_name(hwnd)
        if pid == me or proc in PROTECTED_PROCS:
            continue
        stem = proc[:-4] if proc.endswith(".exe") else proc
        if stem and (stem == want or stem in hints or stem.replace("64", "") == want):
            by_proc.append((hwnd, title, proc))
        elif want in _fold(title):
            by_title.append((hwnd, title, proc))
    # Süreç adı eşleşmesi önceliklidir ("opera" → Opera'nın pencereleri; başlığında "opera" geçen
    # bir Not Defteri dosyası değil).
    return by_proc or by_title


def _alive(hwnd: int) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.user32.IsWindow(hwnd)) and bool(ctypes.windll.user32.IsWindowVisible(hwnd))


def close_app(target: str, force: bool = False) -> str:
    """Kullanıcının istediği uygulamayı/pencereyi kapat ve doğrula."""
    wins = find_windows(target)
    if not wins:
        return f"BULUNAMADI: '{target}' adında açık bir pencere görmedim (Lucy'nin kendi penceresi ve sistem süreçleri hariç)."
    if sys.platform != "win32":
        return "DOĞRULANAMADI: yalnız Windows'ta çalışır."
    import ctypes

    for hwnd, _t, _p in wins:
        ctypes.windll.user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
    deadline = time.monotonic() + VERIFY_SEC
    left = list(wins)
    while left and time.monotonic() < deadline:
        time.sleep(0.15)
        left = [w for w in left if _alive(w[0])]
    if left and force:
        for proc in sorted({p for _h, _t, p in left if p}):
            subprocess.run(["taskkill", "/IM", proc], capture_output=True, timeout=8, check=False)
        time.sleep(1.0)
        left = [w for w in left if _alive(w[0])]
    closed = len(wins) - len(left)
    names = ", ".join(sorted({t[:40] for _h, t, _p in wins}))[:160]
    if not left:
        return f"KAPANDI (doğrulandı): {closed} pencere — {names}"
    still = ", ".join(t[:40] for _h, t, _p in left)[:160]
    return (f"DOĞRULANAMADI: {closed}/{len(wins)} pencere kapandı; hâlâ açık: {still}. "
            "Uygulama kaydetme sorusu soruyor olabilir; 'kapandı' deme, Eray'a durumu söyle.")
