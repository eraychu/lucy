/**
 * Eray's PC page (/pc): the wide-screen layout on top of the phone page's own logic (mobile.js runs first and hands
 * over its objects in `window.__lucyPage`). Adds: the section column (Sohbet / Şu an / Hayatı / Ayarlar / Gün ve
 * yönetim / Geliştirici), the yapay/iyi marks under her lines, a header line of backend facts with the sleep button,
 * and the cursor fed to her body in the STAGE's own coordinates (gaze, head pat and pokes hit where the mouse really
 * is; she looks back to neutral when the mouse leaves the window). On this PC her voice and her hearing are the PC's
 * own (backend speakers / microphone loop): the page plays no audio and opens no microphone; her mouth follows the
 * backend's lip-sync stream. Nothing here decides state: every chip and line comes from a backend authority.
 */
import { esc, getJson, postJson, every } from '/static/js/pc_util.js';
import { authHeaders } from '/static/js/auth.js';
import { initMarks } from '/static/js/pc_marks.js';
import { initNow } from '/static/js/pc_now.js';
import { initLife } from '/static/js/pc_life.js';
import { initSettings } from '/static/js/pc_settings.js';

const P = window.__lucyPage || {};
const toast = P.toast || (() => {});
const chat = document.getElementById('chat');

// ---- Sections ----
let pane = 'chat';
const isOpen = (name) => () => pane === name;
const now = initNow({ el: document.getElementById('pcNow'), isOpen: isOpen('now') });
const life = initLife({ el: document.getElementById('pcLife'), isOpen: isOpen('life') });
const settings = initSettings({ el: document.getElementById('pcSettings'), toast });

// The admin card set (mobile_admin.js) is ONE element with its own event delegation: it moves whole between the
// "Gün ve yönetim" pane (everyday cards) and the "Geliştirici" pane (persona text, say-a-line, body test, all
// settings); CSS picks which cards show (pc.css `v-admin` / `v-dev`).
const adminEl = document.getElementById('admin');
function placeAdmin(where) {
  const slot = document.querySelector(`#pcSide .pane[data-pane="${where}"] .adslot`);
  if (slot && adminEl.parentElement !== slot) slot.appendChild(adminEl);
  adminEl.classList.toggle('v-admin', where === 'admin');
  adminEl.classList.toggle('v-dev', where === 'dev');
}

document.getElementById('pcnav').addEventListener('click', (e) => {
  const b = e.target.closest('button[data-pane]');
  if (!b) return;
  pane = b.dataset.pane;
  document.querySelectorAll('#pcnav button').forEach((x) => x.classList.toggle('on', x === b));
  document.querySelectorAll('#pcSide .pane').forEach((x) => x.classList.toggle('on', x.dataset.pane === pane));
  if (pane === 'now') now.refresh();
  if (pane === 'life') life.show();
  if (pane === 'settings') settings.refresh();
  if (pane === 'admin' || pane === 'dev') { placeAdmin(pane); if (P.admin) P.admin.open(); } else if (P.admin) P.admin.close();
  if (pane === 'chat') chat.scrollTop = chat.scrollHeight;
});

// ---- Geliştirici: the animation test drawer that used to sit on the desktop pet ("⚙ Test") ----
const devExtra = document.getElementById('pcDevExtra');
devExtra.innerHTML = `<div class="card"><h3>Animasyon test çekmecesi</h3>
  <div class="note">Eskiden masaüstündeki "⚙ Test" düğmesiydi. Klipleri, ifadeleri ve dudak hareketini YALNIZ bu sayfadaki çizimde dener;
  Lucy'nin bedeninin gerçek durumunu değiştirmez ve kimseye gönderilmez.</div>
  <div class="line"><button type="button" class="btn" id="pcDebugOpen">Çekmeceyi aç</button></div></div>`;
let debugMade = false;
devExtra.addEventListener('click', async (e) => {
  if (e.target.id !== 'pcDebugOpen') return;
  if (!debugMade) {
    const { createDebugPanel } = await import('/static/js/debugPanel.js');
    createDebugPanel(P.av);
    debugMade = true;
  }
  const root = document.getElementById('lucy-debug');
  if (root) root.classList.add('open');
});

// ---- Marks on her lines ----
initMarks({ chat, toast });

// ---- Header: where she is seen, whether Eray is at the PC, whether she is listening (backend facts only) ----
const YER = { masaustu: 'masaüstünde', web: 'bu sayfada', telefon: 'telefonda' };
const PRES = { present: ['başındasın', 'ok'], idle: ['boştasın', 'warn'], away: ['uzaktasın', 'warn'] };
async function facts() {
  try {
    const [me, ov] = await Promise.all([getJson('/api/pc/self'), getJson('/api/admin/overview')]);
    const yer = (me.beden || {}).yer || 'masaustu';
    const p = PRES[(ov.presence || {}).state] || ['?', ''];
    const yb = ov.yedek_beyin || {};
    document.getElementById('pcFacts').innerHTML = `<span class="pill">görünüyor: ${esc(YER[yer] || yer)}</span>`
      + `<span class="pill ${p[1]}">sen: ${esc(p[0])}</span>`
      + (yb.active ? `<span class="pill warn" title="${esc(yb.reason || '')}">yedek beyin · ${esc(yb.label || '')}</span>` : '');
  } catch { /* the chips just stay as they were */ }
}
every(15000, facts);

