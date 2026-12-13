/**
 * "Hayatı": her own space, read only — her diary days (Lucy Günlüğü), her notebook pages (Lucy Defteri) and the
 * things she made (Lucy Eserleri). Served by /api/pc/life (core/pc_view), which never reads outside her folders.
 * What she wrote is shown as written (data), never as a line of hers in the chat. Her curiosities and the small
 * things she made / showed come from GET /api/lucy/interests (her own memory, read-only here).
 */
import { esc, getJson, ago } from '/static/js/pc_util.js';

export function initLife({ el, isOpen }) {
  el.innerHTML = `
    <div class="card"><h3>Merakları ve gösterdikleri</h3><div class="note">Kendi merak ettikleri ve yaptığı küçük şeyler: neden, kendi kararı, sana gösterip göstermediği ve senin tepkin.</div><div id="lfInt"></div></div>
    <div class="card"><h3>Günlüğü <button type="button" class="ghost" id="lfRefresh">Yenile</button></h3><div class="note">Her güne bir sayfa; en yeni üstte. Dokunursan okursun; burada yalnız okunur, sayfaya dokunmaz.</div><div class="note" id="lfDiaryDir"></div><div class="list" id="lfDiary"></div></div>
    <div class="card"><h3>Defteri</h3><div class="note">Kendi işleri ve istekleri için tuttuğu sayfalar.</div><div class="list" id="lfBook"></div></div>
    <div class="card"><h3>Yaptıkları</h3><div class="list" id="lfWorks"></div></div>
    <div class="card" id="lfView" hidden><h3><span id="lfTitle"></span> <button type="button" class="ghost" id="lfClose">Kapat</button></h3><div id="lfBody"></div></div>`;
  const $ = (id) => el.querySelector('#' + id);
  let loaded = false;
  // "2026-11-29" -> "29 Kasım 2026, Pazar" (the day only; the file name stays in the folder).
  function dayTitle(gun) {
    const d = new Date(String(gun) + 'T12:00:00');
    return Number.isNaN(d.getTime()) ? String(gun)
      : d.toLocaleDateString('tr-TR', { day: 'numeric', month: 'long', year: 'numeric', weekday: 'long' });
  }

  async function open(kind, name, title) {
    $('lfView').hidden = false;
    $('lfTitle').textContent = title || name;
    $('lfBody').innerHTML = '<div class="note">Yükleniyor…</div>';
    try {
      const r = await getJson('/api/pc/life/read?kind=' + encodeURIComponent(kind) + '&name=' + encodeURIComponent(name));
      if (!r.ok) { $('lfBody').innerHTML = `<div class="note">${esc(r.detail || 'Açılamadı')}</div>`; return; }
      if (r.klasor) {
        $('lfBody').innerHTML = `<div class="list">${(r.ogeler || []).map((e) => `<div class="it click" data-k="eser" data-n="${esc(e.yol)}">${e.klasor ? '📁 ' : ''}${esc(e.ad)}<small>${esc(ago(e.t))}</small></div>`).join('') || '<div class="note">Boş klasör.</div>'}</div>`;
      } else {
        $('lfBody').innerHTML = `<div class="doc">${esc(r.metin)}</div>`;
      }
      $('lfView').scrollIntoView({ block: 'nearest' });
    } catch (e) { $('lfBody').innerHTML = `<div class="note">Okunamadı: ${esc(e.message)}</div>`; }
  }

  const KAYNAK = { eray_sozu: 'senin bir sözünden', eray_izliyor: 'senin izlediğinden', gordugum: 'gördüğü bir şeyden',
    defterim: 'defterinden', hatira: 'bir anısından', okudugum: 'okuduğu bir şeyden', diger: '' };
  const TEPKI = { iyi: 'iyi buldun', yapay: 'yapay buldun', soz: 'bir şey söyledin', karsiliksiz: 'karşılık vermedin',
    bekleniyor: 'tepkin bekleniyor' };
  function oneInterest(x) {
    if (x.tur === 'merak') {
      return `<div class="interest">Merak: <b>${esc(x.baslik)}</b><small>${esc(ago(x.t))}${KAYNAK[x.kaynak] ? ' · ' + esc(KAYNAK[x.kaynak]) : ''}${x.durum === 'kapandi' ? ' · kapandı' + (x.kapanis ? ': ' + esc(x.kapanis) : '') : ' · açık'}</small>${x.neden ? `<small>Nedeni: ${esc(x.neden)}</small>` : ''}</div>`;
    }
    const t = x.tepki || {};
    return `<div class="interest">Yaptığı: <b>${esc(x.baslik)}</b>
      ${x.icerik ? `<div class="txt">${esc(x.icerik)}</div>` : ''}
      <small>${esc(ago(x.t))}${x.yer ? ' · ' + esc(x.yer) : ''}${x.karar ? ' · kararı: ' + (x.karar === 'tut' ? 'tuttu' : 'bıraktı') : ''}${x.karar_neden ? ' (' + esc(x.karar_neden) + ')' : ''}</small>
      ${x.neden ? `<small>Nedeni: ${esc(x.neden)}</small>` : ''}
      <small>${x.gosterildi ? 'Sana gösterdi' + (x.gosterim_soz ? ': «' + esc(x.gosterim_soz) + '»' : '') : 'Sana göstermedi'}${t.ne ? ' · ' + esc(TEPKI[t.ne] || t.ne) + (t.metin ? ' — «' + esc(t.metin) + '»' : '') : ''}</small></div>`;
  }
  async function interests() {
    let r;
    try { r = await getJson('/api/lucy/interests?limit=50'); } catch (e) { $('lfInt').innerHTML = `<div class="note">Okunamadı: ${esc(e.message)}</div>`; return; }
    const items = r.items || [];
    const kept = items.filter((x) => x.karar !== 'birak');
    const dropped = items.filter((x) => x.karar === 'birak');
    kept.sort((a, b) => (b.karar === 'tut') - (a.karar === 'tut'));
    $('lfInt').innerHTML = (kept.map(oneInterest).join('') || '<div class="note">Henüz bir merakı ya da yaptığı bir şey yok.</div>')
      + (dropped.length ? `<details class="dropped"><summary>Bıraktıkları (${dropped.length})</summary>${dropped.map(oneInterest).join('')}</details>` : '');
  }

  async function refresh() {
    interests();
    let r;
    try { r = await getJson('/api/pc/life'); } catch (e) { $('lfDiary').textContent = 'Okunamadı: ' + e.message; return; }
    loaded = true;
    if (!r.var) { $('lfDiary').innerHTML = '<div class="note">Kendi alanı şu an yok.</div>'; return; }
    $('lfDiaryDir').textContent = r.gunluk_klasor ? 'Dosyalar bilgisayarında şu klasörde: ' + r.gunluk_klasor : '';
    $('lfDiary').innerHTML = (r.gunluk || []).map((g) => `<div class="it click" data-k="gunluk" data-n="${esc(g.ad)}" data-t="${esc(dayTitle(g.gun))}">${esc(dayTitle(g.gun))}<small>${esc(ago(g.t))} güncellendi</small></div>`).join('')
      || '<div class="note">Henüz günlük yazmadı.</div>';
    $('lfBook').innerHTML = (r.defter || []).map((p) => `<div class="it click" data-k="defter" data-n="${esc(p.baslik)}">${esc(p.baslik)}<small>${esc(p.durum || '')}${p.kapanis ? ' · ' + esc(p.kapanis) : ''} · ${esc(ago(p.mtime))}</small></div>`).join('')
      || '<div class="note">Defterinde sayfa yok.</div>';
    $('lfWorks').innerHTML = (r.eserler || []).map((e) => `<div class="it click" data-k="eser" data-n="${esc(e.ad)}">${e.klasor ? '📁 ' : ''}${esc(e.ad)}<small>${esc(ago(e.t))}</small></div>`).join('')
      || '<div class="note">Henüz bir şey yapmadı.</div>';
  }

  el.addEventListener('click', (e) => {
    const it = e.target.closest('.it.click');
    if (it) { open(it.dataset.k, it.dataset.n, it.dataset.t || it.dataset.n); return; }
    if (e.target.id === 'lfRefresh') refresh();
    if (e.target.id === 'lfClose') $('lfView').hidden = true;
  });
  return { show() { refresh(); }, refresh, isOpen };   // every time the tab opens: a page she wrote an hour ago is there
}
