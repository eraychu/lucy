"""avatar_page_probe: offscreen probe of the REAL avatar page (`/` = what the desktop body loads) with a fake WebSocket.

Lucy's own windows cannot be screen-captured, so this loads the page the pet shell loads (`frontend/index.html`,
mode 'full') in headless Chromium (Playwright, software GL) against a static server contained to `frontend/`, and feeds
it the SAME messages the Python body sends over the websocket (`{"type":"action","id":..,"params":{..}}`,
`{"type":"posture","base":..}`, `{"type":"state","value":..}`, `{"type":"view_role",..}`), plus the shell calls the pet
makes by script (`__lucy.setLocomotion`). Lucy herself is not started; nothing but 127.0.0.1 is touched.

Determinism: the page clock is VIRTUAL. An init script replaces `performance.now` and `requestAnimationFrame`; the probe
advances the page one frame at a time (`__run(n, dt)`, dt = 1/30 s), so the mixers, the springs and the idle behaviour see
exactly the same time steps in every run, whatever the machine load is. Math.random is keyed by frame and call site. Only asynchronous loads
(clip fetch, VRM) run in real time: they are awaited with the page frozen. Every frame the sampler records the local
rotation of every humanoid bone, world rotations of the main bones, hips / hand / foot / hair world positions, the mixer
weights and the expression values.

Variants: a tree can be served with text edits applied to some files (`Variant(overrides=...)`), e.g. A3's hunks reverted,
so the same scripted run can be compared between two code states (`HEAD` lacks `ownClips.js` entirely).

Usage:
    python tools/avatar_page_probe.py --out-dir <dir>              # the full scenario report (a minute or two)
    python tools/avatar_page_probe.py --out-dir <dir> --only 3,4   # some checks
"""
from __future__ import annotations

import argparse
import contextlib
import json
import math
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.anim_probe import default_model  # noqa: E402

FRONTEND = ROOT / "frontend"
FIX = ROOT / "tests" / "fixtures" / "moves"
DT_MS = 1000.0 / 30.0
DT = 1.0 / 30.0
SEED = 20261212
SIZE = (360, 540)
_MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".mjs": "text/javascript; charset=utf-8", ".json": "application/json", ".css": "text/css",
         ".wasm": "application/wasm", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml"}

SIT_URL = "animations/vrma_gen/mixamo/Sitting_idle.vrma"
HAIR_RE = "hair|skirt"


# ----------------------------------------------------------------- static server (frontend only, optional overrides)

def make_server(frontend: Path, model: Path, overrides: dict[str, bytes] | None = None) -> ThreadingHTTPServer:
    """127.0.0.1 on a free port. `/` is index.html, `/model.vrm` the model, `/static/<path>` a file inside `frontend`
    (a path leaving it is a 404). `overrides` = {"js/avatar.js": bytes}: served instead of the file on disk."""
    frontend = frontend.resolve()
    over = dict(overrides or {})

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_a):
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
                return self._send(200, over.get("index.html") or (frontend / "index.html").read_bytes(), _MIME[".html"])
            if path == "/model.vrm":
                return self._send(200, model.read_bytes())
            if path.startswith("/api/"):
                return self._send(200, b"{}", "application/json")
            if path.startswith("/static/"):
                rel = unquote(path[len("/static/"):])
                if rel in over:
                    return self._send(200, over[rel], _MIME.get(Path(rel).suffix.lower(), "application/octet-stream"))
                target = (frontend / rel).resolve()
                if frontend in target.parents and target.is_file():
                    return self._send(200, target.read_bytes(),
                                      _MIME.get(target.suffix.lower(), "application/octet-stream"))
            return self._send(404, b"not found", "text/plain")

    class Srv(ThreadingHTTPServer):
        allow_reuse_address = False
        daemon_threads = True

        def handle_error(self, request, client_address):   # the browser closing a connection mid-reply is not news
            return

    return Srv(("127.0.0.1", 0), H)


def a3_reverted_overrides(frontend: Path = FRONTEND) -> dict[str, bytes]:
    """The three live files with ANIM-A3's hunks taken out (text edits on copies in memory, the tree is untouched):
    no additive blend mode, no posture-bound / loop move end (ANIM-A4's loop-on-walk-start stop stays, it is inert then). A clip without the new fields must play the same in both."""
    def rd(rel):
        return (frontend / rel).read_text(encoding="utf-8")

    def sub(text, old, new, rel):
        if old not in text:
            raise RuntimeError(f"a3_reverted_overrides: expected text not found in {rel}: {old[:60]!r}")
        return text.replace(old, new, 1)

    av = rd("js/avatar.js")
    av = sub(av, "          if (pose !== prevPose) endOwnBaseMove(pose);\n", "", "avatar.js")
    av = sub(av, "    if (ownBaseMove && ownBaseMove.id === id) ownBaseMove = null;\n", "", "avatar.js")
    av = sub(av, "        ownBaseMove = kind ? { id, base: kind, layer, loop: !!cb.loop } : null;\n",
             "        void kind;\n", "avatar.js")
    oc = rd("js/vrm/ownClips.js")
    oc = sub(oc, "  if (compiled.blend === 'additive') clip.blendMode = THREE.AdditiveAnimationBlendMode;\n", "", "ownClips.js")
    cu = rd("js/vrm/clipUtils.js")
    cu = sub(cu, "clip.duration, tracks, clip.blendMode);", "clip.duration, tracks);", "clipUtils.js")
    return {"js/avatar.js": av.encode(), "js/vrm/ownClips.js": oc.encode(), "js/vrm/clipUtils.js": cu.encode()}


# ----------------------------------------------------------------- browser side

