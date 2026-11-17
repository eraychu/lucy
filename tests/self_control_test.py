"""Deterministik öz-denetim kuralları testleri.

Çalıştırma: python tests\\self_control_test.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from soul import self_control as sc
from core import state_manager as sm

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="lucy_self_control_"))
    old_path = sm.STATE_PATH
    old_state = sm._STATE
    sm.STATE_PATH = tmp / "lucy_state.json"
    sm._STATE = None
    poses: list[str] = []
    old_sync = sc._sync_pose
    sc._sync_pose = lambda pose, source="user", reason="": poses.append(str(pose)) if pose else None
    try:
        sm.reset()

        cases = [
            ("film izliyorum yorum yapma", "screen_off"),
            ("sağa sola yürüme", "roam_off"),
            ("yan yat ve öyle kal", "lie"),
            ("sessiz ol", "quiet"),
            ("devam et", "clear"),
            ("yorum yapabilirsin", "release"),
            ("biraz konuşsana", "release"),
            ("otur ve kal", "sit"),
            ("ayağa kalk", "stand"),
        ]
        for text, kind in cases:
            r = sc.interpret(text)
            check(f"interpret: {text}", bool(r) and r.get("kind") == kind, str(r))

        check("negatif: susadım", sc.interpret("susadım") is None)
        check("negatif: yorum yapmıyorsun", sc.interpret("yorum yapmıyorsun") is None)
        long_text = "bugün çok yoruldum ve bütün gün kod yazdım sonra film izledim ama yorum yapma dedim sana"
        check("negatif: uzun cümle", sc.interpret(long_text) is None)

        from core.mind import initiative
        initiative.reset_for_tests()
        res = sc.apply("film izliyorum yorum yapma")
        r = sm.get().get("restraint") or {}
        check("apply: yorum yapma -> mod değil kısıtlama", bool(res) and r.get("level", 0) >= 0.7
              and sm.get()["modes"]["screen_comments"] is True, str(r))

        res = sc.apply("yan yat ve öyle kal")
        check("apply: lie pose", sm.get()["pose"] == "lying_side", sm.get()["pose"])
        check("apply: lie roam off", sm.can("roam") is False)
        check("apply: pose sync", "lying_side" in poses, str(poses))

        res = sc.apply("devam et")
        check("apply: clear", sm.can("screen_comment") and sm.can("roam") and sm.can("proactive"))
        check("apply: clear pose", sm.get()["pose"] == "standing")

        res = sc.set_behavior_mode(screen_comments=False)
        check("tool: screen off", sm.can("screen_comment") is False)
        res = sc.set_behavior_mode(screen_comments=True, quiet_mode=False)
        check("tool: screen on", sm.can("screen_comment") is True)

        res = sc.apply("sessiz ol")
        check("apply: sus -> kısıtlama (katı sessiz mod yok)",
              (sm.get().get("restraint") or {}).get("level", 0) >= 0.85 and not sm.get()["modes"]["quiet_mode"])
        res = sc.apply("biraz konuşsana")
        check("apply: konuşsana -> kısıtlama kalktı", not (sm.get().get("restraint") or {}).get("level"))
    finally:
        sc._sync_pose = old_sync
        sm.STATE_PATH = old_path
        sm._STATE = old_state

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM SELF-CONTROL TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
