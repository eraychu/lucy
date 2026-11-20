"""Faz 2 kıskançlık / ilgi açlığı testleri (pencere listesi enjekte edilir).

Çalıştırma: python tests\\jealousy_test.py
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from soul import jealousy_guard
from soul import mood
from core import self_state
from core import state_manager as sm

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    # Bu dosya eski tarama yolunu (60 sn tarama, 5 dk bekleme) sınar: canlilik.v1 kapalı sabitlenir. Bayrak açık yol
    # (rakip YZ → kıskançlık dürtüsü → modelden söz) tests/artificiality_test.py'de.
    import os

    os.environ["JARVIS_CANLILIK_V1"] = "0"
    tmp = Path(tempfile.mkdtemp(prefix="lucy_jealousy_"))
    old_mood_path, old_mood_state, old_mood_sp = mood.MOOD_PATH, mood._STATE, mood._STATE_PATH
    old_sm_path, old_sm_state = sm.STATE_PATH, sm._STATE
    old_self_state = self_state.STATE_PATH
    mood.MOOD_PATH = tmp / "mood.json"
    mood._STATE = None
    mood._STATE_PATH = None
    sm.STATE_PATH = tmp / "lucy_state.json"
    sm._STATE = None
    self_state.STATE_PATH = tmp / "character_state.json"
    try:
        # --- 1) Pencere başlığı algılama ---
        check("AI pencere: ChatGPT", jealousy_guard.detect_ai_window(["ChatGPT — Google Chrome"]) is not None)
        check("AI pencere: Claude", jealousy_guard.detect_ai_window(["Claude - Opera"]) is not None)
        check("AI pencere: Character.AI", jealousy_guard.detect_ai_window(["Character.AI"]) is not None)
        check("AI pencere değil: Notepad", jealousy_guard.detect_ai_window(["Notepad", "Spotify"]) is None)
        check("AI pencere değil: boş", jealousy_guard.detect_ai_window([]) is None)

        # --- 2) AI penceresi tetiği + cooldown ---
        # İzin core.mind.initiative'den gelir; test makinenin gerçek ön plan penceresinden bağımsız olsun.
        from unittest.mock import patch as _patch
        from core.mind import initiative as _ini
        _allow = _patch.object(_ini, "allows_speech", lambda intent, ctx=None: (True, "test"))
        _allow.start()
        mood.reset()
        sm.reset()
        jealousy_guard.reset()
        now = time.time()
        h0 = float(mood.emotion_axes()["hurt"])
        with _patch.object(jealousy_guard, "_emit", lambda payload: None):
            event = jealousy_guard.check(window_titles=["ChatGPT — Chrome"], now=now)
        check("AI penceresi tetikledi", isinstance(event, dict) and event.get("trigger") == "ai_window", str(event))
        check("hazır kıskançlık repliği yok (söz modelden)", bool(event) and not event.get("text"), str(event))
        check("kıskançlık kırgınlık ekledi", float(mood.emotion_axes()["hurt"]) > h0)
        again = jealousy_guard.check(window_titles=["ChatGPT — Chrome"], now=now + 5)
        check("cooldown: hemen tekrar yok", again is None, str(again))

        # --- 3) İnisiyatif izin vermezse (ör. kullanıcı görüşmede / rica) susar ---
        mood.reset()
        sm.reset()
        jealousy_guard.reset()
        mood.set_jealousy_cooldown(0)
        with _patch.object(_ini, "allows_speech", lambda intent, ctx=None: (False, "test: görüşme")):
            event2 = jealousy_guard.check(window_titles=["ChatGPT — Chrome"], now=time.time())
        check("izin yok: sessiz", event2 is None, str(event2))

        # --- 4) İlgisizlik artık sabit süreyle tetiklenmez (sıkılma → initiative 'callout') ---
        mood.reset()
        sm.reset()
        jealousy_guard.reset()
        now = time.time()
        mood.set_jealousy_cooldown(0)
        jealousy_guard.mark_activity(now - 3 * 3600)
        event3 = jealousy_guard.check(window_titles=["Notepad"], now=now)
        check("ilgisizlik: sabit süreli sitem yok", event3 is None, str(event3))

        # --- 5) Taze etkileşimde sitem yok ---
        mood.reset()
        jealousy_guard.reset()
        mood.set_jealousy_cooldown(0)
        jealousy_guard.mark_activity(time.time())
        check("taze etkileşim: sitem yok",
              jealousy_guard.check(window_titles=["Notepad"], now=time.time()) is None)

        # --- 6) Tarama sıklığı koruması ---
        jealousy_guard.reset()
        check("scan: ilk çağrı", jealousy_guard.should_scan(time.time()) is True)
        check("scan: hemen ikinci çağrı engelli", jealousy_guard.should_scan(time.time() + 1) is False)
    finally:
        try:
            _allow.stop()
        except Exception:
            pass
        mood.MOOD_PATH, mood._STATE, mood._STATE_PATH = old_mood_path, old_mood_state, old_mood_sp
        sm.STATE_PATH, sm._STATE = old_sm_path, old_sm_state
        self_state.STATE_PATH = old_self_state

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM KISKANÇLIK TESTLERİ GEÇTİ ({len(RESULTS) - len(FAILS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
