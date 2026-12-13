"""Tur ön-getirme: bir işi (ör. bellek geri çağırma) erken başlat, sonuç gerekince al.

Sesli modda router `jarvis.ask`'tan ÖNCE çağrılıyordu; `plan_turn` rota hazır geldiği için bellek
geri çağırmayı router bittikten SONRA seri yapıyordu (router + bellek toplamı bekleniyordu).
Şimdi diyalog döngüsü router'ı çağırmadan önce `start(...)` ile belleği başlatır; `ask` aynı
mesaj için `take(...)` ile hazır sonucu alır.

    prefetch.start("memory", mesaj, fn, mesaj)
    ...
    sonuc = prefetch.take("memory", mesaj, timeout=4.0)   # yoksa/uyuşmazsa MISSING

Tek iş parçacığı; aynı ad için yeni `start` öncekinin yerini alır. Hata/zaman aşımı → `default`.
"""
from __future__ import annotations

import threading
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

MISSING = object()

_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="turn_prefetch")
_LOCK = threading.Lock()
_JOBS: dict[str, tuple[str, Future]] = {}


def start(name: str, key: str, fn, *args, **kwargs) -> None:
    """`fn(*args)`'ı arka planda başlat; sonuç `take(name, key)` ile alınır."""
    fut = _POOL.submit(fn, *args, **kwargs)
    with _LOCK:
        old = _JOBS.get(name)
        _JOBS[name] = (str(key), fut)
    if old is not None:
        # The replaced job is never taken: a queued one is cancelled (fast ambient audio must not leave orphan embed
        # calls behind); a running one finishes in the background and its result is dropped (secfix6 LOW 5).
        old[1].cancel()


def take(name: str, key: str, timeout: float, default=MISSING, grace: float = 0.0):
    """Aynı anahtarla başlatılmış işin sonucu. İş yoksa/anahtar farklıysa MISSING; hata/zaman aşımı → default.

    Never slower than doing the work inline now: a job that has not started yet (queued behind other jobs) is
    cancelled and MISSING returned, so the caller computes inline at once; a running job started earlier, so waiting
    for it beats starting over. Past `timeout` a running job gets `grace` more seconds on the SAME future (a restart
    would redo the same slow embed/SQLite work behind it); only past `timeout + grace` (a hung job) is `default`
    returned. Both are engineering fuses (pass default=MISSING to fall back inline).
    """
    with _LOCK:
        job = _JOBS.get(name)
        if job is None or job[0] != str(key):
            return MISSING
        del _JOBS[name]
    fut = job[1]
    if not fut.done() and not fut.running() and fut.cancel():
        _note(name, "kuyrukta bekliyordu → satır içi")
        return MISSING
    waits = (float(timeout), float(grace)) if grace > 0 else (float(timeout),)
    for i, wait in enumerate(waits):
        try:
            return fut.result(timeout=max(0.0, wait))
        except FutureTimeout:
            if i + 1 < len(waits):
                _note(name, f"slow ({timeout:.1f} s) -> waiting on the same job, not restarting")
                continue
            _note(name, f"zaman aşımı ({sum(waits):.1f} sn)")
            return default
        except Exception as exc:  # noqa: BLE001 — ön-getirme hatası turu düşürmesin
            _note(name, f"hata {type(exc).__name__}: {exc}")
            return default
    return default


def discard(name: str) -> None:
    """Drop a started job nobody will take (its result is ignored; a running job finishes in the background)."""
    with _LOCK:
        job = _JOBS.pop(name, None)
    if job is not None:
        job[1].cancel()


def clear() -> None:
    with _LOCK:
        _JOBS.clear()


def _note(name: str, msg: str) -> None:
    from core.system_log import system_log

    system_log("warning", "prefetch", f"{name}: {msg}", echo_console=False)
