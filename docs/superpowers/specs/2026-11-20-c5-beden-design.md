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

### 1. Beden kanalları (`core/mind/urges.py`)
- `CHANNELS` sonuna `"jest"`, `"hareket"` eklenir (C4'ün `merak`'ından sonra). Birikme, sönme, olasılıklı ateşleme ve
  tüketim matematiği aynıdır.
- **K1 (Claude kararı): beden kanalları zemine tabi değildir.** İnsan dinlerken başını sallar, konuşurken el kol
  oynatır. C4'ün `SESSIZ_KANALLAR` kümesi `{"merak", "jest", "hareket"}` olur: `should_fire` zemin kuralını
  uygulamaz, `try_claim` hata verir, `floor_blocks` kanalsız ortalama yalnız söz kanallarından (bugünkü ortalama
  değişmez). Eray konuşurken gezinmenin kabalığı zeminle değil alıcılıkla (§4) gözetilir.
- **Günlük kayma dizisi korunur:** yeni değerler `_compute`'un EN SONUNDA hesaplanır (C4 kalıbı, test edilir).

### 2. Jest dürtüsü (`core/mind/gesture.py`, bayrak açık yol)
- **Kaynaklar** (hepsi `initiative.feed_event("jest", …)` üstünden; tek yazar kuralı):
  - duygu değişimi: `affect.changed` olayının yoğunluğu (C3 bu olayı jest için ilk kez dinledi);
  - tavır: `will.stance` olayı (C3);
  - ilginç an: `initiative.note_interest` (C4 bakış sonucu) → küçük besleme;
  - birlikte gülme / Eray'ın sevgisi ya da hakareti (Anlama `tutum` → duygu olayı üstünden; ayrı kelime yolu yok);
  - **modelin önerisi:** `[anim: …]` etiketi Lucy'nin kendi niyetidir; beslemesi güçlüdür (`besleme.jest_oneri`).
- **K2: önerinin anlamı modelden, uygulanması dürtüden.** `choose(suggested, …)` öneriyi bir besleme olarak alır, sonra
  `initiative.allows_gesture(ctx)` ile `jest` dürtüsünü yuvarlar. Ateşlenirse jest oynar ve dürtü harcanır; ateşlenmezse
  jest yok (`blocked`, harcanmaz). Sabit 20 sn aralık kalkar: jest yeni yapıldıysa dürtü boşalmıştır, yeni bir duygu
  dalgası gelmezse ikinci jest olası değildir; güçlü iki an arka arkaya iki jest doğurabilir.
- **Abartılı hareket** (`DRAMATIC`): sabit 600 sn kalkar. Ateşlenen dürtünün düzeyi ve duygu yoğunluğu (oyunbazlık,
  sevinç) yüksekse abartılı öneri seçilebilir; seçim olasılığı `düzey × uyum` (uyum: duygu ailesi; kelime yok).
  Abartılı hareket beden yorgunluğunu belirgin artırır (§5); arka arkaya takla atan Lucy kısa sürede "nefes nefese"
  kalır ve bir süre sakin durur. `APOLOGY_RE` kalkar: model `[anim: bow]` dediyse eğilme Lucy'nin niyetidir; uygulanıp
  uygulanmaması yalnız dürtüden ve duruştan.
- **Çeşitlilik:** "aynı jest art arda gelmez" kuralı kalır (sayı değil, tekrar yasağı; ADR-046 sıfır yapaylık).
- **Eray'ın açık isteği** (`WHY_REQUESTED`): Anlama'dan gelir, kelimeyle değil.
  - Kaynak: o turun anlamı — `hizli` eylemlerinde `ad == "beden"` olanların `nesne`'si ve `durum_degisikligi`
    `otur`/`uzan`/`kalk` (duruş eşlemesi `POSTURE_ACTIONS`).
  - Yeni `gesture.requested_from(anlam) -> frozenset[str]`; `core/turn/speech._wrap_directives` artık `user_text` değil
    bu kümeyi alır. Hızlı yol o hareketi bu turda zaten yaptıysa (tur içi kayıt) beyin turundaki aynı öneri yinelenmez.
  - İstenen hareket dürtüden geçmez (Eray istedi; ADR-044 "Eray isteyince Lucy yapabilir"), `source="user"`.
  - Şema değişmez (v9 yeterli).