INIT_JS = r"""
(() => {
  // Math.random keyed by FRAME and CALL SITE: the n-th draw of one call site in frame f is the same number in every run, whatever
  // the other call sites drew. (A plain seeded sequence drifts apart between a page that plays a move and one that does not:
  // the idle behaviour draws a different number of randoms while a move plays, state 'acting'.) Draws made between frames
  // (loads) just count up, so three's uuids stay unique (a constant Math.random would collide the clip uuids).
  const SEED = (__SEED__ >>> 0) || 1;
  let frameNo = 0, counts = Object.create(null);
  const strHash = (str) => { let h = 2166136261; for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; };
  window.__reseed = () => { frameNo = 0; counts = Object.create(null); };   // at release: the load pumped an unknown number of frames
  Math.random = () => {
    const lim = Error.stackTraceLimit; Error.stackTraceLimit = 2;
    const st = ((new Error()).stack || '').replace(/https?:\/\/[^/]+/g, '');   // not the port: two servers, one key
    Error.stackTraceLimit = lim;
    const k = strHash(st); const n = (counts[k] = (counts[k] || 0) + 1);
    let h = Math.imul((SEED ^ Math.imul(frameNo + 1, 0x9E3779B1)) >>> 0, 0x85EBCA6B) ^ k;
    h = Math.imul(h ^ (h >>> 15), 0x2C1B3C6D) ^ Math.imul(n, 0x297A2D39);
    h = Math.imul(h ^ (h >>> 12), 0x297A2D39); h ^= h >>> 15;
    return (h >>> 0) / 4294967296;
  };
  // Virtual clock: performance.now and requestAnimationFrame belong to the probe.
  window.__lucyFullRate = true;   // the page's frame budget (frameBudget.js) must not wait on real timers under a virtual clock
  let vt = 1000; const q = [];
  performance.now = () => vt;
  window.requestAnimationFrame = (cb) => { q.push(cb); return q.length; };
  window.cancelAnimationFrame = () => {};
  const frame = (dt) => {
    vt += dt; frameNo++; counts = Object.create(null); const cbs = q.splice(0);
    for (const cb of cbs) { try { cb(vt); } catch (e) { console.error('raf: ' + (e && e.stack || e)); } }
  };
  window.__vc = { frame, auto: true, get t() { return vt; } };
  // The load needs frames to finish: until released they run with dt = 0, so the load takes no animation time and every
  // load starts the same state whatever its real duration was.
  setInterval(() => { if (window.__vc.auto) frame(0); }, 33);
  // The fake socket: what the page SENDS is recorded, what the body would send is pushed with __push.
  window.__sent = []; window.__ws = null; window.__errs = [];
  window.WebSocket = class {
    constructor(url) { this.url = url; this.readyState = 1; window.__ws = this; setTimeout(() => this.onopen && this.onopen({}), 0); }
    send(m) { try { window.__sent.push(Object.assign({ _vt: vt }, JSON.parse(m))); } catch (e) {} }
    close() {}
    addEventListener() {}
  };
  window.__push = (obj) => { if (window.__ws && window.__ws.onmessage) window.__ws.onmessage({ data: JSON.stringify(obj) }); };
  window.addEventListener('error', (e) => window.__errs.push('error: ' + e.message));
  window.addEventListener('unhandledrejection', (e) => window.__errs.push('rejection: ' + (e.reason && e.reason.message || e.reason)));
})();
"""

SAMPLER_JS = r"""
(hairRe) => {
  const L = window.__lucy, E = L.engine, mv = E.movement, vrm = mv.vrm, H = vrm.humanoid;
  const names = Object.keys(H.humanBones || {}).filter((n) => H.getNormalizedBoneNode(n));
  const nodes = {}; for (const n of names) nodes[n] = H.getNormalizedBoneNode(n);
  const WQ = ['hips', 'spine', 'chest', 'neck', 'head', 'leftUpperArm', 'rightUpperArm', 'leftLowerArm', 'rightLowerArm',
              'leftHand', 'rightHand', 'leftUpperLeg', 'rightUpperLeg', 'leftFoot', 'rightFoot'].filter((n) => nodes[n]);
  const POS = ['hips', 'head', 'leftHand', 'rightHand', 'leftFoot', 'rightFoot', 'leftUpperArm', 'rightUpperArm'].filter((n) => nodes[n]);
  const Q = nodes.hips.quaternion.constructor, V = nodes.hips.position.constructor;
  const q = new Q(), v = new V();
  let hair = [];
  try {
    // a few spring bones: three hair chains, three skirt chains (spread along the list)
    const all = [...vrm.springBoneManager.joints].map((j) => j && j.bone).filter(Boolean);
    for (const word of hairRe.split('|')) {
      const re = new RegExp(word, 'i'); const seen = new Set(); const cand = [];
      for (const b of all) if (re.test(b.name || '') && !seen.has(b.name)) { seen.add(b.name); cand.push(b); }
      const step = Math.max(1, Math.floor(cand.length / 3));
      for (let i = 0, n = 0; i < cand.length && n < 3; i += step, n++) hair.push(cand[i]);
    }
  } catch (e) { hair = []; }
  const sumW = (m) => { let s = 0, n = 0; const acts = m._actions || []; const k = m._nActiveActions ?? acts.length;
    for (let i = 0; i < k; i++) { const a = acts[i]; if (a && a.enabled) { const w = a.getEffectiveWeight(); s += w; if (w > 0.001) n++; } }
    return [s, n]; };
  const r5 = (x) => Math.round(x * 1e5) / 1e5;
  const em = vrm.expressionManager;
  const EX = ['happy', 'blink', 'aa', 'ih', 'ou', 'ee', 'oh', 'relaxed'];
  window.__sample = () => {
    const row = { vt: window.__vc.t, q: {}, wq: {}, p: {}, hair: [], x: {} };
    for (const n of names) { const k = nodes[n].quaternion; row.q[n] = [r5(k.x), r5(k.y), r5(k.z), r5(k.w)]; }
    for (const n of WQ) { nodes[n].getWorldQuaternion(q); row.wq[n] = [r5(q.x), r5(q.y), r5(q.z), r5(q.w)]; }
    for (const n of POS) { nodes[n].getWorldPosition(v); row.p[n] = [r5(v.x), r5(v.y), r5(v.z)]; }
    for (const b of hair) { b.getWorldPosition(v); row.hair.push([r5(v.x), r5(v.y), r5(v.z)]); }
    const [wb, nb] = sumW(mv.mixer), [wu, nu] = sumW(mv.upperMixer);
    row.wb = r5(wb); row.nb = nb; row.wu = r5(wu); row.nu = nu;
    row.up = !!mv._upperAction; row.ext = !!mv._external;
    row.pose = L.pose; row.state = L.state; row.base = mv.baseUrl || '';
    if (em) for (const k of EX) { try { const x = em.getValue(k); if (x !== undefined && x !== null) row.x[k] = r5(x); } catch (e) {} }
    return row;
  };
  window.__rows = [];
  // Run n frames of dt ms; `ev` = {frameIndex: {push: msg} | {call: [name, args]} | {win: [name, args]}} applied BEFORE that frame.
  window.__run = (n, dt, rec, ev) => {
    const out = [];
    for (let i = 0; i < n; i++) {
      const e = ev && ev[i];
      if (e) {
        if (e.push) window.__push(e.push);
        if (e.call) { const f = window.__lucy[e.call[0]]; if (f) f.apply(window.__lucy, e.call[1] || []); }
        if (e.win) { const f = window[e.win[0]]; if (f) f.apply(window, e.win[1] || []); }
      }
      window.__vc.frame(dt);
      if (rec) out.push(window.__sample());
    }
    return out;
  };
  return { bones: names.length, hair: hair.map((b) => b.name), world: WQ.length };
}
"""


# ----------------------------------------------------------------- the page

