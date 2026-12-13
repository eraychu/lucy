"""Watching-together body places (C5 V1; one mind ADR-065): `yanina_git`, `otur`, `kalk`, `uzaklas`.

- **Who decides:** her life loop (`git` with one of these places, `core/mind/self_act`) or the dev harness. This
  module says the intent and the inner state (fatigue); the shell (`body/watch_seat`) scores the K8 seats
  (`body/destinations.watch_seats`) and walks / sits. Posture stays the posture machine's; geometry the shell's (K4).
- **Single authorities:** the watched place is `perception.watch_activity.izlenen()` (read-only here) or a dev-harness
  target (`dev_hedef`, TTL; `watch_start` dev act, JARVIS_DEV_API only). Gaze: while a watch target exists
  `set_gaze_target("izle", rect)` (body/gaze.py), cleared when it goes (`sync`).
- **Places:** `yanina_git` (walk next to the picture, or onto a ledge seat via S1's route, never covering it),
  `otur` (settle in, a ledge or the floor, source `self`), `kalk` (from any held seat, whoever put her there:
  E1 relaxed 2026-12-12, ADR-072), `uzaklas` (walk away from the picture).
- **Evidence:** a place is `basladi` only when the shell queue took the command; the shell reports the real outcome
  (`note_yer`: yola_cikti / vardi / yarida / yer_yok / engellendi); a ledge seat is proved by POSTURE_CHANGED.
- No clocks, quotas or counters; no word lists. Numbers here are engineering bounds (TTL, rect tolerance).

Sense of space (§8C.7, `UZAY_FIILLERI`; one mind ADR-065): where she stands because of what Eray does — `kenara_cekil`
(out of his way, to a free corner / end away from his window and cursor), `ortaya_gel` (the open middle of his monitor),
`yaklas` (beside the window he looks at, not on its content), `imleci_izle` (chase his cursor, a game that ends by her
own state). Her mind chooses them through `git` (GIT_YERLERI: the facts it weighs are her snapshot's Eray / Ekran /
Bedenin sections, `uzay_satiri` is the geometry part); this module only executes. The spot is the shell's geometry
(`body/destinations`, single walking authority `initiative.walk_to`: the arrival is the shell's evidence, never assumed).
The chase has no timer: it ends when the cursor holds still (caught), Eray goes back to focused work / a call / full
screen / away / talks to her, her body gets tired (`motion`), or a leg is refused. No cap, no quota.
"""
from __future__ import annotations

import math
import sys
import threading
import time
import uuid

from core.jarvis_log import swallowed as _swallowed

AD = "izle_beden"
YANINA, OTUR, KALK, UZAKLAS = "yanina_git", "otur", "kalk", "uzaklas"
FIILLER = (YANINA, OTUR, KALK, UZAKLAS)
UZAY_FIILLERI = ("kenara_cekil", "ortaya_gel", "yaklas", "imleci_izle")
IMLEC = "imleci_izle"
IMLEC_BACAGI = "imlece_git"       # the shell intent of one chase leg (body/destinations)
GAZE_WHY = "izle"
VARSAYILAN_ETKINLIK = "erayla_izlemek"
_DURUMLAR = ("yola_cikti", "vardi", "yarida", "yer_yok", "engellendi")
_KIP = {YANINA: "yanina", OTUR: "otur", UZAKLAS: "uzak"}

# Engineering bounds (not behaviour).
DEV_TTL_MAX = 120.0            # a dev target never outlives the harness (dev_overrides' bound)
_GAZE_TTL = 600.0              # gaze slot safety if this writer never syncs again (body/gaze MAX_TTL_S)
_RECT_TOL = 24                 # px: the same watched place (a player window nudged is still the same place)
_IMLEC_TITREME = 40            # px (physical): a resting hand's jitter; the cursor "holds still" within this
_YORGUN = 0.2                  # body fatigue at which a chase ends: the "biraz yorgun" boundary her consciousness uses
_TAKIP_ARALIK = 0.5            # s: how often the chase looks (poll granularity, not a behaviour timer)

