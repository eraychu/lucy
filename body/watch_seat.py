"""C5 V1 shell glue (GUI thread): the `izle_yer` command -> a scored K8 seat -> a walk, or S1's ledge route.

The backend (`core/mind/body_fiils`) gives the intent (`kip`: yanina / otur / uzak), the watched rect (Win32 physical)
and her inner state (liking, fatigue); geometry is read and judged here (K4). The seat comes from
`body/destinations.watch_seats` + `pick_seat` (probabilistic by score). A ledge goes through S1's `_sit_on_window`
(route `then="sit_ledge:<hwnd>"`, source `self`, the seat judged on landing); a floor spot is a `walk_to` route whose
`then="izle:<kip>:<istek>"` comes back here on arrival (`route_then`): `otur` sits down (`sitting`, source `self`).
Every outcome goes to `body_fiils.note_yer` (no assumed success).
"""
from __future__ import annotations

import random

from body.pet_config import WALK_STEP_PX, _walk_log
from core.jarvis_log import swallowed as _swallowed

THEN = "izle:"


def _report(istek: str, durum: str, koltuk: dict | None = None, neden: str = "") -> None:
    if not istek:
        return
    try:
        from core.mind import body_fiils

        body_fiils.note_yer(istek, durum, koltuk=koltuk, neden=neden)
    except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
        _swallowed()


def left_spot() -> None:
    """A walk started (`locomotion.start_route`): a seat she had arrived at is left (`body_fiils.note_moved`)."""
    try:
        from core.mind import body_fiils

        body_fiils.note_moved()
    except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
        _swallowed()


def _windows(pet) -> list:
    fn = getattr(pet, "_roam_windows", None)
    return list(fn()) if callable(fn) else []


def _sit_here(pet, kip: str) -> bool:
    """Floor seat (`otur`): the posture authority decides (source `self`); `yanina` stays standing."""
    if kip != "otur":
        return True
    from core import posture
    pet._handle_cmd({"op": "pose", "pose": "sitting", "source": "self", "reason": "izle: otur"})
    return posture.current() == "sitting"


def _own_seat() -> bool:
    try:
        from core.mind import body_fiils
        return body_fiils.kendi_kalkabilir()
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return False


def _here(pet, pick: dict) -> bool:
    """The picked seat is the one she is sitting in now (the same window top, or the same floor spot)."""
    sitting = getattr(pet, "_sitting", None)
    if sitting is not None:
        return pick["tur"] == "kenar" and int(pick.get("hwnd") or 0) == int(sitting.get("hwnd") or 0)
    if pick["tur"] != "zemin" or pet.y() < pet._bottom_y() - 2:
        return False
    return abs(pet.x() + pet.width() / 2.0 - pick["x"]) <= 2 * WALK_STEP_PX


