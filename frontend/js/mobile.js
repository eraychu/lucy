import { createAvatar } from '/static/js/avatar.js?v=20261129e';   // version: phones cached the old WS-after-model code
import { createPlayer } from '/static/js/mobile_audio.js';
import { createVoice, micAvailable } from '/static/js/mobile_voice.js?v=20261129d';
import { authHeaders, hasToken } from '/static/js/auth.js';
import { initAdmin } from '/static/js/mobile_admin.js?v=20261129a';
import { createApprovalCard } from '/static/js/approval_card.js?v=2';

// The same page logic serves the phone (/mobile) and Eray's PC page (/pc, <body data-page="pc">): only the layout
// differs (pc.html + pc.js add the wide-screen sections). One chat/voice/file/admin logic, no copy.
const PAGE = document.body.dataset.page === 'pc' ? 'pc' : 'phone';
const chat = document.getElementById('chat');
const dot = document.getElementById('dot');
const status = document.getElementById('status');
const tag = document.getElementById('stateTag');
const LABEL = { idle: 'bekliyor', listening: 'dinliyor', thinking: 'düşünüyor', speaking: 'konuşuyor', watching: 'izliyor' };
let lastMsgId = 0;
const seenIds = new Set();
let syncing = false;
const localEcho = new Set();

function bubble(role, text, stamp = true) {
  const d = document.createElement('div');
  d.className = 'b ' + role;
  d.textContent = text;
  if (stamp && (role === 'user' || role === 'assistant')) {
    const t = document.createElement('span');
    t.className = 't';
    t.textContent = new Date().toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
    d.appendChild(t);
  }
  chat.appendChild(d);
  chat.scrollTop = chat.scrollHeight;
  // Page extras (the PC page's yapay/iyi marks on her lines) decorate a bubble without touching this logic.
  chat.dispatchEvent(new CustomEvent('lucy:bubble', { detail: { el: d, role, text } }));
  while (chat.children.length > 80) chat.removeChild(chat.firstChild);
}

function appendMsg(m, stamp = true) {
  if (!m || !m.text) return;
  const id = Number(m.id || 0);
  if (id > 0 && seenIds.has(id)) return;
  if (m.role === 'user' && localEcho.has(m.text)) {
    localEcho.delete(m.text);
    if (id > 0) { seenIds.add(id); if (id > lastMsgId) lastMsgId = id; }
    return;
  }
  if (id > 0) { seenIds.add(id); if (id > lastMsgId) lastMsgId = id; }
  bubble(m.role, m.text, stamp);
}

async function syncHistory() {
  if (syncing) return;
  syncing = true;
  try {
    const r = await (await fetch('/api/chat', { headers: authHeaders(), cache: 'no-store' })).json();
    const msgs = Array.isArray(r.messages) ? r.messages : [];
    const initial = lastMsgId === 0 && chat.children.length === 0;
    if (initial) {
      chat.innerHTML = '';
      msgs.forEach((m) => appendMsg(m, false));
    } else {
      msgs.forEach((m) => {
        const id = Number(m.id || 0);
        if (id > lastMsgId) appendMsg(m, true);
      });
    }
  } catch (e) { /* geçmiş yüklenemedi, sorun değil */ }
  finally { syncing = false; }
}

document.addEventListener('visibilitychange', () => { if (!document.hidden) syncHistory(); });

const player = createPlayer({
  onAmp: (v) => av.setAmp(v),
  onPlayingChange: () => {},
});

const av = createAvatar({
  container: document.getElementById('stage'),
  mode: 'bust',
  onMessage(d) {
    if (d.type === 'tts') { player.enqueue(d.data); return; }
    if (d.type === 'tts_stop') { player.stop(); return; }
    if (d.type === 'mic') { applyMic(d); return; }
    if (d.type === 'approval') { card.show(d); return; }
    if (d.type === 'approval_note') { bubble('system', d.text); return; }   // 6m: his typed answer was only chat; say so
    if (d.type === 'approval_closed') { card.hide(d.id); return; }
    if (d.type === '_open') { dot.classList.add('on'); status.textContent = 'Bağlandı'; syncHistory(); readMic(); if (player.enabled) announceAudio(); card.refresh(); }
    else if (d.type === '_close') { dot.classList.remove('on'); status.textContent = 'Bağlantı koptu, yeniden deniyorum…'; }
    else if (d.type === 'state') { tag.textContent = LABEL[d.value] || d.value; }
    else if (d.type === 'chat') { appendMsg(d, true); }
    else if (d.type === 'status') { status.textContent = d.value || 'Hazır'; }
  },
});

