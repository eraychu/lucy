/**
 * Phone "Admin" tab (Eray 2026-11-26): see Lucy's state, test the body, change user settings.
 * Server: /api/admin/* (token-guarded). Autonomy flags are shown read-only (launcher/env only, G-SEC).
 */
import { authHeaders, hasToken } from '/static/js/auth.js';

const esc = (v) => String(v ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const _AUTH_MSG = 'Bu sekmede yönetim anahtarı yok — PC için "Lucy PC.bat", telefon için "Telefon Linki.bat" ile aç.';

async function getJson(url) {
  const r = await fetch(url, { headers: authHeaders(), cache: 'no-store' });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
}
async function postJson(url, body) {
  const r = await fetch(url, { method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401) return { ...data, ok: false, detail: _AUTH_MSG };
  return data;
}

const PRESENCE = { present: ['PC başında', 'ok'], idle: ['PC boşta', 'warn'], away: ['Uzakta', 'warn'] };
const MODE_LABEL = {
  quiet_mode: 'Sessiz mod', screen_comments: 'Ekran yorumları', proactive_chat: 'Kendiliğinden konuşma',
  autonomous_movement: 'Kendi kendine hareket', pet_interactions: 'Dokunma tepkileri', override_lock: 'Kilidi aş',
};
const GESTURE_TR = { wave: 'el salla', nod: 'baş salla', bashful: 'utan', look_away: 'bakışını kaçır', shrug: 'omuz silk',
  happy: 'sevin', sad: 'üzül', angry: 'kız', think: 'düşün', clap: 'alkış', bow: 'eğil', sit_on_window: 'pencereye otur',
  angry_gesture: 'sinirlen', cartwheel: 'yana takla', celebrate: 'kutla', dance: 'dans', flip_back: 'geri takla',
  flip_forward: 'öne takla', greet: 'selamla', jump: 'zıpla', relieved_sigh: 'oh be', turn_around: 'dön' };

function pill(text, cls = '') { return `<span class="pill ${cls}">${esc(text)}</span>`; }
function row(k, v, sub = '') { return `<div class="row"><div class="k">${esc(k)}${sub ? `<small>${esc(sub)}</small>` : ''}</div><div class="v">${v}</div></div>`; }
function mins(sec) { const m = Math.round((Number(sec) || 0) / 60); return m < 60 ? `${m} dk` : `${Math.floor(m / 60)} sa ${m % 60} dk`; }

export function initAdmin({ el, toast, av }) {
  let timer = null;
  let settings = [];
  let showAll = false;
  let filter = '';

  el.innerHTML = `
    ${hasToken() ? '' : `<div class="card" id="adAuthWarn"><h3>Yetki gerekli</h3><div class="note">${esc(_AUTH_MSG)}</div></div>`}
    <div class="card" id="adDay"><h3>Lucy'nin günü <span class="seg" style="margin:0;text-transform:none;letter-spacing:0"><button type="button" class="chip on" data-day="bugun">Bugün</button><button type="button" class="chip" data-day="dun">Dün</button></span></h3><div class="body">Yükleniyor…</div></div>
    <div class="card" id="adLines"><h3>Sözleri <button type="button" class="ghost" id="adLinesRefresh">Yenile</button></h3>
      <div class="note">Lucy'nin son sözleri, her yoldan. Birini işaretlersen bunu kendi hafızasında bilir; ne çıkaracağı onun kararı.</div>
      <div class="body">Yükleniyor…</div></div>
    <div class="card" id="adMemory"><h3>Hatırladıkları</h3><div class="note">Lucy'nin senin hakkında tuttuğu kayıtları oku, düzelt ya da sil (sildiğin geri alınabilir).</div><div class="body"><a href="/memory">Hatırladıklarını aç</a></div></div>
    <div class="card" id="adStatus"><h3>Durum <button type="button" class="ghost" id="adRefresh">Yenile</button></h3><div class="body">Yükleniyor…</div></div>
    <div class="card" id="adAuto"><h3>Özerklik <button type="button" class="ghost" id="adNudge">Dürt (test)</button></h3><div class="body">Yükleniyor…</div></div>
    <div class="card"><h3>Beden testi</h3>
      <div class="chips" id="adGestures"></div>
      <div class="line"><input class="inp" id="adSay" placeholder="Lucy'ye söylet (beyni atlar)…" /><button type="button" class="btn" id="adSayBtn">Söylet</button></div>
      <div class="chips" style="margin-top:8px">
        <button type="button" class="chip danger" id="adStop">Dur</button>
        <button type="button" class="chip" id="adBodyState">Beden durumu</button>
      </div>
      <pre class="out" id="adOut" hidden></pre>
    </div>
    <div class="card" id="adModes"><h3>Modlar</h3><div class="body"></div></div>
    <div class="card"><h3>Ayarlar <button type="button" class="ghost" id="adAll">Tümü</button></h3>
      <input class="inp" id="adFilter" placeholder="Ayar ara…" style="width:100%;margin-bottom:6px" />
      <div id="adSettings"></div>
    </div>
    <div class="card" id="adPersona"><h3>Kişilik (sistem istemi)</h3>
      <div class="seg" id="adPersonaTabs"></div>
      <textarea class="ta" id="adPersonaText" spellcheck="false" placeholder="Yükleniyor…"></textarea>
      <div class="line"><button type="button" class="btn" id="adPersonaSave">Kaydet</button><button type="button" class="ghost" id="adPersonaReset">Geri al</button></div>
      <div class="note">Kaydedince eski hâli yedeklenir (backups/persona) ve Lucy'nin bir sonraki cevabında geçerli olur. {user} senin adının yerine geçer.</div>
    </div>
    <div class="card" id="adLlm"><h3>Beyin / modeller</h3><div class="body"></div>
      <div class="seg" style="margin-top:10px" id="adBrain"></div>
      <div class="line"><input class="inp" id="adKey" type="password" autocomplete="off" placeholder="Claude API anahtarı (sk-ant-…)" /><button type="button" class="btn" id="adKeySave">Kaydet</button></div>
      <div class="note">Anahtar yalnız PC'deki .env dosyasına yazılır; ekrana ya da loglara geri dönmez. Anahtar ve beyin değişikliği yeniden başlatınca geçerli olur.</div>
      <div class="line"><button type="button" class="chip danger" id="adRestart">Lucy'yi yeniden başlat</button></div>
    </div>`;

  const $ = (id) => el.querySelector('#' + id);
  const out = $('adOut');
  function show(obj) { out.hidden = false; out.textContent = typeof obj === 'string' ? obj : JSON.stringify(obj, null, 2); }

  // --- "Lucy'nin günü": the factual digest (GET /api/admin/digest) + Eray's own verdict on the day. His verdicts
  // (data/day_ratings.jsonl) are the measure we track instead of test counts.
  let dayKey = 'bugun';
  let dayData = null;
  const openSec = new Set(['dk']);
  const RATE_TR = { iyi: 'İyi gün', bos: 'Boş gün', kotu: 'Kötü gün' };
  function dayDate() {
    const d = new Date();
    if (dayKey === 'dun') d.setDate(d.getDate() - 1);
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  }
  function renderDay() {
    const d = dayData;
    if (!d) return;
    const a = d.ayakta || {}; const s = d.seninle || {}; const k = d.kendi || {}; const m = d.maliyet || {};
    const sec = (id, title, inner) => `<details data-sec="${id}" ${openSec.has(id) ? 'open' : ''} style="border-top:1px solid var(--line);padding:7px 0"><summary style="cursor:pointer;font-weight:600;font-size:14px">${esc(title)}</summary>${inner}</details>`;
    const li = (t, sub = '') => `<div class="note" style="font-size:12.5px;color:var(--tx)">${t}${sub ? `<small style="display:block;color:var(--dim)">${sub}</small>` : ''}</div>`;
    const dk = (d.dikkat || []).map((x) => `<div class="row"><div class="k">${pill(x.seviye === 'uyari' ? 'dikkat' : 'not', x.seviye === 'uyari' ? 'warn' : '')} ${esc(x.metin)}</div></div>`).join('')
      || `<div class="row"><div class="k">${pill('Göze çarpan bir şey yok', 'ok')}</div></div>`;
    let h = sec('dk', `Dikkat (${(d.dikkat || []).length})`, dk);

    let ay = '';
    if (!a.veri) ay = li('Kayıt yok');
    else {
      ay += row('Çalışma', esc(mins(a.calisma_sn)), `${a.baslatma} başlatma · ${a.yeniden_baslatma} yeniden başlama`);
      ay += row('Hata', esc(`${a.hata_sayisi} ERROR · ${a.traceback} traceback`));
      (a.kapanis_nedenleri || []).slice(0, 4).forEach((x) => { ay += li(`Kapanış ${esc(x.saat)}: ${esc(x.neden)}`); });
      if ((a.kor_donemler || []).length) ay += li('Ekranı göremedi: ' + a.kor_donemler.slice(0, 5).map((x) => `${esc(x.bas)} (${Math.round(x.sn / 60)} dk)`).join(', '));
      ay += row('Modeller', esc(Object.entries(a.model_kullanimi || {}).slice(0, 3).map(([n, c]) => `${n.split('/').pop()} ×${c}`).join(', ') || '—'),
        (a.butce_asimi || []).length ? `Bütçe aşıldı: ${a.butce_asimi.join(', ')}` : '');
    }
    h += sec('ay', 'Ayakta kalma', ay);

    const sr = s.sure_en_kotu;
    let se = row('Konuşma turu', esc(`${s.tur_toplam} (ses ${s.tur_ses}, telefon ${s.tur_telefon})`),
      s.sure_medyan_sn != null ? `Medyan ${s.sure_medyan_sn} sn${sr ? ` · en kötü ${sr.sn} sn (${sr.saat})` : ''}` : '');
    se += row('«Yapamadım» turu', esc(String(s.hatali_tur || 0)));
    se += row('Kendiliğinden söz', esc(String(s.kendiliginden_sayi || 0)));
    (s.kendiliginden || []).forEach((x) => { se += li(`<b>${esc(x.saat)}</b> ${esc(x.metin)}`, esc(x.tur)); });
    h += sec('se', 'Seninle', se);

    const kr = Object.entries(k.kararlar || {}).map(([t, v]) => `${t} ${Object.values(v).reduce((x, y) => x + y, 0)}`).join(', ');
    let ke = row('Yaşam kararı', esc(String(k.karar_toplam || 0)), kr);
    ke += row('Kendi işi', esc(`${k.hedef_baslayan || 0} başladı · ${k.hedef_biten || 0} bitti · ${k.hedef_vazgecilen || 0} bırakıldı`));
    (k.hedefler || []).forEach((g) => { ke += li(`<b>${esc(g.saat)}</b> ${esc(g.sonuc)}: ${esc(g.hedef)}`, esc(g.neden || '')); });
    if (k.dosya_sayi) ke += row('Kendi alanında dosya', esc(String(k.dosya_sayi)));
    (k.dosyalar || []).slice(0, 8).forEach((f) => { ke += li(`${esc(f.saat)} ${esc(f.ad)}`, `${f.boyut} bayt`); });
    (k.geri_bakis || []).slice(0, 3).forEach((g) => { ke += li(`Geri bakış ${esc(g.saat)}: ${esc(g.metin)}`); });
    h += sec('ke', 'Kendi başına', ke);

    const is = (d.isler || []).map((x) => li(`<b>${esc(x.saat)}</b> ${esc(x.durum)} (${mins(x.sure_sn)}): ${esc(x.istek)}`, esc(x.neden || ''))).join('')
      || li('Bu gün senden iş gelmedi');
    h += sec('is', 'İşler', is);

    let ma = '';
    if (!m.veri) ma = li('Kayıt yok');
    else {
      ma += row('Toplam', esc('$' + m.usd), Object.entries(m.usd_model || {}).slice(0, 3).map(([n, v]) => `${n.split('/').pop()} $${v}`).join(' · '));
      if (m.usd_amac && Object.keys(m.usd_amac).length) ma += li('Nereye gitti: ' + esc(Object.entries(m.usd_amac).map(([n, v]) => `${n} $${v}`).join(', ')));
      ma += li('Çağrılar: ' + esc(Object.entries(m.cagri_amac || {}).slice(0, 8).map(([n, c]) => `${n} ${c}`).join(', ')));
      ma += li('En çok token: ' + esc((m.token_top3 || []).map((x) => `${x.amac} ${x.token}`).join(', ')));
      const y = m.yargic || {};
      ma += li(`Yargıç ${y.cagri} çağrı · medyan ${y.medyan_sn ?? '—'} sn · ${y.zaman_asimi} zaman aşımı · vision ${m.vision_cagri}`);
    }
    h += sec('ma', 'Maliyet', ma);

    if (/^\d{4}-\d\d-\d\d$/.test(d.tarih || '')) {
      const r = d.degerlendirme;
      h += `<div class="seg" style="margin:10px 0 6px">${['iyi', 'bos', 'kotu'].map((v) => `<button type="button" class="chip ${r && r.deger === v ? 'on' : ''}" data-rate="${v}">${RATE_TR[v]}</button>`).join('')}</div>
        <div class="line"><input class="inp" id="adDayNote" maxlength="500" placeholder="İstersen bir not…" value="${esc((r && r.not) || '')}" /></div>
        <div class="note">${r ? `Kayıtlı: ${esc(RATE_TR[r.deger] || r.deger)}${r.not ? ' — ' + esc(r.not) : ''}` : 'Bu günü henüz değerlendirmedin.'}</div>`;
    }
    $('adDay').querySelector('.body').innerHTML = h;
  }
  async function loadDay() {
    const body = $('adDay').querySelector('.body');
    if (!dayData) body.textContent = 'Yükleniyor…';
    try { dayData = await getJson('/api/admin/digest?date=' + dayDate()); renderDay(); }
    catch (e) { body.textContent = 'Okunamadı: ' + e.message; }
  }
  async function rateDay(deger) {
    if (!dayData) return;
    try {
      const r = await postJson('/api/admin/digest/rating', { date: dayData.tarih, deger, not: ($('adDayNote') || {}).value || '' });
      if (r.ok) { dayData.degerlendirme = r.detail; renderDay(); toast('Kaydedildi'); } else toast(r.detail || 'Kaydedilemedi');
    } catch { toast('Bağlantı hatası'); }
  }

  // --- "Sözleri": her recent lines from every path + Eray's one-tap mark (yapay / iyi) and an optional note.
  // POST /api/admin/lines/mark appends to data/eray_marks.jsonl; she reads them as knowledge (core/mind/eray_marks).
  let lines = [];
  let noteFor = -1;
  const MARK_TR = { yapay: 'Yapay', iyi: 'İyi' };
  function renderLines() {
    const body = $('adLines').querySelector('.body');
    if (!lines.length) { body.innerHTML = '<div class="note">Henüz kayıtlı sözü yok.</div>'; return; }
    body.innerHTML = lines.map((x, i) => `<div style="border-top:1px solid var(--line);padding:7px 0">
        <div style="font-size:13.5px">${esc(x.soz)}</div>
        <small style="display:block;color:var(--dim)">${esc(x.saat)} · ${esc(x.kaynak)}${x.kanal === 'telefon' ? ' · telefona' : ''}${x.onceki ? ' · sen: «' + esc(x.onceki) + '»' : ''}</small>
        <div class="seg" style="margin:6px 0 0">${['yapay', 'iyi'].map((m) => `<button type="button" class="chip ${x.isaret === m ? 'on' : ''}" data-mark="${m}" data-li="${i}">${MARK_TR[m]}</button>`).join('')}<button type="button" class="ghost" data-noteli="${i}">Not</button></div>
        ${noteFor === i ? `<div class="line"><input class="inp" id="adLineNote" maxlength="300" placeholder="Kısa bir not (isteğe bağlı)…" value="${esc(x.not || '')}" /></div>` : (x.not ? `<small style="display:block;color:var(--dim)">Notun: ${esc(x.not)}</small>` : '')}
      </div>`).join('');
  }
  async function loadLines() {
    try { const r = await getJson('/api/admin/lines?limit=30'); lines = r.lines || []; renderLines(); }
    catch (e) { $('adLines').querySelector('.body').textContent = 'Okunamadı: ' + e.message; }
  }
  async function markLine(i, isaret) {
    const x = lines[i];
    if (!x) return;
    const not = noteFor === i ? (($('adLineNote') || {}).value || '') : (x.not || '');
    try {
      const r = await postJson('/api/admin/lines/mark', { soz: x.soz, isaret, not, kaynak: x.kaynak, t: x.t, onceki: x.onceki });
      if (r.ok) { x.isaret = isaret; x.not = not; noteFor = -1; renderLines(); toast('İşaretlendi'); } else toast(r.detail || 'Kaydedilemedi');
    } catch { toast('Bağlantı hatası'); }
  }

  async function act(body, okMsg) {
    try {
      const r = await postJson('/api/admin/act', body);
      if (r.ok) toast(okMsg || 'Tamam'); else toast('Olmadı: ' + (typeof r.detail === 'string' ? r.detail.slice(0, 80) : 'hata'));
      return r;
    } catch (e) { toast('Bağlantı hatası'); return null; }
  }

  function renderOverview(o) {
    const p = o.presence || {};
    const [pl, pc] = PRESENCE[p.state] || [p.state || '?', ''];
    const awayFor = p.state === 'away' && p.away_minutes_so_far ? ` · ${Math.round(p.away_minutes_so_far)} dk` : '';
    const auto = o.autonomy || {};
    const onOff = (x) => (x && x.value ? pill('açık', 'ok') : pill('kapalı'));
    const em = o.emotion || {};
    const act = o.activity || {};
    const lc = o.lifecycle || {};
    let h = '';
    h += row('Varlık', pill(pl + awayFor, pc), p.remote ? 'Telefondan ulaşıyorsun' : '');
    h += row('Özerklik', onOff(auto['ozerklik.enabled']), 'Başlatıcıdan açılır (buradan değişmez)');
    h += row('Görev motoru', onOff(auto['task_engine.enabled']));
    h += row('Kod sentezi', onOff(auto['agents.code_synthesis']));
    h += row('Duygu', esc(em.label || '—') + (em.bond ? ` · ${esc(em.bond)}` : '') + (em.sulking ? ' ' + pill('küs', 'bad') : ''));
    const actTxt = act.current ? (act.current.label || act.current.kind || JSON.stringify(act.current).slice(0, 60)) : (act.label || act.state || '—');
    h += row('Etkinlik', esc(typeof actTxt === 'string' ? actTxt : JSON.stringify(actTxt).slice(0, 60)));
    if (lc.uptime_sec || lc.started_at) h += row('Çalışma süresi', esc(lc.uptime_sec ? mins(lc.uptime_sec) : lc.started_at));
    h += row('Bağlı ekran', esc(`${o.clients ?? 0} istemci · ses ${o.phone_audio ?? 0}`));
    $('adStatus').querySelector('.body').innerHTML = h;

    const llm = o.llm || {};
    let l = row('Birincil beyin', esc(llm.brain || '?'));
    for (const [name, pv] of Object.entries(llm.providers || {})) {
      const st = pv.disabled ? pill('bakiye yok', 'bad') : (pv.errors > 0 && pv.calls === 0 ? pill('hata', 'warn') : pill('çalışıyor', 'ok'));
      l += row(name, st, `${pv.calls} çağrı · ${pv.errors} hata`);
    }
    const keys = o.keys || {};
    l += row('Claude anahtarı', keys.ANTHROPIC_API_KEY ? pill('kayıtlı', 'ok') : pill('yok', 'bad'));
    if (document.activeElement?.id !== 'adBrainVal') {
      $('adBrain').innerHTML = `<input id="adBrainVal" type="text" spellcheck="false" autocomplete="off" value="${esc(o.brain_env || '')}" placeholder="sağlayıcı:model"> <button type="button" class="chip" data-brain="save">Beyni kaydet</button>`;
    }
    l += `<div class="row"><div class="k">Sohbet zinciri<small>${esc((llm.chat_chain || []).join(' → '))}</small></div></div>`;
    $('adLlm').querySelector('.body').innerHTML = l;

    renderAuto(o.ozerklik || {});
    const g = $('adGestures');
    if (!g.dataset.done && (o.gestures || []).length) {
      g.dataset.done = '1';
      g.innerHTML = o.gestures.map((n) => `<button type="button" class="chip" data-g="${esc(n)}">${esc(GESTURE_TR[n] || n.replace(/_/g, ' '))}</button>`).join('');
    }

    const lucy = o.lucy || {};
    const modes = lucy.modes || {};
    let m = '';
    for (const [k, v] of Object.entries(modes)) {
      m += `<div class="row"><div class="k">${esc(MODE_LABEL[k] || k.replace(/_/g, ' '))}</div><button type="button" class="sw ${v ? 'on' : ''}" data-mode="${esc(k)}" aria-label="${esc(k)}"></button></div>`;
    }
    const qh = lucy.quiet_hours;
    if (qh) m += `<div class="row"><div class="k">Sessiz saatler<small>${esc(qh.start || '')}–${esc(qh.end || '')}</small></div><button type="button" class="sw ${qh.enabled ? 'on' : ''}" data-qh="1"></button></div>`;
    $('adModes').querySelector('.body').innerHTML = m || '<div class="row"><div class="k">Mod bilgisi yok</div></div>';
  }

  const DURUM_TR = { acik: 'açık', onerildi: 'önerildi', ertelendi: 'ertelendi', kabul: 'kabul', yapiliyor: 'yapılıyor', muzakere: 'pazarlıkta' };
  function renderAuto(z) {
    if (z.error) { $('adAuto').querySelector('.body').textContent = 'Okunamadı: ' + z.error; return; }
    let h = row('Durum', z.enabled ? pill('açık', 'ok') : pill('kapalı', 'bad'),
      z.enabled ? 'Sen PC başında değilken kendi işine girişebilir' : 'Başlatıcıdan açılır');
    const run = Array.isArray(z.running) ? z.running : [];
    h += row('Şu an yaptığı iş', run.length ? esc(run.map((r) => r.metin).join(', ')) : '—');
    const wishes = Array.isArray(z.wishes) ? z.wishes : [];
    h += `<div class="row"><div class="k">İstekleri (${wishes.length})<small>${wishes.length
      ? wishes.map((w) => `• ${esc(w.metin)} — ${esc(DURUM_TR[w.durum] || w.durum || '')}${w.is_tanimi ? ' · iş: ' + esc(w.is_tanimi) : ''}`).join('<br>')
      : 'Şu an bir isteği yok'}</small></div></div>`;
    const dec = Array.isArray(z.decisions) ? z.decisions.slice(-6).reverse() : [];
    h += `<div class="row"><div class="k">Son kararları<small>${dec.length
      ? dec.map((d) => `• ${new Date((d.at || 0) * 1000).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' })} ${esc(d.tur || (d.hata ? 'hata' : '?'))}${d.soz ? ' «' + esc(d.soz) + '»' : ''}${d.durum ? ' → ' + esc(d.durum) : ''}${d.neden ? ' — ' + esc(d.neden) : ''}`).join('<br>')
      : 'Henüz karar yok'}</small></div></div>`;
    $('adAuto').querySelector('.body').innerHTML = h;
  }

  let personaBlocks = [];
  let personaKey = '';
  function renderPersona() {
    $('adPersonaTabs').innerHTML = personaBlocks.map((b) => `<button type="button" class="chip ${b.key === personaKey ? 'on' : ''}" data-pb="${esc(b.key)}">${esc(b.label)}</button>`).join('');
    const cur = personaBlocks.find((b) => b.key === personaKey);
    $('adPersonaText').value = cur ? cur.text : '';
  }
  async function loadPersona() {
    try {
      const r = await getJson('/api/admin/persona');
      personaBlocks = r.blocks || [];
      if (!personaBlocks.some((b) => b.key === personaKey)) personaKey = personaBlocks.length ? personaBlocks[0].key : '';
      renderPersona();
    } catch (e) { $('adPersonaText').placeholder = 'Kişilik okunamadı: ' + e.message; }
  }
  async function savePersona() {
    const text = $('adPersonaText').value;
    if (!personaKey) return;
    try {
      const r = await postJson('/api/admin/persona', { key: personaKey, text });
      if (r.ok) {
        const cur = personaBlocks.find((b) => b.key === personaKey);
        if (cur) cur.text = text.trim();
        toast(r.detail && r.detail.changed === false ? 'Değişiklik yok' : 'Kişilik kaydedildi');
      } else toast(r.detail || 'Kaydedilemedi');
    } catch { toast('Bağlantı hatası'); }
  }

  function renderSettings() {
    const f = filter.toLowerCase();
    const rows = settings.filter((s) => (showAll || s.editable) && (!f || s.key.toLowerCase().includes(f) || (s.help || '').toLowerCase().includes(f)));
    $('adSettings').innerHTML = rows.map((s) => {
      let ctl;
      if (!s.editable) ctl = `<span class="pill">${esc(String(s.value))}</span>`;
      else if (s.type === 'bool') ctl = `<button type="button" class="sw ${s.value ? 'on' : ''}" data-set="${esc(s.key)}" data-type="bool"></button>`;
      else ctl = `<input class="inp" data-set="${esc(s.key)}" data-type="${esc(s.type)}" value="${esc(s.value)}" inputmode="${s.type === 'str' ? 'text' : 'decimal'}" />`;
      const src = s.source === 'default' ? '' : ` · ${s.source === 'prefs' ? 'değiştirildi' : s.source}`;
      return `<div class="row"><div class="k">${esc(s.key)}<small>${esc(s.help || '')}${esc(src)}</small></div>${ctl}</div>`;
    }).join('') || '<div class="row"><div class="k">Eşleşen ayar yok</div></div>';
  }

  async function refresh() {
    try { renderOverview(await getJson('/api/admin/overview')); }
    catch (e) { $('adStatus').querySelector('.body').textContent = 'Durum alınamadı: ' + e.message; }
  }
  async function loadSettings() {
    try { settings = await getJson('/api/admin/settings'); renderSettings(); }
    catch (e) { $('adSettings').textContent = 'Ayarlar alınamadı: ' + e.message; }
  }

  async function setSetting(key, value) {
    const r = await postJson('/api/admin/setting', { key, value });
    if (r.ok) {
      toast('Kaydedildi');
      const s = settings.find((x) => x.key === key);
      if (s) { s.value = r.detail.value; s.source = 'prefs'; }
    } else toast(r.detail || 'Kaydedilemedi');
    renderSettings();
  }

  el.addEventListener('click', async (e) => {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.dataset.day) {
      dayKey = t.dataset.day; dayData = null;
      $('adDay').querySelectorAll('[data-day]').forEach((b) => b.classList.toggle('on', b.dataset.day === dayKey));
      loadDay();
      return;
    }
    if (t.dataset.rate) { rateDay(t.dataset.rate); return; }
    if (t.dataset.mark) { markLine(Number(t.dataset.li), t.dataset.mark); return; }
    if (t.dataset.noteli) { const i = Number(t.dataset.noteli); noteFor = noteFor === i ? -1 : i; renderLines(); return; }
    if (t.id === 'adLinesRefresh') { loadLines(); return; }
    if (t.id === 'adRefresh') { refresh(); loadSettings(); return; }
    if (t.id === 'adNudge') { await act({ action: 'nudge' }, 'Dürtüldü; birkaç saniye içinde kendisi bakar'); setTimeout(refresh, 4000); return; }
    if (t.id === 'adPersonaSave') { savePersona(); return; }
    if (t.id === 'adKeySave') {
      const v = $('adKey').value.trim();
      if (!v) { toast('Anahtarı yapıştır'); return; }
      try {
        const r = await postJson('/api/admin/secret', { name: 'ANTHROPIC_API_KEY', value: v });
        toast(r.ok ? 'Anahtar kaydedildi' : (r.detail || 'Kaydedilemedi'));
        if (r.ok) { $('adKey').value = ''; refresh(); }
      } catch { toast('Bağlantı hatası'); }
      return;
    }
    if (t.dataset.brain) {
      try { const r = await postJson('/api/admin/brain', { brain: ($('adBrainVal')?.value || '').trim() }); toast(r.detail || (r.ok ? 'Tamam' : 'Olmadı')); if (r.ok) setTimeout(refresh, 300); }
      catch { toast('Bağlantı hatası'); }
      return;
    }
    if (t.id === 'adRestart') {
      if (!t.dataset.sure) { t.dataset.sure = '1'; t.textContent = 'Emin misin? Tekrar bas'; setTimeout(() => { delete t.dataset.sure; t.textContent = "Lucy'yi yeniden başlat"; }, 4000); return; }
      try { const r = await postJson('/api/admin/restart', {}); toast(r.detail || 'Yeniden başlıyor'); }
      catch { toast('Bağlantı hatası'); }
      return;
    }
    if (t.id === 'adPersonaReset') { renderPersona(); toast('Kayıtlı hâline döndü'); return; }
    if (t.dataset.pb) { personaKey = t.dataset.pb; renderPersona(); return; }
    if (t.id === 'adAll') { showAll = !showAll; t.textContent = showAll ? 'Düzenlenebilir' : 'Tümü'; renderSettings(); return; }
    if (t.id === 'adStop') { act({ action: 'stop' }, 'Durduruldu'); return; }
    if (t.id === 'adBodyState') { const r = await act({ action: 'state' }, 'Alındı'); if (r) show(r.detail); return; }
    if (t.id === 'adSayBtn') {
      const v = $('adSay').value.trim();
      if (v) { await act({ action: 'say', text: v }, 'Söylüyor'); $('adSay').value = ''; }
      return;
    }
    if (t.dataset.g) { act({ action: 'gesture', name: t.dataset.g }, 'Hareket gönderildi'); return; }
    if (t.dataset.mode) {
      const on = !t.classList.contains('on');
      t.classList.toggle('on', on);
      try { await postJson('/api/lucy/mode', { modes: { [t.dataset.mode]: on } }); toast('Mod güncellendi'); refresh(); }
      catch { toast('Bağlantı hatası'); }
      return;
    }
    if (t.dataset.qh) {
      const on = !t.classList.contains('on');
      t.classList.toggle('on', on);
      try { await postJson('/api/lucy/mode', { quiet_hours: { enabled: on } }); toast('Güncellendi'); }
      catch { toast('Bağlantı hatası'); }
      return;
    }
    if (t.dataset.set && t.dataset.type === 'bool') setSetting(t.dataset.set, !t.classList.contains('on'));
  });
  el.addEventListener('toggle', (e) => {
    const t = e.target;
    if (t.dataset && t.dataset.sec) { if (t.open) openSec.add(t.dataset.sec); else openSec.delete(t.dataset.sec); }
  }, true);
  el.addEventListener('change', (e) => {
    const t = e.target;
    if (t.dataset && t.dataset.set && t.dataset.type !== 'bool') setSetting(t.dataset.set, t.value);
  });
  el.addEventListener('input', (e) => { if (e.target.id === 'adFilter') { filter = e.target.value; renderSettings(); } });
  el.addEventListener('keydown', (e) => { if (e.target.id === 'adSay' && e.key === 'Enter') $('adSayBtn').click(); });

  return {
    open() { refresh(); loadLines(); if (!dayData) loadDay(); if (!settings.length) loadSettings(); if (!personaBlocks.length) loadPersona(); clearInterval(timer); timer = setInterval(refresh, 5000); void av; },
    close() { clearInterval(timer); timer = null; },
  };
}
