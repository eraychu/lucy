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
