"""Focused finality/concurrency checks for `core.tasks.BackgroundTaskManager`."""
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.tasks import BackgroundTaskFailure, BackgroundTaskManager, TaskRecord  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextmanager
def quiet_activity():
    with patch("core.activity.start"), patch("core.activity.end"):
        yield


def wait_event(ev, label, timeout=3.0):
    check(ev.wait(timeout), f"zaman aşımı: {label}")


def wait_for(predicate, label, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.005)
    raise AssertionError(f"zaman aşımı: {label}")


def call_with_timeout(fn, label, timeout=2.0):
    box = {}

    def target():
        try:
            box["value"] = fn()
        except Exception as exc:  # noqa: BLE001 - propagate worker failures to the test thread
            box["error"] = exc

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(timeout)
    check(not t.is_alive(), f"kilit beklemede tutuluyor: {label}")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def wait_notification(mgr, tid, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for note in mgr.pop_notifications():
            if note.get("id") == tid:
                return note
        time.sleep(0.005)
    raise AssertionError(f"bildirim gelmedi: {tid}")


def test_blank_outputs_fail_unverified():
    for out in ("", "   ", "\n\t  \n", None):
        with quiet_activity():
            mgr = BackgroundTaskManager(lambda prompt, _out=out, **kwargs: _out)
            rec = mgr.submit("boş çıktı", title="boş")
            note = wait_notification(mgr, rec.id)
            check(rec.status == "failed", f"boş çıktı başarısız olmalı ({out!r}): {rec.status}")
            check(rec.result == "", f"boş çıktı 'Tamamlandı.' sonucuna dönüşmemeli: {rec.result!r}")
            check(rec.error == "Sonuç doğrulanamadı: arka plan görevi boş yanıt döndürdü.",
                  f"boş çıktı için açık hata nedeni yok: {rec.error!r}")
            check(rec.progress == "Görev tamamlanamadı veya doğrulanamadı",
                  f"boş çıktı ilerlemesi yanlış: {rec.progress!r}")
            check(rec.finished_at is not None, "boş çıktı görevi bitmiş olmalı")
            check(note["status"] == "failed" and note["result"] == "" and note["error"] == rec.error,
                  f"boş çıktı bildirimi tutarsız: {note}")


def test_normal_success_and_explicit_failure():
    for out in ("bitti", "  dosya yazıldı  ", "ok"):
        with quiet_activity():
            mgr = BackgroundTaskManager(lambda prompt, _out=out, **kwargs: _out)
            rec = mgr.submit("başarılı iş", title="başarı")
            note = wait_notification(mgr, rec.id)
            check(rec.status == "completed", f"normal çıktı tamamlanmalı: {rec.status}")
            check(rec.result == out, f"normal çıktı aynen korunmalı: {rec.result!r} != {out!r}")
            check(rec.error == "", f"normal çıktı hatasız olmalı: {rec.error!r}")
            check(rec.progress == "Tamamlandı", f"normal ilerleme yanlış: {rec.progress!r}")
            check(note["status"] == "completed" and note["result"] == out and note["error"] == "",
                  f"normal çıktı bildirimi tutarsız: {note}")

    with quiet_activity():
        mgr = BackgroundTaskManager(
            lambda prompt, **kwargs: BackgroundTaskFailure("Sonuç doğrulanamadı.")
        )
        rec = mgr.submit("doğrulanmamış iş", title="doğrula")
        note = wait_notification(mgr, rec.id)
        check(rec.status == "failed" and rec.result == "" and rec.error == "Sonuç doğrulanamadı.",
              f"BackgroundTaskFailure korunmalı: {rec}")
        check(note["status"] == "failed" and note["error"] == "Sonuç doğrulanamadı.",
              f"BackgroundTaskFailure bildirimi korunmalı: {note}")


def test_normal_approval_and_lock_not_held_while_waiting():
    with quiet_activity():
        holder = {}
        entered = threading.Event()
        approval_result = {}

        def runner(prompt, *, cancel_event, on_status_update, on_approval, **kwargs):
            entered.set()
            got = on_approval("write_file", {"path": "notlar.txt"})
            approval_result["value"] = got
            approval_result["status_after_wait"] = holder["rec"].status
            return "dosya yazıldı"

        mgr = BackgroundTaskManager(runner)
        rec = mgr.submit("dosya yaz", title="yaz")
        holder["rec"] = rec
        wait_event(entered, "runner onay çağrısına girdi")
        item = wait_for(
            lambda: call_with_timeout(mgr.pop_approval, "pop_approval"),
            "normal onay isteği",
        )
        tid, title, tool, args, ev, box = item
        check(tid == rec.id and title == "yaz" and tool == "write_file"
              and args == {"path": "notlar.txt"},
              f"onay isteği alanları yanlış: {item}")
        check(rec.status == "waiting_approval" and "Onay bekleniyor" in rec.progress,
              f"onay beklenirken durum/ilerleme yanlış: {rec.status} {rec.progress!r}")

        listed = call_with_timeout(mgr.list_tasks, "onay beklerken list_tasks")
        check(any(r.id == rec.id for r in listed),
              "onay beklerken yönetici kilidi başka çağrıları engellememeli")

        box["approved"] = True
        ev.set()
        note = wait_notification(mgr, rec.id)
        check(approval_result == {"value": True, "status_after_wait": "running"},
              f"normal onaydan sonra durum eski haline dönmeli: {approval_result}")
        check(rec.status == "completed" and rec.result == "dosya yazıldı"
              and rec.error == "" and rec.progress == "Tamamlandı",
              f"normal onaylı görev tamamlanmadı: {rec}")
        check(note["status"] == "completed" and note["result"] == "dosya yazıldı",
              f"normal onaylı bildirim tutarsız: {note}")


def test_normal_approval_preserves_decision_object_and_note():
    with quiet_activity():
        decision = SimpleNamespace(note="onay notu", approved=True)
        got_box = []
        entered = threading.Event()

        def runner(prompt, *, cancel_event, on_status_update, on_approval, **kwargs):
            entered.set()
            got = on_approval("delete_file", {"path": "eski.txt"})
            got_box.append(got)
            return "silindi" if got is decision else "beklenmeyen cevap"

        mgr = BackgroundTaskManager(runner)
        rec = mgr.submit("sil", title="sil")
        wait_event(entered, "runner ikinci onay çağrısına girdi")
        item = wait_for(
            lambda: call_with_timeout(mgr.pop_approval, "pop_approval"),
            "ikinci onay isteği",
        )
        _tid, _title, _tool, _args, ev, box = item
        box["approved"] = decision
        ev.set()
        note = wait_notification(mgr, rec.id)
        check(got_box == [decision] and got_box[0].note == "onay notu",
              f"ApprovalResult nesnesi/notu korunmalı: {got_box}")
        check(rec.status == "completed" and rec.result == "silindi"
              and note["status"] == "completed",
              f"onay nesnesiyle görev tamamlanmalı: {rec} {note}")


def test_cancel_wins_over_pending_approval_and_late_progress():
    with quiet_activity():
        holder = {}
        entered = threading.Event()
        approval_returned = threading.Event()
        late_status_checked = threading.Event()
        gate = threading.Event()
        outcome = {}

        def runner(prompt, *, cancel_event, on_status_update, on_approval, **kwargs):
            entered.set()
            got = on_approval("delete_file", {"path": "hedef.txt"})
            outcome["approved"] = got
            outcome["status_after_wait"] = holder["rec"].status
            approval_returned.set()
            gate.wait(3.0)
            on_status_update("geç ilerleme")
            outcome["progress_after_late_status"] = holder["rec"].progress
            late_status_checked.set()
            return "geç başarı"

        mgr = BackgroundTaskManager(runner)
        rec = mgr.submit("sil", title="iptal onay")
        holder["rec"] = rec
        wait_event(entered, "runner onay çağrısına girdi")
        item = wait_for(
            lambda: call_with_timeout(mgr.pop_approval, "pop_approval"),
            "iptal edilecek onay isteği",
        )
        _tid, _title, _tool, _args, ev, box = item
        check(rec.status == "waiting_approval", f"onay beklenmiyor: {rec.status}")
        cancelled = call_with_timeout(lambda: mgr.cancel(rec.id), "onay beklerken cancel")
        check(cancelled is True, "bekleyen onaylı görev iptal edilebilmeli")
        check(rec.status == "cancelled" and rec.progress == "İptal istendi",
              f"iptal anında durum/ilerleme yanlış: {rec.status} {rec.progress!r}")
        check(box["approved"] is False and ev.is_set(),
              f"iptal bekleyen onayı reddedip uyandırmalı: {box['approved']} {ev.is_set()}")
        wait_event(approval_returned, "onay çağrısı iptalden sonra dönmedi")
        check(outcome == {"approved": False, "status_after_wait": "cancelled"},
              f"iptal onay sonucunu/eski duruma dönüşü engellemeli: {outcome}")

        gate.set()
        wait_event(late_status_checked, "geç ilerleme denemesi çalışmadı")
        check(outcome.get("progress_after_late_status") == "İptal istendi",
              f"iptalden sonra geç ilerleme yazılmamalı: {outcome}")
        note = wait_notification(mgr, rec.id)
        check(rec.status == "cancelled" and rec.result == "" and rec.error == ""
              and rec.progress == "İptal edildi",
              f"geç dönüş iptali ezmemeli: {rec}")
        check(note["status"] == "cancelled" and note["result"] == "" and note["error"] == "",
              f"iptal bildirimi tutarsız: {note}")


def test_cancel_wins_over_late_return_and_exception():
    for mode in ("return_empty", "return_success", "raise"):
        with quiet_activity():
            started = threading.Event()
            release = threading.Event()

            def runner(prompt, *, cancel_event, on_status_update, on_approval, _mode=mode, **kwargs):
                started.set()
                release.wait(3.0)
                if _mode == "raise":
                    raise RuntimeError("geç hata")
                return "" if _mode == "return_empty" else "geç başarı"

            mgr = BackgroundTaskManager(runner)
            rec = mgr.submit("çalışan iş", title="geç")
            wait_event(started, f"runner başladı ({mode})")
            check(mgr.cancel(rec.id) is True, f"çalışan görev iptal edilmeli ({mode})")
            check(rec.status == "cancelled", f"iptal durumu hemen yazılmalı ({mode}): {rec.status}")
            release.set()
            note = wait_notification(mgr, rec.id)
            check(rec.status == "cancelled", f"geç sonuç/istisna iptali ezmeli değil ({mode}): {rec.status}")
            check(rec.result == "" and rec.error == "" and rec.progress == "İptal edildi",
                  f"geç sonuç/istisna alanları kirletmemeli ({mode}): {rec}")
            check(note["status"] == "cancelled" and note["result"] == "" and note["error"] == "",
                  f"geç sonuç/istisna bildirimi tutarsız ({mode}): {note}")


def test_cancel_after_terminal_is_noop():
    with quiet_activity():
        mgr = BackgroundTaskManager(lambda prompt, **kwargs: "bitti")
        rec = mgr.submit("biten iş", title="biten")
        note = wait_notification(mgr, rec.id)
        check(rec.status == "completed" and note["status"] == "completed",
              f"görev tamamlanmış olmalı: {rec} {note}")
        check(mgr.cancel(rec.id) is False, "terminal görev iptal edilemez")
        check(rec.status == "completed" and rec.result == "bitti",
              f"terminal görev iptalden etkilenmemeli: {rec}")


def test_approval_approve_and_reject_restore_progress_while_worker_running():
    for mode in ("approve", "reject"):
        with quiet_activity():
            holder = {}
            entered = threading.Event()
            returned = threading.Event()
            release = threading.Event()
            outcome = {}

            def runner(prompt, *, cancel_event, on_status_update, on_approval,
                       _mode=mode, **kwargs):
                on_status_update("önceki ilerleme")
                entered.set()
                got = on_approval("write_file", {"path": "notlar.txt"})
                outcome["approved"] = got
                returned.set()
                release.wait(3.0)
                outcome["status_after_approval"] = holder["rec"].status
                return "dosya yazıldı" if got else "onay reddedildi"

            mgr = BackgroundTaskManager(runner)
            rec = mgr.submit("dosya yaz", title="onay")
            holder["rec"] = rec
            wait_event(entered, f"runner onay çağrısına girdi ({mode})")
            item = wait_for(
                lambda: call_with_timeout(mgr.pop_approval, f"pop_approval ({mode})"),
                f"onay isteği ({mode})",
            )
            _tid, _title, _tool, _args, ev, box = item
            check(rec.status == "waiting_approval"
                  and rec.progress == "Onay bekleniyor: write_file",
                  f"onay beklerken durum/ilerleme yanlış ({mode}): {rec.status} {rec.progress!r}")
            snap = call_with_timeout(mgr.list_tasks_snapshot, f"snapshot onay beklerken ({mode})")
            check(len(snap) == 1 and snap[0].status == "waiting_approval"
                  and snap[0].progress == "Onay bekleniyor: write_file",
                  f"onay bekleyen snapshot yanlış ({mode}): {snap}")
            box["approved"] = (mode == "approve")
            ev.set()
            wait_event(returned, f"onay dönüşü ({mode})")
            check(outcome["approved"] == (mode == "approve"),
                  f"onay sonucu yanlış ({mode}): {outcome}")
            check(rec.status == "running" and rec.progress == "önceki ilerleme",
                  f"onay sonrası önceki durum/ilerleme dönmeli ({mode}): "
                  f"{rec.status} {rec.progress!r}")
            check(rec.finished_at is None, f"işçi onay sonrası hâlâ çalışıyor ({mode})")
            snap = call_with_timeout(mgr.list_tasks_snapshot, f"snapshot onay sonrası ({mode})")
            check(len(snap) == 1 and snap[0].status == "running"
                  and snap[0].progress == "önceki ilerleme" and snap[0].finished_at is None,
                  f"onay sonrası snapshot çalışan durumu göstermeli ({mode}): {snap}")
            check(mgr.pop_notifications() == [], f"işçi bitmeden bildirim olmamalı ({mode})")
            release.set()
            note = wait_notification(mgr, rec.id)
            expected = "dosya yazıldı" if mode == "approve" else "onay reddedildi"
            check(outcome["status_after_approval"] == "running",
                  f"işçi onay sonrası çalışırken kalmalı ({mode}): {outcome}")
            check(rec.status == "completed" and rec.progress == "Tamamlandı"
                  and rec.result == expected and note["status"] == "completed"
                  and note["result"] == expected,
                  f"onaylı iş normal tamamlanmalı ({mode}): {rec} {note}")


def test_approval_timeout_restores_progress_while_worker_running():
    with quiet_activity():
        holder = {}
        entered = threading.Event()
        returned = threading.Event()
        release = threading.Event()
        outcome = {}

        def runner(prompt, *, cancel_event, on_status_update, on_approval, **kwargs):
            on_status_update("önceki ilerleme")
            entered.set()
            got = on_approval("write_file", {"path": "notlar.txt"})
            outcome["approved"] = got
            outcome["status_after_timeout"] = holder["rec"].status
            returned.set()
            release.wait(3.0)
            return "zaman aşımından sonra"

        with patch("core.tasks.APPROVAL_TIMEOUT_SEC", 0.4):
            mgr = BackgroundTaskManager(runner)
            rec = mgr.submit("dosya yaz", title="zaman aşımı")
            holder["rec"] = rec
            wait_event(entered, "runner onay çağrısına girdi (zaman aşımı)")
            wait_for(lambda: rec.status == "waiting_approval", "onay bekleme durumu")
            check(rec.progress == "Onay bekleniyor: write_file",
                  f"zaman aşımı beklerken ilerleme yanlış: {rec.progress!r}")
            wait_event(returned, "zaman aşımı onay dönüşü")
            check(outcome["approved"] is False, f"zaman aşımı ret dönmeli: {outcome}")
            check(rec.status == "running" and rec.progress == "önceki ilerleme"
                  and outcome["status_after_timeout"] == "running",
                  f"zaman aşımı sonrası önceki durum/ilerleme dönmeli: "
                  f"{outcome} {rec.status} {rec.progress!r}")
            check(rec.finished_at is None, "işçi zaman aşımı sonrası hâlâ çalışıyor olmalı")
            check(call_with_timeout(mgr.pop_approval, "zaman aşımı onay kuyruğu") is None,
                  "zaman aşımına uğrayan onay kuyrukta kalmamalı")
            snap = call_with_timeout(mgr.list_tasks_snapshot, "snapshot (zaman aşımı)")
            check(len(snap) == 1 and snap[0].status == "running"
                  and snap[0].progress == "önceki ilerleme" and snap[0].finished_at is None,
                  f"zaman aşımı sonrası snapshot çalışan durumu göstermeli: {snap}")
            check(mgr.pop_notifications() == [], "işçi bitmeden zaman aşımı bildirimi olmamalı")
            release.set()
            note = wait_notification(mgr, rec.id)
            check(rec.status == "completed" and rec.progress == "Tamamlandı"
                  and rec.result == "zaman aşımından sonra"
                  and note["status"] == "completed",
                  f"zaman aşımı sonrası iş normal tamamlanmalı: {rec} {note}")


def test_list_tasks_snapshot_is_stable_shallow_copy_under_lock():
    with quiet_activity():
        progressed = threading.Event()
        release = threading.Event()
        provenance = {"turn": "t1"}

        def runner(prompt, *, cancel_event, on_status_update, on_approval, **kwargs):
            on_status_update("aşama 1")
            progressed.set()
            release.wait(3.0)
            on_status_update("aşama 2")
            return "nihai sonuç"

        mgr = BackgroundTaskManager(runner)
        rec = mgr.submit("izlenecek iş", title="izle", provenance=provenance)
        wait_event(progressed, "ilk ilerleme")
        snap = call_with_timeout(mgr.list_tasks_snapshot, "list_tasks_snapshot")
        check(len(snap) == 1 and isinstance(snap[0], TaskRecord) and snap[0] is not rec,
              f"snapshot yeni TaskRecord kopyası olmalı: {snap}")
        check(snap[0].id == rec.id and snap[0].title == "izle"
              and snap[0].prompt == "izlenecek iş",
              f"snapshot alanları kaydı taşımalı: {snap[0]}")
        check(snap[0].status == "running" and snap[0].progress == "aşama 1"
              and snap[0].result == "" and snap[0].error == ""
              and snap[0].finished_at is None,
              f"snapshot ilk durumu dondurmalı: {snap[0]}")
        check(snap[0].cancel_event is rec.cancel_event
              and snap[0].provenance is rec.provenance,
              "snapshot sığ kopya olmalı; olay ve provenance aynı nesne kalmalı")

        scratch = call_with_timeout(mgr.list_tasks_snapshot, "kurcalanacak snapshot")
        scratch[0].status = "failed"
        scratch[0].progress = "kurcalandı"
        scratch[0].result = "sahte"
        check(rec.status == "running" and rec.progress == "aşama 1" and rec.result == "",
              f"snapshot mutasyonu canlı kaydı etkilememeli: {rec}")
        live = call_with_timeout(mgr.list_tasks, "list_tasks (snapshot testi)")
        check(len(live) == 1 and live[0] is rec,
              f"list_tasks API canlı kaydı döndürmeye devam etmeli: {live}")

        release.set()
        note = wait_notification(mgr, rec.id)
        check(note["status"] == "completed" and rec.status == "completed"
              and rec.result == "nihai sonuç",
              f"görev normal tamamlanmalı: {rec} {note}")
        check(snap[0].status == "running" and snap[0].progress == "aşama 1"
              and snap[0].result == "" and snap[0].finished_at is None,
              f"eski snapshot canlı değişimlerden etkilenmemeli: {snap[0]}")
        fresh = call_with_timeout(mgr.list_tasks_snapshot, "taze snapshot")
        check(len(fresh) == 1 and fresh[0].status == "completed"
              and fresh[0].progress == "Tamamlandı" and fresh[0].result == "nihai sonuç"
              and fresh[0].finished_at is not None,
              f"taze snapshot biten görevi göstermeli: {fresh}")


def main():
    test_blank_outputs_fail_unverified()
    test_normal_success_and_explicit_failure()
    test_normal_approval_and_lock_not_held_while_waiting()
    test_normal_approval_preserves_decision_object_and_note()
    test_cancel_wins_over_pending_approval_and_late_progress()
    test_cancel_wins_over_late_return_and_exception()
    test_cancel_after_terminal_is_noop()
    test_approval_approve_and_reject_restore_progress_while_worker_running()
    test_approval_timeout_restores_progress_while_worker_running()
    test_list_tasks_snapshot_is_stable_shallow_copy_under_lock()
    print(f"TASK FINALITY TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
