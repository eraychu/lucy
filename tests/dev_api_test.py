"""Dev console `/api/debug/act`: off (404) without JARVIS_DEV_API, local+guarded like /api/command, body-only dispatch."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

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


MONS = [{"index": 1, "x": 0, "y": 0, "w": 1920, "h": 1040}, {"index": 0, "x": 1920, "y": 0, "w": 1920, "h": 1040}]


def test_disabled_and_guards() -> None:
    from fastapi.testclient import TestClient

    import server
    from core import api_auth

    check("flag default off at import", server.DEV_API is (os.environ.get("JARVIS_DEV_API") == "1"))
    c = TestClient(server.app)
    with patch.object(server, "DEV_API", False):
        r = c.post("/api/debug/act", json={"action": "state"})
        check("flag off -> 404", r.status_code == 404, str(r.status_code))
    with patch.object(server, "DEV_API", True):
        r = c.post("/api/debug/act", json={"action": "state"}, headers={"origin": "https://evil.example"})
        check("foreign Origin -> 403 (same guard as /api/command)", r.status_code == 403, str(r.status_code))
        with patch.object(api_auth, "LOCAL_HOSTS", frozenset()):
            r = c.post("/api/debug/act", json={"action": "state"})
            check("non-local without token -> 401", r.status_code == 401, str(r.status_code))
            r = c.post("/api/debug/act", json={"action": "state"}, headers={api_auth.HEADER: api_auth.token()})
            check("non-local even with token -> 404 (local only)", r.status_code == 404, str(r.status_code))
        r = c.post("/api/debug/act", content="[1]", headers={"content-type": "application/json"})
        check("non-object body -> 400", r.status_code == 400, str(r.status_code))


def test_dispatch() -> None:
    from fastapi.testclient import TestClient

    import jarvis_bridge
    import server

    c = TestClient(server.app)
    spk = MagicMock()
    spk.speak.return_value = True
    with patch.object(server, "DEV_API", True), patch.object(server, "_dev_monitors", lambda: sorted(MONS, key=lambda m: m["x"])), \
            patch.object(jarvis_bridge, "window_command", MagicMock(return_value=True)) as wc, \
            patch.object(jarvis_bridge, "send_action", MagicMock()) as sa, \
            patch.object(server, "debug_speaker", spk):
        r = c.post("/api/debug/act", json={"action": "walk_to", "monitor": "right"}).json()
        check("walk_to right -> centre of right monitor", r["ok"] and wc.call_args[0][0] == {"op": "walk_to", "x": 2880, "source": "user"}, str(r))
        c.post("/api/debug/act", json={"action": "walk_to", "monitor": "left"})
        check("walk_to left", wc.call_args[0][0]["x"] == 960)
        c.post("/api/debug/act", json={"action": "walk_to", "x": 123})
        check("walk_to x", wc.call_args[0][0]["x"] == 123)
        r = c.post("/api/debug/act", json={"action": "stop"}).json()
        check("stop -> window op stop", r["ok"] and wc.call_args[0][0] == {"op": "stop"}, str(r))
        r = c.post("/api/debug/act", json={"action": "walk_to", "monitor": 7}).json()
        check("walk_to bad index -> not ok", r["ok"] is False)
        r = c.post("/api/debug/act", json={"action": "gesture", "name": "wave"}).json()
        check("gesture wave -> send_action", r["ok"] and sa.call_args[0][0] == "wave", str(r))
        r = c.post("/api/debug/act", json={"action": "gesture", "name": "nope"}).json()
        check("unknown gesture lists known names", r["ok"] is False and "wave" in r["detail"])
        r = c.post("/api/debug/act", json={"action": "say", "text": "merhaba"}).json()
        check("say -> speaker.speak (no brain)", r["ok"] and spk.speak.call_args[0][0] == "merhaba", str(r))
        with patch.object(jarvis_bridge, "set_gaze_target", MagicMock(return_value=True)) as sg:
            r = c.post("/api/debug/act", json={"action": "look_at", "x": 1, "y": 2}).json()
            check("look_at -> gaze target owner (why=dev)", r["ok"] and sg.call_args[0][0] == "dev", str(r))
        r = c.post("/api/debug/act", json={"action": "state"}).json()
        check("state returns dict with monitors", r["ok"] and isinstance(r["detail"], dict) and "monitors" in r["detail"], str(r)[:200])
        # C5 V1: watch_start takes the dev API's logical rect (the state().monitors space) and stores it physical.
        from core.mind import body_fiils
        mons15 = [dict(MONS[0], dpr=1.0), dict(MONS[1], dpr=1.5)]
        with patch.object(server, "_dev_monitors", lambda: sorted(mons15, key=lambda m: m["x"])), \
                patch.object(body_fiils, "dev_hedef", MagicMock(side_effect=lambda r, **kw: (
                    None if r is None else {"rect": tuple(r), "fullscreen": kw.get("fullscreen"), "exp": 1.0}))) as dh, \
                patch.object(body_fiils, "yap", MagicMock(return_value=(True, "ok"))) as yp:
            r = c.post("/api/debug/act", json={"action": "watch_start", "rect": [2000, 100, 3000, 700],
                                                "fullscreen": False}).json()
            check("watch_start logical rect -> physical (dpr 1.5 monitor)",
                  r["ok"] and dh.call_args[0][0] == [3000, 150, 4500, 1050] and yp.call_args[0][0] == "yanina_git",
                  str(r))
            c.post("/api/debug/act", json={"action": "watch_start", "rect": [100, 100, 900, 600]})
            check("watch_start on a dpr 1.0 monitor keeps the rect", dh.call_args[0][0] == [100, 100, 900, 600])
            c.post("/api/debug/act", json={"action": "watch_start", "rect": [10, 20, 30, 40], "space": "physical"})
            check("watch_start space=physical passes through", dh.call_args[0][0] == [10, 20, 30, 40])
            r = c.post("/api/debug/act", json={"action": "watch_stop"}).json()
            check("watch_stop clears the dev target", r["ok"] and dh.call_args[0][0] is None, str(r))
        r = c.post("/api/debug/act", json={"action": "rm_rf"}).json()
        check("unknown action -> not ok", r["ok"] is False)


def main() -> int:
    for fn in (test_disabled_and_guards, test_dispatch):
        try:
            fn()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            check(f"{fn.__name__} crashed", False, repr(exc))
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} FAILED.")
        return 1
    print(f"\nDEV API TESTS PASSED ({len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
