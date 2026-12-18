/** Small helpers of the PC page's own sections (pc_*.js). Auth comes from the shared auth module. */
import { authHeaders } from '/static/js/auth.js';

export const esc = (v) => String(v ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

export async function getJson(url) {
  const r = await fetch(url, { headers: authHeaders(), cache: 'no-store' });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
}

export async function postJson(url, body) {
  const r = await fetch(url, { method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401) {
    return { ...data, ok: false, detail: 'Bu sekmede anahtar yok — PC için "Lucy PC.bat" ile aç.' };
  }
  return data;
}

/** "14:05" from a unix time (s). */
export function clock(t) {
  const n = Number(t);
  if (!n) return '';
  return new Date(n * 1000).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
}

/** "5 dk önce" style age from a unix time (s). */
export function ago(t) {
  const s = Math.max(0, Date.now() / 1000 - Number(t || 0));
  if (s < 60) return 'az önce';
  if (s < 3600) return Math.round(s / 60) + ' dk önce';
  if (s < 86400) return Math.floor(s / 3600) + ' sa önce';
  return Math.floor(s / 86400) + ' gün önce';
}

/** Run `fn` now and every `ms` while the page is visible and the section is open (`isOpen`). */
export function every(ms, fn, isOpen = () => true) {
  const tick = () => { if (!document.hidden && isOpen()) fn(); };
  tick();
  const id = setInterval(tick, ms);
  document.addEventListener('visibilitychange', tick);
  return () => clearInterval(id);
}
