"""perception/scene_since: did the screen change materially since a line was composed (fake ring, no capture, no model)."""
from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from perception import scene_since as SS  # noqa: E402
from perception import screen_state as S  # noqa: E402
from perception.frame_ring import Frame, FrameRing, hamming  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []
T0 = 1000.0
CALM = 0
BIG = (1 << 24) - 1          # 24 bits away from CALM


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def frame(ts: float, dh: int = CALM, title: str = "Belge A", bright: int = 120) -> Frame:
    return Frame(ts=ts, jpeg=f"jpeg@{ts:.0f}".encode(), thumb=bytes([bright]) * 64, dhash=dh, title=title, diff=0.0)


def ring_of(frames) -> FrameRing:
    r = FrameRing(maxlen=300)
    for f in frames:
        r.add(f)
    return r


def calm(start: float, end: float, title: str = "Belge A"):
    return [frame(float(t), CALM, title) for t in range(int(start), int(end) + 1)]


def fresh_screen(title: str = "Belge A") -> None:
    S.reset_for_tests()
    S.update(now=T0, fg=title)


def test_basis_picks_frame_before_composed() -> None:
    fresh_screen()
    r = ring_of(calm(T0, T0 + 5))
    b = SS.basis_at(T0 + 3.4, ring=r)
    check("basis: newest frame at or before the composition time", b is not None and b.frame.ts == T0 + 3, str(b and b.frame.ts))
    b0 = SS.basis_at(T0 - 50, ring=r)
    check("basis: composed before the ring starts -> the oldest frame", b0 is not None and b0.frame.ts == T0)
    check("basis keeps the composition time itself", b is not None and b.ts == T0 + 3.4)


def test_basis_nearest_is_the_picture_she_saw() -> None:
    """A scene flips at t; the 1 Hz ring has the old scene at t-0.6 and the new one at t+0.4; she looked at t+0.43 (live
    rehearsal 2026-12-13: the basis at the flip moment t was the PRE-flip frame, so her unsaid line was rewritten at once)."""
    fresh_screen()
    t = T0 + 10
    old, new = frame(t - 0.6, CALM, bright=40), frame(t + 0.4, BIG, bright=250)
    tail = [frame(t + 1.4, BIG, bright=250), frame(t + 2.4, BIG, bright=250)]
    r = ring_of(calm(T0, T0 + 9) + [old, new] + tail)
    at_flip = SS.basis_at(t, ring=r)
    check("the old basis (the flip moment): the pre-flip frame", at_flip.frame.ts == t - 0.6, str(at_flip.frame.ts))
    c_old = SS.changed(at_flip, t + 3.0, ring=r)
    check("... which sees a change in the very scene she described", c_old is not None and c_old.visual, str(c_old))
    near = SS.basis_at(t + 0.43, ring=r, nearest=True)
    check("nearest: the frame closest to when she looked", near.frame.ts == t + 0.4 and near.ts == t + 0.43, str(near.frame.ts))
    check("the scene she saw staying put is no change (the unsaid line is not rewritten)", SS.changed(near, t + 3.0, ring=r) is None)
    r2 = ring_of(calm(T0, T0 + 9) + [old, frame(t + 0.6, BIG, bright=250), frame(t + 1.6, BIG, bright=250), frame(t + 2.6, BIG, bright=250)])
    check("a frame after the look is the nearer one: newest-at-or-before would be pre-flip, nearest is post-flip",
          SS.basis_at(t + 0.43, ring=r2).frame.ts == t - 0.6 and SS.basis_at(t + 0.43, ring=r2, nearest=True).frame.ts == t + 0.6)
    check("default semantics unchanged: at or before", SS.basis_at(T0 + 3.5, ring=ring_of(calm(T0, T0 + 5))).frame.ts == T0 + 3)
    check("nearest ties go to the earlier frame", SS.basis_at(T0 + 3.5, ring=ring_of(calm(T0, T0 + 5)), nearest=True).frame.ts == T0 + 3)
    check("nearest on an empty ring -> None", SS.basis_at(T0, ring=FrameRing(), nearest=True) is None)


def test_empty_ring_none() -> None:
    fresh_screen()
    r = FrameRing()
    check("empty ring -> no basis", SS.basis_at(T0, ring=r) is None)
    check("no basis -> no change", SS.changed(None, T0, ring=r) is None)
    b = SS.basis_at(T0, ring=ring_of(calm(T0, T0 + 3)))
    check("ring cleared after the basis (Omni paused) and no title move -> nothing sensed", SS.changed(b, T0 + 9, ring=r) is None)


