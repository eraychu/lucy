/**
 * Lucy's animation workshop (/anim): Eray's editor for her own moves (lucyclip/1).
 *
 * Standalone page: its own renderer + its own VRM (js/anim/viewport.js), NOT a view of her live body. The clip JSON is the
 * single document; every edit is debounced to POST /api/own-moves/validate and the preview plays the COMPILED form Python
 * returns (the page never computes limits or easing for the preview). Modules: clipModel (pure data + undo), api,
 * viewport, timeline (dope sheet), inspector, guideData, vrmaImport, ui.
 */
import { loadAnimationPack } from './vrm/packedClips.js';
import { api } from './anim/api.js';
import { createViewport } from './anim/viewport.js';
import { createTimeline } from './anim/timeline.js';
import { createInspector } from './anim/inspector.js';
import { importVrma } from './anim/vrmaImport.js';
import { loadGuide, restPose, pakPoseAt, pakLabel } from './anim/guideData.js';
import { h, $, toast, askText, choose } from './anim/ui.js';
import {
  History, newClip, cloneClip, normalizeClip, exportClip, mirrorClip, mirrorBone, moveKey, upsertKey, qmul, qconj, qangleDeg, QID,
  deltaKey, isLowerBody, keyIndexAt, trackOf, neighbours, snapT, ID_RE, suggestId, boneTr, EXPR_TR, trackLabel,
} from './anim/clipModel.js';

const LS_DRAFTS = 'lucy_anim_local_drafts';
const LS_TRASH = 'lucy_anim_trash';
const STEP = 1 / 30;

const S = {
  clip: null, view: 'clip', pakKey: '', sel: { bone: '', expr: '' }, time: 0, result: null, compiled: null, vstate: 'idle',
  G: {}, guideOk: false, rest: {}, pack: null, pakKeys: [], rows: [], trashRows: [], saved: '', server: { state: 'unknown', text: '' },
  filter: 'all', q: '', ghost: false, importNotes: [], statusText: '', playBusyUntil: 0, lucyHint: '',
};
const hist = new History();

/** Report a failure to Eray instead of leaving an unhandled promise rejection behind. */
function report(e) { console.warn('[anim]', e); toast('Beklenmeyen bir sorun oldu: ' + (e && e.message ? e.message : e), 'bad', 6000); }
const A = (fn) => (...args) => {
  try { const r = fn(...args); if (r && typeof r.catch === 'function') r.catch(report); return r; } catch (e) { report(e); return undefined; }
};

// ------------------------------------------------------------------------------------------------ local storage
const lsGet = (k) => { try { return JSON.parse(localStorage.getItem(k) || '{}') || {}; } catch { return {}; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode: no local safety net */ } };

// ------------------------------------------------------------------------------------------------ banner / chip
function setBanner(text, cls = '') {
  const b = $('#banner');
  b.hidden = !text;
  b.className = cls;
  b.textContent = text || '';
}
function serverProblem(r, what) {
  if (r.status === 404) setBanner(`${what}: bu sunucuda hareket kütüphanesi bulunamadı (404). Pak klipleri yine önizlenebilir; kaydetme ve doğrulama çalışmaz.`, 'err');
  else if (r.status === 0) setBanner(`${what}: sunucuya ulaşılamıyor. Düzenleme sürer, ama doğrulama / önizleme güncellenmez; taslaklar bu tarayıcıda saklanır.`, 'err');
  else if (r.status >= 500) setBanner(`${what}: sunucu hata verdi (${r.status}). Biraz sonra tekrar dene; değişiklikler bu sayfada duruyor.`, 'err');
  else setBanner(`${what}: ${r.error}`, 'err');
}
function updateChip() {
  const c = $('#statusChip');
  const r = S.result;
  let text = '', cls = 'wait';
  if (!S.clip || S.view === 'pak') { text = S.view === 'pak' ? 'pak klibi (salt okunur)' : 'hareket seçilmedi'; cls = ''; }
  else if (S.vstate === 'wait') text = 'doğrulanıyor…';
  else if (S.vstate === 'down') { text = 'doğrulama yok (sunucu)'; cls = 'bad'; }
  else if (r && !r.ok) { text = `${r.errors.length} hata`; cls = 'bad'; }
  else if (r && r.clipped && r.clipped.length) { text = `geçerli · ${r.clipped.length} düzeltme notu`; cls = 'ok'; }
  else if (r) { text = 'geçerli ✓'; cls = 'ok'; }
  c.textContent = text;
  c.className = cls;
  updateButtons();
}

