"""The motion-script compiler (animation creation, slice S7): `core/mind/move_script.py` (lucymove/1 -> lucyclip/1), the
skeleton / FK / collision module `core/mind/move_body.py`, the union limits and the self-collision guard of
`core/mind/move_clip.py`. Pure Python: no body, no browser, no model, no network. Nothing is written outside a
throw-away JARVIS_DATA_ROOT.

    python tests/move_script_test.py                  # run
    python tests/move_script_test.py --regen-fixtures # rewrite tests/fixtures/moves/script_*.clip.json / .compiled.json"""
import copy
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_script_"))
os.environ["JARVIS_DATA_ROOT"] = str(TMP / "root")          # BEFORE any project import
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ.pop("JARVIS_LUCY_MOVES_DIR", None)

from core.mind import move_body, move_clip as mc, move_script as ms  # noqa: E402
from core.mind.move_math import qangle, qconj, qmul, rotate, vdot, vlen, vnorm, vsub  # noqa: E402

PASS = 0
FIX = ROOT / "tests" / "fixtures" / "moves"
FIXTURES = ("script_wave", "script_cheer", "script_think")
MEANING = {"does": "Deneme hareketi.", "short": "dener", "you_did": "denedim", "feelings": ["nesesiz"],
           "fit": {"happy": 0.5}, "kind": "jest"}
BD = move_body.body()
SV = ms._Solver("upper")


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def script(steps, **kw):
    s = {"id": "own_test_s", "title": "Deneme", "meaning": copy.deepcopy(MEANING), "steps": steps}
    s.update(kw)
    return s


def compiled_frames(clip):
    """-> (compiled, n frames, fps); `pose(k)` and `dy(k)` read one frame."""
    comp = mc.compile(clip)
    fps = comp["fps"]
    n = int(round(comp["duration_s"] * fps)) + 1
    return comp, n, fps


def frame_pose(comp, k):
    return {b: tuple(f[4 * k:4 * k + 4]) for b, f in comp["bones"].items()}


def frame_dy(comp, k):
    return (comp["hips_y"][k] - BD.skel["hips_rest_pack"]) / BD.pack_scale if comp.get("hips_y") else 0.0


def hand_track(clip, side="right", step=1):
    comp, n, fps = compiled_frames(clip)
    out = []
    for k in range(0, n, step):
        fr = BD.frames(frame_pose(comp, k), frame_dy(comp, k))
        out.append((k / fps, fr.hand_point(side), fr))
    return out


def reach_err(place, side):
    """Distance between the wanted hand-centre point of a place and where FK puts the hand after the solver."""
    key = "hand_r" if side == "right" else "hand_l"
    st = ms._new_state()
    touched: set = set()
    ms._apply(st, {key: {"at": place}}, touched)
    sv = ms._Solver("upper")
    pose, dy = sv.solve(st, touched, "t")
    tgt, _palm = sv._place(BD.frames({}, 0.0), side, {"at": place})
    return vlen(vsub(tgt, BD.frames(pose, dy).hand_point(side))), sv.notes, pose


def ik_reaches_places():
    tight = 0
    for side in ("right", "left"):
        for place in ms.PLACE_NAMES:
            if place == "rest":
                continue
            err, notes, pose = reach_err(place, side)
            near_body = place in ("chest", "heart", "throat", "chin", "mouth", "nose", "behind_back")
            check(err <= (0.08 if near_body else 0.025), f"{side} hand reaches '{place}': error {err * 100:.1f} cm")
            if err > 0.025:
                check(any("hedef" in n or "ulaş" in n for n in notes), f"{side} '{place}' pulled {err * 100:.1f} cm: a note says so")
            else:
                tight += 1
            bad = [b for b, q in pose.items() if not mc.bone_in_limits(b, q, 1.5)]
            check(not bad or place == "behind_back", f"{side} '{place}' pose is inside the union limits (outside: {bad})")
    check(tight >= 40, f"most of the 50 arm-place pairs land within 2.5 cm ({tight})")
    st = ms._new_state()
    touched: set = set()
    ms._apply(st, {"hand_r": {"at": "rest"}}, touched)
    pose, _dy = ms._Solver("upper").solve(st, touched, "t")
    check(all(qangle(q, SV.rest[b]) < 1e-6 for b, q in pose.items()), "place 'rest' is the idle arm")


def elbow_and_palm_hints():
    def solve(spec, side="right"):
        st = ms._new_state()
        touched: set = set()
        ms._apply(st, {"hand_r" if side == "right" else "hand_l": spec}, touched)
        sv = ms._Solver("upper")
        pose, dy = sv.solve(st, touched, "t")
        return BD.frames(pose, dy), sv.notes
    fo, _ = solve({"at": "front", "elbow": "out"})
    fi, _ = solve({"at": "front", "elbow": "in"})
    fd, _ = solve({"at": "front", "elbow": "down"})
    fu, _ = solve({"at": "front", "elbow": "up"})
    ex = lambda fr: fr.pos("rightLowerArm")  # noqa: E731
    check(ex(fo)[0] < ex(fi)[0] - 0.04, "elbow 'out' sits further to her right (-x) than elbow 'in'")
    check(ex(fd)[1] < ex(fu)[1] - 0.04, "elbow 'down' sits lower than elbow 'up'")
    l_out, _ = solve({"at": "front", "elbow": "out"}, "left")
    l_in, _ = solve({"at": "front", "elbow": "in"}, "left")
    check(l_out.pos("leftLowerArm")[0] > l_in.pos("leftLowerArm")[0] + 0.04, "left arm: elbow 'out' is to her left (+x)")
    for place, word, want in (("front", "down", (0, -1, 0)), ("front", "up", (0, 1, 0)), ("above_head", "forward", (0, 0, 1)),
                              ("heart", "back", (0, 0, -1)), ("front", "in", (1, 0, 0)), ("side", "forward", (0, 0, 1))):
        fr, _ = solve({"at": place, "palm": word})
        hand = BD.hands["right"]["palm_normal"]
        got = rotate(fr.rot("rightHand"), hand)
        check(vdot(vnorm(got), want) > 0.6, f"palm '{word}' at '{place}' is honoured approximately (dot {vdot(vnorm(got), want):.2f})")
    far, notes = solve({"point": [0.0, 0.0, 3.0], "frame": "chest"})
    reach = vlen(vsub(far.hand_point("right"), far.pos("rightUpperArm")))
    check(reach <= BD.arm_len("right") * 1.25, f"an unreachable target is pulled to the reachable sphere ({reach:.2f} m)")
    check(any("erişimin dışındaydı" in n and "istenen" in n and "olan" in n for n in notes),
          f"the pull is reported in Turkish with the wanted and the achieved distance: {notes}")


