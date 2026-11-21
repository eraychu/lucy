"""Yazılı mod konsolu ve görev döngüsü onay kanalı: tek konsol okuyucusundan onay cevabı (R11-1), kuyruklu onay
kanalı ve bekleyen onayların reddi (R13-2), konsol çıkış işareti (N5), Ctrl+C ile süren işi durdurma (R9-2).

`mind/dialog_loop.py`'den BİREBİR taşındı (Task 0, 2026-11-20; B grubu, ast.dump eşitliği doğrulandı).
"""
import queue
import threading

from mind.intent_patterns import _norm
from mind.turn_control import _stop_task, _turn_running


def _console_exit(src, text):
    """Yazılı mod konsol çıkış işareti (biçim işi, dil anlama değil): konsol kapandı (EOF / Ctrl+C → "eof") ya da
    ekrandaki "[Çıkmak için: exit]" komutu KLAVYEDEN yazıldı. Görev sürerken de geçerli (tur 8 N5). Söylenen söz
    ("Çık" → "o sayfadan çık" olabilir) her zaman anlamaya gider (tur 9 R9-3, ADR-043)."""
    return src == "eof" or (src == "kbd" and _norm(str(text or "")).strip() in ("exit", "quit", "çık"))


def _interrupt_running(active):
    """Ctrl+C görev sürerken geldi (SIGINT ana iş parçacığına, görev döngüsünün içine): süren iş durur (defterde
    "durduruldu"), bekleyen onaylar reddedilir, işçi kısa süre beklenir; sonra program kapanır (tur 9 R9-2).
    `active["task"]` = (cancel_event, işçi, onay kuyruğu); görev döngüsü normal biterse orada yoktur."""
    run = active.pop("task", None)
    if not run:
        return
    cancel_event, worker, approval_q = run
    _stop_task(cancel_event, {"running": _turn_running(worker) if worker.is_alive() else ""},
               neden="Eray konsoldan durdurdu")   # CT1 B5: defterde nedeniyle
    _refuse_pending(approval_q)
    worker.join(timeout=2.0)


def _queued_approval(approval_q, wake_event, cancel_event):
    """Görev döngüsünün onay kanalı (karma yazılı + sesli): istek kuyruğa girer, döngü onu Eray'a sorar. İş durduysa
    (dur / yeni istek / Ctrl+C / konsol kapandı) bekleyen istek RET sayılır ve yenisi kuyruğa girmez — döngü çıkmış
    olsa da işçi ve paralel araç havuzu asılmaz (tur 13 R13-2; eskiden `resp_event.wait()` süresizdi)."""
    def on_approval(tool_name, arguments):
        if cancel_event.is_set():
            return False
        resp_event = threading.Event()
        box = {"approved": False}
        approval_q.put((tool_name, arguments, resp_event, box))
        wake_event.set()
        while not resp_event.wait(0.1):
            if cancel_event.is_set():
                return box["approved"] if resp_event.is_set() else False
        return box["approved"]
    return on_approval


def _refuse_pending(approval_q):
    """Görev döngüsü bittiğinde/durduğunda kuyrukta karşılanmamış onay kalmaz: hepsi RET (tur 13 R13-2)."""
    while True:
        try:
            _name, _args, resp_event, box = approval_q.get_nowait()
        except queue.Empty:
            break
        box["approved"] = False
        resp_event.set()


def _console_answer(input_q, prompt):
    """Yazılı modda onay cevabı TEK konsol okuyucusundan (tur 11 R11-1). Ana iş parçacığı `input()` çağırmaz: okuyucu
    iş parçacığıyla stdin için yarışır, Eray'ın ilk cevabı okuyucuya (araya giren söz / yeni tur) giderdi; gerçek
    konsolda soru da görünmezdi. Soru yazılır, cevap kuyruktan beklenir. Sorudan ÖNCE kuyrukta duran satırlar cevap
    sayılmaz, sonra kuyruğa geri konur. Konsol kapandı → EOFError (işaret kuyrukta kalır, döngü de çıkar); Ctrl+C
    bekleme sırasında ana iş parçacığına hemen gelir (KeyboardInterrupt)."""
    early = []
    while True:
        try:
            early.append(input_q.get_nowait())
        except queue.Empty:
            break
    try:
        if any(src == "eof" for src, _ in early):
            raise EOFError
        print(prompt, end="", flush=True)
        while True:
            try:
                src, line = input_q.get(timeout=0.1)
            except queue.Empty:
                continue
            if src == "eof":
                early.append((src, line))
                raise EOFError
            return line
    finally:
        for item in early:
            input_q.put(item)


def _console_approval(input_q):
    """Yazılı mod sohbet turunun AÇIK konsol onay kanalı (tur 12 R12-1): beyin kanalsız onayı reddeder; bu turun
    (araç şeridine geçerse) kritik aracı tek okuyucudan sorulur. Konsol kapandı → ret (EOF işareti kuyrukta kalır)."""
    def ask(tool_name, arguments):
        from mind import approval   # CT1 B6: ham argüman (dosya içeriği) dökülmez; iş + kısaltılmış ayrıntı
        print(f"\n[KRİTİK ONAY] Araç: {tool_name} | {approval.console_detail(tool_name, arguments)}")
        try:
            ans = _console_answer(input_q, "Bu işlemi onaylıyor musun? (e/H): ")
        except EOFError:
            return False
        return ans.strip().lower() in ("e", "evet", "y", "yes")
    return ask
