/** Small DOM helpers of the animation editor: element builder, toast, modal dialogs (no window.prompt / confirm). */

export const $ = (sel, root = document) => root.querySelector(sel);

export function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k.startsWith('on') && typeof v === 'function') e.addEventListener(k.slice(2), v);
      else if (k === 'style' && typeof v === 'object') Object.assign(e.style, v);
      else e.setAttribute(k, v === true ? '' : v);
    }
  }
  for (const c of kids.flat()) if (c !== undefined && c !== null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}

export function toast(text, kind = '', ms = 4200) {
  const box = document.getElementById('toasts');
  if (!box) return;
  const t = h('div', { class: 'toast ' + kind, text });
  box.append(t);
  setTimeout(() => t.remove(), ms);
}

function openModal(card) {
  const m = document.getElementById('modal');
  m.innerHTML = '';
  m.append(card);
  m.hidden = false;
  return () => { m.hidden = true; m.innerHTML = ''; };
}

/** Ask for a line of text. `check(value)` returns an error string or ''. Resolves with the text or null. */
export function askText({ title, label, value = '', ok = 'Tamam', check = null }) {
  return new Promise((resolve) => {
    const input = h('input', { type: 'text', value });
    const em = h('div', { class: 'em' });
    const done = (v) => { close(); resolve(v); };
    const go = () => {
      const err = check ? check(input.value) : '';
      if (err) { em.textContent = err; return; }
      done(input.value);
    };
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); else if (e.key === 'Escape') done(null); });
    const card = h('div', { class: 'card' }, h('h3', { text: title }), h('div', { class: 'fld' }, h('label', { text: label }), input), em,
      h('div', { class: 'btns' }, h('button', { text: 'Vazgeç', onclick: () => done(null) }), h('button', { class: 'pri', text: ok, id: 'modalOk', onclick: go })));
    const close = openModal(card);
    input.focus(); input.select();
  });
}

/** A choice dialog. `buttons` = [{id, text, cls}]; resolves with the pressed id (or 'cancel'). */
export function choose({ title, text, buttons }) {
  return new Promise((resolve) => {
    const done = (id) => { close(); resolve(id); };
    const card = h('div', { class: 'card' }, h('h3', { text: title }), h('div', { class: 'hint', text }),
      h('div', { class: 'btns' }, buttons.map((b) => h('button', { class: b.cls || '', text: b.text, 'data-id': b.id, onclick: () => done(b.id) }))));
    const close = openModal(card);
    const first = card.querySelector('button.pri') || card.querySelector('button');
    first && first.focus();
  });
}