class Page:
    """One page load against a served tree. Frames only advance through `run`."""

    def __init__(self, play, frontend: Path = FRONTEND, model: Path | None = None, overrides=None,
                 served: dict[str, dict] | None = None, size=SIZE, lead: bool = False, seed: int = SEED):
        self.play = play
        self.errors: list[str] = []
        self.served = dict(served or {})
        self.srv = make_server(frontend, model or default_model(ROOT), overrides)
        self.port = self.srv.server_address[1]
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.th.start()
        self.browser = play.chromium.launch(headless=True, args=["--disable-background-timer-throttling",
                                                                 "--disable-renderer-backgrounding"])
        self.page = self.browser.new_page(viewport={"width": size[0], "height": size[1]})
        self.page.add_init_script(INIT_JS.replace("__SEED__", str(int(seed))))
        self.page.on("console", self._console)
        self.page.on("pageerror", lambda e: self.errors.append("pageerror: " + str(e)[:300]))
        self.page.route("**/api/own-moves/**", self._route)
        self.boot(lead)

    def _console(self, m):
        # SwiftShader's "GPU stall due to ReadPixels" performance notes are driver chatter, not page problems
        if m.type in ("error", "warning") and "GL Driver Message" not in m.text:
            self.errors.append(f"{m.type}: {m.text[:300]}")

    # compiled own moves, fetched through the stubbed endpoint (as the real body fetches them)
    def _route(self, r):
        u = r.request.url
        parts = u.split("/api/own-moves/")[-1].split("?")[0].split("/")
        if len(parts) == 2 and parts[1] == "compiled" and parts[0] in self.served:
            r.fulfill(status=200, content_type="application/json", body=json.dumps(self.served[parts[0]]))
        else:
            r.fulfill(status=404, content_type="application/json", body='{"error":"unknown"}')

    def boot(self, lead: bool):
        p = self.page
        p.goto(f"http://127.0.0.1:{self.port}/", wait_until="domcontentloaded", timeout=60000)
        p.wait_for_function("window.__lucy && window.__lucy.ready === true", timeout=150000)
        p.wait_for_function("window.__lucy.engine.movement && window.__lucy.engine.movement.hasBase", timeout=150000)
        p.wait_for_timeout(2500)                                 # later loads (pack, expressions) finish with the page frozen
        p.evaluate("() => { window.__vc.auto = false; window.__reseed(); }")   # from here on only `run` moves time
        self.info = p.evaluate(SAMPLER_JS, HAIR_RE)
        self.push({"type": "view_role", "lead": bool(lead)})   # not the lead: no idle fidgets on the clean baseline
        self.run(75)                                            # 2.5 s: base faded in, gaze / breathing settled

    def close(self):
        for fn in (self.browser.close, self.srv.shutdown, self.srv.server_close):
            with contextlib.suppress(Exception):
                fn()

    # --- driving
    def push(self, msg: dict):
        self.page.evaluate("m => window.__push(m)", msg)

    def run(self, n: int, rec: bool = False, events: dict | None = None) -> list[dict]:
        ev = {int(k): v for k, v in (events or {}).items()}
        return self.page.evaluate("([n, dt, rec, ev]) => window.__run(n, dt, rec, ev)", [int(n), DT_MS, rec, ev])

    def act(self, id_: str, params: dict | None = None, expect: str = "any", timeout: float = 10.0) -> bool:
        """Send an action message and wait (real time, page frozen) until the body has started it (or answered)."""
        n0 = self.page.evaluate("() => window.__sent.length")
        self.push({"type": "action", "id": id_, "params": params or {}})
        return self.wait_started(expect, n0, timeout)

    def wait_started(self, expect: str, n0: int, timeout: float = 10.0) -> bool:
        cond = {"upper": "mv._upperAction", "ext": "mv._external", "any": "(mv._upperAction || mv._external)"}[expect]
        t0 = time.time()
        while time.time() - t0 < timeout:
            ok = self.page.evaluate("(n0) => { const mv = window.__lucy.engine.movement; return !!(" + cond +
                                    ") || window.__sent.slice(n0).some(m => m.type === 'action_done'); }", n0)
            if ok:
                return True
            self.page.wait_for_timeout(30)
        return False

    def wait_base(self, url_part: str, timeout: float = 20.0) -> bool:
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.page.evaluate("(u) => (window.__lucy.engine.movement.baseUrl || '').includes(u)", url_part):
                return True
            self.page.wait_for_timeout(30)
        return False

    def posture(self, base: str, settle: int = 60) -> list[dict]:
        """The posture message the backend PostureMachine sends; waits for the base clip to load (page frozen), then
        runs `settle` frames (fade 0.35 s, ground snap, springs) and returns them recorded."""
        self.push({"type": "posture", "base": base, "source": "probe"})
        self.wait_base({"sitting": "Sitting_idle", "standing": "Idle.vrma"}.get(base, base))
        return self.run(settle, rec=True)

    def done_msgs(self, id_: str) -> list[dict]:
        return self.page.evaluate("id => window.__sent.filter(m => m.type === 'action_done' && m.id === id)", id_)

    def sent(self) -> list[dict]:
        return self.page.evaluate("() => window.__sent")

    def call(self, name: str, *args):
        return self.page.evaluate("([n, a]) => window.__lucy[n](...a)", [name, list(args)])

    def shot(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(path))

    def page_errors(self) -> list[str]:
        return self.errors + self.page.evaluate("() => window.__errs")


# ----------------------------------------------------------------- pure analysis (no browser)

def qang(a, b) -> float:
    """Rotation angle (rad) between two quaternions [x, y, z, w]. Both are normalised first (the samples are rounded to 5
    decimals) and the angle is taken with atan2, which stays exact near 0 where acos(dot) loses it."""
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    a = [x / na for x in a]
    b = [x / nb for x in b]
    if sum(x * y for x, y in zip(a, b)) < 0:
        b = [-x for x in b]
    return 4.0 * math.atan2(math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b))),
                            math.sqrt(sum((x + y) ** 2 for x, y in zip(a, b))))


def deg(a, b) -> float:
    return math.degrees(qang(a, b))


def bone_dev(rows_a: list[dict], rows_b: list[dict], bones=None, lo: int = 0, hi: int | None = None) -> dict:
    """Frame-aligned deviation of two recordings: max over frames of the local-rotation angle (degrees) per bone, the
    worst bone, and the max hips world height difference (mm)."""
    hi = min(len(rows_a), len(rows_b)) if hi is None else min(hi, len(rows_a), len(rows_b))
    per: dict[str, float] = {}
    hip = 0.0
    for i in range(lo, hi):
        qa, qb = rows_a[i]["q"], rows_b[i]["q"]
        for b in (bones or qa.keys()):
            if b in qa and b in qb:
                d = deg(qa[b], qb[b])
                if d > per.get(b, 0.0):
                    per[b] = d
        hip = max(hip, abs(rows_a[i]["p"]["hips"][1] - rows_b[i]["p"]["hips"][1]) * 1000)
    worst = max(per.items(), key=lambda kv: kv[1]) if per else ("", 0.0)
    return {"max_deg": round(worst[1], 4), "worst_bone": worst[0], "hips_y_mm": round(hip, 3),
            "frames": hi - lo, "per_bone": {k: round(v, 3) for k, v in per.items()}}


