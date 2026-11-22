import ctypes
from core.jarvis_log import swallowed as _swallowed
import threading
import time
from pathlib import Path

KILL_EVENT = threading.Event()
_KILL_GEN = [0]   # her acil durdurmada artar: soru açıkken basılıp sonra sıfırlansa da geç "evet" yakalanır (R13-3)
_MONITOR_STARTED = False

BLOCKED_PATH_FRAGMENTS = (
    "\\windows\\", "/windows/",
    "\\program files", "/program files",
    "\\.ssh\\", "/.ssh/",
    "\\appdata\\local\\google\\chrome\\user data",
    "\\appdata\\roaming\\mozilla\\firefox\\profiles",
)


def is_killed() -> bool:
    return KILL_EVENT.is_set()


def kill_generation() -> int:
    return _KILL_GEN[0]


def reset_kill_switch():
    KILL_EVENT.clear()


def trigger_kill_switch(reason: str = "Ctrl+Alt+Space"):
    if not KILL_EVENT.is_set():
        _KILL_GEN[0] += 1
        KILL_EVENT.set()
        print(f"\n[ACİL KILL-SWITCH AKTİF - {reason}] Tüm otonom eylemler ve konuşma donduruldu!")
        _stop_process_trees(reason)


def _stop_process_trees(reason: str) -> None:
    """T5: the kill switch also ends every process tree Lucy started (proc_handles jobs + task_engine trees).
    Runs off the caller's thread: the hotkey poller must stay responsive while trees are terminated."""
    def _run():
        try:
            from core import proc_handles

            proc_handles.stop_all(f"acil durdurma ({reason})")
        except Exception:  # noqa: BLE001 — kill switch must never raise; the freeze itself already happened
            _swallowed()

    threading.Thread(target=_run, daemon=True, name="killswitch-proc").start()


def check_sandbox_path(target_path: str, write_mode: bool = False) -> tuple[bool, str]:
    if not target_path:
        return True, ""
    low = str(Path(target_path)).casefold().replace("/", "\\")
    for frag in BLOCKED_PATH_FRAGMENTS:
        if frag.replace("/", "\\") in low:
            return False, f"KUM HAVUZU ENGELİ: Sistem/hassas dizine ({target_path}) erişim kısıtlandı."
    return True, ""


def start_global_killswitch(on_trigger=None):
    """Ctrl+Alt+Space basıldığında milisaniyeler içinde tüm ajan eylemlerini dondurur."""
    global _MONITOR_STARTED
    if _MONITOR_STARTED:
        return
    _MONITOR_STARTED = True

    def _poll():
        user32 = ctypes.windll.user32
        VK_CONTROL = 0x11
        VK_MENU = 0x12   # Alt
        VK_SPACE = 0x20
        while True:
            try:
                ctrl = (user32.GetAsyncKeyState(VK_CONTROL) & 0x8000) != 0
                alt = (user32.GetAsyncKeyState(VK_MENU) & 0x8000) != 0
                spc = (user32.GetAsyncKeyState(VK_SPACE) & 0x8000) != 0
                if ctrl and alt and spc:
                    trigger_kill_switch("Ctrl+Alt+Space")
                    if on_trigger:
                        try:
                            on_trigger()
                        except Exception:
                            _swallowed()
                    time.sleep(0.6)
            except Exception:
                _swallowed()
            time.sleep(0.03)

    threading.Thread(target=_poll, daemon=True).start()