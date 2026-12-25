from dataclasses import dataclass, field, replace
import queue
import threading
import time
from typing import Callable, Optional

APPROVAL_TIMEOUT_SEC = 120.0  # arka plan onayı cevapsız kalırsa RET (ADR-013 ölçüt a)
_EMPTY_OUTPUT_ERROR = "Sonuç doğrulanamadı: arka plan görevi boş yanıt döndürdü."


def _is_blank_output(out) -> bool:
    if out is None:
        return True
    if isinstance(out, str):
        return not out.strip()
    return not str(out).strip()


@dataclass(frozen=True)
class BackgroundTaskFailure:
    """Explicit incomplete/unverified outcome from the Lucy task runner."""

    detail: str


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
        # Bekleyen onay istekleri: ev -> (görev kimliği, cevap kutusu).
        # İptal, işçiyi bekletmeden uyandırmak için bunları aynı kilitle yönetir.
        self._pending_approvals: dict[threading.Event, tuple[str, dict]] = {}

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
            with self._lock:
                if rec.cancel_event.is_set() or rec.status != "running":
                    return
                rec.progress = (txt or "").strip()[:120]

        def _on_approval(tool_name: str, arguments: dict):
            ev = threading.Event()
            box = {"approved": False}
            with self._lock:
                if rec.cancel_event.is_set() or rec.status != "running":
                    return False
                prev_status = rec.status
                prev_progress = rec.progress
                rec.status = "waiting_approval"
                rec.progress = f"Onay bekleniyor: {tool_name}"
                self._pending_approvals[ev] = (rec.id, box)
                self._approvals.put((rec.id, rec.title, tool_name, arguments, ev, box))

            # Kilit bekleme sırasında tutulmaz; iptal bu olayı uyandırabilir.
            answered = ev.wait(timeout=APPROVAL_TIMEOUT_SEC)   # G-SEC (a): zaman aşımı = ret
            with self._lock:
                self._pending_approvals.pop(ev, None)
                # İptal veya terminal durum, onay yanıtından ve eski duruma dönüşten önce gelir.
                if rec.cancel_event.is_set() or rec.status != "waiting_approval":
                    return False
                rec.status = prev_status
                rec.progress = prev_progress
                if not answered:
                    return False
                res = box["approved"]
                # M2 (final wave): keep Eray's refusal/approval note (`ApprovalResult.note`); the caller chain reads it.
                return res if hasattr(res, "note") else bool(res)

        def _worker():
            status = "failed"
            progress = "Görev tamamlanamadı veya doğrulanamadı"
            result = ""
            error = "Arka plan görevi sonuç üretmeden sona erdi."
            try:
                try:
                    out = self._runner(
                        rec.prompt,
                        cancel_event=rec.cancel_event,
                        on_status_update=_on_status,
                        on_approval=_on_approval,
                        **({"provenance": rec.provenance} if rec.provenance is not None else {}),
                    )
                except Exception as exc:
                    error = str(exc) or "Arka plan görevi hata verdi."
                    progress = f"Hata: {error}"
                else:
                    if isinstance(out, BackgroundTaskFailure):
                        error = out.detail or "Sonuç doğrulanamadı."
                    elif _is_blank_output(out):
                        error = _EMPTY_OUTPUT_ERROR
                    else:
                        status = "completed"
                        progress = "Tamamlandı"
                        result = out
                        error = ""
            finally:
                with self._lock:
                    if rec.cancel_event.is_set() or rec.status == "cancelled":
                        rec.status = "cancelled"
                        rec.progress = "İptal edildi"
                        rec.result = ""
                        rec.error = ""
                    else:
                        rec.status = status
                        rec.progress = progress
                        rec.result = result
                        rec.error = error
                    rec.finished_at = time.time()
                    outcome = rec.status
                    note = {
                        "id": rec.id,
                        "title": rec.title,
                        "status": rec.status,
                        "result": rec.result,
                        "error": rec.error,
                        "created_at": rec.created_at,   # durdurmadan önce başlamış yorum sonradan söylenmesin
                    }
                try:
                    activity.end(f"task:{rec.id}", outcome=outcome)
                finally:
                    self._notifications.put(note)

        from core.turn import addenda   # iş parçacığının adı = görevin ek kutusu (onay cevabındaki ek; CT1 (d))
        t = threading.Thread(target=_worker, daemon=True, name=addenda.bg_key(tid))
        t.start()
        return rec

    def list_tasks(self) -> list[TaskRecord]:
        with self._lock:
            return list(self._tasks.values())

    def list_tasks_snapshot(self) -> list[TaskRecord]:
        """Aynı kilitle alınmış sığ TaskRecord kopyaları; bağlam okurken canlı kayıt değişmez."""
        with self._lock:
            return [replace(rec) for rec in self._tasks.values()]

    def cancel(self, task_id: str) -> bool:
        wake: list[threading.Event] = []
        with self._lock:
            rec = self._tasks.get((task_id or "").strip().upper())
            if not rec or rec.status not in ("running", "waiting_approval"):
                return False
            rec.cancel_event.set()
            rec.status = "cancelled"
            rec.progress = "İptal istendi"
            for ev, (tid, box) in list(self._pending_approvals.items()):
                if tid == rec.id:
                    box["approved"] = False
                    self._pending_approvals.pop(ev, None)
                    wake.append(ev)
        for ev in wake:
            ev.set()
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
        with self._lock:
            while True:
                try:
                    item = self._approvals.get_nowait()
                except queue.Empty:
                    return None
                tid, _title, _tool, _args, ev, box = item
                pending = self._pending_approvals.get(ev)
                rec = self._tasks.get(tid)
                if (pending is None or pending[0] != tid or pending[1] is not box
                        or rec is None or rec.cancel_event.is_set()
                        or rec.status != "waiting_approval"):
                    continue
                return item
