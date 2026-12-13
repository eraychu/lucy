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
        pet._initiative_roam = types.MethodType(rj.DesktopPetWindow._initiative_roam, pet)
        from core import posture
        posture.reset_machine()
        check("roam: ayakta -> komut var", pet._initiative_roam() and len(pet.cmds) == 1, str(pet.cmds))
        posture.get_machine().base = "lying_side"
        check("roam: yatarken -> komut yok", not pet._initiative_roam() and len(pet.cmds) == 1, str(pet.cmds))
        posture.reset_machine()
        pet._sitting = {"hwnd": 1}
        check("roam: kenarda otururken -> komut yok", not pet._initiative_roam() and len(pet.cmds) == 1)
        pet._sitting = None
        sm.set_modes(autonomous_movement=False)
        from core.mind import initiative
        ok, why = initiative.allows_motion("roam")
        check("roam: 'yerinde dur' kuralı varken inisiyatif gezinmez", not ok, why)
        sm.set_modes(autonomous_movement=True)

        # watch_react writes no lines of its own (one mind): a scene is only what her eyes saw.
        watch_react.set_handler(lambda text: True)
        check("watch_react: no line-producing path left", not hasattr(watch_react, "maybe_react"))
        check("watch_react: a scene is kept for her snapshot", watch_react.note_scene("ekranda yeni bir sahne var",
                                                                                       diff=0.5)
              and watch_react.last_scene() is not None, str(watch_react.status()))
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