def wave_overhead_cheer():
    wave = script([
        {"beats": 1, "hand_r": {"at": "above_head", "offset": [0.1, -0.1, 0.1], "elbow": "out", "palm": "forward"}, "fingers_r": "open"},
        {"repeat": 4, "decay": 0.9, "steps": [{"beats": 0.5, "hand_r": {"offset": [0.35, -0.1, 0.1]}},
                                               {"beats": 0.5, "hand_r": {"offset": [-0.1, -0.1, 0.1]}}]}])
    r = ms.compile_script(wave)
    check(r["ok"] and not r["errors"], f"wave compiles: {r['errors']}")
    check(not r["metrics"]["kirpilan"] and not any("kırp" in n for n in r["notes"]), f"wave is not clamped: {r['notes']}")
    tr = hand_track(r["clip"])
    xs = [p[0] for _t, p, _f in tr if 0.8 < _t < 3.0]
    flips = sum(1 for a, b, c in zip(xs, xs[1:], xs[2:]) if (b - a) * (c - b) < 0)
    check(max(xs) - min(xs) > 0.10 and flips >= 4, f"the hand really oscillates (range {max(xs) - min(xs):.2f} m, {flips} reversals)")
    check(max(p[1] for _t, p, _f in tr) > 1.5, "the waving hand is held up high")
    check(mc.validate(r["clip"], "lucy")["ok"], "wave passes the validator")
    cheer = script([{"beats": 0.8, "ease": "snap", "hand_r": "above_head", "hand_l": "above_head", "fingers_r": "fist",
                     "fingers_l": "fist", "lean": -0.3, "head": "up"}, {"hold": 1, "beats": 0.5, "lean": 0.1}])
    r = ms.compile_script(cheer)
    check(r["ok"], f"overhead cheer with both arms compiles: {r['errors']}")
    check(not r["metrics"]["kirpilan"], f"both arms overhead need no clamp (union limits): {r['metrics']['kirpilan']}")
    tr_r, tr_l = hand_track(r["clip"], "right", 3), hand_track(r["clip"], "left", 3)
    check(max(p[1] for _t, p, _f in tr_r) > 1.55 and max(p[1] for _t, p, _f in tr_l) > 1.55, "both hands go above the head")
    check(mc.validate(r["clip"], "lucy")["ok"], "cheer passes the validator")


def self_collision():
    hug = script([{"beats": 1, "hand_r": {"at": "chest", "offset": [0.0, 0.0, -0.2]}}])
    r = ms.compile_script(hug)
    check(r["ok"], f"a target inside the chest still gives a playable move: {r['errors']}")
    check(any("içindeydi" in n or "içinden" in n for n in r["notes"]), f"the push-out is reported: {r['notes']}")
    worst = 0.0
    comp, n, _fps = compiled_frames(r["clip"])
    for k in range(n):
        fr = BD.frames(frame_pose(comp, k), frame_dy(comp, k))
        for h in BD.collisions(fr, ("right",)):
            worst = max(worst, h["depth"])
    check(worst <= move_body.ARM_POINTS_R + 0.005, f"the compiled arm stays out of the torso ({worst * 100:.1f} cm)")
    # a raw bones step that swings the forearm through the body: the way through is reported in Turkish (between keys the
    # validator only says so), and the pose she ends on (a key) is never inside the body
    raw = script([{"beats": 1, "bones": {"rightUpperArm": {"euler_deg": [60, 60, 60]}, "rightLowerArm": {"euler_deg": [0, 140, 0]}}}],
                 end="hold")
    r = ms.compile_script(raw)
    check(r["ok"], f"raw bone deltas compile: {r['errors']}")
    check(any("içine" in n and "giriyor" in n for n in r["notes"]), f"the way through the body is reported: {r['notes']}")
    comp, n, _fps = compiled_frames(r["clip"])
    end_hits = BD.collisions(BD.frames(frame_pose(comp, n - 1), frame_dy(comp, n - 1)), ("right",))
    check(not end_hits, "the pose she ends on is outside the body")
    # a pose that IS a key and sits inside the torso is scaled back toward the idle pose by the validator (own clips)
    deep = script([{"beats": 1, "bones": {"rightUpperArm": {"euler_deg": [-60, -90, 45]}, "rightLowerArm": {"euler_deg": [0, 100, 0]}}}],
                  end="hold")
    r = ms.compile_script(deep)
    check(r["ok"] and any("küçültüldü" in n for n in r["notes"]), f"a key inside the torso is scaled back with a note: {r['notes']}")
    comp, n, _fps = compiled_frames(r["clip"])
    check(not [h for h in BD.collisions(BD.frames(frame_pose(comp, n - 1), frame_dy(comp, n - 1)), ("right",)) if h["depth"] > 0.03],
          "and the repaired end pose is out of the torso")


