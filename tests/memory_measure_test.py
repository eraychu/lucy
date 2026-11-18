"""Aşama 6 — bellek ölçümü SALT OKUNUR; hassas veri yalnız SAYI olarak raporlanır."""
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import memory_measure as M  # noqa: E402

PASS = 0
FAKE = "sk-" + "q7Wm2Lr9Tz4Kp8Vn3Hx6Bc1Df5"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _db() -> Path:
    p = Path(tempfile.mkdtemp(prefix="mm_")) / "jarvis.db"
    with sqlite3.connect(p) as db:
        db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, role TEXT, content TEXT, created_at TIMESTAMP)")
        db.execute("CREATE TABLE clipboard_history (id INTEGER PRIMARY KEY, kind TEXT, content TEXT, created_at TIMESTAMP)")
        db.executemany("INSERT INTO messages(role, content, created_at) VALUES (?,?,?)",
                       [("user", "merhaba", "2026-11-17 10:00:00"), ("assistant", "selam", "2026-11-17 10:00:05"),
                        ("user", "şifre neydi", "2026-11-18 09:00:00")])
        db.execute("INSERT INTO clipboard_history(kind, content, created_at) VALUES ('short_text', ?, '2026-11-18')", (FAKE,))
    return p


def main():
    p = _db()
    before = p.read_bytes()
    m = M.measure_db(p)
    check(p.read_bytes() == before, "veritabanı değişmez")
    t = m["tables"]["messages"]
    check(t["rows"] == 3 and t["active_days"] == 2 and t["last_14_days"] == {"2026-11-17": 2, "2026-11-18": 1}, str(t))
    sens = m["sensitive"]
    check(sens["clipboard_history"].get("api anahtarı") == 1 and sens["messages"].get("parola sözcüğü") == 1, str(sens))
    check(FAKE not in json.dumps(m, ensure_ascii=False), "rapor gizli metni içermez")
    try:
        with sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True) as db:
            db.execute("INSERT INTO messages(role, content) VALUES ('x','y')")
        check(False, "ro bağlantı yazmamalı")
    except sqlite3.OperationalError:
        check(True, "")
    check(M.measure_db(Path(tempfile.mkdtemp()) / "yok.db").get("error"), "olmayan DB hatası nazik")
    check(all("api_token" not in f["path"] for f in M.measure_files()), "gizli dosya listelenmez")
    print(f"BELLEK OLCUM TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
