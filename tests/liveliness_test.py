"""Röntgen Adım 0: canlılık metrikleri + test günlüklerinin üretimden ayrılması.

- tools.liveliness: geçici (sahte) sohbet veritabanında metrikler doğru sayılır, veritabanı salt-okunur açılır.
- latency/metrics: JARVIS_LOG_DIR'e uyar (testler artık logs/latency_*.jsonl'a yazmaz).
- run_all: alt süreçlere JARVIS_LOG_DIR verir.
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import liveliness as LV  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _db(rows) -> Path:
    path = Path(tempfile.mkdtemp(prefix="lucy_live_test_")) / "j.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL,"
                   " content TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        for i, (role, text) in enumerate(rows):
            db.execute("INSERT INTO messages(role, content, created_at) VALUES (?,?,?)",
                       (role, text, f"2026-11-17 10:00:{i:02d}"))
    return path


ROWS = [
    ("user", "selam"),
    ("assistant", "[anim: eğil, ifade: utangaç] [pause] Hıh, canım bir şey mi oldu?"),
    ("user", "yok"),
    ("assistant", "Hıh, canım bir şey mi oldu?"),
    ("user", "dur"),
    ("assistant", "Tamam, işlemi durdurdum."),
    ("user", "seviyorum seni"),
    ("user", "Niye cevap vermedin?"),
    ("assistant", "Ben Lucy — senin **yapay zeka asistanınım**."),
    ("user", "niye tepki vermiyon dokununca"),
    ("assistant", "Pamuk bugün yine pencerede uyuyordu, çok tatlıydı."),
]


def test_metrics():
    msgs = LV.load_messages(_db(ROWS))
    check(len(msgs) == len(ROWS), "tüm satırlar okunmalı")
    m = LV.compute(msgs, last=200)
    # Pencere ilk Lucy satırıyla başlar → baştaki "selam" sayılmaz.
    check(m["n"] == 5 and m["users"] == 5, f"satır sayıları: {m['n']}/{m['users']}")
    check(m["top_opener"] == "hıh" and m["top_opener_share"] == 0.4, f"açılış: {m['top_opener']} {m['top_opener_share']}")
    check(m["opener_diversity"] == 0.8, f"çeşitlilik: {m['opener_diversity']}")  # hıh, tamam, ben, pamuk
    check(m["question_end_rate"] == 0.4, f"soru oranı: {m['question_end_rate']}")
    check(m["tag_rate"] == 0.2, f"etiket oranı: {m['tag_rate']}")
    check(m["pet_name_rate"] == 0.4, f"hitap oranı: {m['pet_name_rate']}")
    # Etiket temizlenince 1. ve 2. Lucy satırı aynı → birebir tekrar.
    check(m["exact_repeat_rate"] == 0.2, f"tekrar: {m['exact_repeat_rate']}")
    check(m["canned_rate"] == 0.2, f"kalıp: {m['canned_rate']}")
    check(m["leak_rate"] == 0.2, f"sızıntı: {m['leak_rate']}")
    check(m["swallow_complaints"] == 2, f"şikâyet: {m['swallow_complaints']}")
    check(m["unanswered_user"] == 1, f"cevapsız: {m['unanswered_user']}")
    check(any(t == "bir şey mi" for t, _ in m["top_trigrams"]), "tekrar eden 3-gram yakalanmalı")


def test_window_and_empty():
    msgs = LV.load_messages(_db(ROWS))
    m = LV.compute(msgs, last=2)
    check(m["n"] == 2, f"pencere son 2 Lucy satırı: {m['n']}")
    check(LV.compute([], last=10) == {"n": 0}, "boş geçmiş")
    check(LV.strip_tags("[anim: eğil, ifade: utangaç] [pause] Merhaba") == "Merhaba", "etiket temizliği")


def test_readonly():
    path = _db(ROWS)
    before = path.read_bytes()
    LV.load_messages(path)
    check(path.read_bytes() == before, "veritabanı değişmemeli")
    try:
        with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as db:
            db.execute("INSERT INTO messages(role, content) VALUES ('x','y')")
        check(False, "salt-okunur bağlantı yazmamalı")
    except sqlite3.OperationalError:
        check(True, "")


def test_first_audio():
    d = Path(tempfile.mkdtemp(prefix="lucy_live_lat_"))
    check(LV.first_audio_stats(d)["n"] == 0, "kayıt yokken n=0")
    lines = [{"src": "voice", "first_audio_at_ms": v} for v in (900, 1100, 1500)]
    lines += [{"src": "ask", "first_audio_at_ms": 100}, {"src": "voice", "first_audio_at_ms": 5, "selfcheck": True}]
    (d / "latency_2026-11-18.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\nbozuk\n",
                                                encoding="utf-8")
    s = LV.first_audio_stats(d)
    check(s["n"] == 3 and s["p50"] == 1100 and s["max"] == 1500, f"yalnız gerçek sesli turlar: {s}")


def test_log_dir_isolation():
    tmp = tempfile.mkdtemp(prefix="lucy_live_env_")
    code = ("from core import latency, metrics; import sys; "
            "print(latency.LOGS_DIR); print(metrics.LOG_DIR)")
    env = dict(os.environ, JARVIS_LOG_DIR=tmp, PYTHONIOENCODING="utf-8")
    out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env, capture_output=True,
                         text=True, encoding="utf-8", timeout=60)
    got = [Path(x) for x in out.stdout.strip().splitlines()[-2:]]
    check(got == [Path(tmp), Path(tmp)], f"latency/metrics JARVIS_LOG_DIR'e uymalı: {out.stdout!r} {out.stderr[-300:]!r}")
    src = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
    check('env.setdefault("JARVIS_LOG_DIR"' in src, "run_all alt süreçlere JARVIS_LOG_DIR vermeli")


def test_waste_stats():
    rows = [
        {"intent": "gozlem", "spoken": True, "reason": "", "attempts": 1, "reactive": False},
        {"intent": "gozlem", "spoken": True, "reason": "", "attempts": 2, "reactive": False},
        {"intent": "gozlem", "spoken": False, "reason": "tekrar: aynı açılış", "attempts": 2, "reactive": False},
        {"intent": "gozlem", "spoken": False, "reason": "bayat: ekran değişti", "attempts": 1, "reactive": False},
        {"intent": "yorum", "spoken": False, "reason": "zemin: söz sırası başkasına geçti", "attempts": 1},
        {"intent": "yorum", "spoken": False, "reason": "teslim hatası: OSError", "attempts": 1},
        {"intent": "interaction:touch", "spoken": False, "reason": "tekrar: x", "attempts": 2, "reactive": True},
    ]
    st = LV.waste_stats(rows)
    check(st["produced"] == 6 and st["wasted"] == 4, st)
    check(st["by_kind"] == {"repeat": 1, "stale": 1, "floor_lost": 1, "error": 1}, st)
    check(abs(st["waste_ratio"] - round(4 / 6, 3)) < 0.01 or st["waste_ratio"] == LV._rate(4, 6), st)
    check(st["attempt2_share"]["gozlem"] == LV._rate(2, 4) and "interaction:touch" not in st["attempt2_share"], st)
    check(LV.waste_stats([])["waste_ratio"] == LV._rate(0, 0), "empty")


def main():
    for fn in (test_waste_stats, test_metrics, test_window_and_empty, test_readonly, test_first_audio, test_log_dir_isolation):
        fn()
    print(f"LIVELINESS TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
