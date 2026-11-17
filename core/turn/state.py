"""TurnState — sesli turun söz kesme (barge-in) durumu, açık geçişlerle.

Eskiden `barge_state = {"halted": bool}` sözlüğü 20 yerde elle değiştiriliyordu;
neden değiştiği görünmüyordu. Şimdi her geçiş bir nedenle kaydedilir:

    turn.halt("kullanıcı araya girdi")   # konuşma kesildi, sürdürülebilir
    turn.resume("onay/başka kişiye hitap")
    turn.clear("yeni komut / durdur")    # kesinti bitti, sürdürülmeyecek
    turn.halted                          # bool
"""
from __future__ import annotations

import threading
import time
from collections import deque


class TurnState:
    IDLE = "idle"
    HALTED = "halted"

    def __init__(self) -> None:
        self._state = self.IDLE
        self._lock = threading.Lock()
        self.history: deque[tuple[float, str, str, str]] = deque(maxlen=40)

    @property
    def halted(self) -> bool:
        return self._state == self.HALTED

    @property
    def state(self) -> str:
        return self._state

    def _go(self, new: str, reason: str) -> None:
        with self._lock:
            old, self._state = self._state, new
            if old != new:
                self.history.append((time.time(), old, new, str(reason or "")[:80]))

    def halt(self, reason: str = "") -> None:
        self._go(self.HALTED, reason or "söz kesildi")

    def resume(self, reason: str = "") -> None:
        self._go(self.IDLE, reason or "kaldığı yerden sürdü")

    def clear(self, reason: str = "") -> None:
        self._go(self.IDLE, reason or "kesinti kapandı")