// 6j: a red-line question asked on the phone (the server's pending record; the PC page only shows it).
const card = createApprovalCard({ chat, bubble, canAnswer: PAGE === 'phone' });

function sendText(v) {
  v = (v || '').trim();
  if (!v) return;
  if (!hasToken()) {   // 6l: typed text is Eray's word only with the API key; without it the server drops it, so say so
    bubble('system', 'Bu sayfada anahtar yok, yazdığın gitmez. PC için "Lucy PC.bat", telefon için "Telefon Linki.bat" ile aç.');
    return;
  }
  localEcho.add(v);
  av.sendCommand(v);
  bubble('user', v);
}

document.getElementById('bar').addEventListener('submit', async (e) => {
  e.preventDefault();
  const t = document.getElementById('txt');
  const v = t.value;
  t.value = '';
  if (PAGE === 'phone' && card.active() && await card.answer(v)) return;   // an open red-line question: typed text is its answer
  sendText(v);
});

// ---- Ses: cevap sesi telefonda (🔇/🔊) ----
const snd = document.getElementById('snd');
const ICON_SND_ON = '<svg class="i" viewBox="0 0 24 24"><path d="M11 5 6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M19 5a10 10 0 0 1 0 14"/></svg>';
const ICON_SND_OFF = '<svg class="i" viewBox="0 0 24 24"><path d="M11 5 6 9H2v6h4l5 4V5z"/><path d="m22 9-6 6"/><path d="m16 9 6 6"/></svg>';
function setSoundBtn() { snd.innerHTML = player.enabled ? ICON_SND_ON : ICON_SND_OFF; snd.classList.toggle('on', player.enabled); }
setSoundBtn();
function announceAudio() { av.send({ type: 'audio', on: player.enabled }); }
snd.addEventListener('click', async () => {
  if (!player.enabled) {
    const ok = await player.unlock();
    player.setEnabled(true);
    av.localAmp = true;
    if (!ok) bubble('system', 'Ses açılamadı, ekrana bir kez daha dokun.');
  } else {
    player.setEnabled(false);
    av.localAmp = false;
  }
  setSoundBtn();
  announceAudio();
});

// ---- Mikrofon: basılı tut-konuş (🎤) ve eller serbest (🎧). Kayıt PC'de Whisper ile metne çevrilir. ----
const mic = document.getElementById('mic');
const handsBtn = document.getElementById('hands');

async function sendSegment(blob) {
  bubble('progress', 'Duyuluyor…');
  const prog = chat.lastChild;
  try {
    const r = await fetch('/api/voice', { method: 'POST', headers: authHeaders({ 'Content-Type': 'audio/wav' }), body: blob });
    const j = await r.json();
    if (prog && prog.parentNode) prog.remove();
    if (j.status === 'ok' && j.text) { localEcho.add(j.text); bubble('user', j.text); }
    else if (j.status === 'mic_off') bubble('system', 'Mikrofon kapalı: ses alınmadı.');
    else bubble('system', 'Seni anlayamadım, tekrar söyler misin?');
  } catch (e) {
    if (prog && prog.parentNode) prog.remove();
    bubble('system', 'Ses gönderilemedi: bağlantıyı kontrol et.');
  }
}

function interrupt() {
  // Barge-in: telefondaki sesi hemen kes, PC'ye de "sus" de.
  player.stop();
  av.send({ type: 'stop' });
}

function ensureAudioOn() {
  // Konuşma cevabı telefonda duyulsun: ilk mikrofon kullanımında ses otomatik açılır (dokunuş zaten oldu).
  if (!player.enabled) { player.unlock(); player.setEnabled(true); av.localAmp = true; setSoundBtn(); announceAudio(); }
}

