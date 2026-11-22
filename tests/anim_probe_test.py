"""anim_probe metric math on synthetic samples (C5 H2). No browser, no server."""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import anim_probe as A  # noqa: E402

PASS = 0
FPS = 60.0
DT = 1.0 / FPS


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def qz(angle):
    """Quaternion [x, y, z, w] for a rotation about z."""
    return [0.0, 0.0, math.sin(angle / 2), math.cos(angle / 2)]


def base_frame(i, **kw):
    f = {"t": i * DT, "dt": DT if i else 0.0, "pose": "standing", "ppose": "standing",
         "fx": [150.0, 150.0], "fy": [0.1, 0.2], "q": {}, "wb": 1.0, "wu": 0.0, "ts": 1.0,
         "vcmd": 0.0, "sign": 0, "pitch": 0.0}
    f.update(kw)
    return f


def walk_frames(foot_speed, vcmd, sign, sec=4.0, step_s=0.5):
    """Walk in place: the stance foot (lower y) slides backward at foot_speed px/s."""
    frames, x = [], [150.0, 150.0]
    for i in range(int(sec * FPS)):
        t = i * DT
        st = int(t / step_s) % 2
        if i:
            x[st] -= sign * foot_speed * DT
            x[1 - st] += sign * foot_speed * DT      # swing foot moves forward
        fy = [0.1, 0.2] if st == 0 else [0.2, 0.1]
        frames.append(base_frame(i, fx=list(x), fy=fy, vcmd=vcmd, sign=sign))
    return frames


def test_slip_and_stride():
    # Foot slides at exactly the window speed: no skating.
    s = A.slip_stats(walk_frames(400.0, 400.0, 1))
    check(s["slip"] < 0.01, f"matched speed: slip {s}")
    check(abs(s["natural_px_s"] - 400.0) < 1.0, f"natural speed {s}")
    # Window twice as fast as the clip: half the commanded speed is skating.
    s = A.slip_stats(walk_frames(200.0, 400.0, -1))
    check(abs(s["slip"] - 0.5) < 0.01, f"half speed slip {s}")
    st = A.stride_stats(walk_frames(400.0, 400.0, 1, step_s=0.5))
    check(abs(st["cycle_s"] - 1.0) < 0.05 and abs(st["step_px"] - 200.0) < 5.0, f"stride {st}")
    # timeScale 2 doubles the foot speed; natural (timeScale 1) speed is half of it.
    fr = walk_frames(600.0, 600.0, 1)
    for f in fr:
        f["ts"] = 2.0
    check(abs(A.slip_stats(fr)["natural_px_s"] - 300.0) < 1.0, "natural speed normalised by timeScale")
    check(A.slip_stats([]) == {"frames": 0}, "empty")


def test_stop():
    fr = [base_frame(i) for i in range(120)]
    for i, f in enumerate(fr):
        if 60 <= i < 72:          # 2 px per frame from t=1 s; 11 deltas (22 px) after the stop
            f["fx"] = [150.0 + 2.0 * (i - 59), 150.0]
        elif i >= 72:
            f["fx"] = [150.0 + 24.0, 150.0]
    s = A.stop_stats(fr, 1.0)
    check(abs(s["stop_slide_px"] - 22.0) < 0.1, f"slide {s}")
    check(0.15 < s["stop_settle_s"] < 0.25, f"settle {s}")


def test_snaps():
    fr = [base_frame(i, q={"head": qz(0.0), "spine": qz(0.0)}) for i in range(60)]
    check(A.snap_stats(fr)["snaps"] == 0, "still pose: no snaps")
    # 0.3 rad in one 1/60 s frame = 18 rad/s on the head.
    for i in range(30, 60):
        fr[i]["q"]["head"] = qz(0.3)
    s = A.snap_stats(fr)
    check(s["snaps"] == 1 and s["by_bone"] == {"head": 1} and s["peak_rad_s"] > 17, f"one snap {s}")
    check(s["snaps_lo"] == 1, "lo counter")
    # Same jump while the physics pose says landing: excluded.
    fr[30]["ppose"] = "landing"
    check(A.snap_stats(fr)["snaps"] == 0, "landing excluded")
    # A smooth 3 rad/s turn is not a snap but counts in the peak.
    sm = [base_frame(i, q={"head": qz(3.0 * i * DT)}) for i in range(60)]
    s = A.snap_stats(sm)
    check(s["snaps"] == 0 and abs(s["peak_rad_s"] - 3.0) < 0.05, f"smooth {s}")
    check(abs(A.quat_angle(qz(0.2), qz(-0.2)) - 0.4) < 1e-6, "quat angle")


def test_weights_tpose_pitch_pen():
    fr = [base_frame(i) for i in range(10)]
    fr[3]["wb"] = 0.6
    fr[4]["wu"] = 0.5
    fr[5]["wu"] = 1.0
    w = A.weight_stats(fr)
    check(w["wgap"] == 1 and w["wgap_upper"] == 1 and w["wb_min"] == 0.6, f"weights {w}")
    t = {"ls": [0.2, 1.3, 0.0], "rs": [-0.2, 1.3, 0.0], "lh": [0.75, 1.28, 0.0], "rh": [-0.75, 1.3, 0.05]}
    check(A.is_tpose(t), "arms out at shoulder height")
    t2 = dict(t, rh=[-0.25, 0.8, 0.0])
    check(not A.is_tpose(t2), "one arm down")
    check(not A.is_tpose({}), "no data")
    fr[2]["p"] = t
    check(A.tpose_frames(fr) == 1, "tpose frame count")
    fr[7]["pitch"] = 23.5
    check(A.pitch_max(fr) == 23.5, "pitch max")
    for i, f in enumerate(fr):
        f["pc"] = -0.01 if i < 2 else 0.02
    p = A.pen_stats(fr)
    check(p["pen"] == 0.2 and p["pen_frames"] == 2 and p["clear_min_mm"] == -10.0, f"pen {p}")
    check(A.pen_stats([base_frame(0)]) == {"pen": None}, "no skirt data")


