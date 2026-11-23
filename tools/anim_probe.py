"""anim_probe: numeric animation check for the 3D body (C5 H2, plan-v2 section 1).

Headless Chromium (Playwright) against a tree's own `frontend/`, served by a tiny static
server on 127.0.0.1:8766 (no Qt shell, no desktop window, no data/). It drives
`window.__lucy.debug`, samples every rendered frame and reduces the samples to metrics:

- slip    stance-foot desktop speed / commanded window speed (walk at 3 speeds); the shell
          moves the window at the commanded speed, the clip walks in place, so the planted
          foot's desktop speed is foot_vx_in_window + window_vx (0 = no skating)
- stride  walk clip at timeScale 1: natural px/s (zero-slip speed), cycle s, step px
- snaps   frames where spine / upper arm / head local angular speed > 12 rad/s
          (poses grabbed/falling/landing/jumping excluded)
- wgap    frames where the base mixer weight sum < 0.95 (rest-pose blend, T-pose risk);
          wgap_upper = frames with the upper-body mixer partially faded in (0.05..0.95)
- tpose   frames with both hands at shoulder height and away from the body
- pitch   max chin-up (head forward vector above horizontal, degrees)
- pen     frames where a hand / forearm sphere overlaps a skirt spring joint
- breath  idle shoulder-rise oscillation: dominant frequency (0.1-1 Hz) and amplitude
- gaze    head-forward error (deg) to 4 targets; the target point is the ray through the
          target's window NDC intersected with the plane z = head_z + gaze_depth (0 = the
          desktop plane she stands in); `follow_resumes` after the target is cleared
- hold    held/drop sway: head / hand lateral peak vs hips, settle time

Usage:
    python tools/anim_probe.py --out probe.json            # this tree
    python tools/anim_probe.py --root C:/path/to/tree --out probe-main.json --raw raw.json
    python tools/anim_probe.py --compare a.json b.json     # repeatability (< 10 %)

Interfaces the probe uses when a tree provides them (forward compatible, ignored on main):
`__lucy.debug.setLocomotion(dir, pxPerSec)` (2nd arg = commanded walk speed, W1) and
`window.__setGazeTarget(nx, ny | null)` (T1; otherwise the cursor stands in for the target).
Math.random is seeded (--seed) so gesture / idle choices repeat between runs.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SNAP_RAD_S = 12.0
SNAP_BONES = ("spine", "leftUpperArm", "rightUpperArm", "head")
SNAP_LO_RAD_S = 8.0           # informational: main's talk peak is ~11 rad/s, just under 12
SNAP_EXCLUDED_POSES = frozenset({"grabbed", "falling", "landing", "jumping"})
WGAP_MIN = 0.95
WALK_SETTLE_S = 1.2           # turn + fade before cruise statistics
TALK_S = 60.0                 # 3 x 20 s: gesture choice is random, one 20 s window is too noisy
GAZE_HOLD_S = 2.5
GAZE_TAIL_S = 1.0             # error = median over the last second of a hold
DEFAULT_SPEEDS = (300.0, 437.0, 560.0)   # px/s; 437 = shell today (7 px / 16 ms)
GAZE_TARGETS = ((-3.0, 0.4), (3.0, 0.4), (1.6, -0.4), (-1.6, 1.1))
BREATH_BAND = (0.1, 1.0)

# Repeatability floors per metric kind (absolute noise below which a difference is ignored).
COMPARE_FLOORS = {"count": 20.0, "px_s": 20.0, "deg": 2.0, "ratio": 0.05, "hz": 0.05, "mm": 1.0, "s": 0.1, "m": 0.01,
                  "rad_s": 1.0}


# ----------------------------------------------------------------- metric math (pure)

def _median(xs, default=0.0):
    xs = [x for x in xs if x is not None and math.isfinite(x)]
    return statistics.median(xs) if xs else default


def quat_angle(q1, q2) -> float:
    """Rotation angle (rad) between two unit quaternions [x, y, z, w]."""
    d = abs(sum(a * b for a, b in zip(q1, q2)))
    return 2.0 * math.acos(min(1.0, d))


def stance_series(frames):
    """Per frame: (stance foot index, its in-window x velocity px/s, switched?)."""
    out = []
    prev = None
    for i in range(1, len(frames)):
        a, b = frames[i - 1], frames[i]
        dt = b["dt"]
        if dt <= 0:
            continue
        st = 0 if b["fy"][0] <= b["fy"][1] else 1
        vx = (b["fx"][st] - a["fx"][st]) / dt
        out.append((i, st, vx, prev is not None and st != prev))
        prev = st
    return out


def slip_stats(frames, settle_s=WALK_SETTLE_S):
    """Slip of the planted foot during cruise. frames carry vcmd (px/s) and sign (+1 right)."""
    if not frames:
        return {"frames": 0}
    t0 = frames[0]["t"]
    desk, foot, ts = [], [], []
    for i, st, vx, switched in stance_series(frames):
        f = frames[i]
        if switched or f["t"] - t0 < settle_s or f.get("vcmd", 0) <= 0:
            continue
        desk.append(abs(vx + f["sign"] * f["vcmd"]))
        foot.append(abs(vx))
        ts.append(f.get("ts", 1.0) or 1.0)
    vcmd = _median([f.get("vcmd", 0) for f in frames if f.get("vcmd", 0) > 0])
    if not desk or vcmd <= 0:
        return {"frames": len(desk), "vcmd": vcmd}
    foot_med = _median(foot)
    return {
        "frames": len(desk),
        "vcmd": round(vcmd, 1),
        "slip": round(_median(desk) / vcmd, 3),
        "slip_px_s": round(_median(desk), 1),
        "foot_px_s": round(foot_med, 1),
        "natural_px_s": round(foot_med / max(0.05, _median(ts, 1.0)), 1),
    }


def stride_stats(frames, settle_s=WALK_SETTLE_S):
    """Walk clip stride at timeScale 1 from stance switches."""
    if not frames:
        return {}
    t0 = frames[0]["t"]
    switches = [frames[i]["t"] for i, _st, _vx, sw in stance_series(frames)
                if sw and frames[i]["t"] - t0 >= settle_s]
    gaps = [b - a for a, b in zip(switches, switches[1:]) if b - a > 0.15]
    s = slip_stats(frames, settle_s)
    ts = _median([f.get("ts", 1.0) for f in frames], 1.0) or 1.0
    if not gaps or "natural_px_s" not in s:
        return {"natural_px_s": s.get("natural_px_s")}
    step_s = _median(gaps) * ts
    return {
        "natural_px_s": s["natural_px_s"],
        "cycle_s": round(2 * step_s, 3),
        "step_px": round(s["natural_px_s"] * step_s, 1),
    }


def stop_stats(frames, stop_t):
    """After the stop command (window speed 0): stance-foot slide and time until the feet rest."""
    after = [f for f in frames if f["t"] >= stop_t]
    if len(after) < 2:
        return {}
    slide = 0.0
    last_move = stop_t
    for a, b in zip(after, after[1:]):
        st = 0 if b["fy"][0] <= b["fy"][1] else 1
        dx = abs(b["fx"][st] - a["fx"][st])
        slide += dx
        if b["dt"] > 0 and dx / b["dt"] > 15.0:
            last_move = b["t"]
    return {"stop_slide_px": round(slide, 1), "stop_settle_s": round(last_move - stop_t, 3)}


def _airborne(f) -> bool:
    """Jump / held / landing phases: the shell pose or the JS physics pose says so."""
    return f.get("pose") in SNAP_EXCLUDED_POSES or f.get("ppose") in SNAP_EXCLUDED_POSES


def snap_stats(frames, thr=SNAP_RAD_S, bones=SNAP_BONES, lo=SNAP_LO_RAD_S):
    """Frames whose local angular speed exceeds thr on any of the bones (snaps_lo: same at lo)."""
    n, n_lo, peak = 0, 0, 0.0
    worst = {}
    for a, b in zip(frames, frames[1:]):
        if b["dt"] <= 0 or _airborne(a) or _airborne(b):
            continue
        hit = hit_lo = False
        for bone in bones:
            qa, qb = a["q"].get(bone), b["q"].get(bone)
            if not qa or not qb:
                continue
            w = quat_angle(qa, qb) / b["dt"]
            peak = max(peak, w)
            hit_lo = hit_lo or w > lo
            if w > thr:
                hit = True
                worst[bone] = worst.get(bone, 0) + 1
        n += hit
        n_lo += hit_lo
    dur = (frames[-1]["t"] - frames[0]["t"]) if len(frames) > 1 else 0.0
    return {"snaps": n, "snaps_per_20s": round(n * 20.0 / dur, 2) if dur > 0 else 0.0, "snaps_lo": n_lo,
            "peak_rad_s": round(peak, 2), "by_bone": worst}


def weight_stats(frames, wmin=WGAP_MIN):
    base = sum(1 for f in frames if f.get("wb", 1.0) < wmin)
    upper = sum(1 for f in frames if 0.05 < f.get("wu", 0.0) < wmin)
    return {"wgap": base, "wgap_upper": upper,
            "wb_min": round(min((f.get("wb", 1.0) for f in frames), default=1.0), 3)}


def is_tpose(p) -> bool:
    try:
        for hand, sh in (("lh", "ls"), ("rh", "rs")):
            h, s = p[hand], p[sh]
            if h[1] < s[1] - 0.08 or math.hypot(h[0] - s[0], h[2] - s[2]) < 0.3:
                return False
        return True
    except (KeyError, IndexError, TypeError):
        return False


def tpose_frames(frames) -> int:
    return sum(1 for f in frames if is_tpose(f.get("p") or {}))


def pitch_max(frames) -> float:
    return round(max((f.get("pitch", -90.0) for f in frames), default=0.0), 2)


def pen_stats(frames):
    with_data = [f for f in frames if f.get("pc") is not None]
    if not with_data:
        return {"pen": None}
    hits = sum(1 for f in with_data if f["pc"] < 0)
    return {"pen": round(hits / len(with_data), 4), "pen_frames": hits,
            "clear_min_mm": round(min(f["pc"] for f in with_data) * 1000, 1)}


def dominant_freq(ts, xs, band=BREATH_BAND, step=0.01):
    """(freq Hz, sinusoid amplitude) of the strongest component in band (uneven samples ok)."""
    if len(xs) < 8:
        return 0.0, 0.0
    n = len(xs)
    t0 = ts[0]
    tt = [t - t0 for t in ts]
    # Linear detrend.
    mt, mx = sum(tt) / n, sum(xs) / n
    var = sum((t - mt) ** 2 for t in tt) or 1.0
    k = sum((t - mt) * (x - mx) for t, x in zip(tt, xs)) / var
    ys = [x - mx - k * (t - mt) for t, x in zip(tt, xs)]
    best_f, best_a = 0.0, 0.0
    f = band[0]
    while f <= band[1] + 1e-9:
        w = 2 * math.pi * f
        c = sum(y * math.cos(w * t) for t, y in zip(tt, ys))
        s = sum(y * math.sin(w * t) for t, y in zip(tt, ys))
        a = 2.0 * math.hypot(c, s) / n
        if a > best_a:
            best_f, best_a = f, a
        f += step
    return round(best_f, 3), best_a


def breath_stats(frames):
    pts = [(f["t"], f["sh"]) for f in frames if f.get("sh") is not None]
    if len(pts) < 8:
        return {}
    ts, xs = [p[0] for p in pts], [p[1] for p in pts]
    fq, amp = dominant_freq(ts, xs)
    out = {"breath_hz": fq, "breath_amp_mm": round(amp, 3)}
    cps = [(f["t"], f["cp"]) for f in frames if f.get("cp") is not None]
    if len(cps) >= 8:
        cf, ca = dominant_freq([p[0] for p in cps], [p[1] for p in cps])
        out.update({"chest_hz": cf, "chest_amp_deg": round(ca, 3)})
    return out


def gaze_stats(frames, holds):
    """holds: [(label, t_start, t_end)]. Error = median over the tail of each hold."""
    per = {}
    for label, t0, t1 in holds:
        tail = [f["ge"] for f in frames if t1 - GAZE_TAIL_S <= f["t"] <= t1 and f.get("ge") is not None]
        per[label] = round(_median(tail, float("nan")), 2) if tail else None
    vals = [v for v in per.values() if v is not None and math.isfinite(v)]
    return {"gaze_err_deg": per, "gaze_err_max": round(max(vals), 2) if vals else None}


def yaw_deg(fwd) -> float:
    return math.degrees(math.atan2(fwd[0], fwd[2]))


def follow_stats(frames, left_hold, right_hold):
    def med_yaw(t0, t1):
        return _median([yaw_deg(f["hf"]) for f in frames if t1 - 0.5 <= f["t"] <= t1 and f.get("hf")],
                       float("nan"))
    yl, yr = med_yaw(*left_hold), med_yaw(*right_hold)
    diff = yr - yl if math.isfinite(yl) and math.isfinite(yr) else float("nan")
    return {"follow_yaw_left": round(yl, 1), "follow_yaw_right": round(yr, 1),
            "follow_resumes": bool(math.isfinite(diff) and abs(diff) > 10.0)}


def hold_stats(frames, drop_t):
    def lat(f, key):
        p = f.get("p") or {}
        if key not in p or "hips" not in p:
            return None
        return abs(p[key][0] - p["hips"][0])
    head = [v for v in (lat(f, "head") for f in frames) if v is not None]
    hand = [v for v in (lat(f, "lh") for f in frames) if v is not None]
    after = [f for f in frames if f["t"] >= drop_t]
    settle = 0.0
    for a, b in zip(after, after[1:]):
        la, lb = lat(a, "head"), lat(b, "head")
        if la is None or lb is None or b["dt"] <= 0:
            continue
        if abs(lb - la) / b["dt"] > 0.02:      # m/s of head-vs-hips lateral motion
            settle = b["t"] - drop_t
    return {"head_dx_peak_m": round(max(head, default=0.0), 4), "hand_dx_peak_m": round(max(hand, default=0.0), 4),
            "settle_s": round(settle, 3)}


def common_stats(frames):
    out = {"frames": len(frames)}
    if len(frames) > 1:
        dur = frames[-1]["t"] - frames[0]["t"]
        out["fps"] = round((len(frames) - 1) / dur, 1) if dur > 0 else 0.0
    out.update(snap_stats(frames))
    out.update(weight_stats(frames))
    out["tpose"] = tpose_frames(frames)
    out["pitch"] = pitch_max(frames)
    out.update(pen_stats(frames))
    return out


def summarize(cases):
    """Top-level numbers each task's verify line reads."""
    s = {"slip": {}, "stride": None}
    for name, c in cases.items():
        if name.startswith("walk_") and "slip" in c:
            s["slip"][name] = c["slip"]
    walks = [c for n, c in cases.items() if n.startswith("walk_") and c.get("stride")]
    if walks:
        s["stride"] = walks[len(walks) // 2]["stride"]
    for key in ("talk", "idle"):
        c = cases.get(key) or {}
        for m in ("snaps", "snaps_per_20s", "snaps_lo", "peak_rad_s", "wgap", "wgap_upper", "tpose", "pen", "pitch"):
            if m in c:
                s[f"{key}_{m}"] = c[m]
    idle = cases.get("idle") or {}
    for m in ("breath_hz", "breath_amp_mm", "chest_hz", "chest_amp_deg"):
        if m in idle:
            s[m] = idle[m]
    s["pitch"] = max((c.get("pitch", -90.0) for c in cases.values()), default=None)
    s["wgap"] = sum(c.get("wgap", 0) for c in cases.values())
    g = cases.get("gaze") or {}
    for m in ("gaze_err_max", "follow_resumes", "gaze_mode"):
        if m in g:
            s[m] = g[m]
    h = cases.get("hold") or {}
    for m in ("head_dx_peak_m", "hand_dx_peak_m", "settle_s"):
        if m in h:
            s[f"hold_{m}"] = h[m]
    return s


def _kind(key: str) -> str:
    k = key.lower()
    if k.endswith("rad_s"):
        return "rad_s"
    if k.endswith("_hz"):
        return "hz"
    if k.endswith("_mm"):
        return "mm"
    if k.endswith("_m"):
        return "m"
    if k.endswith("_s") and not k.endswith("px_s"):
        return "s"
    if "px_s" in k or k.endswith("_px"):
        return "px_s"
    if "deg" in k or k.startswith("pitch") or k.endswith("_pitch") or k == "pitch":
        return "deg"
    if k in ("slip", "pen") or k.endswith("_pen") or k.endswith("_slip") or k.startswith("walk_"):
        return "ratio"
    return "count"


def _flatten(d, prefix=""):
    for k, v in (d or {}).items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            yield from _flatten(v, key + ".")
        elif isinstance(v, bool):
            yield key, float(v)
        elif isinstance(v, (int, float)) and math.isfinite(v):
            yield key, float(v)


def compare(a: dict, b: dict, limit=0.10):
    """Relative difference of every summary number, with a per-kind noise floor."""
    fa, fb = dict(_flatten(a.get("summary", a))), dict(_flatten(b.get("summary", b)))
    rows = []
    for key in sorted(k for k in set(fa) & set(fb) if "peak" not in k):   # extremes: reported, not compared
        x, y = fa[key], fb[key]
        leaf = key.rsplit(".", 1)[-1]
        kind = "ratio" if key.startswith("slip.") else _kind(leaf)
        den = max(abs(x), abs(y), COMPARE_FLOORS[kind])
        rows.append((key, x, y, abs(x - y) / den))
    worst = max((r[3] for r in rows), default=0.0)
    return {"ok": worst < limit, "worst": round(worst, 4),
            "rows": [{"metric": k, "a": x, "b": y, "rel": round(r, 4)} for k, x, y, r in rows]}


# ----------------------------------------------------------------- static server

_MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".mjs": "text/javascript; charset=utf-8", ".json": "application/json", ".css": "text/css",
         ".wasm": "application/wasm", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml"}


def make_server(frontend: Path, model: Path, port: int) -> ThreadingHTTPServer:
    frontend = frontend.resolve()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_a):   # quiet
            return

        def _send(self, code, body: bytes, ctype="application/octet-stream"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                self.rfile.read(n)
            self._send(200, b'{"status":"ok"}', "application/json")

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/":
                return self._send(200, (frontend / "index.html").read_bytes(), _MIME[".html"])
            if path == "/model.vrm":
                return self._send(200, model.read_bytes())
            if path.startswith("/api/"):
                return self._send(200, b"{}", "application/json")
            if path.startswith("/static/"):
                from urllib.parse import unquote
                target = (frontend / unquote(path[len("/static/"):])).resolve()
                if frontend in target.parents and target.is_file():
                    return self._send(200, target.read_bytes(), _MIME.get(target.suffix.lower(),
                                                                          "application/octet-stream"))
            return self._send(404, b"not found", "text/plain")

    class Srv(ThreadingHTTPServer):
        allow_reuse_address = False   # Windows would let two servers share the port silently
        daemon_threads = True

    return Srv(("127.0.0.1", port), H)


def default_model(root: Path) -> Path:
    """model/ is git-ignored: a worktree borrows the main checkout's model (read only)."""
    own = root / "model" / "lucy.vrm"
    if own.is_file():
        return own
    try:
        common = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, timeout=10).stdout.strip()
        cand = Path(common).parent / "model" / "lucy.vrm"
    except (OSError, subprocess.SubprocessError):
        return own
    return cand if cand.is_file() else own


