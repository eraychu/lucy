"""Start Lucy with Windows: a shortcut to `jarvisModel.bat` in Eray's own Startup folder (per user, no admin rights, no
registry Run key, no scheduled task). Windows opens it at sign-in exactly like a double-click on the launcher, so she
runs outside any app package. Switched on/off only by Eray's click on his PC page; nothing turns it on by itself.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "jarvisModel.bat"
LNK_NAME = "Lucy.lnk"


def startup_dir() -> Path:
    """The per-user Startup folder (shell:startup)."""
    return Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / \
        "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _lnk(folder: Path | None) -> Path:
    return Path(folder or startup_dir()) / LNK_NAME


def _legacy(folder: Path | None) -> list[Path]:
    """Shortcuts to the same launcher made by hand (e.g. Windows' "jarvisModel.bat - Kısayol.lnk" from a manual
    "send to Startup"): they start Lucy at sign-in just like ours, so the switch must see and own them too."""
    try:
        return [p for p in Path(folder or startup_dir()).glob("jarvisModel*.lnk") if p.name != LNK_NAME]
    except OSError:
        return []


def enabled(folder: Path | None = None) -> bool:
    return _lnk(folder).exists() or bool(_legacy(folder))


def _ps_quote(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def set_enabled(on: bool, folder: Path | None = None) -> dict:
    """Create (on) or remove (off) the shortcut. -> {"ok", "enabled", "detail"}."""
    lnk = _lnk(folder)
    if not on:
        try:
            for p in [lnk] + _legacy(folder):
                p.unlink(missing_ok=True)
        except OSError as exc:
            return {"ok": False, "enabled": enabled(folder), "detail": f"kaldırılamadı: {type(exc).__name__}"}
        return {"ok": True, "enabled": False, "detail": "Windows açılınca Lucy artık kendiliğinden başlamayacak"}
    if _legacy(folder) and not lnk.exists():   # already started at sign-in by a hand-made shortcut: no second one
        return {"ok": True, "enabled": True, "detail": "Windows açılınca Lucy zaten kendiliğinden başlıyor (var olan kısayol)"}
    if not LAUNCHER.exists():
        return {"ok": False, "enabled": False, "detail": "başlatıcı (jarvisModel.bat) bulunamadı"}
    lnk.parent.mkdir(parents=True, exist_ok=True)
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(str(lnk)) + "); "
              "$s.TargetPath = " + _ps_quote(str(LAUNCHER)) + "; "
              "$s.WorkingDirectory = " + _ps_quote(str(ROOT)) + "; "
              "$s.Description = 'Lucy'; $s.Save()")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "enabled": lnk.exists(), "detail": f"kısayol yapılamadı: {type(exc).__name__}"}
    if r.returncode != 0 or not lnk.exists():
        return {"ok": False, "enabled": lnk.exists(), "detail": "kısayol yapılamadı"}
    return {"ok": True, "enabled": True, "detail": "Windows açılınca Lucy kendiliğinden başlayacak"}
