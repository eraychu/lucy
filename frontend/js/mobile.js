import { createAvatar } from '/static/js/avatar.js';
import { createPlayer } from '/static/js/mobile_audio.js';
import { createVoice, micAvailable } from '/static/js/mobile_voice.js';
import { authHeaders } from '/static/js/auth.js';

const chat = document.getElementById('chat');
const dot = document.getElementById('dot');
const status = document.getElementById('status');
const tag = document.getElementById('stateTag');
const LABEL = { idle: 'bekliyor', listening: 'dinliyor', thinking: 'düşünüyor', speaking: 'konuşuyor', watching: 'izliyor' };
let historyLoaded = false;
const localEcho = new Set();

function bubble(role, text) {
  const d = document.createElement('div');
  d.className = 'b ' + role;
  d.textContent = text;
  chat.appendChild(d);
  chat.scrollTop = chat.scrollHeight;
  while (chat.children.length > 80) chat.removeChild(chat.firstChild);
}

async function loadHistory() {
  if (historyLoaded) return;
  historyLoaded = true;
  try {
    const r = await (await fetch('/api/chat', { headers: authHeaders() })).json();
    chat.innerHTML = '';
    r.messages.forEach((m) => bubble(m.role, m.text));
  } catch (e) { /* geçmiş yüklenemedi, sorun değil */ }
}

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
    if (d.type === '_open') { dot.classList.add('on'); status.textContent = 'Bağlandı'; loadHistory(); if (player.enabled) announceAudio(); }
    else if (d.type === '_close') { dot.classList.remove('on'); status.textContent = 'Bağlantı koptu, yeniden deniyorum…'; }
    else if (d.type === 'state') { tag.textContent = LABEL[d.value] || d.value; }
    else if (d.type === 'chat') {
      if (d.role === 'user' && localEcho.has(d.text)) { localEcho.delete(d.text); return; }
      bubble(d.role, d.text);
    }
    else if (d.type === 'status') { status.textContent = d.value || 'Hazır'; }
  },
});

function sendText(v) {
  v = (v || '').trim();
  if (!v) return;
  localEcho.add(v);
  av.sendCommand(v);
  bubble('user', v);
}

document.getElementById('bar').addEventListener('submit', (e) => {
  e.preventDefault();
  const t = document.getElementById('txt');
  sendText(t.value);
  t.value = '';
});

// ---- Ses: cevap sesi telefonda (🔇/🔊) ----
const snd = document.getElementById('snd');
function setSoundBtn() { snd.textContent = player.enabled ? '🔊' : '🔇'; snd.classList.toggle('on', player.enabled); }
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
  bubble('progress', '🎙️ Duyuluyor…');
  const prog = chat.lastChild;
  try {
    const r = await fetch('/api/voice', { method: 'POST', headers: authHeaders({ 'Content-Type': 'audio/wav' }), body: blob });
    const j = await r.json();
    if (prog && prog.parentNode) prog.remove();
    if (j.status === 'ok' && j.text) { localEcho.add(j.text); bubble('user', '🎤 ' + j.text); }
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
    ensureAudioOn();
    try { await voice.startHands(); bubble('system', 'Eller serbest açık: konuş, Lucy konuşurken araya girebilirsin.'); }
    catch (x) { micError(x); }
  });
}

// Avatara dokunmak da araya girmektir.
document.getElementById('stage').addEventListener('click', () => { if (player.isPlaying() || av.state === 'speaking') interrupt(); });

// ---- Dosya gönder (📎) ----
const attach = document.getElementById('attach');
const fileIn = document.getElementById('file');
attach.addEventListener('click', () => fileIn.click());
fileIn.addEventListener('change', async () => {
  const files = Array.from(fileIn.files || []);
  fileIn.value = '';
  for (const f of files) {
    attach.classList.add('busy');
    bubble('progress', `⬆️ ${f.name} yükleniyor…`);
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
