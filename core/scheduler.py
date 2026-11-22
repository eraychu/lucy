import json
import threading
from core.jarvis_log import swallowed as _swallowed
import time
from typing import Callable, Optional
from memory import db as _db
from memory import knowledge as _knowledge


def connect():
    """Scheduler tables share the memory DB with the knowledge graph (follows `knowledge.DB_PATH`).
    Kept as a module-level name: tests patch `core.scheduler.connect`."""
    return _db.connect(_knowledge.DB_PATH, rows=True)


# Program kapalıyken zamanı geçen işler için tolerans: bundan eski "bekleyen" işler kaçırılmış sayılır.
MISSED_AFTER_SEC = 90.0


def initialize_scheduler():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS scheduled_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                kind TEXT NOT NULL,
                payload TEXT NOT NULL,
                run_at REAL NOT NULL,
                interval_sec INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Hatırlatma uyarıları kalıcıdır: teslim edildi (delivered_at) işaretlenene kadar kaybolmaz.
        db.execute("""
            CREATE TABLE IF NOT EXISTS scheduled_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                late INTEGER DEFAULT 0,
                fired_at REAL NOT NULL,
                delivered_at REAL
            )
        """)
        # Tur 13 R13-1: dış içerik okumuş turda kurulan görev işi ateşlenince korumalı başlar (kalıcı). Ayrı tablo:
        # mevcut `scheduled_jobs` satırlarına/şemasına dokunulmaz (veri göçü yok); kaydı olmayan iş temizdir.
        # Adım 4'ten beri YAZILMAZ, yalnız okunur: eski `untrusted=1` satırı kirli (kökensiz) yetki sayılır.
        db.execute("""
            CREATE TABLE IF NOT EXISTS scheduled_job_flags (
                job_id INTEGER PRIMARY KEY,
                untrusted INTEGER NOT NULL DEFAULT 0
            )
        """)
        # Adım 4 S4.1: işi kuran turun yetkisi + dış içerik izi (`provenance.handoff()` JSON'u). Ateşlenince görev
        # aynı yetkiyle ve izle başlar (`provenance.restore`). Yan tablo; var olan satırlar göç etmez.
        db.execute("""
            CREATE TABLE IF NOT EXISTS scheduled_job_provenance (
                job_id INTEGER PRIMARY KEY,
                yetki_json TEXT NOT NULL
            )
        """)


def _job_provenance(yetki_json, legacy_untrusted) -> Optional[dict]:
    """İşin köken kaydı (`provenance.handoff` JSON'u). Okunamayan kayıt kirli + kökensiz sayılır (güvenli taraf; yetki
    uydurulmaz); eski `scheduled_job_flags.untrusted=1` → kirli + kökensiz; hiç kaydı yoksa None (kökensiz, temiz)."""
    if yetki_json:
        try:
            d = json.loads(yetki_json)
        except ValueError:
            d = None
        return d if isinstance(d, dict) else {"seen": True}
    return {"seen": True} if legacy_untrusted else None


def _drop_provenance(db, job_id) -> None:
    """İş bitti / iptal / kaçırıldı: köken kaydı da gider (yalnız bekleyen işin kaydı yaşar)."""
    db.execute("DELETE FROM scheduled_job_provenance WHERE job_id = ?", (int(job_id),))


def forget_job_content(db) -> int:
    """"Her şeyi unut" (`memory.retention.forget_everything`): zamanlı işler KALIR, köken kayıtlarındaki okunan
    içerik parmak izleri silinir. Yetki ve kirlilik kalır (iş güvenli tarafta koşar: kirli iş kirli kalır). Okunamayan
    kayıt kirli + kökensiz yazılır. Değişen satır sayısı döner."""
    n = 0
    for job_id, raw in db.execute("SELECT job_id, yetki_json FROM scheduled_job_provenance").fetchall():
        try:
            d = json.loads(raw)
        except ValueError:
            d = None
        if not isinstance(d, dict):
            d = {"seen": True}
        elif not d.get("icerik"):
            continue
        d["icerik"] = []
        db.execute("UPDATE scheduled_job_provenance SET yetki_json = ? WHERE job_id = ?",
                   (json.dumps(d, ensure_ascii=False), job_id))
        n += 1
    return n


