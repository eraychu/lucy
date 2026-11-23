"""Brain shutdown vs the learning worker (2026-11-23 perf-bugs A4): close() used to set `_learn_queue = None`, so a
worker finishing a slow item after the 4 s join, or a turn committing during shutdown, hit None (AttributeError)."""
from __future__ import annotations

import queue
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.brain as brain  # noqa: E402

FAILS: list[str] = []
ERRORS: list[str] = []


def check(name: str, cond: bool) -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}")
    if not cond:
        FAILS.append(name)


threading.excepthook = lambda a: ERRORS.append(repr(a.exc_value))
started, release = threading.Event(), threading.Event()


def slow_learn(*_a, **_kw):
    started.set()
    release.wait(5)


brain.learn_from_message = slow_learn
j = brain.Jarvis.__new__(brain.Jarvis)
j._closed = False
j._learn_client = None
j._learn_queue = queue.Queue()
j._learn_worker = threading.Thread(target=j._learning_loop, daemon=True)
j._learn_worker.start()
j._learn_queue.put(("merhaba", []))
started.wait(2)

orig_join = threading.Thread.join
j._learn_worker.join = lambda timeout=None: orig_join(j._learn_worker, 0.05)   # join times out mid-item
j.close()
check("queue object survives close (never None)", j._learn_queue is not None)
try:
    j._learn_queue.put(("geç tur", []))   # a late put after close must not raise either
    check("put after close does not raise", True)
except Exception as exc:  # noqa: BLE001
    check(f"put after close does not raise ({exc!r})", False)
release.set()
orig_join(j._learn_worker, 2)
time.sleep(0.05)
check("worker exits cleanly on the sentinel", not j._learn_worker.is_alive())
check("no exception in the worker thread", not ERRORS)

if FAILS:
    sys.exit(1)
print("OK")
