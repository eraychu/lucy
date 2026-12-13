/**
 * Eray's marks on HER lines in the conversation: "yapay" / "iyi" + an optional short note. The store and the endpoint
 * are the marks module's (`core/mind/eray_marks`, GET /api/admin/lines, POST /api/admin/lines/mark) — the same ones the
 * admin card "Sözleri" uses; this only puts the two buttons under her bubbles. A mark is information for her, not a
 * control. A mark can be changed (the newest counts) or taken off (POST /api/admin/lines/unmark: a removal record).
 */
import { getJson, postJson } from '/static/js/pc_util.js';

const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();
const MARK_TR = { yapay: 'Yapay', iyi: 'İyi' };

export function initMarks({ chat, toast }) {
  let lines = new Map();   // normalized text -> line record of /api/admin/lines
  let loadedAt = 0;

  async function load(force = false) {
    if (!force && Date.now() - loadedAt < 15000) return;
    try {
      const r = await getJson('/api/admin/lines?limit=80');
      lines = new Map((r.lines || []).map((x) => [norm(x.soz), x]));
      loadedAt = Date.now();
    } catch { /* marks stay usable with the text alone */ }
  }

  function paint(box, cur) {
    box.querySelectorAll('button[data-m]').forEach((b) => b.classList.toggle('on', b.dataset.m === cur));
    const off = box.querySelector('button[data-off]');
    if (off) off.hidden = !cur;
  }

  function decorate(el, text) {
    const box = document.createElement('div');
    box.className = 'mk';
    box.innerHTML = `<button type="button" data-m="yapay" title="Bu söz yapay geldi">${MARK_TR.yapay}</button>`
      + `<button type="button" data-m="iyi" title="Bu söz iyiydi">${MARK_TR.iyi}</button>`
      + '<button type="button" data-note="1" title="Kısa bir not ekle">Not</button>'
      + '<button type="button" data-off="1" hidden title="İşareti kaldır: Lucy artık bu söz için bir işaretin olduğunu görmez">İşareti kaldır</button>';
    el.appendChild(box);
    const known = lines.get(norm(text));
    paint(box, known && known.isaret ? known.isaret : '');
    box.addEventListener('click', async (e) => {
      const b = e.target.closest('button');
      if (!b) return;
      if (b.dataset.off) {
        const x = lines.get(norm(text)) || {};
        try {
          const r = await postJson('/api/admin/lines/unmark', { soz: x.soz || text });
          if (r.ok) { paint(box, ''); lines.set(norm(text), { ...x, isaret: '', not: '' }); toast('İşaret kaldırıldı'); }
          else toast(r.detail || 'Olmadı');
        } catch { toast('Bağlantı hatası'); }
        return;
      }
      if (b.dataset.note) {
        if (!box.querySelector('input')) {
          const inp = document.createElement('input');
          inp.maxLength = 300;
          inp.placeholder = 'Kısa not (isteğe bağlı), sonra Yapay ya da İyi';
          inp.value = (lines.get(norm(text)) || {}).not || '';
          box.appendChild(inp);
          inp.focus();
        }
        return;
      }
      await load(true);
      const x = lines.get(norm(text)) || {};
      const not = (box.querySelector('input') || {}).value ?? (x.not || '');
      try {
        const r = await postJson('/api/admin/lines/mark', { soz: x.soz || text, isaret: b.dataset.m, not,
          kaynak: x.kaynak || 'sohbet cevabı', t: x.t || 0, onceki: x.onceki || '' });
        if (r.ok) {
          paint(box, b.dataset.m);
          lines.set(norm(text), { ...x, soz: x.soz || text, isaret: b.dataset.m, not });
          const inp = box.querySelector('input');
          if (inp) inp.remove();
          toast('İşaretlendi; Lucy bunu bilecek');
        } else toast(r.detail || 'Kaydedilemedi');
      } catch { toast('Bağlantı hatası'); }
    });
  }

  chat.addEventListener('lucy:bubble', (e) => {
    const { el, role, text } = e.detail || {};
    if (role === 'assistant' && el && text) decorate(el, text);
  });
  // History bubbles arrive before the marks are known: paint them once the list is in.
  load(true).then(() => {
    chat.querySelectorAll('.b.assistant .mk').forEach((box) => {
      const text = box.parentElement && box.parentElement.firstChild ? box.parentElement.firstChild.textContent : '';
      const x = lines.get(norm(text));
      paint(box, x && x.isaret ? x.isaret : '');
    });
  });
}
