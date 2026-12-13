"""Where her ONE body is visible: the desktop window or a web page (one Lucy, several views; Eray 2026-11-29).

- **Single authority** for "which view shows her now". Views are the WS clients that draw the 3D avatar. Kinds
  (contract, Eray 2026-11-29 round 3):
  * `masaustu` — the desktop pet window (this PC);
  * `web` — the PC page `/pc` opened on THIS machine: the only view that TAKES her body (desktop window hidden,
    body-bound acts unavailable while it shows her);
  * `telefon` — every other page (the phone page anywhere, also `/mobile` in a browser on this PC, any page reached
    through the LAN address): a remote MIRROR of the desktop body. The desktop window stays, she keeps walking and
    sitting there; the view is never the lead. Only "Eray is looking at you from his phone" is a fact for her.
  Each view reports itself (`report`: kind + "the avatar is on screen", from Page Visibility and the page's own tab)
  and the server forgets it when its socket closes (`gone`).
- **One visible body:** while a `web` view shows her, the desktop window is hidden; when it goes, the desktop window
  returns where it was. Fail open: a view that stops reporting is gone after `_BAYAT_SN`, a closed socket is gone at
  once (after `_ARA_SN`, so a page reload does not flash the desktop window), and an unknown state means "desktop
  visible".
- **Lead view:** the newest `web` view that shows her picks idle fidgets / mood gestures and the others mirror them
  (`lead`); with no `web` view the desktop is the lead (phone views always mirror).
- Applied by `apply()` (server; thread-safe), which calls the shell (`jarvis_bridge.window_command` op `gorunum`).
- No clocks decide behaviour here: the two numbers are engineering (reload grace, dead-view timeout).
"""
from __future__ import annotations

import threading
import time
from typing import Callable

from core.jarvis_log import swallowed as _swallowed

TURLER = ("masaustu", "web", "telefon")
_ARA_SN = 2.5      # engineering: a page reload / socket blip does not flash the desktop window
_BAYAT_SN = 60.0   # engineering: a view silent this long (sleeping laptop, frozen tab) is gone (pings every 20 s)

_LOCK = threading.RLock()
_S: dict = {"views": {}, "gizli": False, "yer": "masaustu", "yer_t": time.time(), "son_gidis": 0.0}
_shell: Callable[[dict], object] | None = None   # tests: replaces jarvis_bridge.window_command
_ACILIS_BEKLE_SN = 8.0   # engineering: after start, an already open PC page reconnects within this before one is opened


# ---------------------------------------------------------------- where she was last seen (Eray 2026-11-29)
# "Lucy en son nerede kapandıysa orada açılsın": the place is written when it changes by a page's own report (shown /
# hidden / gone silent), never by a socket that just dropped (Lucy shutting down drops every socket; that must not
# rewrite "the PC page" into "the desktop"). Phone page = start on the desktop.

def _place_path():
    from core.data_paths import data_file

    return data_file("JARVIS_BODY_PLACE_FILE", "body_place.json")


