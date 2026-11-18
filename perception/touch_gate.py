"""Kanıtlı algı kapısı — fiziksel temas (ADR-033, ilke 13: "algı kanıtla kabul edilir").

Frontend dokunmayı yalnız ÖNERİR (ADR-002: frontend karar vermez). Masaüstü kabuğu (Qt, `body/`) Lucy'yi
gerçekten tutup tutmadığını bilir; bu modül iki tarafı çapraz doğrular:

- `shake`/`harsh_shake` ancak kabuk GERÇEKTEN sürüklerken, tutmanın ilk 400 ms'i geçtikten sonra ve
  oturma/iniş anından uzakta kabul edilir. (Canlı test 2026-11-18: her tutuşun ilk hız sıçraması, düşüş ve
  oturma anı "sert sallama" sayılıyordu → Lucy pencerede otururken "beni sallayıp durma" diyordu; ayrıca
  canlı sunucuya bağlanan bir test sayfası sahte sallama basıyordu.)
- `poke` sürükleme sırasında ya da bırakmadan hemen sonra hayalettir (tarayıcı bırakmada `click` üretir).

Kabuk hiç bağlanmadıysa (yalnız tarayıcı modu) kanıt kaynağı yoktur; eski davranış korunur.
Reddedilen her olay `system.log` `touch_gate` satırına düşer (teşhis için). Bayrak: `perception.touch_gate`.
"""
from __future__ import annotations

import threading
import time

GRAB_GRACE_SEC = 0.40      # tutma başlangıcındaki hız sıçraması sallama değildir
SETTLE_GRACE_SEC = 0.80    # oturma / iniş anı
POKE_AFTER_DRAG_SEC = 0.35  # bırakma sonrası tarayıcı click'i

_LOCK = threading.Lock()
_S = {"attached": False, "dragging": False, "grab_at": 0.0, "release_at": 0.0, "settle_at": 0.0}
_REJECTED: list[dict] = []


def _now() -> float:
    return time.monotonic()


# ------------------------------------------------------------------ kabuk bildirimleri (body/)
def shell_attached(on: bool = True) -> None:
    with _LOCK:
        _S["attached"] = bool(on)


def note_grab_start(at: float | None = None) -> None:
    with _LOCK:
        _S["attached"] = True
        _S["dragging"] = True
        _S["grab_at"] = _now() if at is None else at


def note_grab_end(at: float | None = None) -> None:
    with _LOCK:
        _S["dragging"] = False
        _S["release_at"] = _now() if at is None else at


def note_settle(at: float | None = None) -> None:
    """Oturma ya da iniş: pencere hızı sıfırlanır, bu sıçrama da sallama değildir."""
    with _LOCK:
        _S["settle_at"] = _now() if at is None else at


# ------------------------------------------------------------------ karar
def _enabled() -> bool:
    try:
        from core import config
        return bool(config.get("perception.touch_gate"))
    except (ImportError, KeyError):
        return True


def check(kind: str, region: str = "?", *, at: float | None = None) -> tuple[bool, str]:
    """(kabul, neden). Neden boşsa kabul."""
    k = str(kind or "").lower()
    if not _enabled():
        return True, ""
    t = _now() if at is None else at
    with _LOCK:
        s = dict(_S)
    if not s["attached"]:
        return True, ""
    if k in ("shake", "harsh_shake"):
        if not s["dragging"]:
            return _reject(k, region, "kabuk tutmuyor (düşüş/oturma/uzak istemci)")
        if t - s["grab_at"] < GRAB_GRACE_SEC:
            return _reject(k, region, "tutma başlangıcı sıçraması")
        if t - s["settle_at"] < SETTLE_GRACE_SEC:
            return _reject(k, region, "oturma/iniş anı")
        return True, ""
    if k == "poke":
        if s["dragging"]:
            return _reject(k, region, "tutulurken dürtme olmaz")
        if t - s["release_at"] < POKE_AFTER_DRAG_SEC:
            return _reject(k, region, "bırakma sonrası hayalet tıklama")
    return True, ""


def _reject(kind: str, region: str, why: str) -> tuple[bool, str]:
    with _LOCK:
        _REJECTED.append({"ts": time.time(), "kind": kind, "region": region, "why": why})
        del _REJECTED[:-30]
    try:
        from core.system_log import system_log
        system_log("info", "touch_gate", f"red: {kind}/{region} — {why}", echo_console=False)
    except ImportError:
        pass
    return False, why


def rejected(n: int = 10) -> list[dict]:
    with _LOCK:
        return list(_REJECTED[-max(1, int(n)):])


def _reset_for_tests() -> None:
    with _LOCK:
        _S.update(attached=False, dragging=False, grab_at=0.0, release_at=0.0, settle_at=0.0)
        _REJECTED.clear()
