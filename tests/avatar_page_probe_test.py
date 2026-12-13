"""avatar_page_probe_test: the offscreen avatar-page harness (`tools/avatar_page_probe.py`) and what it guards.

Part A (always, no browser): the pure helpers (quaternion angle, frame-aligned deviation), that the A3-reverted overlay
still finds its hunks, and that the static server stays inside `frontend/`.
Part B (needs Playwright + Chromium + the model; SKIPS cleanly without them, ~1 minute): the REAL avatar page with a
fake WebSocket on a virtual clock, one paired run (control page vs a page that plays the moves, same frames):
a `base: sit` move keeps her seated and returns to the seated hold, an `additive` upper move keeps the pose under it
(non-driven bones unchanged, the delta equals the clip's own, nothing left behind), a posture-bound loop ends when the
posture changes, no console error. The full report (regression against the A3-reverted tree, stand-authored move over
a seat, loops / stop / walk, speech + gaze + springs) is `python tools/avatar_page_probe.py --out-dir <dir>`.
"""
from __future__ import annotations

import http.client
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import avatar_page_probe as P  # noqa: E402

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        FAILS.append(msg)


def part_a() -> None:
    print("A. pure helpers")
    check(abs(P.deg([0, 0, 0, 1], [0, 0, 0, 1])) < 1e-9, "identical quaternions: 0 deg")
    h = math.sin(math.radians(15))
    check(abs(P.deg([0, 0, 0, 1], [h, 0, 0, math.cos(math.radians(15))]) - 30.0) < 1e-6, "a 30 deg rotation reads 30 deg")
    check(abs(P.deg([0, 0, 0, 1], [0, 0, 0, -1])) < 1e-9, "q and -q are the same rotation")
    check(P.deg([0.00001, 0, 0, 0.99997], [0.00001, 0, 0, 0.99997]) < 1e-6, "rounded (non-unit) identical quaternions read 0, not an acos artefact")
    mk = lambda x: {"q": {"a": [0, 0, 0, 1], "b": [x, 0, 0, math.sqrt(1 - x * x)]}, "p": {"hips": [0, 1.0 + x, 0]}}  # noqa: E731
    d = P.bone_dev([mk(0), mk(0)], [mk(0), mk(0.1)])
    check(d["worst_bone"] == "b" and d["max_deg"] > 11 and abs(d["hips_y_mm"] - 100) < 1e-6, f"bone_dev finds the worst bone and the hips drop: {d['max_deg']:.2f} deg {d['hips_y_mm']} mm")
    over = P.a3_reverted_overrides()
    cur = {k: (P.FRONTEND / k).read_text(encoding="utf-8") for k in over}
    check(set(over) == set(cur) and all("endOwnBaseMove(pose)" in cur["js/avatar.js"] for _ in [0]) and
          "endOwnBaseMove(pose)" not in over["js/avatar.js"].decode().replace("function endOwnBaseMove(pose)", "")
          and "AdditiveAnimationBlendMode" in cur["js/vrm/ownClips.js"] and "AdditiveAnimationBlendMode" not in over["js/vrm/ownClips.js"].decode()
          and "clip.blendMode" in cur["js/vrm/clipUtils.js"] and "clip.blendMode" not in over["js/vrm/clipUtils.js"].decode(),
          "the A3-reverted overlay still finds ANIM-A3's hunks (update a3_reverted_overrides if they moved)")
    srv = P.make_server(P.FRONTEND, P.default_model(P.ROOT), {"js/x_probe_override.js": b"1"})
    import threading
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        def get(path):
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
            c.request("GET", path)
            r = c.getresponse()
            body = r.read()
            c.close()
            return r.status, body
        check(get("/static/js/x_probe_override.js") == (200, b"1"), "an override is served in place of the file")
        check(get("/static/js/avatar.js")[0] == 200, "a frontend file is served")
        check(get("/static/../server.py")[0] == 404 and get("/static/..%5Cserver.py")[0] == 404, "a path leaving frontend/ is a 404")
    finally:
        srv.shutdown()
        srv.server_close()


