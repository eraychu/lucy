"""Watching-together body verbs (C5 V1): `yanina_git`, `otur`, `kalk`, `uzaklas` while Lucy watches with Eray.

- **Single authorities:** the watched place is `perception.watch_activity.izlenen()` (C4 `izle`, read-only here) or a
  dev-harness target (`dev_hedef`, TTL; `watch_start` dev act, JARVIS_DEV_API only). Posture stays the posture
  machine's; geometry stays the shell's (K4): this module says the intent and the inner state (liking, fatigue), the
  shell (`body/watch_seat`) scores the K8 seats (`body/destinations.watch_seats`) and walks / sits. Gaze: while a
  watch target exists `set_gaze_target("izle", rect)` (body/gaze.py), cleared when it goes.
- **Verbs** (one advertiser `izle_beden`; the arbiter weighs them against everything else, ADR-044):
  `yanina_git` (beden: walk next to the picture, or onto a ledge seat via S1's route, never covering it), `otur`
  (beden: settle in, a ledge or the floor, source `self`), `kalk` (beden: satiation or the watch is over; only from
  `self`/`auto`/`physical` seats, never Eray's — E1, the posture machine enforces it too), `uzaklas` (beden: sulk or
  anger walks her away from the picture). Getting up is a body act: `kalk` (and `uzaklas` while seated) carry
  `kalkis=True`, so the arbiter gates them by `initiative.rise_receptivity`, not by the standing body's gate.
- **Evidence:** a verb is `basladi` only when the shell queue took the command; the shell reports the real outcome
  (`note_yer`: yola_cikti / vardi / yarida / yer_yok / engellendi); a ledge seat is proved by POSTURE_CHANGED.
- No clocks, quotas or counters; no word lists. Numbers here are engineering bounds (TTL, rect tolerance).
"""
from __future__ import annotations

import sys
import threading
import time
import uuid

from core.jarvis_log import swallowed as _swallowed

AD = "izle_beden"
YANINA, OTUR, KALK, UZAKLAS = "yanina_git", "otur", "kalk", "uzaklas"
FIILLER = (YANINA, OTUR, KALK, UZAKLAS)
OLAY = "izle_yer"              # arbiter event: the watched place appeared / went (a body decision moment)
GAZE_WHY = "izle"
VARSAYILAN_ETKINLIK = "erayla_izlemek"
_DURUMLAR = ("yola_cikti", "vardi", "yarida", "yer_yok", "engellendi")
_KIP = {YANINA: "yanina", OTUR: "otur", UZAKLAS: "uzak"}

# Engineering bounds (not behaviour).
DEV_TTL_MAX = 120.0            # a dev target never outlives the harness (dev_overrides' bound)
_GAZE_TTL = 600.0              # gaze slot safety if this writer never syncs again (body/gaze MAX_TTL_S)
_RECT_TOL = 24                 # px: the same watched place (a player window nudged is still the same place)

_LOCK = threading.RLock()
_S: dict = {"dev": None, "gorulen": None, "yer": {}}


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
    """Gaze follows the watch target; the target appearing / going is a body decision moment (arbiter event).
    `force`: re-set the gaze slot even if the place is unchanged (a new dev target brings a new TTL)."""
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
    if degisti:
        try:
            from core.mind import arbiter

            arbiter.olay_bildir(OLAY)
        except (ImportError, AttributeError):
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


def uzakta(h: dict | None = None) -> bool:
    h = hedef() if h is None else h
    with _LOCK:
        y = dict(_S["yer"])
    return (h is not None and y.get("kip") == "uzak" and y.get("durum") in ("yola_cikti", "vardi")
            and not y.get("kaydi") and _ayni(y.get("rect"), h.get("rect")))


# ---------------------------------------------------------------- inner state (read)
def _posture() -> dict:
    try:
        from core import posture

        return dict(posture.get_machine().snapshot())
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
        return {"base": "", "entered_source": ""}


