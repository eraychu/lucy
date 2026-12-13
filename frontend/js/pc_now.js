/**
 * "Şu an": what Lucy is doing and why, only from the backend's own authorities — posture/modes (state_manager),
 * presence, where her body is seen (core/body_views), her running own work and wishes (will), her last own decisions
 * with her own reason and the real result (her life loop's journal via /api/admin/overview), today's spend and budget,
 * and the facts she knows about herself (core/self_knowledge, the same lines her mind reads). Nothing is guessed here.
 */
import { esc, getJson, clock, ago, every } from '/static/js/pc_util.js';
import { mountHolds } from '/static/js/pc_holds.js';

const POSE_TR = { standing: 'ayakta', walking: 'yürüyor', sitting: 'oturuyor', ledge_sitting: 'pencere kenarında oturuyor',
  lying_side: 'uzanıyor', sleeping: 'uyuyor', sulking: 'küs duruyor', grabbed: 'tutuluyor', falling: 'düşüyor', landing: 'iniyor' };
const PRES_TR = { present: 'bilgisayar başındasın', idle: 'bilgisayarda boştasın', away: 'uzaktasın' };
const YER_TR = { masaustu: 'masaüstünde (kendi penceresinde)', web: 'bu bilgisayardaki sayfada', telefon: 'telefondaki sayfada' };
const TUR_TR = { hic: 'bir şey yapmamayı seçti', soyle: 'bir şey söyledi', jest: 'bir hareket yaptı', git: 'bir yere gitmek istedi',
  izle: 'seninle izlemeyi seçti', is: 'kendi işine baktı', not: 'defterine yazdı', oku: 'bir şey okudu', gunluk: 'günlüğünü yazdı' };
const EMO_TR = { happy: 'neşeli', sad: 'üzgün', angry: 'kızgın', surprised: 'şaşkın', relaxed: 'rahat', shy: 'utangaç',
  smug: 'kendinden emin', neutral: 'sakin', sulk: 'küs', annoyed: 'sinirli', playful: 'oyunbaz' };
const AMAC_TR = { yasam: 'kendi hayatı (düşünmesi)', live: 'anlık tepkiler', chat: 'seninle sohbet', understand: 'seni anlama',
  summarize: 'özetleme', kirmizi_cizgi: 'güvenlik yargıcı', vision: 'ekrana bakma', gunluk: 'günlük', kendi_plani: 'kendi işinin planı' };