const voice = createVoice({
  getContext: () => player.ctx(),
  isPlaying: () => player.isPlaying(),
  onBarge: interrupt,
  onSegment: sendSegment,
  onState(s) {
    mic.classList.toggle('rec', s === 'rec');
    handsBtn.classList.toggle('on', voice.mode === 'hands');
  },
});

function micError(e) {
  mic.classList.remove('rec');
  handsBtn.classList.remove('on');
  const name = e && e.name;
  bubble('system', name === 'NotAllowedError'
    ? 'Mikrofon izni verilmedi. Adres çubuğundaki kilit simgesinden izin ver.'
    : 'Mikrofon açılamadı: ' + (e && e.message ? e.message : e));
}

if (!micAvailable()) {
  mic.classList.add('off');
  handsBtn.classList.add('off');
  const why = () => bubble('system', 'Mikrofon için https gerekiyor (tailscale serve ile açılır). Şimdilik yazarak konuşabilirsin.');
  mic.addEventListener('click', why);
  handsBtn.addEventListener('click', why);
} else {
  const down = async (e) => {
    e.preventDefault();
    if (micSw.kapali) { toast('Mikrofon kapalı'); return; }
    ensureAudioOn();
    try { mic.setPointerCapture(e.pointerId); } catch (x) { /* yoksay */ }
    try { await voice.pttStart(); } catch (x) { micError(x); }
  };
  const up = (e) => { e.preventDefault(); voice.pttEnd(); };
  mic.addEventListener('pointerdown', down);
  mic.addEventListener('pointerup', up);
  mic.addEventListener('pointercancel', up);
  mic.addEventListener('contextmenu', (e) => e.preventDefault());
  handsBtn.addEventListener('click', async () => {
    if (voice.mode === 'hands') { voice.stopHands(); return; }
    if (micSw.kapali) { toast('Mikrofon kapalı'); return; }
    ensureAudioOn();
    try { await voice.startHands(); bubble('system', 'Eller serbest açık: konuş, Lucy konuşurken araya girebilirsin.'); }
    catch (x) { micError(x); }
  });
}

// ---- Mikrofon düğmesi: Eray'ın dinleme anahtarı (backend: core/mic_switch, tek otorite) ----
// Kapalıyken Lucy sesini duymaz (PC'nin mikrofon döngüsü de, bu sayfanın kaydı da kapalıdır); uyanık kalır, yazılan
// sohbet çalışır. Durum backend'den gelir (websocket 'mic' mesajı + yoklama); bu sayfa yalnız gösterir ve ister.
const micSwBtn = document.getElementById('micSw');
const micBanner = document.getElementById('micBanner');
let micSw = { kapali: false };
let txtHint = null;   // the input's own placeholder, restored when the microphone is switched back on
const ICON_MIC_ON = '<svg class="i" viewBox="0 0 24 24"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M19 10v1a7 7 0 0 1-14 0v-1"/><path d="M12 18v4"/></svg>';
const ICON_MIC_OFF = '<svg class="i" viewBox="0 0 24 24"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M19 10v1a7 7 0 0 1-14 0v-1"/><path d="M12 18v4"/><path d="M3 3l18 18"/></svg>';
function paintMic() {
  const off = !!micSw.kapali;
  document.body.classList.toggle('micoff', off);
  if (micBanner) micBanner.hidden = !off;
  if (micSwBtn) {
    micSwBtn.classList.toggle('micoff', off);
    micSwBtn.setAttribute('aria-pressed', off ? 'true' : 'false');
    micSwBtn.title = off ? 'Mikrofon KAPALI: Lucy seni duymuyor. Tıklarsan yeniden dinler.'
      : 'Mikrofon açık: Lucy sesini duyuyor. Tıklarsan seni duymayı bırakır (başka uygulamaya sesle yazabilirsin); uyku düğmesinden ayrı.';
    if (PAGE === 'pc') micSwBtn.textContent = off ? 'MİKROFON KAPALI · aç' : 'mikrofon açık · kapat';
    else micSwBtn.innerHTML = off ? ICON_MIC_OFF : ICON_MIC_ON;
  }
  const txt = document.getElementById('txt');
  if (txt) {
    if (txtHint === null) txtHint = txt.getAttribute('placeholder') || '';
    txt.setAttribute('placeholder', off ? 'Mesaj yaz… (mikrofon kapalı: seni sesle duymuyor, yazdığını okur)' : txtHint);
  }
  mic.disabled = off;
  handsBtn.disabled = off;
  mic.classList.toggle('micblock', off);
  handsBtn.classList.toggle('micblock', off);
}
function applyMic(s) {
  if (!s || typeof s.kapali !== 'boolean') return;
  micSw = s;
  if (s.kapali) {   // this page's own capture (phone) stops at once: the browser lets go of the device, nothing is sent
    try { if (typeof voice.kill === 'function') voice.kill(); else { voice.pttEnd(); voice.stopHands(); } } catch (x) { /* yoksay */ }
  }
  paintMic();
}
async function readMic() {
  try { applyMic(await (await fetch('/api/lucy/mic', { headers: authHeaders(), cache: 'no-store' })).json()); }
  catch (e) { /* the last known state stays shown */ }
}
async function toggleMic() {
  try {
    const r = await (await fetch('/api/lucy/mic', {
      method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify({ kapali: !micSw.kapali }),
    })).json();
    if (r.ok) applyMic(r); else toast(r.detail || 'Olmadı');
  } catch (e) { toast('Bağlantı hatası'); }
}
if (micSwBtn) micSwBtn.addEventListener('click', toggleMic);
const micBannerBtn = document.getElementById('micBannerOn');
if (micBannerBtn) micBannerBtn.addEventListener('click', toggleMic);
paintMic();
readMic();
setInterval(() => { if (!document.hidden) readMic(); }, 10000);   // the websocket push is the fast path; this is the net