_LOCK = threading.RLock()
_S: dict = {"dev": None, "gorulen": None, "yer": {}, "takip": None, "takip_son": None, "dur": None}


def _log(msg: str, level: str = "info") -> None:
    try:
        from core.system_log import system_log

        system_log(level, "yasam", f"izle_beden: {msg}", echo_console=False)
    except (ImportError, OSError, TypeError, ValueError):
        _swallowed()


def _rect(v):
    try:
        l, t, r, b = (int(round(float(x))) for x in v)
    except (TypeError, ValueError):
        return None
    return (l, t, r, b) if r > l and b > t else None


def _ayni(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return all(abs(int(x) - int(y)) <= _RECT_TOL for x, y in zip(a, b))


# ---------------------------------------------------------------- the watch target (read)
def _izlenen() -> dict | None:
    """The C4 watch (`watch_activity`): {"rect", "monitor", "etkinlik"} or None."""
    try:
        from perception import watch_activity

        a = watch_activity.aktif()
        if a is None:
            return None
        yer = a.get("izlenen") or {}
        return {"rect": _rect(yer.get("rect")) if yer.get("rect") else None, "monitor": str(yer.get("monitor") or ""),
                "etkinlik": str(a.get("etkinlik") or VARSAYILAN_ETKINLIK), "fullscreen": None, "kaynak": "izle"}
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return None


def hedef(now: float | None = None) -> dict | None:
    """Where the watched picture is now: the dev target while it lives, else the C4 watch, else None."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        dev = dict(_S["dev"]) if _S["dev"] else None
    if dev is not None and float(dev.get("exp") or 0.0) > t:
        return dev
    return _izlenen()


def dev_hedef(rect, fullscreen: bool | None = None, ttl: float = DEV_TTL_MAX, now: float | None = None) -> dict | None:
    """Dev harness (`watch_start`): a watch target without C4 (Eray away). rect = physical (l, t, r, b); None clears."""
    t = time.time() if now is None else float(now)
    r = _rect(rect) if rect is not None else None
    with _LOCK:
        if r is None:
            _S["dev"] = None
        else:
            ttl = max(1.0, min(DEV_TTL_MAX, float(ttl or DEV_TTL_MAX)))
            _S["dev"] = {"rect": r, "monitor": "", "etkinlik": VARSAYILAN_ETKINLIK,
                         "fullscreen": None if fullscreen is None else bool(fullscreen), "kaynak": "dev",
                         "exp": t + ttl}
        out = dict(_S["dev"]) if _S["dev"] else None
    sync(t, force=True)
    return out


def sync(now: float | None = None, force: bool = False) -> dict | None:
    """Gaze follows the watch target. `force`: re-set the gaze slot even if the place is unchanged (a new dev target
    brings a new TTL)."""
    h = hedef(now)
    rect = h.get("rect") if h else None
    with _LOCK:
        once, _S["gorulen"] = _S["gorulen"], (rect if h else None)
        degisti = (once is None) != (h is None) or (h is not None and not _ayni(once, rect))
    try:
        from body import gaze

        # Re-set only when the place changed or the slot is gone (expired / cleared): re-setting on every decision
        # would bump this slot's recency over a newer gaze writer (body/gaze follows the most recently set slot).
        if h is not None and rect is not None and (
                force or degisti or GAZE_WHY not in gaze.snapshot().get("slots", ())):
            ttl = _GAZE_TTL
            if h.get("exp"):
                ttl = max(0.5, float(h["exp"]) - (time.time() if now is None else float(now)))
            gaze.set_gaze_target(GAZE_WHY, rect_phys=rect, ttl=ttl)
        elif rect is None:
            gaze.clear_gaze_target(GAZE_WHY)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
    return h


# ---------------------------------------------------------------- shell outcome (evidence)
def note_yer(istek: str, durum: str, koltuk: dict | None = None, neden: str = "") -> None:
    """The shell (GUI thread, `body/watch_seat`) reports a command's real outcome; other requests are ignored."""
    if durum not in _DURUMLAR:
        raise ValueError(f"bilinmeyen yer sonucu: {durum}")
    with _LOCK:
        y = _S["yer"]
        if not y or y.get("istek") != str(istek or ""):
            return
        y.update(durum=durum, neden=str(neden or "")[:120], at=time.time(), kaydi=False)
        if koltuk:
            y["koltuk"] = {k: koltuk.get(k) for k in ("tur", "x", "monitor", "hwnd", "kendi", "otur", "ortme",
                                                      "gorus", "skor")}
        kip = y.get("kip")
    _log(f"{kip}: {durum}" + (f" ({neden})" if neden else "") +
         (f" koltuk={koltuk.get('tur')} skor={float(koltuk.get('skor') or 0):.2f}" if koltuk else ""))


def note_kenar(hwnd, ok: bool, neden: str = "") -> None:
    """The shell's S1 seat route ended (`body/ledge._route_then` / `_route_then_fail`): a ledge seat this module asked
    for that did not happen is `yarida` (a seat that happened is proved by POSTURE_CHANGED)."""
    with _LOCK:
        y = _S["yer"]
        kol = (y or {}).get("koltuk") or {}
        if (ok or not y or y.get("durum") != "yola_cikti" or kol.get("tur") != "kenar"
                or int(kol.get("hwnd") or 0) != int(hwnd or 0)):
            return
        y.update(durum="yarida", neden=str(neden or "")[:120], at=time.time())
        kip = y.get("kip")
    _log(f"{kip}: yarida (kenar: {neden})")


def note_moved() -> None:
    """The shell started a walk (`body/watch_seat.left_spot`, GUI thread): after an arrival she is no longer at that
    spot (`kaydi`). A request still on its way is untouched (its own route reports its outcome)."""
    with _LOCK:
        y = _S["yer"]
        if y and y.get("durum") == "vardi" and not y.get("kaydi"):
            y["kaydi"] = True
            kip = y.get("kip")
        else:
            return
    _log(f"{kip}: yerinden ayrıldı (yürüdü)")


def on_posture(old=None, new=None, source=None, **_kw) -> None:
    """POSTURE_CHANGED: a ledge seat on her own way there is the arrival's proof; any other move after an arrival
    means she is no longer at that spot."""
    new = str(new or "")
    with _LOCK:
        y = _S["yer"]
        if not y:
            return
        kol = y.get("koltuk") or {}
        if y.get("durum") == "yola_cikti" and kol.get("tur") == "kenar" and new == "ledge_sitting":
            y.update(durum="vardi", at=time.time())
        elif y.get("durum") == "vardi" and new in ("walking", "grabbed", "falling"):
            y["kaydi"] = True


def yaninda(h: dict | None = None) -> bool:
    """She arrived next to (or on) this watched place and has not moved since (shell evidence)."""
    h = hedef() if h is None else h
    if h is None:
        return False
    with _LOCK:
        y = dict(_S["yer"])
    return (y.get("durum") == "vardi" and not y.get("kaydi") and y.get("kip") in ("yanina", "otur")
            and _ayni(y.get("rect"), h.get("rect")))


# ---------------------------------------------------------------- inner state (read)
def _posture() -> dict:
    try:
        from core import posture

        return dict(posture.get_machine().snapshot())
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
        return {"base": "", "entered_source": ""}


def kendi_kalkabilir(snap: dict | None = None) -> bool:
    """She may stand up by her own decision from any held seat, whoever put her there (E1 relaxed, ADR-072: a state she
    is in is hers to leave; Eray's words are a hold she weighs, not a lock)."""
    from core.posture import machine

    s = _posture() if snap is None else snap
    return s.get("base") in machine.SELF_LEAVABLE


def _yer_serbest() -> bool:
    """Eray's "stay put" rule (`state_manager.can("roam")`): no walking verb then."""
    try:
        from core import state_manager

        return bool(state_manager.can("roam"))
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
        return False


def _x(v) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, f)) if f == f else 0.0


