import threading
from core.jarvis_log import swallowed as _swallowed
import time
from typing import Callable, Optional
from memory.knowledge import connect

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
                interval_sec: int = 0, run_at: Optional[float] = None) -> int:
        when = float(run_at) if run_at else time.time() + max(1.0, float(delay_seconds))
        clean_kind = "task" if kind == "task" else "reminder"
        clean_title = (title or payload or "Zamanlı görev").strip()[:100]
        clean_payload = (payload or clean_title).strip()
        with connect() as db:
            cur = db.execute("""
                INSERT INTO scheduled_jobs (title, kind, payload, run_at, interval_sec, status)
                VALUES (?, ?, ?, ?, ?, 'pending')
            """, (clean_title, clean_kind, clean_payload, when, max(0, int(interval_sec))))
            return int(cur.lastrowid)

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
        except Exception:
            _swallowed()

    def _loop(self):
        while not self._stop_event.is_set():
            try:
                now = time.time()
                with connect() as db:
                    due = db.execute("""
                        SELECT id, title, kind, payload, run_at, interval_sec
                        FROM scheduled_jobs
                        WHERE status = 'pending' AND run_at <= ?
                        ORDER BY run_at ASC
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

                for r in due:
                    if r["kind"] == "task":
                        self._task_submitter(r["payload"], title=r["title"])
            except Exception:
                _swallowed()
            self._stop_event.wait(2.0)

    def close(self):
        self._stop_event.set()