def browser_ready() -> str:
    """'' when the browser part can run, else the reason to skip."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "playwright is not installed"
    if not P.default_model(P.ROOT).is_file():
        return "the model file is missing (model/lucy.vrm)"
    try:
        with sync_playwright() as p:
            p.chromium.launch(headless=True).close()
    except Exception as e:  # noqa: BLE001
        return f"Chromium cannot start ({type(e).__name__})"
    return ""


def part_b() -> None:
    print("B. the real page, paired run (control page vs the page that plays the moves)")
    from playwright.sync_api import sync_playwright
    seat = P.compile_fixture("a3_seated_wave")
    add = P.compile_fixture("a3_upper_nod_shrug_add")
    loop = P.compile_fixture("a3_seated_wave", id="own_a3_seated_wave_loop", loop="until_stopped")
    wdur, adur = round(seat["duration_s"] * 30), round(add["duration_s"] * 30)
    steps = [{"posture": "sitting", "settle": 45}, {"run": 20},
             {"mark": "w0"}, {"act": seat["id"], "params": P.own_params(seat)}, {"run": wdur + 12}, {"mark": "w_end"}, {"run": 25}, {"mark": "w_tail"}, {"run": 10},
             {"mark": "a0"}, {"act": add["id"], "params": P.own_params(add)}, {"run": adur + 10}, {"mark": "a_end"}, {"run": 20}, {"mark": "a_tail"}, {"run": 10},
             {"mark": "l0"}, {"act": loop["id"], "params": P.own_params(loop)}, {"run": 40},
             {"mark": "change"}, {"posture": "standing", "settle": 30}, {"mark": "l_end"}, {"run": 20}, {"mark": "l_tail"}, {"run": 10},
             {"mark": "s0"}, {"act": add["id"], "params": P.own_params(add)}, {"run": adur + 10}, {"mark": "s_end"}, {"run": 20}, {"mark": "s_tail"}, {"run": 10}]
    t0 = time.time()
    with sync_playwright() as play:
        ctrl, test, errs = P._pair(play, P.served_of(seat, add, loop), steps, size=(160, 240))
    print(f"  (paired run: {time.time() - t0:.0f} s, {len(test['rows'])} frames)")
    rc, rt, mk = ctrl["rows"], test["rows"], test["marks"]
    check(len(rc) == len(rt) and all(abs(a["vt"] - b["vt"]) < 1e-6 for a, b in zip(rc, rt)), "both pages ran the same virtual instants (deterministic clock)")
    pre = P.bone_dev(rc, rt, lo=0, hi=mk["w0"])
    check(pre["max_deg"] < 0.05 and pre["hips_y_mm"] < 0.1, f"before the first move the two pages are identical: {pre['max_deg']} deg")

    # base: sit
    legs = [b for b in P.LEGS if b in rc[0]["q"]]
    d_legs = P.bone_dev(rc, rt, bones=legs, lo=mk["w0"], hi=mk["w_end"])
    d_all = P.bone_dev(rc, rt, lo=mk["w0"], hi=mk["w_end"])
    check(d_legs["max_deg"] <= P.BODY_TOL_DEG and d_all["hips_y_mm"] <= P.HIPS_TOL_MM, f"seated wave: legs {d_legs['max_deg']} deg and hips {d_all['hips_y_mm']} mm stay on the seat")
    hand = max(math.dist(rt[i]["p"]["rightHand"], rc[i]["p"]["rightHand"]) for i in range(mk["w0"], mk["w_end"]))
    check(hand >= 0.15, f"the wave plays: the right hand travels {hand:.2f} m from the seated hold")
    tail = P.bone_dev(rc, rt, lo=mk["w_tail"], hi=mk["w_tail"] + 10)
    w = P._weights(rt, mk["w_tail"] + 9)
    check(tail["max_deg"] <= P.HOLD_TOL_DEG and tail["hips_y_mm"] <= P.HIPS_TOL_MM, f"0.8 s after the wave she is back in the seated hold ({tail['max_deg']} deg)")
    check(w["wu"] == 0 and w["nu"] == 0 and not w["up"] and w["wb"] == 1, f"no stuck weight after the seated wave: {w}")
    check(all(r["pose"] == "sitting" for r in rt[mk["w0"]:mk["a0"]]), "the page stayed in the sitting posture")

    # additive, over the sit and over the standing idle
    driven = [b for b in add["bones"] if b not in P.ANIM_OWNED]   # animationManager rewrites the neck every frame (reported by the CLI)
    for tag, a0, a_end, a_tail in (("sit", "a0", "a_end", "a_tail"), ("stand", "s0", "s_end", "s_tail")):
        s, e, t = mk[a0], mk[a_end], mk[a_tail]
        others = [b for b in rc[0]["q"] if b not in add["bones"] and b not in P.EYES and b not in P.ARM_CLEAR]   # arms: BodyLayer skirt clearance
        o = P.bone_dev(rc, rt, bones=others, lo=s, hi=e)
        dv = P.bone_dev(rc, rt, bones=driven, lo=s, hi=e)
        tl = P.bone_dev(rc, rt, lo=t, hi=t + 10)
        err = max(abs(P._clip_delta_deg(add, b, i - s + 1) - P.deg(rt[i]["q"][b], rc[i]["q"][b]))
                  for i in range(s + 12, s + adur - 12) for b in driven)
        w = P._weights(rt, t + 9)
        check(o["max_deg"] <= P.BODY_TOL_DEG, f"additive over {tag}: the pose under it is kept (non-driven bones max {o['max_deg']} deg)")
        check(dv["max_deg"] >= 4.0 and err <= 1.0, f"additive over {tag}: the move shows ({dv['max_deg']:.1f} deg) and equals the clip's own delta (err {err:.2f} deg)")
        check(tl["max_deg"] <= P.HOLD_TOL_DEG and tl["hips_y_mm"] <= P.HIPS_TOL_MM, f"additive over {tag}: no pose left behind after it ({tl['max_deg']} deg)")
        check(w["wu"] == 0 and w["nu"] == 0 and not w["up"] and w["wb"] == 1, f"additive over {tag}: mixer weights back to normal: {w}")

    # a posture-bound loop ends when the posture changes
    gone = [i - mk["change"] for i in range(mk["change"], mk["l_end"]) if not rt[i]["up"]]
    d_loop = P.bone_dev(rc, rt, bones=["rightUpperArm", "rightLowerArm", "rightHand", "head", "neck"], lo=mk["l_tail"], hi=mk["l_tail"] + 10)
    dn = [m for m in test["dones"] if m["id"] == loop["id"]]
    check(bool(gone) and gone[0] <= 15, f"seated loop: stopped {gone[0] if gone else None} frames after she stood up")
    check(d_loop["max_deg"] <= P.HOLD_TOL_DEG, f"seated loop: no arm left in the seated wave after she stood up ({d_loop['max_deg']} deg)")
    check(len(dn) == 1 and dn[0]["aborted"], f"seated loop: reported honestly as interrupted: {[(m['ok'], m['aborted'], m['reason']) for m in dn]}")
    done_ok = [m for m in test["dones"] if m["id"] in (seat["id"], add["id"])]
    check(len(done_ok) == 3 and all(m["ok"] for m in done_ok), f"the three finished moves each report one ok:true: {[(m['id'][-12:], m['ok']) for m in done_ok]}")
    check(not errs, f"no console error / warning / page error: {errs[:3]}")


def main() -> int:
    part_a()
    why = browser_ready()
    if why:
        print(f"B. SKIP: {why}")
    else:
        part_b()
    if FAILS:
        print(f"\nFAIL: {len(FAILS)}")
        for f in FAILS:
            print("  -", f)
        return 1
    print("\nOK" + (f" (browser part skipped: {why})" if why else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