export function initNow({ el, isOpen }) {
  el.innerHTML = `
    <div class="card"><h3>Şu an</h3><div class="body" id="nwState">Yükleniyor…</div></div>
    <div class="card"><h3>Son kendi kararları</h3><div class="note">Kimse sormadan kendi başına neye karar verdiği, kendi gerekçesiyle ve gerçekte ne olduğu.</div><div class="list" id="nwDec"></div></div>
    <div class="card"><h3>Tuttukları</h3><div class="note">Senin söylediğin için ya da kendi kararıyla tuttuğu şeyler. Seninkini kaldırabilirsin; Lucy sonraki turunda bunu bilir.</div><div class="list" id="nwHolds"></div></div>
    <div class="card"><h3>İşleri ve istekleri</h3><div class="list" id="nwWork"></div></div>
    <div class="card"><h3>Bugünkü harcama</h3><div class="body" id="nwCost"></div></div>
    <div class="card"><h3>Kendisi hakkında bildikleri</h3><div class="note">Lucy'nin kendi zihninde gördüğü satırların aynısı.</div><div class="list" id="nwSelf"></div></div>`;
  const $ = (id) => el.querySelector('#' + id);
  let digCache = null, digAt = 0;

  async function refresh() {
    let ov = {}, me = {}, dig = null;
    try { [ov, me] = await Promise.all([getJson('/api/admin/overview'), getJson('/api/pc/self')]); }
    catch (e) { $('nwState').textContent = 'Okunamadı: ' + e.message; return; }
    if (Date.now() - digAt > 60000) {   // the digest reads the day's logs: once a minute is plenty
      try { digCache = await getJson('/api/admin/digest'); digAt = Date.now(); } catch { /* keep the last */ }
    }
    dig = digCache;
    const lucy = ov.lucy || {};
    const pres = (ov.presence || {}).state;
    const yer = (me.beden || {}).yer || 'masaustu';
    const emo = (ov.emotion || {}).label;
    const act = ov.activity || {};
    const odak = act.focus ? (act.focus.goal || act.focus.kind || '') : '';
    $('nwState').innerHTML = `<div class="kv">
      <div class="k">Bedeni</div><div>${esc(POSE_TR[lucy.pose] || lucy.pose || '?')}</div>
      <div class="k">Görünüyor</div><div>${esc(YER_TR[yer] || yer)}${(me.beden || {}).since ? ' · ' + esc(ago(me.beden.since)) : ''}</div>
      <div class="k">Duygusu</div><div>${esc(EMO_TR[emo] || emo || '—')}</div>
      <div class="k">Meşgul olduğu</div><div>${esc(odak || 'bir şey yok')}</div>
      <div class="k">Sen</div><div>${esc(PRES_TR[pres] || pres || '—')}</div>
      <div class="k">Beyni</div><div>${(ov.yedek_beyin || {}).active
        ? 'yedek beyin: ' + esc(ov.yedek_beyin.label) + ' · ' + esc(ago(ov.yedek_beyin.since)) + ' · neden: ' + esc(ov.yedek_beyin.reason)
        : 'Claude'}</div>
    </div>`;

    const dec = ((ov.ozerklik || {}).decisions || []).slice().reverse();
    $('nwDec').innerHTML = dec.length ? dec.map((d) => {
      const sonuc = d.durum ? (['yapildi', 'basladi'].includes(d.durum) ? 'oldu' : 'olmadı') + (d.sonuc ? ': ' + d.sonuc : '') : '';
      return `<div class="it">${esc(clock(d.at))} · <b>${esc(TUR_TR[d.tur] || d.tur || '?')}</b>${d.soz ? ' — «' + esc(d.soz) + '»' : ''}
        <small>Gerekçesi: ${esc(d.neden || '—')}${sonuc ? ' · ' + esc(sonuc) : ''}${d.hata ? ' · hata: ' + esc(d.hata) : ''}</small></div>`;
    }).join('') : '<div class="note">Bugün henüz kendi kararı yok.</div>';

    const oz = ov.ozerklik || {};
    const run = Array.isArray(oz.running) ? oz.running : [];
    const wish = Array.isArray(oz.wishes) ? oz.wishes : [];
    const paused = (me.butce || {}).kendi_isi_durdu;
    $('nwWork').innerHTML = (run.map((r) => `<div class="it">Yürüyen işi: ${esc(r.metin)}<small>${esc(r.gorev || '')}${paused ? ' · bu ayki kendi havuzu (ya da aylık tavan) bittiği için duraklıyor' : ''}</small></div>`).join('')
      + wish.map((w) => `<div class="it">İsteği: ${esc(w.metin)}<small>${esc(w.durum || '')}${w.reddedildi ? ' · sen reddetmiştin' : ''}</small></div>`).join(''))
      || '<div class="note">Şu an yürüyen bir işi ya da açık bir isteği yok.</div>';

    const m = (dig && dig.maliyet) || {};
    const b = me.butce || {};
    const amac = Object.entries(m.usd_amac || {}).slice(0, 6).map(([k, v]) => `${esc(AMAC_TR[k] || k)} $${v}`).join(', ');
    $('nwCost').innerHTML = `<div class="kv">
      <div class="k">Bugün</div><div>${m.usd !== undefined ? '$' + esc(m.usd) : '—'}</div>
      <div class="k">Bugünün çizgisi</div><div>${b.gunluk_usd != null ? '$' + esc(b.gunluk_usd) + (b.limit_turu === 'yuzen' ? ' (ayın kalanı ÷ kalan gün)' : b.limit_turu === 'sabit' ? ' (sabit)' : '') + (b.ekonomi ? ' · aşıldı, ekonomi modunda (sohbet etkilenmez)' : '') : '—'}</div>
      <div class="k">Bu ay</div><div>${b.ay_harcanan_usd !== undefined ? '$' + esc(b.ay_harcanan_usd) + ' / tavan $' + esc(b.ay_tavan_usd) : '—'}</div>
      <div class="k">Kendi işlerinin aylık havuzu</div><div>${b.kendi_havuz_usd !== undefined ? '$' + esc(b.kendi_havuz_usd) + (b.kendi_kalan_usd != null ? ' · kalan $' + esc(b.kendi_kalan_usd) : '') : '—'}${b.kendi_isi_durdu ? ' · doldu, kendi işleri ay dönene kadar durdu (aklı ve sohbet sürer)' : ''}</div>
    </div>${amac ? `<div class="note">Nereye gitti: ${amac}</div>` : ''}`;

    const facts = me.facts || [];
    $('nwSelf').innerHTML = facts.length ? facts.map((f) => `<div class="it">${esc(f)}</div>`).join('') : '<div class="note">—</div>';
  }

  mountHolds({ el: $('nwHolds'), isOpen });
  every(10000, refresh, isOpen);
  return { refresh };
}
