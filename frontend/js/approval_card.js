/**
 * Red-line question on the phone (slice 6j). When Eray is away from the PC but reachable here, Lucy asks the question
 * that touches a red line (irreversible destruction / real money) on THIS page, with the same words the PC would hear.
 * The record is the server's (`core/mind/pending`): this card only shows it and carries the typed answer back.
 *
 * - The answer goes to /api/approval/answer with the ask's id + digest (one ask, single use); the server accepts it only
 *   from a session that holds the API token. A page without it (e.g. the PC page) shows the question, nothing more.
 * - Whether the answer means yes is NOT decided here (no yes/no buttons, no word lists): Lucy's understanding layer
 *   reads it in the context of the question.
 * - The card is dropped when the server says the question closed, whoever answered (also from the PC page).
 */
import { authHeaders } from '/static/js/auth.js';

const STYLE = `
#approvalCard{margin:8px 12px;padding:10px 12px;border:1px solid rgba(255,140,120,.55);border-radius:12px;
  background:rgba(255,120,100,.10);font-size:14px;line-height:1.4}
#approvalCard[hidden]{display:none}
#approvalCard .q{font-weight:600;white-space:pre-wrap;word-break:break-word}
#approvalCard .why{opacity:.8;font-size:12.5px;margin-top:4px;white-space:pre-wrap;word-break:break-word}
#approvalCard .st{opacity:.75;font-size:12.5px;margin-top:6px}
#approvalCard form{display:flex;gap:6px;margin-top:8px}
#approvalCard input{flex:1;min-width:0;padding:8px 10px;border-radius:10px;border:1px solid rgba(255,255,255,.25);
  background:rgba(0,0,0,.25);color:inherit;font:inherit}
#approvalCard button{padding:8px 12px;border-radius:10px;border:0;font:inherit;cursor:pointer}
`;

export function createApprovalCard({ chat, bubble, canAnswer = true }) {
  try {
    const st = document.createElement('style');
    st.textContent = STYLE;
    document.head.appendChild(st);
  } catch { /* the card still works unstyled */ }

  const el = document.createElement('div');
  el.id = 'approvalCard';
  el.hidden = true;
  el.setAttribute('role', 'alertdialog');
  el.setAttribute('aria-live', 'polite');
  const q = document.createElement('div'); q.className = 'q';
  const why = document.createElement('div'); why.className = 'why';
  const form = document.createElement('form'); form.autocomplete = 'off';
  const input = document.createElement('input'); input.placeholder = 'Cevabını yaz…'; input.enterKeyHint = 'send';
  const btn = document.createElement('button'); btn.type = 'submit'; btn.textContent = 'Gönder';
  form.append(input, btn);
  form.hidden = !canAnswer;   // the PC page only shows the question (he answers there by voice / the usual chat)
  const note = document.createElement('div'); note.className = 'st';
  el.append(q, why, form, note);
  chat.insertAdjacentElement('afterend', el);

  let cur = null;   // the open ask: {id, digest, soru, neden}

  function show(a) {
    if (a && a.open && !a.id) {   // a session that may not answer (token-less / this PC): only "a question is open"
      cur = null;
      q.textContent = 'Lucy bir soru sordu; cevabı sesinle ya da telefondan ver.';
      why.textContent = '';
      note.textContent = '';
      form.hidden = true;
      el.hidden = false;
      return;
    }
    if (!a || !a.id) return;
    form.hidden = !canAnswer || !a.digest;   // no digest = the question without the key to answer it
    const rearmed = cur && cur.id === a.id && cur.digest !== a.digest;
    cur = { id: a.id, digest: a.digest, soru: a.soru, neden: a.neden };
    q.textContent = a.soru || a.ne || '';
    why.textContent = a.neden ? 'Neden soruyorum: ' + a.neden : '';
    note.textContent = rearmed ? 'Lucy yeniden sordu.' : '';
    el.hidden = false;
    btn.disabled = false;
    if (rearmed) input.value = '';
  }

  function hide(id) {
    if (!cur) { if (!id || el.hidden === false) { el.hidden = true; } return; }
    if (id && cur.id !== id) return;
    cur = null;
    el.hidden = true;
    input.value = '';
    note.textContent = '';
  }

  async function refresh() {
    try {
      const r = await fetch('/api/approval/pending', { headers: authHeaders(), cache: 'no-store' });
      const j = await r.json();
      const list = Array.isArray(j.pending) ? j.pending : [];
      if (list.length) show(list[list.length - 1]);
      else if (j.open) show({ open: true });
      else if (cur) hide(cur.id);
      else { el.hidden = true; }
    } catch { /* offline: the WS message will bring it */ }
  }

  /** Carry `text` as the answer to the open ask. true = handled here (do not also send it as a chat message). */
  async function answer(text) {
    const t = String(text || '').trim();
    if (!cur || !t) return false;
    btn.disabled = true;
    try {
      const r = await fetch('/api/approval/answer', {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ id: cur.id, digest: cur.digest, text: t }),
      });
      if (r.ok) {
        bubble('user', t);
        note.textContent = 'Cevabın iletildi; Lucy anlayıp karar verecek.';
        return true;
      }
      if (r.status === 401) {
        btn.disabled = false;
        note.textContent = 'Bu sayfa telefon oturumu olarak doğrulanmadı; cevap kabul edilmedi. Soruyu telefondan aç.';
        return true;
      }
      // 409: stale / closed / already answered. Show what is true now; the text then goes on as an ordinary message.
      await refresh();
      if (cur) { btn.disabled = false; note.textContent = 'Soru yenilenmişti; cevabını tekrar gönder.'; return true; }
      return false;
    } catch (e) {
      btn.disabled = false;
      note.textContent = 'Cevap gönderilemedi: bağlantıyı kontrol et.';
      return true;
    }
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const v = input.value;
    if (await answer(v)) input.value = '';
  });

  return { show, hide, refresh, answer, active: () => !!cur };
}
