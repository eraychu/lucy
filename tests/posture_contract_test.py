"""BasePosture / UpperBody ayrımı ve kilitli fizik dosyalarının sözleşmesi."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    behavior = (ROOT / "frontend/js/behavior.js").read_text(encoding="utf-8")
    move = (ROOT / "frontend/js/vrm/movementController.js").read_text(encoding="utf-8")
    speech = (ROOT / "frontend/js/vrm/speechGesture.js").read_text(encoding="utf-8")
    avatar = (ROOT / "frontend/js/avatar.js").read_text(encoding="utf-8")
    physics = (ROOT / "frontend/js/vrm/physicsStates.js").read_text(encoding="utf-8")
    runner = "".join(p.read_text(encoding="utf-8") for p in [ROOT / "run_jarvis3d.py", *sorted((ROOT / "body").glob("*.py"))])

    check("behavior: clipMode", "setClipMode" in behavior and "this.clipMode" in behavior)
    check("behavior: gait clip modunda kapalı", "if (this.clipMode) return;" in behavior)
    check("behavior: update clip modunda bacak yazmaz", "if (!this.clipMode)" in behavior)
    check("avatar: CLIP_LEGS kaldırıldı", "const CLIP_LEGS" not in avatar)
    check("avatar: ledge_sitting", "'ledge_sitting'" in avatar)
    check("avatar: duruş yalnız otoriteden ({type:'posture'})", "d.type === 'posture'" in avatar)
    check("avatar: lucy_state pozu çizmez", "d.type === 'lucy_state'" not in avatar)
    check("avatar: korumasız {type:'pose'} yok", "d.type === 'pose'" not in avatar)
    check("kabuk: poz kararı PostureMachine'de", "posture.gate(" in runner)
    check("movement: upperMixer", "upperMixer" in move and "playUpperBodyOnce" in move)
    check("movement: alt vücut track filtresi", "stripLowerBodyFromClip" in move)
    check("speechGesture: üst vücut", "playUpperBodyOnce" in speech and "playOnce(url" not in speech)
    check("physics: ledge_sitting posture", "'ledge_sitting'" in physics)
    check("physics: posture landing kapalı", "!POSTURE_POSES.has(this.pose)" in physics)
    check("runner: 20 px histerezis", "LEDGE_HYSTERESIS_PX = 20" in runner)
    check("runner: takip tek drop alanını kullanır", "seat_drop=int(self._ledge_drop)" in runner)
    check("runner: _sitting içinde kopya drop yok", '"drop": int(fit' not in runner)
    check("runner: seat drop px metodu", "_ledge_seat_drop_px" in runner)

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nPOSTURE SÖZLEŞME TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