// Backup brain: Claude unreachable -> she runs on a free model (core/brain_fallback); the page says so plainly with the time.
const brainBanner = document.getElementById('brainBanner');
async function readBrain() {
  if (!brainBanner) return;
  try {
    const s = await (await fetch('/api/lucy/brain', { headers: authHeaders(), cache: 'no-store' })).json();
    if (s && s.active) {
      const at = new Date(s.since * 1000).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
      brainBanner.textContent = `Yedek beyin: Claude'a ulaşılamıyor (${s.reason}). ${s.label} ile düşünüyor · ${at}'den beri. Claude dönünce kendiliğinden geri geçer.`;
      brainBanner.hidden = false;
    } else brainBanner.hidden = true;
  } catch (e) { /* the last known state stays shown */ }
}
readBrain();
setInterval(() => { if (!document.hidden) readBrain(); }, 15000);

// Avatara dokunmak da araya girmektir.
// (Phone only: on the PC page a click on her is a poke; her voice plays on the PC and is stopped there.)
if (PAGE === 'phone') document.getElementById('stage').addEventListener('click', () => { if (player.isPlaying() || av.state === 'speaking') interrupt(); });

// ---- Dosya gönder (📎) ----
const attach = document.getElementById('attach');
const fileIn = document.getElementById('file');
attach.addEventListener('click', () => fileIn.click());
fileIn.addEventListener('change', async () => {
  const files = Array.from(fileIn.files || []);
  fileIn.value = '';
  for (const f of files) {
    attach.classList.add('busy');
    bubble('progress', `${f.name} yükleniyor…`);
    const prog = chat.lastChild;
    try {
      const fd = new FormData();
      fd.append('file', f, f.name);
      const r = await fetch('/api/upload', { method: 'POST', headers: authHeaders(), body: fd });
      const j = await r.json();
      if (prog && prog.parentNode) prog.remove();
      if (j.status !== 'ok') bubble('system', 'Yüklenemedi: ' + (j.error || r.status));
    } catch (e) {
      if (prog && prog.parentNode) prog.remove();
      bubble('system', 'Yüklenemedi: bağlantıyı kontrol et.');
    }
    attach.classList.remove('busy');
  }
});

