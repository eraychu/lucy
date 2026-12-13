"""Her holds on Eray's PC page ("Tuttukları"): `GET /api/holds` (read-only view of rapport, the one authority) and
`POST /api/holds/<id>/withdraw` (token-guarded; only HIS open holds; her next turn's facts say he withdrew it). The page
renders every record text escaped (pc_holds_view.js, checked through node when it is installed)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="pc_holds_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_API_TOKEN"] = "tok-holds-test-0123456789"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from core import api_auth  # noqa: E402
from core.mind import rapport as R  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    R.reset_for_tests(str(TMP / "rapport.json"))
    now = time.time()
    h1 = R.note_body_request("yere otur, biraz öyle kal", kanal="ses", yaptigin="yere oturdun", now=now - 3000)
    h2 = R.note_body_request("<img src=x onerror=alert(1)> sus", kanal="http", now=now - 100)
    ok, mine = R.write_own("sessiz kalayım", now=now - 50, answers_him=True, tainted=False)
    check(ok, "her own hold written")
    R.write_own("dışarıdan gelen", now=now - 40, answers_him=True, tainted=True)   # quarantined
    ok, _ = R.drop_hold(h1.id, "ayağa kalkmak istedim", now=now - 10, tainted=False)
    check(ok, "she dropped one")

    tok = {api_auth.HEADER: os.environ["JARVIS_API_TOKEN"]}
    c = TestClient(server.app, headers=tok)
    anon = TestClient(server.app)

    # ---- auth ----
    check(server._guard_reason("/api/holds/habcde/withdraw", "127.0.0.1", {"host": "127.0.0.1:8765"}, {}, "POST") == (401, "token"),
          "withdraw needs the verified token even from this PC")
    check(anon.post(f"/api/holds/{h2.id}/withdraw").status_code == 401, "anonymous withdraw refused")
    check(anon.post(f"/api/holds/{h2.id}/withdraw", headers={api_auth.HEADER: "wrong"}).status_code == 401, "wrong token refused")
    check(server._guard_reason("/api/holds", "192.168.1.50", {"host": "192.168.1.5:8765"}, {}, "GET")[0] == 401,
          "a remote client without the token cannot read the list")
    check(any(p.startswith("/api/holds") for p in __import__("core.secret_guard", fromlist=["x"])._DOOR_PREFIXES),
          "her tool surface is kept away from the route")

    # ---- shape, order, bound ----
    r = c.get("/api/holds")
    check(r.status_code == 200, "list ok")
    data = r.json()
    hs = data["holds"]
    check(isinstance(data["now"], float), "server time included")
    need = {"id", "soz", "yazan", "at", "kanal", "baglam", "yaptigin", "since", "durum", "bitis", "bitis_at"}
    check(all(need <= set(h) for h in hs), "every record has the full shape")
    states = [h["durum"] for h in hs]
    check(states[:2] == ["acik"] * 2 and set(states[2:]) == {"birakildi", "karantina"}, f"open first, then closed: {states}")
    check([h["id"] for h in hs[:2]] == [mine, h2.id], "open ones newest first")
    dropped = [h for h in hs if h["durum"] == "birakildi"][0]
    check(dropped["id"] == h1.id and "ayağa" in dropped["bitis"] and dropped["bitis_at"], "dropped one carries her reason and time")
    check([h for h in hs if h["durum"] == "karantina"][0]["baglam"], "quarantined one says why")
    check(json.dumps(data).lower().count("token") == 0, "nothing secret in the output")
    for i in range(30):
        R.write_own(f"kendi {i}", now=now - 5000 + i, answers_him=True, tainted=True)   # quarantined, bounded on disk
    check(len([h for h in c.get("/api/holds").json()["holds"] if h["durum"] != "acik"]) <= 20, "closed list is bounded")

    # ---- withdraw ----
    check(c.post("/api/holds/zzz/withdraw").status_code == 400, "bad id format")
    check(c.post("/api/holds/..%2Fx/withdraw").status_code in (400, 404), "path tricks refused")
    check(c.post("/api/holds/h00000/withdraw").status_code == 404, "unknown id")
    check(c.post(f"/api/holds/{mine}/withdraw").status_code == 409, "her own hold cannot be withdrawn from the page")
    check(c.post(f"/api/holds/{h1.id}/withdraw").status_code == 409, "an already dropped hold cannot")
    check(any(h["id"] == mine and h["durum"] == "acik" for h in c.get("/api/holds").json()["holds"]), "hers stays open")
    before = "\n".join(R.holds_lines())
    check("panelden geri aldı" not in before, "no withdrawn fact before")
    check(c.post(f"/api/holds/{h2.id}/withdraw").json() == {"ok": True}, "his open hold withdrawn")
    check(c.post(f"/api/holds/{h2.id}/withdraw").status_code == 409, "second time refused")
    after = [h for h in c.get("/api/holds").json()["holds"] if h["id"] == h2.id][0]
    check(after["durum"] == "birakildi" and after["bitis"] == R.HOLD_WITHDRAWN, "stored as withdrawn by Eray")
    check(h2.id not in [h["id"] for h in R.open_holds()], "no longer open for her")
    t0 = time.time()
    check(not [ln for ln in R.holds_lines(bound=True) if "geri aldı" in ln], "a build for no consumer (the tool's list, the page) shows no one-shot fact")
    facts = R.holds_lines(bound=True, shown_to="tur", now=t0)
    line = [ln for ln in facts if ln.startswith(f"- {h2.id}")]
    check(len(line) == 1 and "Eray bunu panelden geri aldı" in line[0] and "artık açık değil" in line[0], f"her facts: {facts}")
    check(any("sessiz kalayım" in ln for ln in facts), "her own hold still shows as open")
    check(any(h2.id in ln for ln in R.holds_lines(bound=True, shown_to="tur", now=t0)), "another build of the SAME turn still carries it")
    check(not any("geri aldı" in ln for ln in R.holds_lines(bound=True, shown_to="tur", now=t0 + 5)), "the next turn does not: it was a one-shot fact")
    life = R.holds_lines(bound=True, shown_to="dongu", now=t0 + 6)
    check(any(h2.id in ln and "geri aldı" in ln for ln in life), "the next life-loop look gets it once, apart from the turn's use")
    check(not any("geri aldı" in ln for ln in R.holds_lines(bound=True, shown_to="dongu", now=t0 + 9)), "and then it is gone there too")
    # only withdrawn left (fresh one for the check) -> still a fact block (nothing open), once
    R.drop_hold(mine, "tamam", tainted=False)
    h3 = R.note_body_request("biraz bekle", kanal="qt")
    check(R.withdraw_hold(h3.id)[0], "a second hold withdrawn")
    only = R.holds_lines(bound=True, shown_to="canli", now=t0 + 20)
    check(only and any("Eray bunu panelden geri aldı" in ln for ln in only) and "kendim" not in " ".join(only[:1]), "facts without open holds")
    check(R.holds_lines(bound=True, shown_to="canli", now=t0 + 25) == [], "...and nothing once it has been shown")

    # ---- escaped rendering (page helper) ----
    node = shutil.which("node")
    if node:
        view = (ROOT / "frontend" / "js" / "pc_holds_view.js").as_uri()
        js = ("import(%s).then(m=>{const d=JSON.parse(process.argv[1]);process.stdout.write(m.holdsHtml(d,d.now))})"
              % json.dumps(view))
        out = subprocess.run([node, "-e", js, json.dumps(c.get("/api/holds").json())], capture_output=True, text=True,
                             encoding="utf-8", timeout=30)
        check(out.returncode == 0, out.stderr)
        html = out.stdout
        check("<img" not in html and "&lt;img" in html, "his words are escaped, not rendered")
        check("Kaldır" not in html.split("<details>")[0] or 'data-withdraw="' + mine + '"' not in html, "no button on her own hold")
        check("karantinada" in html and "<details>" in html, "closed ones in a collapsed section with the quarantine reason")
    print(f"pc_holds_test: {PASS} checks passed")


if __name__ == "__main__":
    main()
