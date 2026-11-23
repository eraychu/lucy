"""C5 V1 K8 seats (`body/destinations.watch_seats` / `pick_seat`, pure): scored candidates, not a rule.

Fullscreen -> never a top-edge seat on the picture (and its monitor's floor loses to the other monitor's floor);
windowed + room + an up-jump's reach -> the top edge is a candidate (out of reach or no room -> not); the chosen seat
never covers the picture while a clear seat exists; fatigue weighs against climbing; `uzak` goes farther.

Run: python tests/destinations_test.py
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from body import destinations as D  # noqa: E402

PASS = 0
MONS = [{"ad": "ana monitör", "geom": (0, 0, 1920, 1032)}, {"ad": "monitör 2", "geom": (1920, 0, 1920, 1032)}]
PET = {"x": 2600, "w": 300, "h": 450}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def win(hwnd, l, t, r, b, active=False):
    return {"hwnd": hwnd, "left": l, "top": t, "right": r, "bottom": b, "active": active}


def test_fullscreen() -> None:
    full = (0, 0, 1920, 1080)
    check(D.tam_ekran(full, MONS), "a rect over the whole work area is fullscreen")
    check(not D.tam_ekran((100, 200, 1200, 800), MONS), "a player window is not fullscreen")
    ws = [win(7, *full, active=True)]
    for kip in ("yanina", "otur"):
        seats = D.watch_seats(full, MONS, ws, PET, kip=kip)
        check(not any(s["tur"] == "kenar" and s["kendi"] for s in seats), f"{kip}: fullscreen -> no top-edge seat")
        for seed in range(40):
            p = D.pick_seat(seats, random.Random(seed))
            check(p is not None and not p["kendi"] and p["ortme"] == 0.0,
                  f"{kip}: fullscreen pick never on/over the picture ({p})")
            check(p["monitor"] == "monitör 2", "the other monitor's floor beats the covered floor")
        same = [s for s in seats if s["monitor"] == "ana monitör"]
        check(same and all(s["ortme"] > 0 for s in same), "the fullscreen monitor's floor covers the picture")
    # explicit flag wins over geometry (dev act `fullscreen: true` on a windowed rect)
    rect = (600, 500, 1500, 900)
    seats = D.watch_seats(rect, MONS, [win(7, *rect)], {"x": 700, "w": 300, "h": 450}, fullscreen=True)
    check(not any(s["kendi"] for s in seats), "fullscreen=True -> no top-edge seat even with room")
    # one monitor, fullscreen: every seat covers -> the least covering is still a place (an overlay always covers)
    one = MONS[:1]
    seats = D.watch_seats(full, one, ws, {"x": 400, "w": 300, "h": 450})
    p = D.pick_seat(seats, random.Random(1))
    check(p is not None and p["ortme"] > 0, "single fullscreen monitor: a seat is still chosen (all cover)")


def test_windowed_top_edge() -> None:
    rect = (600, 650, 1500, 1000)          # top 650: 382 px above the floor -> inside an up-jump's reach (450)
    pet = {"x": 200, "w": 300, "h": 450}
    seats = D.watch_seats(rect, MONS, [win(7, *rect, active=True)], pet, kip="otur")
    top = [s for s in seats if s["kendi"]]
    check(len(top) == 1 and top[0]["tur"] == "kenar" and top[0]["hwnd"] == 7 and top[0]["ortme"] == 0.0,
          f"windowed + room + reach -> the top edge is a candidate ({top})")
    picks = [D.pick_seat(seats, random.Random(s)) for s in range(200)]
    check(any(p["kendi"] for p in picks) and any(not p["kendi"] for p in picks),
          "scored and drawn: the top edge is chosen sometimes, not by rule")
    high = (600, 300, 1500, 900)            # 732 px above the floor: out of reach
    check(not any(s["kendi"] for s in D.watch_seats(high, MONS, [win(7, *high)], pet)),
          "an out-of-reach top is not a candidate (S1, no teleport)")
    stuck = (600, 100, 1500, 1000)          # 100 px under the monitor top: no room for her
    pet_tall = {"x": 200, "w": 300, "h": 450}
    check(not any(s["kendi"] for s in D.watch_seats(stuck, MONS, [win(7, *stuck)], pet_tall)),
          "no room above the top edge -> not a candidate")
    other = win(9, 2100, 700, 2900, 1032)   # another window's ledge on monitor 2
    seats = D.watch_seats(rect, MONS, [win(7, *rect), other], pet)
    check(any(s["hwnd"] == 9 and s["tur"] == "kenar" for s in seats), "another window's ledge is a candidate")
    check(not any(s.get("tur") == "kenar" and s["hwnd"] not in (7, 9) for s in seats), "no invented ledges")


def test_never_covers() -> None:
    rng = random.Random(7)
    bad = 0
    for n in range(300):
        gw, gh = rng.randint(400, 1500), rng.randint(250, 800)
        l, t = rng.randint(0, 1920 - gw), rng.randint(0, 1032 - gh)
        rect = (l, t, l + gw, t + gh)
        ws = [win(7, *rect, active=True)]
        if rng.random() < 0.5:
            ol, ot = rng.randint(1920, 3200), rng.randint(500, 900)
            ws.append(win(8, ol, ot, ol + 600, 1032))
        pet = {"x": rng.randint(0, 3500), "w": 300, "h": 450}
        for kip in ("yanina", "otur", "uzak"):
            seats = D.watch_seats(rect, MONS, ws, pet, kip=kip, sevgi=rng.random(), yorgunluk=rng.random())
            p = D.pick_seat(seats, rng)
            if p is None or p["ortme"] > 0.0:
                bad += 1
    check(bad == 0, f"windowed pictures: the chosen seat never covers the picture ({bad} covering picks)")


def test_scores() -> None:
    rect = (600, 650, 1500, 1000)
    pet = {"x": 200, "w": 300, "h": 450}
    ws = [win(7, *rect)]
    rested = next(s for s in D.watch_seats(rect, MONS, ws, pet, yorgunluk=0.0) if s["kendi"])
    tired = next(s for s in D.watch_seats(rect, MONS, ws, pet, yorgunluk=1.0) if s["kendi"])
    check(tired["skor"] < rested["skor"], "fatigue weighs against climbing onto a window top")
    fl = [s for s in D.watch_seats(rect, MONS, ws, pet, kip="otur", yorgunluk=1.0) if s["tur"] == "zemin"]
    fl0 = [s for s in D.watch_seats(rect, MONS, ws, pet, kip="otur", yorgunluk=0.0) if s["tur"] == "zemin"]
    check(max(s["skor"] for s in fl) > max(s["skor"] for s in fl0), "a tired body likes a floor seat more")
    near = D.watch_seats(rect, MONS, ws, pet, kip="yanina")
    far = D.watch_seats(rect, MONS, ws, pet, kip="uzak")
    best_near = max(near, key=lambda s: s["skor"])
    best_far = max(far, key=lambda s: s["skor"])
    check(best_far["gorus"] < best_near["gorus"] and not any(s["tur"] == "kenar" for s in far),
          "uzak: walks away (worse view), floor only")
    lo = D.watch_seats(rect, MONS, ws, pet, sevgi=0.0)
    hi = D.watch_seats(rect, MONS, ws, pet, sevgi=1.0)
    def ratio(ss):
        good = max(s["skor"] for s in ss if s["gorus"] >= 0.99)
        poor = min(s["skor"] for s in ss if s["ortme"] == 0)
        return poor / good
    check(ratio(hi) < ratio(lo), "liking sharpens the wish for a close view")


def test_travel_effort() -> None:
    """L-V1: two equally good floor spots either side of the picture -> the one she stands at wins (travel effort,
    heavier when tired); a sulky walk-away is not held back by distance."""
    rect = (576, 258, 1344, 619)          # the L-V1 windowed rect (logical)
    mons = MONS[:1]
    pet = {"x": 1494 - 150, "w": 300, "h": 450}
    seats = [s for s in D.watch_seats(rect, mons, [], pet, kip="otur") if s["tur"] == "zemin"]
    here = min(seats, key=lambda s: abs(s["x"] - 1494))
    far = max(seats, key=lambda s: abs(s["x"] - 1494))
    check(here["yol"] == 0.0 and far["yol"] > 2.0 and here["skor"] > far["skor"],
          f"the spot she is at beats the far tie ({here['skor']:.2f} vs {far['skor']:.2f})")
    stay = sum(D.pick_seat(seats, random.Random(i))["x"] == here["x"] for i in range(200))
    check(stay >= 160, f"she mostly stays where she is on a tie ({stay}/200)")
    tired = [s for s in D.watch_seats(rect, mons, [], pet, kip="otur", yorgunluk=1.0) if s["tur"] == "zemin"]
    t_far = max(tired, key=lambda s: abs(s["x"] - 1494))
    t_here = min(tired, key=lambda s: abs(s["x"] - 1494))
    check(t_far["skor"] / t_here["skor"] < far["skor"] / here["skor"], "a tired body weighs the walk more")
    uz = D.watch_seats(rect, mons, [], pet, kip="uzak")
    check(max(uz, key=lambda s: s["skor"])["gorus"] < 1.0, "uzak still walks away")


def main() -> int:
    for t in (test_fullscreen, test_windowed_top_edge, test_never_covers, test_scores, test_travel_effort):
        t()
        print(f"OK {t.__name__}")
    print(f"destinations_test: {PASS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
