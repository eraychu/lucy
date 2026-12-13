"""own_clip_probe: headless check of Lucy's OWN moves (LucyClip runtime, slice S3) and of the honest `action_done`.

Headless Chromium (Playwright) against a tree's own `frontend/`, served by the same tiny static server as
`tools/anim_probe.py` (127.0.0.1:8767 by default, never Lucy's 8765). Lucy herself is not started.

Part A, render (`frontend/tools/clip_render.html`): a compiled move is shown over the idle pak pose. Checks: the
  rendered bone rotations equal the compiled values (the arm is where the clip says), no T-pose frame, no bone turns
  faster than 12 rad/s between frames, the hand really travels. Writes a contact sheet PNG.
Part B, app (`/`, the real avatar with a fake WebSocket and the compiled-move endpoint stubbed by the probe): plays an
  own move (layer upper and full, fetched through `lucyclip:<id>@<rev>`), two pak gestures, and the failure cases;
  every `action_done` the page would send is recorded. Checks the exact message of each case, exactly one done per
  action, the hand moving on the live body, the expression track, and no page error.

Usage:
    python tools/own_clip_probe.py --out-dir <dir>                  # both parts
    python tools/own_clip_probe.py --out-dir <dir> --part render    # A only
    python tools/own_clip_probe.py --fixture tests/fixtures/moves/own_test_wave.compiled.json
The compiled fixture is the one S1+S2 write (`tests/fixtures/moves/own_test_wave.compiled.json`) when it exists,
otherwise a right-arm wave generated here.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import math
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.anim_probe import default_model, make_server, quat_angle  # noqa: E402

SHARED_FIXTURE = ROOT / "tests" / "fixtures" / "moves" / "own_test_wave.compiled.json"
SHARED_SOURCE = ROOT / "tests" / "fixtures" / "moves" / "own_test_wave.json"
BASE_CLIP = "animations/vrma_gen/mixamo/Idle.vrma"
SNAP_RAD_S = 12.0
FPS = 30
HIPS_REF_M = 0.89724          # the pak reference model's standing hips height (config/move_pose_guide.json rest)
SHEET_FRAMES = 8
MIN_HAND_TRAVEL_M = 0.25      # default; a wave raises the hand by well over this (--min-travel for other moves)
MIN_STRONG_PLAYED_S = 1.5
CHECK_BONES = ("hips", "spine", "chest", "upperChest", "neck", "head", "leftShoulder", "rightShoulder",
               "leftUpperArm", "rightUpperArm", "leftLowerArm", "rightLowerArm", "leftHand", "rightHand")

# ----------------------------------------------------------------- fixture (pure)


def _qz(deg: float) -> list[float]:
    """Quaternion [x, y, z, w] for a rotation about z (degrees)."""
    h = math.radians(deg) / 2
    return [0.0, 0.0, math.sin(h), math.cos(h)]


def _smooth(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def make_fixture(rev: int = 1) -> dict:
    """A 2 s right-arm wave in the compiled form (rise 0.6 s, wave 0.7 s, lower 0.4 s, 0.3 s still). VRM normalized
    space faces +z and the right arm points -x at rest, so a rotation about +z by +90 deg lowers it to the body and
    -90 deg raises it overhead. Absolute poses, as the compiler emits them: arm down -> up, forearm waves, arm back
    down; a 2 cm hips dip (the upper layer drops hips; the full-layer run plays it); a smile (happy) over the span."""
    dur, n = 2.0, int(2.0 * FPS) + 1
    upper, lower, hand, hips, happy = [], [], [], [], []
    for i in range(n):
        t = i / FPS
        if t < 0.6:
            a = 65.0 + (-70.0 - 65.0) * _smooth(t / 0.6)
            w = 0.0
        elif t < 1.3:
            a = -70.0
            w = 25.0 * math.sin(2 * math.pi * (2.0 / 0.7) * (t - 0.6))   # two waves in 0.7 s
        else:   # back down by 1.7 s: the last 0.3 s is the runtime's own fade-out, a move should be calm there
            a = -70.0 + (65.0 + 70.0) * _smooth((t - 1.3) / 0.4)
            w = 0.0
        upper += _qz(a)
        lower += _qz(w)
        hand += _qz(0.0)
        hips.append(HIPS_REF_M - 0.02 * math.sin(math.pi * t / dur))   # absolute, pak reference metres
        happy.append(0.6 * min(_smooth(t / 0.4), _smooth((dur - t) / 0.4)))
    return {"id": "own_probe_wave", "rev": rev, "duration_s": dur, "fps": FPS, "layer": "upper",
            "bones": {"rightUpperArm": upper, "rightLowerArm": lower, "rightHand": hand},
            "hips_y": hips, "expr": {"happy": happy}}


def load_fixture(path: str | None) -> tuple[dict, str]:
    """--fixture (a compiled .json, or a lucyclip source .json: compiled here by core.mind.move_clip), else the shared
    compiled fixture, else the shared lucyclip source compiled here, else a generated wave."""
    cands = [Path(path)] if path else [SHARED_FIXTURE, SHARED_SOURCE]
    for p in cands:
        if not p.is_file():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("schema") == "lucyclip/1":
            from core.mind import move_clip
            v = move_clip.validate(d, d.get("author", "lucy"))
            if not v.get("ok"):
                raise SystemExit(f"fixture {p} does not validate: {v.get('errors')}")
            return move_clip.compile(v["clip"]), f"{p} (compiled by core.mind.move_clip)"
        return d, str(p)
    return make_fixture(), "generated (own_clip_probe.make_fixture)"


# ----------------------------------------------------------------- metrics (pure)


def expected_local(compiled: dict, bone: str, frame: int, mirror: bool) -> list[float]:
    a = compiled["bones"][bone]
    x, y, z, w = a[frame * 4: frame * 4 + 4]
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    return [-x if mirror else x, y, -z if mirror else z, w]


def hand_travel(frames: list[dict], bone: str) -> float:
    ys = [f["p"][bone][1] for f in frames if bone in f["p"]]
    xs = [f["p"][bone] for f in frames if bone in f["p"]]
    if not ys:
        return 0.0
    return max(math.dist(a, b) for a in xs for b in xs)


def snap_stats(frames: list[dict], bones=CHECK_BONES, limit=SNAP_RAD_S) -> dict:
    """Peak per-bone angular speed (rad/s) between consecutive samples, and how many exceed `limit`."""
    peak, worst, n = {}, ("", 0.0), 0
    for a, b in zip(frames, frames[1:]):
        dt = b["t"] - a["t"]
        if dt <= 0:
            continue
        for bone in bones:
            if bone in a["q"] and bone in b["q"]:
                v = quat_angle(a["q"][bone], b["q"][bone]) / dt
                peak[bone] = max(peak.get(bone, 0.0), v)
                if v > limit:
                    n += 1
                if v > worst[1]:
                    worst = (bone, v)
    return {"snaps": n, "peak_rad_s": round(worst[1], 2), "peak_bone": worst[0],
            "per_bone": {k: round(v, 2) for k, v in sorted(peak.items(), key=lambda kv: -kv[1])[:5]}}


def tpose_frames(frames: list[dict]) -> int:
    """Frames with both hands at shoulder height and far to the sides (the rest pose showing through)."""
    n = 0
    for f in frames:
        p = f["p"]
        if not all(k in p for k in ("leftHand", "rightHand", "leftShoulder", "rightShoulder", "hips")):
            continue
        ok = True
        for s in ("left", "right"):
            h, sh, hp = p[s + "Hand"], p[s + "Shoulder"], p["hips"]
            if abs(h[1] - sh[1]) > 0.12 or abs(h[0] - hp[0]) < 0.45:
                ok = False
        n += 1 if ok else 0
    return n


def grade_done_messages(sent: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for m in sent:
        if m.get("type") == "action_done":
            out.setdefault(str(m.get("id")), []).append(m)
    return out



TRACKER_JS = r"""
async () => {
  const { createActionTracker } = await import('/static/js/vrm/ownClips.js');
  const sm = (u) => { u = Math.max(0, Math.min(1, u)); return u * u * (3 - 2 * u); };
  // A fake MovementController handle: the weight follows the controller's own envelope (fade-in, fade-out from
  // `dur - out`), scaled by `level`; the controller releases the handle `out` before the end (or at `cutAt`).
  function sim(kind, dur, { level = 1, cutAt = null, never = false, secs = null } = {}) {
    const key = kind === 'upper' ? '_upperAction' : '_external';
    const mv = { _external: null, _upperAction: null, externalFadeDuration: 0.5, _externalBack: 0.3 };
    const inn = kind === 'upper' ? Math.min(0.3, dur / 3) : 0.5, out = kind === 'upper' ? Math.min(0.3, dur / 3) : 0.3;
    const a = { time: 0, enabled: true, w: 0, live: true, isScheduled() { return this.live; },
                getEffectiveWeight() { return this.w; }, getClip: () => ({ duration: dur }) };
    const res = [];
    const tr = createActionTracker(mv, (id, ev) => res.push(ev));
    const e = tr.begin('x', kind, { fade: 0.3 });
    tr.attach(e, new Promise(() => {}));
    const dt = 1 / 60;
    let t = 0, relAt = null;
    for (let i = 0; i < 60 * (secs || dur + 3); i++) {
      if (!never && i === 3) mv[key] = a;
      if (a.live && mv[key] === a || relAt !== null) {
        t += dt; a.time = Math.min(t, dur);
        if (relAt === null && (dur - t <= out || (cutAt !== null && t >= cutAt))) { mv[key] = null; relAt = t; }
        const down = relAt === null ? 1 : 1 - sm((t - relAt) / out);
        a.w = level * Math.min(sm(t / inn), relAt === null ? 1 : down);
        if (relAt !== null && t - relAt >= out) { a.live = false; a.time = 0; a.w = 0; }
      }
      tr.tick(dt);
    }
    return res.length === 1 ? { ok: res[0].ok, reason: res[0].reason, aborted: res[0].aborted, ratio: res[0].detail.ratio,
                                played_s: res[0].played_s } : { count: res.length };
  }
  return {
    full_normal: sim('full', 2.0), upper_normal: sim('upper', 2.0), full_short: sim('full', 0.8), upper_short: sim('upper', 0.5),
    full_weak: sim('full', 2.0, { level: 0.4 }), upper_weak: sim('upper', 2.0, { level: 0.45 }),
    full_cut: sim('full', 2.0, { cutAt: 0.7 }), upper_cut: sim('upper', 2.0, { cutAt: 0.7 }),
    never_started: sim('full', 2.0, { never: true, secs: 10 }),
  };
}
"""


def grade_tracker(t: dict) -> dict:
    ok_ = lambda r: r.get("ok") is True and r.get("reason") == "" and r.get("aborted") is False  # noqa: E731
    checks = {
        "normal full/upper play: ok": ok_(t["full_normal"]) and ok_(t["upper_normal"]),
        "short clips (0.8 s full, 0.5 s upper): ok": ok_(t["full_short"]) and ok_(t["upper_short"]),
        "weight stuck under 0.5: ok:false reason=weak": all(
            t[k].get("ok") is False and t[k].get("reason") == "weak" for k in ("full_weak", "upper_weak")),
        "cut mid-clip: ok:false aborted interrupted": all(
            t[k].get("ok") is False and t[k].get("aborted") is True and t[k].get("reason") == "interrupted"
            for k in ("full_cut", "upper_cut")),
        "never the active one-shot: ok:false not_started": (
            t["never_started"].get("ok") is False and t["never_started"].get("reason") == "not_started"),
    }
    return {"checks": checks, "ok": all(checks.values()), "cases": t}


# ----------------------------------------------------------------- Part A: render


def run_render(page, port: int, compiled: dict, out_dir: Path, errors: list[str], min_travel: float = MIN_HAND_TRAVEL_M,
               sheet_name: str = "own_clip_sheet.png") -> dict:
    page.goto(f"http://127.0.0.1:{port}/static/tools/clip_render.html", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_function("window.__clip && window.__clip.ready", timeout=60000)
    url = f"lucyclip-inline:{compiled['id']}@{compiled.get('rev', 0)}"
    page.evaluate("([u, c]) => window.__clip.registerInline(u, c)", [url, compiled])
    base_key, base_t0 = base_for(compiled)
    r = page.evaluate("([u, b, t0]) => window.__clip.load(u, { base: b, baseT0: t0 })", [url, base_key, base_t0])
    if not r.get("ok"):
        return {"ok": False, "error": r.get("error")}
    n = max(2, round(compiled["duration_s"] * FPS) + 1)
    bones = sorted(set(CHECK_BONES) | set(compiled["bones"]))
    s = page.evaluate("([n, b]) => window.__clip.sample(n, b)", [n, bones])
    frames, mirror = s["frames"], s["mirror"]

    # 1) rendered local rotation == compiled value, for every driven bone, at a few frames
    worst_err = 0.0
    for bone in compiled["bones"]:
        for fi in (0, n // 4, n // 2, (3 * n) // 4, n - 2):
            exp = expected_local(compiled, bone, fi, mirror)
            got = s["frames"][fi]["q"].get(bone)
            if got is not None:
                worst_err = max(worst_err, quat_angle(exp, got))
    # 2) the hand travels
    driven_hands = [b for b in ("leftHand", "rightHand") if b in frames[0]["p"]]
    travel = {b: round(hand_travel(frames, b), 3) for b in driven_hands}
    # 3) contact sheet
    fracs = [round(0.03 + 0.94 * j / (SHEET_FRAMES - 1), 3) for j in range(SHEET_FRAMES)]
    data = page.evaluate("f => window.__clip.sheet(f)", fracs)
    sheet_path = out_dir / sheet_name
    try:
        from PIL import Image
        Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[1]))).save(sheet_path)
    except ImportError:   # no Pillow: keep the JPEG the renderer made
        sheet_path = sheet_path.with_suffix(".jpg")
        sheet_path.write_bytes(base64.b64decode(data.split(",", 1)[1]))
    sn = snap_stats(frames)
    tp = tpose_frames(frames)
    res = {
        "mirror": mirror, "frames": n, "duration": s["duration"],
        "worst_rotation_error_deg": round(math.degrees(worst_err), 3),
        "hand_travel_m": travel, "tpose_frames": tp, **sn, "sheet": str(sheet_path), "page_errors": list(errors),
    }
    res["tracker"] = grade_tracker(page.evaluate(TRACKER_JS))
    res["ok"] = bool(
        res["tracker"]["ok"] and math.degrees(worst_err) < 1.0 and tp == 0 and sn["snaps"] == 0 and max(travel.values(), default=0) >= min_travel
        and not errors)
    return res


# ----------------------------------------------------------------- the look sheet (her own eyes: `look_at_move`)

LOOK_FRAMES = 6
LOOK_CELL = (166, 230)        # 6 x 166 = 996 px wide: one picture of about 1000 x 460 px (about 600 vision tokens)
LOOK_LIFT_M = 1.0             # camera height / the point it looks at (m): the model's standing height centre
LOOK_DIST_M = 3.3             # full body in a 166 x 230 cell with room for an arm held out sideways


LOOK_MAX_FRAMES = 12          # her bounds (kendime_bak): moments per sheet ...
LOOK_MAX_VIEWS = 3            # ... views per sheet ...
LOOK_MAX_CELLS = 24           # ... and pictures in one sheet (24 cells of 166 x 230 px stay under about 1200 vision tokens)
LOOK_PER_ROW_MAX = 8          # moments beyond this wrap into a second row of the same view
VIEW_NAMES = ("onden", "yandan", "arkadan", "ucceyrek", "ustten")
CLOSEUPS = ("tam", "ust_beden", "eller", "yuz")
FOV_DEG = 36.0                # the sheet camera's vertical field of view (clip_render.html)
WINDOW_PER_S = 30             # engineering: measured poses per second inside a looked-at window (a wave is ~3 swings a second)
WINDOW_MAX = 150
CLOSE_BONES = {"ust_beden": ("head", "neck", "chest", "upperChest", "leftUpperArm", "rightUpperArm", "leftHand", "rightHand",
                             "leftMiddleProximal", "rightMiddleProximal"),
               "eller": ("leftHand", "rightHand", "leftMiddleProximal", "rightMiddleProximal", "leftLowerArm", "rightLowerArm"),
               "yuz": ("head", "leftMiddleProximal", "rightMiddleProximal")}
CLOSE_PAD = {"ust_beden": (0.30, 0.12), "eller": (0.22, 0.08), "yuz": (0.20, 0.06)}   # (least radius, padding) in metres
CLOSE_NEAR_HEAD_M = 0.40      # a hand joins the face close-up only when it comes this near the head


def per_row_for(n: int) -> int:
    """Moments per row of a view's block: up to 8 in one row, more wrap into two rows."""
    return n if n <= LOOK_PER_ROW_MAX else -(-n // 2)


def clamp_look(frames: int, n_views: int) -> int:
    """The moments a sheet may have for `n_views` views: at most LOOK_MAX_FRAMES, at least 2, and the cells under LOOK_MAX_CELLS."""
    return max(2, min(int(frames), LOOK_MAX_FRAMES, LOOK_MAX_CELLS // max(1, int(n_views))))


def view_cams(names: list[str], side_left: bool, center: tuple | None = None, dist: float | None = None) -> list[dict]:
    """Cameras for named views round `center` (default: the model's standing height centre, as the sheets always had):
    onden (front), yandan (the side of the arm the move drives: her right is -x, the model faces +z), arkadan (back),
    ucceyrek (front three-quarter from that side), ustten (from above). Same look point for all; the camera sits 5 cm
    above it."""
    c = tuple(center or (0.0, LOOK_LIFT_M - 0.05, 0.0))
    d = float(dist or LOOK_DIST_M)
    sx = 1.0 if side_left else -1.0
    yan = "sol" if side_left else "sağ"
    spec = {"onden": ("önden", (0.0, 0.0, 1.0)), "arkadan": ("arkadan", (0.0, 0.0, -1.0)),
            "yandan": (f"yandan ({yan})", (sx, 0.0, 0.0)), "ucceyrek": (f"üç çeyrek ({yan})", (sx * 0.62, 0.0, 0.78)),
            "ustten": ("üstten", (0.0, 1.0, 0.12))}
    out = []
    for n in names:
        if n not in spec:
            continue
        label, v = spec[n]
        ln = math.sqrt(sum(x * x for x in v))
        pos = [c[0] + v[0] / ln * d, c[1] + 0.05 + v[1] / ln * d, c[2] + v[2] / ln * d]
        out.append({"label": label, "pos": [round(x, 4) for x in pos], "look": [round(x, 4) for x in c]})
    return out


def closeup_focus(frames: list[dict], frame: str, aspect: float = 166 / 230) -> tuple[tuple, float] | None:
    """(centre, camera distance) that frames the bones of `frame` ("ust_beden", "eller", "yuz") over all the sampled
    `frames` of the looked-at window: the bounding box of where they travel, one fixed camera so motion reads against a still
    frame. None when none of the bones was sampled."""
    names = CLOSE_BONES.get(frame)
    if not names:
        return None
    pts = []
    for f in frames:
        p = f.get("p") or {}
        head = p.get("head")
        for b in names:
            q = p.get(b)
            if not q:
                continue
            if frame == "yuz" and b != "head" and head and math.dist(q, head) > CLOSE_NEAR_HEAD_M:
                continue
            pts.append(q)
        if frame == "yuz" and head:
            pts.append((head[0], head[1] + 0.09, head[2]))
    if not pts:
        return None
    lo = [min(q[i] for q in pts) for i in range(3)]
    hi = [max(q[i] for q in pts) for i in range(3)]
    centre = tuple((lo[i] + hi[i]) / 2 for i in range(3))
    least, pad = CLOSE_PAD[frame]
    r = max(least, 0.5 * math.sqrt(sum((hi[i] - lo[i]) ** 2 for i in range(3))) + pad)
    half = min(math.radians(FOV_DEG / 2), math.atan(math.tan(math.radians(FOV_DEG / 2)) * aspect))
    return centre, max(0.5, r / math.sin(half))


def look_views(compiled: dict) -> list[dict]:
    """Two cameras: the front and the side of the arm the move drives most (her right is -x: the model faces +z)."""
    names = list((compiled.get("bones") or {}))
    right = sum(1 for b in names if b.startswith("right"))
    left = sum(1 for b in names if b.startswith("left"))
    return view_cams(["onden", "yandan"], left > right)


SAMPLE_BONES = CHECK_BONES + ("leftUpperLeg", "rightUpperLeg", "leftLowerLeg", "rightLowerLeg", "leftFoot", "rightFoot",
                              "leftToes", "rightToes", "leftMiddleProximal", "rightMiddleProximal")
SAMPLE_PER_S = 15             # engineering: measured poses per second of clip (a 20 s clip is capped by SAMPLE_MAX)
SAMPLE_MAX = 240
BODY_CELL = (230, 330)        # a still seen from three sides: 3 x 230 = 690 x 330 px (about 290 vision tokens)


def body_views() -> list[dict]:
    """Three cameras round a still pose: front, her right side (-x: the model faces +z), back."""
    d, y = LOOK_DIST_M, LOOK_LIFT_M
    look = [0.0, y - 0.05, 0.0]
    return [{"label": "önden", "pos": [0.0, y, d], "look": look},
            {"label": "yandan (sağ)", "pos": [-d, y, 0.0], "look": look},
            {"label": "arkadan", "pos": [0.0, y, -d], "look": look}]


def base_for(compiled: dict | None, over: str = "") -> tuple[str, float]:
    """(pak key, start second) of the base a move is drawn over: the idle pose, or for a move written for a seated / lying base
    the stock posture clip at its measured hold frame (`config/move_bases.json`), where the move was solved. `over` ("sit" / "lie")
    draws the move over that posture instead (an upper move written for standing, shown over the seated body)."""
    kind = over or (compiled or {}).get("base")
    if kind in ("sit", "lie"):
        from core.mind import move_clip

        b = move_clip.bases().get(kind)
        if b:
            return str(b["pak"]), float(b["t"])
    return BASE_CLIP, 0.0


def render_look_sheet(compiled: dict | None = None, *, clip_key: str = "", root: Path | None = None,
                      model: Path | None = None, port: int = 0, swiftshader: bool = True, frames: int = LOOK_FRAMES,
                      views: str | list | None = None, cell: tuple | None = None, fracs: list | None = None,
                      across: bool = False, note: str = "", measure: bool = False, window: tuple | list | None = None,
                      view_names: list | None = None, closeup: str = "tam", over: str = "") -> dict:
    """Render a clip headless (its own static server on a free port, never Lucy's; her live body is not touched) and
    return ONE picture for her eyes: `{"ok", "png": bytes, "width", "height", "times": [s], "views": [label], "error",
    "page_errors", "measure", "measure_window", "window"}`. The clip is her compiled own move (`compiled`, shown over the idle
    pose) or a pack clip (`clip_key`, e.g. "animations/vrma_gen/mixamo/Idle.vrma"). Rows = views, columns = moments (labelled;
    more than 8 wrap into a second row per view), `across` swaps that (columns = views: a still seen from several sides),
    `note` replaces the time label, `views` "body" = front / side / back, a list = explicit cameras, None = `view_names`
    (a subset of VIEW_NAMES) or front + the side of the arm the move drives. `window` (t0, t1 seconds) spreads the moments over
    that part of the clip only; `closeup` ("ust_beden", "eller", "yuz") frames the bones that matter over the window instead of
    the whole body. `measure` also samples the bones' local rotations and world positions over the clip (for mechanical facts,
    no model) and, with a window, a finer second sample of the window (`measure_window`). `swiftshader` = software GL (the
    default here: no load on the GPU that draws her real body)."""
    root = Path(root or ROOT).resolve()
    model = Path(model) if model else default_model(root)
    out: dict = {"ok": False, "png": b"", "width": 0, "height": 0, "times": [], "views": [], "error": "", "page_errors": [],
                 "measure": None, "measure_window": None, "window": None}
    if compiled is None and not clip_key:
        out["error"] = "no clip given"
        return out
    if not model.is_file():
        out["error"] = f"model not found: {model.name}"
        return out
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        out["error"] = "playwright is not installed"
        return out
    srv = make_server(root / "frontend", model, port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    real_port = srv.server_address[1]
    errors: list[str] = []
    try:
        with sync_playwright() as p:
            flags = ["--disable-background-timer-throttling", "--disable-renderer-backgrounding"]
            flags += (["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] if swiftshader
                      else ["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist"])
            browser = p.chromium.launch(headless=True, args=flags)
            try:
                page = browser.new_page(viewport={"width": 400, "height": 400})
                page.on("pageerror", lambda e: errors.append(str(e)[:300]))
                page.goto(f"http://127.0.0.1:{real_port}/static/tools/clip_render.html", wait_until="domcontentloaded",
                          timeout=60000)
                page.wait_for_function("window.__clip && window.__clip.ready", timeout=60000)
                if compiled is not None:
                    url = f"lucyclip-inline:{compiled['id']}@{compiled.get('rev', 0)}"
                    page.evaluate("([u, c]) => window.__clip.registerInline(u, c)", [url, compiled])
                    base_key, base_t0 = base_for(compiled, over)
                    r = page.evaluate("([u, b, t0]) => window.__clip.load(u, { base: b, baseT0: t0 })", [url, base_key, base_t0])
                else:
                    r = page.evaluate("([u, b]) => window.__clip.load(u, {})", [clip_key, ""])
                if not r.get("ok"):
                    out["error"] = f"clip did not load: {r.get('error')}"
                    return out
                dur = float(r.get("duration") or (compiled or {}).get("duration_s") or 0.0)
                win = None
                if window and dur > 0:
                    a, b = max(0.0, float(window[0])), min(dur, float(window[1]))
                    if b - a >= 0.05:
                        win = (round(a, 3), round(b, 3))
                out["window"] = list(win) if win else None
                if fracs is None:
                    n = max(2, int(frames))
                    if win:
                        fracs = [round((win[0] + (win[1] - win[0]) * j / (n - 1)) / dur, 4) for j in range(n)]
                    else:
                        fracs = [round(0.03 + 0.94 * j / (n - 1), 3) for j in range(n)]
                side_left = False
                if compiled is not None:
                    names = list((compiled.get("bones") or {}))
                    side_left = sum(1 for b in names if b.startswith("left")) > sum(1 for b in names if b.startswith("right"))
                centre = dist = None
                if closeup in CLOSE_BONES:
                    a, b = win or (0.0, dur)
                    focus_bones = sorted(set(CLOSE_BONES[closeup]) | {"head"})
                    s = page.evaluate("([n, bs, a, b]) => window.__clip.sample(n, bs, a, b)",
                                      [max(3, min(60, round((b - a) * 10) + 1)), focus_bones, a, b])
                    f = closeup_focus(s["frames"], closeup, cell[0] / cell[1] if cell else 166 / 230)
                    if f:
                        centre, dist = f
                if views == "body":
                    cams = body_views()
                elif isinstance(views, list):
                    cams = list(views)
                elif view_names:
                    cams = view_cams([v for v in view_names if v in VIEW_NAMES][:LOOK_MAX_VIEWS], side_left, centre, dist)
                else:
                    cams = look_views(compiled or {}) if centre is None else view_cams(["onden", "yandan"], side_left, centre, dist)
                if not cams:
                    out["error"] = "no valid view"
                    return out
                cell = tuple(cell or LOOK_CELL)
                per_row = 0 if across else per_row_for(len(fracs))
                data = page.evaluate("([f, v, c, o]) => window.__clip.sheetViews(f, v, c, o)",
                                     [fracs, cams, list(cell), {"viewsAcross": bool(across), "note": note, "perRow": per_row}])
                out["png"] = base64.b64decode(data.split(",", 1)[1])
                if across:
                    cols, rows = len(cams), len(fracs)
                else:
                    cols, rows = per_row, len(cams) * (-(-len(fracs) // per_row))
                out.update(ok=bool(out["png"]), width=cell[0] * cols, height=cell[1] * rows,
                           times=[round(f * dur, 2) for f in fracs], views=[v["label"] for v in cams])
                if measure:
                    n_s = max(3, min(SAMPLE_MAX, round(dur * SAMPLE_PER_S) + 1))
                    bones = sorted(set(SAMPLE_BONES) | set((compiled or {}).get("bones") or {}))
                    s = page.evaluate("([n, b]) => window.__clip.sample(n, b)", [n_s, bones])
                    out["measure"] = {"frames": s["frames"], "mirror": s["mirror"], "duration": s["duration"]}
                    if win:
                        n_w = max(3, min(WINDOW_MAX, round((win[1] - win[0]) * WINDOW_PER_S) + 1))
                        w = page.evaluate("([n, b, a, c]) => window.__clip.sample(n, b, a, c)", [n_w, bones, win[0], win[1]])
                        out["measure_window"] = {"frames": w["frames"], "mirror": w["mirror"], "duration": s["duration"]}
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001 - a missing browser / a crashed page is an honest "no picture", with its reason
        out["error"] = f"{type(exc).__name__}: {str(exc)[:240]}"
    finally:
        srv.shutdown()
        srv.server_close()
    out["page_errors"] = list(errors)
    if out["ok"] and errors:
        out["error"] = "page errors: " + " | ".join(errors[:2])   # a picture exists; the notes tell what the page complained of
    return out


def sample_clips(keys: list[str], *, root: Path | None = None, model: Path | None = None, port: int = 0,
                 per_s: float = SAMPLE_PER_S, max_n: int = SAMPLE_MAX, bones: tuple | list | None = None) -> dict:
    """Measure many pack clips in ONE browser: `{key: {"frames", "mirror", "duration"} | {"error"}}` (the same sampled
    bones as a look; no picture). For audits and tests of what the stock clips really do."""
    root = Path(root or ROOT).resolve()
    model = Path(model) if model else default_model(root)
    if not model.is_file():
        return {"error": f"model not found: {model.name}"}
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"error": "playwright is not installed"}
    srv = make_server(root / "frontend", model, port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    res: dict = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--disable-background-timer-throttling",
                                                             "--disable-renderer-backgrounding", "--use-angle=swiftshader",
                                                             "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page(viewport={"width": 400, "height": 400})
                page.goto(f"http://127.0.0.1:{srv.server_address[1]}/static/tools/clip_render.html",
                          wait_until="domcontentloaded", timeout=60000)
                page.wait_for_function("window.__clip && window.__clip.ready", timeout=60000)
                bs = list(bones or SAMPLE_BONES)
                for k in keys:
                    r = page.evaluate("([u, b]) => window.__clip.load(u, {})", [k, ""])
                    if not r.get("ok"):
                        res[k] = {"error": str(r.get("error"))}
                        continue
                    dur = float(r.get("duration") or 0.0)
                    s = page.evaluate("([n, b]) => window.__clip.sample(n, b)", [max(3, min(int(max_n), round(dur * per_s) + 1)), bs])
                    res[k] = {"frames": s["frames"], "mirror": s["mirror"], "duration": s["duration"]}
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001
        res["error"] = f"{type(exc).__name__}: {str(exc)[:240]}"
    finally:
        srv.shutdown()
        srv.server_close()
    return res


def look_cli(argv: list[str]) -> int:
    """`--look REQUEST.json RESULT.json`: one look in its OWN process (the caller can bound it with a timeout and kill the
    whole tree, and a running event loop in the caller cannot clash with Playwright's sync API). REQUEST keys: `compiled`
    | `clip_key`, and optionally `frames`, `views` ("body"), `cell`, `fracs`, `across`, `note`, `measure`, `window` [t0, t1],
    `view_names`, `closeup`. RESULT is the
    `render_look_sheet` dict without the picture; the picture is written beside it as RESULT.png."""
    if len(argv) != 2:
        print("usage: own_clip_probe.py --look REQUEST.json RESULT.json", file=sys.stderr)
        return 2
    req_path, res_path = Path(argv[0]), Path(argv[1])
    req = json.loads(req_path.read_text(encoding="utf-8"))
    kw = {k: req[k] for k in ("frames", "views", "cell", "fracs", "across", "note", "measure", "window", "view_names", "closeup")
          if k in req}
    res = render_look_sheet(req.get("compiled"), clip_key=str(req.get("clip_key") or ""), **kw)
    png = res.pop("png", b"")
    if png:
        res_path.with_suffix(".png").write_bytes(png)
        res["png_file"] = res_path.with_suffix(".png").name
    res_path.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return 0


# ----------------------------------------------------------------- Part B: the app

FAKE_WS = r"""
(() => {
  window.__sent = [];
  window.WebSocket = class {
    constructor(url) { this.url = url; this.readyState = 1; setTimeout(() => this.onopen && this.onopen({}), 0); }
    send(m) { try { window.__sent.push(Object.assign({ _t: performance.now() }, JSON.parse(m))); } catch (e) {} }
    close() {}
    addEventListener() {}
  };
})();
"""

REC_JS = r"""
() => {
  const L = window.__lucy, mv = L.engine.movement, vrm = mv.vrm, H = vrm.humanoid, face = L.engine.face;
  const P = window.__rec = { rows: [], on: true, err: null };
  const hand = H.getNormalizedBoneNode('rightHand'), hips = H.getNormalizedBoneNode('hips');
  const bones = ['spine', 'rightUpperArm', 'rightLowerArm', 'head'].map((n) => [n, H.getNormalizedBoneNode(n)]);
  const v = new (hand.position.constructor)();
  const step = () => {
    if (!P.on) return;
    try {
      hand.getWorldPosition(v);
      const row = { t: performance.now() / 1000, hy: v.y, hx: v.x, q: {} };
      hips.getWorldPosition(v); row.hips_y = v.y;
      for (const [n, node] of bones) row.q[n] = node.quaternion.toArray();
      const em = vrm.expressionManager;
      row.happy = em ? em.getValue('happy') : 0;
      row.ext = mv.isExternalPlaying; row.up = mv.isUpperPlaying;
      P.rows.push(row);
    } catch (e) { P.err = String(e); }
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
"""


def _wait_done(page, action_id: str, timeout_s: float, expect: int = 1) -> list[dict]:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        got = page.evaluate("id => window.__sent.filter(m => m.type === 'action_done' && m.id === id)", action_id)
        if len(got) >= expect:
            return got
        page.wait_for_timeout(50)
    return page.evaluate("id => window.__sent.filter(m => m.type === 'action_done' && m.id === id)", action_id)


def _speed_peak(rows: list[dict], window_s: float = 0.05) -> tuple[float, str]:
    """Peak per-bone angular speed over >= 50 ms windows (the probe's rAF and the avatar's clock jitter against each
    other: a single 8 ms row pair would read a 16 ms animation step as twice the speed)."""
    worst = (0.0, "")
    j = 0
    for i, a in enumerate(rows):
        j = max(j, i + 1)
        while j < len(rows) and rows[j]["t"] - a["t"] < window_s:
            j += 1
        if j >= len(rows):
            break
        b = rows[j]
        dt = b["t"] - a["t"]
        for bone in a["q"]:
            v = quat_angle(a["q"][bone], b["q"][bone]) / dt
            if v > worst[0]:
                worst = (v, bone)
    return worst


def run_app(page, port: int, compiled: dict, errors: list[str]) -> dict:
    cid, rev = compiled["id"], compiled.get("rev", 1)
    main_layer = "full" if compiled.get("layer") == "full" else "upper"
    alt_layer = "upper" if main_layer == "full" else "full"
    served = {cid: compiled}
    hits: list[str] = []

    def route(r):
        u = r.request.url
        hits.append(u.split("127.0.0.1:%d" % port)[-1])
        parts = u.split("/api/own-moves/")[-1].split("?")[0].split("/")
        if len(parts) == 2 and parts[1] == "compiled" and parts[0] in served and f"rev={rev}" in u:
            r.fulfill(status=200, content_type="application/json", body=json.dumps(served[parts[0]]))
        else:
            r.fulfill(status=404, content_type="application/json", body='{"error":"unknown"}')

    page.route("**/api/own-moves/**", route)
    page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_function("window.__lucy && window.__lucy.ready === true", timeout=120000)
    page.wait_for_function("window.__lucy.engine.movement && window.__lucy.engine.movement.hasBase", timeout=120000)
    page.wait_for_timeout(2500)
    page.evaluate("() => { const L = window.__lucy; if (L.engine.idleChoreo) L.engine.idleChoreo.interrupt(); }")

    cases: dict[str, dict] = {}

    def act(action_id, params=None):
        page.evaluate("([i, p]) => window.__lucy.inject({ type: 'action', id: i, params: p })", [action_id, params or {}])

    def settle(ms=700):
        page.wait_for_timeout(ms)

    # --- own move, its own layer, fetched from the (stubbed) endpoint, with the live body measured -----------------
    page.evaluate(REC_JS)
    page.wait_for_timeout(300)
    t_start = page.evaluate("() => performance.now() / 1000")
    act(cid, {"clip": f"lucyclip:{cid}@{rev}", "layer": main_layer, "expr": True})
    done = _wait_done(page, cid, 8.0)
    page.wait_for_timeout(500)
    rows = page.evaluate("() => { window.__rec.on = false; return window.__rec.rows; }")
    rows = [r for r in rows if r["t"] >= t_start - 0.05]
    hy = [r["hy"] for r in rows]
    happy = [r["happy"] for r in rows]
    pk, pk_bone = _speed_peak(rows)
    cases["own_main"] = {
        "done": done, "hand_y_range_m": round(max(hy) - min(hy), 3) if hy else 0.0,
        "happy_max": round(max(happy), 3) if happy else 0.0, "happy_end": round(happy[-1], 3) if happy else 0.0,
        "peak_rad_s": round(pk, 2), "peak_bone": pk_bone, "rows": len(rows), "fetches": [h for h in hits if "compiled" in h]}

    # --- the same move in the other layer (full = position locked) ------------------------------------------------
    settle(900)
    act(cid, {"clip": f"lucyclip:{cid}@{rev}", "layer": alt_layer, "expr": False})
    cases["own_alt"] = {"done": _wait_done(page, cid, 8.0, expect=2)[1:]}

    # --- two pak gestures (nothing may regress; exactly one ok:true each) -------------------------------------------
    for gid in ("wave", "nod"):
        settle(900)
        n0 = page.evaluate("id => window.__sent.filter(m => m.type === 'action_done' && m.id === id).length", gid)
        act(gid)
        got = _wait_done(page, gid, 12.0, expect=n0 + 1)
        page.wait_for_timeout(600)
        got = page.evaluate("id => window.__sent.filter(m => m.type === 'action_done' && m.id === id)", gid)
        cases["pak_" + gid] = {"done": got[n0:]}

    # --- the four dishonest cases + friends ------------------------------------------------------------------------
    settle(900)
    act("own_missing", {"clip": "lucyclip:own_missing@1", "layer": "upper"})                   # fetch 404 -> no clip
    cases["own_not_found"] = {"done": _wait_done(page, "own_missing", 8.0)}
    act("own_bad", {"clip": "lucyclip-inline:bad@1", "layer": "upper",
                    "compiled": {**compiled, "id": "own_bad", "bones": {"notABone": [0, 0, 0, 1] * 61}}})
    cases["own_invalid"] = {"done": _wait_done(page, "own_bad", 8.0)}
    act("dance_the_macarena")                                                                  # unknown id
    cases["unknown_id"] = {"done": _wait_done(page, "dance_the_macarena", 5.0)}
    act("own_noclip", {"layer": "upper"})                                                      # own id without a clip url
    cases["own_no_url"] = {"done": _wait_done(page, "own_noclip", 5.0)}
    settle(500)

    # --- interrupted one-shot: a full-body move cut by `stop` ------------------------------------------------------
    act(cid, {"clip": f"lucyclip:{cid}@{rev}", "layer": "full"})
    page.wait_for_timeout(900)
    n_before = len(_wait_done(page, cid, 0.0))
    act("stop")
    cases["interrupted_full"] = {"done": _wait_done(page, cid, 6.0, expect=n_before + 1)[n_before:],
                                 "stop_done": _wait_done(page, "stop", 4.0)}
    settle(900)

    # --- seated: an id with no clip still answers; an own move still plays (upper only) -----------------------------
    seated = {}
    try:
        page.evaluate("() => window.__lucy.setPose('sitting', 'own_clip_probe')")
        page.wait_for_timeout(1500)
        seated["pose"] = page.evaluate("() => window.__lucy.pose")
        act("no_such_seated_action")
        seated["unknown_done"] = _wait_done(page, "no_such_seated_action", 5.0)
        n_before = len(_wait_done(page, cid, 0.0))
        act(cid, {"clip": f"lucyclip:{cid}@{rev}", "layer": "full"})   # seated: forced to upper
        seated["own_done"] = _wait_done(page, cid, 8.0, expect=n_before + 1)[n_before:]
    finally:
        page.evaluate("() => window.__lucy.setPose('standing', 'own_clip_probe')")
    cases["seated"] = seated

    sent_done = [m for m in page.evaluate("() => window.__sent") if m.get("type") == "action_done"]
    return {"cases": cases, "action_done_total": len(sent_done), "page_errors": list(errors), "own_fetches": hits}


def grade_app(app: dict, compiled: dict, min_travel: float = MIN_HAND_TRAVEL_M) -> dict:
    """Pass/fail per expectation (pure: takes the recorded cases)."""
    c = app["cases"]
    checks: dict[str, bool] = {}

    def one(case, key="done"):
        d = c[case].get(key) or []
        return d[0] if len(d) == 1 else None

    d = one("own_main")
    checks["own_main: exactly one done, ok:true"] = bool(d and d["ok"] is True and d["aborted"] is False and d["reason"] == "")
    checks["own_main: played_s ~ clip length"] = bool(d and abs(d["played_s"] - compiled["duration_s"]) < 0.35)
    checks["own_main: hand moved on the live body"] = c["own_main"]["hand_y_range_m"] >= min_travel * 0.8
    checks["own_main: no bone snap on the live body"] = c["own_main"]["peak_rad_s"] < SNAP_RAD_S
    if compiled.get("expr", {}).get("happy"):
        checks["own_main: expression track rose and eased back"] = (
            c["own_main"]["happy_max"] >= 0.3 and c["own_main"]["happy_end"] < 0.25)
    d = one("own_alt")
    checks["own_alt: exactly one done, ok:true"] = bool(d and d["ok"] is True and d["aborted"] is False)
    for gid in ("pak_wave", "pak_nod"):
        d = one(gid)
        checks[f"{gid}: exactly one done, ok:true"] = bool(d and d["ok"] is True and d["played_s"] > 0.5)
    for case, reason in (("own_not_found", "no_clip"), ("own_invalid", "no_clip"), ("unknown_id", "unknown_action"),
                         ("own_no_url", "no_clip")):
        d = one(case)
        checks[f"{case}: one done ok:false reason={reason}"] = bool(d and d["ok"] is False and d["reason"] == reason)
    d = one("interrupted_full")
    checks["interrupted: one done ok:false aborted reason=interrupted"] = bool(
        d and d["ok"] is False and d["aborted"] is True and d["reason"] == "interrupted")
    d = one("interrupted_full", "stop_done")
    checks["stop: one done ok:true"] = bool(d and d["ok"] is True)
    s = c.get("seated", {})
    if s.get("pose") in ("sitting", "ledge_sitting"):
        d = (s.get("unknown_done") or [None])[0]
        checks["seated unknown id: one done ok:false unknown_action"] = bool(
            d and len(s["unknown_done"]) == 1 and d["ok"] is False and d["reason"] == "unknown_action")
        d = (s.get("own_done") or [None])[0]
        checks["seated own move: one done ok:true"] = bool(d and len(s["own_done"]) == 1 and d["ok"] is True)
    checks["no page error"] = not app["page_errors"]
    return {"checks": checks, "ok": all(checks.values())}


# ----------------------------------------------------------------- main


def main(argv=None) -> int:
    av = list(sys.argv[1:] if argv is None else argv)
    if av and av[0] == "--look":
        return look_cli(av[1:])
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--model", default="")
    ap.add_argument("--port", type=int, default=8767)
    ap.add_argument("--out-dir", default=str(ROOT / "data" / "own_clip_probe"))
    ap.add_argument("--fixture", default="")
    ap.add_argument("--min-travel", type=float, default=MIN_HAND_TRAVEL_M, help="least hand travel (m) for the render check")
    ap.add_argument("--sheet-name", default="own_clip_sheet.png")
    ap.add_argument("--part", choices=("render", "app", "all"), default="all")
    ap.add_argument("--swiftshader", action="store_true")
    args = ap.parse_args(av)
    if args.port == 8765:
        print("port 8765 is Lucy's", file=sys.stderr)
        return 2
    root = Path(args.root).resolve()
    model = Path(args.model) if args.model else default_model(root)
    if not model.is_file():
        print(f"model not found: {model}", file=sys.stderr)
        return 2
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    compiled, fx_src = load_fixture(args.fixture or None)

    from playwright.sync_api import sync_playwright

    srv = make_server(root / "frontend", model, args.port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    result: dict = {"fixture": fx_src, "id": compiled["id"]}
    try:
        with sync_playwright() as p:
            flags = ["--disable-background-timer-throttling", "--disable-renderer-backgrounding"]
            if not args.swiftshader:
                flags += ["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist"]
            browser = p.chromium.launch(headless=True, args=flags)
            if args.part in ("render", "all"):
                page = browser.new_page(viewport={"width": 400, "height": 400})
                errs: list[str] = []
                page.on("pageerror", lambda e: errs.append(str(e)[:300]))
                result["render"] = run_render(page, args.port, compiled, out_dir, errs, args.min_travel, args.sheet_name)
                page.close()
            if args.part in ("app", "all"):
                page = browser.new_page(viewport={"width": 300, "height": 450})
                errs = []
                page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)[:300]))
                page.on("console", lambda m: m.type == "error" and "own clip" in m.text and errs.append(m.text[:300]))
                page.add_init_script(FAKE_WS)
                app = run_app(page, args.port, compiled, errs)
                result["app"] = {**app, **grade_app(app, compiled, args.min_travel)}
                page.close()
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
    (out_dir / "own_clip_probe.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: (v if k != "app" else {"ok": v["ok"], "checks": v["checks"]}) for k, v in result.items()},
                     indent=2))
    ok = all(result[k].get("ok") for k in ("render", "app") if k in result)
    print(f"own_clip_probe: {'OK' if ok else 'FAIL'}  ({out_dir})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
