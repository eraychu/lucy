# C5 — Beden: Lucy saat ve kelime yüzünden değil, içinden geldiği için hareket eder (kısa tasarım)

> Tarih: 2026-11-20.
> Çatı: ADR-044 (canlılık) C5 dilimi, ADR-043 (anlayarak çalışır), ADR-048 (dürtü motoru + zemin), ADR-038 (kilitli
> çekirdek A/B), onaylı plan `harmonic-plotting-naur.md` §2.3 ("hareket (gezinme, oturma, yer seçme)", "jest" kanalları),
> §2.4 (jest 20/600 sn, gezinme 140 px + sabit yön, arayüz 12–20 sn satırları) ve §3 C5.
> Boşluklar: vision-gaps B11 (⛔), B12 (❌), B15 (⛔) + C6 (tavır → beden; C3 hafif jestle başlattı).
> Planlı ADR: ADR-052 (C3 = ADR-050, C4 = ADR-051, C6 = ADR-053; yazılırken sıradaki boş numara denetlenir).
> **Eray'ın talimatı (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap". Aşağıdaki K-kararları o yetkiyle
> Claude'undur, ADR-052'de geri alınabilir yazılır. Yalnız Eray'ın verebileceği kararlar en sonda, varsayılanlarıyla.

## Amaç ve neden
- Lucy'nin bedeni iç durumundan hareket eder: sevinince kıpırdanır, sıkılınca etrafa bakar ya da gezinir, yorulunca
  bir pencerenin kenarına oturur, küsünce uzaklaşır, merak edince Eray'ın baktığı pencerenin yanına gelir; canı
  isteyince kendi kalkar.
- Bugün beden saat, sabit adım ve kelime listesiyle yönetiliyor:
  - `core/mind/gesture.py:62-63`: iki jest arası en az 20 sn, abartılı hareket 600 sn'de bir;
  - `core/mind/gesture.py:44-60,106-111`: Eray'ın isteği `REQUEST_WORDS` kelime kalıbıyla, "özür" `APOLOGY_RE` ile
    okunuyor (ADR-043'e aykırı);
  - `body/locomotion.py:213-214` + `body/bridge.py:88`: gezinme hedefsiz; sabit yön ağırlıkları `[34,34,16,16]`, her
    seferinde `WALK_STEP_PX × 20` = 140 px;
  - kendiliğinden oturma yolu yok; duruş otoritesi (`core/posture/machine.py:89-98`) Lucy'nin kendi kalkmasına izin
    vermiyor (otomatik kaynak oturuşta "standing" reddedilir, kenardan yalnız kullanıcı ya da fizik kaldırır);
  - `frontend/js/vrm/idleChoreography.js:49`: boşta mikro davranış `12 + rastgele 8` sn saatiyle, 4 seçenekten rastgele;
  - `core/lucy_presence.py:18-46` `_ACTIONS` / `dispatch_action`: canlı çağıranı olmayan beden komutu kelime kalıbı.
- Beden de kendiliğinden davranıştır: saat, kota, sayaç ve kelime listesi yazılmaz (ADR-044, ADR-043).

## Hedefler / hedef olmayanlar / karşı hedefler
- **Hedef:**
  - `jest` ve `hareket` dürtü kanalları (beden kanalları; zemine tabi değil);
  - jestin duygu yoğunluğundan doğması; önerinin anlamı modelden, uygulanıp uygulanmaması dürtüden;
  - Eray'ın istediği hareketin Anlama'dan okunması (`REQUEST_WORDS`, `APOLOGY_RE`, `dispatch_action` kalkar);
  - hedefli gezinme: gidilecek yerin seçimi (Eray'ın odaklandığı pencerenin yanı, oturulacak kenar, uzaklaşma, keşif,
    yaklaşma/uzaklaşma derinliği, yerinde kalma);
  - kendiliğinden oturma (yere ya da pencere kenarına) ve kendiliğinden kalkma;
  - beden yorgunluğu (doğal fren, sayaç değil);
  - boşta mikro davranışların backend'den, durumdan seçilmesi (olaylar backend'de; çizimi son dilimde, A grubu).
