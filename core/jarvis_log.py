"""Merkezi loglama: dönen log dosyaları, stdout/stderr yansıtma, yakalanmamış hata kancaları, olay günlüğü."""
import faulthandler
import json
import logging
import re
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from core.data_paths import automated_tag as _automated_tag, log_dir as _data_log_dir

LOG_DIR = _data_log_dir()   # JARVIS_LOG_DIR, else the real logs/ only for Lucy's own process (core/data_paths.log_dir)
LOG_FILE = LOG_DIR / "jarvis.log"
SWALLOWED_FILE = LOG_DIR / "swallowed.log"
EVENT_FILE = LOG_DIR / "events.jsonl"
CRASH_FILE = LOG_DIR / "crash.log"
_AUTO = _automated_tag()   # "auto:<run>" for an automated run on an isolated data root (lines + events tagged)

_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{12,}|gsk_[A-Za-z0-9]{12,}|AIza[A-Za-z0-9_\-]{20,}|Bearer\s+[A-Za-z0-9._\-]{16,})"
)
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

def _mask_token(text: str) -> str:
    try:
        from core.secret_filter import redact_token

        return redact_token(text)
    except Exception:  # noqa: BLE001 — a filter never breaks logging
        return text


_setup_lock = threading.Lock()
_setup_done = False
_event_lock = threading.Lock()
_crash_fh = None
_swallow_seen = {}
_swallow_lock = threading.Lock()


class _RedactFilter(logging.Filter):
    """API anahtarı gibi sırların log dosyasına yazılmasını engeller."""

    def filter(self, record):
        try:
            msg = record.getMessage()
            masked = _mask_token(msg)   # 6l: Lucy's own API token (value and `token=` shape) never reaches a log file
            if _SECRET_RE.search(masked):
                masked = _SECRET_RE.sub("[GİZLİ]", masked)
            if masked != msg:
                record.msg = masked
                record.args = ()
        except Exception:
            pass
        return True


class _Tee:
    """Konsola yazmaya devam eder, aynı satırları log dosyasına da gönderir."""

    def __init__(self, stream, logger, level):
        self._stream = stream
        self._logger = logger
        self._level = level
        self._buf = ""
        self._lock = threading.Lock()

    def write(self, text):
        if not isinstance(text, str):
            try:
                text = text.decode("utf-8", "replace")
            except Exception:
                text = str(text)
        if self._stream is not None:
            try:   # the console is written by its own thread (core/console_out): a console that stops reading must never block a caller
                from core import console_out

                console_out.write(self._stream, text)
            except Exception:
                pass
        with self._lock:
            self._buf += text
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                line = _ANSI_RE.sub("", line.replace("\r", "")).rstrip()
                if line.strip():
                    try:
                        self._logger.log(self._level, line)
                    except Exception:
                        pass
            if len(self._buf) > 8000:
                self._buf = self._buf[-2000:]
        return len(text)

    def flush(self):
        if self._stream is not None:
            try:
                from core import console_out

                console_out.write(self._stream, "", flush=True)
            except Exception:
                pass

    def __getattr__(self, name):
        if self._stream is None:
            raise AttributeError(name)
        return getattr(self._stream, name)


def get_logger(name="jarvis"):
    return logging.getLogger(name if name.startswith("jarvis") else f"jarvis.{name}")