def test_title_change_is_change() -> None:
    fresh_screen("Belge A")
    r = ring_of(calm(T0, T0 + 10))
    b = SS.basis_at(T0 + 10, ring=r)
    check("still screen, same title -> None", SS.changed(b, T0 + 12, ring=r) is None)
    S.update(now=T0 + 13, fg="Belge B")
    r.add(frame(T0 + 13, CALM, "Belge B"))
    c = SS.changed(b, T0 + 14, ring=r)
    check("page / title moved -> a Change", c is not None and c.title_changed and not c.visual, str(c))
    check("the change carries both titles and both frames", c is not None and (c.title_then, c.title_now) == ("Belge A", "Belge B")
          and c.basis_jpeg == b.frame.jpeg and c.now_jpeg == f"jpeg@{T0 + 13:.0f}".encode(), str(c))
    check("age counts from the composition time", c is not None and abs(c.age_s - 4.0) < 1e-6, str(c and c.age_s))


def test_jolt_is_change() -> None:
    fresh_screen()
    r = ring_of(calm(T0, T0 + 40) + [frame(T0 + 41, BIG, bright=250), frame(T0 + 42, BIG, bright=250)])
    b = SS.basis_at(T0 + 40, ring=r)
    c = SS.changed(b, T0 + 43, ring=r)
    check("a jump on a calm screen is a visual Change", c is not None and c.visual and not c.title_changed, str(c))
    check("it reports the distance and the pixel fraction",
          c is not None and c.ham == hamming(CALM, BIG) and c.frac == 1.0 and c.threshold == 12, str(c))


def test_flash_needs_persistence() -> None:
    fresh_screen()
    base = calm(T0, T0 + 40)
    r = ring_of(base + [frame(T0 + 41, BIG), frame(T0 + 42, CALM)])
    b = SS.basis_at(T0 + 40, ring=r)
    check("a one-frame flash that is gone again is not a change", SS.changed(b, T0 + 43, ring=r) is None)
    r2 = ring_of(base + [frame(T0 + 41, CALM), frame(T0 + 42, BIG)])
    check("a single new frame after the calm one is not yet persistent", SS.changed(b, T0 + 43, ring=r2) is None)
    r3 = ring_of(base + [frame(T0 + 41, BIG)])
    check("one new frame only: not persistent", SS.changed(b, T0 + 42, ring=r3) is None)
    r4 = ring_of(base + [frame(T0 + 41, BIG), frame(T0 + 42, BIG)])
    check("two frames in a row: a change", SS.changed(b, T0 + 43, ring=r4) is not None)


def test_video_activity_not_change() -> None:
    fresh_screen()
    rnd = random.Random(7)
    # a screen that is a different picture every second: any two frames are ~32 bits apart
    busy = [frame(T0 + t, rnd.getrandbits(64)) for t in range(0, 44)]
    r = ring_of(busy)
    b = SS.basis_at(T0 + 40, ring=r)
    usual = SS._usual_ham(r.since(0.0), b, 3.0)
    c = SS.changed(b, T0 + 44, ring=r)
    check("a screen that always cuts has a high baseline", usual is not None and usual >= 28, str(usual))
    check("ordinary cutting at the same gap is not a change", c is None, str(c))
    # the same busy screen, then a pure jolt that is far beyond its own movement
    jolt = [frame(T0 + 41, 0), frame(T0 + 42, 0), frame(T0 + 43, 0)]
    calm_basis = busy[:41]
    rb = ring_of(calm_basis[:-1] + [frame(T0 + 40, (1 << 64) - 1)] + jolt)
    bb = SS.basis_at(T0 + 40, ring=rb)
    cc = SS.changed(bb, T0 + 44, ring=rb)
    check("a jolt above the screen's own movement still shows", cc is not None and cc.ham >= 60, str(cc))


