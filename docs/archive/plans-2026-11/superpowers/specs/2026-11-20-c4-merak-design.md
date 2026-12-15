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
- `CHANNELS` appends `"merak"` at the end (after CT1's `"hareket"`). Accumulation, decay, probabilistic firing, and
  spending math are unchanged.
- **K1 (Claude ruling): curiosity is not bound by the conversational floor.** Looking is silent; `SESSIZ_KANALLAR`
  already exists from CT1 (`urges.py:40`, `{"hareket"}`) — C4 adds `"merak"` → `frozenset({"hareket", "merak"})`:
  - `should_fire` applies the floor rule only to speech channels;
  - `try_claim` raises `ValueError` on silent channels; curiosity never claims the floor;
  - `floor_blocks` averages only speech channels when no channel is given (existing average unchanged).
- **Daily drift sequence preserved:** Y1 moved `yasam` into its own `_yasam` drift stream; `_compute` computes the new
  `merak` channel and `merak` section AT THE VERY END so every existing parameter's seeded daily drift stays identical.

### 2. Source: 0-token interest × Y1 liking × habituation (`perception/attention.py`)
- Omni-Watch computes the 0-token interest score at ~1 Hz (engineering). No threshold cuts it off; every tick feeds
  curiosity continuously: `besleme.merak_akis · skor² · ilgi(etkinlik) · (1 − alışma) · dt`.
  - Squaring: routine motion barely accumulates, strong moments accumulate fast.
  - **Liking (`ilgi(etkinlik)` ← Y1 `life.sevgi`):** Instead of a fixed `ic_dunya.merak.ilgi` table, `ilgi(etkinlik)`
    reads `life.sevgi` for the matching `fiil: izle` catalog activity (`erayin_oyununu_izlemek` for `oyun`,
    `erayla_izlemek` for `izliyor`), falling back to `ic_dunya.merak.ilgi_varsayilan` (undefined/0 in meetings).
- **Habituation** (single writer `attention`): rises on each look, decays naturally, resets on `page_version` change.
  Interesting looks habituate less (`alisma_artis · (1 − ilginc/3)`).
- `interest.score` pure function is called with neutral args (`user_chatting=False`, unbounded `sec_since_last_trigger`).
  Chat damping is replaced by receptivity (§3); the 20 s damping is replaced by habituation.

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
- **Bayrak:** None (`canlilik.v1` was deleted in the 2026-11-21 cleanup; C4 introduces no flag and no legacy-OFF fallback).
- **Olaylar:** yeni olay yok; `SCENE_OBSERVED` var olan sözleşmeyle.
- **Risk katmanı:** R0 (salt algı). Ekran görüntüsünün görme sağlayıcısına gitmesi bugünkü yoldur; mahremiyet
  duraklatması ve görüşme kuralı aynen (bakış 0).
- **Test / geri alma:** seeded simulation + unit tests (no `JARVIS_CANLILIK_V1=0` run or flag-off twin tests).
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

## Flags and rollback (updated per Eray 2026-11-21)
- `canlilik.v1` no longer exists (removed in 2026-11-21 cleanup). Legacy thresholds/quotas (`omni.interest_threshold`,
  `omni.collage_per_hour`, `screen.vision_refresh_sec`, `watch.frame_interval_sec`, `watch.max_frames_per_hour`, 20 s
  gap, speech-gated look) are **deleted directly** from code and `core/config.py` with zero flag-off twin tests.

## Doğrulama
- **Tohumlu benzetim** (`tools/curiosity_sim.py`; sahte saat, sahte görme, 8 tohum). Ölçütler aralıktır, kural değil:
  - sıradan iş akışında ≥ 5 dk bakışsız pencere vardır; güçlü anda bakış çoğu tohumda saniyeler içinde olur;
  - iki güçlü an yakınsa art arda iki bakış mümkündür (sabit taban yok); aralıkların değişim katsayısı > 0,5;
  - aynı içerikte süren aksiyonda bakış sıklığı zamanla azalır (alışma), yeni sayfada toparlanır;
  - "sus" ricası: bakış sayısı ricasızla aynı dağılımda, söz 0'a yakın; zemin `eray`: bakış var, söz 0;
  - görüşme, Omni duraklatması, yokluk: 0 bakış, 0 görme çağrısı;
  - sigorta / boş görme: istisna yok, kısmi tüketim, çağrı yağmuru yok.
- **Birim:** sessiz kanal kuralı, kayma dizisinin korunması, alıcılık bileşenleri, bakış türü seçimi, sonuç →
  `set_visual` / `note_interest` / `SCENE_OBSERVED`, `due` never returns `"tazeleme"`, fallback worker decision.
- **Source audit:** `omni.interest_threshold`, `omni.collage_per_hour`, `_hour_count`, `screen.vision_refresh_sec`,
  `watch.frame_interval_sec`, `watch.max_frames_per_hour`, `>= 20.0`, and `allows_speech` in the look path do not
  appear anywhere in code.
- **General:** single `python tests/run_all.py` + `python tools/lint.py` (no `JARVIS_CANLILIK_V1=0` run; ceiling never
  raised). No locked-core Group A/B/C edits.

## Yalnız Eray'ın verebileceği kararlar (varsayılanla ilerlenir)
- **E1:** "Sen bilgisayarın başında yokken Lucy ekrana merakla bakmaya devam etsin mi?"
  - **Varsayılan: hayır** (bugünkü gibi). Boş odada izlemek israf ve Lucy'nin kendi etkinliği sayılır (Adım 4, G-SEC).
- **E2:** "'Ekranıma bakma' diye bir rica (merak davranışı) olsun mu?"
  - **Varsayılan: bu dilimde yok.** Mahremiyetin otoritesi var olan Omni duraklatması (görüşme / hassas pencere) ve
    `omni.enabled`'dır. İstenirse sonraki şema sürümünde (`DAVRANISLAR += "merak"`, C3'ün v9'undan sonra) eklenir.

## Y1 sonrası değişiklik (2026-11-21; Y1 Yaşam motoru / ADR-058 ile uyum)

> Kaynak: `docs/superpowers/specs/2026-11-21-y1-yasam-motoru-design.md`. Bu bölüm yukarıdaki tasarımın üstünde geçerlidir;
> çelişkide bu bölüm kazanır. Kararlar Eray'ın "tam yetki" talimatıyla Claude'undur; her birinin maliyeti yazılıdır.

1. **Sıra ve eski yol.** C4, `canlilik.v1` eski yol temizliğinden ve Y1'den sonra gelir (C6 ile paralel). `canlilik.v1`
   bayrağı artık yoktur: "Bayrak ve geri alma" bölümündeki eski yol (eşik 0,6, 20 sn, saatte 30 kolaj, konuşma kapılı
   bakış, 12 sn tazeleme, yedek yolda 1 sn / 1200 kare) **korunmaz**; bu anahtarlar (`omni.interest_threshold`,
   `omni.collage_per_hour`, `screen.vision_refresh_sec`, `watch.frame_interval_sec`, `watch.max_frames_per_hour`) kodla
   birlikte silinir. `JARVIS_CANLILIK_V1=0` koşusu ve bayrak-kapalı ikiz test yazılmaz (Eray 2026-11-21). C4'ün yeni
   bayrağı yoktur.
2. **Sessiz kanal kümesi.** CT1 `SESSIZ_KANALLAR`'ı `{"hareket"}` ile kurdu; C4 `"merak"`ı ekler → `{"hareket",
   "merak"}`. `_compute`'ta merak değerleri Y1'in `ic_dunya.yasam` bölümünden SONRA hesaplanır (kayma dizisi korunur).
3. **Bakış hakemin eylemi değildir (Y1 K2).** `allows_look` merakın tek yuvarlayıcısı kalır; algısal bakış eylemle
   paralel yürür (Lucy yürürken, otururken, konuşurken de bakar). Hakemin işi bakışın **sonucuyla** başlar: ilginç sonuç
   `yorum`'u besler; olgunlaşırsa söz kapısında hakem `konus:yorum`, (C5'ten sonra) `bakisla` ve `hic` arasında seçer.
   **Maliyet yanlışsa:** bakışın kendisi başka eylemlerle tartılmaz; gerekirse sonradan bir "dikkat izi" hakeme eklenir.
4. **`merak.ilgi` → Y1 sevgisi.** Sabit `ic_dunya.merak.ilgi` tablosunun yerine `ilgi(etkinlik) = life.sevgi(o bağlamdaki
   `fiil: izle` etkinliği)` — persona `yasam.etkinlikler`'de `erayin_oyununu_izlemek` (`oyun`), `erayla_izlemek`
   (`izliyor`); karşılığı yoksa `ic_dunya.merak.ilgi_varsayilan`. Lucy Eray'ın oyununu izlemeyi sevdikçe oyunda daha çok
   bakar; sevgisi sönerse azalır. "Hedef değil"deki "konu bazlı kişisel ilgi öğrenimi" böylece etkinlik düzeyinde gelir;
   konu düzeyi Y1 yansımasının edindiği ilgilerden. **Maliyet yanlışsa:** ilgi tablosu sabit karaktere döner.
5. **`izle` verb (Y1.5 `register_fiil`; watching Eray's screen):** "attentively watching something on Eray's screen" is
   an ongoing activity (`surer=True`). *(Scope note: `izle` covers watching Eray's screen; Lucy opening and watching her
   own autonomous video per `ADR-037`/`LUCY_VISION.md:§2,§6` is scheduled in a dedicated post-Step-6 slice.)*
   - **Y1.5 contract dependency:** Uses Y1.5 optional `sessizlik` + `Fiil.bilesenler` (`merak` urge input) so `izle` is
     not starved by `_b_sessizlik` while Eray is actively gaming (`idle_sec ≈ 0`).
   - Trigger: `etkinlik_degisti` or `merak` ripe. Availability: Omni running and unpaused, Eray `present`, not in a
     meeting, `screen.vision_on_change` ON. Executor: adds `ic_dunya.merak.izleme_dikkati × sevgi` to
     `look_receptivity`. Evidence: actual `merak_bakis` looks (zero looks → ends with "evidence lost").
6. **Real emotional reaction while watching (vision §8C.3; Eray: `"ahh neden bu kadar kötü oynuyorsun"` [ahh why are you
   playing so badly], `"vay a.k."` [damn]):**
   - `watch_react._live_context` asks what the scene genuinely makes Lucy feel (excitement, irritation, surprise,
     sadness, delight) with no canned formula or word count; updates `modes.watch` and `style.live_system`.
   - Format tag `[his: heyecan|sinir|saskinlik|uzuntu|keyif <0-1>]` is stripped in `watch_react` before VoiceGate (Group
     B untouched) and registered in `will.IRADE_ETIKETLERI`. **ADR-057 single-voice check:** verify `[his:]` is never
     kept as a Fish TTS tag and never leaks into `repeat_guard` (locked B).
   - `AffectEvent("sahne", sub=his, intensity=şiddet, text=sahne özeti)` → `soul/mood` branch (`sinir` is toward the
     content, never opens an Eray grievance); absent `[his:]` emits no event.
   - **Y1 D15 privacy boundary (`ADR-058`, P7):** `life.note_encounter` is called on strong interesting + strong feeling
     scenes **ONLY when a verified media title is present** (clean SMTC/media title, stripped of browser/app chrome).
     Raw window titles and non-media scenes (documents, mail, code, chats) MUST NEVER reach `data/life.json` or
     reflection, in addition to excluding meetings and Omni-paused scenes.
7. **Peak-moment game reactions (Claude ruling; E3; Y1.5 dependency):** In `watch` (`yorum` channel only), receptivity
   incorporates `an_gucu`: `alicilik_tepki = taban(etkinlik) + (1 − taban) · an_gucu^tepki_us`. **Y1.5 contract:**
   `arbiter.durum_al` forwards `an_gucu` into `initiative.receptivity("watch", ctx, an_gucu=...)` so peak game moments
   are not silently dropped. Requests (`"oyunda sus"` [be quiet during games]) and C6 impressions always override.
8. **Doğrulamaya ek** (`tools/curiosity_sim.py`): `izle` süresince bakış sıklığı izlemesiz eşinden yüksek; bakışsız
   `izle` → kanıt kayboldu; `[his:]` sese, panele, geçmişe sızmaz; "sinir" olayı kırgınlık defterine yazılmaz; oyunda tepe
   an (ilginç 3 + ses patlaması) tohumların çoğunda söz olasılığı > 0, sıradan oyun akışında ≈ 0. Kaynak denetimi: silinen
   eski anahtarlar kodda hiç geçmez.
9. **Kalan sayılara ek** (iç dünyanın akışı): `ic_dunya.merak.{izleme_dikkati, ilgi_varsayilan, tepki_us}`,
   `ic_dunya.duygu.sahne.{heyecan, sinir, saskinlik, uzuntu, keyif}` (eksen etkileri).
10. **Yalnız Eray'ın verebileceği kararlara ek (varsayılanla ilerlenir):**
    - **E3:** "Oyun oynarken gerçekten güçlü anlarda (ölüm, galibiyet) Lucy kısa bir tepki verebilsin mi?" —
      **Varsayılan: evet**, yalnız tepe anlarda; "oyunda sus" ricası her zaman geçerli.
    - **E4:** "İzlerken ağzından küfür kaçabilsin mi?" — **Varsayılan: evet** (senin örneğin); "küfür etme" ricası her
      zaman geçerli.

## Changelog 2026-11-22 (vision audit)
- **P5:** Reconciled main body with Y1 addendum directly in place — removed `canlilik.v1` flag, legacy-OFF fallback
  paths, legacy config key retention, and `JARVIS_CANLILIK_V1=0` runs; updated `SESSIZ_KANALLAR` (already created in CT1
  with `{"hareket"}`), `_yasam` drift stream note, and Y1 `life.sevgi` liking lookup; enforced ADR-060 concise English.
- **P7:** Enforced Y1 D15 privacy on `life.note_encounter` (verified clean media titles only; never raw window titles or
  non-media scenes) and added `ADR-057` single-voice check (`[his:]` never treated as Fish TTS tag or leaked into
  `repeat_guard`).
- **Y1.5 / scope notes:** Noted Y1.5 contract dependencies for `izle` (optional `sessizlik` + `Fiil.bilesenler`) and
  peak game reactions (`an_gucu` via `arbiter.durum_al`), and clarified `izle` covers watching Eray's screen (Lucy's own
  autonomous video watching per `ADR-037` is a separate slice).