def setup_logging(app="jarvis"):
    """Bir kez çağrılır (tekrar çağrılırsa sessizce geçer). logs/ klasörünü ve kancaları kurar."""
    global _setup_done, _crash_fh
    with _setup_lock:
        if _setup_done:
            return get_logger()
        LOG_DIR.mkdir(parents=True, exist_ok=True)

        root = logging.getLogger("jarvis")
        root.setLevel(logging.DEBUG)
        root.propagate = False
        fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | " + (f"{_AUTO} | " if _AUTO else "")
                                + "%(threadName)s | %(message)s", "%Y-%m-%d %H:%M:%S")
        fh = RotatingFileHandler(LOG_FILE, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
        fh.setLevel(logging.INFO)
        fh.setFormatter(fmt)
        fh.addFilter(_RedactFilter())
        root.addHandler(fh)

        sw = logging.getLogger("jarvis.swallowed")
        sw.setLevel(logging.DEBUG)
        sw.propagate = False
        sh = RotatingFileHandler(SWALLOWED_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        sh.setFormatter(fmt)
        sh.addFilter(_RedactFilter())
        sw.addHandler(sh)

        out_logger = logging.getLogger("jarvis.stdout")
        err_logger = logging.getLogger("jarvis.stderr")
        sys.stdout = _Tee(sys.stdout, out_logger, logging.INFO)
        sys.stderr = _Tee(sys.stderr, err_logger, logging.WARNING)

        def _excepthook(exc_type, exc, tb):
            root.critical("Yakalanmamış hata", exc_info=(exc_type, exc, tb))
            try:
                sys.__excepthook__(exc_type, exc, tb)
            except Exception:
                pass

        def _thread_hook(args):
            name = args.thread.name if args.thread else "?"
            root.critical(f"Thread çöktü [{name}]", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

        def _unraisable(args):
            root.error(f"Yutulan hata (unraisable): {args.err_msg}", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

        sys.excepthook = _excepthook
        threading.excepthook = _thread_hook
        sys.unraisablehook = _unraisable

        try:
            from core import log_rotate   # crash.log is held open for the whole run: rotate it just BEFORE opening
            log_rotate.rotate_before_open(CRASH_FILE)
        except Exception:  # noqa: BLE001 - rotation is housekeeping; the crash file opens either way
            swallowed()
        try:
            _crash_fh = open(CRASH_FILE, "a", encoding="utf-8")
            faulthandler.enable(file=_crash_fh, all_threads=True)
        except Exception:
            pass

        # Tüm mevcut get_logger()/print() akışını birleşik logs/system.log'a da yönlendir.
        try:
            from core.system_log import attach_root_forwarder
            attach_root_forwarder(root)
        except Exception:
            pass

        _setup_done = True
        root.info("=" * 60)
        root.info(f"{app} başlatıldı | python {sys.version.split()[0]} | log: {LOG_FILE}")
        return root


_swallow_total = 0
_swallow_by_where: dict = {}


def swallowed_stats(top: int = 5) -> dict:
    """Faz 0: yutulan hata sayacı (debugPanel'de gösterilir)."""
    with _swallow_lock:
        items = sorted(_swallow_by_where.items(), key=lambda kv: kv[1], reverse=True)[:max(0, int(top))]
        return {"total": _swallow_total, "top": [{"where": w, "count": c} for w, c in items]}


def swallowed(note=""):
    """`except ...: pass` yerine çağrılır. Hatayı swallowed.log'a yazar; tekrar edenleri seyreltir."""
    et, ev, tb = sys.exc_info()
    if et is None:
        return
    try:
        caller = sys._getframe(1)
        where = f"{Path(caller.f_code.co_filename).name}:{caller.f_lineno}"
    except Exception:
        where = "?"
    key = (where, et.__name__, str(ev)[:80])
    now = time.monotonic()
    global _swallow_total
    with _swallow_lock:
        _swallow_total += 1
        _swallow_by_where[where] = _swallow_by_where.get(where, 0) + 1
        count, last = _swallow_seen.get(key, (0, 0.0))
        count += 1
        should_log = count == 1 or (now - last) >= 60.0
        _swallow_seen[key] = (0, now) if should_log else (count, last)
    if not should_log:
        return
    try:
        suffix = f" [{count} tekrar]" if count > 1 else ""
        logging.getLogger("jarvis.swallowed").debug(
            f"{where} {et.__name__}: {ev}{suffix} {note}".rstrip(),
            exc_info=(et, ev, tb) if count == 1 else None,
        )
    except Exception:
        pass


def log_event(kind, **fields):
    """Analiz için yapılandırılmış olay (STT sonucu, router kararı, gecikme...) -> logs/events.jsonl"""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind}
        rec.update(fields)
        if _AUTO:
            rec["auto"] = _AUTO
        line = _SECRET_RE.sub("[GİZLİ]", _mask_token(json.dumps(rec, ensure_ascii=False, default=str)))
        with _event_lock:
            if EVENT_FILE.exists() and EVENT_FILE.stat().st_size > 5_000_000:
                bak = EVENT_FILE.with_suffix(".jsonl.1")
                if bak.exists():
                    bak.unlink()
                EVENT_FILE.rename(bak)
            with open(EVENT_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception:
        pass


def log_exception(where=""):
    """Bir except bloğunun içinden: hatayı ana loga ERROR olarak yazar."""
    try:
        get_logger().error(f"Hata {where}".strip(), exc_info=True)
    except Exception:
        pass


def tail(n=60, path=None):
    """Log dosyasının son n satırını döndürür (hata ayıklama için)."""
    p = Path(path) if path else LOG_FILE
    try:
        return "".join(p.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)[-n:])
    except Exception:
        return ""


if __name__ == "__main__":
    print(tail(80))