def bone_range(rows: list[dict], bones=None) -> dict[str, float]:
    """Own range of motion per bone inside one recording: max angle (deg) between any frame and the first one."""
    out: dict[str, float] = {}
    if not rows:
        return out
    q0 = rows[0]["q"]
    for r in rows:
        for b in (bones or q0.keys()):
            d = deg(q0[b], r["q"][b])
            if d > out.get(b, 0.0):
                out[b] = d
    return out


def speed_peak(rows: list[dict], bones=None) -> tuple[float, str]:
    """Peak frame-to-frame angular speed (rad/s) of a local bone rotation, at the fixed 1/30 s step."""
    best = (0.0, "")
    for a, b in zip(rows, rows[1:]):
        for n in (bones or a["q"].keys()):
            v = qang(a["q"][n], b["q"][n]) / DT
            if v > best[0]:
                best = (v, n)
    return best


def hair_motion(rows: list[dict]) -> float:
    """Total world-position variance (mm^2, summed over x/y/z and the sampled hair bones) over a recording."""
    if not rows or not rows[0]["hair"]:
        return 0.0
    tot = 0.0
    for k in range(len(rows[0]["hair"])):
        for ax in range(3):
            xs = [r["hair"][k][ax] * 1000 for r in rows]
            m = sum(xs) / len(xs)
            tot += sum((x - m) ** 2 for x in xs) / len(xs)
    return tot


def compile_fixture(name: str, **patch) -> dict:
    """tests/fixtures/moves/<name>.json (a script) compiled the way the body store does; `patch` edits the script first."""
    from core.mind import move_clip, move_script
    s = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    s.update(patch)
    r = move_script.compile_script(s)
    if not r["ok"]:
        raise SystemExit(f"{name}: {r['errors']}")
    c = move_clip.compile(r["clip"])
    c.setdefault("rev", 1)
    return c


def play_params(c: dict, layer: str | None = None) -> dict:
    return {"clip": f"lucyclip:{c['id']}@{c.get('rev', 1)}", "layer": layer or c.get("layer", "upper"), "expr": True}


# ----------------------------------------------------------------- scripted timelines (paired runs)

LEGS = ("leftUpperLeg", "leftLowerLeg", "leftFoot", "leftToes", "rightUpperLeg", "rightLowerLeg", "rightFoot", "rightToes")


def timeline(pg: Page, steps: list[dict], control: bool = False, shot_dir: Path | None = None) -> dict:
    """Run a step list on a page and record every frame. `control=True` skips the steps that only the test page does
    (`act`, `shot`, and anything with `"test_only": True`) but runs the SAME frames, so row i of a control page and row i of
    a test page are the same virtual instant (the base mixer, breathing, gaze and springs do not depend on the clip)."""
    rows: list[dict] = []
    marks: dict[str, int] = {}
    for st in steps:
        if "run" in st:
            rows += pg.run(st["run"], rec=True, events=st.get("events"))
        elif "mark" in st and "until_done" not in st:
            marks[st["mark"]] = len(rows)
        elif "posture" in st:
            rows += pg.posture(st["posture"], st.get("settle", 60))
        elif "act" in st:
            if not control:
                pg.act(st["act"], st.get("params"), st.get("expect", "any"))
        elif "push" in st:
            if not (control and st.get("test_only")):
                pg.push(st["push"])
        elif "win" in st:
            pg.page.evaluate("([n, a]) => { const f = window[n]; if (f) f.apply(window, a); }", st["win"])
        elif "call" in st:
            if not (control and st.get("test_only")):
                pg.call(st["call"][0], *st["call"][1:])
        elif "until_done" in st:
            n0, got = 0, False
            cap = st.get("max", 420)
            while n0 < cap and not got:
                rows += pg.run(6, rec=True)
                n0 += 6
                got = bool(pg.done_msgs(st["until_done"]))
            marks[st.get("mark", "done_" + st["until_done"])] = len(rows)
        elif "shot" in st:
            if not control and shot_dir is not None:
                pg.shot(shot_dir / st["shot"])
    return {"rows": rows, "marks": marks, "dones": [m for m in pg.sent() if m.get("type") == "action_done"]}


def own_params(c: dict, layer: str | None = None) -> dict:
    return play_params(c, layer)


def load_compiled(name: str) -> dict:
    c = json.loads((FIX / f"{name}.compiled.json").read_text(encoding="utf-8"))
    c.setdefault("rev", 1)
    return c


def served_of(*cs: dict) -> dict[str, dict]:
    return {c["id"]: c for c in cs}


def verdict(ok: bool) -> str:
    return "verified offscreen" if ok else "DEFECT"


def _worst(devs: dict) -> str:
    return f"{devs['max_deg']:.3f} deg ({devs['worst_bone']})"


def _pair(play, served, steps, shot_dir=None, lead=False, size=SIZE, overrides=None):
    """Control page + test page over the same steps. Returns (control timeline, test timeline, errors)."""
    errs: list[str] = []
    out = []
    for control in (True, False):
        pg = Page(play, served=served, lead=lead, size=size, overrides=overrides)
        try:
            out.append(timeline(pg, steps, control=control, shot_dir=shot_dir))
        finally:
            errs += pg.page_errors()
            pg.close()
    return out[0], out[1], errs


def _driven(c: dict) -> list[str]:
    return [b for b in c["bones"] if b not in ("hips",)]


# --- 1: regression -------------------------------------------------------------------------------------------------

def reg_steps(old: dict, old2: dict, short: bool = False) -> list[dict]:
    """Stock gestures and own moves WITHOUT the new fields, standing and seated, through the real message path."""
    st: list[dict] = [{"run": 30}, {"mark": "s_wave"}, {"act": "wave", "params": {}}, {"run": 70 if short else 130},
                      {"mark": "s_nod"}, {"act": "nod", "params": {}}, {"run": 60 if short else 100},
                      {"mark": "s_own_up"}, {"act": old["id"], "params": own_params(old)}, {"run": 70 if short else 90}]
    if not short:
        st += [{"mark": "s_own_full"}, {"act": old["id"], "params": own_params(old, "full")}, {"run": 90},
               {"mark": "s_own2"}, {"act": old2["id"], "params": own_params(old2)}, {"run": 100}]
    st += [{"posture": "sitting"}, {"mark": "t_nod"}, {"act": "nod", "params": {}}, {"run": 60 if short else 100},
           {"mark": "t_own"}, {"act": old["id"], "params": own_params(old)}, {"run": 70 if short else 100},
           {"mark": "t_end"}, {"run": 10}]
    return st


