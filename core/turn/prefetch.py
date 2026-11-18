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
        _JOBS[name] = (str(key), fut)


def take(name: str, key: str, timeout: float, default=MISSING):
    """Aynı anahtarla başlatılmış işin sonucu. İş yoksa/anahtar farklıysa MISSING; hata/zaman aşımı → default."""
    with _LOCK:
        job = _JOBS.get(name)
        if job is None or job[0] != str(key):
            return MISSING
        del _JOBS[name]
    try:
        return job[1].result(timeout=max(0.0, float(timeout)))
    except FutureTimeout:
        _note(name, f"zaman aşımı ({timeout:.1f} sn)")
        return default
    except Exception as exc:  # noqa: BLE001 — ön-getirme hatası turu düşürmesin
        _note(name, f"hata {type(exc).__name__}: {exc}")
        return default


def clear() -> None:
    with _LOCK:
        _JOBS.clear()


def _note(name: str, msg: str) -> None:
    from core.system_log import system_log

    system_log("warning", "prefetch", f"{name}: {msg}", echo_console=False)
