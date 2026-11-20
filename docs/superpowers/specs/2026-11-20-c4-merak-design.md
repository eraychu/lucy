# C4 — Merak: Lucy saat ve kota yüzünden değil, merak ettiği için bakar (kısa tasarım)

> Tarih: 2026-11-20.
> Çatı: ADR-044 (canlılık) C4 dilimi, ADR-046 §19A (israf yasağı), ADR-042 (birlikte izleme: saat değil fark etme),
> ADR-043 A4 (Ekran Durumu, değişimde net görme), ADR-048 (dürtü motoru + zemin), onaylı plan `harmonic-plotting-naur.md`
> §2.3 ("merak (bakma)" kanalı), §2.4 ("Dikkat: eşik 0,6, 20 sn bekleme, saatte 30 kolaj; 12 sn'de bir yeniden bakış")
> ve §3 C4.
> Boşluklar: vision-gaps B13 (⛔), H4 (⚠️) + Adım 3 notları (dikkatin 20 sn tetik arası, saatlik kolaj tavanı,
> `screen.vision_refresh_sec`, `tools/video.py` saatlik kare kotası, bakışın `allows_speech("watch")` kapısına bağlı
> olması).
> Planlı ADR: ADR-051 (sıradaki boş numara; C3 = ADR-050).
> **Eray'ın talimatı (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap". Aşağıdaki K-kararları o yetkiyle
> Claude'undur, ADR-051'de geri alınabilir yazılır. Yalnız Eray'ın verebileceği kararlar en sonda, varsayılanlarıyla.

## Amaç ve neden
- Lucy ekrana **merak ettiği için** bakar: güçlü bir an olunca hemen, sıradan akışta dakikalarca bakmadan; aynı şeye
  baktıkça alışır, yeni bir şey açılınca merakı tazelenir.
- **Bakmak konuşmak değildir.** Eray "sus" dediğinde Lucy susar ama izlemeyi bırakmaz: yine bakar, ne olduğunu bilir,
  sorulunca anlatabilir. Bugün bakış konuşma kapısına bağlı olduğu için "sus" Lucy'yi kör de ediyor.
- Bugün bakışı yöneten saatler ve kotalar:
  - `perception/attention.py:93-94`: ilginçlik eşiği `omni.interest_threshold` 0,6 ve son tetikten ≥ 20 sn;
  - `perception/attention.py:177-185`: bakış önce `initiative.allows_speech("watch")` ister (konuşamıyorsa bakmaz),
    sonra saatlik kolaj tavanı `omni.collage_per_hour` 30;
  - `perception/interest.py:64-69`: sohbet sürerken × 0,3 ve son 20 sn'de tetik varsa × 0,4 (sabit sayılı sönümler);
  - `perception/screen_vision.py:61-69`: oynarken `screen.vision_refresh_sec` (12 sn) saatiyle tazeleme;
  - `tools/video.py:42-90` (Omni kapalı yedek yol): değişim olmasa da `watch.frame_interval_sec` (1 sn) tazeleme ve
    `watch.max_frames_per_hour` (1200) saatlik kota.
- İsraf yasağı (§19A) korunur: sürekli izleme yerelde, RAM'de, 0 tokenla akar; model yalnız Lucy gerçekten bakınca,
  kırpılmış ilgili alanda çağrılır; kaçak döngü sigortası her zaman etkindir.

## Hedefler / hedef olmayanlar / karşı hedefler
- **Hedef:** `merak` dürtü kanalı; bakışın merak ateşlenince olması; bakışın konuşmadan ayrılması; alışma;
  kırpılmış tek bakış; Omni kapalı yedek yolun da saatsiz olması; israf gözlemi (boşa giden bakış sayımı).
