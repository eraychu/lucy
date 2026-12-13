"""Phone Admin tab API (Eray 2026-11-26): overview/settings readable; only prefs settings writable; autonomy (env-only,
G-SEC) and server.lan refused; only a small set of body actions; remote callers need the token like every /api route."""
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

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    c = TestClient(server.app, headers={"x-jarvis-token": os.environ["JARVIS_API_TOKEN"]})
    o = c.get("/api/admin/overview").json()
    check("presence" in o and "autonomy" in o and "llm" in o, "genel bakış alanları")
    rows = c.get("/api/admin/settings").json()
    check(any(r["editable"] for r in rows), "düzenlenebilir ayar var")
    check(not any(r["editable"] for r in rows if r["key"] in ("server.lan", "ozerklik.enabled", "task_engine.enabled")),
          "özerklik / server.lan düzenlenemez")
    check(not c.post("/api/admin/setting", json={"key": "ozerklik.enabled", "value": True}).json()["ok"], "özerklik reddi")
    check(not c.post("/api/admin/setting", json={"key": "server.lan", "value": False}).json()["ok"], "server.lan reddi")
    with patch("core.preferences.set", return_value=True) as ps:
        r = c.post("/api/admin/setting", json={"key": "watch.react", "value": False}).json()
        check(r["ok"] and ps.call_args[0] == ("watch.react", False), "prefs ayarı yazılır (tipine çevrilmiş)")
    check(c.post("/api/admin/act", json={"action": "walk_to", "x": 5}).status_code == 400, "izinsiz eylem reddi")
    with patch.object(server, "_dev_act", return_value={"ok": True, "detail": {}}) as da:
        check(c.post("/api/admin/act", json={"action": "gesture", "name": "wave"}).json()["ok"] and da.called,
              "izinli eylem yürütücüye gider")
    check("ozerklik" in o and "decisions" in o["ozerklik"] and "if_bored_now" not in o["ozerklik"],
          "özerklik teşhisi genel bakışta (her life loop's journal, no scoring)")
    pb = c.get("/api/admin/persona").json()
    check(pb["ok"] and {"identity", "irade"} <= {b["key"] for b in pb["blocks"]}, "kişilik bölümleri okunur")
    with patch("soul.persona_edit.write_block", return_value={"ok": True, "detail": {}}) as wb:
        check(c.post("/api/admin/persona", json={"key": "identity", "text": "x"}).json()["ok"]
              and wb.call_args[0] == ("identity", "x"), "kişilik yazımı düzenleyiciye gider")
    check(c.post("/api/admin/persona", json={"key": "identity"}).status_code == 400, "metinsiz kişilik isteği reddi")
    with patch("core.mind.self_loop.uyandir") as ob:
        check(c.post("/api/admin/act", json={"action": "nudge"}).json()["ok"] and ob.call_args[0][0] == "durtme",
              "dürtme yalnız yaşam döngüsünü uyandırır")
    remote = TestClient(server.app, client=("100.115.225.34", 5555))
    check(remote.get("/api/admin/screen").status_code in (401, 403), "ekran görüntüsü token'sız verilmez")
    check(remote.post("/api/admin/persona", json={"key": "identity", "text": "x"}).status_code in (401, 403),
          "kişilik token'sız yazılamaz")
    check(remote.get("/api/admin/overview").status_code in (401, 403), "uzak istemci token'sız giremez")
    print(f"ADMIN API TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