def timing_and_repair():
    fast = script([{"beats": 0.05, "hand_r": "above_head"}])
    r = ms.compile_script(fast)
    check(r["ok"], f"an impossibly fast step still compiles: {r['errors']}")
    check(any("uzatıldı" in n for n in r["notes"]) and r["metrics"]["uzatilan"], f"the stretch is reported: {r['notes']}")
    check(r["clip"]["duration_s"] > 0.5, "the stretched step takes real time")
    comp, n, fps = compiled_frames(r["clip"])
    arm = [frame_pose(comp, k)["rightUpperArm"] for k in range(n)]
    peak = max(qangle(a, b) * fps for a, b in zip(arm, arm[1:]))
    cap = mc.limits()["bones"]["rightUpperArm"]["speed_rad_s"]
    check(peak <= cap * 1.05, f"the stretched stroke stays under the speed limit ({peak:.1f} <= {cap})")
    # beats and tempo are seconds: at 120 bpm two beats arrive after 1.0 s
    r = ms.compile_script(script([{"beats": 2, "hold": 1, "head": {"nod": 0.5}}], tempo=120, end="hold"))
    check(r["ok"], f"tempo script compiles: {r['errors']}")
    keys = r["clip"]["tracks"]["bones"]["head"]
    arrive = min(k["t"] for k in keys if k["t"] > 0.2)
    check(abs(arrive - 1.0) < 0.06 or abs(keys[-1]["t"] - r["clip"]["duration_s"]) < 1.0, f"two beats at 120 bpm = 1.0 s (key at {arrive})")
    check(any(abs(k["t"] - 1.0) < 0.02 for k in keys), "the arrival key sits at beat 2 / 120 bpm = 1.0 s")
    check(any(abs(k["t"] - 1.5) < 0.02 for k in keys), "the hold of one beat ends at 1.5 s")
    r2 = ms.compile_script(script([{"beats": 2, "head": {"nod": 0.5}}], tempo=60, end="hold"))
    check(any(abs(k["t"] - 2.0) < 0.02 for k in r2["clip"]["tracks"]["bones"]["head"]), "tempo 60: two beats = 2.0 s")
    # duration_s override
    r3 = ms.compile_script(script([{"beats": 1, "head": {"nod": 0.5}}], duration_s=4.0))
    check(r3["ok"] and abs(r3["clip"]["duration_s"] - 4.0) < 0.3, f"duration_s scales the move ({r3['clip']['duration_s']})")


def anticipation_overshoot():
    move = [{"beats": 1, "ease": "{E}", "hand_r": "front"}]

    def run(ease):
        s = copy.deepcopy(move)
        s[0]["ease"] = ease
        return ms.compile_script(script(s, end="hold"))
    snap, lin, soft = run("snap"), run("linear"), run("soft")
    check(snap["ok"] and lin["ok"] and soft["ok"], "snap / linear / soft versions compile")
    ks = {n: r["clip"]["tracks"]["bones"]["rightUpperArm"] for n, r in (("snap", snap), ("lin", lin), ("soft", soft))}
    check(len(ks["snap"]) >= len(ks["lin"]) + 1, f"snap adds anticipation / overshoot keys ({len(ks['snap'])} vs {len(ks['lin'])})")
    check(len(ks["lin"]) <= 3, f"linear gets no extra keys ({len(ks['lin'])})")
    def arm_frames(res):
        c, n, _f = compiled_frames(res["clip"])
        return [frame_pose(c, k)["rightUpperArm"] for k in range(n)]
    def along(frames):
        """Progress of every frame along the start -> end rotation (negative = counter-motion, > 1 = overshoot)."""
        q0 = frames[0]
        want = ms._log(qmul(frames[-1], qconj(q0)))
        return [vdot(ms._log(qmul(q, qconj(q0))), want) / max(vdot(want, want), 1e-9) for q in frames]
    ps, pl = along(arm_frames(snap)), along(arm_frames(lin))
    check(min(ps[:12]) < -0.01, f"snap: a small counter-motion comes before the stroke ({min(ps[:12]):.3f})")
    check(max(ps) > 1.01, f"snap: the stroke overshoots the target ({max(ps):.3f}) and settles ({ps[-1]:.3f})")
    check(abs(ps[-1] - 1.0) < 0.02, "snap settles on the target")
    check(min(pl) > -0.005 and max(pl) < 1.005, f"linear: no anticipation, no overshoot ({min(pl):.3f} .. {max(pl):.3f})")
    check(max(ps) - 1.0 < 0.2 and min(ps) > -0.2, "anticipation and overshoot stay small")


def return_and_tail():
    r = ms.compile_script(script([{"beats": 1, "hand_r": "chin", "head": {"tilt": 0.5}}, {"beats": 1, "hold": 1, "lean": 0.4}]))
    check(r["ok"], f"compiles: {r['errors']}")
    comp, n, fps = compiled_frames(r["clip"])
    rest = SV.rest
    for b in ("rightUpperArm", "rightLowerArm", "head", "spine"):
        if b in comp["bones"]:
            check(qangle(frame_pose(comp, n - 1)[b], rest[b]) < math.radians(1.0), f"{b} is back at rest at the end")
    tail = int(0.3 * fps)
    for b in comp["bones"]:
        sp = max(qangle(frame_pose(comp, k)[b], frame_pose(comp, k + 1)[b]) * fps for k in range(n - tail - 1, n - 1))
        check(sp < 0.15, f"{b}: the last 0.3 s are calm ({sp:.2f} rad/s)")
    head = int(0.25 * fps)
    for b in comp["bones"]:
        sp = max(qangle(frame_pose(comp, k)[b], frame_pose(comp, k + 1)[b]) * fps for k in range(0, head))
        cap = mc.limits()["bones"][b]["speed_rad_s"]
        check(sp <= cap * 0.7, f"{b}: no fast stroke in the first 0.25 s ({sp:.1f} rad/s)")
    h = ms.compile_script(script([{"beats": 1, "hand_r": "chin"}], end="hold"))
    comp, n, _fps = compiled_frames(h["clip"])
    check(qangle(frame_pose(comp, n - 1)["rightUpperArm"], rest["rightUpperArm"]) > math.radians(20), "end: hold keeps the final pose")
    hands_h = hand_track(h["clip"], "right", 5)
    check(vlen(vsub(hands_h[-1][1], hands_h[-2][1])) < 0.01, "end: hold ends calm too")


