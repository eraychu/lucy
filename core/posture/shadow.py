"""PostureMachine gölge modu (Faz 1).

Frontend'in GERÇEK poz geçişleri (kullanıcının gördüğü) buraya bildirilir.
Makine aynı isteğe kendi kararını verir; karar farklıysa `posture_shadow`
kategorisinde SAPMA loglanır. Makine hiçbir şeyi değiştirmez: her gözlemden
sonra gerçek duruma hizalanır. Sapma yalnız bilinen hatalarda görülene kadar
otorite devreye alınmaz.
"""
from __future__ import annotations

import threading
import time
from collections import deque

from core.posture.machine import get_machine

_LOCK = threading.Lock()
_STATS = {"observed": 0, "divergent": 0}
_DIVERGENCES: deque[dict] = deque(maxlen=50)

# Kabuk çağıranları: yalnız komut yolları kullanıcı/otomatik; geri kalanı fizik.
_SHELL_CMD = {"cmd:user": "user", "cmd:auto": "auto", "cmd:stand": "user", "cmd:grab": "physical"}


def map_source(js_source: str) -> str:
    """Frontend poz izi kaynağını makine önceliğine çevir."""
    s = str(js_source or "").strip()
    if s.startswith("shell:"):
        caller = s[len("shell:"):]
        if caller.startswith("cmd:"):
            return _SHELL_CMD.get(caller, "auto")
        return "physical"  # _sit_on_ledge, _start_drop, _pump_moves, eventFilter...
    if s == "ws:lucy_state":
        return "rule"
    if s == "ws:pose":
        return "auto"
    if s.startswith("timer:"):
        return "physical"
    if s in ("test", "debug", "api", "user"):
        return "user"
    return "auto"


def observe(source: str, old: str, new: str, ignored: bool = False) -> dict:
    """Gerçek bir frontend geçişini makineyle karşılaştır."""
    m = get_machine()
    mapped = map_source(source)
    m.force(old)
    d = m.decide(new, mapped)
    actual_accepted = not ignored and old != new
    machine_accepted = d.accepted and d.new != old
    divergent = actual_accepted != machine_accepted
    m.force(new if actual_accepted else old)
    entry = {
        "ts": time.time(), "source": str(source), "mapped": mapped,
        "old": str(old), "new": str(new),
        "actual": "kabul" if actual_accepted else "ret",
        "machine": "kabul" if machine_accepted else "ret",
        "why": d.reason, "divergent": divergent,
    }
    with _LOCK:
        _STATS["observed"] += 1
        if divergent:
            _STATS["divergent"] += 1
            _DIVERGENCES.append(entry)
    if divergent:
        try:
            from core.system_log import system_log

            system_log("warning", "posture_shadow",
                       f"SAPMA {source}({mapped}) {old}->{new}: gerçek={entry['actual']} "
                       f"makine={entry['machine']} ({d.reason})", echo_console=False)
        except Exception:
            pass
    return entry


def stats() -> dict:
    with _LOCK:
        return {**_STATS, "machine": get_machine().snapshot(), "last": list(_DIVERGENCES)[-10:]}


def reset() -> None:
    with _LOCK:
        _STATS.update(observed=0, divergent=0)
        _DIVERGENCES.clear()
