"""Her diary on Eray's PC page ("Hayatı" tab): days newest first, one tap to read, the folder shown so he knows where the
files are. Reading is purely read-only: the files are untouched (bytes and mtime), her own-writes ledger is not touched
or even consulted, nothing is published to her, and a path that leaves her diary folder is refused."""
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_diary_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_OWN_WRITES_FILE"] = str(TMP / "own_writes.json")

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from core import own_space  # noqa: E402
from core.mind import own_writes  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    base = TMP / "lucy_alan"
    diary = base / "Lucy Günlüğü"
    diary.mkdir(parents=True)
    days = {"2026-11-27": "ilk gün\n## 10:00\nmerhaba", "2026-11-29": "bugün\n## 21:30\nçay içtim", "2026-11-28": "dün"}
    now = time.time()
    for i, (gun, text) in enumerate(days.items()):
        f = diary / f"Lucy Günlüğü {gun}.md"
        f.write_text(text, encoding="utf-8")
        os.utime(f, (now - 1000 * i, now - 1000 * i))   # the OLDEST day has the newest mtime: order must follow the date
    (diary / "not.txt").write_text("günlük değil", encoding="utf-8")
    (base / "gizli.txt").write_text("dışarıda", encoding="utf-8")
    own_writes.note(diary / "Lucy Günlüğü 2026-11-29.md", now=5.0)   # her own record of how she left today's page
    ledger = Path(os.environ["JARVIS_OWN_WRITES_FILE"])
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in diary.iterdir()}
    ledger_before = (ledger.read_bytes(), ledger.stat().st_mtime_ns)
    fired = []

    c = TestClient(server.app)
    with patch.object(own_space, "diary_dir", lambda create=False: diary), \
            patch.object(own_space, "works_dir", lambda create=False: base / "Lucy Eserleri"), \
            patch.object(own_space, "root", lambda: base), \
            patch.object(own_writes, "note", lambda *a, **k: fired.append("note")), \
            patch.object(own_writes, "changed_fact", lambda *a, **k: fired.append("changed_fact") or ""):
        life = c.get("/api/pc/life").json()
        check([g["gun"] for g in life["gunluk"]] == ["2026-11-29", "2026-11-28", "2026-11-27"],
              "diary days: newest first (by date, not by file time); non-diary files are not listed")
        check(life["gunluk_klasor"] == str(diary), "the folder is shown so he knows where the files are")
        r = c.get("/api/pc/life/read", params={"kind": "gunluk", "name": life["gunluk"][0]["ad"]}).json()
        check(r["ok"] and "çay içtim" in r["metin"], "one tap reads the day")
        for g in life["gunluk"]:
            c.get("/api/pc/life/read", params={"kind": "gunluk", "name": g["ad"]})
        check(not c.get("/api/pc/life/read", params={"kind": "gunluk", "name": "not.txt"}).json()["ok"],
              "only diary files")
        check(not c.get("/api/pc/life/read", params={"kind": "gunluk", "name": "../gizli.txt"}).json()["ok"],
              "nothing outside her diary folder")
        check(not c.get("/api/pc/life/read", params={"kind": "gunluk", "name": "..\\gizli.txt"}).json()["ok"],
              "(backslash too)")
    after = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in diary.iterdir()}
    check(before == after, "reading changed no file (bytes and mtime)")
    check((ledger.read_bytes(), ledger.stat().st_mtime_ns) == ledger_before, "her own-writes ledger is untouched")
    check(fired == [], f"the read path never touches her own-writes record: {fired}")

    src = (ROOT / "core" / "pc_view.py").read_text(encoding="utf-8")
    for name in ("own_writes", "observation_log", "event_bus", "consciousness", "self_knowledge.note", "write_diary"):
        check(name not in src.replace("self_knowledge.facts", ""), f"pc_view does not use {name}: reading tells her nothing")
    route = (ROOT / "server.py").read_text(encoding="utf-8")
    seg = route[route.index('@app.get("/api/pc/life")'):route.index('@app.get("/api/pc/self")')]
    check("broadcast" not in seg and "event" not in seg.lower() and "log" not in seg.lower(), "the routes only read")

    js = (ROOT / "frontend" / "js" / "pc_life.js").read_text(encoding="utf-8")
    check("gunluk_klasor" in js and "dayTitle" in js and "show() { refresh(); }" in js,
          "the page shows the folder, readable dates, and refreshes whenever the tab opens")
    check("Hayatı" in (ROOT / "frontend" / "pc.html").read_text(encoding="utf-8"), "the tab exists")
    print(f"PC GUNLUK TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
