/**
 * API key. The phone link `/mobile?token=...` is opened once and the browser keeps the key in its storage; Eray's PC page
 * gets it through a one-time `?code=` (the server stores the key for that browser, `tools/open_pc_panel.py`); Lucy's OWN
 * window (the Qt shell) gets it injected in memory by the shell itself (`window.__lucyQt`, `core/local_session`) — never
 * from a URL and never into storage. A page without any of them cannot send typed text (the server drops it).
 */
const KEY = 'jarvis_token';

function readToken() {
  let t = '';
  try { t = new URLSearchParams(location.search).get('token') || ''; } catch { /* yoksay */ }
  try {
    if (t) {
      localStorage.setItem(KEY, t);
      // The token is kept in this browser's storage: take it out of the address bar / shared screenshots (not when the
      // storage is unavailable: then the URL is the only place a reload can find it).
      try { const u = new URL(location.href); u.searchParams.delete('token'); history.replaceState(null, '', u.pathname + u.search + u.hash); } catch { /* yoksay */ }
    } else t = localStorage.getItem(KEY) || '';
  } catch { /* gizli pencere: yalnız URL'deki token */ }
  // a spent one-time code has no use in the address bar either
  try { const u = new URL(location.href); if (u.searchParams.has('code')) { u.searchParams.delete('code'); history.replaceState(null, '', u.pathname + u.search + u.hash); } } catch { /* yoksay */ }
  return t;
}

const STORED_TOKEN = readToken();

function qtBox() { try { return window.__lucyQt || null; } catch { return null; } }
function currentToken() { const q = qtBox(); return STORED_TOKEN || (q && q.t) || ''; }

export function hasToken() { return !!currentToken(); }

/** Lucy's own window only: the secret that makes typed text "typed in her window" (an approval may use it). */
export function qtSecret() { const q = qtBox(); return (q && q.s) || ''; }

export function authHeaders(extra = {}) {
  const t = currentToken();
  return t ? { ...extra, 'X-Jarvis-Token': t } : { ...extra };
}

export function withToken(url) {
  const t = currentToken();
  if (!t) return url;
  return url + (url.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(t);
}

// Uzak (telefon) istemcide tüm /api istekleri token ister. Avatar, log köprüsü vb. modüller
// fetch'i doğrudan çağırdığı için token'ı burada tek yerden, yalnız KENDİ kaynağımıza ekle.
if (typeof window !== 'undefined' && window.fetch && !window.__jarvisFetchPatched) {
  const _fetch = window.fetch.bind(window);
  window.__jarvisFetchPatched = true;
  window.fetch = (input, init = {}) => {
    try {
      const tok = currentToken();
      const url = new URL(typeof input === 'string' ? input : input.url, location.href);
      if (tok && url.origin === location.origin && url.pathname.startsWith('/api/')) {
        const headers = new Headers(init.headers || (typeof input === 'string' ? undefined : input.headers));
        if (!headers.has('X-Jarvis-Token')) headers.set('X-Jarvis-Token', tok);
        init = { ...init, headers };
      }
    } catch { /* yoksay: orijinal istek gider */ }
    return _fetch(input, init);
  };
}