# ---------------------------------------------------------------- executors
def _komut(cmd: dict) -> bool:
    """Into the shell's thread-safe queue (no Qt here). No shell (tests, headless) -> False."""
    bridge = sys.modules.get("jarvis_bridge")
    fn = getattr(bridge, "window_command", None)
    if not callable(fn):
        return False
    try:
        return bool(fn(cmd))
    except (TypeError, ValueError, RuntimeError):
        _swallowed()
        return False


def _yer_iste(kip: str, h: dict, sevgi: float, yorgunluk: float) -> tuple[bool, str]:
    istek = uuid.uuid4().hex[:12]
    cmd = {"op": "izle_yer", "kip": kip, "istek": istek, "rect": list(h["rect"]) if h.get("rect") else None,
           "fullscreen": h.get("fullscreen"), "sevgi": round(_x(sevgi), 3), "yorgunluk": round(_x(yorgunluk), 3),
           "source": "self"}
    with _LOCK:
        _S["yer"] = {"istek": istek, "kip": kip, "rect": h.get("rect"), "durum": "istendi", "at": time.time(),
                     "koltuk": None, "kaydi": False}
    if not _komut(cmd):
        with _LOCK:
            if _S["yer"].get("istek") == istek:
                _S["yer"].update(durum="engellendi", neden="beden komutu almadı")
        return False, "beden komutu almadı"
    _log(f"{kip} istendi (sevgi={sevgi:.2f} yorgunluk={yorgunluk:.2f} tam_ekran={h.get('fullscreen')})")
    return True, f"{kip} komutu kabukta"