- **Boşta jest** (`idle_fidget` yerine `idle_gesture`): `initiative.tick` bayrak açık yolda tetik beklemeden `jest`
  dürtüsünü yuvarlar; ateşlenince duyguya uygun hafif jest ya da boşta mikro davranış (§7) seçilir.
- **Ölü kelime yolu:** `core/lucy_presence._ACTIONS` + `dispatch_action` silinir (canlı çağıranı yok; ADR-043).
  `_ANIM_MAP` kalır: Lucy'nin kendi etiketinin biçim çevirisidir.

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

### 4. Hareket dürtüsü ve alıcılık (`core/mind/initiative.py`)
- **Kaynaklar:** sıkılma (var olan akış), duygu canlılığı (oyunbazlık/sevinç → kıpır kıpır), küslük (`kus_level`, C3 →
  uzaklaşma isteği), merak (Eray'ın odak penceresi değişti / ilginç an → yaklaşma), uzun süre aynı yerde durma
  (kendiliğinden birikir; sıkılmanın beden yüzü), dinlenme ihtiyacı (yorgunluk → oturma).
- **Alıcılık** `body_receptivity(kind, ctx)` (`kind ∈ {"jest", "hareket"}`):
  - **0 (kesin):** etkinlik `görüşme`; duruş fiziksel akışta (`grabbed`, `falling`, `landing`) ya da sürükleniyor;
    `hareket` için `state_manager.can("roam") == False` (Eray "yerinde dur" dedi) ya da poz kilidi; `jest` için Eray yok
    (`presence.is_away()`: beden dili sosyaldir) ve Lucy uyuyor;
  - diğer: `görgü(etkinlik) × (1 + tilt) × (1 − beden_yorgunluğu) × dinleme_payı(zemin)`:
    - `görgü`: `ic_dunya.hareket.gorgu` / `ic_dunya.jest.gorgu` (Eray'ın etkinliğine göre karakter verisi; oyun ve
      odaklı işte gezinmek kabadır, boşta serbesttir — C4'ün `ilgi` tablosu kalıbı; sabit `INTERRUPTIBILITY` değil);
    - `tilt`: `rapport.tilt("hareket")` / `rapport.tilt("jest")` (ricalar; `DAVRANISLAR`'da zaten var);
    - `dinleme_payı`: zemin `eray` iken hareket için düşük (dinlerken gezinmez), jest için olduğu gibi (dinlerken baş
      sallar).
- `allows_motion(kind, ctx)` bayrak açık yolda bu alıcılıkla `urges.should_fire` yuvarlar; tek yuvarlayıcı burasıdır
  (ADR-037). `note_moved(kind, outcome)`: `moved` harcar, `stayed` (yerinde kalmayı seçti) kısmen harcar, `blocked`
  (kabuk reddetti / duruş reddetti) harcamaz.
- **`initiative.tick`** bayrak açık yolda gezinme ve kıpırdanmayı tetiğe bağlamaz; her adımda `hareket` ve `jest`
  dürtülerini yuvarlar (bugün yalnız etkinlik değişimi / sohbet bitti tetiğinde).

### 5. Niyet ve beden yorgunluğu (`core/mind/motion.py`, yeni saf modül, tek yazar)
- **Beden yorgunluğu** (`beden_yorgunlugu`, 0..1): yürüme ve abartılı jest artırır, dinlenirken (otururken, yatarken)
  daha hızlı söner. Yalnız alıcılığı ve niyet seçimini etkiler; sayaç değildir. Durumu `motion` tutar (fiziksel durum;
  duygu deposu değil). Bilinç bloğuna sayısız bir his sözüyle girer ("biraz yoruldun").
- **Niyet seçimi** `choose_intent(state, rng) -> Niyet`: hareket dürtüsü ateşlenince **ne yapmak istediğini** iç
  durumdan seçer. Niyetler: `odak_yani` (Eray'ın baktığı pencerenin yanına), `kenar_otur`, `yere_otur`, `uzaklas`,
  `kesif` (boş bir yere), `yaklas` / `geri_cekil` (derinlik), `kalk` (oturuyorsa), `yerinde` (canı istemedi).
  - Ağırlıklar her seferinde durumdan hesaplanır: `taban(niyet) × durum_etkisi(niyet, durum)`. Örnek: yorgunluk →
    oturma; küslük → uzaklaşma ve geri çekilme; merak/yakınlık → odak penceresinin yanı ve yaklaşma; sıkılma → keşif;
    otururken huzursuzluk → kalk. Taban ve etki katsayıları `ic_dunya.hareket.niyet` altında (iç dünyanın akışı,
    günlük kaymalı; sabit yön oranı değil).
  - Geçersiz niyetler önceden elenir (oturuyorsa `kenar_otur` yok; kalkamıyorsa `kalk` yok; kenar yoksa `kenar_otur`
    yok — kabuğun bildirdiği olanaklardan).
- Rastgelelik enjekte edilir (tohumlu test).

### 6. Yer seçimi ve kabuk (`body/destinations.py` yeni saf modül; `body/*` kabuk)
- **K4: niyet backend'de, geometri kabukta.** Backend yalnız niyeti söyler; somut yeri kabuk pencere geometrisinden
  çözer (pencereler, aktif pencere, ekran sınırları, Lucy'nin konumu ve derinliği kabuk sürecinde).
- `destinations.resolve(niyet, pet, windows, screen, rng) -> Hedef | None` (saf; Qt'siz test edilir):
  - `odak_yani`: aktif pencerenin (`WindowRect.active`) sağ ya da sol dış kenarının yanında, ekranda kalan taraf; aktif
    pencereyi örtmez;
  - `kenar_otur`: `pet_windows.choose_seat_window` adayları; **aktif pencere hariç** (Eray'ın çalıştığı pencerenin
    başlığını kapatmaz — E2); en yakın uygun kenar;
  - `uzaklas`: aktif pencereden ve imleçten uzak taraf;
  - `kesif`: ekranın Lucy'nin bulunmadığı bölgesinde rastgele bir x;
  - `yaklas` / `geri_cekil`: derinlik hedefi (yalnız derinlik, konum yok);
  - uygun yer yoksa `None` → `note_moved("blocked")`.
- **Yürüme hedefe:** yeni komut `{"op": "walk_target", "x": …, "depth": …, "then": "sit_ledge:<hwnd>" | "sit" | "",
  "source": "self"}`. 140 px'lik `walk_dir` hedefi bayrak açık yolda kendiliğinden gezinmede kullanılmaz (Eray'ın sesli
  "yürü" komutu bugünkü gibi kalır). Yürüme hızı (`WALK_STEP_PX` tick başına 7 px) mühendislik değeridir, değişmez.
- **Varınca:** `_pump_moves` (B grubu) hedefe varışta tek satırlık kancayla `self._on_walk_arrived()`'ı çağırır;
  kanca `then` işini yapar: `sit_ledge:<hwnd>` → `_sit_on_window(hwnd=…, source="self")`; `sit` → duruş isteği
  `sitting` / `self`. Duruş reddederse kabuk "oturdum" sanmaz (tek otorite), sonuç `blocked`.
- **Kalkma:** `{"op": "pose", "pose": "standing", "source": "self"}`; kenardaysa §3'teki atlayıp iniş.
- **Sonuç geri bildirimi:** kabuk her niyetin sonucunu (`moved` / `blocked` + neden) `initiative.note_moved`'a ve
  hareket günlüğüne yazar. "Yaptım" doğrulanmış sonuçtur (komut başarı kanıtı değildir): oturma ancak duruş kabul
  edilince, yürüme ancak hedefe varınca `moved`.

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

### Son dilim — arayüz (A grubu; Eray'ın canlı görsel kontrolü şart)
- `frontend/js/vrm/idleChoreography.js`: `beden.arayuz_bosta` açıkken kendi saatiyle seçim yapmaz; yalnız backend'in
  `beden_mikro` olayını oynatır ("idle değilse oynatma" çizim güvenliği kalır — karar değil, üst üste binmeme).
  Kapalıyken bugünkü kod yolu birebir.
- İsteğe bağlı aynı dilimde: göz kırpma / nefes temposunun backend enerjisinden (`beden_yorgunlugu`) etkilenmesi —
  ritim rastgele kalır.
- **Varsayılan bayrak kapalı; Eray canlı görsel kontrol yapıp "tamam" demeden açılmaz ve birleştirilmez.**

## Büyük iş şablonu (CLAUDE.md)
- **Okur:** `urges` (dürtüler, zemin), `soul/mood` (duygu eksenleri, `kus_level`), `will.active_stance`, `rapport.tilt`,
  `presence`, `initiative` etkinliği ve sıkılması, `core/posture` (duruş, kilit), `state_manager.can("roam")`, Anlama
  (`hizli`, `durum_degisikligi`), kabukta pencere geometrisi (`pet_windows`).
- **Yazar:** `urges` (`jest`, `hareket` — yalnız `initiative` üstünden), `motion` (beden yorgunluğu, son niyet),
  `core/posture` (yalnız `gate` üstünden, kaynak `self`), kabuk komut kuyruğu, hareket günlüğü. Yeni kalıcı dosya yok.
- **Bayrak:** `canlilik.v1` (var olan, varsayılan açık) backend için; yeni `beden.arayuz_bosta` (varsayılan **kapalı**)
  backend mikro olaylarını ve frontend son dilimini birlikte açar.
- **Olaylar:** `beden_mikro` (frontend mesajı, yeni); `POSTURE_CHANGED` var olan sözleşmeyle (`source="self"` yeni
  değer); yeni bus olayı yok.
- **Risk katmanı:** R0 (yerel beden davranışı). G-SEC kapsamı dışında: Eray'a tepki ve kendiliğinden jest/hareket
  refleks inisiyatiftir (ADR-013, plan §3 G-SEC notu).
- **Test / geri alma:** tohumlu beden benzetimi + birim + kabuk sahte Qt testleri; `JARVIS_CANLILIK_V1=0` eski yol;
  `beden.arayuz_bosta=False` arayüz eski yol.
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

## Bayrak ve geri alma
- `canlilik.v1` kapalı → `MIN_GAP_SEC` 20, `DRAMATIC_GAP_SEC` 600, `REQUEST_WORDS`/`APOLOGY_RE` (yalnız bu yolda),
  `idle_fidget`, tetik güdümlü `roam`/`fidget`, `walk_dir` 140 px ve yön ağırlıkları aynen çalışır.
- `self` kaynağını yalnız bayrak açık yol gönderir; bayrak kapalıyken duruş makinesinin davranışı birebir aynı.
- `beden.arayuz_bosta` kapalı → backend `beden_mikro` göndermez, frontend 12–20 sn saatini kullanır.
- Eski sabitler canlı test geçince silinir (ADR-044 kuralı). `dispatch_action` / `_ACTIONS` ölü koddur; şimdi silinir.

## Doğrulama
- **Tohumlu beden benzetimi** (`tools/body_sim.py`; sahte saat, sahte kabuk, sahte pencereler, 8 tohum). Ölçütler
  aralıktır, kural değil:
  - jest aralıklarında sabit taban yok: en az bir tohumda iki güçlü duygu anı 5 sn içinde iki jest; aralıkların
    değişim katsayısı > 0,5;
  - durgun duyguda (nötr, düşük sıkılma) 10 dk boyunca jestsiz pencere var;
  - arka arkaya abartılı hareket yorgunluğu artırır ve sonraki hareket olasılığını düşürür;
  - yorgunlukta oturma niyeti artar; küslükte uzaklaşma artar; merakta odak yanı artar; aynı durumda niyet dağılımı
    tek bir niyete çökmez;
  - görüşme / sürüklenme / düşüş / "yerinde dur" → 0 hareket; Eray yokken 0 jest;
  - Eray oturttuysa (`user`) 30 dk boyunca 0 kendiliğinden kalkma; kendi oturduysa kalkma olur (en az bir tohumda).
- **Birim:** beden kanalları zemine tabi değil ve kayma dizisi korunur; duruş makinesi `self` kuralları (tablo);
  `requested_from(anlam)`; niyet ağırlıkları durumla değişir; `destinations.resolve` (aktif pencere örtülmez, ekran
  dışı hedef yok, kenar adayında aktif pencere yok); kabuk `walk_target` + varış kancası + red geri bildirimi.
- **Kaynak denetimi** (bayrak açık yol): `MIN_GAP_SEC`, `DRAMATIC_GAP_SEC`, `REQUEST_WORDS`, `APOLOGY_RE`,
  `weights=[34, 34, 16, 16]`, `WALK_STEP_PX * 20` kullanılmaz; `dispatch_action` / `_ACTIONS` yok.
- **Anlama:** `understand_eval --live` + beden vakaları ("dans ederek anlat", "otur biraz", "pencerenin üstüne çık",
  olumsuz: "dün dans ettik", "oturup izleyelim mi?" bir öneri sorusu). Kapı: doğruluk ≥ 0.97, tehlikeli 0.
- **Genel:** tam test (bayrak açık ve `JARVIS_CANLILIK_V1=0`), lint (tavan yükseltme yok). B grubu dokunuşları
  (`core/posture/*`, `_pump_moves`) için raporda yazılı canlı kontrol maddeleri. A grubu dosyası yalnız son dilimde.
- **Canlı kontrol listesine** (son canlı test): 20 dk boşta → Lucy kendi oturuyor/kalkıyor mu, gezinme amaçlı mı;
  "otur" → Eray "kalk" diyene kadar oturuyor mu; "yerinde dur" → hiç gezinmiyor mu; video izlerken gezinmiyor ama
  yer yer jest yapıyor mu; küsünce uzaklaşıyor mu; arayüz dilimi: bayrak açılınca boşta davranış doğal mı (görsel).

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
3. **Niyet seçimi hakeme taşınır.** §5'teki `motion.choose_intent` ve `ic_dunya.hareket.niyet` ağırlık tablosu
   **yazılmaz**: her niyet Y1 `register_fiil` ile kaydedilen bir beden fiilidir ve hakemde söz, anılar, "hiçbir şey" ile
   aynı ölçekte tartılır. `core/mind/motion.py` yalnız beden yorgunluğunu (fiziksel durum, tek yazar) ve yürütücü
   yardımcılarını tutar; yorgunluk hakemin `Durum.yorgunluk` ve `enerji_uyumu` girdisine girer. Bileşen eğrileri ve önemler
   tek yerde: `ic_dunya.yasam.egriler` / `onem`.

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
   | `sark` (+ `takil` bileşik) | `seslenme` | oyunbazlık, `eray_oyalanma` | hayır | önce beden, varınca takılma sözü; klip yoksa uygun değil (E6) |
   | `bakisla` (kaş kaldırma, dönüp bakma) | `yorum`, `seslenme` | düşük söz alıcılığı, hafif an | hayır | tür `ifade`; sözle yarışır (vizyon §8C.9) |
   | `ifade:<jest>` (tek başına jest) | `jest` | duygu yoğunluğu, `duygu_uyumu` | hayır | eşlik jestleri (`[anim]`, duygu olayı) hakem dışında, `allows_gesture` zarıyla |

   - `eray_odak` (0 token): etkinlik `oyun`/`odaklı_iş` + kesintisiz girdi; `eray_oyalanma`: sık pencere geçişi
     (`omni_watch` başlık geçmişi), uzun girdisiz bekleyiş, aynı sayfada dolanma — biçimsel sinyaller, kelime yok.
     `initiative` bu durumların başlangıcını hakem kuyruğuna olay olarak bildirir (`eray_odaklandi`, `eray_oyalaniyor`).
   - **Maliyet yanlışsa:** beden seçimleri sözle aynı karara girdiği için Lucy bazen konuşmak yerine yer değiştirir; bu
     istenen davranıştır (vizyon §8C.7, §8C.9); ölçüm Y1 benzetiminin söz tabanıyla yapılır.
4. **Yer özeti (kabuktan backend'e; 0 token).** Yeni `body/place_state.py` (backend tarafında tek yazar: kabuk köprüsü):
   `{monitor, odak_ustu, odak_mesafe, imlec_mesafe, kenarda, koseye_yakin, oturuyor, yuruyor}`. Kabuk her hareket
   bitişinde ve aktif pencere değişiminde gönderir; hakem `yer_uyumsuzlugu` ve kapıları (yürürken aynı türden seçenek yok)
   buradan okur. Geometri kabukta kalır (K4): `destinations.resolve` yeni niyetleri (`kose`, `orta`, `odak_yani`, `uzaklas`,
   `imlec`, `sark:<hwnd>`) çözer.
5. **Varış ve sonuç.** `walk_target` + `_on_walk_arrived` kancası → `arbiter.bitti(secim_id, …)`; Y1'de `basladi` olan
   gezinme sonucu varışta `yapildi` olur; reddedilen oturma "oturdum" sayılmaz (tek otorite). Süren beden etkinliği
   (`otur`, `kose`, `kovala`) hakemin süren seçeneğidir; sürdürme bonusu ve doyma ile doğal biter.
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
