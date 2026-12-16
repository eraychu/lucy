"""Reaching Eray while he is away (12-16 long jobs): his phone when he paired a Telegram bot; otherwise the absence
record the desk already wrote is what he sees on return (nothing more is sent anywhere).

Only `ResultDesk` calls this, only while he is away, only for what he must know: his job finished (verified) or failed,
or it waits on him (a red-line approval, a model outage only he can fix). The words are hers: her brain turns the job
status into a short message (`summarize_for_speech`, the same path that voices any job status); when her brain cannot
answer (often the very outage being reported) the plain status goes. The recipient is the ONE paired chat
(`core/kanal/telegram.py`); nothing here chooses it. It runs on a daemon thread: a slow network never holds the job.
"""
from __future__ import annotations

import threading
from typing import Any, Callable

_TALIMAT = ("Eray bilgisayarın başında değil; ona telefonuna Telegram'dan kısa bir mesaj yazıyorsun. Aşağıdaki iş "
            "durumunu kendi sözünle, bir iki cümlede söyle. Yalnız durumdaki olguları kullan; uydurma, söz verme.")
_GOREV_KIRP = 160   # engineering bound (ADR-044): the job's goal inside one phone message


def _swallowed() -> None:
    from core.jarvis_log import swallowed

    swallowed()


def paired() -> bool:
    """A Telegram bot is paired AND this is Eray's own Lucy (an isolated dev / test copy never messages him)."""
    try:
        from core import data_paths
        from core.kanal import telegram

        if data_paths.isolated_root() is not None:
            return False

        return bool(telegram.status().get("eslesmis"))
    except Exception:  # noqa: BLE001 - no channel module / unreadable env: not paired
        _swallowed()
        return False


def _her_words() -> Callable[[str], str] | None:
    try:
        from core.task_engine import hooks

        fn = getattr(hooks._S.get("jarvis"), "summarize_for_speech", None)
    except Exception:  # noqa: BLE001
        _swallowed()
        return None
    if not callable(fn):
        return None
    return lambda status: str(fn(status, instruction=_TALIMAT, fallback=status) or "")


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gorev", msg, echo_console=False)
    except (ImportError, OSError, TypeError):
        _swallowed()


def telefon(m: Any, kind: str, text: str, *, writer: Callable[[str], str] | None = None,
            sender: Callable[..., str] | None = None, wait: bool = False) -> threading.Thread | None:
    """Send Eray one message about job `m` (`kind`: done / failed / need_input / blocked). None when no bot is
    paired (then the absence record is the whole report). `wait` joins the sender (tests)."""
    if sender is None and not paired():
        return None
    goal = " ".join(str(getattr(m, "goal", "") or "").split())[:_GOREV_KIRP]
    status = f"İş: {goal}. Durum: {str(text or '').strip()}"

    def _go() -> None:
        line = status
        try:
            w = writer or _her_words()
            if w is not None:
                line = w(status).strip() or status
        except Exception:  # noqa: BLE001 - her brain may be the thing that is down: the plain status goes
            _swallowed()
        try:
            if sender is None:
                from core.kanal import telegram

                res = telegram.message_eray(metin=line)
            else:
                res = sender(metin=line)
        except Exception as exc:  # noqa: BLE001
            _swallowed()
            res = f"GÖNDERME HATASI: {type(exc).__name__}"
        ok = str(res or "").startswith("GÖNDERİLDİ")
        _log("info" if ok else "warning", f"Eray'a telefondan ({kind}, {getattr(m, 'id', '?')}): "
                                         + ("gönderildi" if ok else str(res)[:160]))

    th = threading.Thread(target=_go, name="eray-telefon", daemon=True)
    th.start()
    if wait:
        th.join(30)
    return th