def _kalk_komutu(neden: str) -> bool:
    return _komut({"op": "pose", "pose": "standing", "source": "self", "reason": f"izle: {neden}"[:80]})


def _ic_durum() -> tuple[float, float]:
    """(liking, body fatigue) for the shell's seat scoring: she chose to go there, so liking is full; fatigue from
    the body's single fatigue writer (core/mind/motion)."""
    try:
        from core.mind import motion

        return 1.0, _x(motion.level())
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return 1.0, 0.0


def yap(fiil: str) -> tuple[bool, str]:
    """Go to one place now (her life loop's `git` and the dev act share it). -> (command taken, reason)."""
    if fiil not in FIILLER:
        raise ValueError(f"bilinmeyen fiil: {fiil}")
    h = sync()
    snap = _posture()
    if fiil == KALK:
        if not kendi_kalkabilir(snap):
            return False, "kendi kalkacağın bir oturuş yoktu"
        ok = _kalk_komutu("kalk")
        return ok, "kalkıyor" if ok else "beden komutu almadı"
    if h is None:
        return False, "izlenen bir şey yok"
    from core import body_views

    if body_views.desktop_hidden():
        return False, "bedenin şu an web sayfasında; masaüstünde bir yere gidemezsin"
    if not _yer_serbest():
        return False, "yerinde durması istendi"
    sevgi, yor = _ic_durum()
    if fiil == UZAKLAS and snap.get("base") in ("sitting", "ledge_sitting", "lying_side"):
        if not _kalk_komutu("uzaklaş"):
            return False, "beden komutu almadı"   # the shell queue runs stand, then the walk
    elif fiil in (YANINA, OTUR) and snap.get("base") in ("sitting", "ledge_sitting", "lying_side"):
        pass   # already seated: the shell judges whether her seat is still a good spot (stay) or she gets up and goes
    elif snap.get("base") != "standing":
        return False, "ayakta değildi"
    return _yer_iste(_KIP[fiil], h, sevgi, yor)


