"""Where a window Lucy opens herself lands: Eray's standing request `desk.home_monitor` (a request, ADR-073).

`desk.home_monitor` (core/config.py, prefs-backed, 0 = no wish): the 1-based monitor number as `window_control` / `see_screen`
name them. Two small hands, nothing decided here beyond Eray's own request:
- `placed_line(hwnd, title)`: a window Lucy just opened and VERIFIED is moved there with the existing
  `window_control to_monitor` hand (size kept when it fits, maximized windows restored, moved, maximized again);
  returns the fact line to append to the open result ("" = nothing was asked / nothing moved).
- `browser_launch_args()`: the position argument for her own automation browser's launch (same monitor).
A window that already existed is never passed in (the callers only call this for a NEW window).
"""
from __future__ import annotations

from core.jarvis_log import swallowed as _swallowed


# ----------------------------------------------------------------------------- launching while a protected game runs
# A launch is not input and stays WANTED while Eray plays (a video / a job on the other monitor); the HARD LIMIT is only
# that it must not take the foreground from the game: no SetForegroundWindow / activation by Lucy, the window is asked to
# show WITHOUT activation, and what happened to the foreground is read back and told (never guessed).
SW_SHOWNOACTIVATE = 4


def quiet_launch(fresh: bool = True) -> bool:
    """True while a kernel-anti-cheat-protected game is running (unreadable = False, like the sensor itself)."""
    try:
        from perception import anticheat

        return bool(anticheat.protected_game(fresh))
    except Exception:  # noqa: BLE001 — the sensor never blocks on a read failure
        _swallowed()
        return False


def startfile_kwargs(quiet: bool | None = None) -> dict:
    """Extra `os.startfile` arguments: `show_cmd=SW_SHOWNOACTIVATE` while a protected game runs, else none (so an ordinary
    launch is exactly what it always was). The app may still ignore the hint; `focus_note` tells what really happened."""
    return {"show_cmd": SW_SHOWNOACTIVATE} if (quiet_launch() if quiet is None else quiet) else {}


def popen_kwargs(quiet: bool | None = None) -> dict:
    """Extra `subprocess.Popen` arguments: STARTUPINFO wShowWindow=SW_SHOWNOACTIVATE while a protected game runs."""
    if not (quiet_launch() if quiet is None else quiet):
        return {}
    try:
        import subprocess

        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = SW_SHOWNOACTIVATE
        return {"startupinfo": si}
    except AttributeError:   # not Windows: nothing to pass
        return {}


def foreground_before(quiet: bool) -> str | None:
    """The foreground window title before a quiet launch; None when the launch is not quiet (no note will be added)."""
    if not quiet:
        return None
    try:
        from tools.window_state import foreground_title

        return foreground_title() or ""
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""


def focus_note(before: str | None, settle: float = 0.0) -> str:
    """The honest sentence for a quiet launch: did the foreground stay where it was? "" when the launch was not quiet."""
    if before is None:
        return ""
    if settle > 0:
        import time

        time.sleep(settle)
    try:
        from tools.window_state import foreground_title

        now = foreground_title() or ""
    except Exception:  # noqa: BLE001
        _swallowed()
        now = ""
    if not before or not now:
        return (" Korumalı oyun açık: pencere etkinleştirmeden istendi, öne getirmedim; odağın oyunda kalıp kalmadığı "
                "okunamadı (DOĞRULANAMADI), 'oyun odakta' deme.")
    if now == before:
        return " Korumalı oyun açık: pencere etkinleştirmeden istendi, öne getirmedim; öndeki pencere değişmedi (doğrulandı)."
    return (f" ODAK DEĞİŞTİ: korumalı oyun açıkken öndeki pencere «{now[:80]}» oldu (önce «{before[:80]}»). Geri almadım "
            "(öne getirme/girdi oyun açıkken yasak); Eray'a söyle, 'oyunu bölmedim' deme.")


def home_monitor() -> int:
    """Eray's wish: monitor number (1-based), 0 = none or not an existing monitor."""
    try:
        from core import config

        n = int(config.get("desk.home_monitor") or 0)
    except (ImportError, KeyError, TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def _rows() -> list:
    from tools import desk_control

    return desk_control._monitor_rows()


def _existing(n: int):
    """(index, monitor rect, work rect, primary, side) of monitor `n`, or None."""
    return next((r for r in _rows() if r[0] == n), None)


def placed_line(hwnd, title: str = "") -> str:
    n = home_monitor()
    if not n or not hwnd:
        return ""
    try:
        from tools import desk_control

        if _existing(n) is None:
            return ""
        if desk_control._monitor_of(desk_control.OPS.rect(hwnd)) == n:
            return ""
        res = desk_control._to_monitor({"window": int(hwnd), "monitor": n}, "to_monitor")
    except Exception:  # noqa: BLE001 - a placement is never worth failing the open
        _swallowed()
        return ""
    res = str(res)
    if res.startswith("YERLEŞTİ"):
        return f" Pencere MON {n} monitörüne kondu (Eray çoğunlukla orayı kullanmanı istedi; doğrulandı)."
    if res.startswith("ZATEN ORADA"):
        return ""
    return f" Pencere MON {n} monitörüne taşınamadı ({res.splitlines()[0][:160]}); olduğu yerde."


def browser_launch_args() -> list:
    """`--window-position=x,y` at the top-left of the home monitor's work area; [] when no wish / no such monitor."""
    n = home_monitor()
    if not n:
        return []
    try:
        row = _existing(n)
    except Exception:  # noqa: BLE001
        _swallowed()
        return []
    if row is None:
        return []
    work = row[2]
    return [f"--window-position={int(work[0])},{int(work[1])}"]