def kendi_kalkabilir(snap: dict | None = None) -> bool:
    """E1: she may stand up by herself only from a seat that `self`/`auto`/`physical` put her in, never Eray's."""
    from core.posture import machine

    s = _posture() if snap is None else snap
    return s.get("base") in machine.SELF_LEAVABLE and s.get("entered_source") in machine.SELF_LEAVE_FROM


def _kendi_koltugu() -> bool:
    """The seat she is in is one this module took her to (after the watch ended only that seat is hers to leave)."""
    with _LOCK:
        y = dict(_S["yer"])
    kol = y.get("koltuk") or {}
    return y.get("durum") == "vardi" and not y.get("kaydi") and bool(kol.get("otur"))


def _yer_serbest() -> bool:
    """Eray's "stay put" rule (`state_manager.can("roam")`): no walking verb then."""
    try:
        from core import state_manager

        return bool(state_manager.can("roam"))
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
        return False


def kus_ofke() -> tuple[float, str]:
    """Sulk / anger strength (C3 authority, the same reading as a refused place request) and its reason."""
    try:
        from core.mind import initiative

        return initiative._ret_istegi()
    except (ImportError, AttributeError):
        _swallowed()
        return 0.0, ""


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


def _ic_durum() -> tuple[float, float, str]:
    """(liking of the watch activity, body fatigue, activity key) at the decision moment."""
    h = hedef()
    key = (h or {}).get("etkinlik") or VARSAYILAN_ETKINLIK
    try:
        from core.mind import life, motion

        return _x(life.sevgi(key)), _x(motion.level()), key
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return 0.5, 0.0, key


def yap(fiil: str) -> tuple[bool, str]:
    """Run one verb now (the arbiter's executor and the dev act share it). -> (command taken, reason)."""
    if fiil not in FIILLER:
        raise ValueError(f"bilinmeyen fiil: {fiil}")
    h = sync()
    snap = _posture()
    if fiil == KALK:
        if not kendi_kalkabilir(snap):
            return False, "Eray oturttu" if snap.get("entered_source") == "user" else "kendi kalkacağı bir oturuş yok"
        ok = _kalk_komutu("kalk")
        return ok, "kalkıyor" if ok else "beden komutu almadı"
    if h is None:
        return False, "izlenen bir şey yok"
    if not _yer_serbest():
        return False, "yerinde durması istendi"
    sevgi, yor, _key = _ic_durum()
    if fiil == UZAKLAS and snap.get("base") in ("sitting", "ledge_sitting", "lying_side"):
        if not kendi_kalkabilir(snap):
            return False, "Eray oturttu"
        if not _kalk_komutu("uzaklaş"):
            return False, "beden komutu almadı"   # the shell queue runs stand, then the walk
    elif fiil in (YANINA, OTUR) and snap.get("base") in ("sitting", "ledge_sitting", "lying_side"):
        # Already seated: the shell judges whether her seat is still a good spot (stay) or she gets up and goes.
        if not kendi_kalkabilir(snap):
            return False, "Eray oturttu"
    elif snap.get("base") != "standing":
        return False, "ayakta değildi"
    return _yer_iste(_KIP[fiil], h, sevgi, yor)


def _secim_yap(fiil: str):
    def _f(secim):
        from core.mind.arbiter import Sonuc

        ok, neden = yap(fiil)
        return Sonuc("basladi" if ok else "engellendi", neden)
    return _f