def handle(pet, cmd: dict) -> bool:
    """`izle_yer` (bridge `_handle_cmd`). -> True when a walk / route / seat started or happened."""
    from body import destinations, locomotion, pet_windows
    from core import posture

    cmd = cmd or {}
    istek, kip = str(cmd.get("istek") or ""), str(cmd.get("kip") or "")
    if kip not in destinations.KIPLER:
        _report(istek, "engellendi", neden=f"bilinmeyen kip {kip!r}")
        return False
    if pet._dragging or pet._dropping or locomotion.walking(pet) or locomotion.airborne(pet):
        _report(istek, "engellendi", neden="o an tutuluyordun, düşüyordun ya da yürüyordun")
        return False
    from core.posture import machine
    seated = posture.current() in machine.SELF_LEAVABLE
    if seated and not _own_seat():
        # E1: a seat Eray put her in stays his; she does not get up from it by herself.
        _report(istek, "engellendi", neden="Eray oturttu, kendiliğinden kalkmazsın")
        return False
    if not seated and posture.current() != "standing":
        _report(istek, "engellendi", neden="ayakta değildin")
        return False
    if not seated and pet.y() < pet._bottom_y() - 2:
        # Standing on a window top (she stood up from a ledge seat): nothing holds her there, she drops first.
        fall = getattr(pet, "_fall_off_top", None)
        if callable(fall):
            fall()
        _report(istek, "engellendi", neden="pencerenin üstündeydin, önce indin")
        return False
    try:
        monitors = pet._roam_screens()
        windows = [pet._ledge_logical(w) for w in _windows(pet)]
        rect = cmd.get("rect")
        if rect:
            l, t, r, b = (int(v) for v in rect)
            watched = pet._ledge_logical(pet_windows.WindowRect(0, "", l, t, r, b))
            watched = (watched.left, watched.top, watched.right, watched.bottom)
        else:   # C4 knew the monitor but not the rect: Eray's focus window is the place
            act = next((w for w in windows if getattr(w, "active", False)), None)
            watched = (act.left, act.top, act.right, act.bottom) if act is not None else None
    except (RuntimeError, OSError, AttributeError, TypeError, ValueError):
        _swallowed()
        _report(istek, "engellendi", neden="ekran ya da pencereler okunamadı")
        return False
    if watched is None:
        _report(istek, "yer_yok", neden="izlenen pencerenin yeri bilinmiyordu")
        return False
    w, h = pet.width(), pet.height()
    fs = cmd.get("fullscreen")
    seats = destinations.watch_seats(
        watched, monitors, windows, {"x": pet.x(), "w": w, "h": h}, kip=kip,
        fullscreen=None if fs is None else bool(fs), seat_drop=float(pet._ledge_seat_drop_px()),
        sevgi=float(0.5 if cmd.get("sevgi") is None else cmd.get("sevgi")),
        yorgunluk=float(cmd.get("yorgunluk") or 0.0))
    pick = destinations.pick_seat(seats, random)
    full = destinations.tam_ekran(watched, monitors) if fs is None else bool(fs)
    _walk_log(f"[izle] kip={kip} tam_ekran={full} adaylar=" + ", ".join(
        f"{s['tur']}{'*' if s.get('kendi') else ''}@{s['x']}({s['monitor']}) skor={s['skor']:.2f} ortme={s['ortme']:.2f}"
        for s in sorted(seats, key=lambda s: -s["skor"])[:6]))
    if pick is None:
        _report(istek, "yer_yok", neden="izlemek için uygun bir yer yoktu")
        return False
    _walk_log(f"[izle] seçilen {pick['tur']}{' (izlenen pencerenin üstü)' if pick.get('kendi') else ''} x={pick['x']} "
              f"monitor={pick['monitor']} skor={pick['skor']:.2f} ortme={pick['ortme']:.2f}")
    if seated:
        if kip != "uzak" and _here(pet, pick):
            # Her own seat is still a good spot for this picture: she stays (no needless get-up).
            _walk_log(f"[izle] yerinde kaldı ({posture.current()})")
            _report(istek, "vardi", pick)
            return True
        # Another spot is better (e.g. a fullscreen picture now covers her floor seat): she gets up the way `kalk`
        # does (a self stand; the posture authority decides), then goes there.
        pet._handle_cmd({"op": "pose", "pose": "standing", "source": "self", "reason": "izle: yer değiştir"})
        if posture.current() != "standing":
            _report(istek, "engellendi", pick, neden="kalkamadın")
            return False
        if pet.y() < pet._bottom_y() - 2:
            fall = getattr(pet, "_fall_off_top", None)
            if callable(fall):
                fall()
            _report(istek, "yarida", pick, neden="pencerenin üstünden kalktın, önce indin")
            return False
    if pick["tur"] == "kenar":
        ok, why = pet._sit_on_window(source="self", hwnd=int(pick["hwnd"]))   # S1 route, reused
        if ok is None:
            _report(istek, "yola_cikti", pick)
            return True
        if ok:
            _report(istek, "yola_cikti", pick)    # seated in place: POSTURE_CHANGED proves the arrival
            return True
        _report(istek, "engellendi", pick, neden=why)
        return False
    cx = pet.x() + w / 2.0
    if abs(cx - pick["x"]) <= 2 * WALK_STEP_PX:
        sat = _sit_here(pet, kip)
        _report(istek, "vardi" if sat else "engellendi", pick, neden="" if sat else "oturamadın")
        return sat
    # The seat and `yola_cikti` go first: a route that ends inside the walk_to call (already there after the clamp,
    # aborted at once) reports its own outcome through `route_then` / `route_failed`, which must stay the last word.
    pet._izle_koltuk = dict(pick)
    _report(istek, "yola_cikti", pick)
    pet._handle_cmd({"op": "walk_to", "x": int(pick["x"]), "source": "self", "then": f"{THEN}{kip}:{istek}"})
    if pet._izle_koltuk is not None and getattr(pet, "_route", None) is None and not locomotion.walking(pet):
        pet._izle_koltuk = None
        _report(istek, "engellendi", pick, neden="yol kurulamadı")
        return False
    return True


def _parse(then) -> tuple[str, str]:
    rest = str(then)[len(THEN):]
    kip, _sep, istek = rest.partition(":")
    return kip, istek


def route_then(pet, then, r=None) -> None:
    """Route end (locomotion `_finish_route`): arrived -> `otur` sits; stopped / re-targeted -> yarida."""
    kip, istek = _parse(then)
    r = r or {}
    pick = getattr(pet, "_izle_koltuk", None)
    pet._izle_koltuk = None
    if r.get("stop") or r.get("retarget"):
        _report(istek, "yarida", pick, neden="yolda kesildi")
        return
    try:
        arrived = abs(pet.x() - int(r.get("x", pet.x()))) <= 2 * WALK_STEP_PX
    except (RuntimeError, AttributeError, TypeError, ValueError):
        arrived = False
    if not arrived:
        _report(istek, "yarida", pick, neden="hedefe varmadın")
        return
    sat = _sit_here(pet, kip)
    _report(istek, "vardi" if sat else "yarida", pick, neden="" if sat else "oturamadın")


def route_failed(pet, then, reason: str) -> None:
    """The route was aborted or replaced (grab, blocked, a new route): the place was not reached."""
    kip, istek = _parse(then)
    pick = getattr(pet, "_izle_koltuk", None)
    pet._izle_koltuk = None
    _report(istek, "yarida", pick, neden=f"yolda kesildi: {reason}")
