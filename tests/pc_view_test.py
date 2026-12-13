"""Eray's PC page (/pc): the routes answer, her own space is read only inside its folders, the body switch-off list
moves an entry between "kapali" and "suphe" keeping its reason, and the page reuses the phone page's modules."""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

os.environ["JARVIS_API_TOKEN"] = "tok-6m-admin-test-0123456789"   # 6m: state-changing /api/admin|pc routes need the token
from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from core import own_space, pc_view  # noqa: E402
from core.mind import gesture_catalog  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    c = TestClient(server.app, headers={"x-jarvis-token": os.environ["JARVIS_API_TOKEN"]})
    r = c.get("/pc")
    check(r.status_code == 200 and 'data-page="pc"' in r.text and "/static/js/mobile.js" in r.text, "/pc serves the page")
    check("<style>" not in r.text and "/static/css/lucy.css" in r.text, "the page shares the phone stylesheet")
    html = (ROOT / "frontend" / "mobile.html").read_text(encoding="utf-8")
    check("/static/css/lucy.css" in html and "<style>" not in html, "phone page uses the shared stylesheet")

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        works = base / "Lucy Eserleri"
        diary = base / "Lucy Günlüğü"
        (works / "Lucy - şiir").mkdir(parents=True)
        (works / "Lucy - şiir" / "notlar.md").write_text("bir satır", encoding="utf-8")
        diary.mkdir()
        (diary / "Lucy Günlüğü 2026-11-29.md").write_text("bugün", encoding="utf-8")
        (base / "gizli.txt").write_text("dışarıda", encoding="utf-8")
        with patch.object(own_space, "works_dir", lambda create=False: works), \
                patch.object(own_space, "diary_dir", lambda create=False: diary), \
                patch.object(own_space, "root", lambda: base):
            life = pc_view.life()
            check([g["gun"] for g in life["gunluk"]] == ["2026-11-29"] and life["eserler"][0]["ad"] == "Lucy - şiir",
                  "her diary days and works are listed")
            check(pc_view.read("gunluk", "Lucy Günlüğü 2026-11-29.md")["metin"] == "bugün", "a diary day is read")
            r = pc_view.read("eser", "Lucy - şiir")
            check(r["klasor"] and r["ogeler"][0]["yol"] == "Lucy - şiir/notlar.md", "a work folder lists its files")
            check(pc_view.read("eser", "Lucy - şiir/notlar.md")["metin"] == "bir satır", "a work file is read")
            check(not pc_view.read("eser", "../gizli.txt")["ok"], "nothing outside her works folder")
            check(not pc_view.read("gunluk", "../gizli.txt")["ok"], "nothing outside her diary folder")
            check(not pc_view.read("baska", "x")["ok"], "unknown kind refused")
            r = c.get("/api/pc/life/read", params={"kind": "eser", "name": "../gizli.txt"})
            check(r.status_code == 200 and not r.json()["ok"], "the route refuses it too")

        off = base / "body_off.json"
        off.write_text(json.dumps({"note": "n", "kapali": {"sulk": "kayıyor"}, "suphe": {"greet": "garip"}},
                                  ensure_ascii=False), encoding="utf-8")
        with patch.object(gesture_catalog, "OFF_PATH", off):
            v = c.get("/api/pc/body-off").json()
            check([x["id"] for x in v["kapali"]] == ["sulk"] and v["suphe"][0]["neden"] == "garip", "list as written")
            r = c.post("/api/pc/body-off", json={"id": "sulk", "to": "suphe"}).json()
            d = json.loads(off.read_text(encoding="utf-8"))
            check(r["ok"] and d["suphe"]["sulk"] == "kayıyor" and "sulk" not in d["kapali"] and d["note"] == "n",
                  "moved with its reason, the rest kept")
            check(not c.post("/api/pc/body-off", json={"id": "yok", "to": "kapali"}).json()["ok"], "unknown id refused")
            check(not c.post("/api/pc/body-off", json={"id": "greet", "to": "sil"}).json()["ok"], "only the two lists")
            check(c.post("/api/pc/body-off", json={}).status_code == 400, "id required")

    s = c.get("/api/pc/self").json()
    check(isinstance(s.get("facts"), list) and s["beden"]["yer"] in ("masaustu", "web", "telefon"), "self view")
    print(f"PC VIEW TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