def _next_run(run_at: float, interval: int, now: float) -> float:
    """Tekrarlı işte bir sonraki zaman: kayma birikmesin diye orijinal ritimde ilerler."""
    nxt = run_at + interval
    if nxt <= now:
        nxt += interval * (int((now - nxt) // interval) + 1)
    return nxt


class JarvisScheduler:
    def __init__(self, task_submitter: Callable):
        initialize_scheduler()
        self._task_submitter = task_submitter
        self._inflight: set[int] = set()
        self._inflight_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._recover_missed()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    # ---- iş yönetimi -------------------------------------------------------------------
    def add_job(self, title: str, delay_seconds: float = 0, kind: str = "reminder", payload: str = "",
                interval_sec: int = 0, run_at: Optional[float] = None, provenance: Optional[dict] = None) -> int:
        when = float(run_at) if run_at else time.time() + max(1.0, float(delay_seconds))
        clean_kind = "task" if kind == "task" else "reminder"
        clean_title = (title or payload or "Zamanlı görev").strip()[:100]
        clean_payload = (payload or clean_title).strip()
        with connect() as db:
            cur = db.execute("""
                INSERT INTO scheduled_jobs (title, kind, payload, run_at, interval_sec, status)
                VALUES (?, ?, ?, ?, ?, 'pending')
            """, (clean_title, clean_kind, clean_payload, when, max(0, int(interval_sec))))
            jid = int(cur.lastrowid)
            if provenance is not None:
                db.execute("INSERT OR REPLACE INTO scheduled_job_provenance (job_id, yetki_json) VALUES (?, ?)",
                           (jid, json.dumps(provenance, ensure_ascii=False)))
            return jid

    def list_jobs(self, limit: int = 15) -> list[dict]:
        with connect() as db:
            rows = db.execute("""
                SELECT id, title, kind, payload, run_at, interval_sec, status
                FROM scheduled_jobs
                WHERE status = 'pending'
                ORDER BY run_at ASC
                LIMIT ?
            """, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def cancel_job(self, job_id: int) -> bool:
        with connect() as db:
            cur = db.execute(
                "UPDATE scheduled_jobs SET status = 'cancelled' WHERE id = ? AND status = 'pending'",
                (int(job_id),),
            )
            if cur.rowcount > 0:
                _drop_provenance(db, job_id)
            return cur.rowcount > 0

    def cancel_matching(self, text: str) -> int:
        """Başlığında (büyük/küçük harf duyarsız) metin geçen tüm bekleyen işleri iptal eder."""
        needle = (text or "").strip().casefold()
        if not needle:
            return 0
        n = 0
        for j in self.list_jobs(limit=200):
            if needle in (j["title"] or "").casefold():
                if self.cancel_job(j["id"]):
                    n += 1
        return n

    # ---- hatırlatma teslimi ------------------------------------------------------------
    def pop_alerts(self) -> list[dict]:
        """Teslim edilmemiş uyarıları döndürür. Konuşulduktan sonra ack_alerts(ids) çağrılmalıdır;
        çağrılmazsa release_alerts ile (ya da program yeniden açılınca) tekrar teslim edilir."""
        with connect() as db:
            rows = db.execute("""
                SELECT id, job_id, title, message, late, fired_at
                FROM scheduled_alerts
                WHERE delivered_at IS NULL
                ORDER BY id ASC
            """).fetchall()
        out = []
        with self._inflight_lock:
            for r in rows:
                if r["id"] in self._inflight:
                    continue
                self._inflight.add(r["id"])
                out.append(dict(r))
        return out

    def ack_alerts(self, ids) -> None:
        ids = [int(i) for i in (ids or [])]
        if not ids:
            return
        with connect() as db:
            db.executemany(
                "UPDATE scheduled_alerts SET delivered_at = ? WHERE id = ?",
                [(time.time(), i) for i in ids],
            )
        with self._inflight_lock:
            self._inflight.difference_update(ids)

    def release_alerts(self, ids) -> None:
        with self._inflight_lock:
            self._inflight.difference_update(int(i) for i in (ids or []))

    # ---- iç işleyiş --------------------------------------------------------------------
    def _add_alert(self, db, job_id, title, message, late=False):
        db.execute(
            "INSERT INTO scheduled_alerts (job_id, title, message, late, fired_at) VALUES (?, ?, ?, ?, ?)",
            (job_id, title, message, 1 if late else 0, time.time()),
        )

    def _recover_missed(self):
        """Program kapalıyken zamanı geçen işleri ele alır: hatırlatma geç de olsa söylenir,
        görev ise (geç çalıştırmak anlamsız olabilir) kaçırıldı olarak işaretlenir."""
        now = time.time()
        try:
            with connect() as db:
                rows = db.execute("""
                    SELECT id, title, kind, payload, run_at, interval_sec FROM scheduled_jobs
                    WHERE status = 'pending' AND run_at < ?
                """, (now - MISSED_AFTER_SEC,)).fetchall()
                for r in rows:
                    if r["kind"] == "reminder":
                        self._add_alert(db, r["id"], r["title"], r["payload"], late=True)
                    if r["interval_sec"] and r["interval_sec"] > 0:
                        db.execute("UPDATE scheduled_jobs SET run_at = ? WHERE id = ?",
                                   (_next_run(r["run_at"], r["interval_sec"], now), r["id"]))
                    else:
                        status = "completed" if r["kind"] == "reminder" else "missed"
                        db.execute("UPDATE scheduled_jobs SET status = ? WHERE id = ?", (status, r["id"]))
                        _drop_provenance(db, r["id"])
        except Exception:
            _swallowed()

    def _loop(self):
        while not self._stop_event.is_set():
            try:
                now = time.time()
                with connect() as db:
                    due = db.execute("""
                        SELECT j.id, j.title, j.kind, j.payload, j.run_at, j.interval_sec,
                               COALESCE(f.untrusted, 0) AS untrusted, p.yetki_json
                        FROM scheduled_jobs j LEFT JOIN scheduled_job_flags f ON f.job_id = j.id
                        LEFT JOIN scheduled_job_provenance p ON p.job_id = j.id
                        WHERE j.status = 'pending' AND j.run_at <= ?
                        ORDER BY j.run_at ASC
                    """, (now,)).fetchall()

                    for r in due:
                        if r["kind"] == "reminder":
                            self._add_alert(db, r["id"], r["title"], r["payload"])
                        if r["interval_sec"] > 0:
                            db.execute(
                                "UPDATE scheduled_jobs SET run_at = ? WHERE id = ?",
                                (_next_run(r["run_at"], r["interval_sec"], now), r["id"]),
                            )
                        else:
                            db.execute(
                                "UPDATE scheduled_jobs SET status = 'completed' WHERE id = ?",
                                (r["id"],),
                            )
                            _drop_provenance(db, r["id"])   # köken `due` satırında; görev aşağıda onunla başlar

                for r in due:
                    if r["kind"] == "task":
                        prov = _job_provenance(r["yetki_json"], r["untrusted"])
                        self._task_submitter(r["payload"], title=r["title"],
                                             **({"provenance": prov} if prov is not None else {}))
            except Exception:
                _swallowed()
            self._stop_event.wait(2.0)

    def close(self):
        self._stop_event.set()
