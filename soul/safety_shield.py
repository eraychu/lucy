import ctypes
from core.jarvis_log import swallowed as _swallowed
import sys
import threading
import time
from pathlib import Path

KILL_EVENT = threading.Event()
_KILL_GEN = [0]   # her acil durdurmada artar: soru açıkken basılıp sonra sıfırlansa da geç "evet" yakalanır (R13-3)
_MONITOR_STARTED = False

# T4 shield (T6/D9 split): secrets are blocked for reads AND writes; system folders only for writes (write_mode).
# Lucy reads anywhere (spec S5.4 K3: investigating a suspicious process needs System32 reads); on the red-line path
# the write verdict is `red_line`'s (system path = line 1), the legacy path passes write_mode for write tools.
SECRET_PATH_FRAGMENTS = (
    "\\.ssh\\", "/.ssh/",
    "\\appdata\\local\\google\\chrome\\user data",
    "\\appdata\\roaming\\mozilla\\firefox\\profiles",
    # credential stores (threat: a tainted read exfiltrating hashes/cookies/keys; read-anywhere keeps these closed)
    "\\windows\\system32\\config\\",                 # SAM / SECURITY / SYSTEM hives
    "\\appdata\\roaming\\microsoft\\credentials", "\\appdata\\local\\microsoft\\credentials",
    "\\appdata\\roaming\\microsoft\\protect",        # DPAPI master keys
    "\\appdata\\local\\microsoft\\edge\\user data",
    "\\appdata\\roaming\\opera software",
)
SYSTEM_PATH_FRAGMENTS = (
    "\\windows\\", "/windows/",
    "\\program files", "/program files",
)
BLOCKED_PATH_FRAGMENTS = SYSTEM_PATH_FRAGMENTS + SECRET_PATH_FRAGMENTS   # everything a write may not touch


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
        # MM5: every mission stops and a held HAND is released. Trees first (no import delay); the hooks module is
        # only consulted when it is loaded (not loaded = no task engine in this process = nothing to stop).
        hooks = sys.modules.get("core.task_engine.hooks")
        if hooks is not None:
            try:
                hooks.on_kill_switch(reason)
            except Exception:  # noqa: BLE001 — kill switch must never raise; the freeze itself already happened
                _swallowed()

    threading.Thread(target=_run, daemon=True, name="killswitch-proc").start()


def check_sandbox_path(target_path: str, write_mode: bool = False) -> tuple[bool, str]:
    if not target_path:
        return True, ""
    low = str(Path(target_path)).casefold().replace("/", "\\") + "\\"   # the folder itself too ("…\.ssh")
    for frag in SECRET_PATH_FRAGMENTS:
        if frag.replace("/", "\\") in low:
            return False, f"KUM HAVUZU ENGELİ: Hassas dizine ({target_path}) erişim kısıtlandı."
    if write_mode:
        for frag in SYSTEM_PATH_FRAGMENTS:
            if frag.replace("/", "\\") in low:
                return False, f"KUM HAVUZU ENGELİ: Sistem dizinine ({target_path}) yazma kısıtlandı."
    return True, ""


_MIC_HOTKEY_STARTED = False


def start_mic_hotkey():
    """Numpad '+' (VK_ADD) basıldığında Eray'ın mikrofon dinleme anahtarını aç/kapat (kenar tetikli)."""
    global _MIC_HOTKEY_STARTED
    if _MIC_HOTKEY_STARTED:
        return
    _MIC_HOTKEY_STARTED = True

    def _poll():
        user32 = ctypes.windll.user32
        VK_ADD = 0x6B   # Numpad +
        was_down = False
        while True:
            try:
                down = bool(user32.GetAsyncKeyState(VK_ADD) & 0x8000)
                if down and not was_down:
                    try:
                        from core.mic_switch import state as _mic_state, set_off as _mic_set
                        st = _mic_state()
                        now_off = not st["kapali"]
                        _mic_set(now_off, kaynak="hotkey")
                        print(f"\n[MİKROFON] kısayol (Numpad +): {'kapalı' if now_off else 'açık'}")
                    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError):
                        _swallowed()
                    time.sleep(0.25)
                was_down = down
            except (OSError, AttributeError, RuntimeError):
                _swallowed()
            time.sleep(0.03)

    threading.Thread(target=_poll, daemon=True, name="mic-hotkey").start()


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