"""Lucy's own works in her own space (Y2 T4, ADR-059; one mind ADR-065): the mission folder of her own job.

Her own goals (life loop decision `is` -> `autonomy.own_goal`, source `alan:eser`) get a mission folder inside her
own space: `autonomy.start` asks `mission_workspace` for it — a new `Lucy - <ad> <tarih>` folder under
`Lucy Eserleri` (status `bitmedi` until the mission's verified end) or the `Lucy Arşivi` folder itself (`alan:arsiv`).
So the work, its verification and its status live in one place; no goal-text matching.
Status: `OZERK_IS` (`basladi` / `bitti`) -> `own_space.mark(folder, bitmedi | bitti, gorev)`: `bitti` only when the
engine's phase is `tamamlandı` (its verified result). The index stays single-writer (`core/own_space`).
Numbers below are engineering bounds (folder-name length, collisions).
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

KAYNAK_ESER, KAYNAK_ARSIV = "alan:eser", "alan:arsiv"

_AD_MAX = 40           # goal text in a work folder name
_AD_DENEME = 99        # folder-name collision suffixes tried


def _alan_acik() -> bool:
    from core import own_space

    return own_space.enabled() and own_space.root() is not None


def _kisa(text: object, limit: int = _AD_MAX) -> str:
    return " ".join(str(text or "").split())[:limit]


def mission_workspace(kaynak: str, metin: str, now: float | None = None) -> str:
    """The mission folder for an own-space work (`autonomy.start`). "" → no own space now (the work does not start)."""
    from core import own_space

    try:
        if not _alan_acik():
            return ""
        if kaynak == KAYNAK_ARSIV:
            a = own_space.archive_dir(create=True)
            return str(a) if a is not None else ""
        if kaynak != KAYNAK_ESER:
            return ""
        w = own_space.works_dir(create=True)
        if w is None:
            return ""
        t = time.time() if now is None else float(now)
        tarih = time.strftime("%Y-%m-%d", time.localtime(t))
        base = own_space.work_folder_name(f"{_kisa(metin, _AD_MAX)} {tarih}")
        for n in range(1, _AD_DENEME + 1):
            p = w / (base if n == 1 else f"{base} ({n})")
            if not own_space.inside(p):
                return ""
            try:
                p.mkdir(exist_ok=False)
            except FileExistsError:
                continue
            if not own_space.inside(p):   # made through a planted link: refuse
                return ""
            own_space.mark(p.name, "bitmedi")
            return str(p)
    except OSError:
        _swallowed()
    return ""


def _eser_klasoru(ws: str) -> str:
    """Folder name when `ws` is a direct child of the works folder, else ""."""
    from core import own_space

    w = own_space.works_dir()
    if w is None or not ws:
        return ""
    try:
        parent = os.path.normcase(os.path.realpath(str(Path(ws).parent)))
        return Path(ws).name if parent == os.path.normcase(os.path.realpath(str(w))) and own_space.inside(ws) else ""
    except (OSError, ValueError):
        return ""


def discard_workspace(ws: str) -> None:
    """The mission never started: its work folder goes only if it is still empty (never anything else)."""
    from core import own_space

    ad = _eser_klasoru(ws)
    if not ad:
        return
    try:
        os.rmdir(ws)   # refuses a non-empty folder by itself
    except OSError:
        _swallowed()
    own_space.scan()


def _on_ozerk_is(durum: str = "", gorev: str = "", **_p) -> None:
    if durum not in ("basladi", "bitti") or not gorev:
        return
    from core import own_space
    from core.mind import autonomy

    try:
        m = autonomy.mission(gorev)
        ws = str(getattr(m, "workspace", "") or "") if m is not None else ""
        if not ws or not own_space.inside(ws):
            return
        ad = _eser_klasoru(ws)
        if ad:
            ok = durum == "bitti" and str(getattr(m, "phase", "") or "") == "tamamlandı"
            own_space.mark(ad, "bitti" if ok else "bitmedi", gorev=gorev)
        else:
            own_space.scan()
        own_space.invalidate()
    except (ImportError, AttributeError, OSError, TypeError, ValueError):
        _swallowed()


def install() -> None:
    """The OZERK_IS status hook (`own_space.install`; the bus dedupes)."""
    try:
        from core import bus

        bus.subscribe(bus.OZERK_IS, _on_ozerk_is, module="own_works")
    except (ImportError, AttributeError, ValueError):
        _swallowed()