# ----------------------------------------------------------------- browser side

SEED_JS = r"""
(() => {
  let s = (__SEED__ >>> 0) || 1;
  Math.random = () => {
    s = (s + 0x6D2B79F5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
})();
"""

SAMPLER_JS = r"""
(gazeDepth) => {
  const L = window.__lucy, E = L.engine, mv = E.movement, vrm = mv.vrm, H = vrm.humanoid;
  const cam = E.gaze && E.gaze.camera;
  if (!cam) return { error: 'camera not reachable (engine.gaze.camera)' };
  const V = (x, y, z) => ({ x, y, z, isVector3: true });
  const THREE_V = cam.position.constructor;
  const tmp = new THREE_V(), tmp2 = new THREE_V(), fwd = new THREE_V();
  const q = cam.quaternion.clone();
  const raw = (n) => H.getRawBoneNode(n);
  const norm = (n) => H.getNormalizedBoneNode(n);
  const wpos = (node) => { node.getWorldPosition(tmp); return [tmp.x, tmp.y, tmp.z]; };
  const r4 = (a) => a.map((v) => Math.round(v * 1e4) / 1e4);
  const W = () => window.innerWidth, Hh = () => window.innerHeight;
  const screenX = (node) => { node.getWorldPosition(tmp); tmp.project(cam); return (tmp.x * 0.5 + 0.5) * W(); };
  const headN = norm('head');
  const fwdOf = (node, sign) => { node.getWorldQuaternion(q); fwd.set(0, 0, sign).applyQuaternion(q); return fwd; };
  const headSign = fwdOf(headN, 1).z >= 0 ? 1 : -1;
  const chestN = norm('upperChest') || norm('chest');
  const chestSign = chestN && fwdOf(chestN, 1).z >= 0 ? 1 : -1;
  const sumW = (m) => {
    let s = 0; const acts = m._actions || []; const n = m._nActiveActions ?? acts.length;
    for (let i = 0; i < n; i++) { const a = acts[i]; if (a && a.enabled) s += a.getEffectiveWeight(); }
    return s;
  };
  const SKIRT = /skirt|etek/i;
  let joints = [];
  try {
    const mgr = vrm.springBoneManager;
    const all = mgr ? [...mgr.joints] : [];
    joints = all.filter((j) => j && j.bone && SKIRT.test(j.bone.name || ''))
      .map((j) => ({ bone: j.bone, r: (j.settings && j.settings.hitRadius) || 0.02 }));
  } catch (e) { joints = []; }
  const limbs = [];
  for (const side of ['left', 'right']) {
    const la = raw(side + 'LowerArm'), hd = raw(side + 'Hand');
    if (la && hd) limbs.push({ a: la, b: hd });
  }
  const P = window.__probe = window.__probe || {};
  P.frames = []; P.on = false; P.cmd = { vcmd: 0, sign: 0 }; P.target = null;
  P.joints = joints.length; P.headSign = headSign;
  const QB = ['spine', 'leftUpperArm', 'rightUpperArm', 'head'];
  const POS = { hips: 'hips', head: 'head', lh: 'leftHand', rh: 'rightHand', ls: 'leftUpperArm', rs: 'rightUpperArm',
                lsh: 'leftShoulder', rsh: 'rightShoulder' };
  let last = performance.now();
  const loop = () => {
    const now = performance.now();
    const dt = (now - last) / 1000; last = now;
    if (P.on) {
      try {
        const f = { t: now / 1000, dt, pose: L.pose, ppose: E.physicsStates ? E.physicsStates.pose : null,
                    state: L.state, vcmd: P.cmd.vcmd, sign: P.cmd.sign };
        const lf = raw('leftFoot'), rf = raw('rightFoot');
        f.fx = [screenX(lf), screenX(rf)];
        lf.getWorldPosition(tmp); const ly = tmp.y; rf.getWorldPosition(tmp);
        f.fy = [ly, tmp.y];
        f.q = {};
        for (const b of QB) { const n = norm(b); if (n) { const k = n.quaternion; f.q[b] = r4([k.x, k.y, k.z, k.w]); } }
        f.p = {};
        for (const [k, b] of Object.entries(POS)) { const n = raw(b); if (n) f.p[k] = r4(wpos(n)); }
        f.wb = Math.round(sumW(mv.mixer) * 1000) / 1000;
        f.wu = Math.round(sumW(mv.upperMixer) * 1000) / 1000;
        f.up = !!mv.isUpperPlaying; f.ext = !!mv.isExternalPlaying;
        f.ts = mv.baseAction ? mv.baseAction.getEffectiveTimeScale() : 1;
        const hf = fwdOf(headN, headSign);
        f.hf = r4([hf.x, hf.y, hf.z]);
        f.pitch = Math.asin(Math.max(-1, Math.min(1, hf.y))) * 180 / Math.PI;
        if (P.target) {
          headN.getWorldPosition(tmp2);
          const ray = new THREE_V(P.target[0], P.target[1], 0.5).unproject(cam).sub(cam.position).normalize();
          const zPlane = tmp2.z + gazeDepth;
          const k = (zPlane - cam.position.z) / (Math.abs(ray.z) > 1e-6 ? ray.z : 1e-6);
          const tgt = cam.position.clone().addScaledVector(ray, k).sub(tmp2).normalize();
          f.ge = Math.acos(Math.max(-1, Math.min(1, tgt.dot(hf)))) * 180 / Math.PI;
        }
        const hips = f.p.hips, shs = [f.p.lsh, f.p.rsh].filter(Boolean);
        if (hips && shs.length) f.sh = (shs.reduce((s, v) => s + v[1], 0) / shs.length - hips[1]) * 1000;
        if (chestN) { const cf = fwdOf(chestN, chestSign); f.cp = Math.asin(Math.max(-1, Math.min(1, cf.y))) * 180 / Math.PI; }
        if (joints.length && limbs.length) {
          let best = Infinity;
          const jp = joints.map((j) => { j.bone.getWorldPosition(tmp); return [tmp.x, tmp.y, tmp.z, j.r]; });
          for (const lb of limbs) {
            lb.a.getWorldPosition(tmp); const a = [tmp.x, tmp.y, tmp.z];
            lb.b.getWorldPosition(tmp); const b = [tmp.x, tmp.y, tmp.z];
            for (const [u, rad] of [[0.4, 0.035], [0.7, 0.035], [1.0, 0.045]]) {
              const x = a[0] + (b[0] - a[0]) * u, y = a[1] + (b[1] - a[1]) * u, z = a[2] + (b[2] - a[2]) * u;
              for (const j of jp) {
                const d = Math.hypot(x - j[0], y - j[1], z - j[2]) - rad - j[3];
                if (d < best) best = d;
              }
            }
          }
          f.pc = best;
        }
        P.frames.push(f);
      } catch (e) { P.err = String(e); }
    }
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
  P.start = () => { P.frames = []; P.on = true; };
  P.stop = () => { P.on = false; const out = P.frames; P.frames = []; return out; };
  // Synthetic speech envelope: syllables (~4.5 Hz) in phrases with pauses; deterministic.
  P.talk = (sec) => new Promise((res) => {
    L.debug.setState('speaking');
    const t0 = performance.now();
    const step = () => {
      const t = (performance.now() - t0) / 1000;
      if (t > sec) { L.setAmp(0); L.debug.setState('idle'); res(true); return; }
      const phrase = t % 3.4;
      const on = phrase < 2.6 ? 1 : 0;
      const syl = 0.5 + 0.5 * Math.sin(2 * Math.PI * 4.5 * t + 1.3 * Math.sin(0.7 * t));
      L.setAmp(on * (0.15 + 0.75 * syl));
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
  P.cursorTimer = null;
  P.cursor = (nx, ny) => {
    clearInterval(P.cursorTimer);
    if (nx === null) return;
    let k = 0;
    const inside = Math.abs(nx) <= 1 && Math.abs(ny) <= 1;
    P.cursorTimer = setInterval(() => { k++; window.__setCursor(nx + (k % 2 ? 0.01 : -0.01), ny, false, inside); }, 33);
  };
  return { ok: true, joints: joints.length, limbs: limbs.length, headSign, chest: !!chestN,
           gazeApi: typeof window.__setGazeTarget === 'function' };
}
"""


