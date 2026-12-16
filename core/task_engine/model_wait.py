"""Model outages inside a long job (12-16 long jobs): the job waits for the model, it does not die of it.

Eray: a job he leaves running ("until I'm back") must keep going; a provider blink is not a reason to stop. Inside a
mission thread (`scope`, opened by `Engine.run`) every model call of the job - planner, worker, the hands' lines and
executor, the screen check - goes through `call` / `create`: a TRANSIENT error (no network, timeout, rate limit /
overload / 5xx, no credit, no usable key) parks THIS call (cancel-aware wait, growing pause) and retries the same
request, so the job keeps its place. Anything else is raised unchanged (the caller's honest error path).

Code decides nothing about the job here: whether it is worth continuing stays with the loop fuse and the progress
judge. It only refuses to turn an outage into a verdict, and tells the engine (`on_down` / `on_back`) so the mission
record shows the wait and Eray is reached when only he can fix it (credit, a key: `Down.eray_gerek`).

Outside a scope (Eray's live turn, tools, tests) `create` is `llm_gateway.create` unchanged: a live turn answers now.
"""
from __future__ import annotations

import contextlib
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

# Engineering bound (ADR-044), not a behaviour clock: the pause before the n-th retry of one call (the last value
# repeats). A dead provider costs one failed request per pause; a short blip is retried within seconds.
BACKOFF_SN: tuple = (10.0, 30.0, 60.0, 120.0, 300.0, 600.0, 900.0)
# Engineering bound (ADR-044): an overload / timeout that outlives this many tries of the SAME request (~3 h) is handed
# to the caller's honest error path (a request-specific 5xx must not wait forever; the step loop re-asks fresh). No
# bound for no network / no credit / no key: those are waits for the world or for Eray.
TEKRAR_SINIRI = 14
# A credit / key wait asks the provider again (re-opens keys closed for "no balance") from this try on (~2 min in).
YENIDEN_SOR_DENEME = 4
# Engineering bound: a hands request that waited this long goes out with a note that the screen may have changed.
EKRAN_ESKIDI_SN = 60.0
EKRAN_ESKIDI = ("[Model {dk} dk yanıt vermedi; bu arada ekran değişmiş olabilir. Sonraki adımdan önce pencereyi yeniden "
                "oku; eski öğe numaralarına ve koordinatlara güvenme.]")

KREDI, ANAHTAR, AG, ZAMAN, YOGUN = "kredi", "anahtar", "ag", "zaman", "yogun"
_ERAY_GEREK = frozenset({KREDI, ANAHTAR})
_TR = {KREDI: "model kredisi bitti", ANAHTAR: "model anahtarı geçersiz ya da hiç kullanılabilir model yok",
       AG: "internet bağlantısı yok", ZAMAN: "model zaman aşımına uğradı", YOGUN: "model sağlayıcısı yoğun ya da hata veriyor"}
_BILLING = ("insufficient balance", "insufficient credits", "payment required", "insufficient_quota",
            "credit balance is too low")
_BUSY = ("rate limit", "rate_limit", "overloaded", "too many requests", "temporarily unavailable", "service unavailable",
         "try again later", "bad gateway", "gateway timeout", "internal server error")
_NO_KEY = ("kullanılabilir llm sağlayıcısı", "invalid api key", "invalid x-api-key", "incorrect api key",
           "authentication_error")
_NET_TYPES = ("Offline", "APIConnectionError", "ConnectError", "ConnectionError", "ConnectionResetError",
              "ConnectionRefusedError", "ConnectionAbortedError", "RemoteProtocolError", "gaierror", "URLError",
              "NetworkError", "ProxyError", "SSLError")
_TIME_TYPES = ("APITimeoutError", "ReadTimeout", "ConnectTimeout", "TimeoutException", "TimeoutError", "timeout",
               "PoolTimeout", "WriteTimeout")


class Cancelled(RuntimeError):
    """The job was stopped while its model call waited for the model (Eray's stop, the kill switch)."""


@dataclass(frozen=True)
class Down:
    tur: str
    ayrinti: str = ""

    @property
    def eray_gerek(self) -> bool:
        """Only Eray can fix it (credit, a key): waiting alone will not bring the model back."""
        return self.tur in _ERAY_GEREK

    def metin(self) -> str:
        return _TR.get(self.tur, self.tur) + (f" ({self.ayrinti})" if self.ayrinti else "")


def _status(e: BaseException) -> int | None:
    for v in (getattr(e, "status_code", None), getattr(e, "status", None),
              getattr(getattr(e, "response", None), "status_code", None)):
        try:
            if v is not None:
                return int(v)
        except (TypeError, ValueError):
            continue
    return None


def of(exc: BaseException) -> Down | None:
    """A transient model outage (-> Down) or an ordinary error (-> None). Reads the exception and its explicit causes
    (`raise X from Y`; never an implicit `__context__`: a bug raised while handling a 429 is a bug, not an outage): type
    names, the HTTP status and the provider's own wording (the same billing / overload family `llm_gateway` reads). A
    403 is no key only when the provider says so (a moderation 403 is not an outage)."""
    from core.budget_pause import BudgetPaused

    if isinstance(exc, (BudgetPaused, Cancelled)):
        return None
    try:
        from core.llm_gateway import RunawayLoop

        if isinstance(exc, RunawayLoop):   # a loop of our own, not an outage
            return None
    except ImportError:
        pass
    chain: list[BaseException] = []
    e: BaseException | None = exc
    while e is not None and len(chain) < 5 and e not in chain:
        chain.append(e)
        e = e.__cause__
    for x in chain:
        name = type(x).__name__
        text = str(x or "").lower()
        detail = f"{name}: {str(x)[:120]}"
        st = _status(x)
        if st == 402 or any(h in text for h in _BILLING):
            return Down(KREDI, detail)
        if st == 401 or any(h in text for h in _NO_KEY):
            return Down(ANAHTAR, detail)
        if st == 429 or (st is not None and st >= 500) or any(h in text for h in _BUSY):
            return Down(YOGUN, detail)
        if st == 408 or name in _TIME_TYPES:
            return Down(ZAMAN, detail)
        if name in _NET_TYPES or isinstance(x, ConnectionError):
            return Down(AG, detail)
    return None