- **Hedef değil:**
  - yeni animasyon klibi, yeni frontend davranışı ya da fizik ayarı;
  - tırmanma/zıplama animasyonu (pencere kenarına çıkış bugünkü `_sit_on_window` taşımasıyla);
  - göz kırpma ve nefesin kendisi (fizyolojik ritim rastgele kalır; durumdan etkilenmesi son dilimde, isteğe bağlı);
  - tavır → yüz/ses eşlemesi (C3 Task 7'de yapıldı; burada yalnız jest sıklığının saatten dürtüye geçmesi).
- **Karşı hedefler:**
  - "N sn'de bir jest", "10 dk'da bir abartılı hareket", "N px adım", sabit yön oranı, "N kez kalkma hakkı";
  - Eray'ın sözünü kelimeyle okuyan yeni kalıp (ADR-043);
  - ikinci duruş otoritesi; frontend'in poz ya da zaman kararı vermesi;
  - Eray'ın "yerinde dur" kuralını, poz kilidini ya da kendi oturttuğu duruşu Lucy'nin kendiliğinden bozması;
  - görüşmede, tutulurken/düşerken, sürüklenirken kendiliğinden hareket;
  - A grubu frontend dosyasının Eray'ın canlı görsel kontrolü olmadan etkin hâle gelmesi.

## Yaklaşım (seçilen)

### 1. Body channels (`core/mind/urges.py` — CT1 + Y1 aligned)
- `hareket` and `SESSIZ_KANALLAR` ALREADY exist from CT1 (`urges.py:40`, `{"hareket"}`); C4 adds `"merak"`; C5 appends
  ONLY `"jest"` → `SESSIZ_KANALLAR = frozenset({"hareket", "merak", "jest"})`. Do **not** re-add `hareket`.
- **K1 (Claude ruling):** body channels are not bound by the conversational floor (`should_fire` ignores floor,
  `try_claim` raises `ValueError`, `floor_blocks` speech average unchanged). Roaming manners while Eray speaks are
  handled by `body_receptivity` (`dinleme_payi`), not the speech floor.
- **Daily drift sequence preserved:** Y1 moved `yasam` to its own `_yasam` drift stream; `_compute` computes new `jest`
  values AT THE VERY END so all existing golden values stay identical.

### 2. Gesture urge (`core/mind/gesture.py`)
- **Sources** (all via `initiative.feed_event("jest", …)` — single writer): `affect.changed`, `will.stance`,
  `initiative.note_interest`, attitude via affect events, and model suggestion `[anim: …]` (`besleme.jest_oneri`).
- **K2:** meaning from model, execution from urge (`allows_gesture(ctx)`). Fixed `MIN_GAP_SEC` (20 s), `DRAMATIC_GAP_SEC`
  (600 s), `REQUEST_WORDS`, and `APOLOGY_RE` are **deleted directly** (no `canlilik.v1` legacy path — P5). Dramatic
  moves increase `motion.beden_yorgunlugu`.
- **Variety:** `"no identical gesture back-to-back"` stays (repetition ban, not a counter).
- **Explicit Eray request** (`WHY_REQUESTED`): from Understanding (`hizli[ad=="beden"]` and `durum_degisikligi`
  `otur`/`uzan`/`kalk`) via `gesture.requested_from(anlam)`. No schema bump needed (**schema v10/v11 already sufficient**,
  P9).
- **Standalone idle gestures & `beden_mikro`:** routed as Y1 arbiter options (`ifade:<jest>` / idle micro, gated by Y1.5
  `tur="ifade"` presence/meeting check), NOT an independent timer/roll outside the arbiter; accompanying gestures
  (`[anim]`, emotion events) stay via `allows_gesture`.
- **Dead keyword path deleted:** `core/lucy_presence._ACTIONS` + `dispatch_action` deleted (`_ANIM_MAP` kept as format
  mapping).

### 3. Duruş otoritesi: Lucy kendi kalkabilir (`core/posture/*`, B grubu)
- **K3: yeni kaynak `"self"`** — Lucy'nin kendi kararı (hareket dürtüsünden). Öncelik `auto` ile `rule` arasında
  (`speech < auto < self < rule < physical < user`; `PRIORITY` yeniden numaralanır, sayısal kullanım önce denetlenir).
- **Makine oturuşun kaynağını hatırlar:** `entered_source` (oturuşa hangi kaynakla girildi). Kurallar (yalnız `self`
  için yeni; diğer kaynakların bütün kuralları aynen):
  - `self` oturabilir: `standing` → `sitting` (yere), ve kabuk aracılığıyla `ledge_sitting` (kenara; §6).
  - `self` kalkabilir: oturuştan (`sitting`, `lying_side`, `ledge_sitting`) `standing`'e — **yalnız** oturuşa
    `self`, `auto` ya da `physical` (bırakılıp kenara düşme) ile girildiyse.
  - `self` **kalkamaz**: oturuşa `user` ile girildiyse (Eray oturttu — E1), poz kilitliyse (Eray'ın kuralı),
    `sleeping` ya da `sulking` duruşundaysa (o duruşların kendi otoriteleri var), fiziksel akış sürüyorsa.
  - `auto` için bugünkü "otururken otomatik kalkma reddedilir" kuralı aynen kalır (C3 ve diğer otomatik kaynaklar
    değişmez).
- **Kenardan iniş:** Lucy kenardan kendi kalkınca "atlayıp iner": `_leave_ledge(restore=True)` + `_start_drop(allow_ledge
  =False)`; iniş var olan fiziksel akışla (`falling → landing → standing`). Yeni fizik yok.

### 4. Movement urge & receptivity (extending CT1 `core/mind/body_urge.py` & `initiative.py`)
- CT1 already built `core/mind/body_urge.py` and `initiative.body_receptivity` for `hareket`. C5 extends them (does
  **not** recreate) with `jest` receptivity and additional movement feeds (emotion liveliness, `kus_level`, focus-window
  curiosity, stillness, fatigue).
- Body intents are chosen by the Y1 arbiter (not independent dice in `initiative.tick`), consuming Y1.5's
  `Fiil.bilesenler` / `arbiter.register` hook and `tur="ifade"` presence/meeting gate (`arbiter._kapi`).

### 5. Body fatigue (`core/mind/motion.py`, single writer — NO `choose_intent`)
- **Body fatigue** (`beden_yorgunlugu`, 0..1): walking and dramatic gestures raise it; sitting/lying decays it faster.
  **Y1.5 separation (fixes `Durum.yorgunluk` collision):** `motion.beden_yorgunlugu` feeds Y1.5's dedicated
  `Durum.beden_yorgunlugu`, NEVER `Durum.yorgunluk` (which is `speech_fatigue` in Y1), so walking fatigue never couples
  to silence (`_reklam_hic`). Enters consciousness as a number-free feeling phrase.
- **`choose_intent` and `ic_dunya.hareket.niyet` are NOT written:** intent selection lives in Y1 arbiter body verbs
  (`core/mind/body_fiils.py`; see Y1 addendum item 3).

### 6. Multi-monitor destination resolution & shell (extending CT1 `body/destinations.py`, P8)
- **K4:** intent in backend, geometry in shell.
- **Extend CT1's multi-monitor `body/destinations.py` (do NOT replace with single-screen):** preserve CT1's multi-monitor
  signature `resolve(niyet, pet, monitors, windows, rng, tercih=None)` and `mark_empty(monitors, windows)` (`bos_ekran_tercihi`
  weighting). Extend `NIYETLER` to all C5 intents (`kesif`, `odak_yani`, `kenar_otur`, `yere_otur`, `uzaklas`, `yaklas`,
  `geri_cekil`, `kose`, `orta`, `imlec`, `sark:<hwnd>`): never cover the active window, never leave screen bounds,
  exclude active window from spontaneous `kenar_otur` (E2).
- **CT1 `ADR-057` C5 handoffs (L2195–2199) + Open Decision 21:**
  - *Cross-monitor vertical floor (`walk_target`):* `walk_target` carries target monitor `floor_y` alongside `x`,
    `depth`, `then`, and `source="self"` so crossing onto a vertical/different-height monitor targets that monitor's
    floor cleanly. Delete the 140 px `walk_dir` spontaneous path and `[34, 34, 16, 16]` weights directly.
  - *Mixed-DPI ledge fix:* remove the single-DPI assumption in `body/ledge.py` `_ledge_logical` so window ledge targets
    resolve accurately across mixed-DPI monitors.
  - *Open Decision 21:* `_tick_sitting` activity-window re-sit is scoped strictly to Lucy's own activity window when she
    is watching/working (preserving existing contract on all other windows).
- **Arrival & Y1.5 non-reflection closure:** `_pump_moves` (Group B) calls `self._on_walk_arrived()` on arrival;
  `then` executes `sit_ledge:<hwnd>` / `sit` / `sark+takil` (with **mandatory conversational floor re-check + VoiceGate**
  before any speech — P8). Arrival reports to Y1.5 `arbiter.bitti` marked as a short walk (no LLM `life_review`
  reflection triggered on walk arrivals). Rejected posture never marks `"moved"` (single authority).

### 7. Boşta mikro davranış — backend olayları (B15)
- `jest` dürtüsü Lucy boştayken (overlay `idle`, konuşmuyor, aksiyon oynamıyor) ateşlenince küçük bir mikro davranış
  da seçebilir: `etrafa_bak` (sıkılma/merak), `agirlik_degistir` (huzursuzluk, uzun süre ayakta), `ic_cek`
  (yorgunluk, burukluk), `gulumse` (keyif). Seçim duygudan ve beden durumundan; rastgelelik yalnız eşit uygun
  seçenekler arasında.
- Backend olayı: `jarvis_bridge.send_idle_micro(tur)` → `{"type": "beden_mikro", "tur": …}`. **Yalnız**
  `beden.arayuz_bosta` bayrağı açıkken gönderilir; kapalıyken frontend bugünkü 12–20 sn saatiyle çalışır (çift
  davranış olmaz).
- Frontend tarafı (A grubu `idleChoreography.js`) **ayrı son dilimdir** (§Son dilim), Eray'ın canlı görsel kontrolü
  olmadan etkinleşmez.

### Deferred to Animation stage (post-Live-Test-2) — frontend Group A (P8)
- Per Eray 2026-11-20 night (`ERAY_VIZYON_VE_KARARLAR.md:§5`: `"Visual/physics review ... left to the animation stage;
  Next big job: animation — after full test + backup + live test 2"`), ALL Locked Group A JS edits
  (`frontend/js/vrm/idleChoreography.js`, `avatar.js`, `gazeController.js`, reflex/bakisla/cursor-gaze rendering) are
  **deferred to the post-Live-Test-2 Animation stage** and do NOT block Step 5.
- C5 delivers the backend events (`beden_mikro`, `refleks`) behind default-OFF Group A safety flags
  (`beden.arayuz_bosta=False`, `beden.refleks=False`); frontend stays untouched during C5.

## Büyük iş şablonu (CLAUDE.md)
- **Okur:** `urges` (dürtüler, zemin), `soul/mood` (duygu eksenleri, `kus_level`), `will.active_stance`, `rapport.tilt`,
  `presence`, `initiative` etkinliği ve sıkılması, `core/posture` (duruş, kilit), `state_manager.can("roam")`, Anlama
  (`hizli`, `durum_degisikligi`), kabukta pencere geometrisi (`pet_windows`).
- **Yazar:** `urges` (`jest`, `hareket` — yalnız `initiative` üstünden), `motion` (beden yorgunluğu, son niyet),
  `core/posture` (yalnız `gate` üstünden, kaynak `self`), kabuk komut kuyruğu, hareket günlüğü. Yeni kalıcı dosya yok.
- **Flags (P5, Eray 2026-11-21):** `canlilik.v1` no longer exists (no flag-off fallback or twin tests). Only Group A
  visual safety flags remain default **OFF** (`beden.arayuz_bosta=False`, `beden.refleks=False`).
- **Olaylar:** `beden_mikro` (frontend mesajı, yeni); `POSTURE_CHANGED` var olan sözleşmeyle (`source="self"` yeni
  değer); yeni bus olayı yok.
- **Risk katmanı:** R0 (yerel beden davranışı). G-SEC kapsamı dışında: Eray'a tepki ve kendiliğinden jest/hareket
  refleks inisiyatiftir (ADR-013, plan §3 G-SEC notu).
- **Test / geri alma:** seeded sim reusing `tools/life_sim.py` + unit + fake-Qt shell tests (no `JARVIS_CANLILIK_V1=0`
  run); `beden.arayuz_bosta=False` and `beden.refleks=False` keep frontend untouched until Animation stage.
- **ADR-035/036 soruları:**
  - **Gerçek dünyada yeni ne yapar:** Lucy kendi kendine bir pencerenin kenarına oturur, sıkılınca iner ve gezinir,
    küsünce uzaklaşır, merak edince Eray'ın baktığı pencerenin yanına gelir; heyecanlıyken arka arkaya jest yapar,
    durgunken dakikalarca kıpırdamaz.
  - **Yalnız altyapı mı:** hayır; ekranda doğrudan görünür davranış.
  - **Daha sade yol:** var olan dürtü motoru, duruş otoritesi, kenar oturma ve pencere listesi yeniden kullanılır; tek
    yeni saf modül (`motion`) ve tek saf geometri modülü (`destinations`).
  - **Eray'ın deneyimi:** gezinme amaçlı ve tahmin edilemez; oturma/kalkma kendiliğinden; "dans ederek anlat"
    anlaşılır; "yerinde dur" ve kendi oturtması bozulmaz.
  - **Kısıtlama:** yeni kısıtlama yok; kalanlar Eray'ın kuralı (`yerinde dur`, poz kilidi, kendi oturttuğu duruş),
    görüşme ve fiziksel akış güvenliği.

## Kalan sayılar (ADR-044'e uygun)
- **İç dünyanın doğal akışı** (`config/persona.yaml` → `ic_dunya:`, günlük kaymalı, huy ayarı değil):
  - `kanallar.jest`, `kanallar.hareket` `{tau_sn, k, kismi_tuketim, zemin_esigi}` (`zemin_esigi` okunmaz; biçim birliği);
  - `besleme {jest_duygu, jest_oneri, jest_ilginc, hareket_sikilma, hareket_kus, hareket_merak, hareket_durgunluk}`;
  - `jest {gorgu: {etkinlik: pay}, dinleme_payi, dramatik_uyum}`;
  - `hareket {gorgu: {etkinlik: pay}, dinleme_payi, yorgunluk_artis_yurume, yorgunluk_artis_dramatik,
    yorgunluk_tau_sn, dinlenme_tau_sn, niyet: {niyet: {taban, etkiler}}}`.
- **Mühendislik:** yürüme hızı `WALK_STEP_PX`, `WALK_TICK_MS`, emniyet kemeri (300 ms hareketsizlik), kenar
  toleransları ve histerezis, `LANDING_SEC`, kenar yeniden oturma soğuması (`LEDGE_RESIT_COOLDOWN_SEC`: fiziksel
  titreme koruması, davranış kotası değil).
- **Güvenlik:** fiziksel akış önceliği, kaçak döngü sigortası (LLM; beden LLM çağırmaz).

## Flags and rollback (updated per Eray 2026-11-21)
- `canlilik.v1` was deleted in the 2026-11-21 cleanup. Delete `MIN_GAP_SEC` (20), `DRAMATIC_GAP_SEC` (600),
  `REQUEST_WORDS`, `APOLOGY_RE`, `idle_fidget`, trigger-only `roam`/`fidget`, 140 px spontaneous `walk_dir`,
  `[34, 34, 16, 16]`, and dead `dispatch_action`/`_ACTIONS` directly — zero flag-off twin tests (P5).
- Group A visual safety flags `beden.arayuz_bosta` and `beden.refleks` stay default **OFF** until the post-Live-Test-2
  Animation stage.

## Verification
- **Seeded simulation** (reuses `tools/life_sim.py`; `tools/body_sim.py` adds body-metric wrappers/assertions only,
  never duplicating the sim loop — 8 seeds):
  - no fixed floor on gesture gaps; CV > 0.5; calm mood has ≥ 10 min gesture-free windows;
  - repeated dramatic moves increase fatigue and lower subsequent movement probability;
  - fatigue favors sitting; sulking favors moving away; curiosity favors `odak_yani`; no collapse to a single verb;
  - meeting / grabbed / falling / `"yerinde dur"` → 0 movement; `away` → 0 gestures & 0 `tur="ifade"` (`bakisla`);
  - `user`-seated → 0 self-standing for 30 min; `self`-seated → stands up naturally.
- **Unit:** body channels silent + drift sequence intact; posture `self` decision table; `requested_from(anlam)`;
  multi-monitor `destinations.resolve` (never covers active window, no out-of-bounds target, excludes active window from
  spontaneous ledge); vertical-monitor `floor_y` + mixed-DPI `_ledge_logical`; `sark`+`takil` floor re-check on arrival;
  non-reflection `arbiter.bitti` on walk arrival.
- **Source audit:** zero occurrences of `MIN_GAP_SEC`, `DRAMATIC_GAP_SEC`, `REQUEST_WORDS`, `APOLOGY_RE`,
  `weights=[34, 34, 16, 16]`, `WALK_STEP_PX * 20`, `dispatch_action`, `_ACTIONS`, `choose_intent`.
- **Understanding (P9 budget rule):** add body cases to `tools/understand_cases.py` and run offline
  `tests/understanding_test.py` only (schema stays v10/v11; defer `understand_eval --live` to single budget-capped
  end run / Claude key switch).
- **General:** single `python tests/run_all.py` + `python tools/lint.py` + `python tools/pet_qt_smoke.py` (no
  `JARVIS_CANLILIK_V1=0` run; Group B touches get written live-check items; Group A untouched until Animation stage).

## Claude kararları (özet; ADR-052'de geri alınabilir)
- **K1:** `jest` ve `hareket` beden kanallarıdır, zemine tabi değildir; Eray konuşurken gezinme alıcılıkla kısılır.
- **K2:** jestin anlamı modelin önerisinden, uygulanması dürtüden; `APOLOGY_RE` ve sabit aralıklar kalkar.
- **K3:** duruş otoritesine `self` kaynağı + oturuşun giriş kaynağı; Lucy kendi oturduğu (ya da fizikle düştüğü)
  yerden kalkar, Eray'ın oturttuğu yerden kalkmaz.
- **K4:** niyet backend'de (`motion`), geometri kabukta (`destinations`); kenardan kendi inişi fiziksel düşüşle.
- **K5:** beden yorgunluğu `motion`'un fiziksel durumudur (duygu deposuna kopya yok); bilinçte yalnız his sözü.
- **K6:** `lucy_presence.dispatch_action` / `_ACTIONS` ölü kelime yolu silinir; `_ANIM_MAP` (Lucy'nin kendi
  etiketinin biçim çevirisi) kalır.
- **K7:** arayüz dilimi `beden.arayuz_bosta` arkasında, varsayılan kapalı; Eray'ın canlı görsel kontrolü olmadan
  açılmaz ve birleştirilmez.

## Yalnız Eray'ın verebileceği kararlar (varsayılanla ilerlenir)
- **E1:** "Sen Lucy'ye 'otur' dediğinde, bir süre sonra canı sıkılınca kendi kalkabilsin mi, yoksa sen 'kalk' diyene
  kadar otursun mu?"
  - **Varsayılan: sen 'kalk' diyene ya da onu tutup kaldırana kadar oturur.** İsteğin bir ricadır; Lucy tutar.
- **E2:** "Lucy o an çalıştığın pencerenin üst kenarına oturabilsin mi (başlık çubuğunun bir kısmını örtebilir)?"
  - **Varsayılan: hayır.** Kendiliğinden oturmada aktif pencere aday olmaz; yanına gelir ya da başka bir pencereye
    oturur. (Senin "pencereye otur" komutun bugünkü gibi aktif pencereyi seçer.)
- **E3:** "Tam ekran oyun ya da videoda Lucy hiç yürümesin mi, yoksa nadiren de olsa gezinebilsin mi?"
  - **Varsayılan: tam ekran oyun/videoda görgü payı çok düşük** (pratikte gezinmez); yerinde hafif jest serbest.
    "Hiç" istersen bu bir rica olarak verilebilir ("video izlerken gezinme").
- **E4:** "Arayüzdeki boşta hareketlerin (etrafa bakma, ağırlık değiştirme, iç çekme, gülümseme) backend'den gelmesini
  canlı görsel kontrolle sen mi açacaksın?"
  - **Varsayılan: evet, sen açarsın;** o güne kadar `beden.arayuz_bosta` kapalı ve frontend bugünkü gibi.

## Y1 sonrası değişiklik (2026-11-21; Y1 Yaşam motoru / ADR-058 ile uyum)

> Kaynak: `docs/superpowers/specs/2026-11-21-y1-yasam-motoru-design.md`. Bu bölüm yukarıdaki tasarımın üstünde geçerlidir;
> çelişkide bu bölüm kazanır. Kararlar Eray'ın "tam yetki" talimatıyla Claude'undur; her birinin maliyeti yazılıdır.

1. **Sıra ve eski yol.** C5, Y1 ve C4'ten sonra gelir. `canlilik.v1` yoktur: "Bayrak ve geri alma"daki eski yol (`MIN_GAP_SEC`
   20, `DRAMATIC_GAP_SEC` 600, `REQUEST_WORDS`/`APOLOGY_RE`, `idle_fidget`, tetik güdümlü `roam`/`fidget`, 140 px
   `walk_dir` ve yön ağırlıkları) korunmaz, silinir; bayrak-kapalı ikiz test yazılmaz. **Kalan iki bayrak eski yol değil,
   A grubu görsel işin sigortasıdır:** `beden.arayuz_bosta` (var olan) ve yeni `beden.refleks`; ikisi de varsayılan kapalı,
   Eray'ın canlı görsel kontrolüyle açılır.
2. **CT1'in getirdikleri yeniden eklenmez.** `hareket` kanalı (sessiz), `initiative.body_receptivity`, `core/mind/body_urge.py`,
   `body/destinations.py` (`kesif`), kabukta `roam` → `_roam_to` zaten var. C5 bunları genişletir: kanallara yalnız `jest`
   eklenir → `SESSIZ_KANALLAR = {"hareket", "merak", "jest"}`.
3. **Intent selection moves to Y1 arbiter (using Y1.5 contract hooks):** `motion.choose_intent` and
   `ic_dunya.hareket.niyet` are **NOT written**. Body verbs register via Y1.5's `Fiil.bilesenler` hook /
   `arbiter.register` advertiser (so custom components `eray_odak`, `eray_oyalanma`, `yer_uyumsuzlugu`, `kusluk`,
   `bakisla` vs `konus:yorum` score cleanly; `tur="ifade"` is gated in Y1.5 `arbiter._kapi` against `away`/meetings).
   `core/mind/motion.py` holds ONLY `beden_yorgunlugu` (single writer) feeding Y1.5 **`Durum.beden_yorgunlugu`**
   (distinct from `Durum.yorgunluk` = `speech_fatigue`, so walking fatigue never couples to silence).

   | Fiil (niyet) | Tetik | Başlıca bileşenler | Sürer | Not |
   |---|---|---|---|---|
   | `gez` (`kesif`) | `hareket` | istek, görgü, boş alan (katkı) | hayır | Y1'de var; C5 varış doğrulaması ekler |
   | `odak_yani` | `hareket`, `merak` | istek, görgü, merak/yakınlık | hayır | aktif pencereyi örtmez |
   | `otur` (`kenar_otur`), `yere_otur` | `hareket` | yorgunluk, sevgi (`pencere_kenarinda_oturmak`) | evet | aktif pencere aday değil (E2) |
   | `kalk` | `hareket` | huzursuzluk (oturma süresince doyma) | hayır | yalnız `self`/`auto`/`physical` girişte (K3) |
   | `uzaklas`, `geri_cekil` | `hareket`, olay `duygu` | küslük, öfke | hayır | C3 küslüğü bedende |
   | `yaklas` | `hareket`, `seslenme` | yakınlık, ilgi isteği | hayır | |
   | `kose` | `hareket`, olay `eray_odaklandi` | `eray_odak`, `yer_uyumsuzlugu`, görgü | evet | Eray odaklıyken köşeye çekilip sessizce izler |
   | `orta` | `seslenme`, `hareket`, olay `eray_oyalaniyor` | `eray_oyalanma`, ilgi isteği, sevgi | hayır | Eray sıkılınca ortaya gelir |
   | `kovala` (imleç) | `hareket`, `seslenme` | oyunbazlık, sıkılma, `eray_oyalanma`, sevgi (`imleci_kovalamak`) | evet | Eray çalışırken uygun değil (E7) |
   | `sark` (+ `takil` composite) | `seslenme` | oyunbazlık, `eray_oyalanma` | hayır | body first; on arrival MUST re-check conversational floor (`ADR-044`) & VoiceGate (never speak over Eray); unavailable without clip (E6) |
   | `bakisla` (eyebrow/glance) | `yorum`, `seslenme` | low speech receptivity, light moment | hayır | `tur="ifade"` (Y1.5 presence/meeting gate); competes with speech (§8C.9) |
   | `ifade:<jest>` (standalone gesture/micro) | `jest` | emotion intensity, `duygu_uyumu` | hayır | `tur="ifade"` (Y1.5 gate); accompanying gestures (`[anim]`, emotion events) stay on `allows_gesture` |

   - `eray_odak` (0 token): etkinlik `oyun`/`odaklı_iş` + kesintisiz girdi; `eray_oyalanma`: sık pencere geçişi
     (`omni_watch` başlık geçmişi), uzun girdisiz bekleyiş, aynı sayfada dolanma — biçimsel sinyaller, kelime yok.
     `initiative` bu durumların başlangıcını hakem kuyruğuna olay olarak bildirir (`eray_odaklandi`, `eray_oyalaniyor`).
   - **Maliyet yanlışsa:** beden seçimleri sözle aynı karara girdiği için Lucy bazen konuşmak yerine yer değiştirir; bu
     istenen davranıştır (vizyon §8C.7, §8C.9); ölçüm Y1 benzetiminin söz tabanıyla yapılır.
4. **Place summary & multi-monitor geometry (P8):** new `body/place_state.py` (single writer: shell bridge):
   `{monitor, odak_ustu, odak_mesafe, imlec_mesafe, kenarda, koseye_yakin, oturuyor, yuruyor}`. Shell sends it on move
   end and active-window change. Geometry stays in shell (K4): extend CT1's multi-monitor `destinations.resolve`
   (preserving `monitors: list[dict]` and `mark_empty`) with `kose`, `orta`, `odak_yani`, `uzaklas`, `imlec`,
   `sark:<hwnd>`, plus vertical-monitor `floor_y` in `walk_target` and mixed-DPI `_ledge_logical` fix (`ADR-057`).
5. **Arrival & Y1.5 non-reflection closure:** `walk_target` + `_on_walk_arrived` notifies Y1.5 `arbiter.bitti(secim_id,
   ..., yansima=False)` so short walk arrivals update outcome to `yapildi` without triggering LLM `life_review` calls;
   rejected sitting never counts as seated. Ongoing body verbs (`otur`, `kose`, `kovala`) end naturally by momentum/
   satiation.
6. **0 token refleks katmanı (yeni; hakemin ALTINDA, karar değil — vizyon §8C.6).**
   - Yeni `perception/reflex.py` (tek yazar: refleks durumu ve alışma). Girdiler:
     - ani fare: imleç hızı/ivmesi (kabuk `_push_cursor` QCursor'u zaten yokluyor; hız köprü mesajı `refleks_girdi`);
     - parlak patlama: `frame_ring` küçük gri karelerinde ortalama parlaklık sıçraması (Omni ~1 Hz; gecikme ölçülür,
       yetmezse hafif bir parlaklık örnekleyici ayrı bir küçük dilimdir);
     - sistem sesinde patlama: `audio_ring` `onset`/`surprise` (`audio.spike` olayının ilk dinleyicisi);
     - mikrofonda ani yüksek ses: `voice/listener` seviye kancası (yalnız seviye; kayıt ve tanıma yok).
   - Tepkiler: `irkil` (üst gövde küçük sıçrama), `goz_kis` (yüz), `bas_cevir` (uyarının yönüne: imleç ya da monitör
     tarafı; mikrofon → Eray'a). Güç = uyarı gücü × (1 − alışma) × uyanıklık; uyurken, tutulurken/düşerken ve görüşmede 0.
   - **Alışma (sayaç değil):** aynı tür uyarı tekrarlandıkça tepki azalır ve kendiliğinden söner
     (`ic_dunya.refleks.{alisma_artis, alisma_tau_sn, esik_yumusakligi}`); oyunda sürekli fare sallama hızla alışılır.
   - **Beyin yalnız söz kararında:** refleks `yorum` dürtüsünü güçle besler (`besleme.refleks`) ve hakeme `refleks` olayı
     bildirir; Lucy "Ne oldu öyle?" demeyi seçerse söz modelden gelir. Refleks LLM çağırmaz, hakemden geçmez.
   - **Dürüstlük:** yalnız ölçülmüş uyarıdan; sahte irkilme yok; `system.log` `refleks` satırı ölçülen değerlerle.
   - Frontend (A grubu: `gazeController.js` baş çevirme, yüz göz kısma, üst gövde irkilme) yeni `refleks` mesajını çizer;
     **`beden.refleks` varsayılan kapalı**, Eray'ın canlı görsel kontrolü olmadan açılmaz ve birleştirilmez (Task 9 kalıbı).
   - **Maliyet yanlışsa:** 1 Hz kare ile parlaklık refleksi geç kalır (~1 sn) → yapay görünürse parlaklık girdisi kapalı
     kalır, ses ve fare refleksleri sürer.
7. **Kaş kaldırma, dönüp bakma, imleç kovalarken bakış, sarkma.** A grubu (+ gerekirse animasyon klibi). VRM ifade
   listesinde kaş için uygun ifade yoksa `bakisla`'nın kaş biçimi uygun değildir (yetenek yok = seçenek yok); dönüp bakma
   var olan bakış denetimiyle. Sarkma klibi yoksa `sark` uygun değildir ve iş animasyon aşamasına kalır (E6).
8. **Doğrulamaya ek:** Eray odaklıyken `kose` payı artar, Eray oyalanırken `orta`/`kovala` artar; Eray çalışırken `kovala`
   0; `bakisla` düşük alıcılıkta sözden sık seçilir; tek parlak patlama → tepki, aynı patlama tekrarında tepki azalır,
   uyurken/görüşmede 0; refleks yolunda LLM çağrısı 0; Y1 söz tabanı korunur (söz/saat C5 öncesinden fazla değil).
9. **Yalnız Eray'ın verebileceği kararlara ek (varsayılanla ilerlenir):**
   - **E5:** "Refleksleri (irkilme, göz kısma, baş çevirme) canlı görsel kontrolle sen mi açacaksın?" — **Varsayılan:
     evet;** o güne kadar `beden.refleks` kapalı (backend algılar ve kaydeder, beden çizmez).
   - **E6:** "Pencereden sarkmak için yeni animasyon klibi gerekirse animasyon aşamasına mı kalsın?" — **Varsayılan: evet;**
     klip yoksa seçenek görünmez.
   - **E7:** "İmleç kovalama yalnız sen boştayken ya da oyalanırken mi olsun?" — **Varsayılan: evet;** çalışırken ve
     oyunda asla.
   - **E8:** "Mikrofondaki ani yüksek sese (yalnız ses seviyesi; kayıt yok) refleks verilsin mi?" — **Varsayılan: evet.**

## Changelog 2026-11-22 (vision audit)
- **P5:** Reconciled main body in place with Y1 addendum & CT1; stripped `canlilik.v1` flag, legacy-OFF fallbacks, and
  `JARVIS_CANLILIK_V1=0` runs/twin tests (kept only Group A visual safety flags `beden.arayuz_bosta` and `beden.refleks`
  default OFF); stopped re-adding CT1's `hareket`, `body_urge.py`, `body_receptivity`; reused `tools/life_sim.py`
  instead of duplicating sim loops; routed standalone idle gestures/micro through the arbiter; enforced ADR-060 English.
- **P8:** Extended CT1's existing multi-monitor `body/destinations.py` (preserving `monitors: list[dict]` & `mark_empty`);
  added CT1 `ADR-057` C5 handoffs (vertical-monitor `floor_y` in `walk_target`, mixed-DPI `_ledge_logical` fix, Open
  Decision 21 note); deferred Group A JS (`frontend/js/**`) to post-Live-Test-2 Animation stage per Eray 2026-11-20;
  enforced conversational floor re-check (`ADR-044`) + `VoiceGate` on `sark`+`takil` arrival.
- **P9 & Y1.5 notes:** Removed `understand_eval --live` (schema stays v10/v11) and aligned body verbs with Y1.5
  (`Fiil.bilesenler`/`arbiter.register`, `tur="ifade"` gate, `Durum.beden_yorgunlugu`, non-reflection `arbiter.bitti`).