// ------------------------------------------------------------------------------------------------ dirty / buttons
const jsonOf = (c) => (c ? JSON.stringify(exportClip(c)) : '');
const isDirty = () => !!S.clip && jsonOf(S.clip) !== S.saved;
function updateButtons() {
  const has = !!S.clip;
  const valid = has && S.result && S.result.ok && S.vstate !== 'down';
  $('#bUndo').disabled = !hist.canUndo; $('#bRedo').disabled = !hist.canRedo;
  $('#bDup').disabled = !has; $('#bDraft').disabled = !has; $('#bDel').disabled = !has;
  $('#bKeep').disabled = !valid;
  $('#bKeep').title = valid ? "Lucy'nin kendi havuzuna al (Lucy bu hareketi artık seçebilir)" : (has ? 'Hata varken saklanamaz (önce Kontrol sekmesindeki sorunları düzelt); taslak olarak kaydedebilirsin' : '');
  const busy = Date.now() < S.playBusyUntil;
  $('#bPlay').disabled = !valid || busy;
  $('#bPlay').title = S.lucyHint || (valid ? "Hareketi önce taslak olarak kaydeder, sonra Lucy'nin gerçek bedeninde oynatır" : 'Geçerli bir hareket gerekli');
  $('#bPlayPause').disabled = !viewport || !viewport.hasClip;
  $('#bStart').disabled = !viewport || !viewport.hasClip;
  const dirty = isDirty();
  $('#dirtyDot').hidden = !dirty;
  $('#curName').textContent = S.view === 'pak' ? `pak: ${pakLabel(S.G, S.pakKey).name}` : (S.clip ? `${S.clip.title || S.clip.id}  ·  ${S.clip.id}` : '');
}

// ------------------------------------------------------------------------------------------------ viewport + timeline
let viewport = null, timeline = null, inspector = null;
const duration = () => (S.view === 'pak' ? (viewport ? viewport.duration : 0) : (S.clip ? S.clip.duration_s : 0));
let lastSync = 0;
function onTime(t, playing) {
  S.time = t;
  timeline.setTime(t);
  $('#timeLbl').textContent = `${t.toFixed(2)} / ${duration().toFixed(2)} sn`;
  if (playing && performance.now() - lastSync > 120) { lastSync = performance.now(); inspector.syncValues(); }
}
function seek(t, { sync = true } = {}) {
  const d = Math.max(0, duration());
  S.time = Math.max(0, Math.min(d, t));
  viewport.seek(S.time);
  onTime(S.time, false);
  if (sync) { inspector.syncValues(); updateGhost(); }
}
function updateGhost() {
  if (!viewport) return;
  const keys = S.clip && S.sel.bone && S.view === 'clip' ? trackOf(S.clip, 'bone', S.sel.bone) : null;
  if (!S.ghost || !keys) { viewport.setGhost(false, null, null); return; }
  const { prev, next } = neighbours(keys, S.time);
  viewport.setGhost(true, prev ? prev.t : (keys[0].t < S.time ? keys[0].t : 0), next ? next.t : null);
}

function selectBone(bone, focus = false) {
  S.sel = { bone, expr: '' };
  viewport.setSelected(bone);
  if (focus && /Thumb|Index|Middle|Ring|Little/.test(bone)) viewport.focusBone(bone);   // fingers are tiny: bring them closer
  $('#pickInfo').textContent = bone ? boneTr(bone) : '';
  inspector.switchTab('bone');
  timeline.render();
  updateGhost();
}
function selectExpr(name) {
  S.sel = { bone: '', expr: name };
  viewport.setSelected('');
  $('#pickInfo').textContent = 'ifade: ' + (EXPR_TR[name] || name);
  inspector.switchTab('expr');
  timeline.render();
}
function jumpTo(info) {
  if (info.bone) selectBone(info.bone); else if (info.expr) selectExpr(info.expr);
  if (info.t !== null && info.t !== undefined) seek(Math.min(info.t, duration()));
}

// ------------------------------------------------------------------------------------------------ editing core
function showClip() {
  if (S.view === 'clip') return;
  S.view = 'clip';
  if (S.compiled) viewport.setCompiled(S.compiled).then(() => { seek(Math.min(S.time, duration())); }).catch(report); else viewport.clear();
  setViewMsg('');
  refreshAll();
}
function afterEdit(opts = {}) {
  updateButtons();
  if (!opts.noTimeline) timeline.render();
  inspector.sync();
  $('#timeLbl').textContent = `${S.time.toFixed(2)} / ${duration().toFixed(2)} sn`;
  scheduleValidate();
  updateGhost();
}
function edit(tag, fn, opts = {}) {
  if (!S.clip) return;
  if (S.view === 'pak') showClip();
  hist.record(S.clip, opts.coalesce ? tag : '');
  fn(S.clip);
  afterEdit(opts);
}
function restore(obj) {
  S.clip = normalizeClip(obj);
  if (S.time > S.clip.duration_s) S.time = S.clip.duration_s;
  afterEdit();
}
function undo() { const o = hist.undo(S.clip); if (o) restore(o); }
function redo() { const o = hist.redo(S.clip); if (o) restore(o); }

