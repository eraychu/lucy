"""Uygulama yaşam döngüsü: tek kapanış yolu + beyin (ses döngüsü) durumu.

Sorun: tüm işçiler daemon thread; pencere kapanınca öldürülüyor, kaydedici/akışlar düzgün
kapanmıyordu. Beyin thread'i çökünce de pencere sessizce "beyinsiz" yaşamaya devam ediyordu.

    from core import lifecycle
    lifecycle.register("omni", omni_watch.stop)   # kapanışta çağrılır (ters sırada)
    lifecycle.shutdown(timeout=3.0)              # Qt aboutToQuit / SIGINT
    lifecycle.brain_state("down", "RuntimeError: ...")
    lifecycle.status()                           # /api/debug/health
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import threading
import time
from typing import Any, Callable

_LOCK = threading.Lock()
_HOOKS: list[tuple[str, Callable[[], None]]] = []
_STOP = threading.Event()
_DONE = threading.Event()
_QUIT_CB: list[Callable[[], None]] = []
_REPORT: list[str] = []
_BRAIN: dict[str, Any] = {"state": "başlamadı", "since": time.time(), "restarts": 0, "last_error": ""}


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log
        system_log(level, "lifecycle", msg)
    except Exception:
        _swallowed()


def register(name: str, stop_fn: Callable[[], None]) -> None:
    """Kapanışta çağrılacak durdurucu. Aynı ad ikinci kez kaydedilirse eskisinin yerine geçer."""
    with _LOCK:
        _HOOKS[:] = [(n, f) for n, f in _HOOKS if n != name]
        _HOOKS.append((name, stop_fn))


def stopping() -> bool:
    return _STOP.is_set()


def set_quit_callback(fn: Callable[[], None]) -> None:
    """Uygulamayı (Qt) kapatan fonksiyon; başka thread'den güvenle çağrılabilir olmalı."""
    _QUIT_CB[:] = [fn]


CTRL_C_WINDOW_SEC = 3.0
_LAST_INTERRUPT = [0.0]


def on_interrupt(now: float | None = None) -> bool:
    """Konsol Ctrl+C: tek basış KAPATMAZ (Eray terminalden yazı kopyalarken Lucy kapanıyordu — canlı test 3b,
    2026-11-19, iki kez). `CTRL_C_WINDOW_SEC` içinde ikinci basış kapatır. Kapattıysa True."""
    import time as _time

    t = _time.monotonic() if now is None else float(now)
    if t - _LAST_INTERRUPT[0] <= CTRL_C_WINDOW_SEC:
        _LAST_INTERRUPT[0] = 0.0
        request_quit("Ctrl+C (iki kez)")
        return True
    _LAST_INTERRUPT[0] = t
    _log("info", "Ctrl+C alındı (kopyalama olabilir); kapatmak için 3 sn içinde tekrar bas")
    print(f"\n[Lucy] Kapatmak için {CTRL_C_WINDOW_SEC:g} sn içinde tekrar Ctrl+C'ye bas. "
          "(Terminalden kopyalarken tek basış kapatmaz.)")
    return False


def request_quit(reason: str = "") -> None:
    """Herhangi bir thread'den: uygulamayı kapat (Qt varsa onun üzerinden → aboutToQuit → shutdown)."""
    _log("info", f"kapanış istendi: {reason or '-'}")
    try:   # who asked her to end: the launcher's trace (logs/launcher.jsonl) tells a deliberate quit from a crash
        from core.data_paths import real_data
        if real_data():   # tests / tools must not leave a marker in Lucy's real logs
            from tools import launch_guard
            launch_guard.write_quit_marker(reason)
    except Exception:  # noqa: BLE001 - a marker never blocks the quit
        _swallowed()
    if _QUIT_CB:
        try:
            _QUIT_CB[0]()
            return
        except Exception:
            _swallowed()
    shutdown()


