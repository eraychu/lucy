"""StateManager birim testleri (Qt/LLM/mikrofon gerektirmez).

Çalıştırma: python tests\\state_manager_test.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import state_manager as sm

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="lucy_state_mgr_"))
    old_path = sm.STATE_PATH
    old_state = sm._STATE
    sm.STATE_PATH = tmp / "lucy_state.json"
    sm._STATE = None
    try:
        st = sm.reset()
        check("reset: standing", st["pose"] == "standing", st["pose"])
        check("reset: tüm modlar açık", all(st["modes"][k] for k in ("screen_comments", "autonomous_movement", "proactive_chat", "pet_interactions")))
        check("reset: override yok", st["modes"]["override_lock"] is False)

        st = sm.set_modes(screen_comments=False)
        check("screen off: can false", sm.can("screen_comment") is False)
        check("screen off: reason", sm.reason("screen_comment") == "mode_off:screen_comments", sm.reason("screen_comment"))
        check("screen off: override true", st["modes"]["override_lock"] is True)

        st = sm.set_modes(quiet_mode=True)
        check("quiet: screen kapandı", st["modes"]["screen_comments"] is False)
        check("quiet: proactive kapandı", st["modes"]["proactive_chat"] is False)
        check("quiet: can false", sm.can("proactive") is False)

        st = sm.clear_override()
        check("clear: tümü açık", sm.can("screen_comment") and sm.can("roam") and sm.can("proactive"))
        check("clear: pose standing", st["pose"] == "standing")

        st = sm.apply_rule("yan yat", modes={"autonomous_movement": False}, pose="lying_side", pose_locked=True)
        check("rule: pose lying", st["pose"] == "lying_side", st["pose"])
        check("rule: roam kapalı", sm.can("roam") is False)
        check("rule: metin", st["rule"]["text"] == "yan yat")
        check("rule: pose_locked", st["pose_locked"] is True)

        st = sm.clear_rule()
        check("clear_rule: metin boş", st["rule"]["text"] == "")
        check("clear_rule: roam hâlâ kapalı", sm.can("roam") is False)

        sm.clear_override()
        sm.set_quiet_hours(True, "23:30", "08:00")
        night = datetime(2026, 1, 1, 23, 45).timestamp()
        noon = datetime(2026, 1, 1, 12, 0).timestamp()
        check("quiet hours: gece", sm.in_quiet_hours(night) is True)
        check("quiet hours: gündüz", sm.in_quiet_hours(noon) is False)
        check("quiet hours: can false", sm.can("screen_comment", now=night) is False)
        check("quiet hours: gündüz can true", sm.can("screen_comment", now=noon) is True)
        sm.set_quiet_hours(False)

        seen = []
        unsub = sm.subscribe(lambda s: seen.append(s["rev"]))
        sm.set_pose("sitting")
        unsub()
        sm.set_pose("standing")
        check("subscribe: çağrıldı", len(seen) == 1, str(seen))

        raw = (tmp / "lucy_state.json").read_text(encoding="utf-8")
        check("dosya: geçerli JSON", isinstance(json.loads(raw), dict))
        check("dosya: rev arttı", int(json.loads(raw)["rev"]) >= 2)

        sm.mark_veto("test", 0.9)
        check("veto: used", sm.get()["veto"]["used"] is True)
        sm.reset_veto()
        check("veto: reset", sm.get()["veto"]["used"] is False)
    finally:
        sm.STATE_PATH = old_path
        sm._STATE = old_state

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM STATE MANAGER TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
