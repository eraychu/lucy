/**
 * The one switch-off list of her body (config/body_off.json, served as /api/body-off): clip URLs the frontend's own
 * pickers (idle fidgets, mood gestures, touch reactions) must skip. Loaded once when the body is ready; an empty or
 * unreachable list switches nothing off. The mind's own picks are filtered on the Python side.
 */
const off = new Set();

export function setBodyOff(urls) {
  off.clear();
  for (const u of urls || []) off.add(String(u));
}

export function isOff(url) {
  return off.has(String(url || ''));
}

/** Pool without the switched-off clips (keeps entries that carry no url). */
export function onPool(pool, urlOf = (x) => x) {
  return pool.filter((x) => { const u = urlOf(x); return !u || !off.has(String(u)); });
}

export async function loadBodyOff() {
  try {
    const r = await fetch('/api/body-off', { cache: 'no-store' });
    if (r.ok) setBodyOff((await r.json()).clips);
  } catch { /* no list: nothing is switched off */ }
}