// ---- Glance card: alive / hears / today's estimated $ / answer time (GET /api/pc/glance reads what other modules own) ----
// When the request itself fails the server is gone: the one red pill says so within one refresh.
const glanceEl = document.getElementById('pcGlance');
let glanceBusy = false;
async function glance() {
  if (glanceBusy || !glanceEl) return;
  glanceBusy = true;
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 6000);
  try {
    const r = await fetch('/api/pc/glance', { headers: authHeaders(), cache: 'no-store', signal: ctl.signal });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const g = await r.json();
    const pill = (v, cls, title) => (v && v.metin)
      ? `<span class="pill ${cls}"${title ? ` title="${esc(title)}"` : ''}>${esc(v.metin)}</span>` : '';
    const a = g.acik || {};
    const h = g.duyuyor || {};
    glanceEl.innerHTML = pill(a, a.durum === 'acik' ? 'ok' : a.durum === 'bilinmiyor' ? '' : a.durum === 'donmus' ? 'bad' : 'warn')
      + pill(h, h.durum === 'duyuyor' ? 'ok' : 'warn')
      + pill(g.maliyet, '', 'Tahmin: kullanılan token × birim fiyat (Anthropic konsolundaki gerçek tutarla birebir olmayabilir)')
      + pill(g.cevap, '', 'Konuşman bittikten ilk sese kadar, bugünkü son sesli turların ortancası')
      + pill(g.onceki, '', 'Önceki açılışın nasıl bittiği');
  } catch {
    glanceEl.innerHTML = '<span class="pill bad">bağlantı yok</span>';
  } finally {
    clearTimeout(timer);
    glanceBusy = false;
  }
}
every(10000, glance);   // `every` runs only while the tab is visible and at once when it becomes visible again

// Sleep button: shows the voice loop's real state (core/listening) and asks that loop to change it.
const sleepBtn = document.getElementById('pcSleep');
let listen = { uyuyor: null };
function paintSleep() {
  const u = listen.uyuyor;
  sleepBtn.classList.toggle('uyku', u === true);
  sleepBtn.disabled = u === null;
  // A last resort, kept small (Eray: she should know herself when to listen; this only shows and nudges the loop).
  sleepBtn.textContent = u === null ? 'ses döngüsü kapalı'
    : (listen.bekleyen !== null && listen.bekleyen !== undefined) ? 'değişiyor…'
      : u ? 'uyuyor · uyandır' : 'dinliyor · uyut';
  sleepBtn.title = u ? "Lucy şu an seni dinlemiyor; yalnız 'Lucy' diye seslenmeni bekliyor. Tıklarsan yeniden dinler."
    : "Lucy şu an seni dinliyor. Tıklarsan uyur: seni dinlemeyi bırakır, 'Lucy' diye seslenince ya da bu düğmeyle uyanır.";
}
async function readListen() {
  try { listen = await getJson('/api/lucy/listening'); } catch { listen = { uyuyor: null }; }
  paintSleep();
}
sleepBtn.addEventListener('click', async () => {
  if (listen.uyuyor === null) return;
  try {
    const r = await postJson('/api/lucy/listening', { uyu: !listen.uyuyor });
    if (!r.ok) toast(r.detail || 'Olmadı');
  } catch { toast('Bağlantı hatası'); }
  setTimeout(readListen, 400);
  setTimeout(readListen, 2000);   // the voice loop applies it on its next pass (<= ~1.5 s)
});
every(5000, readListen);

// ---- Cursor in the stage's own coordinates ----
// avatar.js maps window coordinates, right for the desktop pet whose canvas is the whole window. Here the canvas is
// part of the page, so the cursor is fed as normalised STAGE coordinates (the phone page does the same for touch).
const stage = document.getElementById('stage');
window.addEventListener('mousemove', (e) => {
  if (typeof window.__setCursor !== 'function') return;
  const c = stage.querySelector('canvas') || stage;
  const r = c.getBoundingClientRect();
  const x = ((e.clientX - r.left) / Math.max(1, r.width)) * 2 - 1;
  const y = -((e.clientY - r.top) / Math.max(1, r.height)) * 2 + 1;
  e.stopPropagation();   // capture phase: avatar.js's window-wide mapping does not overwrite this
  window.__setCursor(x, y, e.buttons === 1, true);
}, { capture: true });
document.documentElement.addEventListener('mouseleave', () => {
  if (typeof window.__setCursor === 'function') window.__setCursor(0, 0, false, false);
});
