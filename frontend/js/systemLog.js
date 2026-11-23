/**
 * Frontend merkezi log köprüsü.
 *
 * - window error / unhandledrejection / console.error / console.warn yakalar
 * - Toplu hâlde /api/client-log'a yollar; backend bunları birleşik
 *   logs/system.log dosyasına yazar (bkz. core/system_log.py)
 * - debugPanel'in canlı akışı için `pollRecent` sağlar
 *
 * Kendi POST'u başarısız olursa tekrar console.error üretmez (döngü güvenliği).
 */
const API = '/api/client-log';
const RECENT = '/api/client-log/recent';

const queue = [];
let flushTimer = null;
let sending = false;
let installed = false;
// Opt-in perf probe counters (frontend/js/perfProbe.js reads and resets them once per second).
export const logStats = { entries: 0, posts: 0, byMod: {} };

function fmt(v) {
  try {
    if (v instanceof Error) return v.stack || v.message || String(v);
    if (typeof v === 'object') return JSON.stringify(v);
    return String(v);
  } catch (e) {
    return String(v);
  }
}

function enqueue(level, module, message) {
  try {
    logStats.entries++;
    const m = String(module || 'web');
    logStats.byMod[m] = (logStats.byMod[m] || 0) + 1;
    queue.push({
      level: String(level || 'info'),
      module: String(module || 'web'),
      message: String(message == null ? '' : message).slice(0, 2000),
    });
    if (queue.length > 120) queue.splice(0, queue.length - 120);
    scheduleFlush();
  } catch (e) { /* yoksay */ }
}

function scheduleFlush() {
  if (flushTimer || sending) return;
  flushTimer = setTimeout(() => flush(false), 400);
}

function flush(useBeacon) {
  if (flushTimer) { clearTimeout(flushTimer); flushTimer = null; }
  if (sending || !queue.length) return;
  const batch = queue.splice(0, 40);
  const body = JSON.stringify(batch);

  if (useBeacon && navigator.sendBeacon) {
    try { navigator.sendBeacon(API, new Blob([body], { type: 'application/json' })); } catch (e) { /* yoksay */ }
    if (queue.length) scheduleFlush();
    return;
  }

  sending = true;
  logStats.posts++;
  const done = () => { sending = false; if (queue.length) scheduleFlush(); };
  try {
    fetch(API, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    }).then(done, done);
  } catch (e) {
    done();
  }
}

/** Herhangi bir yerden log gönder. */
export function clientLog(level, module, message) { enqueue(level, module, message); }

/** Backend'in halka tamponundan son n satırı çeker. */
export function pollRecent(n = 50) {
  return fetch(`${RECENT}?n=${encodeURIComponent(n)}`)
    .then((r) => r.json())
    .catch(() => ({ lines: [], count: 0 }));
}

/** Global hata ve console yakalayıcılarını kur (bir kez). */
export function installGlobalLogging() {
  if (installed || typeof window === 'undefined') return;
  installed = true;

  window.addEventListener('error', (ev) => {
    let where = '';
    try { if (ev && ev.filename) where = ` @ ${ev.filename}:${ev.lineno}:${ev.colno}`; } catch (e) { /* yoksay */ }
    const msg = (ev && (ev.message || (ev.error && ev.error.message))) || 'error';
    enqueue('error', 'window', msg + where);
  });

  window.addEventListener('unhandledrejection', (ev) => {
    const r = ev && ev.reason;
    const msg = (r && (r.stack || r.message)) || String(r);
    enqueue('error', 'promise', msg);
  });

  for (const [from, to] of [['error', 'error'], ['warn', 'warning']]) {
    try {
      const orig = console[from];
      console[from] = function (...args) {
        try { enqueue(to, 'console', args.map(fmt).join(' ')); } catch (e) { /* yoksay */ }
        return orig.apply(console, args);
      };
    } catch (e) { /* yoksay */ }
  }

  window.addEventListener('pagehide', () => flush(true));
  window.addEventListener('beforeunload', () => flush(true));

  clientLog('info', 'boot', 'frontend logging installed');
}