def layers_and_feet():
    up = ms.compile_script(script([{"beats": 1, "hand_r": "front", "head": {"nod": 0.3}}]))
    names = set(up["clip"]["tracks"]["bones"])
    check(up["ok"] and not any(mc.limits()["bones"][b].get("lower_body") for b in names), "upper layer emits no lower-body bones")
    check("hips_y" not in up["clip"]["tracks"], "upper layer has no hips_y")
    bad = ms.compile_script(script([{"beats": 1, "bend_knees": 0.5}]))
    check(not bad["ok"] and any("full" in e for e in bad["errors"]), "bend_knees in the upper layer is a readable error")
    full = ms.compile_script(script([{"beats": 1, "bend_knees": 0.8, "weight": 0.4, "hand_r": "front"},
                                     {"beats": 1, "bend_knees": 0.2}], layer="full"))
    check(full["ok"], f"full layer compiles: {full['errors']} {full['notes']}")
    check("hips_y" in full["clip"]["tracks"] and "rightLowerLeg" in full["clip"]["tracks"]["bones"], "full layer has hips_y and leg tracks")
    comp, n, fps = compiled_frames(full["clip"])
    feet0 = {s: BD.frames(frame_pose(comp, 0), frame_dy(comp, 0)).pos(f"{s}Foot") for s in ("right", "left")}
    drift, knee = 0.0, 0.0
    k0 = {s: frame_pose(comp, 0)[f"{s}LowerLeg"] for s in ("right", "left")}
    for k in range(n):
        fr = BD.frames(frame_pose(comp, k), frame_dy(comp, k))
        for s in ("right", "left"):
            drift = max(drift, vlen(vsub(fr.pos(f"{s}Foot"), feet0[s])))
            knee = max(knee, qangle(k0[s], frame_pose(comp, k)[f"{s}LowerLeg"]))
    check(drift < 0.02, f"feet stay planted while the knees bend ({drift * 100:.1f} cm drift)")
    check(math.degrees(knee) > 8.0, f"the knees really bend ({math.degrees(knee):.0f} deg)")
    check(min(h for h in comp["hips_y"]) < comp["hips_y"][0] - 0.03, "the hips drop")
    check(mc.validate(full["clip"], "lucy")["ok"], "full move passes the validator")


def bad_scripts():
    def err(s, word):
        r = ms.compile_script(s)
        check(not r["ok"] and r["errors"], f"rejected: {word}")
        check(any(word in e for e in r["errors"]), f"error mentions '{word}': {r['errors']}")
        check(all(isinstance(e, str) and any(c in e for c in "ıİğüşöçŞĞÜÖÇ") or " " in e for e in r["errors"]), "errors are sentences")
        return r
    err(script([{"beats": 1, "hand_r": "nowhere"}]), "nowhere")
    err(script([{"beats": 1, "banana": 1}]), "banana")
    err(script([{"beats": -1, "hand_r": "chin"}]), "beats")
    err(script([{"beats": 1, "hand_r": "chin", "ease": "wobbly"}]), "ease")
    err(script([{"beats": 1, "hand_r": {"at": "chin", "elbow": "sideways"}}]), "elbow")
    err(script([{"beats": 1, "hand_r": {"at": "chin", "palm": "sideways"}}]), "palm")
    err(script([{"beats": 1, "head": "upside_down"}]), "head")
    err(script([{"beats": 1, "fingers_r": "claw"}]), "fingers_r")
    err(script([{"repeat": 99, "steps": [{"beats": 1, "head": "up"}]}]), "repeat")
    err(script([{"beats": 1, "bones": {"rightWing": {"euler_deg": [0, 0, 0]}}}]), "rightWing")
    err(script([{"beats": 1, "bones": {"leftFoot": {"euler_deg": [10, 0, 0]}}}]), "alt beden")
    err(script([]), "steps")
    err(script([{"beats": 1, "head": "up"}], tempo=5), "tempo")
    err(script([{"beats": 1, "head": "up"}], layer="lower"), "layer")
    err(script([{"beats": 1, "expr": {"happy": 1}}]), "ifade")
    err(script([{"beats": 1, "expr": {"aa": 1}, "head": "up"}]), "ağız")
    err(script([{"beats": 1, "expr": {"giggle": 1}, "head": "up"}]), "giggle")
    r = ms.compile_script("not a dict")  # type: ignore[arg-type]
    check(not r["ok"] and r["errors"], "a non-dict script is rejected")
    meaning = script([{"beats": 1, "head": "up"}])
    meaning["meaning"] = {"does": ""}
    r = ms.compile_script(meaning)
    check(not r["ok"] and r["errors"], "an empty meaning is rejected by the clip validator (Turkish)")
    ok_expr = ms.compile_script(script([{"beats": 1, "expr": {"happy": 0.8}, "head": {"tilt": 0.3}}]))
    check(ok_expr["ok"] and set(ok_expr["clip"]["tracks"]["expr"]) == {"happy"}, "expressions only use the allowed names")
    check(any("kırpıldı" in n or "sınır" in n for n in ms.compile_script(script([{"beats": 1, "head": {"nod": 3}}]))["notes"]),
          "an amount outside -1..1 is clamped with a note")


