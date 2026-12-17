"""One local, discardable decode. No publication to the dialog or tool queues."""
import threading
import time


class PauseDecode:
    def __init__(self, decode):
        self._value = None
        self._done = threading.Event()
        self.started = time.monotonic()
        self.elapsed_ms = 0.0

        def run():
            try:
                self._value = decode()
            except (RuntimeError, ValueError, OSError, TypeError, ArithmeticError):
                # Final synchronous transcription owns error reporting.
                self._value = None
            finally:
                self.elapsed_ms = (time.monotonic() - self.started) * 1000
                self._done.set()

        threading.Thread(target=run, daemon=True, name="voice-pause").start()

    def done(self):
        return self._done.is_set()

    def result(self):
        self._done.wait()
        return self._value