// ---- Body view: close-up card / full body behind the chat / hidden (Eray 2026-11-26). The 16.8 MB body may come
// late or never on mobile data; chat never waits for it. ----
const app = document.getElementById('app');
const phTxt = document.getElementById('phTxt');
const viewBtn = document.getElementById('view');
// The PC page always shows her whole body (no view cycling, no screen-overlay view: not a fake desktop).
const VIEWS = PAGE === 'pc' ? ['full'] : ['bust', 'full', 'desk', 'hidden'];
const VIEW_ICON = {
  bust: '<svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="9" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></svg>',
  full: '<svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="4" r="2"/><path d="M12 7v7"/><path d="M8 10h8"/><path d="m9 22 3-8 3 8"/></svg>',
  desk: '<svg class="i" viewBox="0 0 24 24"><rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8"/><path d="M12 17v4"/></svg>',
  hidden: '<svg class="i" viewBox="0 0 24 24"><path d="M9.9 4.2A10 10 0 0 1 12 4c7 0 10 8 10 8a17 17 0 0 1-2.2 3.4"/><path d="M6.6 6.6A17 17 0 0 0 2 12s3 8 10 8a9.7 9.7 0 0 0 5.4-1.6"/><path d="M2 2l20 20"/></svg>',
};
// Desktop view: the PC screen (JPEG every ~1.5 s) with the phone's own live Lucy drawn where her window is. Her real
// window is hidden from screen capture (so her own eyes never see herself), hence the overlay instead of a screenshot.
const wrapEl = document.getElementById('stageWrap');
const deskImg = document.getElementById('deskImg');
let deskOn = false, deskTimer = null, deskUrl = null, deskMeta = null;
function deskLayout() {
  if (!deskOn || !deskMeta) return;
  const ar = Number(deskMeta.aspect) || 1.78;
  const maxW = app.clientWidth - 24;
  const maxH = app.clientHeight * (window.innerWidth > window.innerHeight ? 0.78 : 0.6);
  const h = Math.min(maxW / ar, maxH), w = h * ar;
  wrapEl.style.width = w + 'px';
  wrapEl.style.height = h + 'px';
  const r = deskMeta.rect || { x: 0, y: 0, w: 0.2, h: 0.4 };
  const st = document.getElementById('stage');
  const sw = Math.round(r.w * w) + 'px', sh = Math.round(r.h * h) + 'px';
  const resized = st.style.width !== sw || st.style.height !== sh;
  st.style.left = (r.x * w) + 'px';
  st.style.top = (r.y * h) + 'px';
  st.style.width = sw;
  st.style.height = sh;
  if (resized) window.dispatchEvent(new Event('resize'));
}
async function deskFrame() {
  if (!deskOn) return;
  if (!document.hidden && !app.classList.contains('tab-admin')) {
    try {
      const w = Math.min(1280, Math.round((app.clientWidth - 24) * Math.min(2, window.devicePixelRatio || 1)));
      const r = await fetch('/api/admin/screen?w=' + w, { headers: authHeaders(), cache: 'no-store' });
      if (r.ok && deskOn) {
        deskMeta = JSON.parse(r.headers.get('X-Lucy-Screen') || '{}');
        const u = URL.createObjectURL(await r.blob());
        const old = deskUrl;
        deskImg.onload = () => { if (old) URL.revokeObjectURL(old); };
        deskImg.src = u;
        deskUrl = u;
        deskLayout();
      }
    } catch { /* bağlantı koptu: sonraki karede yeniden dener */ }
  }
  if (deskOn) deskTimer = setTimeout(deskFrame, 1500);
}
function deskToggle(on) {
  if (on === deskOn) return;
  deskOn = on;
  clearTimeout(deskTimer);
  if (on) { deskFrame(); return; }
  const st = document.getElementById('stage');
  for (const k of ['left', 'top', 'width', 'height']) st.style[k] = '';
  wrapEl.style.width = '';
  wrapEl.style.height = '';
  if (deskUrl) { URL.revokeObjectURL(deskUrl); deskUrl = null; }
  deskImg.removeAttribute('src');
}
window.addEventListener('resize', () => { if (deskOn) deskLayout(); });
const VIEW_KEY = 'lucy_mobile_view';
let view = VIEWS[0];
try { view = VIEWS.includes(localStorage.getItem(VIEW_KEY)) ? localStorage.getItem(VIEW_KEY) : VIEWS[0]; } catch { /* yoksay */ }
function applyView(v, save = true) {
  view = v;
  app.classList.toggle('full', v === 'full');
  app.classList.toggle('hidden-body', v === 'hidden');
  app.classList.toggle('desk', v === 'desk');
  if (viewBtn) {
    viewBtn.innerHTML = VIEW_ICON[v];
    viewBtn.classList.toggle('on', v === 'full' || v === 'desk');
  }
  av.setShown(v !== 'hidden' && !app.classList.contains('tab-admin'));   // one visible body (core/body_views)
  if (av.setFraming) av.setFraming(v === 'full' || v === 'desk' ? 'full' : 'bust');
  deskToggle(v === 'desk');
  if (save) { try { localStorage.setItem(VIEW_KEY, v); } catch { /* yoksay */ } }
  setTimeout(() => { window.dispatchEvent(new Event('resize')); chat.scrollTop = chat.scrollHeight; }, 380);
}
if (viewBtn) viewBtn.addEventListener('click', () => applyView(VIEWS[(VIEWS.indexOf(view) + 1) % VIEWS.length]));
applyView(view, false);
const bodyT0 = Date.now();
const bodyPoll = setInterval(() => {
  if (av.ready) { app.classList.add('has-body'); applyView(view, false); clearInterval(bodyPoll); }
  else if (Date.now() - bodyT0 > 45000) { phTxt.textContent = 'Beden yüklenemedi, sohbet çalışıyor'; clearInterval(bodyPoll); }
}, 500);

