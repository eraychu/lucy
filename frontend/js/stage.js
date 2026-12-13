/**
 * The stage view: the surface beside her + subtitles. It only RENDERS what the backend says (core/stage.py is the single
 * authority; `{type:"stage"}` / `{type:"subtitle"}` arrive on the same WebSocket as everything else, and the current
 * state is fetched from `GET /api/pc/stage` when the page opens or reconnects). Nothing here decides anything.
 *
 * Two homes, one module:
 *  - `/static/stage.html?role=panel|subtitle` — the two small desktop windows (body/stage_window.py);
 *  - the PC page (`data-page="pc"`): the card and the subtitle line are added inside `#stageWrap`.
 *
 * Safety: markdown is rendered by stage_md.js (everything escaped); an HTML page she made is shown in an iframe with
 * `sandbox="allow-scripts"` ONLY (no same-origin: it cannot reach Lucy's API, her token or this page); a web page is shown
 * in a sandboxed iframe too. This module never builds markup from text except through those two paths.
 */
import { withToken } from '/static/js/auth.js';
import { getJson, postJson } from '/static/js/pc_util.js';
import { renderMarkdown, escapeHtml } from '/static/js/stage_md.js';

const standalone = /stage\.html$/.test(location.pathname);
const role = standalone ? (new URLSearchParams(location.search).get('role') || 'panel') : 'inline';
const viewId = `${role}-${Math.random().toString(36).slice(2, 8)}`;
const API = '/api/pc/stage';

let surface = null;   // #stSurface
let subEl = null;     // #stSub
let subTimer = 0;
let rev = -1;         // the rev drawn now

function mount() {
  if (standalone) {
    document.documentElement.dataset.stagePage = '1';
    document.documentElement.dataset.stageRole = role;
    surface = document.getElementById('stSurface');
    subEl = document.getElementById('stSub');
    return;
  }
  const wrap = document.getElementById('stageWrap');
  if (!wrap) return;
  surface = document.createElement('div');
  surface.id = 'stSurface';
  surface.hidden = true;
  subEl = document.createElement('div');
  subEl.id = 'stSub';
  subEl.className = 'st-sub';
  subEl.innerHTML = '<span></span>';
  wrap.append(surface, subEl);
}

function ack(r, ok) {
  postJson(`${API}/ack`, { rev: r, view: viewId, ok }).catch(() => { /* the backend will say "not confirmed" */ });
}

function btn(label, title, fn) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'st-btn';
  b.textContent = label;
  b.title = title;
  b.addEventListener('click', fn);
  return b;
}

function noteIn(body, text) {
  body.innerHTML = `<div class="st-note">${escapeHtml(text)}</div>`;
}

function render(s) {
  const card = document.createElement('div');
  card.className = 'st-card';
  const head = document.createElement('div');
  head.className = 'st-head';
  const title = document.createElement('div');
  title.className = 'st-title';
  title.textContent = s.title || '';
  title.title = s.title || '';
  head.append(title);
  const body = document.createElement('div');
  body.className = 'st-body';
  if (s.can_open) {
    head.append(btn('Uygulamada aç', 'Bu dosyayı / adresi kendi uygulamasında aç', async () => {
      try {
        const r = await postJson(`${API}/open`, {});
        if (!r.ok) noteIn(body, r.detail || 'Açılamadı');
      } catch { noteIn(body, 'Açılamadı'); }
    }));
  }
  head.append(btn('×', 'Kapat', () => { postJson(`${API}/close`, {}).catch(() => { /* the next state message says what is shown */ }); }));
  card.append(head, body);

  const done = (ok) => ack(s.rev, ok);
  if (s.kind === 'markdown') {
    body.innerHTML = renderMarkdown(s.text);
    done(true);
  } else if (s.kind === 'text') {
    const pre = document.createElement('pre');
    pre.className = 'plain';
    pre.textContent = s.text;
    body.append(pre);
    done(true);
  } else if (s.kind === 'code') {
    const pre = document.createElement('pre');
    const code = document.createElement('code');
    code.textContent = s.text;
    if (s.lang) {
      const l = document.createElement('span');
      l.className = 'st-lang';
      l.textContent = s.lang;
      pre.append(l);
    }
    pre.append(code);
    body.append(pre);
    done(true);
  } else if (s.kind === 'image') {
    body.classList.add('img');
    const img = document.createElement('img');
    img.alt = s.title || '';
    img.addEventListener('load', () => done(true));
    img.addEventListener('error', () => { noteIn(body, 'Resim yüklenemedi'); done(false); });
    img.src = withToken(s.content_url);
    body.append(img);
  } else if (s.kind === 'html' || s.kind === 'url') {
    body.classList.add('flush');
    const fr = document.createElement('iframe');
    // html she made: scripts yes, same-origin NO. A web page: its own origin is not ours, so same-origin only affects it.
    fr.setAttribute('sandbox', s.kind === 'html' ? 'allow-scripts' : 'allow-scripts allow-same-origin allow-forms allow-popups');
    fr.setAttribute('referrerpolicy', 'no-referrer');
    fr.addEventListener('load', () => done(true));
    fr.src = s.kind === 'html' ? withToken(s.content_url) : s.url;
    body.append(fr);
  } else {
    noteIn(body, 'Bu tür gösterilemiyor');
    done(false);
  }
  surface.replaceChildren(card);
  surface.hidden = false;
}

function apply(s) {
  if (!surface || !s || s.rev === rev) return;
  rev = s.rev;
  if (!s.visible) {
    surface.hidden = true;
    surface.replaceChildren();
    return;
  }
  render(s);
}

function showSub(text, ms) {
  if (!subEl) return;
  clearTimeout(subTimer);
  const span = subEl.firstElementChild;
  if (!text) { subEl.classList.remove('on'); return; }
  span.textContent = text;
  subEl.classList.add('on');
  // sentence-level timing: it stays for the sentence, then fades (a new sentence replaces it at once)
  subTimer = setTimeout(() => subEl.classList.remove('on'), Math.max(800, Number(ms) || 0) + 700);
}

async function refresh() {
  try { apply(await getJson(API)); } catch { /* the backend is not up yet; the socket reopen retries */ }
}

function connect() {
  let ws;
  try { ws = new WebSocket(withToken(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`)); } catch { setTimeout(connect, 2500); return; }
  ws.onopen = () => { refresh(); };
  ws.onmessage = (ev) => {
    let d;
    try { d = JSON.parse(ev.data); } catch { return; }
    if (d.type === 'stage') apply(d);
    else if (d.type === 'subtitle') showSub(d.text, d.ms);
  };
  ws.onclose = () => { setTimeout(connect, 2500); };
  ws.onerror = () => { try { ws.close(); } catch { /* already closed */ } };
}

function boot() {
  mount();
  if (!surface) return;
  if (role === 'panel' || role === 'inline') refresh();
  connect();
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();

// for tests / the debug panel: nothing here changes state, it only lets a harness feed the same messages
window.__lucyStage = { apply, showSub, role, get rev() { return rev; } };
