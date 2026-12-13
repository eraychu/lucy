/**
 * Dope sheet under the preview: a ruler (click / drag = scrub, small marks = every key time) and one row per track with
 * its keys as ticks. A tick can be selected (jumps there) and dragged in time. Pure view: all changes go out through
 * the handlers; the editor owns the clip.
 */
import { listTracks, allKeyTimes, trackLabel, KEY_SNAP, snapT } from './clipModel.js';

const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };

export function createTimeline(host, h) {
  host.innerHTML = '';
  const head = el('div'); head.id = 'dopeHead';
  const headLab = el('div', 'dlab', 'İzler'); headLab.style.cursor = 'default';
  const ruler = el('div', 'druler');
  head.append(headLab, ruler);
  const body = el('div'); body.id = 'dopeBody';
  const over = el('div'); over.style.cssText = 'position:absolute;left:150px;right:12px;top:0;bottom:0;pointer-events:none';
  const playhead = el('div'); playhead.id = 'playhead'; playhead.style.left = '0%';
  over.append(playhead);
  host.append(head, body, over);

  let drag = null;
  const dur = () => Math.max(0.3, h.duration());
  const timeAt = (clientX, ref) => {
    const r = ref.getBoundingClientRect();
    return Math.max(0, Math.min(dur(), ((clientX - r.left) / Math.max(1, r.width)) * dur()));
  };

  function bindScrub(target) {
    target.addEventListener('pointerdown', (e) => {
      if (e.target.classList.contains('tick')) return;
      target.setPointerCapture(e.pointerId);
      drag = { kind: 'scrub', ref: target };
      h.onScrub(snapT(timeAt(e.clientX, target)), true);
    });
    target.addEventListener('pointermove', (e) => { if (drag && drag.kind === 'scrub' && drag.ref === target) h.onScrub(snapT(timeAt(e.clientX, target)), true); });
    target.addEventListener('pointerup', () => { if (drag && drag.kind === 'scrub') { drag = null; } });
  }
  bindScrub(ruler);

  function renderRuler() {
    ruler.innerHTML = '';
    const d = dur();
    const step = d <= 2 ? 0.25 : d <= 5 ? 0.5 : d <= 10 ? 1 : 2;
    for (let t = 0; t <= d + 1e-6; t += step) {
      const x = (t / d) * 100;
      const tk = el('div', 'rt'); tk.style.left = x + '%';
      const lb = el('div', 'rl', t.toFixed(step < 0.5 ? 2 : 1).replace(/\.?0+$/, '') + (t === 0 ? ' sn' : ''));
      lb.style.left = x + '%';
      ruler.append(tk, lb);
    }
    const c0 = h.clip();
    for (const t of c0 ? allKeyTimes(c0) : []) {
      const m = el('div', 'tick'); m.style.cssText = `left:${(t / d) * 100}%;top:13px;width:7px;height:7px;margin-left:-3.5px;opacity:.7;pointer-events:none`;
      ruler.append(m);
    }
  }

  function render() {
    const clip = h.clip();
    body.innerHTML = '';
    playhead.style.display = h.clip() ? '' : 'none';
    renderRuler();
    if (!clip) { const e0 = el('div', null, h.emptyText ? h.emptyText() : ''); e0.id = 'dopeEmpty'; body.append(e0); return; }
    const tracks = listTracks(clip);
    if (!tracks.length) {
      const e = el('div', null, 'Henüz anahtar yok. Önizlemede bir kemiğe tıkla ya da sağdaki listeden seç, sonra kaydırıcıyı oynat: her değişiklik zaman çizgisinde bir anahtar yazar.');
      e.id = 'dopeEmpty';
      body.append(e);
      return;
    }
    const sel = h.selected();
    const d = dur();
    tracks.forEach(({ kind, name, keys }) => {
      const row = el('div', 'drow' + (sel && sel.kind === kind && sel.name === name ? ' sel' : ''));
      row.dataset.kind = kind; row.dataset.name = name;
      const lab = el('div', 'dlab', trackLabel(kind, name));
      lab.title = name;
      lab.addEventListener('click', () => h.onSelectTrack(kind, name));
      const trk = el('div', 'dtrk');
      bindScrub(trk);
      keys.forEach((k, i) => {
        const tk = el('div', 'tick' + (kind === 'expr' ? ' ex' : kind === 'hips' ? ' hp' : ''));
        tk.style.left = (k.t / d) * 100 + '%';
        tk.dataset.t = k.t; tk.dataset.i = i;
        tk.title = `${trackLabel(kind, name)} · ${k.t} sn · ${k.ease || 'smooth'}`;
        tk.addEventListener('pointerdown', (e) => {
          e.stopPropagation();
          // select may re-render the rows (the tick node dies), so the drag listens on window, not on the tick
          drag = { kind: 'tick', track: { kind, name }, i, moved: false, sx: e.clientX, ref: trk };
          h.onSelectKey(kind, name, i);
          const mv = (ev) => {
            if (!drag || drag.kind !== 'tick') return;
            if (!drag.moved && Math.abs(ev.clientX - drag.sx) < 3) return;
            drag.moved = true;
            if (!drag.ref.isConnected) drag.ref = body.querySelector(`.drow[data-kind='${kind}'][data-name='${name}'] .dtrk`) || drag.ref;
            const ni = h.onMoveKey(kind, name, drag.i, timeAt(ev.clientX, drag.ref));
            if (typeof ni === 'number') drag.i = ni;
            const live = drag.ref.querySelector(`.tick[data-i='${drag.i}']`);
            if (live) live.style.left = (h.keyTime(kind, name, drag.i) / d) * 100 + '%';
          };
          const up = () => {
            window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up);
            const was = drag && drag.moved; drag = null; if (was) h.onMoveEnd();
          };
          window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
        });
        trk.append(tk);
      });
      row.append(lab, trk);
      body.append(row);
    });
    setTime(h.time());
  }

  function setTime(t) {
    playhead.style.left = Math.min(100, (t / dur()) * 100) + '%';
    body.querySelectorAll('.tick').forEach((tk) => tk.classList.toggle('cur', Math.abs(parseFloat(tk.dataset.t) - t) < KEY_SNAP));
  }

  return { render, setTime };
}