def last_place() -> str:
    """"web" (the PC page) or "masaustu" (also when unknown or unreadable: fail open)."""
    import json

    try:
        d = json.loads(_place_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "masaustu"
    return "web" if isinstance(d, dict) and d.get("yer") == "web" else "masaustu"


def _remember_place(t: float) -> None:
    import json

    yer = "web" if _showing(t) else "masaustu"
    if _S.get("yazilan") == yer:
        return
    try:
        pth = _place_path()
        pth.parent.mkdir(parents=True, exist_ok=True)
        pth.write_text(json.dumps({"yer": yer, "t": round(t, 1)}), encoding="utf-8")
        _S["yazilan"] = yer
    except OSError:
        _swallowed()


_RESTART_FRESH_SN = 900.0   # engineering: same window the launcher guard uses for "our own restart" (back-off <= 300 s)
_RESUME_ONCE_SN = 1800.0    # engineering: a page this start opened (or an earlier one, within this) is never opened twice


def _launcher_state_path():
    from tools.launch_guard import logs_dir   # a driven copy reads its own folder, never the real launcher's state

    return logs_dir() / "launcher_state.json"


def launcher_restarted(now: float | None = None, state_path=None) -> bool:
    """Is this start the launcher's own restart after an exit it did not take for a deliberate quit (a crash, an admin
    restart)? The launcher guard (`tools/launch_guard.py`) writes `logs/launcher_state.json` {t, restart} at every exit
    decision; `restart` true + a fresh `t` is the clean signal. No file / old / unreadable = a normal start."""
    import json

    t = time.time() if now is None else float(now)
    try:
        d = json.loads((state_path or _launcher_state_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(d, dict) or not d.get("restart"):
        return False
    try:
        return 0.0 <= t - float(d.get("t") or 0.0) < _RESTART_FRESH_SN
    except (TypeError, ValueError):
        return False


def _resume_marker_path():
    from core.data_paths import data_file

    return data_file("JARVIS_BODY_RESUME_FILE", "body_page_resumed.json")


def resume_page(open_url: Callable[[], object], now: float | None = None, state_path=None) -> bool:
    """At start (after the engineering wait): if she was last seen on the PC page and no page has come back by itself,
    open it. The normal handover then hides the desktop window once the page shows her; if it never does, she simply
    stays on the desktop (fail open). Returns whether a page was opened.
    Never a new browser window on a restart the launcher itself made after a crash (the earlier tab is still there and
    reconnects; a crash loop must not stack windows), and never a second one within `_RESUME_ONCE_SN` of the last."""
    import json

    t = time.time() if now is None else float(now)
    if last_place() != "web":
        return False
    if launcher_restarted(t, state_path):
        return False
    with _LOCK:
        if any(v["tur"] == "web" for v in _S["views"].values()):
            return False
    mark = _resume_marker_path()
    try:
        last = float(json.loads(mark.read_text(encoding="utf-8")).get("t") or 0.0)
    except (OSError, ValueError, TypeError, AttributeError):
        last = 0.0
    if last > 0.0 and 0.0 <= t - last < _RESUME_ONCE_SN:
        return False
    try:   # written BEFORE the open: a crash right after the open must not open it again
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(json.dumps({"t": round(t, 1)}), encoding="utf-8")
    except OSError:
        _swallowed()
    try:
        open_url()
    except (OSError, RuntimeError, ValueError):
        _swallowed()
        return False
    try:
        from core.system_log import system_log

        system_log("info", "gorunum", f"son yeri PC sayfasıydı: sayfa açıldı ({t:.0f})")
    except (ImportError, OSError):
        _swallowed()
    return True


def report(vid: str, tur: str, gorunur: bool, now: float | None = None) -> None:
    """A view says what it is and whether the avatar is on screen right now."""
    t = time.time() if now is None else float(now)
    tur = tur if tur in TURLER else "web"
    with _LOCK:
        v = _S["views"].get(vid)
        if v is None:
            v = _S["views"][vid] = {"tur": tur, "gorunur": False, "since": 0.0, "t": t}
        v["tur"] = tur
        if gorunur and not v["gorunur"]:
            v["since"] = t
        v["gorunur"] = bool(gorunur)
        v["t"] = t
        _remember_place(t)


def seen(vid: str, now: float | None = None) -> None:
    """Any message from a view (ping) keeps it alive."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        v = _S["views"].get(vid)
        if v is not None:
            v["t"] = t


def view_ids() -> list[str]:
    """Ids of the views that reported themselves and are still known (the wardrobe asks which views must answer)."""
    with _LOCK:
        return list(_S["views"])


def gone(vid: str, now: float | None = None, grace: bool = True) -> None:
    """The view's socket closed (`grace`: it may be a reload) or it went silent (no grace: fail open now)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        v = _S["views"].pop(vid, None)
        if grace and v is not None and v["tur"] == "web" and v["gorunur"]:
            _S["son_gidis"] = t


def _showing(t: float, tur: str = "web") -> list[tuple[str, dict]]:
    """Views of a kind that show her now (fresh reports only), newest first. Default: the body-taking PC page."""
    out = [(k, v) for k, v in _S["views"].items()
           if v["tur"] == tur and v["gorunur"] and t - float(v["t"]) <= _BAYAT_SN]
    return sorted(out, key=lambda kv: kv[1]["since"], reverse=True)


def phone_watching(now: float | None = None) -> dict | None:
    """Eray looks at her through a mirror view (phone page): {"since"} of the longest-open one, else None."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        s = _showing(t, "telefon")
        return {"since": min(float(v["since"]) for _k, v in s)} if s else None


def lead(now: float | None = None) -> str | None:
    """The view that picks her own small moves (idle fidgets, mood gestures); None = the desktop page(s)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        s = _showing(t)
        return s[0][0] if s else None


def desired_hidden(now: float | None = None) -> bool:
    t = time.time() if now is None else float(now)
    with _LOCK:
        if _showing(t):
            return True
        # Just lost the last web view: stay hidden a moment (a reload reconnects), then fail open.
        return bool(_S["gizli"]) and t - float(_S["son_gidis"]) < _ARA_SN


def where(now: float | None = None) -> dict:
    """{"yer": masaustu|web, "since": when her body became visible there} (a phone view never moves her body)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        s = _showing(t)
        yer = s[0][1]["tur"] if s else "masaustu"
        if yer != _S["yer"]:
            _S["onceki"] = _S["yer"]
            _S["yer"], _S["yer_t"] = yer, (s[0][1]["since"] if s else t)
        return {"yer": _S["yer"], "since": float(_S["yer_t"])}


def desktop_hidden() -> bool:
    """Is the desktop window hidden right now (as last applied)?"""
    with _LOCK:
        return bool(_S["gizli"])


def apply(now: float | None = None) -> bool | None:
    """Bring the desktop window in line with the views. Returns the new hidden state when it changed, else None."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        bayat = [k for k, v in _S["views"].items() if t - float(v["t"]) > _BAYAT_SN]
        for k in bayat:
            gone(k, t, grace=False)
        if bayat:
            _remember_place(t)
        want = desired_hidden(t)
        if want == _S["gizli"]:
            where(t)
            return None
        _S["gizli"] = want
        where(t)
    cmd = {"op": "gorunum", "gizli": want}
    try:
        if _shell is not None:
            _shell(cmd)
        else:
            import jarvis_bridge

            jarvis_bridge.window_command(cmd)
        from core.system_log import system_log

        system_log("info", "gorunum", "masaüstü penceresi " + ("gizlendi (web sayfası gösteriyor)" if want
                                                              else "geri açıldı"))
    except (ImportError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
        _swallowed()
    return want


_YER_TR = {"masaustu": "masaüstünde (kendi pencerende)", "web": "Eray'ın bilgisayarındaki sayfada"}


def fact_line(now: float | None = None) -> str:
    """Her awareness of where she is seen (a fact, no advice)."""
    t = time.time() if now is None else float(now)
    w = where(t)
    dk = int(max(0.0, t - w["since"]) // 60)
    sure = "az önce" if dk < 1 else f"{dk} dakikadır"
    tel = phone_watching(t)
    tel_line = ""
    if tel is not None:
        tdk = int(max(0.0, t - tel["since"]) // 60)
        tel_line = (f"Eray seni şu an telefonundan izliyor ({'az önce açtı' if tdk < 1 else f'{tdk} dakikadır'}); "
                    "bu, bilgisayar başında olduğunu göstermez.")
    if w["yer"] == "masaustu":
        once = _S.get("onceki") or ""
        back = (f"Bedenin {sure} bilgisayardaki sayfadan masaüstüne döndü; şimdi {_YER_TR['masaustu']} görünüyorsun."
                if once == "web" else "")
        return " ".join(x for x in (back, tel_line) if x)   # the ordinary place needs no line of its own
    line = (f"Bedenin şu an {_YER_TR['web']} görünüyor ({sure}); masaüstünde değilsin — pencerende yürüyemez, "
            "bir pencereye oturamazsın. Ekranı yine eskisi gibi görüyorsun (ekranı arka planda okunuyor, bedeninin "
            "nerede durduğundan bağımsız).")
    return " ".join(x for x in (line, tel_line) if x)


def install_for_tests(shell: Callable[[dict], object] | None) -> None:
    global _shell
    _shell = shell


def reset_for_tests() -> None:
    global _shell
    with _LOCK:
        _S.update(views={}, gizli=False, yer="masaustu", yer_t=time.time(), son_gidis=0.0, onceki="", yazilan=None)
    _shell = None