// ------------------------------------------------------------------------------------------------ validation
let vTimer = 0, vSeq = 0, vCtl = null;
function scheduleValidate(delay = 160) {
  if (!S.clip) return;
  S.vstate = 'wait';
  clearTimeout(vTimer);
  vTimer = setTimeout(A(runValidate), delay);
  updateChip();
}
async function runValidate() {
  if (!S.clip) return;
  const seq = ++vSeq;
  if (vCtl) vCtl.abort();
  vCtl = new AbortController();
  const r = await api.validate(exportClip(S.clip), vCtl.signal);
  if (seq !== vSeq || r.aborted) return;
  const d = r.data;
  if (!d || !Array.isArray(d.errors)) {
    S.vstate = 'down'; S.result = null;
    serverProblem(r, 'Doğrulama');
    updateChip(); inspector.sync();
    return;
  }
  if (S.server.state !== 'ok') setBanner('');
  S.server.state = 'ok';
  S.vstate = 'ok';
  S.result = { ok: !!d.ok && !d.errors.length, errors: d.errors, clipped: d.clipped || [], clip: d.clip || null };
  if (d.compiled) {
    S.compiled = d.compiled;
    if (S.view === 'clip') {
      const ok = await viewport.setCompiled(d.compiled);
      if (seq !== vSeq) return;
      if (ok) viewport.seek(Math.min(S.time, viewport.duration)); else setViewMsg('Önizleme kurulamadı (model ya da klip hatası).');
    }
  }
  if (S.view === 'clip') setViewMsg(!d.compiled && S.compiled ? 'Hata var: önizleme son geçerli hâli gösteriyor.' : (!S.compiled ? 'Önizleme için hareket geçerli olmalı: Kontrol sekmesine bak.' : ''));
  updateChip(); inspector.sync(); updateGhost();
}
function setViewMsg(t, back = false) {
  const m = $('#viewMsg');
  m.hidden = !t;
  m.textContent = t || '';
  if (t && back && S.clip) m.append(' ', h('button', { class: 'sm', text: '← Hareketime dön', onclick: showClip }));
}

// ------------------------------------------------------------------------------------------------ opening / leaving
async function confirmLeave() {
  if (!isDirty()) return true;
  const pick = await choose({
    title: 'Kaydedilmemiş değişiklikler var',
    text: `"${S.clip.title || S.clip.id}" hareketinde kaydedilmemiş değişiklik var. Ne yapalım?`,
    buttons: [{ id: 'cancel', text: 'Vazgeç' }, { id: 'drop', text: 'Değişiklikleri at', cls: 'warn' }, { id: 'save', text: 'Taslak kaydet ve devam et', cls: 'pri' }],
  });
  if (pick === 'cancel') return false;
  if (pick === 'save') return !!(await saveDraft(true));
  return true;
}
function loadClip(obj, { dirty = false, notes = [] } = {}) {
  S.clip = normalizeClip(obj);
  S.view = 'clip'; S.pakKey = '';
  S.result = null; S.compiled = null; S.time = 0; S.importNotes = notes;
  S.sel = { bone: '', expr: '' };
  hist.reset();
  S.saved = dirty ? '' : jsonOf(S.clip);
  viewport.setSelected('');
  viewport.clear();
  setViewMsg('');
  $('#pickInfo').textContent = '';
  refreshAll();
  A(runValidate)();
  S.vstate = 'wait'; updateChip();
  renderLibrary();
}
function closeClip() {
  S.clip = null; S.result = null; S.compiled = null; S.saved = ''; S.sel = { bone: '', expr: '' }; hist.reset();
  viewport.clear(); viewport.setSelected('');
  setViewMsg('Soldan bir hareket seç ya da "+ Yeni hareket" ile başla.');
  refreshAll(); renderLibrary();
}
function refreshAll() {
  timeline.render(); inspector.sync(); updateChip();
  $('#timeLbl').textContent = `${S.time.toFixed(2)} / ${duration().toFixed(2)} sn`;
  timeline.setTime(S.time);
}

async function openRow(row) {
  if (!(await confirmLeave())) return;
  const r = await api.get(row.id, { draft: !!row.has_draft });
  if (!r.ok || !r.data || !r.data.tracks) { toast(`Hareket yüklenemedi: ${r.error || 'bozuk veri'}`, 'bad'); return; }
  loadClip(r.data);
}
async function openLocal(id) {
  if (!(await confirmLeave())) return;
  const d = lsGet(LS_DRAFTS)[id];
  if (d) loadClip(d.clip, { dirty: true });
}
async function previewPak(key) {
  if (!viewport) return;
  const dur = await viewport.setPak(key);
  if (!dur) { toast('Bu pak klibi yüklenemedi.', 'bad'); return; }
  viewport.pause();
  S.view = 'pak'; S.pakKey = key; S.time = 0;
  viewport.seek(0);
  const l = pakLabel(S.G, key);
  setViewMsg(`Pak klibi (salt okunur): ${l.name}${l.short ? ' — ' + l.short : ''}`, true);
  inspector.setPak(key);
  refreshAll();
  renderLibrary();
}

// ------------------------------------------------------------------------------------------------ library
async function refreshLibrary() {
  const r = await api.list();
  if (r.ok && Array.isArray(r.data)) {
    S.rows = r.data;
    S.server.state = 'ok';
    if (S.vstate !== 'down') setBanner('');
    const t = await api.trash();
    const ids = new Set(S.rows.map((x) => x.id));
    S.trashRows = (t.ok && Array.isArray(t.data) ? t.data : []).filter((x) => !ids.has(x.id));
    const local = lsGet(LS_TRASH);
    for (const [id, v] of Object.entries(local)) if (!ids.has(id) && !S.trashRows.some((x) => x.id === id)) S.trashRows.push({ id, title: v.title || id, author: v.author, meaning: { short: '' }, trashLocal: true });
  } else {
    S.rows = [];
    S.server.state = 'down';
    serverProblem(r, 'Kütüphane');
  }
  renderLibrary();
}