def check1(play, out_dir: Path, short: bool = False) -> dict:
    old, old2 = load_compiled("own_test_wave"), load_compiled("own_test_nod_shrug")
    new_keys = [k for c in (old, old2) for k in ("base", "blend", "loop") if k in c]
    served = served_of(old, old2)
    steps = reg_steps(old, old2, short)
    res = {}
    runs = {}
    errs: list[str] = []
    for name, over in (("tree", None), ("tree_again", None), ("a3_reverted", a3_reverted_overrides())):
        pg = Page(play, served=served, overrides=over)
        try:
            runs[name] = timeline(pg, steps)
        finally:
            errs += pg.page_errors()
            pg.close()
    a, a2, b = runs["tree"], runs["tree_again"], runs["a3_reverted"]
    noise = bone_dev(a["rows"], a2["rows"])
    vs = bone_dev(a["rows"], b["rows"])
    seg = {}
    mk = sorted(a["marks"].items(), key=lambda kv: kv[1])
    for (n, lo), (_n2, hi) in zip(mk, mk[1:]):
        d = bone_dev(a["rows"], b["rows"], lo=lo, hi=hi)
        seg[n] = [d["max_deg"], d["hips_y_mm"]]
    same_done = [(m["id"], m["ok"], m["aborted"], m["reason"]) for m in a["dones"]] == \
                [(m["id"], m["ok"], m["aborted"], m["reason"]) for m in b["dones"]]
    ok_done = all(m["ok"] for m in a["dones"])
    tol = max(0.05, 2 * noise["max_deg"])
    ok = vs["max_deg"] <= tol and vs["hips_y_mm"] <= 0.2 and same_done and not new_keys
    res.update({"frames": len(a["rows"]), "new_keys_in_old_clips": new_keys,
                "noise_tree_vs_tree_deg": noise["max_deg"], "noise_hips_mm": noise["hips_y_mm"],
                "tree_vs_a3_reverted_deg": vs["max_deg"], "worst_bone": vs["worst_bone"], "hips_y_mm": vs["hips_y_mm"],
                "per_segment_deg_mm": seg, "action_done_identical": same_done, "all_done_ok": ok_done,
                "done": [(m["id"], m["ok"], round(m.get("played_s", 0), 2), m["reason"]) for m in a["dones"]],
                "tolerance_deg": tol, "verdict": verdict(ok), "errors": errs})
    return res


# --- 2: a standing-authored upper move over sitting (today's override path) ------------------------------------------