# ---------------------------------------------------------------- sense of space (§8C.7)
def uzay_yap(fiil: str) -> tuple[bool, str]:
    """One space verb now (her life loop's `git`, a dev act). The walk goes through the single walking authority
    (`initiative.walk_to`: the shell resolves the spot from geometry and reports the real outcome); `imleci_izle` starts
    the chase. -> (taken, her words)."""
    if fiil not in UZAY_FIILLERI:
        raise ValueError(f"bilinmeyen fiil: {fiil}")
    if fiil == IMLEC:
        return imleci_basla()
    from core.mind import initiative

    return initiative.walk_to(fiil, "kendi_karari")


def _imlec_fiziksel() -> tuple[float, float] | None:
    """The cursor in physical px (Win32); only compared with itself (did it move), so the shell's logical space is
    not needed here. Not Windows / unreadable -> None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        p = wintypes.POINT()
        if not ctypes.windll.user32.GetCursorPos(ctypes.byref(p)):
            return None
        return float(p.x), float(p.y)
    except (OSError, AttributeError, ValueError):
        _swallowed()
        return None


def _takip_biter(now: float | None = None) -> str:
    """"" while the game can go on, else why not, in her words. The same predicate refuses a start and ends a chase
    (one authority): her body can walk, Eray is here and not in a call / focused work / full screen / talking with her,
    her body is not tired."""
    from core import presence
    from core.mind import initiative, motion

    ok, neden = initiative.can_walk()
    if not ok:
        return neden
    try:
        if presence.state() == "away":
            return "Eray bilgisayarın başında değil"
    except (AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
    ctx = initiative.last_context()
    durum = {"görüşme": "Eray bir görüşmede", "odaklı_iş": "Eray bir işe odaklandı",
             "oyun": "Eray tam ekranda bir şeyle meşgul", "lucy_ile": "Eray seninle konuşuyor"}.get(ctx.activity, "")
    if not durum and ctx.fullscreen:
        durum = "Eray tam ekranda bir şeyle meşgul"
    if durum:
        return durum
    if motion.level(now) >= _YORGUN:
        return "biraz yoruldun"
    return ""


def _bacak() -> tuple[bool, str]:
    """One chase leg: toward where the cursor is (the shell reads it)."""
    from core.mind import initiative

    with _LOCK:
        t = _S["takip"]
        if t is not None:
            t["bacak_at"] = time.time()
    return initiative.walk_to(IMLEC_BACAGI, "kendi_karari")


def imleci_basla(now: float | None = None) -> tuple[bool, str]:
    """Start chasing Eray's cursor (playfully; the game ends by `takip_adimi`'s evidence, never by a timer)."""
    with _LOCK:
        if _S["takip"] is not None:
            return True, "zaten imlecin peşindesin"
    neden = _takip_biter(now)
    if neden:
        return False, f"imlecin peşine takılmadın: {neden}"
    ilk = _imlec_fiziksel()
    if ilk is None:
        return False, "imlecin nerede olduğunu okuyamadın"
    stop = threading.Event()
    with _LOCK:
        _S["takip"] = {"son": ilk, "basladi": time.time() if now is None else float(now), "bacak_at": 0.0}
        _S["dur"] = stop
    ok, sonuc = _bacak()
    if not ok:
        with _LOCK:
            _S["takip"], _S["dur"] = None, None
        return False, sonuc
    _log("imleç peşinde: başladı")
    threading.Thread(target=_takip_dongusu, args=(stop,), daemon=True, name="imlec-takip").start()
    return True, "imlecin peşine düştün"


def _takip_dongusu(stop: threading.Event) -> None:
    while not stop.wait(_TAKIP_ARALIK):
        try:
            if not takip_adimi():
                return
        except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
            _swallowed()
            takip_bitir("takip bozuldu")
            return


def takip_bitir(neden: str) -> None:
    """The chase is over (her own state or his said why); she finishes the step she is on."""
    with _LOCK:
        if _S["takip"] is None:
            return
        stop = _S["dur"]
        _S["takip"], _S["dur"] = None, None
        _S["takip_son"] = {"neden": str(neden or "")[:120], "at": time.time()}
    if stop is not None:
        stop.set()
    _log(f"imleç peşinde: bitti ({neden})")


def takip_adimi(now: float | None = None) -> bool:
    """One look at the chase: ends on evidence (see the module doc) or sends the next leg once the last one arrived
    and the cursor has moved on. -> whether it goes on."""
    from core.mind import initiative

    with _LOCK:
        t = dict(_S["takip"]) if _S["takip"] else None
    if t is None:
        return False
    neden = _takip_biter(now)
    if neden:
        takip_bitir(neden)
        return False
    y = initiative.son_yuruyus()
    if y.get("hedef") != IMLEC_BACAGI or float(y.get("at") or 0.0) < float(t["bacak_at"]) - 1.0:
        takip_bitir("başka bir yere yürüdün")   # another walk took the body (Eray's request, her own roam)
        return False
    durum = str(y.get("durum") or "")
    if durum in ("istendi", "yola_cikti"):
        return True
    if durum != "vardi":
        takip_bitir(str(y.get("neden") or "yolda durdun"))
        return False
    cur = _imlec_fiziksel()
    if cur is None or math.hypot(cur[0] - t["son"][0], cur[1] - t["son"][1]) <= _IMLEC_TITREME:
        takip_bitir("imleç durdu, yakaladın")
        return False
    with _LOCK:
        if _S["takip"] is not None:
            _S["takip"]["son"] = cur
    ok, sonuc = _bacak()
    if not ok:
        takip_bitir(sonuc)
        return False
    return True


def takip_aktif() -> bool:
    with _LOCK:
        return _S["takip"] is not None


# ---------------------------------------------------------------- her awareness of space
def _simdiki_yer() -> dict | None:
    """Where she stands on the floor now, in her words: her window (`self_state`, Qt logical px) against the layout
    the shell last resolved (`destinations.yerlesim`). Not on the floor (seated on a window edge, ...) / no layout
    yet -> None (never guessed)."""
    try:
        from body import destinations
        from core import posture, self_state

        if posture.current() != "standing":
            return None
        lay = destinations.yerlesim()
        st = self_state.get() or {}
        w = float((st.get("window") or {}).get("w") or 0)
        x = float((st.get("screen") or {}).get("x") or 0) + w / 2.0
        if w <= 0 or not lay["monitors"]:
            return None
        for m in lay["monitors"]:
            mx, _my, mw, _mh = m["geom"]
            if mx <= x < mx + mw:
                return destinations.konum_tarifi(x, m, lay["monitors"], w)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
    return None


def _fiziksel_gorunum() -> dict | None:
    """(Win32, physical px) the monitors by x, Eray's foreground window and the cursor — for her words only
    (which monitor, which part of it). Not Windows / unreadable -> None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        mons: list[tuple[int, int, int, int]] = []
        cb_t = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                  wintypes.LPARAM)

        def _cb(_h, _dc, rc, _lp):
            r = rc.contents
            mons.append((r.left, r.top, r.right, r.bottom))
            return 1

        u.EnumDisplayMonitors(0, 0, cb_t(_cb), 0)
        hwnd = u.GetForegroundWindow()
        r = wintypes.RECT()
        pencere = (r.left, r.top, r.right, r.bottom) if hwnd and u.GetWindowRect(hwnd, ctypes.byref(r)) else None
        if pencere is not None:
            from tools.window_state import foreground_title, is_own_title

            if is_own_title(foreground_title() or ""):
                pencere = None   # her own window is in front: that is not what Eray works in
        return {"monitors": sorted(mons), "pencere": pencere, "imlec": _imlec_fiziksel()}
    except (ImportError, OSError, AttributeError, ValueError):
        _swallowed()
        return None


