"""Anlama bağlam paketi — sözün anlaşılması için gereken durum (bekleyen sorular, açık işler, kipler, son konuşma,
ekran, tarih).

Lucy'nin açık önerisi (core/mind/will) bekleyen sorular arasında `tur: "oneri"` olarak gelir (`ne_icin` = istek,
`lucy_sozu` = Lucy'nin öneri cümlesi); Eray'ın cevabı şema v8 `oneri_cevabi`yla okunur.

Toplayıcılar enjekte edilebilir (testler gerçek bellek/ekran olmadan çalışsın). Her toplayıcının hatası yutulur ve
boş değer döner: bağlamın bir parçası eksikse anlama yine çalışır, yalnız daha az bilgiyle.
"""
from __future__ import annotations

import datetime as _dt
from typing import Any, Callable

from core.jarvis_log import swallowed as _swallowed

_JARVIS: dict[str, Any] = {"jarvis": None}
RECENT_TURNS = 6
MAX_JOBS = 8   # engineering limit: prompt size (open jobs shown to the understanding model)


def bind(jarvis: Any) -> None:
    _JARVIS["jarvis"] = jarvis


def _recent() -> list[tuple[str, str]]:
    from memory.database import get_history

    j = _JARVIS.get("jarvis")
    min_id = int(getattr(j, "_session_min_id", 0) or 0)
    return [(str(m.get("role") or ""), str(m.get("content") or "")) for m in get_history(limit=RECENT_TURNS,
                                                                                          min_id=min_id)]


def _modes() -> dict:
    out: dict = {}
    from core import narration

    out["anlatim_acik"] = bool(narration.active())
    from core.mind import initiative

    d = initiative.describe()
    out["eray_etkinligi"] = str(d.get("activity") or "")
    from core.mind import rapport   # Eray'ın geçerli ricaları (ADR-044): "konuşabilirsin", "eskisi gibi ol" bunlara bağlanır

    out["gecerli_ricalar"] = [f"{r.metin} ({r.davranis}, {r.yon}, {r.gecerlilik})" for r in rapport.active()][:6]
    from core import state_manager

    st = state_manager.get()
    out["durus"] = str(st.get("pose") or "")
    out["durus_kilitli"] = bool(st.get("pose_locked"))
    from core import presence

    out["eray_burada"] = presence.state()
    return out


def _screen() -> str:
    from tools.window_state import foreground_title

    return str(foreground_title() or "")


def _numbered(jobs) -> list:
    """v11: label each open job with `sira_no` (start order, 1 = first started) so the model can resolve ordinals
    ("ikinciyi durdur") together with the conversation (ADR-043; no parsing of ordinal words here). The list stays newest
    first (`commitments.open_jobs`); numbering is over the jobs shown. A label already given (scheduler) is kept."""
    items = [dict(j) for j in list(jobs or [])[:MAX_JOBS] if isinstance(j, dict)]
    n = len(items)
    for i, j in enumerate(items):
        j.setdefault("sira_no", n - i)
    return items


def _jobs() -> list:
    """Lucy'nin açık işleri (görev defteri; kısa kimlik + hedef; şu an süren iş "şu an çalışıyor", tur 7): Eray bir
    işten vazgeçince model hangisi olduğunu buradan seçer (`vazgec.is_id`, tur 5)."""
    from core.mind import commitments

    return commitments.open_jobs()


DEFAULT_COLLECTORS: dict[str, Callable[[], Any]] = {"recent": _recent, "modes": _modes, "screen": _screen,
                                                    "jobs": _jobs}


def _safe(fn: Callable[[], Any], default: Any) -> Any:
    try:
        return fn()
    except Exception:  # noqa: BLE001 — bağlamın bir parçası eksik olabilir; anlama yine çalışır
        _swallowed()
        return default


def build(pending: list | None = None, collectors: dict[str, Callable[[], Any]] | None = None) -> dict:
    col = dict(DEFAULT_COLLECTORS)
    col.update(collectors or {})
    now = _dt.datetime.now()
    recent = _safe(col["recent"], [])
    return {
        "tarih": now.strftime("%Y-%m-%d %A"),
        "saat": now.strftime("%H:%M"),
        "bekleyen_sorular": [q.brief() for q in (pending or [])],
        "acik_isler": _numbered(_safe(col["jobs"], [])),
        "kipler": _safe(col["modes"], {}),
        "son_konusma": [{"kim": "Eray" if r == "user" else "Lucy", "soz": " ".join(str(c).split())[:220]}
                        for r, c in list(recent)[-RECENT_TURNS:]],
        "ekran": str(_safe(col["screen"], "") or "")[:160],
    }