def fingers_and_vocabulary():
    r = ms.compile_script(script([{"beats": 1, "hand_r": "front", "fingers_r": "fist"},
                                  {"beats": 1, "fingers_r": {"index": 0, "middle": 1, "spread": 0.5}}]))
    check(r["ok"], f"fingers compile: {r['errors']}")
    b = r["clip"]["tracks"]["bones"]
    check("rightIndexProximal" in b and "rightThumbMetacarpal" in b, "finger and thumb bones are driven")
    comp, n, fps = compiled_frames(r["clip"])
    mid = int(0.9 * fps)
    q_fist = frame_pose(comp, mid)["rightMiddleProximal"]
    q_rest = SV.rest["rightMiddleProximal"]
    check(math.degrees(qangle(q_fist, q_rest)) > 60, f"a fist curls the middle finger ({math.degrees(qangle(q_fist, q_rest)):.0f} deg)")
    check(all(mc.bone_in_limits(bn, frame_pose(comp, mid)[bn], 1.5) for bn in b if "Thumb" in bn), "thumb poses are inside the limits")
    for preset in ms.FINGER_PRESETS:
        pr = ms.compile_script(script([{"beats": 1, "hand_r": "front", "fingers_r": preset}], end="hold"))
        check(pr["ok"], f"finger preset {preset}: {pr['errors']}")
    t = ms.compile_script(script([{"beats": 1, "head": {"nod": 1, "turn": 1, "tilt": 1}, "lean": {"fwd": 1, "side": 1}, "twist": 1,
                                   "chest": "open", "shrug": 1, "wrist_r": {"flex": 1, "twist": -1}, "sweep_r": 1}]))
    check(t["ok"], f"head / lean / twist / chest / shrug / wrist / sweep compile together: {t['errors']} {t['notes']}")
    exp_only = ms.compile_script(script([{"beats": 1, "expr": {"relaxed": 1}}]))
    check(not exp_only["ok"], "an expression-only script is a readable error, not an unplayable clip")


def every_result_validates():
    for steps, layer in (([{"beats": 1, "hand_r": "mouth", "elbow": None}], "upper"),
                         ([{"beats": 0.5, "hand_l": "top_of_head", "head": "down"}, {"beats": 1, "hand_l": "behind_head"}], "upper"),
                         ([{"beats": 1, "hand_r": "ear_r", "hand_l": "ear_l"}], "upper"),
                         ([{"beats": 1, "hand_r": "hip", "twist": 0.7}], "upper"),
                         ([{"beats": 1, "bend_knees": 1.0, "lean": 0.5}], "full")):
        steps = [{k: v for k, v in s.items() if v is not None} for s in steps]
        r = ms.compile_script(script(steps, layer=layer))
        check(r["ok"], f"{steps}: {r['errors']}")
        vr = mc.validate(r["clip"], "lucy")
        check(vr["ok"] and not vr["clipped"], f"{steps}: the result validates cleanly again")
        check(isinstance(mc.compile(r["clip"]), dict) and r["metrics"]["sure_s"] > 0.3, "and compiles with metrics")
        check(len(json.dumps(r["clip"])) < 64 * 1024, "within the 64 KB file limit")


def fixtures_and_describe(regen=False):
    for name in FIXTURES:
        sc = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
        r = ms.compile_script(sc)
        check(r["ok"], f"{name}: {r['errors']}")
        comp = mc.compile(r["clip"])
        if regen:
            (FIX / f"{name}.clip.json").write_text(json.dumps(r["clip"], ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
            (FIX / f"{name}.compiled.json").write_text(json.dumps(comp, separators=(",", ":")) + "\n", encoding="utf-8")
            print("wrote", name)
            continue
        saved = json.loads((FIX / f"{name}.clip.json").read_text(encoding="utf-8"))
        saved_c = json.loads((FIX / f"{name}.compiled.json").read_text(encoding="utf-8"))
        check(saved == json.loads(json.dumps(r["clip"])), f"{name}.clip.json matches the compiler (run --regen-fixtures)")
        check(saved_c == json.loads(json.dumps(comp)), f"{name}.compiled.json matches the compiler (run --regen-fixtures)")
        check(mc.validate(saved, "lucy")["ok"], f"{name}.clip.json is a valid lucyclip")
    think = ms.compile_script(json.loads((FIX / "script_think.json").read_text(encoding="utf-8")))
    tr = hand_track(think["clip"], "right", 3)
    chin = BD.frames({}, 0.0).landmark("chin")
    closest = min(vlen(vsub(p, chin)) for _t, p, _f in tr)
    check(closest < 0.09, f"the thinking hand really gets to the chin ({closest * 100:.1f} cm)")
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "move_guide_build.py"), "--describe", str(FIX / "script_think.clip.json")],
                         capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT), timeout=120)
    check(out.returncode == 0 and "sağ el" in out.stdout and "çene" in out.stdout, f"--describe prints where the hands are: {out.stdout[:200]!r} {out.stderr[-200:]!r}")
    lines = [ln for ln in out.stdout.splitlines() if " sn" in ln]
    check(len(lines) >= int(think["clip"]["duration_s"] / 0.25), "--describe prints a line per 0.25 s")


def guide_and_limits():
    g = ms.SCRIPT_GUIDE
    check(2000 < len(g) < 6000, f"the guide is lean ({len(g)} characters)")
    check(g.count("Örnek") == 3, "the guide has three worked examples")
    for p in ms.PLACE_NAMES:
        check(p in g, f"the guide names the place '{p}'")
    ex = [ln for ln in g.splitlines() if ln.startswith("Örnek")]
    for ln in ex:
        body = ln[ln.index("{"):]
        sc = json.loads(body)
        sc["meaning"] = copy.deepcopy(MEANING)
        sc.setdefault("title", "x")
        r = ms.compile_script(sc)
        check(r["ok"], f"a guide example compiles: {r['errors']}")
    lim = mc.limits()
    ua = lim["bones"]["rightUpperArm"]
    check("range_source" in ua and set(ua["range_source"]) == {"x", "y", "z"}, "limits record the source of every bound")
    check(all(s in ("pak", "anatomy", "both", "ball") for b in lim["bones"].values() for ax in b["range_source"].values() for s in ax),
          "range sources are pak | anatomy | both | ball")
    over = qmul(SV.rest["rightUpperArm"], mc.euler_to_quat(0, 0, 160))
    check(mc.bone_in_limits("rightUpperArm", over, 0.0), "an arm raised overhead is inside the union limits (shoulder is a ball joint)")
    check("accel_rad_s2" in lim["bones"]["rightUpperArm"], "acceleration limits exist")
    check(json.loads((ROOT / "config" / "move_skeleton.json").read_text(encoding="utf-8"))["landmarks"]["chin"], "skeleton file has landmarks")


