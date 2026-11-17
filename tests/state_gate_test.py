"""StateManager kapılarının gerçek tüketicilere bağlandığını doğrular.

Çalıştırma: python tests\\state_gate_test.py
"""
from __future__ import annotations

import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import run_jarvis3d as rj
from core import state_manager as sm
from core import watch_react

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class RoamStub:
    def __init__(self):
        self._roam_next = 0.0
        self._dragging = False
        self._dropping = False
        self._walk_target = None
        self._sitting = None
        self._depth = 1.0
        self._depth_target = 1.0
        self._pose = "standing"
        self.cmds: list[dict] = []

    def enqueue(self, cmd):
        self.cmds.append(cmd)
        return True


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="lucy_gate_"))
    old_path, old_state = sm.STATE_PATH, sm._STATE
    sm.STATE_PATH = tmp / "lucy_state.json"
    sm._STATE = None
    try:
        sm.reset()
        pet = RoamStub()
        pet._maybe_roam = types.MethodType(rj.DesktopPetWindow._maybe_roam, pet)

        sm.set_modes(autonomous_movement=False)
        pet._roam_next = 0.0
        pet._maybe_roam()
        check("roam: state kapalı -> komut yok", pet.cmds == [], str(pet.cmds))

        sm.set_modes(autonomous_movement=True)
        pet._roam_next = 0.0
        pet._maybe_roam()
        check("roam: state açık -> komut var", len(pet.cmds) == 1, str(pet.cmds))

        pet._pose = "lying_side"
        pet._roam_next = 0.0
        pet._maybe_roam()
        check("roam: posture -> komut yok", len(pet.cmds) == 1, str(pet.cmds))

        # watch_react: state kapalıyken hiç yorum üretmemeli
        watch_react.set_handler(lambda text: True)
        watch_react._state["last"] = 0.0
        watch_react._state["times"].clear()
        watch_react._state["chat_until"] = 0.0
        sm.set_modes(screen_comments=False)
        out = watch_react.maybe_react("ekranda yeni bir sahne var", prev="", diff=0.5)
        check("watch_react: state kapalı -> None", out is None, str(out))
        check("watch_react: skipped state_locked", watch_react.status().get("skipped") == "state_locked", str(watch_react.status()))
    finally:
        sm.STATE_PATH, sm._STATE = old_path, old_state

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM STATE GATE TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
