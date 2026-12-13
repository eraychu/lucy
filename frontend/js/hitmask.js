/**
 * Click-through occupancy mask (vision section 14). The desktop shell (body/hit_mask.py) pulls this grid with
 * `window.__hitMask.take(hot)` and lets mouse input pass through her window wherever she is not drawn.
 *
 * How: right after a frame is rendered, the alpha of her WebGL canvas is downsampled by the GPU/Skia into a 40 x 60
 * canvas (`drawImage`, high-quality smoothing, so a thin strand still leaves some alpha), one cell = alpha above a
 * small threshold. The result is 300 bytes, packed 1 bit per cell, row 0 = top, LSB first, base64.
 *
 * Why this way: the render loop lives in avatar.js (not touched here). A WebGL drawing buffer is only readable in the
 * same task as the draw, so `requestAnimationFrame` is wrapped (this module is loaded BEFORE avatar.js) and the sample
 * is taken right after the page's own frame callback returns. It runs a few times a second (not every frame): ~6 Hz
 * while the cursor is near her window ("hot", the shell says so in `take`), ~1 Hz otherwise (measured ~3 ms per sample on a 300x450 canvas in a software-GL browser). An empty sample is never
 * published (a callback that did not render would read an empty buffer); the shell treats "no mask" as "stay opaque".
 * Nothing here decides behaviour; any failure disables sampling and the window simply stays click-catching as before.
 */
(function () {
  if (window.__hitMask) return;
  const GW = 40, GH = 60;            // grid (cells)
  const ALPHA_MIN = 6;               // of 255: a cell counts as drawn above this
  const HOT_MS = 150, IDLE_MS = 1000, RETRY_MS = 100;   // engineering sample gaps

  let canvas = null;                 // her WebGL canvas (found lazily)
  let small = null, ctx = null;
  let nextAt = 0, hot = false, seq = 0, sampledAt = 0, cells = 0, packed = '', dead = false;

  function setup() {
    small = document.createElement('canvas');
    small.width = GW; small.height = GH;
    ctx = small.getContext('2d', { willReadFrequently: true });
    if (!ctx) throw new Error('no 2d context');
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
  }

  function findCanvas() {
    const c = document.querySelector('#stage canvas');
    return c && c.width > 0 && c.height > 0 ? c : null;
  }

  function sample() {
    if (!canvas) canvas = findCanvas();
    if (!canvas) return false;
    if (!ctx) setup();
    ctx.clearRect(0, 0, GW, GH);
    ctx.drawImage(canvas, 0, 0, GW, GH);
    const px = ctx.getImageData(0, 0, GW, GH).data;
    const bytes = new Uint8Array((GW * GH + 7) >> 3);
    let n = 0;
    for (let i = 0; i < GW * GH; i++) {
      if (px[(i << 2) + 3] >= ALPHA_MIN) { bytes[i >> 3] |= 1 << (i & 7); n++; }
    }
    if (n === 0) return false;       // nothing drawn (or not a render callback): publish nothing
    let bin = '';
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    packed = btoa(bin);
    cells = n;
    seq++;
    sampledAt = Date.now();
    return true;
  }

  function afterFrame() {
    if (dead) return;
    const now = performance.now();
    if (now < nextAt) return;
    let ok = false;
    try {
      ok = sample();
    } catch (e) {
      dead = true;                   // e.g. a tainted / lost canvas: stop for good, the shell falls back to opaque
      console.warn('[hitmask] sampling stopped:', e && e.message);
      return;
    }
    nextAt = now + (ok ? (hot ? HOT_MS : IDLE_MS) : RETRY_MS);
  }

  const rawRaf = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = function (cb) {
    if (typeof cb !== 'function') return rawRaf(cb);
    return rawRaf(function (t) {
      try { cb(t); } finally { afterFrame(); }
    });
  };

  window.__hitMask = {
    /** Shell pull: the latest sample, or null before the first one. `isHot` = the cursor is near her window. */
    take(isHot) {
      hot = !!isHot;
      if (dead || !seq) return null;
      return { v: 1, w: GW, h: GH, seq, age: Math.max(0, Date.now() - sampledAt), cells, b: packed };
    },
    /** What the shell actually pulls: the same reply as a JSON STRING ('' = no mask). Qt's runJavaScript hands a JS
     * object back as an empty string in this build (observed 2026-12-12), strings cross unchanged. */
    takeJson(isHot) {
      const r = this.take(isHot);
      return r ? JSON.stringify(r) : '';
    },
    /** Dev: what the sampler is doing. */
    info() { return { dead, seq, cells, hot, grid: [GW, GH], ageMs: sampledAt ? Date.now() - sampledAt : null }; },
  };
})();