const CHIPS = [['all', 'Hepsi'], ['kept', 'Saklı'], ['draft', 'Taslak'], ['trash', 'Çöp'], ['pak', 'Pak']];
function renderChips() {
  const box = $('#chips');
  box.innerHTML = '';
  for (const [id, t] of CHIPS) box.append(h('button', { class: S.filter === id ? 'on' : '', 'data-chip': id, text: t, onclick: () => { S.filter = id; renderLibrary(); } }));
}
function authorBadge(a) { return h('span', { class: 'badge ' + (a || ''), text: a || '?' }); }
function renderLibrary() {
  renderChips();
  const box = $('#libList');
  const q = S.q.trim().toLowerCase();
  const match = (...parts) => !q || parts.join(' ').toLowerCase().includes(q);
  box.innerHTML = '';
  const local = lsGet(LS_DRAFTS);
  const want = (f) => S.filter === 'all' || S.filter === f;
  const cur = S.view === 'clip' && S.clip ? S.clip.id : '';
  const add = (title, items) => { if (items.length) { box.append(h('div', { class: 'sec', text: `${title} (${items.length})` }), ...items); } };

  const item = (o) => {
    const el = h('div', { class: 'it' + (o.cur ? ' cur' : ''), 'data-id': o.id, onclick: o.onclick },
      h('div', { class: 'nm' }, h('b', { text: o.title }), ...o.badges),
      h('small', { text: o.sub }));
    if (o.acts && o.acts.length) el.append(h('div', { class: 'acts' + (o.showActs ? ' show' : '') }, o.acts));
    return el;
  };
  if (want('kept') || want('draft')) {
    const kept = [], drafts = [];
    for (const r of S.rows) {
      if (!match(r.id, r.title, r.meaning && r.meaning.short, r.author)) continue;
      const it = item({
        id: r.id, cur: r.id === cur, title: r.title || r.id, onclick: A(() => openRow(r)),
        badges: [authorBadge(r.author), h('span', { class: 'badge ' + (r.kept ? 'kept' : 'draft'), text: r.kept ? 'saklı' : 'taslak' }), r.kept && r.has_draft ? h('span', { class: 'badge draft', text: '+taslak' }) : null],
        sub: `${(r.meaning && r.meaning.short) || '—'} · ${r.duration_s ?? '?'} sn · ${r.layer === 'full' ? 'tüm beden' : 'üst beden'}`,
        acts: [h('button', { class: 'sm', text: 'Çoğalt', onclick: A((e) => { e.stopPropagation(); return duplicate(); }) }), h('button', { class: 'sm warn', text: 'Sil', onclick: A((e) => { e.stopPropagation(); return deleteCurrent(); }) })],
      });
      (r.kept ? kept : drafts).push(it);
    }
    if (want('kept')) add('Saklı hareketler (Lucy\'nin havuzunda)', kept);
    if (want('draft')) {
      add('Taslaklar (havuzda değil)', drafts);
      const loc = Object.entries(local).filter(([id, v]) => match(id, v.clip.title)).map(([id, v]) => item({
        id, cur: id === cur, title: v.clip.title || id, onclick: A(() => openLocal(id)),
        badges: [authorBadge(v.clip.author), h('span', { class: 'badge draft', text: 'yerel' })],
        sub: 'bu tarayıcıda saklı taslak (sunucuda değil)',
        acts: [h('button', { class: 'sm warn', text: 'Yerel taslağı sil', onclick: (e) => { e.stopPropagation(); dropLocal(id); renderLibrary(); } })],
      }));
      add('Yerel taslaklar (yalnız bu tarayıcıda)', loc);
    }
  }
  if (want('trash')) {
    add('Çöp (geri getirilebilir)', S.trashRows.filter((r) => match(r.id, r.title)).map((r) => item({
      id: r.id, title: r.title || r.id, onclick: () => {}, showActs: true,
      badges: [authorBadge(r.author), h('span', { class: 'badge trash', text: 'çöpte' })],
      sub: 'silindi; geri getirilebilir',
      acts: [h('button', { class: 'sm', text: 'Geri getir', onclick: A((e) => { e.stopPropagation(); return restoreMove(r.id); }) })],
    })));
  }
  if (S.filter === 'all' && !q && !box.children.length && S.server.state === 'ok') {
    box.append(h('div', { class: 'hint', style: { padding: '10px 12px' } }, 'Henüz kendi hareketin yok. "+ Yeni hareket" ile başla, bir .vrma / JSON içe aktar ya da aşağıdaki pak kliplerinden birinin pozunu kopyala.'));
  }
  if (want('pak')) {
    add('Pak klipleri (salt okunur kaynak)', S.pakKeys.filter((k) => { const l = pakLabel(S.G, k); return match(k, l.short, l.does); }).map((k) => {
      const l = pakLabel(S.G, k);
      return item({
        id: k, cur: S.view === 'pak' && S.pakKey === k, title: l.name, onclick: A(() => previewPak(k)),
        badges: [h('span', { class: 'badge pak', text: 'pak' })],
        sub: `${l.short || (S.guideOk ? 'anlamı kataloglanmamış' : '')}${l.duration ? ' · ' + l.duration + ' sn' : ''}` || ' ',
        acts: [h('button', { class: 'sm', text: 'Pozunu al', title: 'Araçlar sekmesinde bu klibi seç', onclick: (e) => { e.stopPropagation(); inspector.setPak(k); inspector.switchTab('tools'); } })],
      });
    }));
  }
  if (!box.children.length) {
    box.append(h('div', { class: 'hint', style: { padding: '14px' } }, S.server.state === 'down' ? 'Kütüphane yüklenemedi (üstteki uyarıya bak).' : (q ? 'Aramaya uyan bir şey yok.' : 'Henüz kendi hareketin yok. "+ Yeni hareket" ile başla ya da bir pak klibinden pozu kopyala.')));
  }
}

