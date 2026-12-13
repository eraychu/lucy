/**
 * HTTP side of the animation editor (own-moves contract of ANIM_DESIGN.md). Every call resolves, never rejects:
 * `{ ok, status, data, error }` with a Turkish `error` for a person. The token header is added by `auth.js`'s fetch patch.
 */
import '../auth.js';

const BASE = '/api/own-moves';
const TIMEOUT_MS = 12000;
// How POST /api/own-moves carries `keep`: 'flat' = the clip with a top-level "keep": true; 'wrapped' = {clip, keep}.
export const SAVE_STYLE = 'flat';

function describe(status, data) {
  if (status === 0) return 'Sunucuya ulaşılamıyor (ağ hatası ya da zaman aşımı).';
  if (status === 401) return 'Yetki yok (401): anahtar eksik; sayfayı Lucy panelinden aç.';
  if (status === 404) return 'Bu sunucuda hareket kütüphanesi (' + BASE + ') bulunamadı (404).';
  if (status >= 500) return `Sunucu hata verdi (${status}).`;
  const d = data && (data.reason || data.error || (data.errors && data.errors[0]) || data.detail);
  return typeof d === 'string' ? d : `İstek reddedildi (${status}).`;
}

async function call(method, path, body, { timeout = TIMEOUT_MS, signal } = {}) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeout);
  if (signal) signal.addEventListener('abort', () => ctl.abort(), { once: true });
  try {
    const res = await fetch(path, {
      method, signal: ctl.signal,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = null;
    try { data = await res.json(); } catch { /* not JSON */ }
    const ok = res.ok && !(data && data.ok === false);
    return { ok, status: res.status, data, error: ok ? '' : describe(res.status, data), aborted: false };
  } catch (e) {
    const aborted = !!(signal && signal.aborted);
    return { ok: false, status: 0, data: null, error: aborted ? '' : describe(0), aborted };
  } finally { clearTimeout(timer); }
}

export const api = {
  list: () => call('GET', BASE),
  trash: () => call('GET', BASE + '/trash'),
  guide: () => call('GET', BASE + '/guide'),
  status: () => call('GET', '/api/status', undefined, { timeout: 4000 }),
  get: (id, { rev, draft } = {}) => {
    const q = [];
    if (rev) q.push('rev=' + encodeURIComponent(rev));
    if (draft) q.push('draft=1');
    return call('GET', `${BASE}/${encodeURIComponent(id)}${q.length ? '?' + q.join('&') : ''}`);
  },
  validate: (clip, signal) => call('POST', BASE + '/validate', clip, { signal }),
  save: (clip, keep) => call('POST', BASE, SAVE_STYLE === 'wrapped' ? { clip, keep: !!keep } : { ...clip, ...(keep ? { keep: true } : {}) }),
  remove: (id) => call('DELETE', `${BASE}/${encodeURIComponent(id)}`),
  restore: (id) => call('POST', `${BASE}/${encodeURIComponent(id)}/restore`, {}),
  play: (id, rev) => call('POST', `${BASE}/${encodeURIComponent(id)}/play`, rev ? { rev } : {}, { timeout: 25000 }),
};
