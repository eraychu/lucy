"""PC page round 2: removing a mark, the sleep button's state + request through the voice loop's own authority, where
her body was last seen (persisted, resumed at start, fail open), the Windows start-up shortcut (temp folder only),
and the desktop pet without its test drawer."""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_pc2_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_ERAY_MARKS_FILE"] = str(TMP / "eray_marks.jsonl")
os.environ["JARVIS_BODY_PLACE_FILE"] = str(TMP / "body_place.json")

os.environ["JARVIS_API_TOKEN"] = "tok-6m-admin-test-0123456789"   # 6m: state-changing /api/admin|pc routes need the token
from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from core import autostart, body_views as BV, listening  # noqa: E402
from core.mind import eray_marks  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def marks(c):
    eray_marks.add("merhaba Eray", "yapay", note="kalıp")
    check(eray_marks.latest_by_line().get("merhaba Eray", {}).get("isaret") == "yapay", "marked")
    check("merhaba Eray" in eray_marks.prompt_section(now=1e10), "she reads the mark")
    r = c.post("/api/admin/lines/unmark", json={"soz": "merhaba Eray"})
    check(r.status_code == 200 and r.json()["ok"], "unmark route")
    check("merhaba Eray" not in eray_marks.latest_by_line(), "removed: no mark on the line")
    check("merhaba Eray" not in eray_marks.prompt_section(now=1e10), "she no longer reads it")
    rows = [json.loads(x) for x in Path(os.environ["JARVIS_ERAY_MARKS_FILE"]).read_text(encoding="utf-8").splitlines()]
    check([x["isaret"] for x in rows] == ["yapay", eray_marks.KALDIR], "append-only: a removal record")
    eray_marks.add("merhaba Eray", "iyi")
    check(eray_marks.latest_by_line()["merhaba Eray"]["isaret"] == "iyi", "a new mark after removal stands")
    check(c.post("/api/admin/lines/unmark", json={}).status_code == 400, "soz required")


def sleep_button(c):
    listening.reset_for_tests()
    r = c.post("/api/lucy/listening", json={"uyu": True}).json()
    check(not r["ok"] and c.get("/api/lucy/listening").json()["uyuyor"] is None, "no voice loop: honest, no request")
    listening.note(False, now=100.0)
    check(c.post("/api/lucy/listening", json={"uyu": True}).json()["ok"], "request accepted")
    st = c.get("/api/lucy/listening").json()
    check(st["uyuyor"] is False and st["bekleyen"] is True, "state stays the loop's until it applies the request")
    check(listening.take() is True and listening.take() is None, "the loop takes it once")
    listening.note(True, now=101.0)
    check(c.get("/api/lucy/listening").json()["uyuyor"] is True, "the loop's new state is shown")
    check(c.post("/api/lucy/listening", json={"uyu": "evet"}).status_code == 400, "bool only")
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("_listening.take()" in src and "_listening.note(not active_chat)" in src, "the voice loop is wired")
    listening.reset_for_tests()


def last_place():
    BV.reset_for_tests()
    BV.install_for_tests(lambda cmd: None)
    t = 1000.0
    check(BV.last_place() == "masaustu", "nothing written: desktop")
    BV.report("w", "web", True, t)
    check(BV.last_place() == "web", "PC page shows her: remembered")
    BV.gone("w", t + 1)        # Lucy shutting down drops the socket: not a page report
    check(BV.last_place() == "web", "a dropped socket does not rewrite the place")
    opened = []
    BV.reset_for_tests()
    check(BV.resume_page(lambda: opened.append(1), t + 2) and opened == [1], "next start: the PC page is opened")
    BV.report("w2", "web", True, t + 3)
    check(not BV.resume_page(lambda: opened.append(2), t + 3), "a page already back: none opened")
    BV.report("w2", "web", False, t + 4)
    check(BV.last_place() == "masaustu", "the page hid her (tab closed): desktop next time")
    BV.report("p", "telefon", True, t + 5)
    check(BV.last_place() == "masaustu", "phone page: start on the desktop")
    check(not BV.resume_page(lambda: opened.append(3), t + 6) and opened == [1], "desktop: nothing opened")
    Path(os.environ["JARVIS_BODY_PLACE_FILE"]).write_text("{bozuk", encoding="utf-8")
    check(BV.last_place() == "masaustu", "unreadable: fail open")
    BV.reset_for_tests()


def startup_shortcut(c):
    folder = TMP / "Startup"
    check(not autostart.enabled(folder), "off by default")
    r = autostart.set_enabled(True, folder)
    check(r["ok"] and (folder / autostart.LNK_NAME).exists(), f"shortcut made in the given folder: {r}")
    r = autostart.set_enabled(False, folder)
    check(r["ok"] and not (folder / autostart.LNK_NAME).exists(), "shortcut removed")
    with patch.object(autostart, "startup_dir", lambda: folder):
        check(c.get("/api/pc/autostart").json() == {"enabled": False}, "route reads it")
        check(c.post("/api/pc/autostart", json={"on": True}).json()["enabled"], "route switches it on")
        check(not c.post("/api/pc/autostart", json={"on": False}).json()["enabled"], "and off")
        check(c.post("/api/pc/autostart", json={}).status_code == 400, "bool only")
    check(str(autostart.startup_dir()).endswith(os.path.join("Programs", "Startup")), "the per-user Startup folder")


def desktop_without_test_drawer():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    check("createDebugPanel(" not in html, "the desktop pet has no '⚙ Test' drawer")
    pc = (ROOT / "frontend" / "js" / "pc.js").read_text(encoding="utf-8")
    check("createDebugPanel" in pc, "the drawer lives in the PC page's developer tab")


def view_kinds(c):
    """Round 3 contract: only /pc on this machine takes her body; /mobile on this PC is a mirror like the phone."""
    BV.reset_for_tests()
    BV.install_for_tests(lambda cmd: None)
    with c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "view", "kind": "web", "visible": True})
        role = None
        for _ in range(8):
            m = ws.receive_json()
            if m.get("type") == "view_role":
                role = m
                break
        check(role is not None and role["lead"] is False, "/mobile on this PC: a mirror, never the lead")
        check(not BV.desktop_hidden() and [v["tur"] for v in BV._S["views"].values()] == ["telefon"],
              "/mobile on this PC: desktop stays")
    with c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "view", "kind": "pc", "visible": True})
        for _ in range(8):
            if ws.receive_json().get("type") == "view_role":
                break
        check([v["tur"] for v in BV._S["views"].values()] == ["web"] and BV.desktop_hidden(), "/pc takes the body")
    BV.reset_for_tests()
    Path(os.environ["JARVIS_BODY_PLACE_FILE"]).unlink(missing_ok=True)


def main():
    c = TestClient(server.app, headers={"x-jarvis-token": os.environ["JARVIS_API_TOKEN"]})
    view_kinds(c)
    marks(c)
    sleep_button(c)
    last_place()
    startup_shortcut(c)
    desktop_without_test_drawer()
    print(f"PC ROUND 2 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
