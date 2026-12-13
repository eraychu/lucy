"""One writer thread for her console (first-minute S3, R2a, 2026-12-13).

Why: `_Tee.write` (`core/jarvis_log`) and `system_log` (`core/system_log`) wrote to the console synchronously, in the
calling thread, while a logging handler lock was held. A console that stops reading (a conhost mouse selection under
QuickEdit, a paused window) blocked the brain, the server and even the liveness watchdog, so a frozen console could look
like a hung Lucy. Now the console is only ever written by this thread: callers put a line on a bounded queue and go on
(microseconds); the log FILES stay synchronous and complete. When the console is slow the OLDEST queued lines are
dropped (counted) and one note says how many once it reads again.

Engineering only. No behaviour of hers depends on it.
"""
from __future__ import annotations

import atexit
import threading
from collections import deque

MAX_LINES = 2000   # engineering: queued console writes kept while the console does not read


class ConsoleWriter:
    def __init__(self, max_lines: int = MAX_LINES):
        self._max = max(1, int(max_lines))
        self._q: deque = deque()
        self._cv = threading.Condition()
        self._thread: threading.Thread | None = None
        self._busy = False
        self._pending_drop = 0
        self.dropped_total = 0

    # ------------------------------------------------------------ producers (never block)
    def put(self, stream, text: str, flush: bool = False) -> None:
        if stream is None:
            return
        with self._cv:
            if len(self._q) >= self._max:
                self._q.popleft()
                self.dropped_total += 1
                self._pending_drop += 1
            self._q.append((stream, text, flush))
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="console-out", daemon=True)
                self._thread.start()
            self._cv.notify()

    def drain(self, timeout: float = 1.0) -> bool:
        """Wait (bounded) until everything queued is written; False when the console is still not reading."""
        import time

        end = time.monotonic() + max(0.0, timeout)
        with self._cv:
            while self._q or self._busy:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self._cv.wait(min(left, 0.05))
        return True

    def pending(self) -> int:
        with self._cv:
            return len(self._q)

    # ------------------------------------------------------------ the one consumer
    def _run(self) -> None:
        while True:
            with self._cv:
                while not self._q:
                    self._cv.wait()
                stream, text, flush = self._q.popleft()
                drop, self._pending_drop = self._pending_drop, 0
                self._busy = True
            try:
                if drop:
                    stream.write(f"[konsol: {drop} satır atlandı; tamamı log dosyalarında]\n")
                try:
                    stream.write(text)
                except UnicodeEncodeError:
                    enc = getattr(stream, "encoding", None) or "utf-8"
                    stream.write(text.encode(enc, "replace").decode(enc, "replace"))
                if flush:
                    stream.flush()
            except Exception:  # noqa: BLE001, S110 - a console that errors is simply skipped; the log files have the line
                pass
            finally:
                with self._cv:
                    self._busy = False
                    self._cv.notify_all()


DEFAULT = ConsoleWriter()


def write(stream, text: str, flush: bool = False) -> None:
    DEFAULT.put(stream, text, flush)


def drain(timeout: float = 1.0) -> bool:
    return DEFAULT.drain(timeout)


def _drain_at_exit() -> None:
    DEFAULT.drain(0.5)   # last lines of a normal exit / traceback reach the console; a stuck console costs half a second


atexit.register(_drain_at_exit)