// ------------------------------------------------------------------------------------------------ library actions
const lowerId = (v) => String(v || '').trim();
function idError(v) {
  v = lowerId(v);
  if (!ID_RE.test(v)) return 'Kimlik own_ ile başlamalı; sonra küçük harf, rakam ya da alt çizgi (en çok 40): örn. own_selam';
  if (S.rows.some((r) => r.id === v) || lsGet(LS_DRAFTS)[v]) return 'Bu kimlikte bir hareket zaten var; başka bir ad seç.';
  return '';
}
async function newMove() {
  if (!(await confirmLeave())) return;
  const id = await askText({ title: 'Yeni hareket', label: 'Kimlik (own_ + küçük harf/rakam/alt çizgi, en çok 40)', value: 'own_', ok: 'Oluştur', check: idError });
  if (!id) return;
  const c = newClip(lowerId(id));
  c.meaning.does = ''; c.title = 'Yeni hareket';
  loadClip(c, { dirty: true });
  inspector.switchTab('clip');
  toast('Yeni hareket açıldı. Önce önizlemede bir kemiğe tıkla, kaydırıcıyı oynat; sonra Hareket sekmesinde ne yaptığını yaz.');
}
async function duplicate() {
  if (!S.clip) return;
  const base = S.clip.id.slice(0, 34) + '_kopya';
  const id = await askText({ title: 'Hareketi çoğalt', label: 'Yeni kimlik', value: base, ok: 'Çoğalt', check: idError });
  if (!id) return;
  const c = cloneClip(S.clip);
  c.id = lowerId(id); c.rev = 1; c.author = 'eray'; c.created = Math.floor(Date.now() / 1000);
  c.title = (S.clip.title + ' (kopya)').slice(0, 60);
  loadClip(c, { dirty: true });
  toast('Kopya açıldı; kaydetmediğin sürece kütüphanede görünmez.');
}
function saveLocal(clip) { const d = lsGet(LS_DRAFTS); d[clip.id] = { clip, at: Date.now() }; lsSet(LS_DRAFTS, d); }
function dropLocal(id) { const d = lsGet(LS_DRAFTS); delete d[id]; lsSet(LS_DRAFTS, d); }