def check2(play, out_dir: Path) -> dict:
    moves = [load_compiled("own_test_wave"), load_compiled("own_test_nod_shrug"), load_compiled("own_test_bow")]
    steps: list[dict] = [{"run": 20}, {"mark": "stand_ref"}, {"run": 20}, {"posture": "sitting", "settle": 90}, {"mark": "sit_ref"}, {"run": 30}]
    for c in moves:
        steps += [{"mark": "pre_" + c["id"]}, {"run": 5}, {"act": c["id"], "params": own_params(c, "upper")},
                  {"mark": c["id"]}, {"run": int(c["duration_s"] * 30) // 2},
                  {"shot": f"standing_authored_{c['id']}_over_sit.png"}, {"run": int(c["duration_s"] * 30) // 2 + 70}]
    pg = Page(play, served=served_of(*moves))
    try:
        tl = timeline(pg, steps, shot_dir=out_dir)
        errs = pg.page_errors()
    finally:
        pg.close()
    rows, mk = tl["rows"], tl["marks"]
    stand_q = rows[mk["stand_ref"]]["q"]
    out: dict = {"moves": {}}
    idle_range = bone_range(rows[mk["sit_ref"]:mk["sit_ref"] + 30])
    out["seated_idle_own_range_deg"] = round(max(idle_range.values()), 2)
    for c in moves:
        lo = mk[c["id"]]
        hi = lo + int(c["duration_s"] * 30)
        ref = rows[mk["pre_" + c["id"]]]["q"]
        best = {}
        for b in _driven(c):
            if b not in ref:
                continue
            pk = max(range(lo, min(hi, len(rows))), key=lambda i: deg(rows[i]["q"][b], ref[b]))
            d_sit = deg(rows[pk]["q"][b], ref[b])
            d_stand = deg(rows[pk]["q"][b], stand_q[b])
            seat_vs_stand = deg(ref[b], stand_q[b])
            best[b] = (round(d_sit, 1), round(d_stand, 1), round(seat_vs_stand, 1))
        # the bones the move does NOT drive must stay: leg / hips deviation from the seated reference
        others = {b: round(max(deg(rows[i]["q"][b], ref[b]) for i in range(lo, min(hi, len(rows)))), 2)
                  for b in LEGS if b in ref}
        hips_mm = max(abs(rows[i]["p"]["hips"][1] - rows[lo - 1]["p"]["hips"][1]) for i in range(lo, min(hi, len(rows)))) * 1000
        top = sorted(best.items(), key=lambda kv: -kv[1][0])[:4]
        out["moves"][c["id"]] = {"driven_bone: [dev_from_seated_deg, dev_from_standing_deg, seated_vs_standing_deg]":
                                 {k: list(v) for k, v in top},
                                 "legs_max_dev_deg": max(others.values()) if others else 0.0,
                                 "hips_y_dev_mm": round(hips_mm, 2)}
    out["errors"] = errs
    out["verdict"] = "quantified (today's behaviour, unchanged)"
    return out


# --- 3: base: sit -------------------------------------------------------------------------------------------------

BODY_TOL_DEG = 0.25     # paired runs are bit-identical until the clip acts: anything above this is the clip's doing
HOLD_TOL_DEG = 0.5
HIPS_TOL_MM = 1.0


def _win_dev(ctrl, test, lo, hi, bones=None):
    return bone_dev(ctrl["rows"], test["rows"], bones=bones, lo=lo, hi=hi)


def _weights(rows: list[dict], i: int) -> dict:
    r = rows[i]
    return {"wu": r["wu"], "nu": r["nu"], "up": r["up"], "ext": r["ext"], "wb": r["wb"], "nb": r["nb"]}


def _legs_dev(ctrl, test, lo, hi):
    return bone_dev(ctrl["rows"], test["rows"], bones=[b for b in LEGS if b in ctrl["rows"][0]["q"]], lo=lo, hi=hi)


def check3(play, out_dir: Path, short: bool = False) -> dict:
    c = compile_fixture("a3_seated_wave")
    dur = int(round(c["duration_s"] * 30))
    steps = [{"posture": "sitting"}, {"run": 30}, {"mark": "start"}, {"act": c["id"], "params": own_params(c)},
             {"run": 45}, {"shot": "seated_wave_mid.png"}, {"run": dur - 45 + 12}, {"mark": "end"}, {"run": 30},
             {"mark": "tail"}, {"run": 60}, {"shot": "seated_wave_after.png"}]
    ctrl, test, errs = _pair(play, served_of(c), steps, shot_dir=out_dir, size=(360, 540))
    s, e, t = test["marks"]["start"], test["marks"]["end"], test["marks"]["tail"]
    legs = _legs_dev(ctrl, test, s, e)
    during = _win_dev(ctrl, test, s, e)
    torso = _win_dev(ctrl, test, s, e, bones=["hips", "spine", "chest", "upperChest"])
    tail = _win_dev(ctrl, test, t, t + 60)
    hand_travel = max(math.dist(test["rows"][i]["p"]["rightHand"], ctrl["rows"][i]["p"]["rightHand"]) for i in range(s, e))
    seated_y = ctrl["rows"][s]["p"]["hips"][1]
    done = [m for m in test["dones"] if m["id"] == c["id"]]
    w_end = _weights(test["rows"], t + 59)
    ok = (legs["max_deg"] <= BODY_TOL_DEG and during["hips_y_mm"] <= HIPS_TOL_MM and torso["max_deg"] <= BODY_TOL_DEG
          and hand_travel >= 0.15 and tail["max_deg"] <= HOLD_TOL_DEG and tail["hips_y_mm"] <= HIPS_TOL_MM
          and w_end["wu"] == 0 and w_end["nu"] == 0 and not w_end["up"] and w_end["wb"] == 1
          and len(done) == 1 and done[0]["ok"] and all(r["pose"] == "sitting" for r in test["rows"][s:t + 60]))
    return {"clip": f"{c['id']} base={c.get('base')} {dur} frames", "legs_max_dev_deg": legs["max_deg"],
            "hips_y_dev_mm_during": during["hips_y_mm"], "torso_max_dev_deg": torso["max_deg"],
            "seated_hips_y_m": round(seated_y, 4), "right_hand_travel_vs_control_m": round(hand_travel, 3),
            "after_end_2s_all_bones_max_dev_deg": tail["max_deg"], "after_end_worst_bone": tail["worst_bone"],
            "after_end_hips_mm": tail["hips_y_mm"], "weights_at_end": w_end,
            "done": [(m["ok"], m["played_s"], m["reason"]) for m in done], "verdict": verdict(ok), "errors": errs}


# --- 4: additive upper move ---------------------------------------------------------------------------------------

EYES = ("leftEye", "rightEye", "jaw")       # follow the head (look-at), not the move
ARM_CLEAR = ("leftUpperArm", "rightUpperArm", "leftLowerArm", "rightLowerArm", "leftHand", "rightHand")   # BodyLayer: skirt clearance
ANIM_OWNED = ("neck",)                       # animationManager writes neck.rotation absolutely every frame (a clip's neck is lost)


def _clip_delta_deg(c: dict, bone: str, frame: int) -> float:
    q = c["bones"][bone]
    k = max(0, min(frame, len(q) // 4 - 1)) * 4
    return math.degrees(qang(q[k:k + 4], [0, 0, 0, 1]))


def check4(play, out_dir: Path, short: bool = False) -> dict:
    add = compile_fixture("a3_upper_nod_shrug_add")
    dur = int(round(add["duration_s"] * 30))
    plays = 1 if short else 3
    steps: list[dict] = []
    for where in ("sit", "stand"):
        steps += [{"posture": "sitting" if where == "sit" else "standing"}, {"run": 30}]
        for k in range(plays):
            tag = f"{where}{k}"
            steps += [{"mark": tag}, {"act": add["id"], "params": own_params(add)}, {"run": 50}]
            if k == 0:
                steps += [{"shot": f"additive_{where}_mid.png"}]
            steps += [{"run": dur - 50 + 10}, {"mark": tag + "_end"}, {"run": 30}, {"mark": tag + "_tail"}, {"run": 15}]
    ctrl, test, errs = _pair(play, served_of(add), steps, shot_dir=out_dir, size=(360, 540))
    driven = _driven(add)
    rows_t, rows_c, mk = test["rows"], ctrl["rows"], test["marks"]
    out: dict = {"driven_bones": driven, "plays": {}}
    worst = {"others": 0.0, "tail": 0.0, "tail_hips": 0.0, "add_err": 0.0, "driven_peak": 0.0, "snap_ratio": 0.0}
    for where in ("sit", "stand"):
        for k in range(plays):
            tag = f"{where}{k}"
            s, e, t = mk[tag], mk[tag + "_end"], mk[tag + "_tail"]
            others = [b for b in rows_t[0]["q"] if b not in driven and b not in EYES and b not in ARM_CLEAR]
            oth = bone_dev(rows_c, rows_t, bones=others, lo=s, hi=e)
            arms = bone_dev(rows_c, rows_t, bones=list(ARM_CLEAR), lo=s, hi=e)
            dv = bone_dev(rows_c, rows_t, bones=[b for b in driven if b not in ANIM_OWNED], lo=s, hi=e)
            tl = bone_dev(rows_c, rows_t, lo=t, hi=t + 15)
            err = 0.0
            for i in range(s + 12, s + dur - 12):
                for b in driven:
                    if b in ANIM_OWNED:
                        continue
                    want = _clip_delta_deg(add, b, i - s + 1)
                    got = deg(rows_t[i]["q"][b], rows_c[i]["q"][b])
                    err = max(err, abs(want - got))
            neck_want = max(_clip_delta_deg(add, "neck", i - s + 1) for i in range(s + 12, s + dur - 12)) if "neck" in add["bones"] else 0.0
            neck_got = max(deg(rows_t[i]["q"]["neck"], rows_c[i]["q"]["neck"]) for i in range(s + 12, s + dur - 12)) if "neck" in add["bones"] else 0.0
            sp_t = speed_peak(rows_t[s:e], driven)[0]
            sp_c = speed_peak(rows_c[s:e], driven)[0]
            out["plays"][tag] = {"non_driven_max_dev_deg": oth["max_deg"], "non_driven_worst": oth["worst_bone"],
                                 "arms_reaction_deg_bodyLayer_skirt_clearance": arms["max_deg"],
                                 "driven_max_dev_deg": dv["max_deg"], "delta_vs_clip_err_deg": round(err, 3),
                                 "neck_delta_wanted_vs_shown_deg": [round(neck_want, 2), round(neck_got, 2)],
                                 "after_end_all_bones_dev_deg": tl["max_deg"], "after_end_hips_mm": tl["hips_y_mm"],
                                 "driven_peak_rad_s_test_vs_ctrl": [round(sp_t, 2), round(sp_c, 2)],
                                 "weights_after": _weights(rows_t, t + 14)}
            worst["others"] = max(worst["others"], oth["max_deg"])
            worst["tail"] = max(worst["tail"], tl["max_deg"])
            worst["tail_hips"] = max(worst["tail_hips"], tl["hips_y_mm"])
            worst["add_err"] = max(worst["add_err"], err)
            worst["driven_peak"] = max(worst["driven_peak"], dv["max_deg"])
            worst["snap_ratio"] = max(worst["snap_ratio"], sp_t - sp_c)
    w_ok = all(p["weights_after"]["wu"] == 0 and p["weights_after"]["nu"] == 0 and not p["weights_after"]["up"]
               and p["weights_after"]["wb"] == 1 for p in out["plays"].values())
    done = [(m["ok"], m["played_s"]) for m in test["dones"] if m["id"] == add["id"]]
    out.update({"worst": {k: round(v, 3) for k, v in worst.items()}, "done": done, "weights_normal_after_every_play": w_ok})
    ok = (worst["others"] <= BODY_TOL_DEG and worst["tail"] <= HOLD_TOL_DEG and worst["tail_hips"] <= HIPS_TOL_MM
          and worst["add_err"] <= 1.0 and worst["driven_peak"] >= 4.0 and w_ok and len(done) == 2 * plays
          and all(d[0] for d in done))
    out.update({"verdict": verdict(ok), "errors": errs})
    return out


# --- 5: loops, stop, walk, posture change --------------------------------------------------------------------------

def _dones(tl: dict, id_: str) -> list[dict]:
    return [m for m in tl["dones"] if m["id"] == id_]


def check5(play, out_dir: Path, short: bool = False) -> dict:
    loop_full = compile_fixture("a3_idle_sway_loop")
    seat_loop = compile_fixture("a3_seated_wave", id="own_a3_seated_wave_loop", loop="until_stopped")
    up_loop = compile_fixture("a2_cheer", id="own_a4_cheer_upper_loop", loop="until_stopped")   # a standing-authored arms-up loop
    out: dict = {"loop_full": f"{loop_full['id']} {loop_full['duration_s']}s", "seated_loop_s": seat_loop["duration_s"],
                 "upper_loop_s": up_loop["duration_s"]}
    served = served_of(loop_full, seat_loop, up_loop)
    lp = loop_full["id"]
    # 5a-d: one page, standing full-layer loop: to its end, cut by a new action, by stop, by a walk
    steps = [{"run": 20}, {"mark": "a"}, {"act": lp, "params": own_params(loop_full)}, {"until_done": lp, "max": 420, "mark": "a_done"},
             {"run": 45}, {"mark": "a_end"},
             {"mark": "b"}, {"act": lp, "params": own_params(loop_full)}, {"run": 90}, {"act": "nod", "params": {}}, {"run": 90}, {"mark": "b_end"},
             {"mark": "c"}, {"act": lp, "params": own_params(loop_full)}, {"run": 90},
             {"push": {"type": "action", "id": "stop", "params": {}}}, {"run": 60}, {"mark": "c_end"},
             {"mark": "d"}, {"act": lp, "params": own_params(loop_full)}, {"run": 90},
             {"call": ["setLocomotion", "right", 437]}, {"run": 60}, {"mark": "d_walk"},
             {"call": ["setLocomotion", "stop"]}, {"run": 60}, {"mark": "d_end"}]
    pg = Page(play, served=served, size=(240, 360))
    try:
        tl = timeline(pg, steps, shot_dir=out_dir)
        errs = pg.page_errors()
    finally:
        pg.close()
    rows, mk = tl["rows"], tl["marks"]
    dn = _dones(tl, lp)
    fmt = lambda m: {"ok": m["ok"], "aborted": m["aborted"], "reason": m["reason"], "played_s": m["played_s"]}  # noqa: E731
    out["a_plays_to_end"] = {"done": fmt(dn[0]) if dn else None, "seconds_to_done": round((mk["a_done"] - mk["a"]) / 30, 2),
                             "weights_after": _weights(rows, mk["a_end"] - 1)}
    out["b_new_action"] = {"loop_done": fmt(dn[1]) if len(dn) > 1 else None, "nod_done": [fmt(m) for m in _dones(tl, "nod")],
                           "weights_after": _weights(rows, mk["b_end"] - 1)}
    out["c_stop_message"] = {"loop_done": fmt(dn[2]) if len(dn) > 2 else None, "weights_after": _weights(rows, mk["c_end"] - 1)}
    out["d_walk_start"] = {"loop_done_after_walk_start": fmt(dn[3]) if len(dn) > 3 else None,
                           "ext_still_playing_60f_after_walk_start": rows[mk["d_walk"] - 1]["ext"],
                           "base_url": rows[mk["d_walk"] - 1]["base"].split("/")[-1],
                           "weights_after_stop": _weights(rows, mk["d_end"] - 1)}
    ok_a = bool(dn and dn[0]["ok"] and (mk["a_done"] - mk["a"]) <= 12 * 30 + 20)
    ok_b = len(dn) > 1 and dn[1]["aborted"] and not rows[mk["b_end"] - 1]["ext"]
    ok_c = len(dn) > 2 and dn[2]["aborted"] and not rows[mk["c_end"] - 1]["ext"] and rows[mk["c_end"] - 1]["wb"] == 1
    ok_d = len(dn) > 3 and dn[3]["aborted"]
    out["a_b_c_d_ok"] = [ok_a, ok_b, ok_c, ok_d]
    # 5e: a posture-bound (seated) loop while she stands up; 5f: a standing-authored upper loop while she sits down
    for tag, c, first, second, bones in (
            ("e_seated_loop_then_stand", seat_loop, "sitting", "standing", ["rightUpperArm", "rightLowerArm", "rightHand", "head", "neck"]),
            ("f_standing_upper_loop_then_sit", up_loop, "standing", "sitting", ["leftUpperArm", "rightUpperArm", "leftLowerArm", "rightLowerArm", "chest", "head"])):
        steps = ([{"posture": "sitting"}] if first == "sitting" else []) + [
            {"run": 30}, {"mark": "start"}, {"act": c["id"], "params": own_params(c)}, {"run": 100}, {"shot": f"{tag}_before_change.png"},
            {"mark": "change"}, {"posture": second, "settle": 30}, {"shot": f"{tag}_after_change.png"}, {"run": 60},
            {"mark": "settled"}, {"run": 45}, {"mark": "end"}]
        ctrl, test, e2 = _pair(play, served, steps, shot_dir=out_dir, size=(240, 360))
        errs += e2
        s, ch, st, en = (test["marks"][k] for k in ("start", "change", "settled", "end"))
        d_after = bone_dev(ctrl["rows"], test["rows"], bones=bones, lo=ch + 30, hi=en)
        d_during = bone_dev(ctrl["rows"], test["rows"], bones=bones, lo=ch, hi=ch + 30)
        d_late = bone_dev(ctrl["rows"], test["rows"], bones=bones, lo=en - 15, hi=en)
        dn2 = _dones(test, c["id"])
        stopped = [i - ch for i in range(ch, en) if not test["rows"][i]["up"]]
        out[tag] = {"dev_vs_control_30f_after_change_deg": d_during["max_deg"],
                    "dev_vs_control_1s_to_3s_after_change_deg": d_after["max_deg"], "worst_bone": d_after["worst_bone"],
                    "dev_last_15_frames_deg": d_late["max_deg"],
                    "move_stopped_frames_after_change": stopped[0] if stopped else None,
                    "done": [fmt(m) for m in dn2], "weights_at_end": _weights(test["rows"], en - 1)}
    e = out["e_seated_loop_then_stand"]
    f = out["f_standing_upper_loop_then_sit"]
    ok_e = e["move_stopped_frames_after_change"] is not None and e["move_stopped_frames_after_change"] <= 15 \
        and e["dev_last_15_frames_deg"] <= HOLD_TOL_DEG and bool(e["done"]) and e["done"][0]["aborted"]
    ok_f = f["move_stopped_frames_after_change"] is not None and f["move_stopped_frames_after_change"] <= 15 \
        and f["dev_last_15_frames_deg"] <= HOLD_TOL_DEG and bool(f["done"]) and f["done"][0]["aborted"]
    out["e_ok"], out["f_ok"] = ok_e, ok_f
    out["verdict"] = verdict(ok_a and ok_b and ok_c and ok_d and ok_e and ok_f)
    out["errors"] = errs
    return out


# --- 6: with what runs on the real body ----------------------------------------------------------------------------

def _speech_events(n: int) -> dict:
    ev: dict = {0: {"push": {"type": "state", "value": "speaking"}}}
    for i in range(0, n, 3):
        amp = 0.5 + 0.5 * math.sin(2 * math.pi * 4.5 * i / 30 + 0.4)
        ev[i] = {"push": {"type": "lip_sync", "value": round(amp * (0.9 if (i // 30) % 4 < 3 else 0.0), 3)}} if i else \
            {"push": {"type": "state", "value": "speaking"}}
    ev[1] = {"push": {"type": "lip_sync", "value": 0.6}}
    ev[30] = {"win": ["__setGazeTarget", [-2.5, 0.2]]}
    ev[66] = {"win": ["__setGazeTarget", [2.5, 0.2]]}
    return ev


def check6(play, out_dir: Path, short: bool = False) -> dict:
    add = compile_fixture("a3_upper_nod_shrug_add")
    n = int(round(add["duration_s"] * 30)) + 20
    steps = [{"run": 40}, {"mark": "s"}, {"act": add["id"], "params": own_params(add)}, {"run": n, "events": _speech_events(n)},
             {"mark": "e"}, {"push": {"type": "state", "value": "idle"}, "test_only": False}, {"run": 30},
             {"win": ["__setGazeTarget", [None, None]]}, {"run": 30}]
    ctrl, test, errs = _pair(play, served_of(add), steps, lead=True, size=(240, 360))
    s, e = test["marks"]["s"], test["marks"]["e"]

    def mouth(rows):
        return max(sum(r["x"].get(k, 0) for k in ("aa", "ih", "ou", "ee", "oh")) for r in rows[s:e])

    def mouth_swing(rows):
        v = [sum(r["x"].get(k, 0) for k in ("aa", "ih", "ou", "ee", "oh")) for r in rows[s:e]]
        return max(v) - min(v)

    def blinks(rows):
        return sum(1 for a, b in zip(rows[s:e], rows[s + 1:e]) if a["x"].get("blink", 0) < 0.3 <= b["x"].get("blink", 0))

    def gaze_turn(rows):
        return max(deg(rows[i]["wq"]["head"], rows[s + 20]["wq"]["head"]) for i in range(s + 20, e))

    def breath(rows):
        r = bone_range(rows[s:e], ["spine", "chest", "leftShoulder", "rightShoulder"])
        return max(r.values())

    rt, rc = test["rows"], ctrl["rows"]
    res = {"mouth_max": [round(mouth(rt), 3), round(mouth(rc), 3)], "mouth_swing": [round(mouth_swing(rt), 3), round(mouth_swing(rc), 3)],
           "blink_events": [blinks(rt), blinks(rc)], "head_gaze_turn_deg": [round(gaze_turn(rt), 2), round(gaze_turn(rc), 2)],
           "spine_chest_shoulder_range_deg": [round(breath(rt), 2), round(breath(rc), 2)],
           "hair_variance_mm2": [round(hair_motion(rt[s:e]), 2), round(hair_motion(rc[s:e]), 2)],
           "clip_was_playing_frames": sum(1 for r in rt[s:e] if r["up"]), "idle_fidget_frames_test_ctrl": [
               sum(1 for r in rt[s:e] if r["ext"]), sum(1 for r in rc[s:e] if r["ext"])]}
    ratio = lambda p: (p[0] / p[1]) if p[1] else 1.0  # noqa: E731
    ok = (res["mouth_swing"][0] >= 0.5 * res["mouth_swing"][1] and res["mouth_max"][0] > 0.15
          and res["head_gaze_turn_deg"][0] >= 0.5 * res["head_gaze_turn_deg"][1] and res["head_gaze_turn_deg"][0] > 1.0
          and res["spine_chest_shoulder_range_deg"][0] >= 0.5 * res["spine_chest_shoulder_range_deg"][1]
          and ratio(res["hair_variance_mm2"]) >= 0.5 and res["hair_variance_mm2"][0] > 0.01
          and res["blink_events"][0] >= res["blink_events"][1] - 1 and res["clip_was_playing_frames"] > 60)
    res.update({"verdict": verdict(ok), "errors": errs})
    return res


# --- run everything ------------------------------------------------------------------------------------------------

CHECKS = {1: ("regression: clips without the new fields", check1), 2: ("standing-authored upper move over sitting", check2),
          3: ("base: sit move", check3), 4: ("blend: additive", check4), 5: ("loop / stop / walk / posture change", check5),
          6: ("with idle / blink / gaze / speech / springs", check6)}


def run_checks(only: list[int], out_dir: Path, short: bool = False) -> dict:
    from playwright.sync_api import sync_playwright
    out_dir.mkdir(parents=True, exist_ok=True)
    rep: dict = {}
    with sync_playwright() as play:
        for k in only:
            name, fn = CHECKS[k]
            t0 = time.time()
            rep[k] = fn(play, out_dir, short) if k in (1, 3, 4, 5, 6) else fn(play, out_dir)
            rep[k]["name"] = name
            rep[k]["secs"] = round(time.time() - t0, 1)
            print(f"[check {k}] {name}: {rep[k].get('verdict')} ({rep[k]['secs']} s)", flush=True)
    errs = sorted({e for r in rep.values() for e in r.get("errors", [])})
    rep[7] = {"name": "console errors / warnings", "errors": errs, "verdict": verdict(not errs)}
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--only", default="1,2,3,4,5,6")
    ap.add_argument("--short", action="store_true", help="shorter timelines (fewer repeats)")
    args = ap.parse_args(argv)
    rep = run_checks([int(x) for x in args.only.split(",") if x], Path(args.out_dir), args.short)
    out = Path(args.out_dir) / "report.json"
    out.write_text(json.dumps(rep, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    for k, r in sorted(rep.items()):
        print(f"{k}. {r['name']}: {r.get('verdict')}")
    print(f"report: {out}")
    return 0 if all(str(r.get("verdict", "")).startswith(("verified", "quantified")) for r in rep.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
