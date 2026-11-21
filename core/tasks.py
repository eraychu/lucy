from dataclasses import dataclass, field
import queue
import threading
import time
from typing import Callable, Optional

APPROVAL_TIMEOUT_SEC = 120.0  # arka plan onayı cevapsız kalırsa RET (ADR-013 ölçüt a)


@dataclass
class TaskRecord:
    id: str
    title: str
    prompt: str
    status: str = "running"  # running | waiting_approval | completed | failed | cancelled
    progress: str = "Başlatıldı"
    result: str = ""
    error: str = ""
    created_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    # Başlatan tur/işin yetkisi + dış içerik izi (`core/turn/provenance.handoff`; tur 13 R13-1, Adım 4). None → kökensiz.
    provenance: Optional[dict] = None


class BackgroundTaskManager:
    def __init__(self, runner: Callable):
        self._runner = runner
        self._lock = threading.Lock()
        self._counter = 0
        self._tasks: dict[str, TaskRecord] = {}
        self._notifications: "queue.Queue[dict]" = queue.Queue()
        self._approvals: "queue.Queue[tuple]" = queue.Queue()

    def submit(self, prompt: str, title: str = "", provenance: Optional[dict] = None) -> TaskRecord:
        with self._lock:
            self._counter += 1
            tid = f"T{self._counter}"
            clean_title = (title or prompt).strip().replace("\n", " ")[:60]
            rec = TaskRecord(id=tid, title=clean_title, prompt=prompt, provenance=provenance)
            self._tasks[tid] = rec

        # Etkinlik kaydı (core/activity): kanıt = görevin GERÇEK durumu; biter bitmez kayıt da biter.
        from core import activity
        activity.start("working", key=f"task:{tid}", origin="user", evidence_source="core.tasks",
                       evidence_detail=f"{tid} çalışıyor", goal=clean_title,
                       why="Eray'ın verdiği arka plan görevi", resources={"task_id": tid},
                       probe=lambda: rec.finished_at is None and rec.status in ("running", "waiting_approval"))

        def _on_status(txt: str):
            rec.progress = (txt or "").strip()[:120]

        def _on_approval(tool_name: str, arguments: dict):
            prev_status = rec.status
            rec.status = "waiting_approval"
            rec.progress = f"Onay bekleniyor: {tool_name}"
            ev = threading.Event()
            box = {"approved": False}
            self._approvals.put((rec.id, rec.title, tool_name, arguments, ev, box))
            answered = ev.wait(timeout=APPROVAL_TIMEOUT_SEC)   # G-SEC (a): zaman aşımı = ret
            rec.status = prev_status
            if not answered:
                return False
            res = box["approved"]
            # M2 (final wave): keep Eray's refusal/approval note (`ApprovalResult.note`); the caller chain reads it.
            return res if hasattr(res, "note") else bool(res)

        def _worker():
            try:
                out = self._runner(
                    rec.prompt,
                    cancel_event=rec.cancel_event,
                    on_status_update=_on_status,
                    on_approval=_on_approval,
                    **({"provenance": rec.provenance} if rec.provenance is not None else {}),
                )
                if rec.cancel_event.is_set():
                    rec.status = "cancelled"
                    rec.progress = "İptal edildi"
                else:
                    rec.status = "completed"
                    rec.result = out or "Tamamlandı."
                    rec.progress = "Tamamlandı"
            except Exception as exc:
                rec.status = "failed"
                rec.error = str(exc)
                rec.progress = f"Hata: {exc}"
            finally:
                rec.finished_at = time.time()
                activity.end(f"task:{rec.id}", outcome=rec.status)
                self._notifications.put({
                    "id": rec.id,
                    "title": rec.title,
                    "status": rec.status,
                    "result": rec.result,
                    "error": rec.error,
                    "created_at": rec.created_at,   # durdurmadan önce başlamış yorum sonradan söylenmesin
                })

        from core.turn import addenda   # iş parçacığının adı = görevin ek kutusu (onay cevabındaki ek; CT1 (d))
        t = threading.Thread(target=_worker, daemon=True, name=addenda.bg_key(tid))
        t.start()
        return rec

    def list_tasks(self) -> list[TaskRecord]:
        with self._lock:
            return list(self._tasks.values())

    def cancel(self, task_id: str) -> bool:
        with self._lock:
            rec = self._tasks.get((task_id or "").strip().upper())
            if not rec or rec.status not in ("running", "waiting_approval"):
                return False
            rec.cancel_event.set()
            rec.status = "cancelled"
            rec.progress = "İptal istendi"
            return True

    def pop_notifications(self) -> list[dict]:
        items = []
        while True:
            try:
                items.append(self._notifications.get_nowait())
            except queue.Empty:
                break
        return items

    def pop_approval(self):
        try:
            return self._approvals.get_nowait()
        except queue.Empty:
            return None
