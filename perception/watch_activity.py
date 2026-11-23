"""`izle` verb (C4 T4a, ADR-051): Lucy settles in to watch what Eray is watching or playing, as a loved activity.

The arbiter (Y1) chooses it like any catalog activity (`erayin_oyununu_izlemek` for `oyun`, `erayla_izlemek` for
`izliyor`). Triggers: Eray's activity changed (`etkinlik_degisti`, tick queue) or curiosity fired a look (`merak`
event, decided at the look moment by `initiative`, before the look spends the urge). The verb is `ic`, ongoing
(`surer`) and does not need "Eray has been quiet" (`sessizlik=False`): a game keeps `idle_sec` near 0.

While it runs, looking opens wider (`izleme_payi` = `merak.izleme_dikkati` x liking, read by
`initiative.look_receptivity`). Evidence is real looks only (`note_look`): an activity is not done because it was
started. It ends when the context goes away (activity changed, away, meeting, Omni pause, vision off) or when the
curiosity urge's own lifetime (`kanallar.merak.tau_sn`) passes without a single look; zero looks closes the
experience with no learning ("kanıt kayboldu").

Single writer of the watched-window place (`izlenen`): the media window rect and its monitor, kept only while
watching, for the C5 body to turn toward the video. Never a window title (D15); others read only.
"""
from __future__ import annotations

import threading
import time

from core.jarvis_log import swallowed as _swallowed

AD = "izle"

_LOCK = threading.RLock()
_S: dict = {"aktif": None, "izlenen": None}


# ---------------------------------------------------------------- helpers
def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "yasam", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def _vision_on() -> bool:
    try:
        from core import config

        return bool(config.get("screen.vision_on_change", True))
    except (ImportError, KeyError, ValueError, TypeError):
        _swallowed()
        return False


def _omni_ok() -> bool:
    """Omni-Watch is running and not paused (meeting / sensitive window). Unreadable -> not ok (privacy)."""
    try:
        from perception import omni_watch

        return bool(omni_watch._state.get("running")) and not omni_watch._state.get("paused")
    except (ImportError, AttributeError, TypeError):
        _swallowed()
        return False


def _away() -> bool:
    try:
        from core import presence

        return bool(presence.is_away())
    except (ImportError, AttributeError):
        _swallowed()
        return True


def _merak_tau() -> float:
    from core.mind import urges

    return max(1.0, float(urges.params()["kanallar"]["merak"]["tau_sn"]))


def _izle_satiri(activity: str):
    """Catalog row whose verb is `izle` in this activity context (None if none)."""
    from core.mind import life

    return next((e for e in life.catalog() if e.fiil == AD and e.baglam == activity), None)


def _pencere_yeri() -> dict | None:
    """The watched media window's rect and monitor (no title kept). None if no media window is visible."""
    try:
        from perception import screen_state

        snap = screen_state.snapshot()
        mw = snap.media_window
        if not mw:
            return None
        monitor = next((str(n) for n, t in snap.monitors if t == mw), "")
        from body import pet_windows
        from tools.window_state import list_windows

        want = " ".join(mw.split())[:200]   # Screen State's stored form
        hwnd = next((h for h, t in list_windows().items() if " ".join(str(t or "").split())[:200] == want), None)
        r = pet_windows.get_window_rect(int(hwnd)) if hwnd else None
        if r is None:
            return {"rect": None, "monitor": monitor} if monitor else None
        return {"rect": (int(r.left), int(r.top), int(r.right), int(r.bottom)), "monitor": monitor}
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
        return None


def _yer_guncelle(now: float) -> None:
    yer = _pencere_yeri()
    with _LOCK:
        if _S["aktif"] is None:
            return
        _S["izlenen"] = dict(yer, at=now) if yer else None


# ---------------------------------------------------------------- verb contract (arbiter)
def _uygun(d) -> bool:
    """The capability exists now: Eray is here, not in a meeting, Omni sees and the user did not turn vision off."""
    return (str(getattr(d, "varlik", "")) == "present" and str(getattr(d, "eray_etkinlik", "")) != "görüşme"
            and _omni_ok() and _vision_on())


def _bilesenler(d, e):
    """Curiosity's own reason: a fresh screen draws her in, one she is used to does not (habituation authority is
    `perception.attention`)."""
    from perception import attention
    from core.mind.arbiter import Bilesen

    x = max(0.0, min(1.0, 1.0 - attention.alisma(getattr(d, "now", None))))
    return (Bilesen("yenilik", x, "gerekli",
                    "ekrandaki şey merakını çekiyordu" if x >= 0.5 else "ekrandakine alışmıştın"),)


def _basla(secim):
    from core.mind.arbiter import Sonuc

    now = float(getattr(secim, "at", 0.0) or time.time())
    with _LOCK:
        _S["aktif"] = {"secim_id": secim.id, "etkinlik": secim.secenek.etkinlik, "baglam": secim.eray_etkinlik,
                       "basladi": now, "bakis": 0, "son_bakis": 0.0}
    _yer_guncelle(now)
    _log("info", f"izlemeye başladı: {secim.secenek.etkinlik}")
    return Sonuc("basladi", "izlemeye başladı")


def _bitir(secim) -> None:
    """The arbiter moved on to something else: the watching experience closes on its evidence."""
    with _LOCK:
        a = _S["aktif"]
        if a is None or a["secim_id"] != secim.id:
            return
    _kapat("başka bir şeye geçti")