class Probe:
    def __init__(self, page, gaze_depth):
        self.page = page
        self.gaze_depth = gaze_depth
        self.info = page.evaluate(SAMPLER_JS, gaze_depth)
        if self.info.get("error"):
            raise RuntimeError(self.info["error"])

    def js(self, code, arg=None):
        return self.page.evaluate(code, arg) if arg is not None else self.page.evaluate(code)

    def wait(self, sec):
        self.page.wait_for_timeout(int(sec * 1000))

    def now(self):
        return self.js("() => performance.now() / 1000")

    def reset(self, settle=1.5):
        self.js("""() => { const L = window.__lucy, P = window.__probe;
            P.cursor(null); P.target = null; P.cmd = { vcmd: 0, sign: 0 };
            if (typeof window.__setGazeTarget === 'function') window.__setGazeTarget(null);
            L.debug.setLocomotion('stop'); L.debug.stop(); L.setAmp(0); L.debug.setState('idle');
            // Same idle-choreography clock at every case start (repeatable idle behaviours).
            if (L.engine.idleChoreo) L.engine.idleChoreo.interrupt(); }""")
        self.wait(settle)

    def record(self, fn):
        self.js("() => window.__probe.start()")
        marks = fn() or {}
        frames = self.js("() => window.__probe.stop()")
        return frames, marks

    def walk(self, speed, sign, sec):
        d = "right" if sign > 0 else "left"
        self.js("""([d, v, s]) => { const L = window.__lucy, P = window.__probe;
            P.cmd = { vcmd: v, sign: s };
            if (typeof L.debug.setWalkSpeed === 'function') L.debug.setWalkSpeed(v);
            L.debug.setLocomotion(d, v); }""", [d, speed, sign])
        self.wait(sec)

    def stop_walk(self):
        return self.js("""() => { const L = window.__lucy, P = window.__probe;
            P.cmd = { vcmd: 0, sign: 0 }; L.debug.setLocomotion('stop'); return performance.now() / 1000; }""")


