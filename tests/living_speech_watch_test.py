"""Living speech wiring: the watch narration and live events pass the moment their line was composed (composed_at,
time.time clock) to the speaker; unknown -> nothing is passed (speaker default). Run: python tests/living_speech_watch_test.py"""
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fails: list[str] = []


def check(ok, name):
    print(("[PASS] " if ok else "[FAIL] ") + name)
    if not ok:
        fails.append(name)


from core import live_voice as LV  # noqa: E402
from core import narration, watch_react  # noqa: E402

# 1) watch_react.deliver: composed_at only to a handler that takes it, only when known
got = {}
watch_react.set_handler(lambda text, composed_at=None: got.update(a=(text, composed_at)) or True)
check(watch_react.deliver("x", composed_at=123.0) and got["a"] == ("x", 123.0), "deliver passes composed_at when known")
watch_react.deliver("y")
check(got["a"] == ("y", None), "deliver: unknown -> handler default")
old = {}
watch_react.set_handler(lambda text: old.update(a=text) or True)
check(watch_react.deliver("z", composed_at=5.0) and old["a"] == "z", "old one-arg handler still works")
watch_react.set_handler(None)

# 2) narration._scene_seen_at: fresh screen-state look wins, else the auto frame, else None
from perception import screen_state  # noqa: E402
from tools import video  # noqa: E402

snap = SimpleNamespace(gorsel=SimpleNamespace(ts=1000.0, page_version=3), page_version=3)
with patch.object(screen_state, "snapshot", lambda: snap):
    check(narration._scene_seen_at() == 1000.0, "scene time = screen-state look ts")
snap2 = SimpleNamespace(gorsel=None, page_version=3)
with patch.object(screen_state, "snapshot", lambda: snap2), \
        patch.dict(video._vision, {"desc": "bir sahne", "at": time.monotonic() - 10.0}):
    t = narration._scene_seen_at()
    check(t is not None and 8.0 < time.time() - t < 14.0, "scene time = auto frame age on the wall clock")
with patch.object(screen_state, "snapshot", lambda: snap2), patch.dict(video._vision, {"desc": "", "at": 0.0}):
    check(narration._scene_seen_at() is None, "no frame -> unknown (None)")

# 3) speak_live_event passes the event moment
calls = []
sp = SimpleNamespace(speak=lambda text, block=False, interrupt=True, **k: calls.append(k))
t_before = time.time()
with patch.object(LV, "generate_live_reaction", lambda *a, **k: "Tamam."):
    LV.speak_live_event(sp, "Eray bir şey istedi.", block=True)
ca = calls[0].get("composed_at") if calls else None
check(ca is not None and t_before <= ca <= time.time(), "speak_live_event passes composed_at (event moment)")

print("FAILED: " + ", ".join(fails) if fails else "LIVING SPEECH WATCH TESTI GECTI")
sys.exit(1 if fails else 0)
