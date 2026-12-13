/**
 * "Tuttukları": the holds Lucy keeps (backend authority: core/mind/rapport), read-only here except that Eray can take back
 * one of HIS own ("Kaldır": the backend marks it withdrawn by him and her next turn's facts say so; she is not asked).
 * Her own holds are hers and show without a button. The text rendering is in pc_holds_view.js (escaped there).
 */
import { getJson, every } from '/static/js/pc_util.js';
import { authHeaders } from '/static/js/auth.js';
import { holdsHtml } from '/static/js/pc_holds_view.js';

export function mountHolds({ el, isOpen }) {
  async function refresh() {
    try { el.innerHTML = holdsHtml(await getJson('/api/holds'), Date.now() / 1000); }
    catch (e) { el.textContent = 'Okunamadı: ' + e.message; }
  }
  el.addEventListener('click', async (ev) => {
    const b = ev.target.closest && ev.target.closest('button[data-withdraw]');
    if (!b) return;
    b.disabled = true;
    try {
      const r = await fetch('/api/holds/' + encodeURIComponent(b.dataset.withdraw) + '/withdraw',
        { method: 'POST', headers: authHeaders() });
      if (!r.ok) b.title = 'Olmadı (HTTP ' + r.status + ')';
    } catch { /* the refresh below shows what is true */ }
    refresh();
  });
  every(10000, refresh, isOpen);
  return { refresh };
}