def run_cases(probe: Probe, speeds, only=None):
    cases = {}
    want = (lambda n: only is None or n in only)

    if want("idle"):
        probe.reset()
        fr, _ = probe.record(lambda: probe.wait(30))
        c = common_stats(fr)
        c.update(breath_stats(fr))
        cases["idle"] = c
        probe.raw["idle"] = fr

    if want("talk"):
        probe.reset()
        fr, _ = probe.record(lambda: probe.js("(s) => window.__probe.talk(s)", TALK_S))
        c = common_stats(fr)
        c["gestures"] = sum(1 for a, b in zip(fr, fr[1:]) if b.get("up") and not a.get("up"))
        cases["talk"] = c
        probe.raw["talk"] = fr

    for i, v in enumerate(speeds):
        name = f"walk_{int(v)}"
        if not want(name) and not want("walk"):
            continue
        probe.reset()
        sign = 1 if i % 2 == 0 else -1
        fr, _ = probe.record(lambda: (probe.walk(v, sign, 4.5), probe.stop_walk(), probe.wait(0.3)) and None)
        walking = [f for f in fr if f.get("vcmd", 0) > 0]
        c = common_stats(fr)
        c.update(slip_stats(walking))
        c["stride"] = stride_stats(walking)
        cases[name] = c
        probe.raw[name] = fr

    if want("walk_startstop"):
        probe.reset()
        marks = {}

        def go():
            marks["start"] = probe.now()
            probe.walk(speeds[len(speeds) // 2], 1, 3.0)
            marks["stop"] = probe.stop_walk()
            probe.wait(1.5)
            return marks
        fr, marks = probe.record(go)
        start = [f for f in fr if marks["start"] <= f["t"] <= marks["start"] + 0.6 and f.get("vcmd", 0) > 0]
        c = common_stats(fr)
        st = slip_stats(start, settle_s=0.0)
        c["start_slip"] = st.get("slip")
        c.update(stop_stats(fr, marks["stop"]))
        cases["walk_startstop"] = c
        probe.raw["walk_startstop"] = fr

    if want("stop_during_load"):
        # C5 R1: a stop that arrives while the walk clip is still loading must win (no walking in place).
        probe.reset()
        probe.wait(0.5)
        info = probe.js("""() => { const L = window.__lucy, mv = L.engine.movement;
            const keys = [...mv._clipCache.keys()].filter(k => /walk/i.test(k));
            keys.forEach(k => { mv._clipCache.delete(k); if (mv._baseClipCache) mv._baseClipCache.delete(k); });
            L.debug.setLocomotion('right', 300); L.debug.setLocomotion('stop');
            return { cleared: keys.length }; }""")
        probe.wait(1.5)
        base = probe.js("() => String(window.__lucy.engine.movement.baseUrl || '')")
        cases["stop_during_load"] = {"cleared": info.get("cleared"), "base": base,
                                     "walk_in_place": bool(re.search("walk", base, re.I))}

    if want("gaze"):
        probe.reset()
        api = bool(probe.info.get("gazeApi"))
        holds = []

        def go():
            for nx, ny in GAZE_TARGETS:
                t0 = probe.now()
                probe.js("""([x, y, api]) => { const P = window.__probe; P.target = [x, y];
                    if (api) window.__setGazeTarget(x, y); else P.cursor(x, y); }""", [nx, ny, api])
                probe.wait(GAZE_HOLD_S)
                holds.append((f"{nx:+.1f},{ny:+.1f}", t0, probe.now()))
            probe.js("""([api]) => { const P = window.__probe; P.target = null;
                if (api) window.__setGazeTarget(null); }""", [api])
            follow = []
            for nx in (-2.5, 2.5):
                t0 = probe.now()
                probe.js("([x]) => window.__probe.cursor(x, 0.6)", [nx])
                probe.wait(1.5)
                follow.append((t0, probe.now()))
            probe.js("() => window.__probe.cursor(null)")
            return {"follow": follow}
        fr, marks = probe.record(go)
        c = common_stats(fr)
        c.update(gaze_stats(fr, holds))
        c.update(follow_stats(fr, *marks["follow"]))
        c["gaze_mode"] = "target" if api else "cursor"
        c["gaze_depth_m"] = probe.gaze_depth
        cases["gaze"] = c
        probe.raw["gaze"] = fr

    if want("hold"):
        probe.reset()
        marks = {}

        def go():
            marks["t0"] = probe.now()
            probe.js("() => window.__lucy.debug.holdTest()")
            probe.wait(3.5)
            return marks
        fr, marks = probe.record(go)
        c = common_stats(fr)
        c.update(hold_stats(fr, marks["t0"] + 1.6))
        cases["hold"] = c
        probe.raw["hold"] = fr
    return cases


GL_JS = """() => { try { const c = document.createElement('canvas').getContext('webgl');
  const e = c.getExtension('WEBGL_debug_renderer_info');
  return e ? c.getParameter(e.UNMASKED_RENDERER_WEBGL) : ''; } catch (err) { return ''; } }"""


def run_probe(root: Path, model: Path, port: int, speeds, seed: int, gaze_depth: float, only=None,
              size=(300, 450), timeout=120.0, gpu=True):
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    srv = make_server(root / "frontend", model, port)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        with sync_playwright() as p:
            flags = ["--disable-background-timer-throttling", "--disable-renderer-backgrounding"]
            if gpu:   # the desktop pet renders on the GPU at 60 fps; SwiftShader gives ~17 fps
                flags += ["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist"]
            browser = p.chromium.launch(headless=True, args=flags)
            page = browser.new_page(viewport={"width": size[0], "height": size[1]})
            page.add_init_script(SEED_JS.replace("__SEED__", str(int(seed))))
            console = []
            page.on("console", lambda m: m.type in ("error", "warning") and console.append(m.text[:300]))
            page.on("pageerror", lambda e: console.append("pageerror: " + str(e)[:300]))
            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=60000)
            try:
                page.wait_for_function("window.__lucy && window.__lucy.ready === true", timeout=int(timeout * 1000))
            except PlaywrightTimeout as exc:
                raise RuntimeError(f"avatar not ready: {exc.__class__.__name__}; console: {console[-8:]}") from exc
            page.wait_for_function("window.__lucy.engine.movement && window.__lucy.engine.movement.hasBase",
                                   timeout=int(timeout * 1000))
            page.wait_for_timeout(3000)
            renderer = page.evaluate(GL_JS)
            probe = Probe(page, gaze_depth)
            probe.raw = {}
            t0 = time.time()
            cases = run_cases(probe, speeds, only)
            err = page.evaluate("() => window.__probe.err || null")
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
    try:
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True,
                                text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit = ""
    meta = {"tree": str(root), "commit": commit, "seed": seed, "speeds": list(speeds), "gaze_depth_m": gaze_depth,
            "size": list(size), "renderer": renderer, "sampler": probe.info, "wall_s": round(time.time() - t0, 1), "sampler_error": err,
            "thresholds": {"snap_rad_s": SNAP_RAD_S, "wgap_min": WGAP_MIN}}
    return {"meta": meta, "summary": summarize(cases), "cases": cases}, probe.raw


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=str(ROOT), help="tree whose frontend/ is served")
    ap.add_argument("--model", default="", help="VRM file (default: tree model/lucy.vrm, else the main checkout's)")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--out", default="probe.json")
    ap.add_argument("--raw", default="", help="also write per-frame samples here")
    ap.add_argument("--speeds", default=",".join(str(int(s)) for s in DEFAULT_SPEEDS))
    ap.add_argument("--cases", default="", help="comma list: idle,talk,walk,walk_startstop,gaze,hold")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--gaze-depth", type=float, default=0.0)
    ap.add_argument("--swiftshader", action="store_true", help="software GL instead of the GPU (~17 fps)")
    ap.add_argument("--compare", nargs=2, metavar=("A", "B"), help="compare two probe.json files and exit")
    args = ap.parse_args(argv)

    if args.compare:
        a, b = (json.loads(Path(x).read_text(encoding="utf-8")) for x in args.compare)
        res = compare(a, b)
        bad = sorted(res["rows"], key=lambda r: -r["rel"])[:10]
        print(json.dumps({"ok": res["ok"], "worst": res["worst"], "top": bad}, indent=2))
        return 0 if res["ok"] else 1

    root = Path(args.root).resolve()
    model = Path(args.model) if args.model else default_model(root)
    if not model.is_file():
        print(f"model not found: {model}", file=sys.stderr)
        return 2
    speeds = [float(s) for s in args.speeds.split(",") if s.strip()]
    only = {c.strip() for c in args.cases.split(",") if c.strip()} or None
    data, raw = run_probe(root, model, args.port, speeds, args.seed, args.gaze_depth, only,
                          gpu=not args.swiftshader)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2), encoding="utf-8")
    if args.raw:
        Path(args.raw).write_text(json.dumps(raw), encoding="utf-8")
    print(json.dumps(data["summary"], indent=2))
    print(f"probe: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
