/**
 * Right-hand inspector of the animation editor: bone / clip / expression / tools / validator panes and the raw JSON.
 * It never owns the clip: every change goes through `ed.edit(tag, mutator, opts)` (history + validate + redraw), and
 * `sync()` only updates VALUES of the existing controls (so a slider being dragged is never rebuilt under the pointer).
 */
import {
  BONE_GROUPS, EXPR_KEYS, EXPR_TR, EASES, EASE_TR, EMOTIONS, EMOTION_TR, boneTr, isLowerBody, isCenterBone,
  trackOf, keyIndexAt, keyEuler, quatToEuler, evalRot, evalScalar, upsertKey, deleteKeyAt, deleteTrack, setEase,
  mirrorKeyToOpposite, mirrorBone, round, parseMessage, exportClip, MIN_DUR, MAX_DUR,
} from './clipModel.js';
import { sliderRange, absRangeText, axisHints, pakLabel, AXES } from './guideData.js';
import { h } from './ui.js';

const TABS = [['bone', 'Kemik'], ['clip', 'Hareket'], ['expr', 'İfade'], ['tools', 'Araçlar'], ['checks', 'Kontrol']];

export function createInspector(root, ed) {
  const tabsEl = root.querySelector('#tabs');
  const panes = {};
  const refs = {};
  let tab = 'bone';
  let clipboard = null;

  // ------------------------------------------------------------------------------------------- shell
  tabsEl.innerHTML = '';
  for (const [id, label] of TABS) {
    tabsEl.append(h('button', { 'data-tab': id, class: id === tab ? 'on' : '', onclick: () => switchTab(id) }, label, id === 'checks' ? h('span', { class: 'cnt', id: 'checksCnt', hidden: true }) : null));
    panes[id] = h('div', { class: 'pane' + (id === tab ? ' on' : ''), 'data-pane': id });
  }
  const panesEl = root.querySelector('#panes');
  panesEl.innerHTML = '';
  Object.values(panes).forEach((p) => panesEl.append(p));

  function switchTab(id) {
    tab = id;
    tabsEl.querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.tab === id));
    Object.entries(panes).forEach(([k, p]) => p.classList.toggle('on', k === id));
    sync();
  }

  const hasClip = () => !!ed.clip && ed.view === 'clip';
  const curTrackKeys = () => (ed.sel.bone && ed.clip ? trackOf(ed.clip, 'bone', ed.sel.bone) || [] : []);

  // ------------------------------------------------------------------------------------------- bone pane
  function buildBone() {
    const p = panes.bone;
    p.innerHTML = '';
    refs.boneHead = h('div', { class: 'box' });
    p.append(refs.boneHead);
    refs.groups = h('div');
    p.append(refs.groups);
    refs.axBox = h('div', { class: 'box' });
    refs.axes = AXES.map((ax) => {
      const range = h('input', { type: 'range', step: '1', 'data-ax': ax, 'aria-label': ax + ' ekseni' });
      const num = h('input', { type: 'number', step: '0.5', 'data-ax': ax, 'aria-label': ax + ' derece' });
      const hint = h('div', { class: 'hl hint' });
      const handler = (src) => () => {
        const v = parseFloat(src.value);
        if (!Number.isFinite(v)) return;
        writeAxis(ax, v);
      };
      range.addEventListener('input', handler(range));
      num.addEventListener('change', handler(num));
      return { ax, range, num, hint, label: h('div', { class: 'al', text: ax }) };
    });
    const grid = h('div', { class: 'ax' }, refs.axes.flatMap((a) => [a.label, a.range, a.num, a.hint]));
    refs.keyInfo = h('div', { class: 'hint' });
    refs.ease = h('select', { 'aria-label': 'Anahtar geçiş türü', onchange: () => {
      const i = keyIndexAt(curTrackKeys(), ed.time);
      if (i >= 0) ed.edit('ease', (c) => setEase(c, 'bone', ed.sel.bone, i, refs.ease.value));
    } }, EASES.map((e) => h('option', { value: e, text: EASE_TR[e] })));
    const btn = (id, text, fn, title) => { refs[id] = h('button', { class: 'sm', text, title, onclick: fn }); return refs[id]; };
    refs.keyBtns = h('div', { class: 'keyrow' },
      btn('addKey', 'Anahtar ekle', addKeyHere, 'Bu zamana, şu anki pozdan bir anahtar yaz'),
      btn('delKey', 'Anahtarı sil', delKeyHere, 'Bu zamandaki anahtarı sil (Delete)'),
      btn('copyKey', 'Kopyala', copyKey),
      btn('pasteKey', 'Yapıştır', pasteKey, 'Kopyalanan anahtarı bu kemiğe, bu zamana yaz'),
      btn('mirKey', 'Karşı kemiğe aynala', mirrorKey, 'Bu anahtarı sağ↔sol karşıt kemiğe aynalayarak yaz (ortadaki kemikte yerinde aynalar)'),
      btn('delTrack', 'İzi sil', delTrack, 'Bu kemiğin tüm anahtarlarını sil'));
    refs.boneMsgs = h('div');
    refs.axBox.append(h('div', { class: 'keyrow' }, h('span', { class: 'lab', text: 'Geçiş:' }), refs.ease, refs.keyInfo), grid, refs.keyBtns, refs.boneMsgs);
    p.append(refs.axBox);
    // grouped bone list
    refs.boneBtns = {};
    for (const g of BONE_GROUPS) {
      const list = h('div', { class: 'bl' });
      for (const b of g.bones) {
        const bt = h('button', { 'data-bone': b, text: boneTr(b), onclick: () => ed.selectBone(b, true) });
        refs.boneBtns[b] = bt;
        list.append(bt);
      }
      refs.groups.append(h('details', { class: 'bgrp', 'data-g': g.id, open: g.id === 'rarm' || g.id === 'head' }, h('summary', { text: g.tr }), list));
    }
  }

  function readAxes() { return refs.axes.map((a) => parseFloat(a.num.value) || 0); }

  function writeAxis(ax, v) {
    if (!hasClip() || !ed.sel.bone) return;
    const cur = readAxes();
    cur[AXES.indexOf(ax)] = v;
    const bone = ed.sel.bone, t = ed.time;
    ed.edit(`axis:${bone}:${t.toFixed(2)}`, (c) => { upsertKey(c, 'bone', bone, t, { euler_deg: cur.map((x) => round(x, 2)) }); }, { coalesce: true });
  }
  function addKeyHere() {
    if (!hasClip() || !ed.sel.bone) return;
    const bone = ed.sel.bone, e = readAxes(), t = ed.time;
    ed.edit('addkey', (c) => { upsertKey(c, 'bone', bone, t, { euler_deg: e.map((x) => round(x, 2)) }); });
  }
  function delKeyHere() {
    const keys = curTrackKeys(), i = keyIndexAt(keys, ed.time);
    if (i < 0) return;
    ed.edit('delkey', (c) => { deleteKeyAt(c, 'bone', ed.sel.bone, i); });
  }
  function copyKey() {
    const keys = curTrackKeys(), i = keyIndexAt(keys, ed.time);
    if (i < 0) { ed.toast('Önce bu zamanda bir anahtar olmalı.', 'bad'); return; }
    const { t, ...body } = keys[i];
    clipboard = body;
    ed.toast('Anahtar kopyalandı.');
    sync();
  }
  function pasteKey() {
    if (!clipboard || !hasClip() || !ed.sel.bone) return;
    const bone = ed.sel.bone, t = ed.time, body = JSON.parse(JSON.stringify(clipboard));
    ed.edit('paste', (c) => { upsertKey(c, 'bone', bone, t, body); });
  }
  function mirrorKey() {
    const keys = curTrackKeys(), i = keyIndexAt(keys, ed.time);
    if (i < 0) { ed.toast('Önce bu zamanda bir anahtar olmalı.', 'bad'); return; }
    const bone = ed.sel.bone;
    let target = bone;
    ed.edit('mirrorkey', (c) => { const r = mirrorKeyToOpposite(c, bone, i); if (r) target = r.bone; });
    ed.toast(isCenterBone(bone) ? 'Anahtar yerinde aynalandı (sağa ↔ sola).' : `Anahtar ${boneTr(target)} kemiğine aynalandı.`);
  }
  function delTrack() {
    if (!hasClip() || !ed.sel.bone) return;
    const bone = ed.sel.bone;
    ed.edit('deltrack', (c) => { deleteTrack(c, 'bone', bone); });
  }

  function syncBone() {
    const bone = ed.sel.bone;
    const on = hasClip();
    refs.boneHead.innerHTML = '';
    if (!bone) {
      refs.boneHead.append(h('div', { text: 'Kemik seçilmedi.' }), h('div', { class: 'hint', text: 'Önizlemede bedene tıkla ya da aşağıdaki listeden bir kemik seç. Lucy\'nin sağı ekranda solda görünür.' }));
    } else {
      refs.boneHead.append(h('div', null, 'Seçili kemik: ', h('b', { text: boneTr(bone) }), h('small', { text: '  ' + bone })));
      if (ed.clip && ed.clip.layer === 'upper' && isLowerBody(bone, ed.G.limits)) {
        refs.boneHead.append(h('div', { class: 'note hint', text: 'Alt beden kemiği: "upper" klipte kullanılamaz; Hareket sekmesinde katmanı "tüm beden" yap.' }));
      }
    }
    refs.axBox.style.display = bone ? '' : 'none';
    for (const [b, bt] of Object.entries(refs.boneBtns)) {
      bt.classList.toggle('on', b === bone);
      bt.classList.toggle('has', !!(ed.clip && trackOf(ed.clip, 'bone', b)));
      bt.disabled = false;
    }
    if (!bone) return;
    const keys = curTrackKeys();
    const i = keyIndexAt(keys, ed.time);
    const e = i >= 0 ? keyEuler(keys[i]) : quatToEuler(evalRot(keys, ed.time));
    refs.axes.forEach((a, n) => {
      const [lo, hi] = sliderRange(ed.G, bone, a.ax);
      const v = round(e[n], 1);
      a.range.min = String(Math.min(lo, Math.floor(v))); a.range.max = String(Math.max(hi, Math.ceil(v)));
      a.range.disabled = a.num.disabled = !on;
      if (document.activeElement !== a.num) a.num.value = String(v);
      a.range.value = String(v);
      const [plus, minus] = axisHints(ed.G, bone, a.ax);
      const abs = absRangeText(ed.G, bone, a.ax);
      a.hint.innerHTML = '';
      const parts = [
        h('span', { class: v > 0.5 ? 'act' : '', text: plus ? `+${a.ax}: ${plus}` : '' }),
        h('span', { class: v < -0.5 ? 'act' : '', text: minus ? `−${a.ax}: ${minus}` : '' }),
        !plus && !minus ? h('span', { text: 'Bu eksenin anlamı kılavuzda yok; önizlemede dene.' }) : null,
        abs ? h('span', { text: `(mutlak aralık ${abs})` }) : null];
      parts.filter(Boolean).forEach((el) => a.hint.append(el));
    });
    refs.keyInfo.textContent = i >= 0 ? `Anahtar: ${keys[i].t} sn` : (keys.length ? 'Bu zamanda anahtar yok; kaydırıcıyı oynatırsan yazılır.' : 'Bu kemikte henüz anahtar yok.');
    refs.ease.disabled = !on || i < 0;
    if (i >= 0) refs.ease.value = keys[i].ease || 'smooth';
    refs.addKey.disabled = !on; refs.delKey.disabled = !on || i < 0; refs.copyKey.disabled = !on || i < 0;
    refs.pasteKey.disabled = !on || !clipboard; refs.mirKey.disabled = !on || i < 0; refs.delTrack.disabled = !on || !keys.length;
    refs.mirKey.title = `Bu anahtarı ${isCenterBone(bone) ? 'yerinde' : boneTr(mirrorBone(bone)) + ' kemiğine'} aynalayarak yaz`;
    // the validator's remarks about this bone
    refs.boneMsgs.innerHTML = '';
    const msgs = [...(ed.result?.errors || []).map((m) => [m, 'e']), ...(ed.result?.clipped || []).map((m) => [m, 'n'])]
      .filter(([m]) => parseMessage(m).bone === bone);
    msgs.forEach(([m, k]) => refs.boneMsgs.append(msgEl(m, k)));
  }

  // ------------------------------------------------------------------------------------------- clip (meta) pane
  function buildClip() {
    const p = panes.clip;
    p.innerHTML = '';
    const text = (id, label, get, set, opts = {}) => {
      const el = h(opts.area ? 'textarea' : 'input', { type: opts.area ? undefined : 'text', rows: opts.area ? 3 : undefined, maxlength: opts.max, 'data-f': id });
      el.addEventListener('input', () => { if (hasClip()) ed.edit('meta:' + id, (c) => set(c, el.value), { coalesce: true, noInspector: true }); });
      refs['f_' + id] = { el, get };
      return h('div', { class: 'fld' }, h('label', { text: label }), el);
    };
    p.append(
      h('div', { class: 'row2' }, h('div', { class: 'fld' }, h('label', { text: 'Kimlik (değişmez)' }), (refs.f_id = { el: h('input', { type: 'text', readonly: true }), get: (c) => c.id }).el),
        h('div', { class: 'fld fix', style: { flex: '0 0 90px' } }, h('label', { text: 'Yazar' }), (refs.f_author = { el: h('input', { type: 'text', readonly: true }), get: (c) => c.author }).el)),
      text('title', 'Ad (kısa Türkçe)', (c) => c.title, (c, v) => { c.title = v; }, { max: 60 }),
      text('does', 'Ne yapar? (Lucy bunu okuyup seçer)', (c) => c.meaning.does, (c, v) => { c.meaning.does = v; }, { area: true, max: 400 }),
      text('short', 'Kısa söyleniş', (c) => c.meaning.short, (c, v) => { c.meaning.short = v; }, { max: 60 }),
      text('you_did', '"Yaptın" cümlesi (geçmiş zaman)', (c) => c.meaning.you_did, (c, v) => { c.meaning.you_did = v; }, { max: 200 }),
      text('feelings', 'Duygular (virgülle)', (c) => (c.meaning.feelings || []).join(', '),
        (c, v) => { c.meaning.feelings = v.split(',').map((s) => s.trim()).filter(Boolean).slice(0, 8); }),
    );
    refs.f_kind = { el: h('select', { onchange: () => hasClip() && ed.edit('meta:kind', (c) => { c.meaning.kind = refs.f_kind.el.value; }) },
      h('option', { value: 'jest', text: 'jest (küçük, günlük)' }), h('option', { value: 'abartili', text: 'abartılı (büyük, gösterişli)' })), get: (c) => c.meaning.kind };
    refs.f_layer = { el: h('select', { onchange: () => hasClip() && ed.edit('meta:layer', (c) => { c.layer = refs.f_layer.el.value; }) },
      h('option', { value: 'upper', text: 'üst beden (yürürken de oynar)' }), h('option', { value: 'full', text: 'tüm beden (olduğu yerde)' })), get: (c) => c.layer };
    refs.f_dur = { el: h('input', { type: 'number', min: MIN_DUR, max: MAX_DUR, step: '0.05' }), get: (c) => c.duration_s };
    refs.f_dur.el.addEventListener('change', () => { const v = parseFloat(refs.f_dur.el.value); if (hasClip() && Number.isFinite(v)) ed.edit('meta:dur', (c) => { c.duration_s = round(v, 3); }); });
    refs.f_quiet = { el: h('input', { type: 'checkbox', onchange: () => hasClip() && ed.edit('meta:quiet', (c) => { c.meaning.quiet_desk = refs.f_quiet.el.checked; }) }), get: (c) => c.meaning.quiet_desk };
    p.append(
      h('div', { class: 'row2' }, h('div', { class: 'fld' }, h('label', { text: 'Tür' }), refs.f_kind.el), h('div', { class: 'fld' }, h('label', { text: 'Katman' }), refs.f_layer.el)),
      h('div', { class: 'row2' }, h('div', { class: 'fld' }, h('label', { text: `Süre (sn, ${MIN_DUR}–${MAX_DUR})` }), refs.f_dur.el),
        h('label', { class: 'fld', style: { flexDirection: 'row', alignItems: 'center', gap: '6px', paddingTop: '18px' } }, refs.f_quiet.el, h('span', { text: 'sessiz masada olur' }))),
      h('div', { class: 'lab', text: 'Hangi duyguya yakışır? (0–1; Lucy ruh haline göre seçerken kullanır)' }));
    refs.fit = {};
    for (const emo of EMOTIONS) {
      const r = h('input', { type: 'range', min: 0, max: 1, step: 0.05 });
      const n = h('small', { text: '0' });
      r.addEventListener('input', () => {
        if (!hasClip()) return;
        const v = round(parseFloat(r.value), 2);
        ed.edit('meta:fit:' + emo, (c) => { if (v <= 0) delete c.meaning.fit[emo]; else c.meaning.fit[emo] = v; }, { coalesce: true, noInspector: true });
        n.textContent = String(v);
      });
      refs.fit[emo] = { r, n };
      p.append(h('div', { class: 'row2' }, h('span', { class: 'fix', style: { width: '110px', fontSize: '12.5px' }, text: EMOTION_TR[emo] }), r, h('span', { class: 'fix', style: { width: '30px' } }, n)));
    }
  }
  function syncClip() {
    const c = ed.clip;
    const on = hasClip();
    for (const [k, f] of Object.entries(refs)) {
      if (!k.startsWith('f_') || !f.el) continue;
      f.el.disabled = !on && !f.el.readOnly;
      if (!c) { if (f.el.type !== 'checkbox') f.el.value = ''; continue; }
      if (document.activeElement === f.el) continue;
      const v = f.get(c);
      if (f.el.type === 'checkbox') f.el.checked = !!v; else f.el.value = v === undefined || v === null ? '' : String(v);
    }
    for (const emo of EMOTIONS) {
      const f = refs.fit[emo];
      const v = c ? (c.meaning.fit[emo] || 0) : 0;
      f.r.disabled = !on;
      if (document.activeElement !== f.r) f.r.value = String(v);
      f.n.textContent = String(v);
    }
  }

  // ------------------------------------------------------------------------------------------- expression pane
  function buildExpr() {
    const p = panes.expr;
    p.innerHTML = '';
    p.append(h('div', { class: 'hint', text: 'Yüz ifadesi, hareketin süresince açılıp kapanır. Kaydırıcıyı oynatınca o zamana bir anahtar yazılır. Ağız (konuşma) buradan yönetilmez.' }));
    refs.expr = {};
    for (const k of EXPR_KEYS) {
      const r = h('input', { type: 'range', min: 0, max: 1, step: 0.01 });
      const n = h('small', { text: '0' });
      const ease = h('select', { 'aria-label': EXPR_TR[k] + ' geçişi' }, EASES.map((e) => h('option', { value: e, text: EASE_TR[e] })));
      const del = h('button', { class: 'sm', text: '×', title: 'Bu zamandaki anahtarı sil', onclick: () => {
        const i = keyIndexAt(trackOf(ed.clip, 'expr', k) || [], ed.time);
        if (i >= 0) ed.edit('delexpr', (c) => { deleteKeyAt(c, 'expr', k, i); });
      } });
      r.addEventListener('input', () => {
        if (!hasClip()) return;
        const v = round(parseFloat(r.value), 2), t = ed.time;
        ed.edit(`expr:${k}:${t.toFixed(2)}`, (c) => { upsertKey(c, 'expr', k, t, { w: v }); }, { coalesce: true });
      });
      ease.addEventListener('change', () => {
        const i = keyIndexAt(trackOf(ed.clip, 'expr', k) || [], ed.time);
        if (i >= 0) ed.edit('exprease', (c) => setEase(c, 'expr', k, i, ease.value));
      });
      refs.expr[k] = { r, n, ease, del };
      p.append(h('div', { class: 'box' }, h('div', { class: 'row2' }, h('b', { class: 'fix', style: { width: '90px' }, text: EXPR_TR[k] }), r, h('span', { class: 'fix', style: { width: '34px' } }, n)),
        h('div', { class: 'keyrow' }, h('span', { class: 'lab', text: 'Geçiş:' }), ease, del)));
    }
    refs.hipsBox = h('div', { class: 'box' });
    refs.hips = h('input', { type: 'range', min: -0.6, max: 0.4, step: 0.01 });
    refs.hipsN = h('small', { text: '0' });
    refs.hips.addEventListener('input', () => {
      if (!hasClip()) return;
      const v = round(parseFloat(refs.hips.value), 2), t = ed.time;
      ed.edit('hips:' + t.toFixed(2), (c) => { upsertKey(c, 'hips', 'hips_y', t, { m: v }); }, { coalesce: true });
    });
    refs.hipsDel = h('button', { class: 'sm', text: '×', title: 'Bu zamandaki anahtarı sil', onclick: () => {
      const i = keyIndexAt(trackOf(ed.clip, 'hips', 'hips_y') || [], ed.time);
      if (i >= 0) ed.edit('delhips', (c) => { deleteKeyAt(c, 'hips', 'hips_y', i); });
    } });
    refs.hipsBox.append(h('div', { class: 'row2' }, h('b', { class: 'fix', style: { width: '90px' }, text: 'kalça (m)' }), refs.hips, h('span', { class: 'fix', style: { width: '40px' } }, refs.hipsN)),
      h('div', { class: 'keyrow' }, h('span', { class: 'hint', text: 'Çömelme / zıplama için: kalçanın dinlenme yüksekliğinden farkı. Yalnız "tüm beden" katmanında.' }), refs.hipsDel));
    p.append(refs.hipsBox);
  }
  function syncExpr() {
    const c = ed.clip, on = hasClip();
    for (const k of EXPR_KEYS) {
      const f = refs.expr[k];
      const keys = (c && trackOf(c, 'expr', k)) || [];
      const i = keyIndexAt(keys, ed.time);
      const v = round(c ? evalScalar(keys, ed.time, 'w') : 0, 2);
      f.r.disabled = !on; f.r.value = String(v); f.n.textContent = String(v);
      f.ease.disabled = !on || i < 0; if (i >= 0) f.ease.value = keys[i].ease || 'smooth';
      f.del.disabled = !on || i < 0;
    }
    refs.hipsBox.style.display = c && c.layer === 'full' ? '' : 'none';
    if (c) {
      const keys = trackOf(c, 'hips', 'hips_y') || [];
      const v = round(evalScalar(keys, ed.time, 'm'), 2);
      refs.hips.value = String(v); refs.hipsN.textContent = String(v);
      refs.hips.disabled = !on;
      refs.hipsDel.disabled = !on || keyIndexAt(keys, ed.time) < 0;
    }
  }

  // ------------------------------------------------------------------------------------------- tools pane
  function buildTools() {
    const p = panes.tools;
    p.innerHTML = '';
    refs.mirrorAll = h('button', { text: 'Tüm hareketi aynala (sağ ↔ sol)', onclick: () => ed.actions.mirrorAll() });
    refs.pakSel = h('select', { 'aria-label': 'Pak klibi', style: { width: '100%' } });
    refs.pakT = h('input', { type: 'number', min: 0, step: '0.1', value: '0', 'aria-label': 'Pak klibi zamanı (sn)' });
    refs.pakInfo = h('div', { class: 'hint' });
    refs.pakScope = h('select', { 'aria-label': 'Hangi kemikler' },
      h('option', { value: 'upper', text: 'üst beden (baş, gövde, kollar, eller)' }), h('option', { value: 'all', text: 'tüm kemikler (bacaklar dahil)' }));
    refs.pakGo = h('button', { text: 'Pozu bu zamana anahtar olarak yaz', onclick: () => ed.actions.copyPose(refs.pakSel.value, parseFloat(refs.pakT.value) || 0, refs.pakScope.value) });
    refs.pakSel.addEventListener('change', () => { refs.pakInfo.textContent = pakInfoText(refs.pakSel.value); ed.actions.previewPak(refs.pakSel.value); });
    refs.pakFilter = h('input', { type: 'text', placeholder: 'pak klibi ara…', 'aria-label': 'Pak klibi ara' });
    refs.pakFilter.addEventListener('input', fillPak);
    refs.jsonFile = h('input', { type: 'file', accept: '.json,application/json', hidden: true, id: 'fileJson' });
    refs.vrmaFile = h('input', { type: 'file', accept: '.vrma,.glb', hidden: true, id: 'fileVrma' });
    refs.jsonFile.addEventListener('change', async () => { const f = refs.jsonFile.files[0]; refs.jsonFile.value = ''; if (f) ed.actions.importJson(f); });
    refs.vrmaFile.addEventListener('change', async () => { const f = refs.vrmaFile.files[0]; refs.vrmaFile.value = ''; if (f) ed.actions.importVrma(f); });
    p.append(
      h('div', { class: 'box' }, h('b', { text: 'Aynala' }), h('div', { class: 'hint', text: 'Sağ ve sol kemik adlarını değiştirir, y ve z açılarının işaretini çevirir (x aynı kalır). Sonuç doğrulanır; önizlemede kontrol et.' }), refs.mirrorAll),
      h('div', { class: 'box' }, h('b', { text: 'Pozu bir pak klibinden kopyala' }),
        h('div', { class: 'hint', text: 'Seçilen pak klibinin o andaki pozunu, dinlenme duruşuna göre fark olarak, şu anki zamana anahtar yazar. Önce kaydırıcıyla zamanı seç. Pozu başlangıçtan en az yarım saniye sonraya koy: çok hızlı geçişi doğrulayıcı reddeder ("yavaşlat").' }),
        refs.pakFilter, refs.pakSel, refs.pakInfo,
        h('div', { class: 'row2' }, h('div', { class: 'fld' }, h('label', { text: 'Pak klibinde zaman (sn)' }), refs.pakT), h('div', { class: 'fld' }, h('label', { text: 'Kapsam' }), refs.pakScope)),
        refs.pakGo),
      h('div', { class: 'box' }, h('b', { text: 'İçe / dışa aktar' }),
        h('div', { class: 'keyrow' },
          h('button', { text: 'JSON dışa aktar', onclick: () => ed.actions.exportJson() }),
          h('button', { text: 'JSON içe aktar…', onclick: () => refs.jsonFile.click() }),
          h('button', { text: '.vrma içe aktar…', onclick: () => refs.vrmaFile.click() })),
        h('div', { class: 'hint', text: 'İçe aktarılan her dosya, diğer her şey gibi doğrulayıcıdan geçer. .vrma içe aktarımında sınır aşımı kırpılmaz, hareket reddedilir (neden Kontrol sekmesinde).' }),
        refs.jsonFile, refs.vrmaFile),
    );
  }
  function pakInfoText(key) {
    const l = pakLabel(ed.G, key);
    return [l.short, l.does && l.does.slice(0, 160), l.duration ? `${l.duration} sn` : ''].filter(Boolean).join(' · ');
  }
  function fillPak() {
    const q = refs.pakFilter.value.trim().toLowerCase();
    const keep = refs.pakSel.value;
    refs.pakSel.innerHTML = '';
    for (const k of ed.pakKeys) {
      const l = pakLabel(ed.G, k);
      if (q && !(`${l.name} ${l.short} ${k}`.toLowerCase().includes(q))) continue;
      refs.pakSel.append(h('option', { value: k, text: l.short ? `${l.name} — ${l.short}` : l.name }));
    }
    if (keep && [...refs.pakSel.options].some((o) => o.value === keep)) refs.pakSel.value = keep;
    refs.pakInfo.textContent = refs.pakSel.value ? pakInfoText(refs.pakSel.value) : '';
  }
  function syncTools() {
    refs.mirrorAll.disabled = !hasClip();
    refs.pakGo.disabled = !hasClip() || !refs.pakSel.value;
    if (!refs.pakSel.options.length && ed.pakKeys.length) fillPak();
  }

  // ------------------------------------------------------------------------------------------- checks pane
  function msgEl(m, kind) {
    const info = parseMessage(m);
    const jumpable = info.bone || info.expr || info.t !== null;
    const el = h('div', { class: 'msg ' + kind, title: jumpable ? 'Tıkla: ilgili kemiğe / zamana git' : '' }, m,
      jumpable ? h('div', { class: 'jump', text: `↪ ${info.bone ? boneTr(info.bone) : info.expr ? EXPR_TR[info.expr] : ''}${info.t !== null ? ' · ' + info.t + ' sn' : ''}` }) : null);
    if (jumpable) el.addEventListener('click', () => ed.jumpTo(info));
    return el;
  }
  function buildChecks() {
    refs.checks = h('div');
    panes.checks.innerHTML = '';
    panes.checks.append(refs.checks);
  }
  function syncChecks() {
    const r = ed.result, box = refs.checks;
    box.innerHTML = '';
    const errs = r?.errors || [], notes = r?.clipped || [];
    const cnt = root.querySelector('#checksCnt');
    cnt.hidden = !errs.length && !notes.length;
    cnt.textContent = String(errs.length || notes.length);
    cnt.classList.toggle('n', !errs.length);
    if (ed.statusText) box.append(h('div', { class: 'hint', text: ed.statusText }));
    if (!r) { box.append(h('div', { class: 'hint', text: 'Henüz doğrulama sonucu yok.' })); return; }
    if (r.ok && !notes.length) box.append(h('div', { class: 'msg', text: 'Hareket geçerli: sınırların içinde, hızlar uygun. Saklayabilirsin.' }));
    if (errs.length) {
      box.append(h('div', { class: 'lab err', text: `${errs.length} hata: hata varken hareket saklanamaz (taslak olarak bu tarayıcıda tutulabilir).` }));
      errs.forEach((m) => box.append(msgEl(m, 'e')));
    }
    if (notes.length) {
      box.append(h('div', { class: 'lab note', text: `${notes.length} düzeltme notu: doğrulayıcı bazı anahtarları doğal sınırlara çekti; önizleme düzeltilmiş hâli oynatır.` }));
      notes.forEach((m) => box.append(msgEl(m, 'n')));
      if (r.clip && ed.actions.adoptClamp) box.append(h('button', { class: 'sm', text: 'Kırpılmış değerleri anahtarlara yaz', onclick: () => ed.actions.adoptClamp() }));
    }
    if (ed.importNotes && ed.importNotes.length) { box.append(h('div', { class: 'lab', text: 'İçe aktarma notları' })); ed.importNotes.forEach((m) => box.append(h('div', { class: 'msg', text: m }))); }
  }

  // ------------------------------------------------------------------------------------------- raw JSON
  const jsonDet = root.querySelector('#jsonDet');
  const jsonTa = root.querySelector('#jsonTa');
  const jsonErr = root.querySelector('#jsonErr');
  let jsonTimer = 0;
  jsonTa.addEventListener('input', () => {
    clearTimeout(jsonTimer);
    jsonTimer = setTimeout(() => {
      let o;
      try { o = JSON.parse(jsonTa.value); } catch (e) { jsonErr.textContent = 'JSON okunamadı: ' + e.message; return; }
      if (!o || typeof o !== 'object' || Array.isArray(o)) { jsonErr.textContent = 'JSON bir nesne olmalı.'; return; }
      jsonErr.textContent = '';
      ed.actions.setFromJson(o);
    }, 500);
  });
  function syncJson() {
    if (!jsonDet.open || document.activeElement === jsonTa) return;
    jsonTa.value = ed.clip ? JSON.stringify(exportClip(ed.clip), null, 1) : '';
    jsonTa.disabled = !hasClip();
  }
  jsonDet.addEventListener('toggle', syncJson);

  // ------------------------------------------------------------------------------------------- public
  buildBone(); buildClip(); buildExpr(); buildTools(); buildChecks();
  function sync() {
    syncBone(); syncClip(); syncExpr(); syncTools(); syncChecks(); syncJson();
  }
  function syncValues() {
    if (tab === 'bone') syncBone(); else if (tab === 'expr') syncExpr();
  }
  return {
    sync, syncValues, switchTab, get tab() { return tab; }, refillPak: fillPak,
    setPak(key) { refs.pakSel.value = key; refs.pakInfo.textContent = pakInfoText(key); },
    clipboardFilled: () => !!clipboard,
  };
}
