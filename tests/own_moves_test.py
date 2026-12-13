"""Her own move library (animation creation, slices S1 + S2): the generated limit / rest / guide files, the clip
validator + compiler (`core/mind/move_clip.py`) and the store (`core/mind/own_moves.py`).
Pure Python: no body, no browser, no model, no network. The store lives under a throw-away JARVIS_DATA_ROOT.

    python tests/own_moves_test.py                  # run
    python tests/own_moves_test.py --regen-fixtures # rewrite tests/fixtures/moves/*.compiled.json from the clips"""
import copy
import json
import math
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_moves_"))
os.environ["JARVIS_DATA_ROOT"] = str(TMP / "root")          # BEFORE any project import: the store must never see data/
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ.pop("JARVIS_LUCY_MOVES_DIR", None)

from core.mind import move_clip as mc, move_pak, own_moves as store  # noqa: E402
from core.mind.move_math import ORDERS, bone_tr, euler_to_quat, qangle, qmul, quat_to_euler  # noqa: E402

PASS = 0
CONFIG = ROOT / "config"
FIX = ROOT / "tests" / "fixtures" / "moves"
FIXTURES = ("own_test_wave", "own_test_nod_shrug", "own_test_bow")


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _load(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def _clip(**over):
    c = {"schema": "lucyclip/1", "id": "own_t", "rev": 1, "title": "Deneme",
         "meaning": {"does": "Başını eğer.", "short": "başını eğer"},
         "duration_s": 1.0, "layer": "upper", "base": "rest",
         "tracks": {"bones": {"head": [{"t": 0.0, "euler_deg": [0, 0, 0]}, {"t": 1.0, "euler_deg": [10, 0, 0]}]}}}
    c.update(over)
    return c


def _frames(comp, bone):
    f = comp["bones"][bone]
    return [tuple(f[i:i + 4]) for i in range(0, len(f), 4)]


def _same_q(a, b, tol=1e-4):
    return qangle(a, b) < tol


def _has(msgs, *words):
    return any(all(w in m for w in words) for m in msgs)


# ----------------------------------------------------------------------------- math conventions

def math_conventions():
    q = euler_to_quat(10, 20, 30)   # three.js Quaternion.setFromEuler(Euler(10deg, 20deg, 30deg, 'XYZ'))
    ref = (0.12767944, 0.14487813, 0.26853582, 0.94371436)
    check(all(abs(a - b) < 1e-6 for a, b in zip(q, ref)), "XYZ Euler -> quaternion matches the three.js value")
    check(_same_q(q, qmul(qmul(euler_to_quat(10, 0, 0), euler_to_quat(0, 20, 0)), euler_to_quat(0, 0, 30)), 1e-6),
          "XYZ = qx * qy * qz")
    for order in ORDERS:
        e = (35.0, -50.0, 120.0) if order[1] != "Y" else (35.0, 50.0, 120.0)
        back = euler_to_quat(*quat_to_euler(euler_to_quat(*e, order=order), order), order=order)
        check(_same_q(back, euler_to_quat(*e, order=order), 1e-7), f"Euler order {order} round trip")
    check(bone_tr("rightUpperArm") == "sağ üst kol" and bone_tr("leftLowerLeg").startswith("sol alt bacak"), "Turkish bone names")
    from core.mind import gesture_catalog
    check(tuple(mc.EMOTIONS) == tuple(gesture_catalog.EMOTIONS), "emotion labels mirror gesture_catalog")


# ----------------------------------------------------------------------------- generated config files

def config_files():
    pk = move_pak.load()
    cur = move_pak.pack_hash()
    rest = json.loads((CONFIG / "move_rest_pose.json").read_text(encoding="utf-8"))
    lim = json.loads((CONFIG / "move_limits.json").read_text(encoding="utf-8"))
    guide = json.loads((CONFIG / "move_pose_guide.json").read_text(encoding="utf-8"))
    for name, d in (("rest", rest), ("limits", lim), ("guide", guide)):
        g = d.get("generated_from", {})
        check(g.get("pak_hash") == cur, f"{name} file is stale: rebuild with python tools/move_guide_build.py")
        check(g.get("clip_count") == len(pk.keys) == 87 and g.get("date"), f"{name} generated_from block")
    # rest pose
    check(len(rest["bones"]) == 52 and all(len(q) == 4 for q in rest["bones"].values()), "rest pose: 52 bones with quaternions")
    check(all(abs(math.sqrt(sum(v * v for v in q)) - 1) < 1e-4 for q in rest["bones"].values()), "rest quaternions are unit length")
    check(0.5 < rest["hips_y"] < 1.2 and abs(rest["hips_height"] - pk.hips_height) < 1e-4, "rest hips height")
    idle0 = pk.clip(move_pak.IDLE_KEY).pose_at(0.0)
    check(all(_same_q(tuple(rest["bones"][b]), q, 1e-4) for b, q in idle0.items()), "rest pose = idle clip at t=0")
    # limits
    check(set(lim["bones"]) == set(rest["bones"]), "limits cover every bone of the pack")
    g = lim["global"]
    check(g["fps"] == 30 and g["max_speed_rad_s"] <= 12 and g["max_file_bytes"] == 65536 and g["max_keys_per_track"] == 400
          and g["max_keys_total"] == 8000 and g["min_duration_s"] == 0.3 and g["max_duration_s"] == 12, "limits: global caps")
    ok = True
    for b, e in lim["bones"].items():
        ok &= e["order"] in ORDERS and e["speed_rad_s"] > 0 and e["tr"] == bone_tr(b)
        for ax in "xyz":
            lo, hi = e["range_deg"][ax]
            ok &= lo < hi and lo - 1 <= e["rest_deg"][ax] <= hi + 1     # the rest pose itself is inside its own range
    check(ok, "limits: every bone has an order, ranges around its rest pose and a speed")
    rl, ll = lim["bones"]["rightLowerArm"], lim["bones"]["leftLowerArm"]
    check(rl["range_deg"]["y"][0] > -40 and rl["range_deg"]["y"][1] > 100, "right elbow bends one way only (+y)")
    check(ll["range_deg"]["y"][1] < 40 and ll["range_deg"]["y"][0] < -100, "left elbow bends one way only (-y)")
    check(lim["bones"]["rightLowerLeg"]["range_deg"]["x"][0] > -30 and lim["bones"]["rightLowerLeg"]["range_deg"]["x"][1] > 100,
          "knee bends one way only")
    check(lim["bones"]["spine"]["speed_rad_s"] < lim["bones"]["rightHand"]["speed_rad_s"], "the spine is slower than the hand")
    check(lim["hips_y"]["range_m"][0] < rest["hips_y"] < lim["hips_y"]["range_m"][1], "hips height range holds the rest height")
    # guide
    main = ("hips", "spine", "chest", "neck", "head", "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand",
            "rightUpperLeg", "rightLowerLeg", "rightFoot", "leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand",
            "leftUpperLeg", "leftLowerLeg", "leftFoot")
    check(all(b in guide["bones"] and guide["bones"][b]["tr"] for b in main), "guide covers the main bones")
    check(guide["euler_order"] == "XYZ" and "XYZ" in guide["how_to_read"], "guide states the Euler order")
    check(all(len([k for k in guide["bones"][b] if k[0] in "xyz"]) >= 4 for b in main), "guide: at least four axis lines per bone")
    gb = guide["bones"]
    check("yana açılır" in gb["rightUpperArm"]["z-"] and "yana açılır" in gb["leftUpperArm"]["z+"], "guide: arm out is z- on the right, z+ on the left")
    check("öne" in gb["rightLowerArm"]["y+"] and "öne" in gb["leftLowerArm"]["y-"], "guide: elbow flexion goes forward")
    check("öne eğilir" in gb["head"]["x+"] and "arkaya" in gb["head"]["x-"], "guide: head x+ nods forward")
    check("kıvrılır" in guide["groups"]["rightIndex"]["z+"] and guide["groups"]["rightIndex"]["bones"][0] == "rightIndexProximal",
          "guide: finger groups curl")
    check(len(guide["lines"]) >= 28 and all(isinstance(s, str) for s in guide["lines"]), "guide: one line per bone / group")
    check(any("başparmak" in s or "thumb" in s.lower() for s in guide["skipped"]), "guide: skipped bones are reported")


# ----------------------------------------------------------------------------- validator: shapes

def shape_rejections():
    r = mc.validate(_clip(), "lucy")
    check(r["ok"] and not r["errors"] and not r["clipped"], "a small valid clip is accepted")
    check(r["clip"]["author"] == "lucy" and r["clip"]["loop"] == "once" and r["clip"]["blend"] == "override", "defaults filled in")

    def bad(label, clip, *words, author="lucy"):
        res = mc.validate(clip, author)
        check(not res["ok"] and res["errors"], f"rejected: {label}")
        if words:
            check(_has(res["errors"], *words), f"error text for {label}: {res['errors']}")
        return res

    bad("schema", _clip(schema="lucyclip/2"), "schema")
    for i in ("Own_x", "own_", "wave", "own_çay", "own_" + "a" * 41):
        bad(f"id {i!r}", _clip(id=i), "id")
    bad("title", _clip(title=""), "title")
    bad("meaning", _clip(meaning={"does": "", "short": "x"}), "meaning.does")
    bad("fit emotion", _clip(meaning={"does": "a", "short": "b", "fit": {"furious": 1}}), "meaning.fit")
    bad("duration low", _clip(duration_s=0.2), "duration_s")
    bad("duration high", _clip(duration_s=13), "duration_s")
    bad("duration nan", _clip(duration_s=float("nan")), "duration_s")
    bad("layer", _clip(layer="lower"), "layer")
    bad("loop", _clip(loop="repeat"), "loop")
    t = copy.deepcopy(_clip())
    t["tracks"]["bones"] = {"tail": [{"t": 0, "euler_deg": [0, 0, 0]}]}
    bad("unknown bone", t, "tail")
    t = _clip()
    t["tracks"]["bones"] = {"rightUpperLeg": [{"t": 0, "euler_deg": [0, 0, 0]}]}
    bad("leg bone in an upper clip", t, "alt beden")
    t = _clip(layer="full")
    t["tracks"]["bones"] = {"rightUpperLeg": [{"t": 0, "euler_deg": [0, 0, 0]}]}
    check(mc.validate(t, "lucy")["ok"], "a leg bone is fine in a full clip")
    t = _clip()
    t["tracks"]["hips_y"] = [{"t": 0, "m": 0.0}]
    bad("hips_y in an upper clip", t, "hips_y")
    for label, keys, word in (
            ("times not increasing", [{"t": 0.5, "euler_deg": [0, 0, 0]}, {"t": 0.5, "euler_deg": [1, 0, 0]}], "artarak"),
            ("time past the end", [{"t": 0, "euler_deg": [0, 0, 0]}, {"t": 1.5, "euler_deg": [1, 0, 0]}], "dışında"),
            ("negative time", [{"t": -0.1, "euler_deg": [0, 0, 0]}], "dışında"),
            ("euler length", [{"t": 0, "euler_deg": [0, 0]}], "euler_deg"),
            ("euler nan", [{"t": 0, "euler_deg": [0, float("inf"), 0]}], "euler_deg"),
            ("euler huge", [{"t": 0, "euler_deg": [0, 400, 0]}], "±360"),
            ("quat zero", [{"t": 0, "quat": [0, 0, 0, 0]}], "quat"),
            ("both forms", [{"t": 0, "euler_deg": [0, 0, 0], "quat": [0, 0, 0, 1]}], "tam olarak"),
            ("neither form", [{"t": 0}], "tam olarak"),
            ("ease", [{"t": 0, "euler_deg": [0, 0, 0], "ease": "bounce"}], "ease"),
            ("empty", [], "boş"),
            ("401 keys", [{"t": i * 0.002, "euler_deg": [0, 0, 0]} for i in range(401)], "400")):
        t = _clip()
        t["tracks"]["bones"] = {"head": keys}
        bad(label, t, word)
    t = _clip()
    t["tracks"]["expr"] = {"aa": [{"t": 0, "w": 1}]}
    bad("mouth viseme", t, "ağız")
    t["tracks"]["expr"] = {"grin": [{"t": 0, "w": 1}]}
    bad("unknown expression", t, "grin")
    big = _clip()
    for bone in ("head", "neck", "chest", "spine", "upperChest"):
        big["tracks"]["bones"][bone] = [{"t": i * 0.0025, "euler_deg": [0, 0, 0], "ease": "smooth"} for i in range(400)]
    bad("file over 64 KB", big, "büyük")
    bad("not a dict", ["x"], "nesne")
    bad("unknown author", _clip(), "yazar", author="stranger")
    bad("empty clip", _clip(tracks={"bones": {}}), "boş")


# ----------------------------------------------------------------------------- validator: limits and speed

def limits_and_speed():
    t = _clip()
    t["tracks"]["bones"] = {"rightLowerArm": [{"t": 0, "euler_deg": [0, 0, 0]}, {"t": 1.0, "euler_deg": [0, -100, 0]}]}
    r = mc.validate(t, "lucy")
    check(r["ok"] and len(r["clipped"]) == 1, "an out-of-range elbow key is clamped, not rejected")
    note = r["clipped"][0]
    check("sağ ön kol" in note and "1 sn" in note and "aralığı aşıyordu" in note and "kırpıldı" in note, f"Turkish clamp note: {note}")
    k = r["clip"]["tracks"]["bones"]["rightLowerArm"][1]
    key = k.get("euler_deg") or k["quat"]
    check(key != [0, -100, 0], "the clamped key was rewritten")
    lim = mc.limits()["bones"]["rightLowerArm"]["range_deg"]["y"]
    comp = mc.compile(r["clip"])
    last = _frames(comp, "rightLowerArm")[-1]
    ex = mc._decompose("rightLowerArm", last)
    check(abs(ex["y"] - lim[0]) < 0.6, f"the clamped pose sits on the limit ({ex['y']:.1f} vs {lim[0]})")
    check(t["tracks"]["bones"]["rightLowerArm"][1]["euler_deg"] == [0, -100, 0], "the caller's clip is not mutated")
    ri = mc.validate(t, "import")
    check(not ri["ok"] and _has(ri["errors"], "kırpılmaz") and not ri["clipped"], "import: rejected where a Lucy clip is clamped")
    check(ri["clip"]["tracks"]["bones"]["rightLowerArm"][1]["euler_deg"] == [0, -100, 0], "import: nothing clamped")
    ok = _clip()
    ok["tracks"]["bones"] = {"rightLowerArm": [{"t": 0, "euler_deg": [0, 0, 0]}, {"t": 1.0, "euler_deg": [0, 90, 0]}]}
    check(mc.validate(ok, "import")["ok"], "import: a clip inside the limits is accepted")
    # too fast: 110 degrees in 0.15 s
    f = _clip(duration_s=0.5)
    f["tracks"]["bones"] = {"rightUpperArm": [{"t": 0, "euler_deg": [0, 0, 0], "ease": "linear"},
                                              {"t": 0.15, "euler_deg": [0, 0, -110], "ease": "linear"}]}
    for who in ("lucy", "import"):
        r = mc.validate(f, who)
        check(not r["ok"] and _has(r["errors"], "sağ üst kol", "rad/s", "yavaşlat"), f"too fast is flagged ({who}): {r['errors']}")
    f["tracks"]["bones"]["rightUpperArm"][1]["t"] = 0.5
    check(mc.validate(f, "lucy")["ok"], "the same move over 0.5 s is fine")
    # a snap made with a hold step
    h = _clip(duration_s=1.0)
    h["tracks"]["bones"] = {"head": [{"t": 0, "euler_deg": [0, 0, 0], "ease": "hold"}, {"t": 0.5, "euler_deg": [0, 60, 0], "ease": "smooth"},
                                     {"t": 1.0, "euler_deg": [0, 60, 0]}]}
    check(not mc.validate(h, "lucy")["ok"], "a hold step that snaps 60 degrees is flagged")
    # expression weight and hips height clamps
    e = _clip()
    e["tracks"]["expr"] = {"happy": [{"t": 0, "w": 0}, {"t": 0.5, "w": 1.6}]}
    r = mc.validate(e, "lucy")
    check(r["ok"] and r["clip"]["tracks"]["expr"]["happy"][1]["w"] == 1 and _has(r["clipped"], "ifade happy"), "expression weight clamped to 1 with a note")
    check(not mc.validate(e, "import")["ok"], "import: expression weight not clamped")
    d = _clip(layer="full")
    d["tracks"]["hips_y"] = [{"t": 0, "m": 0}, {"t": 1.0, "m": -0.9}]
    r = mc.validate(d, "lucy")
    check(not r["ok"] or r["clipped"], "a hips drop below the floor is clamped or flagged")


# ----------------------------------------------------------------------------- compile

def compile_checks():
    c = _load("own_test_wave")
    r = mc.validate(c, "lucy")
    check(r["ok"] and not r["clipped"], f"wave fixture is valid without clamping: {r['errors']} {r['clipped']}")
    comp = mc.compile(r["clip"])
    check(set(comp) == {"id", "rev", "duration_s", "fps", "layer", "bones", "hips_y", "expr"}, "compiled form has exactly the contract keys")
    n = round(c["duration_s"] * 30) + 1
    check(comp["fps"] == 30 and comp["duration_s"] == c["duration_s"] and comp["id"] == c["id"] and comp["layer"] == "upper", "compiled header")
    check(all(len(v) == 4 * n for v in comp["bones"].values()), "frame count = duration x 30 + 1")
    check(set(comp["bones"]) == {"rightUpperArm", "rightLowerArm", "head"} and comp["hips_y"] is None, "only the bones the clip touches")
    check(all(abs(math.sqrt(sum(v * v for v in q)) - 1) < 1e-5 for fr in comp["bones"] for q in _frames(comp, fr)), "unit quaternions")
    rest = {b: tuple(q) for b, q in mc.rest()["bones"].items()}
    ua = _frames(comp, "rightUpperArm")
    check(_same_q(ua[0], rest["rightUpperArm"]) and _same_q(ua[-1], rest["rightUpperArm"]), "first and last frame equal the rest keys")
    want = qmul(rest["rightUpperArm"], euler_to_quat(0, 40, -90))
    check(_same_q(ua[60], want), "the frame at a key time equals base x delta")
    check(all(qangle(a, b) < 0.5 for a, b in zip(ua, ua[1:])), "no jump between frames")
    check(len(comp["expr"]["happy"]) == n and comp["expr"]["happy"][0] == 0 and abs(comp["expr"]["happy"][60] - 0.8) < 1e-6, "expression track sampled")
    # the wave swings the forearm: its flexion moves between the three beats
    la = [mc._decompose("rightLowerArm", q)["y"] for q in _frames(comp, "rightLowerArm")]
    check(max(la) > 95 and min(la[20:55]) < 60, "the forearm waves")
    # sign continuity (no hemisphere flips) on a 340 degree move
    big = _clip(duration_s=3.0, layer="full")
    big["tracks"]["bones"] = {"hips": [{"t": 0, "euler_deg": [0, 0, 0]}, {"t": 1.5, "euler_deg": [0, 0, 0]}, {"t": 3.0, "euler_deg": [0, 90, 0]}]}
    comp2 = mc.compile(big)
    hq = _frames(comp2, "hips")
    check(all(sum(a * b for a, b in zip(p, q)) >= 0 for p, q in zip(hq, hq[1:])), "successive frames share a hemisphere")
    # non-multiple duration: the last frame lands on the last key
    odd = _clip(duration_s=0.35)
    odd["tracks"]["bones"]["head"][1]["t"] = 0.35
    co = mc.compile(odd)
    check(len(co["bones"]["head"]) == 4 * 12 and abs(co["duration_s"] - 11 / 30) < 1e-6, "0.35 s -> 12 frames")
    check(_same_q(_frames(co, "head")[-1], qmul(rest["head"], euler_to_quat(10, 0, 0))), "the last frame is the last key")
    # quat keys
    q = _clip()
    q["tracks"]["bones"]["head"][1] = {"t": 1.0, "quat": list(euler_to_quat(10, 0, 0))}
    check(_same_q(_frames(mc.compile(q), "head")[-1], qmul(rest["head"], euler_to_quat(10, 0, 0))), "quat keys equal the same euler key")
    try:
        mc.compile(_clip(id="bad"))
        check(False, "compile refuses an invalid clip")
    except ValueError:
        check(True, "compile refuses an invalid clip")


def easing_checks():
    rest_head = tuple(mc.rest()["bones"]["head"])
    want = {"linear": 5.0, "smooth": 5.0, "in": 2.5, "out": 7.5, "hold": 0.0}
    for kind, deg in want.items():
        c = _clip()
        c["tracks"]["bones"]["head"] = [{"t": 0, "euler_deg": [0, 0, 0], "ease": kind}, {"t": 1.0, "euler_deg": [0, 0, 10]}]
        comp = mc.compile(c)
        fr = _frames(comp, "head")
        mid = math.degrees(qangle(rest_head, fr[15]))
        check(abs(mid - deg) < 0.2, f"ease {kind}: halfway angle {mid:.2f} vs {deg}")
        if kind == "smooth":
            check(math.degrees(qangle(rest_head, fr[3])) < 0.8, "smooth starts slowly")
        if kind == "hold":
            check(math.degrees(qangle(rest_head, fr[29])) < 1e-3 and math.degrees(qangle(rest_head, fr[30])) > 9.9, "hold steps at the next key")
    # slerp is a real rotation interpolation: halfway between 0 and 120 degrees about z is 60 degrees
    c = _clip(duration_s=1.0)
    c["tracks"]["bones"]["head"] = [{"t": 0, "euler_deg": [0, 0, 0], "ease": "linear"}, {"t": 1.0, "euler_deg": [0, 0, 120]}]
    fr = _frames(mc.compile(c), "head")
    check(abs(math.degrees(qangle(rest_head, fr[15])) - 60.0) < 0.2, "quaternion slerp (halfway = 60 degrees)")


def source_and_base():
    pk = move_pak.load()
    idle = pk.clip(move_pak.IDLE_KEY)
    c = _clip(duration_s=1.0, source={"pak": move_pak.IDLE_KEY, "start": 1.0, "end": 3.0, "speed": 1.0})
    c["tracks"] = {"bones": {}}
    r = mc.validate(c, "lucy")
    check(r["ok"], f"a source-only clip is valid: {r['errors']}")
    comp = mc.compile(c)
    check("rightUpperArm" in comp["bones"] and "hips" not in comp["bones"] and "rightUpperLeg" not in comp["bones"],
          "an upper source clip drops the lower body")
    ua = _frames(comp, "rightUpperArm")
    check(_same_q(ua[0], idle.bone_quat("rightUpperArm", 1.0)) and _same_q(ua[15], idle.bone_quat("rightUpperArm", 1.5)), "source trim: start offset")
    c2 = copy.deepcopy(c)
    c2["source"]["speed"] = 2.0
    ua2 = _frames(mc.compile(c2), "rightUpperArm")
    check(_same_q(ua2[15], idle.bone_quat("rightUpperArm", 2.0)), "source speed 2x re-times the pack clip")
    c3 = copy.deepcopy(c)
    c3["source"].update({"start": 1.0, "end": 1.4})
    ua3 = _frames(mc.compile(c3), "rightUpperArm")
    check(_same_q(ua3[-1], idle.bone_quat("rightUpperArm", 1.4)), "source end clamps (the last pose holds)")
    c4 = copy.deepcopy(c)
    c4["tracks"] = {"bones": {"head": [{"t": 0, "euler_deg": [0, 0, 8]}, {"t": 1.0, "euler_deg": [0, 0, 8]}]}}
    h = _frames(mc.compile(c4), "head")
    check(_same_q(h[10], qmul(idle.bone_quat("head", 1.0 + 10 / 30), euler_to_quat(0, 0, 8))), "delta keys ride on top of the source clip")
    c5 = copy.deepcopy(c)
    c5["layer"] = "full"
    comp5 = mc.compile(c5)
    check("hips" in comp5["bones"] and comp5["hips_y"] and abs(comp5["hips_y"][0] - idle.hips_y_at(1.0)) < 1e-4, "a full source clip carries hips and hips_y")
    for label, bad in (("unknown pak clip", {"pak": "nope.vrma"}), ("start >= end", {"pak": move_pak.IDLE_KEY, "start": 2, "end": 1}),
                       ("speed out of range", {"pak": move_pak.IDLE_KEY, "speed": 9})):
        b = copy.deepcopy(c)
        b["source"] = bad
        check(not mc.validate(b, "lucy")["ok"], f"source rejected: {label}")
    fast = _clip(duration_s=1.0, source={"pak": move_pak.IDLE_KEY, "start": 0.0, "end": 8.0, "speed": 3.0})
    fast["tracks"] = {"bones": {}}
    check(mc.validate(fast, "lucy")["ok"] in (True, False), "a fast re-time is judged by the speed check (no crash)")
    # base from a pak key
    key = f"{move_pak.IDLE_KEY}@2.0"
    b = _clip(base=key)
    b["tracks"]["bones"] = {"rightUpperArm": [{"t": 0, "euler_deg": [0, 0, 0]}, {"t": 1.0, "euler_deg": [0, 0, 0]}]}
    check(mc.validate(b, "lucy")["ok"], "base from a pak key is accepted")
    fr = _frames(mc.compile(b), "rightUpperArm")
    check(_same_q(fr[0], idle.bone_quat("rightUpperArm", 2.0)), "base \"<pak key>@<t>\": the pose of that clip at that time")
    for bad_base in ("nope.vrma@1", f"{move_pak.IDLE_KEY}@99", f"{move_pak.IDLE_KEY}@x", "somewhere"):
        bb = _clip(base=bad_base)
        check(not mc.validate(bb, "lucy")["ok"], f"base rejected: {bad_base}")
    # hips_y on top of the rest height
    f = _clip(duration_s=1.0, layer="full")
    f["tracks"] = {"bones": {}, "hips_y": [{"t": 0, "m": 0}, {"t": 0.5, "m": -0.03}, {"t": 1.0, "m": 0}]}
    comp = mc.compile(f)
    y0 = mc.rest()["hips_y"]
    check(abs(comp["hips_y"][0] - y0) < 1e-4 and abs(comp["hips_y"][15] - (y0 - 0.03)) < 1e-4 and comp["bones"] == {}, "hips_y is absolute (rest height + delta)")


def fixtures():
    for name in FIXTURES:
        c = _load(name)
        r = mc.validate(c, c["author"])
        check(r["ok"] and not r["clipped"] and not r["errors"], f"{name} passes validate without clamping: {r['errors']} {r['clipped']}")
        comp = mc.compile(c)
        saved = json.loads((FIX / f"{name}.compiled.json").read_text(encoding="utf-8"))
        same = (saved["id"] == comp["id"] and saved["duration_s"] == comp["duration_s"] and saved["layer"] == comp["layer"]
                and set(saved["bones"]) == set(comp["bones"])
                and all(max(abs(a - b) for a, b in zip(saved["bones"][k], comp["bones"][k])) < 1e-5 for k in comp["bones"])
                and (saved["hips_y"] is None) == (comp["hips_y"] is None) and saved["expr"].keys() == comp["expr"].keys())
        check(same, f"{name}.compiled.json matches the compiler (run --regen-fixtures)")
    wave, shrug, bow = _load(FIXTURES[0]), _load(FIXTURES[1]), _load(FIXTURES[2])
    check(wave["layer"] == "upper" and wave["duration_s"] == 2.5 and "happy" in wave["tracks"]["expr"], "wave fixture: upper, 2.5 s, happy expr")
    check(shrug["layer"] == "upper" and shrug["duration_s"] == 2.0 and bow["layer"] == "full" and bow["duration_s"] == 3.0, "fixture layers and lengths")
    check(mc.compile(bow)["hips_y"] is not None and mc.compile(shrug)["hips_y"] is None, "only the bow moves the hips")


# ----------------------------------------------------------------------------- store

def store_checks():
    check(str(store.root()).startswith(str(TMP)), "isolation: the store lives under the temp JARVIS_DATA_ROOT")
    c = _load("own_test_wave")
    check(store.list() == [] and store.get("own_test_wave") is None and store.compiled("own_test_wave") is None, "an empty library")
    bad = copy.deepcopy(c)
    bad["tracks"]["bones"]["nope"] = [{"t": 0, "euler_deg": [0, 0, 0]}]
    r = store.save_draft(bad, "lucy")
    check(not r["ok"] and r["rev"] is None and store.draft("own_test_wave") is None and not any(store.root().glob("_draft/*")), "an invalid clip is not stored")
    r = store.save_draft(c, "lucy")
    check(r["ok"] and r["rev"] == 1 and store.draft("own_test_wave")["rev"] == 1, "save_draft stores the draft as rev 1")
    check(store.get("own_test_wave") is None and store.list()[0]["kept"] is False, "a draft is not kept yet")
    check(store.get("own_test_wave", 1)["rev"] == 1 and store.compiled("own_test_wave", 1)["id"] == "own_test_wave", "a draft can be tried by its rev")
    check(store.compiled("own_test_wave", 2) is None, "an unknown rev compiles to None")
    k = store.keep("own_test_wave")
    check(k["ok"] and k["rev"] == 1 and store.draft("own_test_wave") is None, "keep promotes the draft")
    root = store.root()
    check((root / "own_test_wave.json").exists() and (root / "own_test_wave.r1.json").exists(), "latest copy and revision file written")
    check(not store.keep("own_test_wave")["ok"] and not store.keep("own_nothing")["ok"] and not store.keep("Bad Id")["ok"], "keep without a draft is refused")
    rows = store.list()
    check(len(rows) == 1 and rows[0]["kept"] and rows[0]["rev"] == 1 and rows[0]["meaning"]["short"] and rows[0]["layer"] == "upper"
          and rows[0]["author"] == "lucy" and rows[0]["duration_s"] == 2.5, f"list row: {rows}")
    # revisions
    c2 = copy.deepcopy(c)
    c2["title"] = "Test selamı v2"
    c2["tracks"]["bones"]["head"][1]["euler_deg"] = [0, 0, 9]
    r2 = store.save_draft(c2, "eray")
    check(r2["ok"] and r2["rev"] == 2, "a new draft of a kept move gets the next revision")
    check(store.get("own_test_wave")["rev"] == 1 and store.list()[0]["has_draft"], "the latest kept stays r1 until keep")
    c3 = copy.deepcopy(c2)
    c3["title"] = "Test selamı v3"
    r3 = store.save_draft(c3, "eray")
    check(r3["rev"] == 3 and store.draft("own_test_wave")["title"] == "Test selamı v3", "re-saving the draft bumps the revision (never reused)")
    check(store.compiled("own_test_wave", 2) is None, "the replaced draft's rev is gone")
    k = store.keep("own_test_wave")
    check(k["rev"] == 3 and store.get("own_test_wave")["rev"] == 3 and store.get("own_test_wave", 1)["title"] == "Test selamı", "keep r3; r1 stays in the history")
    check(sorted(p.name for p in root.glob("own_test_wave*.json")) == ["own_test_wave.json", "own_test_wave.r1.json", "own_test_wave.r3.json"], "history files")
    check(store.get("own_test_wave")["author"] == "eray", "the author of a revision is the caller's")
    a, b = store.compiled("own_test_wave"), store.compiled("own_test_wave", 3)
    check(a is b and store.compiled("own_test_wave", 1) is not a and store.compiled("own_test_wave", 1)["rev"] == 1, "compiled is cached by id + rev")
    # a second move; list order and rows
    s = _load("own_test_nod_shrug")
    check(store.save_draft(s, "lucy")["ok"] and store.keep("own_test_nod_shrug")["ok"], "second move kept")
    check([r["id"] for r in store.list()] == ["own_test_nod_shrug", "own_test_wave"], "list: one row per move")
    # delete / trash / restore
    d = store.delete("own_test_wave")
    check(d["ok"] and store.get("own_test_wave") is None and store.compiled("own_test_wave") is None, "delete hides the move")
    check(not list(root.glob("own_test_wave*.json")) and list((root / "_trash").glob("own_test_wave__*")), "delete moves the files to _trash")
    check([r["id"] for r in store.list()] == ["own_test_nod_shrug"] and not store.delete("own_test_wave")["ok"], "deleted moves leave the list; deleting twice is refused")
    newer = store.save_draft(c, "lucy")
    check(newer["rev"] == 4, "a new move with a trashed id never reuses a revision")
    rs = store.restore("own_test_wave")
    check(rs["ok"] and store.get("own_test_wave")["rev"] == 3 and store.get("own_test_wave", 1) is not None, "restore brings back the kept files")
    check(store.draft("own_test_wave")["rev"] == 4 and not store.restore("own_test_wave")["ok"], "...next to the newer draft; the trash is empty now")
    store.delete("own_test_wave")                    # kept files + the draft go to the trash together
    store.save_draft(c, "lucy")                      # a new draft with the same id: its file would be overwritten
    again = store.restore("own_test_wave")
    check(not again["ok"] and "şu an var" in again["errors"][0], "restore is refused when a file would be overwritten")
    store.delete("own_test_wave")                    # the new draft alone -> a second trash entry
    check(store.restore("own_test_wave")["ok"] and store.get("own_test_wave")["rev"] == 3 and store.draft("own_test_wave")["rev"] == 4,
          "restore prefers the trashed move that has kept files")
    check(not store.restore("own_missing")["ok"] and not store.delete("not an id")["ok"], "restore/delete of nothing are refused")
    # concurrency: eight writers, distinct ids, same store
    errs = []

    def work(i):
        try:
            cl = copy.deepcopy(c)
            cl["id"] = f"own_t{i}"
            ok = store.save_draft(cl, "lucy")["ok"] and store.keep(f"own_t{i}")["ok"]
            if not ok:
                errs.append(i)
        except Exception as e:   # noqa: BLE001 - any error in a thread is the failure being tested for
            errs.append(repr(e))
    ts = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    check(not errs and len([r for r in store.list() if r["id"].startswith("own_t")]) >= 8, f"concurrent writers: {errs}")
    same = [threading.Thread(target=lambda: store.save_draft(c, "lucy")) for _ in range(6)]
    [t.start() for t in same]
    [t.join() for t in same]
    check(store.draft("own_test_wave")["rev"] >= 5 and json.loads((root / "_draft" / "own_test_wave.json").read_text(encoding="utf-8")), "same-id writers leave a readable draft")
    real = ROOT / "data" / "lucy_moves"
    check(not real.exists() or not any(real.glob("own_t*")), "nothing landed in the real data/ folder")


def regen():
    for name in FIXTURES:
        c = _load(name)
        comp = mc.compile(c)
        (FIX / f"{name}.compiled.json").write_text(json.dumps(comp, separators=(",", ":")) + "\n", encoding="utf-8")
        print("wrote", name)


def main():
    if "--regen-fixtures" in sys.argv:
        regen()
        return
    math_conventions()
    config_files()
    shape_rejections()
    limits_and_speed()
    compile_checks()
    easing_checks()
    source_and_base()
    fixtures()
    store_checks()
    print(f"HAREKET KUTUPHANESI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
