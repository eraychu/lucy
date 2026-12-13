"""Merkezi sistem günlüğü: backend + frontend olaylarını tek yerde birleştirir.

- `logs/system.log`: her satır `[YYYY-MM-DD HH:MM:SS.mmm] [LEVEL] [MODÜL] mesaj`
- Renkli canlı terminal: `sys.__stdout__` (run_jarvis3d penceresi) — seviyeye göre ANSI
- Bellek halkası (deque 500): `/api/client-log/recent` ile debugPanel'in okuduğu son satırlar

`core/jarvis_log.setup_logging()` çağrıldığında kök "jarvis" logger'ına bir
forwarding handler takılır; böylece mevcut tüm `get_logger()` ve `print()` (tee
üzerinden) kayıtları da system.log'a akar. Çift yazımı önlemek için tee kaynaklı
(`jarvis.stdout`/`jarvis.stderr`) kayıtlar konsola tekrar basılmaz.
"""
from __future__ import annotations

import logging
import re
import sys
import threading
import time
from collections import deque
from logging.handlers import RotatingFileHandler

from core.data_paths import automated_tag as _automated_tag

from core.data_paths import log_dir as _log_dir

LOG_DIR = _log_dir()
SYSLOG_FILE = LOG_DIR / "system.log"
# Automated runs (isolated data root) tag every line, so Eray's sessions are never confused with a harness run.
_AUTO = f"[{_automated_tag()}] " if _automated_tag() else ""
RING_MAX = 500
MAX_BYTES = 5_000_000
BACKUPS = 8   # 40 MB of system.log: a week-long unattended run keeps its days for the daily record

_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{12,}|gsk_[A-Za-z0-9]{12,}|AIza[A-Za-z0-9_\-]{20,}|Bearer\s+[A-Za-z0-9._\-]{16,})"
)
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_RESET = "\x1b[0m"
_CYAN = "\x1b[36m"
_COLORS = {10: "\x1b[90m", 20: "\x1b[32m", 30: "\x1b[33m", 40: "\x1b[31m", 50: "\x1b[35;1m"}
_LEVELS = {10: "DEBUG", 20: "INFO", 30: "WARNING", 40: "ERROR", 50: "CRITICAL"}
_NAMES = {"debug": 10, "info": 20, "warning": 30, "warn": 30, "error": 40, "critical": 50, "fatal": 50}

_ring: deque = deque(maxlen=RING_MAX)
_lock = threading.Lock()
_setup_done = False
_file_logger: logging.Logger | None = None
_forward_attached = False


def _redact(text: str) -> str:
    try:
        try:
            from core.secret_filter import redact_token   # 6l: Lucy's own API token never reaches system.log / the ring

            text = redact_token(text)
        except Exception:  # noqa: BLE001, S110 — the log path never logs about itself
            pass
        return _SECRET_RE.sub("[GİZLİ]", text)
    except Exception:
        return text


def _ts() -> str:
    now = time.time()
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)) + f".{int((now % 1) * 1000):03d}"


def _level_no(level) -> int:
    if isinstance(level, str):
        return _NAMES.get(level.strip().lower(), 20)
    try:
        return int(level)
    except Exception:
        return 20


def _level_name(levelno: int) -> str:
    return _LEVELS.get(levelno, str(levelno))


def setup_system_log() -> logging.Logger:
    """system.log dosya logger'ını (bir kez) kurar."""
    global _setup_done, _file_logger
    with _lock:
        if _setup_done and _file_logger is not None:
            return _file_logger
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        lg = logging.getLogger("jarvis.system.file")
        lg.setLevel(logging.DEBUG)
        lg.propagate = False
        if not lg.handlers:
            try:
                fh = RotatingFileHandler(SYSLOG_FILE, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
                fh.setFormatter(logging.Formatter("%(message)s"))
                lg.addHandler(fh)
            except Exception:
                pass
        _file_logger = lg
        _setup_done = True
        return lg


def system_log(level, module, message, *, echo_console: bool = True) -> None:
    """Tek giriş noktası: halkaya + system.log'a yazar; istenirse renkli konsola basar."""
    try:
        lg = setup_system_log()
        levelno = _level_no(level)
        msg = _redact(str(message)).replace("\r", "")
        module = (str(module or "?").strip() or "?")[:40]
        line = f"[{_ts()}] [{_level_name(levelno)}] {_AUTO}[{module}] {msg}"
        with _lock:
            _ring.append(line)
        try:
            lg.log(levelno, line)
        except Exception:
            try:
                with open(SYSLOG_FILE, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except Exception:
                pass
        if echo_console:
            out = getattr(sys, "__stdout__", None)
            if out is not None:
                try:   # first-minute S3 / R2a: the console has its own writer thread; a stuck console never blocks the caller
                    from core import console_out

                    color = _COLORS.get(levelno, "")
                    console_out.write(out, f"{color}{line}{_RESET}\n", flush=True)
                except Exception:
                    pass
    except Exception:
        pass


def recent(n: int = 50) -> list:
    """Son `n` sistem log satırı."""
    try:
        with _lock:
            items = list(_ring)
        return items[-max(1, n):]
    except Exception:
        return []


def ring_size() -> int:
    try:
        with _lock:
            return len(_ring)
    except Exception:
        return 0


class _ForwardHandler(logging.Handler):
    """Kök `jarvis` logger'ındaki kayıtları system.log'a yönlendirir."""

    def emit(self, record):
        try:
            name = record.name or ""
            module = name.split(".")[-1] if name else "?"
            msg = record.getMessage()
            if record.exc_info:
                try:
                    msg = msg + "\n" + logging.Formatter().formatException(record.exc_info)
                except Exception:
                    pass
            echo = name not in ("jarvis.stdout", "jarvis.stderr")
            system_log(record.levelno, module, msg, echo_console=echo)
        except Exception:
            pass


def attach_root_forwarder(root_logger: logging.Logger) -> None:
    """Kök logger'a (bir kez) forwarding handler takar."""
    global _forward_attached
    try:
        if _forward_attached:
            return
        handler = _ForwardHandler()
        handler.setLevel(logging.DEBUG)
        root_logger.addHandler(handler)
        _forward_attached = True
        setup_system_log()
        system_log("info", "system", f"system.log etkin -> {SYSLOG_FILE}")
    except Exception:
        pass


if __name__ == "__main__":
    setup_system_log()
    system_log("info", "selftest", "merhaba system.log")
    system_log("warning", "selftest", "uyarı satırı")
    system_log("error", "selftest", "hata satırı")
    print("recent:", recent(5))