// ---- Touch: a finger stroke on the head is a head pat. The desktop detects pats from a HOVERING cursor; on a phone
// the finger is "pressed", which the pat detector rejects, and touch drags emit no mousemove. So a touch is fed as a
// hovering cursor in canvas coordinates; lifting the finger = cursor left. Taps still poke (canvas click). ----
const stageEl = document.getElementById('stage');
function stageNdc(e) {
  const c = stageEl.querySelector('canvas') || stageEl;
  const r = c.getBoundingClientRect();
  return [((e.clientX - r.left) / Math.max(1, r.width)) * 2 - 1, -((e.clientY - r.top) / Math.max(1, r.height)) * 2 + 1];
}
function feed(e, inside) {
  if (e.pointerType === 'mouse' || typeof window.__setCursor !== 'function') return;
  e.stopPropagation();   // keep the window-level "pressed" listeners out: a stroking finger is a hover here
  const [x, y] = stageNdc(e);
  window.__setCursor(x, y, false, inside);
}
stageEl.addEventListener('pointerdown', (e) => feed(e, true));
stageEl.addEventListener('pointermove', (e) => feed(e, true));
stageEl.addEventListener('pointerup', (e) => feed(e, false));
stageEl.addEventListener('pointercancel', (e) => feed(e, false));

// ---- Tabs: Sohbet / Admin ----
const toastEl = document.getElementById('toast');
let toastT = null;
function toast(msg) {
  toastEl.textContent = msg;
  toastEl.classList.add('show');
  clearTimeout(toastT);
  toastT = setTimeout(() => toastEl.classList.remove('show'), 2200);
}
const admin = initAdmin({ el: document.getElementById('admin'), toast, av });
// The PC page (pc.js) reaches the same objects instead of building its own.
window.__lucyPage = { page: PAGE, av, admin, toast, bubble };
document.querySelectorAll('#tabs button').forEach((b) => b.addEventListener('click', () => {
  const isAdmin = b.dataset.tab === 'admin';
  document.querySelectorAll('#tabs button').forEach((x) => x.classList.toggle('on', x === b));
  app.classList.toggle('tab-admin', isAdmin);
  av.setShown(!isAdmin && view !== 'hidden');   // the admin tab hides her: the desktop window may show her again
  if (isAdmin) admin.open(); else { admin.close(); setTimeout(() => window.dispatchEvent(new Event('resize')), 50); }
}));