/** Draft to the server; a clip the validator refuses is kept in THIS browser (a draft with errors cannot live on the server). */
async function saveDraft(quiet = false) {
  if (!S.clip) return false;
  const clip = exportClip(S.clip);
  const r = await api.save(clip, false);
  if (r.ok && r.data) {
    if (r.data.rev) S.clip.rev = r.data.rev;
    S.saved = jsonOf(S.clip);
    dropLocal(S.clip.id);
    if (!quiet) toast(`Taslak kaydedildi (r${S.clip.rev}). Lucy'nin havuzunda DEĞİL: havuza almak için "Sakla" (yalnız hatasız hareket).`, 'ok');
    await refreshLibrary(); updateChip();
    return true;
  }
  const refused = r.data && Array.isArray(r.data.errors) && r.data.errors.length;
  saveLocal(clip);
  S.saved = jsonOf(S.clip);
  toast(refused ? `Hata var (${r.data.errors.length}): sunucuya taslak olarak alınmadı. Bu tarayıcıda yerel taslak olarak saklandı; hataları düzeltince tekrar kaydet.`
    : `Sunucuya kaydedilemedi (${r.error}). Bu tarayıcıda yerel taslak olarak saklandı.`, 'bad', 7000);
  if (!refused) serverProblem(r, 'Kaydetme');
  renderLibrary(); updateChip();
  return 'local';
}
async function keepMove() {
  if (!S.clip || !S.result || !S.result.ok) return;
  const pick = await choose({
    title: "Lucy'nin havuzuna al",
    text: `"${S.clip.title || S.clip.id}" saklanınca Lucy bu hareketi hemen kendi havuzunda görür; sohbette ve kendi hayatında, anlamına bakarak kullanabilir. İstersen sonra Sil ile çıkarabilirsin (geri getirilebilir).`,
    buttons: [{ id: 'no', text: 'Vazgeç' }, { id: 'yes', text: 'Sakla', cls: 'pri' }],
  });
  if (pick !== 'yes') return;
  const r = await api.save(exportClip(S.clip), true);
  if (r.ok && r.data && r.data.kept !== false) {
    if (r.data.rev) S.clip.rev = r.data.rev;
    S.saved = jsonOf(S.clip);
    dropLocal(S.clip.id);
    toast(`Saklandı (r${S.clip.rev}): Lucy artık bu hareketi kendi havuzunda görüyor ve seçebilir.`, 'ok', 6000);
    await refreshLibrary(); updateChip();
    return;
  }
  const errs = (r.data && r.data.errors) || [];
  toast(errs.length ? `Saklanamadı: ${errs[0]}` : `Saklanamadı: ${r.error}`, 'bad', 7000);
  if (!errs.length) serverProblem(r, 'Saklama');
}
async function deleteCurrent() {
  if (!S.clip) return;
  const c = S.clip;
  const pick = await choose({
    title: 'Çöpe taşı',
    text: `"${c.title || c.id}" çöpe taşınacak. Silinmez: Çöp bölümünden "Geri getir" ile geri alınabilir. Saklıysa Lucy'nin havuzundan da çıkar.`,
    buttons: [{ id: 'no', text: 'Vazgeç' }, { id: 'yes', text: 'Çöpe taşı', cls: 'warn' }],
  });
  if (pick !== 'yes') return;
  const onServer = S.rows.some((r) => r.id === c.id);
  if (onServer) {
    const r = await api.remove(c.id);
    if (!r.ok) { toast(`Silinemedi: ${r.error}`, 'bad'); return; }
    const t = lsGet(LS_TRASH); t[c.id] = { title: c.title, author: c.author, at: Date.now() }; lsSet(LS_TRASH, t);
  }
  dropLocal(c.id);
  toast(onServer ? 'Çöpe taşındı: silinmedi, Çöp bölümünden geri getirebilirsin.' : 'Yerel taslak silindi.', 'ok');
  closeClip();
  await refreshLibrary();
}
async function restoreMove(id) {
  const r = await api.restore(id);
  if (!r.ok) { toast(`Geri getirilemedi: ${r.error}`, 'bad'); return; }
  const t = lsGet(LS_TRASH); delete t[id]; lsSet(LS_TRASH, t);
  toast('Geri getirildi.', 'ok');
  await refreshLibrary();
  const row = S.rows.find((x) => x.id === id);
  if (row) openRow(row);
}
async function playOnLucy() {
  if (!S.clip || !S.result || !S.result.ok) return;
  const st = await saveDraft(true);
  if (st !== true) { toast('Önce hareket sunucuya kaydedilmeli; kaydedilemedi.', 'bad'); return; }
  const r = await api.play(S.clip.id, S.clip.rev);
  if (r.ok) { toast("Lucy'nin bedeninde oynatılıyor.", 'ok'); S.lucyHint = ''; updateButtons(); return; }
  const why = r.data && (r.data.reason || r.data.error) || r.error;
  S.lucyHint = `Lucy'de oynatılamadı: ${why}`;
  S.playBusyUntil = Date.now() + 6000;
  toast(S.lucyHint, 'bad', 7000);
  updateButtons();
  setTimeout(updateButtons, 6100);
}

