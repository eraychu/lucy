"""A3: the move format's seated / lying base, loop and upper-body (additive) layer, with numbers.

What is pinned here (no Lucy, no body, no model, no network; the store lives under a throw-away JARVIS_DATA_ROOT):
  * the base poses are MEASURED (`config/move_bases.json` is what `tools/move_bases_build.py` makes of the pak, nothing typed);
  * a `base: sit | lie` move is solved against the seated / lying hold pose: upper bones only, no hips_y, the hips of the
    base body stand at the measured seat height, the report says which base, the facts speak in that pose's frame;
  * the hand refuses (with a TRUE Turkish fact, nothing sent) a posture-bound move in another posture, `try_move` and the
    reply-tag hand alike, and plays it in the posture it was written for; a standing-base upper move plays anywhere;
  * a loop closes: first value = last value on every channel (the validator names the channel and the error of one that does
    not), the compiled clip is the cycle repeated, at most the body's longest clip (12 s), with the cap told as a fact;
  * an upper / additive move carries no hips / leg track, its deltas lie on the standing rest exactly like the override form;
  * everything without the new fields compiles as before (no new keys in the compiled form).

    python tests/move_base_test.py"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="lucy_base_"))
os.environ["JARVIS_DATA_ROOT"] = str(TMP / "root")          # BEFORE any project import: the store must never see data/
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ.pop("JARVIS_LUCY_MOVES_DIR", None)

import jarvis_bridge  # noqa: E402
from core.arac import hareket, kayit  # noqa: E402
from core.mind import action_ledger as ledger, gesture as G, move_body, move_clip as mc, move_script as ms, own_moves as store  # noqa: E402
from core.mind.move_math import qangle, qmul  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "moves"
FAILS: list[str] = []
SENT: list[dict] = []
A3 = ("a3_seated_wave", "a3_seated_stretch", "a3_lying_peek", "a3_idle_sway_loop", "a3_upper_nod_shrug", "a3_upper_nod_shrug_add")
LEGS = {"hips", "leftUpperLeg", "rightUpperLeg", "leftLowerLeg", "rightLowerLeg", "leftFoot", "rightFoot", "leftToes", "rightToes"}
STAND_TELL = "bu hareket oturur hâl için yazıldı; şu an ayaktasın"


def check(cond: bool, msg: str) -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        FAILS.append(msg)


def fx(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


_CACHE: dict[str, dict] = {}


def made(name: str) -> dict:
    if name not in _CACHE:
        r = ms.compile_script(fx(name))
        assert r["ok"], (name, r["errors"])
        _CACHE[name] = r
    return _CACHE[name]


def comp_of(name: str) -> dict:
    return mc.compile(made(name)["clip"])


def q_at(comp: dict, bone: str, k: int):
    f = comp["bones"][bone]
    return (f[4 * k], f[4 * k + 1], f[4 * k + 2], f[4 * k + 3])


def n_frames(comp: dict) -> int:
    return len(next(iter(comp["bones"].values()))) // 4


# ------------------------------------------------------------------------------------------------------------- the bases
def bases_are_measured() -> None:
    print("bases")
    from tools import move_bases_build as bb
    d = json.loads((ROOT / "config" / "move_bases.json").read_text(encoding="utf-8"))
    fresh = bb.build()
    check(d["bases"] == fresh["bases"], "config/move_bases.json is what tools/move_bases_build.py measures from the pak (not stale, not typed)")
    check(set(d["bases"]) == {"sit", "lie"} and all(b["pak"].endswith(".vrma") for b in d["bases"].values()),
          "sit and lie are stock posture clips of the pak")
    sit = d["bases"]["sit"]
    check(0.45 < sit["hips_y"] < 0.6 and sit["hips_y"] < mc.rest()["hips_y"] - 0.3, f"the measured seat hips stand at {sit['hips_y']:.2f} m (standing {mc.rest()['hips_y']:.2f})")
    check(mc.base_ref("sit") == f"{sit['pak']}@{sit['t']}" and mc.base_ref("rest") is None and mc.base_ref("x@1") == "x@1", "base_ref resolves the names")
    check(mc.base_kind("sit") == "sit" and mc.base_kind(f"{sit['pak']}@2.0") == "sit" and mc.base_kind("rest") == "rest", "base_kind reads names and pack references")
    bp, by = mc.base_pose("sit")
    rest = mc.rest()["bones"]
    check(abs(by - sit["hips_y"]) < 1e-3 and qangle(tuple(rest["spine"]), bp["spine"]) > math.radians(5),
          "the seated pose is the pack's own (spine is 15 degrees from standing), not the rest pose")
    check(d["bases"]["lie"]["from_rest_deg"]["head"] > 20, "the lying hold is far from the standing rest (head)")


def seated_move() -> None:
    print("seated base")
    for name, base in (("a3_seated_wave", "sit"), ("a3_seated_stretch", "sit"), ("a3_lying_peek", "lie")):
        r = made(name)
        comp = comp_of(name)
        check(r["clip"]["base"] == base and comp["base"] == base and comp["layer"] == "upper", f"{name}: stored and compiled for base {base}, layer upper")
        check(comp["hips_y"] is None and not (set(comp["bones"]) & LEGS), f"{name}: no hips_y and no hips / leg / foot track (they stay the base's)")
        check(r["metrics"].get("taban") == base, f"{name}: the report says which base ({r['metrics'].get('taban')})")
        check(any(f.startswith("Taban:") and mc.BASE_TR[base] in f for f in r["facts"]), f"{name}: the facts open with the base it was solved on")
        check(not r["errors"] and mc.validate(r["clip"], "lucy")["ok"], f"{name}: validates (limits against the seated pose, no collision)")
    # seat height unchanged through the move: the base body's hips are at the measured seat height whatever the pose does
    bd = move_body.body_for("sit")
    seat = json.loads((ROOT / "config" / "move_bases.json").read_text(encoding="utf-8"))["bases"]["sit"]["hips_y"]
    comp = comp_of("a3_seated_stretch")
    ys = []
    for k in range(0, n_frames(comp), 6):
        pose = {b: q_at(comp, b, k) for b in comp["bones"]}
        ys.append(bd.frames(pose, 0.0).pos("hips")[1])
    hip_model = bd.hips_idle_y
    check(max(ys) - min(ys) < 1e-9 and abs(bd.rest_hips_y - seat) < 1e-4, f"the seat hips height is unchanged through the move ({max(ys) - min(ys):.2e} m spread, pack {bd.rest_hips_y:.3f} m)")
    check(hip_model < move_body.body().hips_idle_y - 0.3, f"the base body sits {move_body.body().hips_idle_y - hip_model:.2f} m below the standing one")
    # the hands really arrive: the seated wave's hand is at the head, the stretch's hands are over the head (in the seated body frame)
    fr = bd.frames({b: q_at(comp_of("a3_seated_wave"), b, 45) for b in comp_of("a3_seated_wave")["bones"]}, 0.0)
    head = fr.landmark("head_center")
    hp = fr.hand_point("right", 0.5)
    check(abs(hp[1] - head[1]) < 0.2 and hp[1] > fr.pos("hips")[1] + 0.35, f"seated wave: the hand is at head height ({(hp[1] - head[1]) * 100:+.0f} cm to the head centre)")
    fr2 = bd.frames({b: q_at(comp, b, 60) for b in comp["bones"]}, 0.0)
    check(fr2.hand_point("right", 0.5)[1] > fr2.landmark("head_top")[1] and fr2.hand_point("left", 0.5)[1] > fr2.landmark("head_top")[1],
          "seated stretch: both hands are above the head")
    # lying: the same words mean the same thing in the body frame ("up" = towards her head): the wave hand is beside the head
    lb = move_body.body_for("lie")
    lc = comp_of("a3_lying_peek")
    fl = lb.frames({b: q_at(lc, b, 45) for b in lc["bones"]}, 0.0)
    d_head = math.dist(fl.hand_point("right", 0.5), fl.landmark("head_center"))
    check(d_head < 0.5, f"lying peek: the hand is {d_head * 100:.0f} cm from the head centre in the lying frame")
    # the facts speak in the base's frame: for the same compiled pose the standing frame gives other numbers
    f_seat = move_body.beat_facts(comp_of("a3_seated_wave"), [(1.5, "x")])[0]
    stand = {**comp_of("a3_seated_wave")}
    stand.pop("base")
    f_stand = move_body.beat_facts(stand, [(1.5, "x")])[0]
    check(f_seat != f_stand, "pose facts of a seated move are measured on the seated body (not the standing one)")


def legs_refused() -> None:
    print("legs stay the base's")
    s = fx("a3_seated_wave")
    bad = dict(s, layer="full")
    r = ms.compile_script(bad)
    check(not r["ok"] and any("layer" in e and "upper" in e for e in r["errors"]), f"a sit move with layer full is refused: {r['errors'][:1]}")
    knees = dict(s, steps=[{"beats": 1, "bend_knees": 0.5}])
    r = ms.compile_script(knees)
    check(not r["ok"] and any("tabanın kalır" in e for e in r["errors"]), "bend_knees in a seated move says the legs stay the base's")
    r = ms.compile_script(dict(s, base="fly"))
    check(not r["ok"] and any("'base'" in e for e in r["errors"]), "an unknown base is named")
    raw = mc.validate({**made("a3_seated_wave")["clip"], "layer": "full"}, "lucy")
    check(not raw["ok"], "the raw clip form refuses it too")


# ------------------------------------------------------------------------------------------------------------- the hand
def body(mode: str = "done", delay: float = 0.1) -> None:
    def _send(payload):
        if mode == "off":
            return False
        SENT.append(payload)
        aid = payload["id"]

        def _answer():
            time.sleep(delay)
            ledger.confirm(aid)
        threading.Thread(target=_answer, daemon=True).start()
        return True
    jarvis_bridge._send = _send


def fresh() -> None:
    shutil.rmtree(store.root(), ignore_errors=True)
    store._COMPILED.clear()
    ledger.reset()
    hareket._TRIED.clear()
    SENT.clear()


def run(tool: str, **args) -> str:
    return kayit.get(tool).yurut(args, None)


def the_hand() -> None:
    print("the hand")
    fresh()
    body()
    sit_clip = made("a3_seated_wave")["clip"]
    stand_clip = made("a3_upper_nod_shrug")["clip"]
    check(mc.base_mismatch(sit_clip, "standing") == STAND_TELL, "the fact reads: " + STAND_TELL)
    check(mc.base_mismatch(sit_clip, "sitting") == "" and mc.base_mismatch(sit_clip, "ledge_sitting") == "", "sitting (also on a ledge) is the posture a sit move was written for")
    check(mc.base_mismatch(made("a3_lying_peek")["clip"], "sitting") == "bu hareket yatar hâl için yazıldı; şu an oturuyorsun", "a lying move in a seat: the true fact")
    check(mc.base_mismatch(made("a3_lying_peek")["clip"], "lying_side") == "", "lying is the lying move's posture")
    check(all(mc.base_mismatch(stand_clip, p) == "" for p in ("standing", "sitting", "lying_side", "walking")), "a standing-base upper move plays over any posture")
    check(mc.base_mismatch(None, "standing") == "" and mc.base_mismatch({}, "sitting") == "", "no clip, no claim")
    # try_move through the tool
    out = run("create_move", script=fx("a3_seated_wave"))
    check(out.startswith("TASLAK KAYDEDİLDİ") and "oturur hâl" in out and "Taban" in out, "create_move saves it and its facts name the base: " + out[:120].replace("\n", " "))
    with patch("core.posture.current", return_value="standing"):
        res = run("try_move", id="own_a3_seated_wave")
    check(res.startswith("BAŞARISIZ") and STAND_TELL in res and not SENT, f"try_move while standing: a true fact, nothing sent: {res[:140]}")
    with patch("core.posture.current", return_value="sitting"):
        res = run("try_move", id="own_a3_seated_wave")
    check(res.startswith("OYNADI (DOĞRULANDI)") and SENT and SENT[-1]["id"] == "own_a3_seated_wave", "try_move while sitting plays it and waits for the body's report")
    # the reply-tag hand (`gesture.choose`): the kept move, the posture decides
    run("keep_move", id="own_a3_seated_wave")
    ledger.reset()
    with patch("core.posture.current", return_value="standing"):
        g, why = G.choose("own_a3_seated_wave", "happy", "", now=time.time())
    refused = [f for f in ledger.facts() if "own_a3_seated_wave" in str(f)] if hasattr(ledger, "facts") else []
    check(g is None and STAND_TELL in why, f"[anim: own_a3_seated_wave] while standing: it does not play, the reason is the fact: {why[:120]}")
    del refused
    with patch("core.posture.current", return_value="sitting"):
        g, why = G.choose("own_a3_seated_wave", "happy", "", now=time.time())
    check(g == "own_a3_seated_wave", f"... and plays while sitting ({why[:60]})")
    # a standing-base move is never held back by a posture
    run("create_move", script=fx("a3_upper_nod_shrug"))
    run("keep_move", id="own_a3_upper_nod_shrug")
    with patch("core.posture.current", return_value="sitting"):
        g, _why = G.choose("own_a3_upper_nod_shrug", "neutral", "", now=time.time())
    check(g == "own_a3_upper_nod_shrug", "a standing-base upper move still plays while sitting")


# ------------------------------------------------------------------------------------------------------------- loops
def loop_closes() -> None:
    print("loop")
    r = made("a3_idle_sway_loop")
    comp = comp_of("a3_idle_sway_loop")
    lp = comp["loop"]
    cyc, n_cyc = lp["cycle_s"], lp["cycles"]
    check(r["clip"]["loop"] == "until_stopped" and lp["until_stopped"] and n_cyc >= 2 and lp["max_s"] == 12.0,
          f"stored 'until_stopped'; compiled as {n_cyc} cycles of {cyc:.2f} s, the engineering maximum {lp['max_s']:g} s is in the clip")
    check(comp["duration_s"] <= 12.0 + 1e-9 and comp["duration_s"] > 12.0 - cyc - 1e-9, f"the clip is the cycle repeated up to the body's longest clip ({comp['duration_s']:.2f} s)")
    # the seam, per channel, in the cycle itself and at every repeat boundary of the compiled clip
    ev_first = {b: q_at(comp, b, 0) for b in comp["bones"]}
    worst = 0.0
    for b in comp["bones"]:
        for j in range(1, n_cyc + 1):
            k = int(round(j * cyc * comp["fps"]))
            k = min(k, n_frames(comp) - 1)
            worst = max(worst, math.degrees(qangle(ev_first[b], q_at(comp, b, k))))
    check(worst < mc.SEAM_ROT_DEG + 0.4, f"every bone channel closes at every cycle boundary (worst {worst:.2f} deg)")
    hy = comp["hips_y"]
    k1 = int(round(cyc * comp["fps"]))
    check(abs(hy[0] - hy[k1]) < mc.SEAM_Y_M and abs(hy[0] - hy[-1]) < mc.SEAM_Y_M, f"hips height closes too ({abs(hy[0] - hy[k1]) * 1000:.2f} mm)")
    # the repeat IS the data: frame k of cycle 2 equals frame k of cycle 1
    k = int(round(0.9 * comp["fps"]))
    k2 = int(round((cyc + 0.9) * comp["fps"]))
    diffs = [math.degrees(qangle(q_at(comp, b, k), q_at(comp, b, k2))) for b in comp["bones"]]
    check(max(diffs) < 1.5, f"cycle 2 plays what cycle 1 played (max {max(diffs):.2f} deg)")
    check("loop" in made("a3_idle_sway_loop")["metrics"]["dongu"].keys() or made("a3_idle_sway_loop")["metrics"]["dongu"]["cycles"] == n_cyc, "the report carries the loop")
    check(any(f.startswith("Döngü:") and "12 sn" in f and "[anim:]" in f for f in r["facts"]), "the cap and what cuts it are told to her as facts")
    # a count
    s3 = dict(fx("a3_idle_sway_loop"), loop=2)
    r3 = ms.compile_script(s3)
    c3 = mc.compile(r3["clip"])
    check(r3["ok"] and c3["loop"]["cycles"] == 2 and not c3["loop"]["until_stopped"] and abs(c3["duration_s"] - 2 * r3["clip"]["duration_s"]) < 0.04, "loop: 2 -> two cycles")
    # a loop that does not close: the channel and the amount
    bad = json.loads(json.dumps(made("a3_idle_sway_loop")["clip"]))
    bad["tracks"]["bones"]["head"][-1]["quat"] = [0.0, 0.0, 0.17, 0.985]
    v = mc.validate(bad, "lucy")
    check(not v["ok"] and any("Döngü kapanmıyor" in e and "head" in e and "°" in e for e in v["errors"]), f"an open seam names the channel and the error: {(v['errors'] or [''])[0][:150]}")
    # too long / bad forms / end hold
    long_ = dict(fx("a3_idle_sway_loop"), steps=[{"beats": 5, "weight": 0.7}, {"beats": 5, "weight": -0.7}])
    rl = ms.compile_script(long_)
    check(not rl["ok"] and any("12" in e and "loop" in e for e in rl["errors"]), f"a cycle too long for two repeats is refused: {(rl['errors'] or [''])[:1]}")
    check(not ms.compile_script(dict(fx("a3_idle_sway_loop"), loop="forever"))["ok"] and not ms.compile_script(dict(fx("a3_idle_sway_loop"), loop=1))["ok"], "loop forms are checked")
    rh = ms.compile_script(dict(fx("a3_idle_sway_loop"), end="hold"))
    check(not rh["ok"] and any("end" in e and "loop" in e for e in rh["errors"]), "a loop must go back to its start (end hold refused)")
    ro = mc.validate({**made("a3_seated_wave")["clip"], "loop": "once"}, "lucy")
    check(ro["ok"], "loop once is the old default")
    # no calm tail between cycles
    plain = dict(fx("a3_idle_sway_loop")); plain.pop("loop")
    rp = ms.compile_script(plain)
    check(r["clip"]["duration_s"] < rp["clip"]["duration_s"] - 0.3, f"a loop has no quiet end ({r['clip']['duration_s']:.2f} s vs {rp['clip']['duration_s']:.2f} s once)")
    # the tool says the maximum after the body played it
    fresh()
    body()
    run("create_move", script=fx("a3_idle_sway_loop"))
    t0 = time.time()
    with patch("core.posture.current", return_value="standing"):
        res = run("try_move", id="own_a3_idle_sway_loop")
    check(res.startswith("OYNADI (DOĞRULANDI)") and "döngü" in res and "12" in res and "[anim:]" in res, f"try_move on a loop tells the 12 s maximum and what cuts it: {res[-160:]}")
    check(time.time() - t0 < 5, "the wait is bounded")


# ------------------------------------------------------------------------------------------------------------- upper / additive
def upper_layer() -> None:
    print("upper layer / additive")
    ov, ad = comp_of("a3_upper_nod_shrug"), comp_of("a3_upper_nod_shrug_add")
    for tag, c in (("override", ov), ("additive", ad)):
        check(c["layer"] == "upper" and c["hips_y"] is None and not (set(c["bones"]) & LEGS), f"{tag}: layer upper, no hips_y, no hips / leg track (the legs are never reset)")
    check(ad.get("blend") == "additive" and "blend" not in ov, "only the additive clip carries blend")
    rest = move_body.body().rest
    worst = 0.0
    for b in ov["bones"]:
        for k in range(0, n_frames(ov), 7):
            worst = max(worst, math.degrees(qangle(qmul(rest[b], q_at(ad, b, k)), q_at(ov, b, k))))
    check(worst < 0.01, f"additive deltas on the standing rest ARE the override move (max {worst:.4f} deg)")
    check(all(abs(q_at(ad, b, 0)[3]) > 0.9999 for b in ad["bones"]), "an additive move starts as no change at all (identity deltas)")
    # what override does over a seated body: the standing values snap the driven bones; additive does not
    sit = move_body.body_for("sit")
    base_fr = sit.frames({}, 0.0)
    snap_ov = sit.frames({b: q_at(ov, b, 0) for b in ov["bones"]}, 0.0)
    ov_cm = max(math.dist(snap_ov.hand_point(s), base_fr.hand_point(s)) for s in ("right", "left")) * 100
    check(ov_cm > 2.5, f"override over the seated base drags the hands {ov_cm:.1f} cm at its very first frame (standing values on a seated body)")
    # validation rules
    s = fx("a3_upper_nod_shrug_add")
    check(not ms.compile_script(dict(s, layer="full"))["ok"] and not ms.compile_script(dict(s, base="sit"))["ok"], "additive needs layer upper and a standing-written base")
    check(not mc.validate({**made("a3_upper_nod_shrug_add")["clip"], "blend": "multiply"}, "lucy")["ok"], "blend names are checked")
    f = made("a3_upper_nod_shrug_add")["facts"]
    check(any("additive" in x and "ÜSTÜNE" in x for x in f), "the facts tell her what additive does")


def old_things_unchanged() -> None:
    print("old moves")
    keys = {"id", "rev", "duration_s", "fps", "layer", "bones", "hips_y", "expr"}
    names = ["script_wave", "script_cheer", "script_think", "own_test_wave", "own_test_bow", "own_test_nod_shrug", "a2_side_wave", "a2_bow"]
    for n in names:
        path = FIX / f"{n}.compiled.json"
        src = fx(n)
        clip = ms.compile_script(src)["clip"] if "steps" in src else src
        c = mc.compile(clip)
        check(set(c) == keys, f"{n}: compiled keys are exactly the old ones (no base / blend / loop)")
        if path.is_file():
            check(json.loads(json.dumps(c)) == json.loads(path.read_text(encoding="utf-8")), f"{n}: compiles byte-identically to its saved fixture")
    c = mc.validate(fx("own_test_wave"), "lucy")["clip"]
    check(c["base"] == "rest" and c["loop"] == "once" and c["blend"] == "override", "a stored clip without the fields keeps base rest / loop once / blend override")


def js_and_probe_wiring() -> None:
    print("runtime wiring")
    from tools import own_clip_probe as probe
    sit = json.loads((ROOT / "config" / "move_bases.json").read_text(encoding="utf-8"))["bases"]["sit"]
    check(probe.base_for(comp_of("a3_seated_wave")) == (sit["pak"], sit["t"]), "the offscreen render draws a seated move over the seated base at its hold frame")
    check(probe.base_for(comp_of("a3_upper_nod_shrug")) == (probe.BASE_CLIP, 0.0), "a standing move is drawn over idle as before")
    check(probe.base_for(comp_of("a3_upper_nod_shrug"), "sit")[0] == sit["pak"], "`over` draws a move over another base")
    own = (ROOT / "frontend/js/vrm/ownClips.js").read_text(encoding="utf-8")
    util = (ROOT / "frontend/js/vrm/clipUtils.js").read_text(encoding="utf-8")
    av = (ROOT / "frontend/js/avatar.js").read_text(encoding="utf-8")
    check("AdditiveAnimationBlendMode" in own and "clip.blendMode)" in util, "the additive flag reaches the three clip and survives the upper-layer copy")
    check("endOwnBaseMove(pose)" in av and "movement.stopUpper(0.3)" in av, "a posture change ends a posture-bound own move (stopUpper, the body's own call)")


def main() -> int:
    bases_are_measured()
    seated_move()
    legs_refused()
    the_hand()
    loop_closes()
    upper_layer()
    old_things_unchanged()
    js_and_probe_wiring()
    shutil.rmtree(TMP, ignore_errors=True)
    if FAILS:
        print(f"\n{len(FAILS)} failure(s):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("\nA3 BASE / LOOP / UPPER TESTI GECTI")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