# ---------------------------------------------------------------- the scope (one per mission thread)
@dataclass
class _Scope:
    stop_wait: Callable[[float], bool]                        # wait `sec`; True = the job was stopped meanwhile
    cancelled: Callable[[], bool]
    on_down: Callable[[Down, float, int], None] | None = None   # (outage, seconds waited so far, failed tries)
    on_back: Callable[[Down, float], None] | None = None        # the model answered again after an outage


_TL = threading.local()


@contextlib.contextmanager
def scope(*, stop_wait: Callable[[float], bool], cancelled: Callable[[], bool],
          on_down: Callable[[Down, float, int], None] | None = None,
          on_back: Callable[[Down, float], None] | None = None):
    prev = getattr(_TL, "scope", None)
    _TL.scope = _Scope(stop_wait, cancelled, on_down, on_back)
    try:
        yield _TL.scope
    finally:
        _TL.scope = prev


def active() -> bool:
    return getattr(_TL, "scope", None) is not None


def _pause(n: int) -> float:
    return float(BACKOFF_SN[min(max(n, 1), len(BACKOFF_SN)) - 1])


_RAISE = object()


def call(fn: Callable[..., Any], *args, stopped: Any = _RAISE, tazele: Callable[[float], None] | None = None,
         **kw) -> Any:
    """`fn(*args, **kw)`; inside a scope a transient outage waits and retries the same call. A stop during the wait
    returns `stopped` (or raises `Cancelled` when none is given). `tazele(waited_sec)` runs once before a retry that
    waited `EKRAN_ESKIDI_SN` or more (the hands note that the screen may have changed). Outside a scope: `fn` unchanged."""
    s: _Scope | None = getattr(_TL, "scope", None)
    if s is None:
        return fn(*args, **kw)
    t0: float | None = None
    down: Down | None = None
    tries = 0
    while True:
        if s.cancelled():
            if stopped is _RAISE:
                raise Cancelled("iş durduruldu (model beklenirken)")
            return stopped
        try:
            out = fn(*args, **kw)
        except Exception as exc:  # noqa: BLE001 - classified below; anything not transient is raised unchanged
            d = of(exc)
            if d is None or (d.tur in (YOGUN, ZAMAN) and tries + 1 >= TEKRAR_SINIRI):
                raise
            tries += 1
            down = d
            t0 = time.monotonic() if t0 is None else t0
            _log_down(d, tries)
            if s.on_down is not None:
                try:
                    s.on_down(d, time.monotonic() - t0, tries)
                except Exception:  # noqa: BLE001 - the record of a wait must never end the wait
                    _swallowed()
            if s.stop_wait(_pause(tries)):
                if stopped is _RAISE:
                    raise Cancelled("iş durduruldu (model beklenirken)") from exc
                return stopped
            if d.eray_gerek and tries >= YENIDEN_SOR_DENEME:
                _yeniden_sor()
            if tazele is not None and time.monotonic() - t0 >= EKRAN_ESKIDI_SN:
                try:
                    tazele(time.monotonic() - t0)
                except Exception:  # noqa: BLE001 - a note that could not be added never blocks the retry
                    _swallowed()
                tazele = None
            continue
        if down is not None and s.on_back is not None:
            try:
                s.on_back(down, time.monotonic() - (t0 or time.monotonic()))
            except Exception:  # noqa: BLE001
                _swallowed()
        return out


def wrap(fn: Callable[..., Any] | None, stopped: Any = _RAISE) -> Callable[..., Any] | None:
    """`fn` with `call` around it (None stays None)."""
    if fn is None:
        return None

    def _w(*args, **kw):
        return call(fn, *args, stopped=stopped, **kw)
    return _w


def create(purpose: str = "chat", timeout=None, **kw):
    """`llm_gateway.create` with the scope's outage wait (plain outside a scope)."""
    from core import llm_gateway

    return call(llm_gateway.create, purpose, timeout=timeout, **kw)


def create_eller(purpose: str = "eller", timeout=None, **kw):
    """`create` for the hands: after a long wait the same conversation goes out with a note that the screen may have
    changed (the next step re-reads the window instead of acting on old element ids / coordinates)."""
    from core import llm_gateway

    msgs = kw.get("messages")

    def tazele(sn: float) -> None:
        if isinstance(msgs, list):
            msgs.append({"role": "user", "content": EKRAN_ESKIDI.format(dk=max(1, int(sn // 60)))})

    return call(llm_gateway.create, purpose, timeout=timeout, tazele=tazele, **kw)


def _yeniden_sor() -> None:
    """A credit / key wait: re-open the keys closed for "no balance" so the next try really asks the provider (Eray may
    have topped up); a 402 closes them again."""
    try:
        from core import llm_gateway

        llm_gateway.billing_retry()
    except Exception:  # noqa: BLE001 - the wait goes on
        _swallowed()


def _log_down(d: Down, tries: int) -> None:
    if tries not in (1, 3, 6) and tries % 10:
        return
    try:
        from core.jarvis_log import get_logger

        get_logger("task_engine.model_wait").warning("görev modeli bekliyor (%d. deneme): %s", tries, d.metin())
    except ImportError:
        pass


def _swallowed() -> None:
    from core.jarvis_log import swallowed

    swallowed()