def fiil():
    from core.mind.advertisers import Fiil

    return Fiil(ad=AD, tur="ic", tetik=frozenset({"etkinlik_degisti", "merak"}), uygun=_uygun, yap=_basla,
                bitir=_bitir, surer=True, kanal="merak", bilesenler=_bilesenler, sessizlik=False)


def install() -> None:
    """Register the `izle` verb (re-register is safe: same name replaces)."""
    from core.mind import advertisers

    advertisers.register_fiil(fiil())


# ---------------------------------------------------------------- lifecycle
def _kapat(kanit: str, ogrenme: bool = True) -> None:
    """End watching. Zero looks -> no learning ("kanıt kayboldu"); privacy ends never learn."""
    with _LOCK:
        a, _S["aktif"], _S["izlenen"] = _S["aktif"], None, None
    if a is None:
        return
    from core.mind import arbiter

    if a["bakis"] <= 0:
        arbiter.bitti(a["secim_id"], keyif=None, kanit=f"kanıt kayboldu: hiç bakmadı ({kanit})")
    elif not ogrenme:
        arbiter.bitti(a["secim_id"], keyif=None, kanit=kanit)
    else:
        arbiter.bitti(a["secim_id"], kanit=kanit)
    _log("info", f"izleme bitti: {kanit}")


def davetli(activity: str) -> bool:
    """Is there an `izle` choice to weigh in this activity right now (verb registered, not already watching, a
    catalog row for this context)? Lets the look moment skip an empty arbiter decision."""
    try:
        from core.mind import advertisers

        if AD not in advertisers.fiiller():
            return False
        with _LOCK:
            if _S["aktif"] is not None:
                return False
        return _izle_satiri(activity) is not None
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return False


def note_look(outcome: str, now: float | None = None) -> None:
    """A look finished (`attention`): only a real look (`looked`) is watching evidence."""
    if outcome != "looked":
        return
    t = time.time() if now is None else float(now)
    with _LOCK:
        a = _S["aktif"]
        if a is None:
            return
        a["bakis"] += 1
        a["son_bakis"] = t
    _yer_guncelle(t)


def _screen_activity(activity: str) -> str:
    """Eray's activity on screen for the watch context. Talking to Lucy is not a new activity (the rule the request
    anchor uses, `initiative.WORK_TRANSPARENT`): while he talks to her about the video the context is still what is on
    screen (`initiative.work_activity`, refreshed during chat too). Stepping away is not borrowed here — `_away` and
    the look evidence own that end. stab1 2026-11-23: watching used to end on every sentence to Lucy
    ("izliyor→lucy_ile") and restart seconds later — E1 01:17–01:21."""
    try:
        from core.mind import initiative

        if activity == "lucy_ile":
            return initiative.work_activity() or activity
    except (ImportError, AttributeError):
        _swallowed()
    return activity


def tick(ctx, now: float | None = None) -> str:
    """Initiative tick: end watching when its context is gone or no look came within the urge's lifetime. Returns the
    end reason ("" = still watching / nothing to do)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        a = dict(_S["aktif"]) if _S["aktif"] is not None else None
    if a is None:
        return ""
    activity = _screen_activity(str(getattr(ctx, "activity", "") or ""))
    if activity == "görüşme" or not _omni_ok() or not _vision_on():
        neden, ogren = "görüşme ya da mahremiyet", False
    elif _away():
        neden, ogren = "Eray uzaklaştı", True
    elif activity != a["baglam"]:
        neden, ogren = f"Eray'ın etkinliği değişti ({a['baglam']}→{activity})", True
    else:
        try:
            tau = _merak_tau()
        except (ImportError, KeyError, TypeError, ValueError):
            _swallowed()
            return ""
        if t - max(a["basladi"], a["son_bakis"]) <= tau:
            _yer_guncelle(t)
            return ""
        neden, ogren = "dikkati dağıldı", True
    _kapat(neden, ogrenme=ogren)
    return neden


# ---------------------------------------------------------------- reads
def aktif() -> dict | None:
    """The running watch (copy) or None."""
    with _LOCK:
        a = _S["aktif"]
        if a is None:
            return None
        out = dict(a)
        out["izlenen"] = dict(_S["izlenen"]) if _S["izlenen"] else None
        return out


def izlenen() -> dict | None:
    """Where the watched video is: `{"rect": (l, t, r, b) | None, "monitor": str, "at": ts}` while watching, else
    None. Read-only for others (C5 body turns toward it)."""
    with _LOCK:
        return dict(_S["izlenen"]) if _S["izlenen"] else None


def izleme_payi() -> float:
    """Watching share added to look receptivity: `merak.izleme_dikkati x liking(activity)`; 0 when not watching."""
    with _LOCK:
        a = _S["aktif"]
        key = a["etkinlik"] if a is not None else ""
    if not key:
        return 0.0
    try:
        from core.mind import life, urges

        return max(0.0, float(urges.params()["merak"]["izleme_dikkati"])) * max(0.0, min(1.0, float(life.sevgi(key))))
    except (ImportError, KeyError, TypeError, ValueError, AttributeError, OSError):
        _swallowed()
        return 0.0


def reset_for_tests() -> None:
    with _LOCK:
        _S.update(aktif=None, izlenen=None)
