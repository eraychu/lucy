/**
 * Pure rendering of Lucy's holds ("Tuttukları") for Eray's PC page. No imports, no DOM: it turns the `/api/holds` data into an
 * HTML string and every piece of text from the record (his words, her words, a quarantined source) is escaped here.
 * The holds themselves live in the backend (core/mind/rapport); this page only shows them and lets him withdraw HIS.
 */
export const escHtml = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

export function ageTr(then, nowSec) {
  const s = Math.max(0, Number(nowSec || 0) - Number(then || 0));
  if (s < 120) return 'az önce';
  if (s < 7200) return Math.round(s / 60) + ' dk önce';
  if (s < 172800) return Math.floor(s / 3600) + ' sa önce';
  return Math.floor(s / 86400) + ' gün önce';
}

const WHO_TR = { eray_sozu: 'senin sözün', kendi: 'Lucy\'nin kendi kararı' };
const CHAN_TR = { ses: 'sesle', qt: 'masaüstünden yazarak', http: 'sayfadan yazarak' };

function openItem(h, nowSec) {
  const mine = h.yazan === 'eray_sozu';
  const bits = [WHO_TR[h.yazan] || 'kendi kararı', ageTr(h.at, nowSec)];
  if (CHAN_TR[h.kanal]) bits.push(CHAN_TR[h.kanal]);
  const did = h.yaptigin ? `<small>Lucy ne yaptı: ${escHtml(h.yaptigin)}${h.since ? ' · ' + escHtml(h.since) : ''}</small>` : (h.since ? `<small>${escHtml(h.since)}</small>` : '');
  const btn = mine ? ` <button type="button" class="ghost" data-withdraw="${escHtml(h.id)}" title="Bu tutmayı kaldır; Lucy sonraki turunda geri aldığını bilir">Kaldır</button>` : '';
  return `<div class="it"><b>«${escHtml(h.soz)}»</b>${btn}<small>${escHtml(bits.join(' · '))}</small>${did}</div>`;
}

function closedItem(h, nowSec) {
  const q = h.durum === 'karantina';
  const when = ageTr(h.bitis_at || h.at, nowSec);
  const state = q
    ? `karantinada: ${escHtml(h.baglam || 'dışarıdan gelen içerik')} (Lucy bunu görmez)`
    : `bırakıldı, ${escHtml(when)}${h.bitis ? ': ' + escHtml(h.bitis) : ''}`;
  return `<div class="it"><span>«${escHtml(h.soz)}»</span><small>${escHtml(WHO_TR[h.yazan] || '')} · ${state}</small></div>`;
}

export function holdsHtml(data, nowSec) {
  const list = Array.isArray(data && data.holds) ? data.holds : [];
  const now = Number((data && data.now) || nowSec || 0);
  const open = list.filter((h) => h.durum === 'acik');
  const closed = list.filter((h) => h.durum !== 'acik');
  const top = open.length ? open.map((h) => openItem(h, now)).join('') : '<div class="note">Şu an tuttuğu bir şey yok.</div>';
  const rest = closed.length
    ? `<details><summary>Bırakılanlar ve karantinadakiler (${closed.length})</summary>${closed.map((h) => closedItem(h, now)).join('')}</details>` : '';
  return top + rest;
}