def test_miss_reports_a_move_under_the_baseline() -> None:
    fresh_screen()
    rnd = random.Random(4)
    scenes = [rnd.getrandbits(64) for _ in range(4)]
    # a slideshow: a very different picture every 7 s, already running for 30 s before the line was composed
    r = ring_of([frame(T0 + t, scenes[(t // 7) % 4]) for t in range(0, 45)])
    b = SS.basis_at(T0 + 30, ring=r)
    miss: list = []
    c = SS.changed(b, T0 + 45, ring=r, miss=miss)
    check("a slideshow that was already cycling is the screen's own movement", c is None, str(c))
    check("the near miss is reported with its numbers", len(miss) == 1 and miss[0][0] >= 12 and miss[0][1] > 12
          and miss[0][2] is not None and miss[0][1] == miss[0][2] + 6, str(miss))
    still: list = []
    rs = ring_of(calm(T0, T0 + 10))
    check("a still screen reports no miss", SS.changed(SS.basis_at(T0 + 5, ring=rs), T0 + 10, ring=rs, miss=still) is None
          and still == [], str(still))
    jolt: list = []
    rj = ring_of(calm(T0, T0 + 40) + [frame(T0 + 41, BIG), frame(T0 + 42, BIG)])
    cj = SS.changed(SS.basis_at(T0 + 40, ring=rj), T0 + 43, ring=rj, miss=jolt)
    check("a real change is a Change, not a miss", cj is not None and cj.visual and jolt == [], str(jolt))


def test_few_pairs_uses_floor() -> None:
    fresh_screen()
    r = ring_of(calm(T0, T0 + 2) + [frame(T0 + 3, BIG), frame(T0 + 4, BIG)])
    b = SS.basis_at(T0 + 2, ring=r)
    check("fewer than 5 same-gap pairs: no baseline", SS._usual_ham(r.since(0.0), b, 2.0) is None)
    c = SS.changed(b, T0 + 5, ring=r)
    check("hamming_min alone decides then", c is not None and c.threshold == 12 and c.visual, str(c))


def test_black_frames_title_only() -> None:
    fresh_screen("Oyun")
    black = [frame(T0 + t, CALM, "Oyun", bright=0) for t in range(0, 20)]
    r = ring_of(black + [frame(T0 + 21, BIG, "Oyun", bright=0), frame(T0 + 22, BIG, "Oyun", bright=0)])
    b = SS.basis_at(T0 + 19, ring=r)
    check("black frames never give a visual change", SS.changed(b, T0 + 23, ring=r) is None)
    S.update(now=T0 + 24, fg="Menü")
    r.add(frame(T0 + 24, BIG, "Menü", bright=0))
    c = SS.changed(b, T0 + 25, ring=r)
    check("black frames: the title is all that is known", c is not None and c.black and c.frac is None and not c.visual
          and c.title_changed, str(c))


def test_pace_counts() -> None:
    fresh_screen()
    fr = calm(T0, T0 + 9) + [frame(T0 + 10, BIG)] + [frame(T0 + 11, BIG), frame(T0 + 12, BIG)] + [frame(T0 + 13, CALM)] + calm(T0 + 14, T0 + 20)
    r = ring_of(fr)
    p = SS.pace(T0 + 21, ring=r)
    check("pace counts the clear changes in the window (BIG in, then BIG out)", p.n == 2 and p.window_sec == 30.0, str(p))
    check("pace says how long ago the last one was", p.last_sec_ago is not None and abs(p.last_sec_ago - 8.0) < 1e-6, str(p))
    still = SS.pace(T0 + 5, ring=ring_of(calm(T0, T0 + 5)))
    check("a still screen: zero changes, no last time", still.n == 0 and still.last_sec_ago is None, str(still))
    check("empty ring: zero", SS.pace(T0, ring=FrameRing()).n == 0)


def test_advance() -> None:
    fresh_screen()
    r = ring_of(calm(T0, T0 + 40) + [frame(T0 + 41, BIG), frame(T0 + 42, BIG)])
    b = SS.basis_at(T0 + 40, ring=r)
    c = SS.changed(b, T0 + 43, ring=r)
    nb = SS.advance(b, c)
    check("the basis moves to the frame she saw", nb.frame.ts == T0 + 42 and nb.ts == T0 + 42)
    check("after she has seen it, the same screen is no longer a change", SS.changed(nb, T0 + 44, ring=r) is None)


def main() -> int:
    import traceback

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    for fn in (test_basis_picks_frame_before_composed, test_basis_nearest_is_the_picture_she_saw, test_empty_ring_none, test_title_change_is_change, test_jolt_is_change,
               test_flash_needs_persistence, test_video_activity_not_change, test_miss_reports_a_move_under_the_baseline,
               test_few_pairs_uses_floor,
               test_black_frames_title_only, test_pace_counts, test_advance):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            check(f"{fn.__name__} crashed", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST(S) FAILED.")
        return 1
    print(f"\nALL {len(RESULTS)} CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
