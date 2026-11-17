/**
 * LAN erişim token'ı. Telefon bağlantısı bir kez `/mobile?token=...` ile açılır;
 * token tarayıcıda saklanır ve sonraki isteklere eklenir. Masaüstü (localhost)
 * token'sız da çalışır.
 */
const KEY = 'jarvis_token';

function readToken() {
  let t = '';
  try { t = new URLSearchParams(location.search).get('token') || ''; } catch { /* yoksay */ }
  try {
    if (t) localStorage.setItem(KEY, t);
    else t = localStorage.getItem(KEY) || '';
  } catch { /* gizli pencere: yalnız URL'deki token */ }
  return t;
}

const TOKEN = readToken();

export function authHeaders(extra = {}) {
  return TOKEN ? { ...extra, 'X-Jarvis-Token': TOKEN } : { ...extra };
}

export function withToken(url) {
  if (!TOKEN) return url;
  return url + (url.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(TOKEN);
}

// Uzak (telefon) istemcide tüm /api istekleri token ister. Avatar, log köprüsü vb. modüller
// fetch'i doğrudan çağırdığı için token'ı burada tek yerden, yalnız KENDİ kaynağımıza ekle.
if (TOKEN && typeof window !== 'undefined' && window.fetch && !window.__jarvisFetchPatched) {
  const _fetch = window.fetch.bind(window);
  window.__jarvisFetchPatched = true;
  window.fetch = (input, init = {}) => {
    try {
      const url = new URL(typeof input === 'string' ? input : input.url, location.href);
      if (url.origin === location.origin && url.pathname.startsWith('/api/')) {
        const headers = new Headers(init.headers || (typeof input === 'string' ? undefined : input.headers));
        if (!headers.has('X-Jarvis-Token')) headers.set('X-Jarvis-Token', TOKEN);
        init = { ...init, headers };
      }
    } catch { /* yoksay: orijinal istek gider */ }
    return _fetch(input, init);
  };
}