def _load(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def _facts_at(comp, k, rest=None):
    return BD and move_body.pose_facts(BD, BD.frames(frame_pose(comp, k), frame_dy(comp, k)), rest)


def _solve(layer, fields, version=2):
    st = ms._new_state()
    touched: set = set()
    ms._apply(st, fields, touched)
    sv = ms._Solver(layer, version)
    pose, dy = sv.solve(st, touched, "t")
    return pose, dy, sv


def amounts_are_calibrated():
    """lucymove/2: 1.0 is the safe full range of the joint chain (the numbers the guide tells her); every hard limit holds."""
    rest = BD.frames({}, 0.0)
    for layer in ("upper", "full"):
        for fields, key, want, tol in (({"lean": {"fwd": 1.0}}, "torso_fwd_deg", 60.0, 2.5), ({"lean": {"fwd": -1.0}}, "torso_fwd_deg", -35.0, 2.5),
                                       ({"lean": {"fwd": 0.7}}, "torso_fwd_deg", 42.0, 2.5), ({"lean": {"side": 1.0}}, "torso_side_deg", 30.0, 4.0),
                                       ({"head": {"nod": 1.0}}, "head_fwd_deg", 45.0, 2.5), ({"head": {"nod": -1.0}}, "head_fwd_deg", -60.0, 2.5),
                                       ({"head": {"turn": 1.0}}, "head_turn_deg", 80.0, 3.0)):
            pose, dy, sv = _solve(layer, fields)
            got = move_body.pose_facts(BD, BD.frames(pose, dy), rest)[key]
            check(abs(got - want) <= tol, f"[{layer}] {fields} -> {key} {got:.1f} (guide says {want})")
            bad = [b for b, q in pose.items() if not mc.bone_in_limits(b, q, 1.0)]
            check(not bad and not sv.notes, f"[{layer}] {fields} stays inside every joint limit (outside: {bad})")
    for fields in ({"twist": 1.0}, {"twist": -1.0}, {"chest": 1.0}, {"chest": -1.0}, {"head": {"tilt": 1.0}}, {"head": {"tilt": -1.0}},
                   {"shrug": {"right": 1.0, "left": 1.0}}, {"lean": {"fwd": 1.0, "side": 1.0}, "twist": 1.0}, {"weight": 1.0}, {"weight": -1.0},
                   {"bend_knees": 1.0}, *({"hand_r": {"at": "front"}, "wrist_r": {ax: sg}} for ax in ("flex", "side", "twist") for sg in (1.0, -1.0)), {"hand_r": {"at": "front"}, "sweep_r": 1.0},
                   {"hand_r": {"at": "front"}, "sweep_r": -1.0}):
        pose, dy, sv = _solve("full", fields)
        bad = [b for b, q in pose.items() if not mc.bone_in_limits(b, q, 1.0)]
        check(not bad, f"full amount {fields} stays inside every joint limit (outside: {bad})")
    # twist about the vertical, the whole chain: about 60 degrees of yaw at 1.0
    pose, dy, _sv = _solve("upper", {"twist": 1.0})
    fwd = rotate(BD.frames(pose, dy).rot("upperChest"), (0.0, 0.0, 1.0))
    check(abs(math.degrees(math.atan2(-fwd[0], fwd[2])) - 60.0) < 6.0, f"twist 1.0 is about 60 degrees ({math.degrees(math.atan2(-fwd[0], fwd[2])):.1f})")
    # the hips take a share of a lean only in the full layer (feet planted); knees: 1.0 = 18 cm (the most the planted feet allow within the ankle limit)
    full_hips = move_body.pose_facts(BD, BD.frames(*_solve("full", {"lean": {"fwd": 1.0}})[:2]), rest)["hips_fwd_deg"]
    up_hips = move_body.pose_facts(BD, BD.frames(*_solve("upper", {"lean": {"fwd": 1.0}})[:2]), rest)["hips_fwd_deg"]
    check(18.0 < full_hips < 24.0 and abs(up_hips) < 0.5, f"a lean bends at the hips in the full layer only ({full_hips:.1f} / {up_hips:.1f})")
    _p, dy, _s = _solve("full", {"bend_knees": 1.0})
    check(abs(dy + 0.18) < 1e-6, f"bend_knees 1.0 lowers the hips 18 cm ({dy})")
    # the words keep their size under /2 (55 degrees of turn); a lucymove/1 script keeps the old scales
    r = ms.compile_script(script([{"beats": 1, "head": "right"}, {"beats": 1, "hold": 1}]))
    comp = mc.compile(r["clip"])
    ft = max(abs(_facts_at(comp, k, rest)["head_turn_deg"]) for k in range(0, len(comp["bones"]["head"]) // 4, 3))
    check(r["ok"] and 50.0 < ft < 60.0, f"head 'right' is still about 55 degrees ({ft:.1f})")
    old = ms.compile_script(script([{"beats": 1, "lean": 1.0}, {"beats": 1, "hold": 1}], schema="lucymove/1"))
    new = ms.compile_script(script([{"beats": 1, "lean": 1.0}, {"beats": 1, "hold": 1}]))
    pk = lambda r: max(_facts_at(mc.compile(r["clip"]), k, rest)["torso_fwd_deg"] for k in range(0, int(r["clip"]["duration_s"] * 30), 3))  # noqa: E731
    check(old["ok"] and new["ok"] and 28.0 < pk(old) < 32.0 and 57.0 < pk(new) < 63.0, f"/1 lean 1.0 = 30 degrees, /2 = 60 ({pk(old):.1f} / {pk(new):.1f})")
    check(any("lucymove/1" in n for n in old["notes"]) and not any("lucymove/1" in n for n in new["notes"]), "a /1 script is told it uses the old scales")
    check(ms.compile_script(script([{"beats": 1, "lean": 0.5}], schema="lucymove/2"))["ok"], "an explicit lucymove/2 compiles")
    bad = ms.compile_script(script([{"beats": 1, "lean": 0.5}], schema="lucymove/3"))
    check(not bad["ok"] and bad["errors"], "an unknown schema is refused")


def bow_is_a_bow():
    rest = BD.frames({}, 0.0)
    steps = [{"beats": 1, "hand_r": {"at": "belly", "offset": [0, -0.1, 0.1]}, "hand_l": {"at": "belly", "offset": [0, -0.1, 0.1]}},
             {"beats": 1.2, "hold": 0.6, "ease": "heavy", "lean": 0.75, "bend_knees": 0.15}, {"beats": 1.2, "lean": 0}]
    r = ms.compile_script(script(steps, layer="full", tempo=90))
    check(r["ok"] and not r["errors"], f"the bow compiles: {r['errors']}")
    comp, n, _fps = compiled_frames(r["clip"])
    pitches = [_facts_at(comp, k, rest)["torso_fwd_deg"] for k in range(n)]
    check(43.0 <= max(pitches) <= 47.5, f"lean 0.75 is a bow of about 45 degrees of the upper body ({max(pitches):.1f})")
    check(abs(pitches[0]) < 1.0 and abs(pitches[-1]) < 1.0, "it starts and ends upright")
    hips = max(_facts_at(comp, k, rest)["hips_fwd_deg"] for k in range(n))
    check(14.0 < hips < 20.0, f"the bow bends at the hips too ({hips:.1f} degrees)")
    drift = 0.0
    for k in range(n):
        fr = BD.frames(frame_pose(comp, k), frame_dy(comp, k))
        for side in ("right", "left"):
            drift = max(drift, vlen(vsub(fr.pos(f"{side}Foot"), rest.pos(f"{side}Foot"))))
    check(drift < 0.02, f"the feet stay planted through the bow ({drift * 100:.1f} cm)")
    check(not mc.validate(r["clip"], "lucy")["clipped"], "the bow needs no limit clipping")
    hits = 0
    for k in range(0, n, 2):
        fr = BD.frames(frame_pose(comp, k), frame_dy(comp, k))
        hits += len(BD.collisions(fr))
    check(hits == 0, f"the hands do not go through the body in the bow ({hits} collision frames)")
    check(any("üst gövde 4" in ln and "öne eğik" in ln and "kalça" in ln for ln in r["facts"]), f"the facts say the bow angle: {r['facts']}")
    # a full lean is not worse than the old scale: no self-collision either
    deep = ms.compile_script(script([{"beats": 1.5, "hand_r": {"at": "belly"}, "hand_l": {"at": "belly"}, "lean": 1.0}], layer="full"))
    check(deep["ok"] and not mc.validate(deep["clip"], "lucy")["clipped"], f"lean 1.0 with hands at the belly compiles clean: {deep['errors']} {deep['notes']}")


def reach_keeps_direction():
    rng = [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 1.0, 0.0), (1.0, 0.5, 0.5), (0.6, 0.6, 0.6), (0.5, -0.5, 0.8),
           (1.0, 0.0, 1.0), (0.3, 1.0, 0.2), (1.0, -0.4, 0.0)]
    arm = BD.arm_len("right")
    for d in rng:
        for dist in (1.4, 2.0, 3.0):
            tgt = [d[0] * dist / vlen(d), d[1] * dist / vlen(d), d[2] * dist / vlen(d)]
            pose, dy, sv = _solve("upper", {"hand_r": {"point": tgt, "frame": "shoulder"}})
            fr = BD.frames(pose, dy)
            s = fr.pos("rightUpperArm")
            want = vsub(sv._place(BD.frames({}, 0.0), "right", {"point": tgt, "frame": "shoulder"})[0], s)
            got = vsub(fr.hand_point("right"), s)
            ang = math.degrees(math.acos(max(-1.0, min(1.0, vdot(vnorm(want), vnorm(got))))))
            facts = move_body.pose_facts(BD, fr)["hands"]["right"]
            ok_note = any("aynı yönde" in x and "istenen" in x and "olan" in x for x in sv.notes)
            colliding = any("çarpma" in x or "itildi" in x for x in sv.notes)
            if colliding:
                continue            # a target behind the head / body is moved by the collision repair; that has its own note
            check(ang < 3.0, f"target {tgt} beyond reach keeps its direction ({ang:.1f} degrees off)")
            check(vlen(got) > 0.95 * (arm + BD.hands["right"]["palm_centre"]) and facts["elbow_bend_deg"] < 14.0,
                  f"target {tgt}: the arm is stretched ({vlen(got):.3f} m, elbow {facts['elbow_bend_deg']:.0f} deg)")
            check(ok_note, f"target {tgt}: the report says so: {sv.notes}")
    pose, dy, sv = _solve("upper", {"hand_r": {"point": [0.0, 0.0, 3.0], "frame": "chest"}})
    note = next(x for x in sv.notes if "aynı yönde" in x)
    wanted, got = [float(v) for v in re.findall(r"(\d+) cm", note)[:2]]
    check(wanted > got > 30, f"the note gives wanted > achieved centimetres: {note}")
    pose, dy, sv = _solve("upper", {"hand_r": {"point": [0.0, 0.0, 3.0], "frame": "chest"}}, version=1)
    check(any("yetmedi" in x for x in sv.notes), "/1 keeps its old wording")


def the_five_moves_read_right():
    rest = BD.frames({}, 0.0)
    sw = ms.compile_script(_load("a2_side_wave"))
    check(sw["ok"] and not sw["errors"], f"side wave compiles: {sw['errors']}")
    comp, n, fps = compiled_frames(sw["clip"])
    waving = [_facts_at(comp, k, rest) for k in range(int(0.9 * fps), int(1.9 * fps))]
    lat = [f["hands"]["right"]["out_cm"] for f in waving]
    up = [f["hands"]["right"]["up_cm"] for f in waving]
    check(min(lat) >= 14.0, f"the waving hand stays outside the head silhouette from the front (min {min(lat):.1f} cm from the head centre)")
    check(max(lat) - min(lat) >= 6.0, f"and it really sweeps sideways ({max(lat) - min(lat):.1f} cm)")
    check(all(-9.0 <= u <= 9.0 for u in up), f"at head height ({min(up):.1f}..{max(up):.1f} cm)")
    check(max(f["hands"]["right"]["face_cover"] for f in waving) < 0.05, "it never covers the face")
    check(all(abs(f["hands"]["right"]["fwd_cm"]) < 12.0 for f in waving), "and it is beside the head, not in front of it")
    sm = ms.compile_script(_load("a2_small_wave"))
    check(sm["ok"] and not sm["errors"], f"small wave compiles: {sm['errors']}")
    ch = ms.compile_script(_load("a2_cheer"))
    comp, n, fps = compiled_frames(ch["clip"])
    top = _facts_at(comp, int(1.3 * fps), rest)
    fr = BD.frames(frame_pose(comp, int(1.3 * fps)), frame_dy(comp, int(1.3 * fps)))
    for side in ("right", "left"):
        up_vec = vnorm(vsub(fr.pos(f"{side}LowerArm"), fr.pos(f"{side}UpperArm")))
        elev = math.degrees(math.acos(max(-1.0, min(1.0, up_vec[1]))))
        check(elev < 25.0 and top["hands"][side]["elbow_bend_deg"] < 15.0, f"cheer {side} arm is up and straight (off vertical {elev:.0f}, elbow {top['hands'][side]['elbow_bend_deg']:.0f})")
        check(fr.hand_point(side)[1] > fr.landmark("head_top")[1], f"cheer {side} hand is above the head")
    pt = ms.compile_script(_load("a2_point"))
    comp, n, fps = compiled_frames(pt["clip"])
    k = int(1.3 * fps)
    fr = BD.frames(frame_pose(comp, k), frame_dy(comp, k))
    f = _facts_at(comp, k, rest)["hands"]["right"]
    check(f["elbow_bend_deg"] < 15.0 and f["out_cm"] > 45.0, f"the point is a straight arm out to the right (elbow {f['elbow_bend_deg']:.0f}, {f['out_cm']:.0f} cm out)")
    check(abs(fr.hand_point("right")[1] - fr.pos("rightUpperArm")[1]) < 0.06 and abs(fr.hand_point("right")[2] - fr.pos("rightUpperArm")[2]) < 0.08,
          "and it is level with the shoulder, not forward")
    # lucymove/1 keeps the look of the old arm places (92 % of the arm, elbow bent) so an old script compiles as it did
    pose, dy, _sv = _solve("upper", {"hand_r": {"at": "side"}}, version=1)
    check(move_body.pose_facts(BD, BD.frames(pose, dy))["hands"]["right"]["elbow_bend_deg"] > 40.0, "/1: side is still the old bent arm")


def facts_are_honest():
    rest = BD.frames({}, 0.0)
    pose, dy, _sv = _solve("upper", {"hand_r": {"at": "nose"}})
    f = move_body.pose_facts(BD, BD.frames(pose, dy), rest)["hands"]["right"]
    check(f["face_cover"] >= 0.2 and not f["rest"], f"a hand at the nose covers the face from the front ({f['face_cover']:.2f})")
    txt = move_body.facts_text(move_body.pose_facts(BD, BD.frames(pose, dy), rest))
    check("önden bakınca yüzün yaklaşık %" in txt and "sol el dinlenme konumunda" in txt, txt)
    pose, dy, _sv = _solve("upper", {"hand_r": {"at": "belly"}})
    check(move_body.pose_facts(BD, BD.frames(pose, dy), rest)["hands"]["right"]["face_cover"] == 0.0, "a hand at the belly covers nothing")
    r = ms.compile_script(_load("a2_side_wave"))
    check(r["facts"] and any(ln.startswith("Hız") for ln in r["facts"]) and any(ln.startswith("Düzeltme") for ln in r["facts"]),
          f"a clean compile carries beat facts, a speed line and the 'nothing was changed' line: {r['facts']}")
    check(all(" sn: sağ el" in ln for ln in r["facts"] if " sn:" in ln and not ln.startswith(("Hız", "Düzeltme"))), "beat lines name the hand and the second")
    r2 = ms.compile_script(script([{"beats": 1, "hand_r": {"point": [0.0, 0.0, 3.0], "frame": "chest"}}]))
    check(r2["ok"] and r2["notes"] and not any(ln.startswith("Düzeltme") for ln in r2["facts"]), "a repaired move does not claim 'nothing changed'")
    raw = move_body.beat_facts(r["clip"])
    check(raw and all(" sn: sağ el" in ln for ln in raw), "a clip (raw lucyclip path) gets the same facts without script steps")


def main():
    if "--regen-fixtures" in sys.argv:
        fixtures_and_describe(regen=True)
        return
    ik_reaches_places()
    elbow_and_palm_hints()
    wave_overhead_cheer()
    self_collision()
    timing_and_repair()
    anticipation_overshoot()
    return_and_tail()
    layers_and_feet()
    bad_scripts()
    fingers_and_vocabulary()
    every_result_validates()
    guide_and_limits()
    fixtures_and_describe()
    amounts_are_calibrated()
    bow_is_a_bow()
    reach_keeps_direction()
    the_five_moves_read_right()
    facts_are_honest()
    print(f"HAREKET BETIGI DERLEYICI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
