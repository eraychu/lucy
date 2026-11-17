import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Üretim loglarını kirletme: geçici klasör (jarvis_log import'undan ÖNCE ayarlanmalı).
import os as _os
import tempfile as _tempfile

_os.environ.setdefault("JARVIS_LOG_DIR", _tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core import jarvis_log as jl


def main():
    jl.setup_logging("test")
    jl.setup_logging("test")  # ikinci çağrı sorunsuz geçmeli
    log = jl.get_logger("test")
    log.info("normal satir")
    print("stdout satiri sk-ABCDEFGHIJKLMNOP1234 gizlenmeli")
    try:
        1 / 0
    except Exception:
        jl.swallowed("test")
    jl.log_event("test_event", deger=1, anahtar="gsk_ABCDEFGHIJKL1234")

    def boom():
        raise ValueError("thread hatasi")

    t = threading.Thread(target=boom, name="BoomThread")
    t.start()
    t.join()

    main_log = jl.LOG_FILE.read_text(encoding="utf-8")
    assert "normal satir" in main_log, "ana log yazilmadi"
    assert "stdout satiri" in main_log, "stdout yansitilmadi"
    assert "sk-ABCDEFGHIJKLMNOP1234" not in main_log, "sir maskelenmedi"
    assert "Thread çöktü [BoomThread]" in main_log and "thread hatasi" in main_log, "thread hatasi yok"
    assert "ZeroDivisionError" in jl.SWALLOWED_FILE.read_text(encoding="utf-8"), "swallowed yazilmadi"
    ev = jl.EVENT_FILE.read_text(encoding="utf-8")
    assert "test_event" in ev and "gsk_ABCDEFGHIJKL1234" not in ev, "olay logu hatali"
    print("LOG TESTI GECTI")


if __name__ == "__main__":
    main()
