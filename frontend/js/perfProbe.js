/**
 * Opt-in frame probe (S5 perf slice, Track B). Off unless the shell sets `window.__LUCY_PERF = true`
 * (only with JARVIS_BODY_TELEMETRY=1, body/perf_telemetry.py). When on, the render loop hands each frame's
 * rAF gap and its update/render times here; once per second one `perf` client log line goes out with
 * p50/p95/p99/max of the gap, counts over 33/50 ms, update and render cost, client-log traffic and the canvas size.
 * Off: one boolean read per frame, no allocation.
 */
import { clientLog, logStats } from './systemLog.js';

const dts = [];
const upd = [];
const rnd = [];
let acc = 0;

export function perfOn() {
  return typeof window !== 'undefined' && window.__LUCY_PERF === true;
}

function pct(sorted, q) {
  if (!sorted.length) return 0;
  return sorted[Math.min(sorted.length - 1, Math.floor(q * (sorted.length - 1) + 0.5))];
}

function summary(xs) {
  const s = xs.slice().sort((a, b) => a - b);
  let sum = 0;
  for (const v of s) sum += v;
  return { p50: pct(s, 0.5), p95: pct(s, 0.95), p99: pct(s, 0.99), max: s.length ? s[s.length - 1] : 0,
    mean: s.length ? sum / s.length : 0 };
}

/** One frame: rawDtMs = gap since the previous rAF, updMs = update work, rndMs = renderer.render. */
export function perfFrame(rawDtMs, updMs, rndMs, renderer) {
  dts.push(rawDtMs);
  upd.push(updMs);
  rnd.push(rndMs);
  acc += rawDtMs;
  if (acc < 1000) return;
  const d = summary(dts);
  const u = summary(upd);
  const r = summary(rnd);
  let over33 = 0;
  let over50 = 0;
  for (const v of dts) { if (v > 33) over33++; if (v > 50) over50++; }
  const mods = Object.entries(logStats.byMod).map(([k, v]) => `${k}:${v}`).join(',');
  let canvas = '';
  try {
    const c = renderer.domElement;
    const info = renderer.info.render;
    canvas = ` canvas=${c.width}x${c.height} pr=${renderer.getPixelRatio().toFixed(2)} calls=${info.calls}`
      + ` tris=${info.triangles} shadow=${renderer.shadowMap.enabled ? 1 : 0}`;
  } catch { /* yoksay */ }
  const f = (x) => x.toFixed(1);
  const line = `frame n=${dts.length} span=${(acc / 1000).toFixed(2)}s fps=${(dts.length * 1000 / acc).toFixed(1)}`
    + ` dt_p50=${f(d.p50)} dt_p95=${f(d.p95)} dt_p99=${f(d.p99)} dt_max=${f(d.max)} gt33=${over33} gt50=${over50}`
    + ` upd_mean=${f(u.mean)} upd_p95=${f(u.p95)} upd_max=${f(u.max)}`
    + ` rnd_mean=${f(r.mean)} rnd_p95=${f(r.p95)} rnd_max=${f(r.max)}`
    + ` log_entries=${logStats.entries} log_posts=${logStats.posts} [${mods}]${canvas}`;
  dts.length = 0;
  upd.length = 0;
  rnd.length = 0;
  acc = 0;
  logStats.entries = 0;
  logStats.posts = 0;
  logStats.byMod = {};
  clientLog('info', 'perf', line);
}