def shutdown(timeout: float = 3.0) -> list[str]:
    """Kayıtlı durdurucuları ters sırada çağır; toplam süre `timeout` ile sınırlı. Bir kez çalışır."""
    with _LOCK:
        if _STOP.is_set():
            hooks = []
        else:
            _STOP.set()
            hooks = list(reversed(_HOOKS))
    if not hooks:
        _DONE.wait(timeout)
        return list(_REPORT)
    deadline = time.monotonic() + max(0.5, timeout)
    for i, (name, fn) in enumerate(hooks):
        # Kalan süre, kalan durdurucular arasında paylaşılır: biri takılırsa diğerleri yine çalışır.
        left = (deadline - time.monotonic()) / (len(hooks) - i)
        if left <= 0:
            _REPORT.append(f"{name}: süre doldu (atlandı)")
            continue
        box: list[str] = []

        def _run(fn=fn, box=box):
            try:
                fn()
                box.append("durdu")
            except Exception as exc:
                box.append(f"hata {type(exc).__name__}: {exc}")

        th = threading.Thread(target=_run, name=f"stop-{name}", daemon=True)
        th.start()
        th.join(left)
        _REPORT.append(f"{name}: {box[0] if box else 'yanıt vermedi'}")
    _log("info", "kapanış: " + "; ".join(_REPORT))
    _DONE.set()
    return list(_REPORT)


def brain_state(state: str, error: str = "") -> None:
    """Beyin (ses döngüsü) durumu: 'up' | 'down' | 'gave_up' | 'stopped'."""
    with _LOCK:
        if state == "up" and _BRAIN["state"] in ("down",):
            _BRAIN["restarts"] += 1
        _BRAIN.update(state=state, since=time.time())
        if error:
            _BRAIN["last_error"] = error[:300]
    _log("warning" if state in ("down", "gave_up") else "info",
         f"beyin: {state}" + (f" ({error[:160]})" if error else ""))


def supervise(target: Callable[[], None], *, base_delay: float = 2.0, max_delay: float = 60.0,
              max_per_hour: int = 5, sleep: Callable[[float], None] = time.sleep) -> str:
    """Beyni çalıştır; çökerse geri çekilerek yeniden başlat.

    Dönüş: 'returned' (vedalaştı → çağıran uygulamayı kapatır), 'exit' (SystemExit/Ctrl+C),
    'gave_up' (saatte `max_per_hour`'dan fazla çöktü), 'stopping' (uygulama kapanıyor).
    """
    import traceback

    crashes: list[float] = []
    delay = base_delay
    while not _STOP.is_set():
        brain_state("up")
        started = time.monotonic()
        try:
            target()
        except (KeyboardInterrupt, SystemExit):
            brain_state("stopped")
            return "exit"
        except BaseException as exc:  # noqa: BLE001 — süpervizör her şeyi yakalamalı
            if _STOP.is_set():
                return "stopping"
            err = f"{type(exc).__name__}: {exc}"
            _log("error", "beyin çöktü:\n" + traceback.format_exc()[-3000:])
            brain_state("down", err)
            now = time.monotonic()
            crashes = [c for c in crashes if now - c < 3600] + [now]
            if len(crashes) > max_per_hour:
                brain_state("gave_up", err)
                return "gave_up"
            if now - started > 600:
                delay = base_delay  # uzun süre sağlıklı çalıştıysa geri çekilmeyi sıfırla
            sleep(delay)
            delay = min(max_delay, delay * 2)
            continue
        brain_state("stopped")
        return "returned"
    return "stopping"


def status() -> dict:
    try:   # slice 6h: how long each loop that must keep turning has been quiet (core/liveness)
        from core import liveness
        live = liveness.status()
    except Exception:  # noqa: BLE001 - a status view never fails the health call
        _swallowed()
        live = {}
    with _LOCK:
        return {"brain": {**_BRAIN, "for_sec": round(time.time() - _BRAIN["since"], 1)},
                "hooks": [n for n, _ in _HOOKS], "stopping": _STOP.is_set(), "report": list(_REPORT), "liveness": live}


def _reset_for_tests() -> None:
    with _LOCK:
        _HOOKS.clear()
        _QUIT_CB.clear()
        _REPORT.clear()
        _STOP.clear()
        _DONE.clear()
        _BRAIN.update(state="başlamadı", since=time.time(), restarts=0, last_error="")