- **Hedef değil:**
  - Lucy'nin Eray yokken kendi başına ekran izlemesi (Adım 4, G-SEC; bkz. E1),
  - konu bazlı kişisel ilgi öğrenimi (ilgi tablosu sabit karakterdir; izlenimlerden eğim C6 sonrası),
  - görme isteminin (`LOOK_PROMPT`, `COLLAGE_PROMPT`) ya da görme modelinin değişmesi,
  - "bakma" ricası / şema değişikliği (bkz. E2).
- **Karşı hedefler:**
  - yeni eşik, en az ara, saatlik tavan, "N saniyede bir" tazeleme,
  - ikinci zamanlayıcı ya da ikinci dürtü yuvarlayıcısı (ADR-037: merakı tek yer yuvarlar),
  - görüşmede, hassas pencerede (Omni duraklatması) ya da Eray yokken bakış,
  - bakışın kendisinin söz başlatması (söz yine yalnız `yorum` dürtüsü + zemin + VoiceGate'ten).

## Yaklaşım (seçilen)

### 1. `merak` kanalı — sessiz kanal (`core/mind/urges.py`)
- `CHANNELS` sonuna `"merak"` eklenir. Birikme, sönme, olasılıklı ateşleme ve tüketim matematiği aynıdır.
- **K1 (Claude kararı): merak zemine tabi değildir.** Bakmak sessizdir; Eray konuşurken de, Lucy konuşurken de insan
  göz ucuyla bakar. Yeni `SESSIZ_KANALLAR = {"merak"}`:
  - `should_fire` zemin kuralını yalnız söz kanallarında uygular;
  - `try_claim` sessiz kanalda talep vermez (hata); merak zemini hiç almaz;
  - `floor_blocks` kanal verilmediğinde ortalamayı yalnız söz kanallarından alır (bugünkü ortalama değişmez).
- **Günlük kayma dizisi korunur:** `_compute` merak kanalının ve yeni `merak` bölümünün değerlerini EN SONA (C3'ün
  eklediklerinden sonra) hesaplar; var olan değerlerin tohumlu kayması birebir aynı kalır (test edilir).

### 2. Kaynak: 0 token ilginçlik × kişisel ilgi × alışma (`perception/attention.py`)
- Omni-Watch her adımda (~1 Hz, mühendislik) 0 token ilginçlik skorunu zaten hesaplıyor. Bayrak açık yolda bu skor
  eşikle kesilmez; her adım merakı **akış olarak** besler:
  `besleme.merak_akis · skor² · ilgi(etkinlik) · (1 − alışma) · dt`.
  - Kare: sıradan kıpırtı neredeyse hiç biriktirmez, güçlü an hızla biriktirir (C2'deki `sahne` beslemesiyle aynı ilke).
  - **İlgi** (`ic_dunya.merak.ilgi`, Eray'ın etkinliğine göre): Lucy'nin zevki — video ve oyun ilginç, kod daha az.
    Kişilik verisidir, kural değil; görüşmede tanımsız (bakış yok).
- **Alışma** (algı durumu, tek yazar `attention`): her bakışta artar, kendiliğinden söner, yeni sayfada
  (`page_version` değişince) sıfırlanır. İlginç bulduğu bakış daha az alıştırır (`alisma_artis · (1 − ilginc/3)`):
  Lucy ilginç bir şey gördüyse daha yakından izler; aynı sıkıcı ekrana baktıkça bakışları seyrekleşir.
- `interest.score` saf fonksiyonu değişmez; bayrak açık yolda nötr argümanlarla çağrılır (`user_chatting=False`,
  `sec_since_last_trigger` sınırsız). Sohbet sönümünün yerini alıcılık (§3), 20 sn sönümünün yerini alışma alır.

### 3. Alıcılık: Lucy'nin kendi dikkati (`core/mind/initiative.py`)
- Yeni `look_receptivity(ctx)` — Eray'ın duyma olasılığı değil, Lucy'nin dikkat payı:
  - **0 (kesin):** Omni duraklatıldı (görüşme / hassas pencere), Eray yok (`presence.is_away()`), etkinlik `görüşme`,
    `screen.vision_on_change` kapalı (Eray'ın açık kapatması).
  - Diğer: `(1 − sohbet_dikkati · sohbet canlılığı) · (1 + sikilma_merak · sıkılma)`. Eray'la canlı sohbetteyken
    dikkati Eray'dadır (daha az bakar); sıkılınca etrafa daha çok bakar.
- **K2: ricalar merakı etkilemez.** "Sus", "sakin ol", "daha az yorum" konuşma ricalarıdır (`rapport.tilt` konuşma
  davranışlarına uygulanır); `look_receptivity` `rapport.tilt` okumaz. Şema değişmez (`DAVRANISLAR`'da `merak` yok).
- Yeni `allows_look(ctx)`: alıcılık > 0 ise `urges.should_fire("merak", alıcılık, dt)`; dt = son denemeden bu yana
  (en çok kanalın `tau_sn`'si). **Merakı yuvarlayan tek yer burasıdır**; görme işçileri (Omni açıkken `attention`,
  kapalıyken `tools/video` yedek işçisi — ikisi aynı anda çalışmaz, `tools/video.py:398`) bunu çağırır.
- Yeni `note_looked(outcome)`: `looked` → merak tam harcanır; `failed` (görme çağrısı yapıldı ama sonuç yok:
  boş, hata, sigorta) → kısmen (`kismi_tuketim`; aynı anda tekrar tekrar çağrı yağmuru olmaz); `skipped` (çağrı hiç
  yapılmadı: kare yok, pencere bulunamadı, bakış sürüyor) → harcanmaz.

### 4. Ateşleme → tek bakış, kırpılmış alanda
- Merak ateşlenince `attention` tek işçide (`busy`, mühendislik: aynı anda tek bakış) bakış türünü seçer:
  - **Medya sayfası** (Ekran Durumu `page ∈ MEDIA_PAGES`, medya penceresi bulunuyor): `screen_vision.look("merak")`
    — medya penceresinin kendisi, ≤1280 px, ≤160 token (§19A "kırpılmış, ilgili alan"; video 2. monitördeyse de doğru
    sahne).
  - **Diğer:** bugünkü kolaj — ana monitörün son ~20 sn'sinden 6 kare, 256×144 karo, 90 token.
- `screen_vision` iki yoldan çağrılabildiği için bakış kilidi alır (bloklamayan; sürüyorsa `skipped`).
- `screen_vision.due` bayrak açıkken yalnız **"sayfa değişti"** der (yeni sayfada bir kez, yerleşince; değişim
  tetikli, ADR-043 A4 tabanı — Lucy nerede olduğunu bilmeli). **K3:** "tazeleme" saati kalkar. Başarısız sayfa
  bakışı saatle yeniden denenmez; merakı güçlü besler (`besleme.bilinmeyen_sayfa`: "burada ne var bilmiyorum"),
  yeniden bakış merak ateşlenince olur.

### 5. Bakışın sonucu → yorum dürtüsü; söz ayrı kapıdan
- Her başarılı bakış Ekran Durumu'na yazılır (`set_visual`, bayat değilse) — "sıradan" sonuç da: Lucy bildiği şeyi
  bilir. Bugün sıradan kolaj sonucu atılıyor.
- Kolaj sonucu `ilginc ≥ 2` (görme modelinin kendi "dikkat çekici" kategorisi; eşik değil, ölçeğin anlamı):
  `initiative.note_interest(ilginc/3, …)` → yorum dürtüsü beslenir + beden tepkisi tetiği; son 15 sn ses dökümü;
  `SCENE_OBSERVED` → `watch_react` → `allows_speech("watch")` → VoiceGate. "Sus" ricası buradaki yorum alıcılığını
  kısar; bakış etkilenmez.
- Pencere bakışı: `SCENE_OBSERVED` (ilginçlik yok → `watch_react` sahne farkıyla besler, C2 yolu).
- **K4:** bayrak açık yolda `note_interest` bakıştan ÖNCE çağrılmaz; yorum dürtüsü piksel skorundan değil Lucy'nin
  gördüğünden beslenir. Bakış yorum dürtüsünü harcamaz (bakış yorum değildir); `[SESSIZ]` kısmi tüketimi watch_react'te.

### 6. Omni kapalı yedek yol (`tools/video.py` `_vision_worker`)
- Bayrak açıkken: ucuz kare farkı (mühendislik `poll_sec`, gürültü tabanı `diff_trigger`) ve ses patlaması merakı
  besler (`scene_part(diff)²`, patlamada tam); bakış `allows_look` ateşlenince. Değişimsiz `frame_interval_sec`
  tazelemesi ve saatlik kota kullanılmaz. Alışma `attention`'ın işlevleriyle (kopya durum yok).

### 7. Maliyet (israf yasağı, kısma yasağı)
- Model çağrısı yalnız bakışta; bakış yalnız merak ateşlenince; görüntü kırpılmış. Görme netliği/modeli kısılmaz.
- Kaçak döngü sigortası (`tools/vision._metered_post` → `llm_gateway.fuse_check("vision")`) değişmez; sigorta
  attığında bakış `failed` (kısmi tüketim), istisna dışarı sızmaz.
- Gözlem (sınır DEĞİL): `metrics.count("merak_bakis")`, `metrics.count("merak_bakis_bosa")` (bayat / boş / hata /
  bir öncekiyle aynı sahne). C6'da `tools/liveliness.py` okur.

## Büyük iş şablonu (CLAUDE.md)
- **Okur:** Omni halkaları ve ilginçlik skoru, Ekran Durumu (`snapshot`, `stale`, `page_version`), `presence`,
  Omni duraklatması, `urges` (zemin canlılığı), `initiative` (sıkılma, etkinlik).
- **Yazar:** `urges` (`merak` kanalı; yalnız `initiative` üstünden), `attention` alışma durumu, Ekran Durumu görsel
  sahnesi (`set_visual`, var olan tek yazar yolu), `metrics` sayımları. Yeni kalıcı dosya yok.
- **Bayrak:** `canlilik.v1` (var olan, varsayılan açık). Yeni bayrak yok.
- **Olaylar:** yeni olay yok; `SCENE_OBSERVED` var olan sözleşmeyle.
- **Risk katmanı:** R0 (salt algı). Ekran görüntüsünün görme sağlayıcısına gitmesi bugünkü yoldur; mahremiyet
  duraklatması ve görüşme kuralı aynen (bakış 0).
- **Test / geri alma:** tohumlu benzetim + birim; `JARVIS_CANLILIK_V1=0` eski yol.
- **ADR-035/036 soruları:**
  - **Gerçek dünyada yeni ne yapar:** "sus" dendikten sonra da izler ve sorulunca ne olduğunu bilir; güçlü bir anda
    hemen bakar, sıkıcı ekranda bakmayı bırakır, yeni sayfada merakı tazelenir.
  - **Yalnız altyapı mı:** hayır; davranış değişikliği doğrudan görünür (sustuktan sonra "az önce ne oldu?" sorusu).
  - **Daha sade yol:** var olan dürtü motoru, ilginçlik skoru, kolaj ve pencere bakışı yeniden kullanılır; yeni
    modül yok.
  - **Eray'ın deneyimi:** sustuğu halde "ne oldu" diye sorunca doğru cevap; güçlü anlarda daha çabuk tepki (yorum
    yine yorum dürtüsüyle); boşa bakış azalır.
  - **Kısıtlama:** yeni kısıtlama yok; kalanlar mahremiyet (görüşme/hassas pencere), yokluk ve kaçak döngü sigortası.

## Kalan sayılar (ADR-044'e uygun)
- **İç dünyanın doğal akışı** (`config/persona.yaml` → `ic_dunya:`, günlük kaymalı, huy ayarı değil):
  - `kanallar.merak {tau_sn, k, kismi_tuketim, zemin_esigi}` (`zemin_esigi` merakta okunmaz; biçim birliği),
  - `besleme {merak_akis, bilinmeyen_sayfa}`,
  - `merak {sohbet_dikkati, sikilma_merak, alisma_artis, alisma_tau_sn, ilgi: {etkinlik: pay}}`.
- **Mühendislik:** Omni adımı, `poll_sec`, `diff_trigger` (gürültü tabanı), `SETTLE_SEC`, `CHANGE_BITS`, karo boyutu,
  `max_tokens`, tek bakış kilidi, kaçak döngü sigortası.
- **Görme ölçeğinin anlamı:** `ilginc` 0–3 ve "≥2 dikkat çekici" görme isteminin tanımıdır, kota değildir.

## Bayrak ve geri alma
- `canlilik.v1` kapalı → eşik 0,6, 20 sn, saatte 30 kolaj, konuşma kapılı bakış, 12 sn tazeleme, 1 sn / 1200 kare
  yedek yol aynen çalışır. Config anahtarları eski yol için kalır; açıklamalarına "yalnız canlilik.v1 kapalı" eklenir.
- Eski sabitler canlı test geçince silinir (ADR-044 kuralı).

## Doğrulama
- **Tohumlu benzetim** (`tools/curiosity_sim.py`; sahte saat, sahte görme, 8 tohum). Ölçütler aralıktır, kural değil:
  - sıradan iş akışında ≥ 5 dk bakışsız pencere vardır; güçlü anda bakış çoğu tohumda saniyeler içinde olur;
  - iki güçlü an yakınsa art arda iki bakış mümkündür (sabit taban yok); aralıkların değişim katsayısı > 0,5;
  - aynı içerikte süren aksiyonda bakış sıklığı zamanla azalır (alışma), yeni sayfada toparlanır;
  - "sus" ricası: bakış sayısı ricasızla aynı dağılımda, söz 0'a yakın; zemin `eray`: bakış var, söz 0;
  - görüşme, Omni duraklatması, yokluk: 0 bakış, 0 görme çağrısı;
  - sigorta / boş görme: istisna yok, kısmi tüketim, çağrı yağmuru yok.
- **Birim:** sessiz kanal kuralı, kayma dizisinin korunması, alıcılık bileşenleri, bakış türü seçimi, sonuç →
  `set_visual` / `note_interest` / `SCENE_OBSERVED`, `due` bayrak açık yolda "tazeleme" demez, yedek işçi kararı.
- **Kaynak denetimi** (bayrak açık yol): `omni.interest_threshold`, `omni.collage_per_hour`, `_hour_count`,
  `screen.vision_refresh_sec`, `watch.frame_interval_sec`, `watch.max_frames_per_hour`, `>= 20.0` ve bakış yolunda
  `allows_speech` kullanılmaz.
- **Genel:** tam test bayrak açık ve `JARVIS_CANLILIK_V1=0` ile; lint (tavan yükseltme yok). Kilitli çekirdeğe dokunuş
  yok (A/B/C grubu dosyası değişmez).

## Yalnız Eray'ın verebileceği kararlar (varsayılanla ilerlenir)
- **E1:** "Sen bilgisayarın başında yokken Lucy ekrana merakla bakmaya devam etsin mi?"
  - **Varsayılan: hayır** (bugünkü gibi). Boş odada izlemek israf ve Lucy'nin kendi etkinliği sayılır (Adım 4, G-SEC).
- **E2:** "'Ekranıma bakma' diye bir rica (merak davranışı) olsun mu?"
  - **Varsayılan: bu dilimde yok.** Mahremiyetin otoritesi var olan Omni duraklatması (görüşme / hassas pencere) ve
    `omni.enabled`'dır. İstenirse sonraki şema sürümünde (`DAVRANISLAR += "merak"`, C3'ün v9'undan sonra) eklenir.