def test_breath():
    fr = []
    for i in range(int(30 * FPS)):
        t = i * DT
        fr.append(base_frame(i, sh=150.0 + 2.0 * math.sin(2 * math.pi * 0.27 * t) + 0.01 * t,
                             cp=0.5 * math.sin(2 * math.pi * 0.27 * t)))
    b = A.breath_stats(fr)
    check(abs(b["breath_hz"] - 0.27) < 0.015, f"breath freq {b}")
    check(abs(b["breath_amp_mm"] - 2.0) < 0.2, f"breath amplitude {b}")
    check(abs(b["chest_amp_deg"] - 0.5) < 0.06, f"chest amplitude {b}")
    check(A.breath_stats(fr[:3]) == {}, "too short")


def test_gaze_follow_hold():
    fr = [base_frame(i, ge=40.0 if i < 60 else 5.0, hf=[0.0, 0.0, 1.0]) for i in range(120)]
    g = A.gaze_stats(fr, [("a", 0.0, 59 * DT), ("b", 60 * DT, 119 * DT)])
    check(g["gaze_err_deg"] == {"a": 40.0, "b": 5.0} and g["gaze_err_max"] == 40.0, f"gaze {g}")
    left = [base_frame(i, hf=[-0.5, 0.0, 0.866]) for i in range(60)]
    right = [base_frame(60 + i, hf=[0.5, 0.0, 0.866]) for i in range(60)]
    s = A.follow_stats(left + right, (0.0, 59 * DT), (60 * DT, 119 * DT))
    check(s["follow_resumes"] and abs(s["follow_yaw_left"] + 30.0) < 0.5, f"follow {s}")
    still = [base_frame(i, hf=[0.0, 0.0, 1.0]) for i in range(120)]
    check(not A.follow_stats(still, (0.0, 59 * DT), (60 * DT, 119 * DT))["follow_resumes"], "no follow")
    hold = []
    for i in range(120):
        t = i * DT
        dx = 0.1 * math.sin(2 * math.pi * 1.0 * t) if t < 1.0 else 0.0
        hold.append(base_frame(i, p={"hips": [0.0, 1.0, 0.0], "head": [dx, 1.5, 0.0], "lh": [0.2 + dx, 1.0, 0.0]}))
    h = A.hold_stats(hold, 0.5)
    check(abs(h["head_dx_peak_m"] - 0.1) < 0.005 and abs(h["hand_dx_peak_m"] - 0.3) < 0.005, f"hold {h}")
    check(0.4 < h["settle_s"] < 0.55, f"settle {h}")


def test_compare_and_summary():
    cases = {
        "walk_300": {"slip": 0.24, "stride": {"natural_px_s": 365.0}},
        "walk_437": {"slip": 0.16, "stride": {"natural_px_s": 366.0, "cycle_s": 0.97}},
        "talk": {"snaps": 2, "wgap": 0, "pitch": 14.0},
        "idle": {"snaps": 0, "breath_hz": 0.24, "pitch": 20.0, "wgap": 1},
        "gaze": {"gaze_err_max": 60.0, "follow_resumes": True},
    }
    s = A.summarize(cases)
    check(s["slip"] == {"walk_300": 0.24, "walk_437": 0.16}, f"slip summary {s}")
    check(s["stride"]["cycle_s"] == 0.97 and s["pitch"] == 20.0 and s["wgap"] == 1, f"summary {s}")
    check(s["talk_snaps"] == 2 and s["breath_hz"] == 0.24 and s["follow_resumes"] is True, "summary fields")
    a = {"summary": {"slip": {"walk_300": 0.24}, "talk_snaps": 2, "breath_hz": 0.24, "pitch": 20.0}}
    b = {"summary": {"slip": {"walk_300": 0.25}, "talk_snaps": 3, "breath_hz": 0.25, "pitch": 20.5}}
    r = A.compare(a, b)
    check(r["ok"], f"small noise passes (floors): {r}")
    c = {"summary": {"slip": {"walk_300": 0.40}, "talk_snaps": 2, "breath_hz": 0.24, "pitch": 20.0}}
    r = A.compare(a, c)
    worst = max(r["rows"], key=lambda row: row["rel"])
    check(not r["ok"] and worst["metric"] == "slip.walk_300", f"slip change fails: {r}")
    check(A._kind("peak_rad_s") == "rad_s" and A._kind("breath_amp_mm") == "mm" and A._kind("foot_px_s") == "px_s",
          "metric kinds")


def main():
    for fn in (test_slip_and_stride, test_stop, test_snaps, test_weights_tpose_pitch_pen, test_breath,
               test_gaze_follow_hold, test_compare_and_summary):
        fn()
    print(f"ANIM PROBE TEST PASSED ({PASS} checks)")


if __name__ == "__main__":
    main()