// ------------------------------------------------------------------------------------------------ tools
function download(name, text, type = 'application/json') {
  const a = h('a', { href: URL.createObjectURL(new Blob([text], { type })), download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
const actions = {
  mirrorAll() {
    if (!S.clip) return;
    const hasSrc = !!S.clip.source;
    edit('mirror', (c) => { c.tracks.bones = mirrorClip(c).tracks.bones; });
    if (S.sel.bone) selectBone(mirrorBone(S.sel.bone));
    toast(hasSrc ? 'Aynalandı (kaynak pak klibi aynalanmaz).' : 'Tüm hareket aynalandı: sağ ↔ sol.');
  },
  copyPose(key, t, scope) {
    if (!S.clip) return;
    const pose = pakPoseAt(S.pack, key, Math.max(0, t));
    if (!pose) { toast('Pak klibi bulunamadı.', 'bad'); return; }
    let n = 0;
    const at = S.time;
    edit('copypose', (c) => {
      for (const [bone, q] of Object.entries(pose)) {
        const lower = isLowerBody(bone, S.G.limits);
        if ((scope !== 'all' || c.layer === 'upper') && lower) continue;
        const d = qmul(qconj(S.rest[bone] || QID), q);
        if (qangleDeg(d, QID) < 0.8 && !trackOf(c, 'bone', bone)) continue;
        const k = deltaKey(at, d, 'smooth'); delete k.t;
        upsertKey(c, 'bone', bone, at, k);
        n++;
      }
    });
    toast(`${n} kemik için ${at.toFixed(2)} sn'ye anahtar yazıldı (pak: ${pakLabel(S.G, key).name}, ${t.toFixed(2)} sn).`, 'ok');
  },
  previewPak,
  exportJson() {
    if (!S.clip) return;
    download(`${S.clip.id}.json`, JSON.stringify(exportClip(S.clip), null, 2));
  },
  async importJson(file) {
    if (!(await confirmLeave())) return;
    let o;
    try { o = JSON.parse(await file.text()); } catch (e) { toast(`JSON okunamadı: ${e.message}`, 'bad'); return; }
    if (!o || typeof o !== 'object' || Array.isArray(o) || !o.tracks) { toast('Bu dosya bir lucyclip/1 hareketine benzemiyor.', 'bad'); return; }
    o.author = 'import';
    o.rev = 1;
    if (!ID_RE.test(String(o.id || ''))) o.id = suggestId(file.name.replace(/\.[^.]+$/, ''));
    const note = S.rows.some((r) => r.id === o.id) ? ['Aynı kimlikli bir hareket var; bunu kaydedersen yeni sürümü olur.'] : [];
    loadClip(o, { dirty: true, notes: ['JSON içe aktarıldı; doğrulayıcıdan geçiyor (içe aktarılan hareket kırpılmaz, sınır aşımı hata olur).', ...note] });
    inspector.switchTab('checks');
  },
  async importVrma(file) {
    if (!(await confirmLeave())) return;
    if (!viewport.vrm) { toast('Model yüklenemedi; .vrma içe aktarımı için model gerekli.', 'bad'); return; }
    try {
      const { clip, notes } = await importVrma(file, viewport.vrm, S.rest);
      loadClip(clip, { dirty: true, notes: ['.vrma içe aktarıldı; 10 Hz örneklendi, dinlenme duruşuna göre fark olarak yazıldı.', ...notes] });
      inspector.switchTab('checks');
      toast('.vrma içe aktarıldı; doğrulanıyor. İçe aktarılan hareket kırpılmaz: sınır aşımı varsa Kontrol sekmesinde nedeni yazar.');
    } catch (e) {
      toast(e && e.message ? e.message : '.vrma okunamadı.', 'bad', 7000);
    }
  },
  setFromJson(o) {
    if (!S.clip) { loadClip(o, { dirty: true }); return; }
    edit('json', (c) => { const n = normalizeClip(o); for (const k of Object.keys(c)) delete c[k]; Object.assign(c, n); });
  },
  adoptClamp() {
    const r = S.result;
    if (!r || !r.clip) return;
    edit('adopt', (c) => { c.tracks = normalizeClip(r.clip).tracks; });
    toast('Kırpılmış değerler anahtarlara yazıldı.');
  },
};

for (const k of Object.keys(actions)) actions[k] = A(actions[k]);

// ------------------------------------------------------------------------------------------------ the controller the inspector sees
const ed = {
  get clip() { return S.clip; },
  get view() { return S.view; },
  get sel() { return S.sel; },
  get time() { return S.time; },
  get G() { return S.G; },
  get result() { return S.result; },
  get pakKeys() { return S.pakKeys; },
  get importNotes() { return S.importNotes; },
  get statusText() { return S.statusText; },
  edit, selectBone, jumpTo, toast, actions,
};

// ------------------------------------------------------------------------------------------------ boot
function bindUi() {
  $('#search').addEventListener('input', (e) => { S.q = e.target.value; renderLibrary(); });
  $('#bNew').addEventListener('click', A(newMove));
  $('#bImportJson').addEventListener('click', () => { inspector.switchTab('tools'); $('#fileJson').click(); });
  $('#bImportVrma').addEventListener('click', () => { inspector.switchTab('tools'); $('#fileVrma').click(); });
  $('#bUndo').addEventListener('click', undo);
  $('#bRedo').addEventListener('click', redo);
  $('#bDup').addEventListener('click', A(duplicate));
  $('#bDraft').addEventListener('click', A(() => saveDraft()));
  $('#bKeep').addEventListener('click', A(keepMove));
  $('#bDel').addEventListener('click', A(deleteCurrent));
  $('#bPlay').addEventListener('click', A(playOnLucy));
  $('#bPlayPause').addEventListener('click', togglePlay);
  $('#bStart').addEventListener('click', () => seek(0));
  $('#bLoop').addEventListener('click', (e) => { const on = !e.currentTarget.classList.contains('on'); e.currentTarget.classList.toggle('on', on); viewport.setLoop(on); });
  $('#speed').addEventListener('change', (e) => viewport.setSpeed(e.target.value));
  document.querySelectorAll('#viewTools [data-view]').forEach((b) => b.addEventListener('click', () => viewport.setView(b.dataset.view)));
  $('#bGrid').addEventListener('click', (e) => { const on = !e.currentTarget.classList.contains('on'); e.currentTarget.classList.toggle('on', on); viewport.setGrid(on); });
  $('#bGhost').addEventListener('click', (e) => { S.ghost = !S.ghost; e.currentTarget.classList.toggle('on', S.ghost); updateGhost(); });
  window.addEventListener('beforeunload', (e) => { if (isDirty()) { e.preventDefault(); e.returnValue = ''; } });
  document.addEventListener('keydown', onKey);
}
function togglePlay() {
  if (!viewport.hasClip) return;
  if (viewport.playing) viewport.pause(); else viewport.play();
}
function onKey(e) {
  const t = e.target;
  const typing = t && (t.tagName === 'TEXTAREA' || (t.tagName === 'INPUT' && ['text', 'search'].includes(t.type)) || t.isContentEditable);
  const mod = e.ctrlKey || e.metaKey;
  if (!$('#modal').hidden) return;
  if (mod && e.key.toLowerCase() === 'z' && !typing) { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
  if (mod && e.key.toLowerCase() === 'y' && !typing) { e.preventDefault(); redo(); return; }
  if (mod && e.key.toLowerCase() === 's') { e.preventDefault(); if (S.clip) A(saveDraft)(); return; }
  if (typing || (t && t.tagName === 'SELECT')) return;
  if (e.key === ' ' && !(t && t.tagName === 'BUTTON')) { e.preventDefault(); togglePlay(); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); seek(S.time - (e.shiftKey ? 0.1 : STEP)); }
  else if (e.key === 'ArrowRight') { e.preventDefault(); seek(S.time + (e.shiftKey ? 0.1 : STEP)); }
  else if (e.key === 'Delete' && S.clip && S.view === 'clip' && S.sel.bone) {
    const i = keyIndexAt(trackOf(S.clip, 'bone', S.sel.bone) || [], S.time);
    if (i >= 0) { e.preventDefault(); edit('delkey', (c) => { trackOf(c, 'bone', S.sel.bone).splice(i, 1); if (!trackOf(c, 'bone', S.sel.bone).length) delete c.tracks.bones[S.sel.bone]; }); }
  }
}

async function boot() {
  const cv = $('#cv');
  viewport = createViewport($('#view'), cv, {
    onTime, onPick: (b) => { if (b) selectBone(b); },
    onPlayState: (p) => { $('#bPlayPause').textContent = p ? '⏸ Duraklat' : '▶ Oynat'; },
  });
  timeline = createTimeline($('#dope'), {
    clip: () => (S.view === 'clip' ? S.clip : null),
    duration, time: () => S.time,
    emptyText: () => (S.view === 'pak' ? 'Pak klibi salt okunurdur. Soldan kendi hareketini aç ya da yeni bir tane başlat.' : 'Soldan bir hareket seç ya da "+ Yeni hareket" ile başla.'),
    selected: () => (S.sel.bone ? { kind: 'bone', name: S.sel.bone } : S.sel.expr ? { kind: 'expr', name: S.sel.expr } : null),
    onScrub: (t) => { viewport.pause(); seek(t); },
    onSelectTrack: (kind, name) => { if (kind === 'bone') selectBone(name); else selectExpr(kind === 'expr' ? name : 'happy'); },
    onSelectKey: (kind, name, i) => {
      const keys = trackOf(S.clip, kind, name);
      if (kind === 'bone') selectBone(name); else if (kind === 'expr') selectExpr(name);
      viewport.pause();
      if (keys && keys[i]) seek(keys[i].t);
    },
    onMoveKey: (kind, name, i, t) => { edit('movekey', (c) => { moveKey(c, kind, name, i, t, c.duration_s); }, { coalesce: true, noTimeline: true }); return i; },
    onMoveEnd: () => { timeline.render(); },
    keyTime: (kind, name, i) => { const k = trackOf(S.clip, kind, name); return k && k[i] ? k[i].t : 0; },
  });
  inspector = createInspector($('#insp'), ed);
  bindUi();
  refreshAll();
  setViewMsg('Model yükleniyor…');
  const [pack] = await Promise.all([loadAnimationPack(), viewport.ready]);
  S.pack = pack;
  S.pakKeys = pack ? pack.keys.slice().sort() : [];
  const modelOk = await viewport.ready;
  setViewMsg(modelOk ? 'Soldan bir hareket seç ya da "+ Yeni hareket" ile başla.' : 'Model yüklenemedi: önizleme yok (düzenleme yine de çalışır).');
  if (!pack) toast('Animasyon paketi yüklenemedi; pak klipleri gösterilemez.', 'bad');
  renderLibrary();
  loadGuide().then(({ ok, G, status }) => {
    S.G = G; S.guideOk = ok;
    S.rest = restPose(G, pack);
    viewport.setRest(S.rest);
    if (!ok) {
      S.statusText = `Kılavuz verisi alınamadı (${status || 'ağ'}): eksen açıklamaları, kaydırıcı sınırları ve pak anlamları gösterilemiyor; dinlenme duruşu paketten okundu. Doğrulayıcı yine de her şeyi denetler.`;
      toast('Eksen kılavuzu yok; kaydırıcılar geniş aralıkta, doğrulayıcı sınırları yine de uygular.', '', 6000);
    }
    inspector.refillPak(); inspector.sync(); renderLibrary();
  }).catch(report);
  await refreshLibrary();
  window.__anim = { S, ed, viewport, actions, edit, seek, selectBone, loadClip, runValidate, hist, saveDraft, keepMove, openRow, trackLabel, snapT };
  window.__animReady = true;
}

boot().catch((e) => { console.error('[anim] başlatma hatası: ' + (e && e.stack ? e.stack : e)); setBanner('Sayfa başlatılamadı: ' + (e && e.message ? e.message : e), 'err'); });