# ---------------------------------------------------------------- advertiser
def _secenekler(d) -> list:
    """Options for the body while a watch target exists (and `kalk` from her own seat). Pure apart from reads."""
    from core.mind.arbiter import Bilesen, Secenek

    if str(getattr(d, "kaynak", "")).startswith("davet:"):
        return []   # Eray invited her to roam: that decision is about roaming, not the video
    h = hedef(getattr(d, "now", None))
    snap = _posture()
    base = str(snap.get("base") or "")
    yasam = getattr(d, "yasam", None)
    key = (h or {}).get("etkinlik") or VARSAYILAN_ETKINLIK
    sevgi = _x((getattr(yasam, "sevgi", {}) or {}).get(key, 0.5))
    doyma = _x((getattr(yasam, "doyma", {}) or {}).get(key, 0.0))
    yor = _x(getattr(d, "beden_yorgunlugu", 0.0))
    kus, kus_neden = kus_ofke()
    out: list = []
    serbest = _yer_serbest()

    def sec(fiil: str, tur: str, tetik: set, bil: list, ipucu: str, kalkis: bool = False):
        out.append(Secenek(ad=f"beden:{fiil}", tur=tur, tetik=frozenset(tetik), bilesenler=tuple(bil), onem=fiil,
                           yap=_secim_yap(fiil), ipucu=ipucu, kalkis=kalkis))

    if h is not None and serbest and base == "standing":
        dinc = Bilesen("dinclik", 1.0 - yor, "gerekli", "yorgundun" if yor >= 0.5 else "dinçtin")
        if not yaninda(h) and not uzakta(h):
            sec(YANINA, "beden", {OLAY, "hareket"},
                [Bilesen("istek", sevgi * (1.0 - kus), "gerekli",
                         "Eray'la birlikte izlemek için yanına gitmek istedin" if kus < 0.5 else kus_neden), dinc],
                "izlediğiniz şeyin yanına gitmek")
        if not uzakta(h):
            sec(OTUR, "beden", {OLAY, "hareket"},
                [Bilesen("istek", max(sevgi, yor) * (1.0 - kus), "gerekli",
                         "yorgundun, oturup izlemek istedin" if yor >= sevgi else "rahatça yerleşip izlemek istedin")],
                "izlemek için güzel bir yere oturmak")
    if h is not None and serbest and base != "standing" and kendi_kalkabilir(snap) and not yaninda(h) \
            and not uzakta(h):
        # Seated in her own seat when the picture appears / moves: settle for it (stay, or get up and move).
        sec(OTUR, "beden", {OLAY, "hareket"},
            [Bilesen("istek", max(sevgi, yor) * (1.0 - kus), "gerekli", "izlemek için yerine yerleşmek istedin")],
            "izlemek için güzel bir yere oturmak", kalkis=True)
    if kendi_kalkabilir(snap) and (h is not None or _kendi_koltugu()):
        if h is None:
            x, neden = 1.0 - yor, "izleme bitmişti"
        else:
            x, neden = doyma, "izlemeye doymuştun" if doyma >= 0.5 else "izlemekten henüz sıkılmamıştın"
        sec(KALK, "beden", {OLAY, "etkinlik_bitti", "duygu", "varlik", "hareket"},
            [Bilesen("istek", x, "gerekli", neden)], "oturduğun yerden kalkmak", kalkis=True)
    if h is not None and serbest and kus > 0.0 and not uzakta(h) and (base == "standing" or kendi_kalkabilir(snap)):
        sec(UZAKLAS, "beden", {OLAY, "duygu", "hareket"}, [Bilesen("istek", kus, "gerekli", kus_neden)],
            "Eray'dan ve izlediğinizden uzaklaşmak", kalkis=base != "standing")
    return out


def _on_karar(**_p) -> None:
    """YASAM_KARAR: after every decision the gaze / event state follows the watch target (the watch may have just
    started or ended in that decision)."""
    sync()


def install() -> None:
    """Register the advertiser (re-register is safe) and the bus listeners (deduplicated by the bus)."""
    from core.mind import arbiter

    arbiter.register(AD, _secenekler)
    try:
        from core import bus

        bus.subscribe(bus.YASAM_KARAR, _on_karar, module="body_fiils")
        bus.subscribe(bus.POSTURE_CHANGED, on_posture, module="body_fiils")
    except (ImportError, AttributeError, ValueError):
        _swallowed()


def snapshot() -> dict:
    with _LOCK:
        return {"dev": dict(_S["dev"]) if _S["dev"] else None, "yer": dict(_S["yer"]), "gorulen": _S["gorulen"]}


def reset_for_tests() -> None:
    with _LOCK:
        _S.update(dev=None, gorulen=None, yer={})
    try:
        from body import gaze

        gaze.clear_gaze_target(GAZE_WHY)
    except ImportError:
        _swallowed()