def _monitor_sozu(sira: int, n: int) -> str:
    return "ekranda" if n < 2 else "sol monitörde" if sira == 0 else "sağ monitörde" if sira == n - 1 else "orta monitörde"


def _eray_odagi(gorunum: dict | None) -> list[str]:
    """Where Eray's window and cursor are, as plain facts ("Eray'ın çalıştığı pencere sağ monitörde, monitörün sol
    yarısında; imleç sol monitörde")."""
    g = gorunum
    if not g or not g.get("monitors"):
        return []
    mons = g["monitors"]
    out: list[str] = []

    def nerede(x: float, y: float) -> int:
        for i, (a, b, c, d) in enumerate(mons):
            if a <= x < c and b <= y < d:
                return i
        return -1

    r = g.get("pencere")
    if r:
        i = nerede((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)
        if i >= 0:
            a, _b, c, _d = mons[i]
            pay = (r[2] - r[0]) / max(1.0, float(c - a))
            orta = ((r[0] + r[2]) / 2.0 - a) / max(1.0, float(c - a))
            parca = ("monitörün neredeyse tamamını kaplıyor" if pay >= 0.85 else
                     "monitörün sol yarısında" if orta < 0.4 else "monitörün sağ yarısında" if orta > 0.6
                     else "monitörün ortasında")
            out.append(f"Eray'ın çalıştığı pencere {_monitor_sozu(i, len(mons))}, {parca}.")
    c = g.get("imlec")
    if c:
        i = nerede(c[0], c[1])
        if i >= 0:
            out.append(f"İmleci {_monitor_sozu(i, len(mons))}.")
    return out


def uzay_satiri(now: float | None = None) -> str:
    """Her sense of space for the 'Bedenin' section of her snapshot: where she stands, where Eray's window and cursor
    are, the chase while it goes, and how the last one ended. Facts only; what to do with them is her mind's.
    Whatever is unknown is left out."""
    parts: list[str] = []
    yer = _simdiki_yer()
    if yer:
        konum = yer["konum"]
        parts.append(f"Ekranda {konum}{'sin' if konum.endswith('nde') else 'sın'}.")
    parts.extend(_eray_odagi(_fiziksel_gorunum()))
    t = time.time() if now is None else float(now)
    with _LOCK:
        aktif, son = _S["takip"] is not None, dict(_S["takip_son"] or {})
    if aktif:
        parts.append("Şu an Eray'ın imlecinin peşindesin; imleç durunca ya da Eray işine dönünce biter.")
    elif son and t - float(son.get("at") or 0.0) <= _takip_taze():
        parts.append(f"Az önce imlecin peşinden koşmuştun; bitti: {son.get('neden')}.")
    return " ".join(parts)


def _takip_taze() -> float:
    try:
        from core.mind import initiative

        return float(initiative.CHAT_RECENT_SEC)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return 90.0


def _bind() -> None:
    """POSTURE_CHANGED: a ledge seat's arrival proof (bus dedupes)."""
    try:
        from core import bus

        bus.subscribe(bus.POSTURE_CHANGED, on_posture, module="body_fiils")
    except (ImportError, AttributeError, ValueError):
        _swallowed()


_bind()


def snapshot() -> dict:
    with _LOCK:
        return {"dev": dict(_S["dev"]) if _S["dev"] else None, "yer": dict(_S["yer"]), "gorulen": _S["gorulen"],
                "takip": dict(_S["takip"]) if _S["takip"] else None, "takip_son": _S["takip_son"]}


def reset_for_tests() -> None:
    with _LOCK:
        stop = _S["dur"]
        _S.update(dev=None, gorulen=None, yer={}, takip=None, takip_son=None, dur=None)
    if stop is not None:
        stop.set()
    try:
        from body import gaze

        gaze.clear_gaze_target(GAZE_WHY)
    except ImportError:
        _swallowed()
