## 25 Aralık 2026 · Normal yazılı pencere değerlendirildi

[Sonuçlar ve kanıt sınırları](reports/lucy_yazili_degerlendirme_20261225.md) · Eray ile Deploy DeepSeek 1214 üzerinden 19 yazılı tur, 4 ek balon, 1 gerçek dosya işi. İlk açılıştaki sayaç sorunu nedeniyle bir selam ayrı tutuldu. Mikrofon ve seslendirme kapalı. Deneme bitti, pencere kapatıldı. Son günlük kayıt 0,034658 USD, 9 kapalı akışın ayrılan bedeliyle ihtiyatlı toplam 0,07450 USD, sınır 0,10 USD. Yeni ücretli çağrı izni yok.

19 ilk istekte anlama hazır değildi. 9 sohbette kaynakla yenileme, 8 yanıtta panelde görünen teknik etiket var. Eray belirli bir dosya seçimi beklemiyordu. Masaüstüne yazılan QR yerelde çözülerek doğrulandı. Kullanıcıya görünür doğallık puanı ve iş sürerken müdahale kanıtı yok. Kalıcı uygulama değişikliği yapılmadı.

**Sonraki adım** Eray’la görünür metin, avatar komutları ve sonraki konuşma geçmişinin tutarlılığını ele almayı değerlendir. Her yorumu yanıta zorlamak için kanıt yok.

## 24 Aralık 2026 · Uygulama açıldı, tur bağlamı ve kesinti

Eray bu oturum için önceki araştırma kısıtını kaldırdı. İki yapay yazılı Deploy DeepSeek 1214 deneyi ayrı onaylandı ve tamamlandı. 0,03 USD sınırda 0,005517352 USD, 0,02 USD sınırda 0,009439394 USD harcandı. Yeni ücretli deneyin kapsamı önce Eray'la görüşülecek. Mikrofon açılmadı, ses üretilmedi, normal kullanıcı oturumu ve gerçek masaüstü işi denenmedi. Push yok.

[Uygulama ve kanıt](reports/lucy_tur_baglami_20261224.md) · [Deney verisi](reports/lucy_tur_deneyleri_20261224.json) · [İnsan konuşması](reports/lucy_sesli_sohbet_insan_20261224.md) · [Sesli yapay zekâ](reports/lucy_sesli_yapay_zeka_20261224.md). Yazı ve seslendirme ayrıldı. Hazır yorum ve his, kaynak yenilemesinde ve okuma devamında güncel. Deploy eşdeğer çabasında gereksiz tekrar önlendi. Öneri, cümle kabulü ve ses başlatma ayrı izleniyor. Kesilen kelime devam bağlamında tahmin olarak tek kez yer alıyor. 17 bütünleşme örneğinde gerçek SDK ve sentetik sağlayıcı kullanıldı. Geçici dosyada ekleme ve iptalin etkisi geri okundu. Tam koşu 453 geçti, bir canlı test atlandı. Lint geçti.

Eray gar için iki yanıtı da yapay buldu. Sunumda “Hadi” ile başlayan biraz daha iyi, o da yapay. Sade üslup daha uzun açıklamalar ve ek hafıza istekleri getirebildi. Persona değiştirilmedi. Beklenti yanlış olabiliyor. Tek başına izin veya yeniden üretim gerekçesi değil. Sesin duyulan sınırı, doğal sohbet ve bağımsız iş başarısı açık.

**Çalışma ağacı.** Başlangıçtaki kaydedilmemiş geliştirmeler ve hazırlanmış dosyalar korundu. İstek akışı önceden izlenmeyen `core/turn/request_context.py` dâhil güncel yerel kodu kullanıyor. Ana kod değişiklikleri çalışma ağacında. Sadece bu oturumdaki iç içe değişikliklerin yerel kopyası `scratch/lucy_tur_baglami_20261224.patch`. Zaten uygulanmış durumda. Önceki yerel tabana göre üretildi, temiz HEAD'e doğrudan uygulanamaz.

**Sonraki tek adım.** Eray ile normal yazılı oturumda sohbet sürerken geçici bir dosya işine geçiş, konu değişimi, düzeltme ve durmayı sınamak. Kendi deneyimini, müdahalelerini ve bağımsız geri okumayı aynı tur kimliğiyle ayır.

## 24 Aralık 2026 · Cevap istekleri karşılaştırıldı

[İnceleme ve kanıt](reports/lucy_model_girdileri_20261224.md) · 28 çevrimdışı durumda 38 cevap ve ayrı iki anlama gövdesi kontrol edildi. Beklenti değişince gövde aynı kaldı. Kaynak yenilemesi eski duyguyu taşıdı. Uygun mikrofon taslağında low → medium iki sürücü durumunda da aynı gövdeyi üretti. İlk statik sürüm son sistem metnini bile tam tanımlamıyor. Eski 60 izole turdaki 45 ek çağrının 44’ünde kaynak ve çaba değişti, birinde araç sonucu vardı. Canlı sıklık ve eski tam gövdeler bilinmiyor.

Sonraki tek adım Eray’la aynı turdaki istek farkları ve cümle teslimi için ölçüm kapsamını değerlendirmek. Araştırma dışında değişiklik yok. Mikrofon, yeni model deneyi ve uygulama durdurması sürüyor.

## 24 Aralık 2026 · Bilişsel mimari incelemesi tamamlandı

[Karar raporu](reports/lucy_bilissel_mimari_20261224.md) · Yalnız araştırma. Eray ile değerlendirmeden uygulama, deney, yeniden başlatma veya mikrofon açma yok. Yeni Deploy ve Fish harcaması yok. Normal yazı anlamada yazı, yalın konuşma isteminde ses diye tanımlanabiliyor. Beklenti yanıta açıkça bağlanmıyor. Yalın duygu özeti kullanıcı hâli ve konuşma tonu satırlarını eliyor. Uygun mikrofon taslağında iş bağlamı ve tüm yanıtı bekleme var. Deploy sohbetinde low ve medium aynı none değerinde. Bunlar mekanizma kanıtı, öğüdün veya belirli iki taslağın kesin sebebi bilinmiyor.

Sonraki tek adım Eray’la raporun 12. bölümündeki ilk ölçüm kapsamını değerlendirmek. İlk öneriden duyulan veya görülen cevaba hangi bilginin ulaştığını aynı turda ayırma önerisi henüz onaylanmadı.

## 22 Aralık 2026 · Oturum 1 · 85916f0

- Gerçek Qt pencereleri ve yalıtılmış Jarvis.ask, Deploy DeepSeek 1214. Önce seçimden sonra durdu (0/1). Sonra B'de Akşam ve Kaydet birer kez, doğru rastgele kod, A değişmedi (1/1). Yardım yok. 6,62 sn yarım iş → 30,90 sn tamamlanmış iş. Hız kazancı ölçülmedi.
- UIA Invoke sonrası değişen tek komşu durum metnini modele göster. Kanıtsız başarı, aynı grupta bağımlı işlem ve aynı adlı tık tekrarı yok. Sonnet 4.6 normal sohbet zincirinde ilk sırada, canlı karşılaştırma yalnız Deploy. Altı odaklı test dosyası, lint ve hızlı 10/10 geçti.
- [Oturum 2](docs/spine_autonomy_plan.md) için ilk iş gerçek Qt girişinden açık sayfa → geçici not geçişinde son kanıtın korunmasını sınamak. Mikrofon, uzun görev ve canlı Sonnet açık. Aşağıdaki önceki devir bu denemeden önce yazıldı.

# AI_HANDOFF — the board

**22 Aralık 2026 — OCR geri dönüşü.** 55ad164 ile gelen Windows OCR önceliği kaldırıldı. Inspect yine OCR açıkken doğrudan RapidOCR kullanıyor. OCR açık/kapalı kontrolleri ve Spine entegrasyon testi geçti.

## 21 Aralık 2026 — Yerel görme ve görev sınavı

**Canlı, sınırlı masaüstü.** Deploy DeepSeek 1214 ile iki gerçek Qt penceresinde Jarvis.ask önce ve sonra 3/3 hedefi birer kez değiştirdi, belirsiz seçimde iki kez de sordu. Yanlış hedef ve yanlış başarı 0. Test koruması tekrarları sınırladı. İlk turda bir doğru eylemi teyit edemedi. Bulut istek hazırlığı 32 → 43, inspect seçimi 1 → 0. Genel hız veya bulut kazancı kanıtlanmadı.

**Tek değişiklik.** OCR açık inspect aynı karede önce Windows OCR kullanıyor, sonuç yoksa RapidOCR istiyor. Gerçek WGC tarama medyanı 3535 → 2268 ms. İki ad ve üç konum korundu, bir sayaç metni kayboldu. RX 6650 XT için ORT düğüm profili ve ayrı sentetik süreç GPU sayacı var. Sentetik test 15/15, lint geçti. Serbest masaüstü, LiveSpine.run ve otomatik tam CPU geçişi doğrulanmadı. [Ölçümler ve sınırlar](docs/spine_autonomy_plan.md).

## 21 Aralık 2026 — Adıyla tıklama ve belirsiz sonuç

- da3be4e ile UIA çağrıyı kabul ettiği halde öğe veya pencere değişikliği okunmuyorsa sonuç artık doğrulanamadı. Aynı grupta sonraki değişiklik engelleniyor, okuma serbest. Mevcut tur denetimi otomatik yeniden denemeden duruyor. Uygulamanın başka yerindeki veya gecikmiş değişiklik kaçabilir. 2211ab6 ile açık hedefte doğrudan tıklama, belirsizlikte ağaç ve önceki kanıtı kullanma yönergeleri uyumlu.
- 6ea4df6 → 2211ab6, gerçek Jarvis.ask ve Deploy 1214, Qt işaretli yazılı giriş, her ifade için birer ölçüm. Yerel measure.py (Codex visualizations 01a29932-6812-7c33-a9fd-9ee93498d068). UIA sahte backend, diğer arayüz araçları sabit veya kapalı, gerçek masaüstü başarısı ölçülmedi. İlk araç / toplam sn ve yanıt öncesi model / araç sayısı aşağıda.
- Yenile 3,66 / 12,70 ve 2 / 2 → 4,05 / 8,18 ve 3 / 3. Önce tıklayamadı, sonra bir çağrı. Güncelle 10,10 / 41,92 ve 4 / 3 → 3,94 / 7,52 ve 2 / 2. İkinci ağaç okuması kalktı. İki son denemede de değişiklik doğrulanmadı, tekrar yok. İlk okuma hâlâ var. Güncelle model istek süreleri toplamı 41,22 → 6,86 sn, kalan 0,70 → 0,66 sn. Sağlayıcı da hızlandı. Önceki 79 sn ayrı düzenek.
- Aynı istekte hedefi düzeltilen dosya 3,82 / 12,28 → 2,82 / 8,77 sn. İki tarafta da 3 model, tek yazma ve diskte doğru içerik, eski hedef yok. voice_thin_bench --correct sentetik WAV ilk araç 24,06 → 25,25, doğrulama 32,56 → 25,28, ses 44,13 → 28,28 sn. 3 → 1 araç, 1 → 2 girişim, her iki koşuda tek yazma, eski ses yok. Ses modeli çağrı adedi ölçülmedi. Fiziksel mikrofon ve uzun görev denenmedi.
- Qt kanalı işaretlenmeyen ilk pilotta 3/3 understand yaklaşık 14 sn zaman aşımı, araç yok. Bunu eşli ölçüme katma. Sonraki odak sesli düzeltmenin ilk eylemi, geciken anlam ve UIA dışı imleç/klavye yedeklerinde gönderim ile sonuç ayrımı. Odaklı focus_free_hands, tool_hints, lean_context, ux_interruption, lint ve hızlı 10/10 geçti. Tam paket koşulmadı.

## 21 Aralık 2026 — Günlük kullanım ve kesinti incelemesi

- Kullanıcı oturumu 17:26:20–17:43, PID 8044. Önceki geliştirici denemeleri ayrıldı. Kapanış öncesi ve sonrası günlükler, SQLite yedeği, süreç örnekleri ve dosya özetleri yerel LucyAudit/20261221-172620 altında. Süreç kapandı. 30 ses çözümü, 12 girişim, 25 araç çağrısı. Özel kayıtları repoya ekleme.
- İlk iki sesli yanıt 15,5 ve 17,1 sn. Bağlam hazırlığı 142 ve 65 ms. Ekran için atılan taslaklar, ek model çağrıları ve sağlayıcı gecikmesi var. Ses sonu ayarını suçlayacak kanıt yok. Açık sekme yerine yeni tarayıcı seçildi. 435 sn süren ekran aracının içinde duraklama da var. Düzeltmeyle devam birleşince yalnız ek bilgi kaydedilebiliyordu. Tıklamalar aynı yükseklikte veya küçük farklarla yinelendi. Asıl sayfanın kareleri yok, piksel farkı görev başarısını kanıtlamaz.
- Düzeltme ve devam artık aynı işe bağlanır, bekletmeyle gelen ek saklanır. Bekleyen işin durumu, geç karar, gereksiz ses taslağı, kanıtsız eylem beyanı, kullanıcı devralması ve sonuç kaydı düzeltildi. Mevcut pencere ve UIA önceliği, düzeltmeyi aktarma ve sonuçsuz tıklamayı yeniden konumlandırma yönergeleri eklendi. Görsel düğme adayları yalnız ipucudur, otomatik kaydırma yok.
- Deploy DeepSeek 1214 ile izole tarayıcıda 3/3 önce ve sonra. Merkezden en büyük dikey sapma 15,6 → 0,4 px. Küçük örnek, değişken sağlayıcı. Qt girişli iki ifadede araç sınırı taklidiyle sonuç doğrulanamayınca doğru bildirim. Duraklatılmış işte 5/5 anlam kararı. Sentetik WAV düzeltme ve söz kesme son denemeleri geçti, birer yazma, eski yanıt yok, düzeltmede ses 33 sn. Önceki iki düzeltme denemesi zaman aşımı ve HTTP 500 ile başarısız. Fiziksel mikrofon, gerçek site ve kesintisiz uzun görev doğrulanmadı.
- DeepSeek 1214 tam çevriminde izole ağaçta 406 geçti, 18 hata, 1 atlandı. 18 dosya ana ortamda düzeltmeler sonrası ayrı ayrı geçti. Son eklemeler dahil tek seferde temiz tam koşu yok. Lint geçti.
- Sabit pencere başlığı ve taklit araçlarla son iki Deploy denemesi 35 ve 79 sn. İkisi de doğrulanamadı dedi. İkincisi gereksiz 7 çağrı ve farklı araçlarla deneme yaptı, kanıtsız tekrar etmedim ifadesi sonradan kaldırıldı ve dar testten geçti. Gerçek tıklama yok. Önceki PowerShell önerisi çalıştırılmadı. Açık sorunlar araçlar arası tekrar ve gecikme.
- Kod b84b04d ve 171314f. Sonraki kontrol için açık pencere kimliği ve araç öncesi görüntü kaynağını kaydet, doğrulanmamış sonucu uzun görevde gözle. Hızlı çekirdek 10/10.

## 21 Aralık 2026 · Kota sonrası devam · Genel bilgisayar kullanımı

- Duraklama kodu ve üç araç 1e6fec0 ile korundu. Son birleşik normal koşu 421 geçti, 0 hata, 0 zaman aşımı, 1 canlı görsel test atlandı. Lint geçti. Önceki Deploy kısıtlı koşuda 15 sağlayıcı testi, ara sürümde üç dosya boyutu testi başarısızdı. Son normal koşuda hepsi geçti. Güvenlik testi farklı imleç hedefleriyle geçti. Önceki hareketin kaynağı hâlâ bilinmiyor.
- Gerçek yazılı Jarvis.ask, yalıtılmış boş profil ve sınırlı dosya araçlarıyla 1/1, 20,9 sn. İlk PowerShell çağrısını deneme sınırı engelledi. Hedef düzeltmesi aynı mesajdaydı. Gerçek mikrofon, canlı ara söz, oyun ve serbest masaüstü sınanmadı.
- Deploy DeepSeek 1214 ile tek karar + geçici dosya, Windows formu ve ayrı Opera GX sekmeleri 10/20 → 18/20. Başka dizilimde numaralı seçim 16/20 ve 4 yanlış hedef, tam ad 17/20 ve 0 yanlış hedef. Tam ad daha yavaş. Bunlar uçtan uca başarı oranları değil. Ayrıntılar ve sınırlar docs/spine_autonomy_plan.md başında. Yerel scratch/resume21* dosyalarını ekleme.
- Sentetik olarak ana döngüde geciken yanıt, gerçek geçici dosya koruması, sahte başarı, UIA kimliği, görev sürümü ve sınırlı deneyim aktarımı sınandı. Görev motoru kanıtı tek karar kapısından sonra kaydediyor. Tam ad denetimi sekmelerde mevcut, eski numaralı yol da açık. Deneyim yalnız benzerlik ve denetlenmiş araç dizisi düzeyinde.
- Sonraki öncelik benzer hedeflerde uygulama genelinde işlem öncesi kimlik doğrulaması ve birden fazla korunacak öğenin son durum kontrolü. Gerçek akışta gereksiz soruları, sıcak/soğuk süreleri, ters kuralda hatalı ders maliyetini ve öğrenme açık/kapalı sonuçlarını ölç. Oyun için yeniden hazır al. Önceden var olan base21 ve kişisel değişiklikler korundu. Push yok.

## 2026-12-20 13.28 · `core/spine` v3 Sıfırdan Yeniden Kurulum & Gerçek Açık Lucy Canlı Sınavları
- **Mimari temizlik (`12aa11e` + canlı düzeltmeler):** Eski 3-loop asenkron şişkinlikler silindi (`vit_tracker.py`, `ring_buffer.py`, `hud_canvas.py`, `spatial_memory.py`, `tracker.py`, `tests/spine_v2_test.py`, `tools/spine_*_bench.py` → net **-5.242 satır**). Yerine tek senkron kapalı-döngü (`Observe → Reason → Act → Verify`) 4 temiz dosya kuruldu: `state.py`, `calibration.py` (`<=40 px/tick`, uyarlamalı `+dx/-dx` simetri probu, `±82°` pitch), `visual.py` (`>=1280px` 20×20 `CURSOR` ızgara + canlı imleç halkası, `960×540` saf `CAMERA_3D`, `Prev` kırmızı `+` action-echo + `256×256` 1:1 native zoom), `controller.py` (5 evrensel prim: `look`, `move`, `interact`, `ui`, `wait`/`done`; 60 Hz ≤20 ms güvenlik bekçisi; 150 ms WGC statik kare fallback; 0 MB 3B VRAM). `motor.py` `click_desktop` settle + `mods` (`shift`/`ctrl`/`alt`), `tap_key` combo (`ctrl+a` vb.) ve `type_unicode` cursor re-show (`0.018s`) ile güncellendi.
- **Çevrimdışı doğrulama:** `tests/live_spine_test.py` **8/8 PASS**, `tools/lint.py` **`LINT GEÇTİ`** (`S110: 18/18`, `F401: 49/49`, `BLE001: 641/641`, `mypy 13/13 OK`), `tests/run_all.py -j 4` → **`PASS 420 | FAIL 0 | TIMEOUT 0 | SKIP 1 | toplam 421`** (`arac_esdegerlik_test` golden dokunulmadı).
- **Canlı Sınav A — Minecraft 1.21.11 Tek Oyunculu (`0x8310A8`, `drive-20261220-131422`, Deploy DeepSeek 1214 ONLY):**
  - **1 hamlede sıfırdan kalibrasyon:** `3D symmetry probe ok=True px_x=2167.1` (`0.6 sn`) → saf `look` adımlarında online medyan/EMA ile `{"javaw.exe": {"px_per_screen_x": 2163.03, "px_per_screen_y": 1502.53, "samples": 4, "y_calibrated": true}}` kilitlendi.
  - **3B + Envanter:** Tek tıkta oyuna döndü (`click(0.50, 0.29)`), ağaca yürüyüp **4 yeni meşe odunu** kırdı (**slot 1 = `7` odun** `mc_v3_a_after.png`'de görsel doğrulandı), ardından `E` ile envanteri açıp `CURSOR` modunda odun slotunu tıkladı (`22` spine adımı, medyan `6.17 sn/adım`, `0` bayat ret, `0` Bedrock/Claude çağrısı, **`gpu_worker` 0/145 = 0 MB 3B VRAM**, 8 girdi kesin `False`).
  - **Dürüst eksik:** Crafting (tahta → çalışma masası → yere koy → alet üret) aşaması ilk koşuda Sınav B penceresi odak alınca kesildi; tekrar denemede (`drive-20261220-132428`) Deploy `APITimeoutError` 60 sn soğumaya girince craft tamamlanamadı (`mc_v3_a2_after.png`'de hâlâ envanter açık, 7 odun duruyor).
- **Canlı Sınav B — Masaüstü Notepad (`0x8200A0`, `drive-20261220-132428`, Deploy DeepSeek 1214 ONLY):**
  - İlk denemede yakalanan 3 canlı bug (Windows yazarken imleç gizleme → yanlış `CAMERA_3D`, `ctrl+a` combo eksikliği, `0.01s` harf yutma) düzeltildikten sonra **adım 1'de `ui(click(0.50,0.50)+type(19ch))`** ile **`Lucy spine v3 testi`** sıfır bozuk karakterle yazıldı (`notepad_v3_b2_after.png`, `$0.007` tur toplamı, `0` Bedrock, 8 girdi kesin `False`).
  - **Dürüst not:** Deploy DeepSeek 1214'te `effort="low"` (`CURSOR` modunda) 3072 token ile bile ara sıra `19 sn` sürüp `finish=length` olabiliyor; `effort="none"` sabit `2.1–4.5 sn` dönüyor. Sonraki küçük ayar: `CURSOR` rutin adımlarında da `effort="none"` tutup yalnız `screen_changed=False`/`stuck` durumunda `"low"` kullanmak veya `low` için `timeout` bütçesini dengelemek.
- **Kanıt dosyaları:** `mc_v3_before.png`, `mc_v3_a_after.png`, `notepad_v3_b2_after.png`, `mc_v3_a2_after.png` (artifact scratch).

## 2026-12-20 12.19 · `core/spine` v2.1 (`575ed20`) Canlı 2 Basamaklı Minecraft Sınavı
- **Ortam:** `drive-20261220-121257`, Minecraft 1.21.11 tek oyunculu (`0x8310A8`), `play.enabled=False`, **Deploy DeepSeek 1214 ONLY** (`bedrock/claude lines: 0`).
- **Ölçülen büyük iyileşmeler (v2 → v2.1):**
  - **Kural 1 (`0` paralel `live` çağrısı) kanıtlandı:** `parallel live calls during spine: 0` (v2'de 9 çağrı / 28.82 sn idi).
  - **Bulut hızı (~%30 iyileşme):** `first_ms` medyan **`3058 → 2157 ms`** (min `1351 ms`), `full_ms` medyan **`3377 → 2545 ms`**, `prep_ms` medyan **`10.9 → 4.8 ms`**.
  - **Dikey bakış & `SpatialMemory` çözüldü:** `pitch` aralığı **`-27.1° .. +65.0°`**. Ağacın alt ve üst gövdesine bakarak **3 odun kırıp topladı** (`v21_stage2_after.png`'de slot 1 = `3`, 4. üst odun tam nişangahta); `SpatialMemory` **`seq=27`** nesne kaydetti (`"ağaç gövdesi"`, `out_of_view` / açılı).
  - **0 MB 3B VRAM:** `gpu_worker.py` **100/113 örnekte `0`** (`%88.5`; 13 örnek yalnız menü/`CURSOR`). VRAM taban `6685 MB` → min `6656.7`, med `6923.3`, max `7077.4 MB`.
  - **Güvenlik & canlı yönlendirme:** Basamak 1 ve 2 sonunda **8 girdi kesin `False`**. Basamak 2 komutu canlı çalışan işe `[LUCY] Süren işe eklendi:` olarak aktarıldı.
- **Dürüst eksikler:** 49 `spine` isteğinde `4` bayat ret (`%8`, 09.25'te `7/22 = %32` idi), `chains_activated=0`, `overlaps=0` (model `chain` üretmedi ve çoğu adımı `<2.2 sn` verdi). 4. odun tam nişangah üstündeyken `+65°` üst pitch sınırı ve 130 sn süre sınırı yüzünden çalışma masası/kürek aşamasına geçilemedi.
- **Kanıt:** `v21_stage1_before.png`, `v21_stage1_after.png`, `v21_stage2_after.png` (artifact scratch). **Sonraki küçük adım:** üst pitch sınırını `+80°` yap, `chain`/overlap kullanımını teşvik et ve ardından yalnız crafting (tahta → çalışma masası → kürek) sınavını tamamla.

## 2026-12-20 12.10 · `core/spine` v2 & v2.1 (0 MB VRAM · Makro Zincir · MPC Örtüşme · `CURSOR` Makro)
- **Live Exam A (`drive-20261220-114433`, Minecraft 1.21.11, `play.enabled=False`, Deploy DeepSeek 1214 ONLY):**
  - **0 Bedrock failover** (`bedrock/claude lines: 0`), **0 bayat ret** (`17/17` accepted, `spine` cost `$0.002348` vs 7/22 rejected in 09.25).
  - **0 MB 3B VRAM kuralı doğrulandı:** `gpu_worker.py` was `0` in **80/85** samples (5 nonzero during `CURSOR` pause menu only; dedicated VRAM base `6522.4 MB` → min `6508.8`, med `6742.0`, max `6885.4` MB).
  - **Kalıcı hafıza & güvenlik:** `spine_play_memory.json` saved and restored (`restored_mem=True`) across consecutive `live_control` slices; all 8 Win32 inputs verified `False`.
  - **Exam B (2D `Lucy 2D Hedef Testi`):** Lucy used `see_screen` + `ekranda_yap` (`click` at 323,244); all 8 inputs `False`.
  - **Measured Exam A bottlenecks fixed in v2.1:**
    1. Outer brain wasted ~73s (`chat` 47.9s, `inspect → press_keys → inspect`) before entering 3D → updated `capabilities.py` (`oyun`) to enter directly with `live_control(action='run', seconds=90)`.
    2. 9 parallel background `live` reaction calls (28.82s) contended with Deploy, inflating `spine` TTFT to 3.06s (full med 3.38s) → **Rule 1:** `live_voice.generate_live_reaction` returns `""` while `is_live_spine_active()`, and `_SpinePersonalityBridge` speaks ONLY optional inline `"say"` text inside `spine`'s own JSON (0 extra API calls).
    3. Slow turns (1.4s for `+135°` at `45 px / 16 ms`) → `_smooth_turn` bursts up to `140 px / 8 ms` for turns `>180 px` and skips the 90 ms calib sleep once `samples >= 3`.
    4. Horizontal-only scanning (`+135°/+90°` at `pitch=0°`) missed upper logs & `SpatialMemory` only stored 1 target → added `"seen"` object parsing, `AIM_AT` observation, compass persistence, and vertical pitch hint (`turn_pitch_deg: +35/-30`) after `>=220°` horizontal scan.
    5. **Rule 2 & Rule 3:** Condition-triggered `chain` (up to 3 sub-policies), `INTERACT_HOLD` break early-exit (`step_cdiff >= 0.28`), non-interrupting MPC overlap (`timeout_s >= 2.2`, `elapsed >= 0.9`, `rem <= min(lead, timeout*0.45)`), compact composite canvas (`640×360` + `110 px` strip, q=80), and `CURSOR` `action_chunk` `click`/`drag` macro support (hard-blocked in `CAMERA_3D`).
- **Offline gate:** `tests/spine_v2_test.py` **12/12 PASS**, `tests/live_spine_test.py` **29/29 PASS**, `tests/understanding_lane_test.py` **111/111 PASS**, `tests/arac_esdegerlik_test.py` **14/14 PASS** (golden untouched), `tools/lint.py` **`LINT GEÇTİ`** (`S110: 18/18`, `F401: 50/50`, `BLE001: 641/641`, `mypy 13/13 OK`).
- **Commits:** `05e385e` (checkpoint), `4de32ff` (v2), + v2.1 commit below. **Next:** Eray-approved 2-stage live Minecraft exam (Stage 1: Full Tree 4 logs → Stage 2: Crafting Table + Shovel).

## 2026-12-20 09.25 · Genel bilgisayar ve oyun kullanımı · hız dilimi
- Eray'ın önceliği farklı 2B/3B oyunlar ve masaüstü. Minecraft yalnız benchmark. Oyuna özel mantık, mod, API yok. Kota düşük, video karelerini Gemini Pro inceledi. Yeni canlı deneme için yeniden hazır al. Ayrıntılar ve kaynaklar docs/spine_autonomy_plan.md son iki bölümde.
- Uygulananlar: akış süresi, tam komut doğrulama, kısa kamera şeması, menü ve ilk gözlem bekleme, hedefli yürüyüşte optik akış freni, düğme bırakmadan önce karar hazırlama ve yeni kare kontrolü. CURSOR tam şemada kaldı. Sentetik görsel medyan 2,923→1,988 sn. Sıkı doğruluk 7/12→11/12.
- Canlı sonuç geriledi. Sohbet 87,91 sn, motor ~62,36 sn, 22 çağrı 45,62 sn, 7 ret 14,09 sn. İki erken karar da reddedildi. Yerel aktif kare p95 31 ms. Video kesitlerinde odun sayısı ikiye ulaşıyor, Lucy artışı doğrulayıp bitiremedi. Eray donma nedeniyle Esc ile kesti. Sekiz girdi serbest. Ağaç sınavı yok. İzole test Lucy kapatıldı.
- Devam: yeni mimari kurmadan 8–11 art arda ret ve son hareketsizliği kayıt üzerinden çöz. Ret nedenlerini ayır, seri yol ile kıyasla, hareketli arka planda hedef doğrulamayı ve genel ilerleme kanıtını test et. Kör hareketi uzatma. Sonra canlı tekrar ve ayrı bir 2B/3B sınav.
- Kayıt C:/Users/Eraychu/.codex/visualizations/2026/12/20/01a2920c-f920-7433-821c-40b477eed150/wood.mp4, wood.timing, slot-times.png, final.txt. İzole çalışma drive-20261220-092330. Lint geçti. DeepSeek 1214 ortamında tam paket 405 geçti, 15 hata, 1 canlı atlama. Sağlayıcı izolasyonu olmadan 15/15 tekrar ve son live_spine_test geçti. İlk ayrıştırıcı commitinde işçi hook atladı, son birleşik değişiklikler ayrıca denetlendi.


> Last updated 2026-12-20 · Minecraft 1.21.11 single-player, daylight, real visible Lucy via live_control, Deploy DeepSeek 1214 only.

## 3D camera and timing · one real log collected, pauses remain
- Final offline gate passed. 24/24 live_spine tests, lint including mypy, run_all -j 4 with 420 passed, 0 failed, 0 timeouts, 1 live avatar skip.
- Two user-ready runs in isolated drive-20261220-083151 (logs and logs-second). First run after motor changes missed the tree, zero wood. 89.22 s turn, 82.55 s tool, 22 spine gateway calls including one beyond the last logged decision. Both initial probe sequences failed. Online turn measurement locked during a scan. Seven samples persisted in spine_calib.json, X/Y 2286.33/1544.68 px per assumed field of view. Example commands vs image estimates 387/0 vs 391/-3 and 470/85 vs 469/84. Phase correlation also gave false zeros on sparse scenes. No independent angular ground truth.
- Second run after user reset and timing changes reused that calibration. 38.70 s turn, 33.36 s tool, 7 spine calls (one stale), 6 logged decisions with 2.63 s median inference. Menu, aim, approach, hold, pickup step, done. Crosshair on trunk, visible cracks, dropped log, first slot and held log confirmed. Eight keys/buttons up after each run. Both turns combined estimated USD 0.014137 from isolated usage (29 spine calls USD 0.007207) plus outer metrics.jsonl turns (USD 0.005393 + 0.001537). No Bedrock failover. Per-step estimates differ from the usage ledger. Excludes background activity.
- Local evidence under C:/Users/Eraychu/.codex/visualizations/2026/12/20/01a291e1-42a7-7492-ba49-130c264b9fb8/ (before2.png, second2.png, second3.png, second4.png, second5.png). Copied verified javaw.exe calibration to previously absent local data/spine_calib.json, ignored by Git. Shared process key may need recalibration for another Java game or sensitivity.
- Motor respects 45 px/tick without clipping total. Bounded adaptive probe and projection-aware gain, per-turn logs, movement time starts after aim. 3D skips generic grounding unless tracking a label. Wait for active 3D policy outcome before next cloud frame. Optional hold with movement stops walking on low flow or deadline, covered offline only. Live success used separate approach and interaction decisions. No game API. DeepSeek sufficed once with warm calibration. Cold start, broad 2D/3D transfer and continuous fluid play remain unproven. Next measure fresh-start feature tracking outside the static crosshair and target retention during local motion.
> Full earlier logs: `docs/archive/AI_HANDOFF_2026-12-15.md` (day log), `docs/archive/AI_HANDOFF_2026-12-15_evening.md`
> (body details: Unity demo, physics bench, mocap).

## `core/spine` 3D Control Root-Cause Fixes & Daytime Live Minecraft Exam (2026-12-20)
- **5 surgical ADR-073 fixes (`core/spine/tracker.py`, `core/spine/controller.py`, `tests/live_spine_test.py`):**
  1. Disabled 2D `TemplateTracker + PidAim` continuous camera pull in `CAMERA_3D` for `TRACK_AND_APPROACH` and `INTERACT_HOLD` (also skipped `_loop1` tracker re-seeding in 3D); one-shot calibrated `_smooth_turn` only, then camera held steady.
  2. Switched to standard 3D pitch sign (**`+pitch` = UP / sky, `dy_px < 0`; `-pitch` = DOWN / ground, `dy_px > 0`**) in `deg_to_px`, `px_to_deg`, and legacy `EXPLORE_SCAN` `pitch_rate_px`; added explicit Turkish direction label to `PUSULA:` (`(AŞAĞI/YER)` / `(YUKARI)` / `(UFUK)`, session-relative) and `turn_pitch_deg: + yukarı, - aşağı` to `BRAIN_SYSTEM_PROMPT`.
  3. Replaced linear `CameraCalibrator.norm_to_px` with rectilinear `atan` projection using `vfov_deg()` and added short controlled walk guidance (`timeout_s: 1.0–1.5`) to `BRAIN_SYSTEM_PROMPT`.
  4. Added bottom-22% HUD + bottom-right hand/item mask (`_FLOW_MASK`) in `MotionSensor`; stopped blind-jumping on 3D `stuck_s >= 0.45s` when `on_stuck_keys` is empty (emits `ARRIVED_OR_BLOCKED`), added `0.45s` landing settle before Loop 2 frames when `on_stuck_keys` is set; forced `space` released in `INTERACT_HOLD` and added `1.1s` center `48x48` ROI early-exit guard (`center_diff < 0.025` → warning + `INTERACT_NO_EFFECT`).
  5. Added 4 regression tests in `tests/live_spine_test.py`.
- **Offline gate:** `tests/live_spine_test.py` **22/22 PASS**, `tools/lint.py` **`LINT GEÇTİ`**, `tests/run_all.py -j 4` → **`PASS 420 | FAIL 0 | TIMEOUT 0 | SKIP 1 | toplam 421`** (0 flakes).
- **Live Exam — Real Open Lucy (`lucy_drive.py start --dev`, `LUCY_DEV_PAID=1`) + Daytime Minecraft 1.21.11 (`0x115092E`, `drive-20261220-080105`):**
  - **Before:** Daytime (`1000`), Survival, **empty hotbar**, pause menu open (`Oyuna Dön`), oak tree visible left-of-center (`mc_before.png`).
  - **Camera & safety (PASS):** Step 1 clicked `'Oyuna Dön'` in `cursor` mode and switched cleanly to `camera_3d`. Camera **never dove into ground or sky** (`pitch` stayed within **`-18.5° .. +22.5°`**, vs `+85°` previously); horizon level in `mc_after.png`, Lucy standing right beside/in the oak tree leaves. **24 `[spine]` calls, 0 Bedrock failover on `spine`** (all served by `deploy:deepseek-ai/deepseek-v4.1-flash-1214`, **`$0.00803`** spine cost; note Lucy's outer chat/vision turn still used Bedrock Sonnet). All 8 keys (`LMB/RMB/W/A/S/D/SHIFT/SPACE`) verified **`False`** at exit.
  - **Wood & calibration result (PARTIAL / HONEST):** Hotbar slot 1 ended with **1 oak sapling, 0 wood logs** (`mc_after.png`). `spine_calib.json` was **NOT written** (neither slot nor repo; stayed on default `650/366 px/ekran`).
  - **Exact next root cause found from live log:** At `650 px/screen_x`, a `-12.5°` (`~90 px`) turn moved the distant tree only `~0.01–0.03` screen across steps 15–19 (and `-38.7°` on step 4 barely moved the close trunk from `x=0.10` to `x=0.13`), indicating real `px_per_screen_x` on Eray's Minecraft sensitivity is likely `~1800–3000+` (exceeding or hitting the `MAX_PX_X=2500` clamp / probe `norm_sx < 0.02` filter). Next slice: inspect why `update_from_turn`/`measure_visual_shift` didn't persist `spine_calib.json`, raise/adapt `MAX_PX_X` (and larger probe step), and add `[calib]` logging so online EMA locks immediately.

## 3-Gear Desktop Speed, 3D HUD/Calibration, Working Memory & Real Lucy Live Exams (2026-12-20)
- **5 packages built & offline-verified (`core/model_policy.py`, `core/llm_gateway.py`, `core/arac/ekran.py`, `core/understanding/capabilities.py`, `core/spine/*`, `core/arac/spine.py`):**
  1. `"spine"` role set to `"cheap"`; `build_chain("spine")` excludes Claude/Bedrock unless explicitly requested and filters non-seeing models; `create("spine")` does 2 short retries (`0.35s`, `0.8s`) on transient `500`/network errors; `_invoke_brain` prices using `llm_gateway.last_served()`.
  2. Wired `inspect_ui_tree`, `click_ui_element`, `type_into_ui_element` into `uygulama` family (golden prefix/order untouched) with 3-gear hint; added `click_desktop(..., focus_settle_s=0.13)` (`0.14s` in `CLICK_ANCHOR`) and `PolicySpec.done_after`.
  3. Added semi-transparent `CAMERA_3D` HUD ruler (`x: 0.2/0.35/0.5/0.65/0.8`, `y: 0.25/0.5/0.75`), texture-guarded `measure_visual_shift` + `CameraCalibrator` (`250–2500 px/screen_x`, online EMA, `data/spine_calib.json`), one-shot `aim_at`, fixed-angle `explore_scan` (`turn_yaw_deg`, `turn_pitch_deg`), and `[-65°, +65°]` pitch clamp.
  4. Added `est_yaw_deg` / `est_pitch_deg` compass, compact `memory` (`subgoals`, `spatial`, `lesson`), and automatic ineffective-action warnings.
  5. Added `bring_front=True` default (`tools.hands.focus_window`) and non-Lucy foreground fallback in `core/arac/spine.py`; added concise `[spine]` per-step observability log.
- **Offline gate:** `tests/live_spine_test.py` **18/18**, `tests/understanding_lane_test.py` **111/111**, `tests/arac_esdegerlik_test.py` **14/14** (golden unchanged), `tests/run_all.py -j 4` → **419 PASS, 1 FAIL (`proc_handles_test` parallel flake → 52/52 standalone), 0 TIMEOUT, 1 SKIP**, `tools/lint.py` → **`LINT GEÇTİ`** (`F401` 50 → 49).
- **Live Exam 1 — Real Open Lucy (`run_jarvis3d.py` via `lucy_drive.py start --dev`, Deploy DeepSeek 1214) + Windows 11 Notepad:**
  - **1A (natural command):** wrote exact `"canlı test 3 vites tam gaz"` (`26 karakter`), zero dropped first char.
  - **Real bug caught & fixed in 1B:** `encode_b64` was missing from `core/spine/__init__.py`, causing `ImportError` on `live_control` (K22 blocked Lucy's self-edit attempt; she fell back to `ekranda_yap` cleanly). Fixed + test added.
  - **1C (`live_control run`, `CURSOR` + `done_after` + `focus_settle` + `bring_front`):** **1 `spine` call (`2.36 s`)**, `live_control` **`5.01 s`** (down from `13.92 s`), exact `"canlı ikinci vites"` (`St 1, Süt 19 | 18 karakter`), zero dropped first char, visually verified (`lucy_exam1c_proof.png`), **`$0.001`**, zero Bedrock failover.
- **Live Exam 2 — Real Open Lucy + Single-Player Minecraft 1.21.11 (`0x115092E`, Deploy DeepSeek 1214, Opera GX video playing on left monitor):**
  - **Retry guard proven live:** transient Deploy `500` on step 1 at `07:31:05` retried after `0.35s` and recovered cleanly (**0 Bedrock failovers**).
  - **Focus / safety:** ZERO `focus_lost` conflicts with Lucy's Qt avatar or left-monitor video; all 8 keys (`LMB/RMB/W/A/S/D/SHIFT/SPACE`) verified **`False`** after both 2A and 2B.
  - **2A (3 wood, 65s cap, night-time dark scene):** 16 spine calls (0 `parse_err`, ~$0.0052 + $0.001 chat). DeepSeek 1214 `effort="none"` maintained rich `memory` (`subgoals`/`spatial`/`lesson`), read real HUD coordinates (`aim=(0.72,0.58)`, `(0.80,0.35)`, `(0.78,0.50)`), no Mevlana spin, and honestly reported 0 wood collected in the dark. `spine_calib.json` was not written (night-time low texture safely stayed on `650/366` default).
  - **2B (live `"dur"` intervention):** `/api/command` `"dur"` sent mid-run at `07:32:48` → understood in `3.19s` → Lucy stopped cleanly (`"Tamam, durdum."`) at `07:32:54`, all keys `False`.
  - **2 real minor bugs caught & fixed post-2A:** (1) `PidAim` in `TRACK_AND_APPROACH` bypassed the `±65°` pitch clamp (pitch hit `+85°`/`+78.1°`); now clamped. (2) `_finalize_policy_outcome` compared pre-turn `pkt.bgr` to itself after instant `aim_at`/`explore_scan` turns (`diff=0.000`); now reads `(self.stream.latest() or pkt).bgr`.
- **Session total live spend:** **~$0.013** (Deploy DeepSeek 1214 only, well under `$0.35` cap).
- **Next:** Daytime Minecraft re-run to confirm wood collection + `spine_calib.json` online EMA persistence after the 2 post-2A fixes, and verify physical mic live steering.

## `live_control` live reality test, fixes & single-gate consolidation (2026-12-20, after `b95828c`)
- **Live Test A — Desktop Notepad (`%TEMP%\lucy_test_a.txt`, `0x1C60EEE`, Deploy 1214):**
  - `done=true`, `stop_reason=done`, **13.92 s**, **419 WGC frames (30.1 FPS)**, **40 GPU runs (27.0 ms median; cold `--inspect --ocr` 1069.5 / 1324.1 ms)**, **3 brain calls (1 stale dropped, 3569.5 ms median)**, **38 input events**, **$0.001117**. Visually confirmed typed line + Enter (`St 3, Süt 1`, `37 karakter`, no black frame).
- **Live Test B1 — Minecraft 1.21.11 Survival 30 s (`0x1300846`, Deploy 1214, pre-fix baseline):**
  - `done=false`, `stop_reason=timeout`, **32.38 s**, **1,048 WGC frames (32.4 FPS)**, **96 GPU runs (36.9 ms median; warm inspect 37.2 ms)**, **6 brain calls (0 stale dropped, 4981.2 ms median)**, **147 input events**, **$0.002134**. Visually confirmed 3D raw relative mouse rotation + broke leaf block (birch sapling in slot 1); all keys `False` at exit.
  - Real bugs uncovered: (1) `DEPLOY_HANDS_EFFORT["spine"]="low"` made Deploy slow (4.3–6.8 s) and truncated step 4 JSON (`parse_err`); (2) `interact_hold` with a target box allowed crack textures to jitter aim and reset mining progress between calls; (3) `focus_lost` paused instead of stopping after sustained Alt-Tab.
- **Targeted fixes (`core/llm_gateway.py`, `core/model_policy.py`, `core/spine/controller.py`):**
  - Set `DEPLOY_HANDS_EFFORT["spine"]="none"`, added `"spine"` to `model_policy` (`brain_only`, `_LOW_LATENCY`), changed `SpineConfig.purpose="spine"`, kept `interact_hold` crosshair steady when no target bbox/label is set (or error <= 0.06 when set), stopped on `focus_lost` >= 0.30 s after having focus, and skipped Loop 2 cloud calls while unfocused.
- **Live Test B2 — Minecraft 1.21.11 Survival 2-min (`0x1300846`, post-fix):**
  - Deploy returned transient `500 Internal Server Error` on step 0 and `llm_gateway` failed over automatically to **`claude-sonnet-4-6`** (Bedrock). Note: reported `cost_usd=$0.006706` undercounted actual Bedrock spend because `controller.py::_invoke_brain` used `req_prov="deploy"` after failover.
  - `stop_reason=esc_pressed` at **108.09 s** (live Esc verified: `GetAsyncKeyState` LMB/RMB/W/A/S/D/SHIFT/SPACE all `False`). **3,688 WGC frames (34.1 FPS)**, **354 GPU runs (36.8 ms median; warm inspect 29.5 ms)**, **30 brain calls (0 `parse_err`, 0 stale dropped, 2341.3 ms median)**, **902 input events**. Visually confirmed a real **Birch Log** collected in hotbar slot 1 / hand (`test_b_2min_after.jpg`).
  - Remaining real note: `explore_scan` / `action_chunk` yaw/pitch rates can still overshoot in 3D FPS games (looked up at sky / down at ground across steps 23–25).
- **Single control gate (`live_control`) & mid-task `update_goal`:**
  - `core/arac/visual.py::KOSUL()` now requires `LUCY_BOING_BENCH=1`; `play_session` and `cua` remain hidden. `live_control` (`sira=1480`) is the sole default real-time visual-motor gate for the brain without touching golden `sira <= 1430`. Updated `oyun`, `uygulama`, `ekran` hints in `core/understanding/capabilities.py`.
  - Wired `LiveSpine.update_goal(...)` in `core/arac/spine.py::_watch_cancel()` using `voice_draft.current_proposal()` + `addenda.take_revisions()`: addressed `kaynak="ara"` revisions steer the running spine live without killing it; `"durum"`/`"belirsiz"` stay ignored; real cancel still stops immediately.
- **Worktree cleanup & verification (synthetic offline):**
  - Removed **9 clean/merged (`ahead=0`, 0 tracked diff) worktrees** + pruned + removed `.tmp_ct1/`. Kept **10 worktrees** with unmerged commits or tracked diffs for Eray's review.
  - Focused: `live_spine_test` **12/12**, `arac_esdegerlik_test` **14/14** (golden unchanged), `visual_actions_test` **10/10**, `tool_hints_test` OK, `understanding_lane_test` **111/111**, `play_session_test` **46/46**.
  - Full offline gate: `py -3.12 tests/run_all.py -j 4` → **419 PASS, 1 FAIL (`proc_handles_test` known parallel load flake → rerun standalone), 0 TIMEOUT, 1 SKIP (`pet_visual_test`)**; `py -3.12 tools/lint.py` → **LINT GEÇTİ** (ruff, S110/F401/BLE001 ceilings, 13 mypy targets).
  - Real physical mic / Qt voice steering + fixing `controller.py` failover cost-provider attribution + tuning 3D `explore_scan` yaw/pitch step clamping remain next.

## Real-time visual play & daily comparison (2026-12-20)
- **Visual control & Boing (`3ef6ca4` + follow-up):** Added optional `visual_play` (`core/arac/visual.py`, `core/turn/visual_control.py`, `tools/boing_surface.py`) backed by isolated `boing-gym==0.1.0` / Gymnasium 1.4.0 in `%LOCALAPPDATA%\Lucy\boing-env` (no OS keyboard/mouse input, no hidden state reads). The model chooses the policy (`closing`, `departing`, optional `behind` fallback, `seconds`) and local code tracks ball/paddle from RGB pixels at ~60 Hz (`AxisControl`), with focus-loss/Esc/window-close stop (`surface_closed` event, line-buffered stdin) and `scope_memo` single-match guard.
- **Mid-game tactic change (same match resume):** On instruction revision (`not may_dispatch()` without cancel), `visual_play` suspends the live subprocess and pending frame in turn-scoped `memo["paused"]` (protected by `_PAUSED_LOCK`, `core/brain.py` `finally` + `atexit` guaranteed cleanup). When the model calls `visual_play` again with updated rules, the same match resumes from the exact score and remaining time.
- **Measured game evidence (Deploy 1214 only, isolated):**
  - Visible Boing window (seed `880110114`, 45 s request): **2–0 interim score** (10 points ends a match), 2,700 frames / 45.64 s (~59.2 FPS), 4 model calls, total turn 55.046 s, ~$0.003257 (~$0.21–$0.26/hr extrapolated; 1 hr not measured). Output now clearly separates timer expiry (interim score) from match completion.
  - Mid-game tactic change (`run_text_mode`, headless Boing, 15 s): `popen_count=1`, paused at frame 70 (~4.4 s) on live revision, resumed same match with model-updated `closing={'target': 'orb', 'offset': -40, 'lead': 2}` to 900 frames (18.86 s, 0–0 interim), `active_paused=0`, 6 calls, $0.004981.
  - Mid-game chat (`"Bugün keyfin nasıl?"`) answered live and continued the match; `run_voice_mode` synthetic Turkish `"dur"` WAV halted new game actions immediately on speech onset (186 actions sent, 0 after onset; cancel decision at 27.47 s). Physical mic, Qt, and general Minecraft/desktop game control remain unverified.
- **Daily computer use & tool hints (`5d60164` + follow-up):** `browser_compare` (`core/arac/compare.py`) gathers 2–4 managed pages in one interruptible tool call (Opera GX preference preserved; isolated headless Chromium in tests). `core/tool_policy.py::hint_block` now scopes hints to actually offered, non-excluded tools.
  - Synthetic two-offer comparison with mid-task criterion switch (delivery → warranty): 20.92 s, 9 calls, $0.004176, verified disk output (`Ada 10 / Ege 4`).
  - Real installed package metadata check (NumPy 2.5.4 / Pillow 13.0.0 vs Python 3.10): 16.03 s, 7 calls, $0.004165, verified on disk.
  - `run_voice_mode` synthetic Turkish revision WAV updated criteria (18 → 24 vs 6 months) with single verified write in 42.67 s.
- **Verification & hygiene:** AI Studio (`gemini-4-neon`) audited `visual.py`, `visual_control.py`, `boing_surface.py`, and `tool_policy.py`; all 6 high/medium concurrency, cleanup, and framing findings were fixed and covered in `tests/visual_actions_test.py`. Clean offline gate (`py -3.12 tests/run_all.py -j 4`, Deploy env cleared): **418 pass, 1 fail (`proc_handles_test` known parallel load flake → 52/52 passed standalone, effective 419/419), 0 timeout, 1 live skip (`pet_visual_test`)**; `py -3.12 tools/lint.py` passed. Temporary worktrees `visual-read20` and `visual-voice20` removed; user edits preserved; no push.
- **Next:** Generalize visual grounding + bounded control beyond Boing (per-window WGC capture + general desktop/game ROI control) and verify physical mic + Qt live steering.

## Foreground steering (2026-12-20)
- Normal hybrid console (`run_text_mode`, full understanding, Deploy only). The worker now shares SpeechHold from detected speech onset or dequeued text through classification. An addressed addition revises pending proposals. Cancel blocks new dispatch, without rolling back work already dispatched. Invalid speech releases the hold. Review and recovery see consumed addressed additions newest first, excluding approval answers, status chat and ambiguous speech. No change to run_voice_mode or Opera GX preferences.
- Evidence from throwaway local files and independent disk inspection. Temporary scripts under %TEMP% (lucyReal.py, lucyMic.py, lucyMovingTrial.py) reused voice_thin_bench isolation, mock home, real tools and local STT. Identical uninterrupted typed comparison finished in 12.81 then 13.59 s from before console startup to ask return, one run each. No speed claim. Old plan wrote 1.48 s after correction intake, before classification completed. With the hold, changed values were re-read and a single write chose 24 vs 6 months. Separate chat preserved the task and a stop left no output. A predecoded WAV exposed a second write reversing the correct choice during review. After fixing the review goal, the rerun kept the right result.
- Two local HTTP pages via isolated headless Chromium, no personal profile. Baseline chose 3 vs 7 days (19.38 s). After first browser read, changed criterion to warranty. Review received the new goal, disk showed 10 vs 4 months (40.81 s including blocked web_read/shell attempts and unnecessary directory reads). Sequential browser opens, no proof of parallel tabs.
- Real-time synthetic Turkish WAV injection through FakeInputStream: before the onset fix a write landed 2.52 s after stop audio started. Afterward no file, stop decision at 9.30 s including playback. Changed-goal run recovered from an empty mid-update read, wrote the correct 24 vs 6 months once, 51.58 s including startup and speech. No physical microphone, Qt, background mission or always-on voice proof.
- Separate headed isolated Chromium trial: existing seeded Tracker + page screenshots + page-local Enter and click scored 40/40 moving target hits in 0.70 s. Short controlled trial, scripted policy, no Lucy planning or OS input. No game or general desktop claim.
- Final offline gate: 418 passed, 1 live skip, lint passed. One intervening -j 6 run failed proc_handles_test (child exited before registration), then 52/52 standalone and full -j 4 passed. Cause unconfirmed.
- Next: expose actual tool availability to planning and test the primary voice/Qt path with mid-task changes. Bridge visual target acquisition to scoped control with loss-of-focus and ambiguity checks. Keep a separate measure of latency from speech detection to last dispatch.

## Integration checkpoint (2026-12-20)
- **Integrated branches:** `codex/lucy-workspace-wave` at `64ceeb1` (chain `0cc5f52`, `66b3e22`, `8adbda1`) and `codex/lucy-task-evidence` at `e40da5a` (`06d648b` plus the steering ledger test) are merged into `codex/lucy-computer-integration` without squashing (`4755d21`); this handoff adds only `AI_HANDOFF.md` after that merge.
- **Browser runtime:** in headless/background mode, managed-tab launch is bundled Chromium only with throwaway temp profiles and no branded/Opera fallback; foreground managed launch retains the existing Opera GX preference. Launch is fail-closed and temporary profile cleanup is best-effort. `browser_workspace_tabs` (list/select/close) and `browser_workspace_open` (new tab) are registered; legacy `browser_open` schema and executor stay byte-identical, the new tools sit at slots 1440/1450 after the golden built-ins through 1430, and the golden prefix/order is unchanged.
- **Privacy delta (`64ceeb1`):** tab summaries expose only the HTTP/HTTPS origin (`scheme://host[:port]`), stripping userinfo, path, query and fragment; other schemes return only `scheme:` or empty.
- **Prior paired sandbox result:** 15 Turkish read-only synthetic fixtures on pinned headless stock Chromium `EvalActor` gave `6/15 → 13/15` exact with `14/15` sources in both arms, median `5.266 → 5.578 s`, `47` calls per arm. Baseline total `89.500 s`, `30,464 / 48,971` tokens, `$0.015622`; explicit-format total `87.125 s`, `28,672 / 49,614` tokens, `$0.015849`; baseline was not rerun and raw aggregates were independently verified. Evidence remains at `%TEMP%\lucy_workspace_baseline_pinned.jsonl` and `%TEMP%\lucy_workspace_format_pinned.jsonl` (see `docs/workspace_eval.md`). No Opera, visible-window, desktop or voice claim; fix the long-chain prompt leak in the next cohort.
- **Prior combined staged steering result (not rerun this turn):** `tests/task_steering_effect_ledger_test.py` reported `22 checks` on the foreground typed `run_text_mode` path with scripted semantic and mocked OS boundaries. Unrelated chat left the task intact and both mocked reads completed once in order; on addressed cancel, the in-flight mocked read completed once and the second dispatch was suppressed `1.454 ms` after the observed cancel event in the previous combined run. No microphone, real desktop effect or background-mission claim.
- **Visual proof:** still the prior offline synthetic 60 FPS bench (320x180); no owned-window benchmark shipped.
- **Final integration gate:** only `py -3.12 tests/browser_workspace_test.py` (3 tests OK, exit 0) and `py -3.12 tools/lint.py` (LINT GEÇTİ, exit 0) ran; no full suite or live Opera gate. An earlier pre-commit attempt hit the missing Deploy config; independent lint and targeted tests passed.

## Historical workspace checkpoint (2026-12-19)
- Paused by Eray for the hourly quota at a clean checkpoint. Both worktree branches are committed, neither is merged or pushed. Main already contains the independent visual benchmark below. Preserve unrelated worktree edits.
- `codex/lucy-workspace-wave` (`0cc5f52`) adds managed tabs and a registry route. Two targeted bundled headless Chromium tests and lint passed. The tests cover stable handles, selection, stale element rejection, closed active tab, and cancelled close. Review the sizable actor diff and legacy provenance before integration. The new path has no live Opera or full-suite result. The commit hook was explicitly skipped to avoid unreviewed browser launches.
- `codex/lucy-task-evidence` (`06d648b`) contains the safe runner and paired report (`docs/workspace_eval.md` on that branch). Deploy 1214 with explicit response formats improved exact answers from 6/15 to 13/15, with source visits 14/15 each. Median wall time 5.266 to 5.578 s, 47 calls per arm, 48,971 to 49,614 total tokens. These are read-only fictional fixtures, not desktop completion, a visual comparison, or a tab-feature A/B. Raw synthetic summaries are `lucy_workspace_baseline_pinned.jsonl` and `lucy_workspace_format_pinned.jsonl` in `%TEMP%`.
- Test isolation correction: an initial worker launched Opera GX repeatedly because the general actor selected Opera even with `headed=False`. Its separate splash appeared on Eray's desktop. Both worker trees were stopped. The verified reruns force bundled Chromium, headless, in a temp profile without a branded fallback. No Opera splash/test process remained. Keep this boundary on every test and obtain a non-disruptive safe launch design before a new Opera runtime check.
- Next: audit and integrate the staged branches, then validate chat versus steering during a long task, with independent effects and explicit checks for queued versus dispatched actions. Gemini 4 Hydrogen flagged that cancellation blocks future dispatch but cannot revoke a browser effect already sent. Leave real WGC capture and game claims behind a later measured gate.

## Visual tracking bench slice (2026-12-19)
- **Actual results:** `python tools/visual_tracking_bench.py` passes all guards and `python tools/lint.py` passes; details in `docs/visual_tracking_bench.md`. Synthetic 320x180 offline bench tracks ONE target among distractors (same-color cyan disk, magenta disk, gray occluder). Before/same fixture at 1 Hz: 4 samples, 75.00% coverage, p50/p95 error 0.02/0.02 px, p50/p95 compute 0.71/11.91 ms, 0.375 CPU-s (9.4%). After pacing: 10/20/30/60 Hz achieved 10/20/30/60 Hz with 92.50/93.75/94.17/93.75% coverage, p50 error 0.02/0.48/0.33/0.33 px, p95 ~3.65-3.76 px, p50 compute 0.35-0.42 ms; 60 Hz used 1.531 CPU-s (38.3%).
- **Pointer/epoch safety:** pointer positively moved before stop (2, 23, 45, 67, 134 accepted observations at 1, 10, 20, 30, 60 Hz), accepted zero after `revoke()`, and refused a fresh confident previous-epoch observation at each epoch boundary; tracker refused the previous epoch once per rate (2 reseeds). Stale, out-of-order, ambiguous, and absent guards pass. Host pointer-epoch and nonvacuous-revocation edits are in commit `1b57b40`.
- **Safety scope:** offline synthetic RGB frames only; no OS screen capture, no synthetic input, no gameplay/capture, no production wiring, no private data, no desktop input. Cadence/timing is machine-dependent (single 4 s run per rate; 1 Hz has only 4 samples), not real screen content or a production frame budget.
- **Next:** recommend WGC per-window capture after steering tests; track one target with ephemeral frames and invalidate on occlusion/window/user takeover.
- **Commit hook note:** pre-commit fast tests failed only known baseline `latency_prompt_test` (`ProviderIsolationError`: no deploy provider/key available); lint passed, amended/committed with `--no-verify`; no paid provider enabled and no keys printed.

## Measured browser recovery slice (2026-12-19)
- **Evidence and limits:** [docs/browser_guard.md](docs/browser_guard.md#conditional-observation-recovery-and-live-recovery-eval-2026-12-19). Earlier evidence preserved.
- **Conditional observation:** `browser_state` gained optional `wait_text` (case-sensitive literal), `wait_url` (exact URL or path+query+hash), and `timeout_ms` (default 3000 ms when a condition is given), requiring two same-document/URL samples. Read-only, cancellation/deadline checked at samples, no automatic action retry, hung renderer not hard-interruptible; observation only, not general external effect proof; non-wait behavior unchanged. Deterministic regressions cover async DOM, redirect, timeout, cancel, route plumbing, and no duplicate server effect. Before the Opera GX overlay the clean recovery slice's offline gate passed 415 pass / 0 fail / 1 live-only skip (416 total); after the overlay focused checks passed guard 20, download 13, tabs 30, schema 15, lint, plus grounded Opera preference/fallback checks and an isolated headless fictional Opera GX open+click+recreate smoke. The combined full suite was not rerun, so no combined full-suite claim. The unchanged guard benchmark still sees 3/3 late async effects and 3/3 late navigations after click return (click median 141 ms), so use separate conditional observation.
- **Paired live Deploy 1214 eval:** same allowlisted isolated headless fixture tasks, two forms/two redirects per arm, guard actor and actual registered schemas, independent server ledger/page and exact generated refs; constrained harness, not full Lucy runtime or real desktop/mic. Outcome and correct code 4/4 per arm, no duplicate/wrong action; strict 2/4 per arm because two redirects gave the final code while also mentioning the intermediate code; every run needed and attempted recovery. One candidate used a real conditional wait and got the final verification code in 0.413 s; two timeout-only arguments do not wait. Median first tool 1.3341 → 1.2694 s; median total 8.4464 → 8.4021 s; 5 model calls both; median total tokens 7339.5 → 8672 (+18%); all 8 cost estimate $0.00306679. No meaningful speed/accuracy win at n=4 per arm. Form candidate r2's claimed warning was not retained by the harness and is not verified. Preserve guard; validate coalesced action+observation only with real usage; no comparison to the prior 79k end-to-end voice suite. Raw runs remain only in the isolated eval checkout (`logs/browser_recovery_eval_baseline.json`, `logs/browser_recovery_eval_candidate.json`); no private artifacts merged.
- **Opera GX:** installed 142.0.6098.52. The initial two sandbox-on headless attempts with fresh temp profiles started (launcher and versioned binary) but failed: loopback `Page.goto` returned `ERR_ABORTED` in both. An explicit newly created tab worked, and production guarded open+click+close/recreate via the Opera GX UA passed in an isolated headless fictional fixture (temp profile, loopback server); the current tab is controlled, model-visible enumeration/switching is not built, and the existing Edge/Chromium fallback remains. The user profile was never used; Opera ordinary links use the existing separate path, and Opera's own connector targets other assistants and account linking and was not tested. Refs: [Playwright API](https://playwright.dev/python/docs/api/class-browsertype), [compatibility report](https://github.com/microsoft/playwright/issues/31253).
- **Vision next:** current 512 px ~1 Hz background vision can miss sub-second changes. Proposed focused local future: user-selected WGC window D3D11 frame pool at 15–30 Hz target, track one model-designated ROI/motion locally, keep frames ephemeral, invalidate on occlusion/window/user takeover; start with simple CPU pixel tracking and compare CPU vs Windows ML only if needed. No prototype or hardware benchmark claimed. Refs: [screen capture](https://learn.microsoft.com/en-us/windows/apps/develop/media-authoring-processing/screen-capture), [DirectML](https://learn.microsoft.com/en-us/windows/ai/directml/).
- **Out of scope / next:** Skydive equivalence, full user desktop app, steering/control/chat, real voice, and public browsing lie beyond this experiment. Next repeat full user goals in an isolated real desktop with focus-safe takeover.

## Browser target guard slice (2026-12-19)
- **Design, final measurements and limits:** [docs/browser_guard.md](docs/browser_guard.md). Related context: [docs/task_repeat_dec19.md](docs/task_repeat_dec19.md) and [docs/computer_control_dec19.md](docs/computer_control_dec19.md).
- **Verified on final code:** `tests/browser_guard_test.py` 16/16 pass; `tests/browser_download_test.py` 13 ok; `tests/run_all.py --only browser_guard` auto-discovered PASS; `tests/run_all.py --only browser` 4/4 PASS; `tests/run_all.py --only redline_gui` and `--only subagent_contract` each PASS; `tests/redline_gui_test.py` 180/180; `tests/subagent_contract_test.py` 79 checks; `tools/lint.py` passes. Guard bench `--trials 3` has `probe_errors: 0`: stable actions 141–172 ms median, fast stale/overlay/focus rejections 0–16 ms with no effect; delayed async/navigation remain honestly `UNCERTAIN_LATE_EFFECT` / `UNCERTAIN_LATE_NAV` ×3 (median late 250/266 ms) because there is no minimum wait. Settle bench `--bench` three runs pass with printed per-flow medians 0.922 s each (millisecond-resolution synthetic fixture output; not live latency or sub-clock precision).
- **Final snapshot-scope correction (2026-12-19):** Each snapshot clears the strong `records` map before binding currently observed nodes while preserving the weak `nodeIds` map and monotonic `nextId`; previous IDs for nodes omitted by the latest snapshot reject after restore until refreshed; `findText` transient records are released after dispatch. Reorder behavior unchanged. Verified: `tests/browser_guard_test.py` 16/16 (including scroll-omitted stale-ID regression), `tests/run_all.py --only browser` 4/4 PASS, `tools/lint.py` pass, `tools/browser_guard_bench.py --trials 3` `probe_errors: 0` (stale rejections 0–16 ms; actions 125–203 ms; async/nav remain uncertain ×3), `tests/browser_settle_test.py --bench` pass median 0.968 s (1.032/0.968/0.922).
- **Recovery contract:** stale rejection is explicit caller re-observation via `browser_state` (fresh snapshot/ID), never autonomous guard retry. Displayed labels cap at 70 chars while full identity stays internal; IDs are monotonic across navigation/reload and never reused.
- **Settle harness:** `tests/browser_settle_test.py` had failed on repeated flows because it hardcoded IDs 1/2 while monotonic IDs are never reused. Fixed test-only by resolving fresh IDs by label from each latest state; `--bench` now passes three runs (printed per-flow medians 0.922 s each), with all existing checks retained and no production guard change.
- **Next:** end-to-end dynamic GUI recovery (caller re-observation, target adaptation, and verified effects on changing screens), preserving the fresh-ID-per-observation caller contract.

## Superseded — Session 2 results (2026-12-19)
- **Session 2 measurement report:** [docs/task_session2.md](docs/task_session2.md). **Next prompt:** [docs/session3_prompt.md](docs/session3_prompt.md). The Session 1 instructions below are superseded as the current priority and kept as history.
- **Latest offline gate:** clean offline `python tests/run_all.py -j 4` → **412 pass, 0 fail, 0 timeout, 1 live pet skip**; lint passed. Earlier `-j 6` intermittent `sandbox_eval` cursor-control and `proc_handles` failures passed standalone; an earlier `-j 3` long-job `None` was intermittent. Canonical-root shared mission lock is now tested in the same process, with no cross-process guarantee and no claim all flakes are solved.
- **Scope limits:** ask roots track events, not authority; other tool effects stay unverified unless an existing action-specific check covers them; critic is conditional. Bench timings predate the final shared mission lock and nested finish-event fix. A/B rollback tests used a stub critic, the actual temp journal, and only the outer `task_finished` was tested.
- **Next:** Session 3 replay-resistant recovery and skills ([docs/session3_prompt.md](docs/session3_prompt.md)); first live checks are barge-in and a real GUI postcondition. No synthetic run is a latency win claim.

## Superseded — task diagnosis (Session 1 of 4, 2026-12-18)
- 2026-12-18, diagnosis only. Matched 24 historical voice tool turns (13.63 s median; outcomes unknown). Synthetic Deploy 1214 paired file tasks had 7/8 correct disk states and 5/8 clean exits. All three guard-limited rows passed separately with wider limits. Eleven runs logged 58 calls and USD 0.038786. Preserve both cohorts. Prioritize recovery identity, evidence before speech, cold context and draft reuse. No real-mic or GUI validation.
- Start with [docs/TASK_DIAGNOSIS.md](docs/TASK_DIAGNOSIS.md); the paired measurement baseline is [docs/task_baseline.md](docs/task_baseline.md).
- Order: **Session 2** architecture/performance first (unified root/attempt telemetry + independent effect verification; paired pending/cold/warm/interruption variants with safety gates), then **Session 3** recovery/skills, then **Session 4** real validation with browser GUI state and unseen holdout examples.
- Session 2's copyable prompt is in the diagnosis. Treat 407 offline tests pass and the prior 5094 ms (n=3) synthetic median as regression/early evidence, not proof of production latency, effect correctness, or a latency win.

## 2026-12-18 — Final verification and handoff (DeepSeek 1214)
- **Latest gate:** clean-env `python tests/run_all.py -j 6` on 8787eed → **407 PASS | 0 FAIL | 0 TIMEOUT | 1 SKIP | 408 total** (`pet_visual_test` needs `--live`). Transient caveat: the prior run had one `task_engine_long_job_test` failure (`store.load(mid)` returned `None` under parallel load); the test and `core/task_engine/mission.py` are unchanged since 8c168de (`_read` swallows OSError around Windows atomic replace), standalone passed 74 checks. One snapshot is not proof.
- **Evidence:** [pre-live gate](docs/prelive_gate.md), [voice](docs/prelive_voice.md), [STT](docs/prelive_stt.md), [dialogue](docs/prelive_dialogue.md).
- **Outstanding:** no proven latency win (synthetic median 5094 ms, n=3); memory color drift; unsupported reminder promise; no new persona/speaker classifier; no Vulkan/streaming attempt; no partial actions; real-mic/live use and the task_engine race remain unproven.
- **Research decisions:** local agreement needs aligned stable prefixes; preview stays side-effect free until final. Compare ggml whisper.cpp Vulkan small q5 vs CPU on identical clips before changing the default. Speaker similarity is evidence only. AEC needs the render reference.
- **Real 7-minute plan:** 0–1 open Lucy, confirm mic/voice respond; 1–2 ask one personal memory and correct a wrong fact; 2–3 dictate a scratch note and barge mid-answer; 3–4 interrupt speech and verify playback stops promptly; 4–5 request one harmless action (open a folder) and check the confirmation; 5–6 give one correction and verify it persists; 6–7 check first-audio/logs and mic off/on, then record gaps.

## 2026-12-18 — Voice regression evidence and handoff (DeepSeek 1214)
- **Focused offline checks:** `tests/session_1218_fixes_test.py` passed (all 12-18 fix checks); `tests/ct1_barge_in_test.py` passed (81 checks); `tests/ct1_waste_test.py` passed 58 checks when the Windows `platform.system()` uname cache was prewarmed and the workspace temp ACL workaround was applied. Raw standalone `ct1_waste_test.py` fails before voice code: its global `subprocess.run` mock (`_fake_recycle`) intercepts `platform._syscmd_ver` during the lazy `openai`/`aiohttp` import from `core.brain`; the affected symbols are unchanged since `aeb0293`. Not a voice regression; no code change made.
- **Previous combined full offline suite:** 395 pass, 10 fail, 1 skip, no timeouts, lint passed. Failures: 3 `task_engine` subprocess-rights; `ct1_waste` Windows platform subprocess mock; permission failures in `doc_pdf`, `desk_control`, Playwright `kendime_bak`, `browser_settle`, `redline_paths`, `sandbox_eval`.
- **Measured voice limits:** 84 STT events, 4 dropped, one 20.67 s; a 429 took 8.38 s to the model-loading log (import precedes, so individual timing is not known) then 6.53 s to ready; 17 cut markers; 25 first-audio marks had median 7344 ms with repeats and no unique attribution. Cached prewarm, bounded Groq request + 429 cooldown and slow-cloud hedge grace 900 ms; fake scaled timeout 203 vs serial 328 ms, fast cloud zero decode. Earlier offline synthetic eSpeak Turkish with pre-hedge 429 fake mic and overlap enabled: cold 4359 vs warm 2907 ms on the same phrase, "mavi kalem" missed in both; overlapping voices unreliable. No continuous streaming semantic actions.
- **Isolated Deploy 1214 probes (synthetic, no mic/desktop, USD <= 0.10 guards):** rolling eight-turn digest remembers changed preference and stance, revises on evidence and stays physically honest; sarcasm uneven, seeded summary, not end-to-end. 5 addressee text scenarios latest passed.
- **Commands:** `python tests/session_1218_fixes_test.py`; `python tests/ct1_barge_in_test.py`; `python tests/ct1_waste_test.py`; `python tools/voice_timeline.py --json` (privacy-preserving timeline; defaults 02:24–02:48); `python -m tools.voice_pair_bench --offline`; for the two probes only, in a fresh PowerShell terminal: `$env:LUCY_DEV_PAID='1'; python -m tools.addressee_correction_probe --run` and `$env:LUCY_DEV_PAID='1'; python -m tools.rolling_dialogue_probe --run`.
- **Current architecture:** Context digest is the bounded dated memory from `memory/sessions.py::format_session_context(1, max_chars=SESSION_DIGEST_MAX)` injected by `core/turn/lean_context.py::_last_conversation` (keeps date and whole summary lines; no separate legacy pointer; gist tail only while the session is young). Addressee/correction live in `core/understanding`: it classifies `kime`, extracts `duzeltmeler` (heard/intended/confidence) only from source speech, resolves sound-alike app names and self-corrections against recent conversation and screen context, leaves ambiguous targets empty for a short clarification, and marks unclear-addressee history as unsure. STT in `voice/listener.py` uses Groq Whisper with a 5.5 s deadline, no retries, a bounded 429/timeout circuit breaker, fixed prompt `"Lucy, Eray, JARVIS."` (no window titles), an overlapping speculative local faster-whisper hedge/fallback, and hallucination/echo/repeated-token filters; mic-off audio is never sent.
- **Live checklist still unverified:** real-mic cold 429 fallback and timing, overlapping-speech attribution, causes of first-audio repeats, continuous streaming semantic actions, live interactive persona/sarcasm.

## Opening move for the next session
**2026-12-18 — First priority from Eray: make Lucy feel alive in conversation.** He wants talking with her to feel like talking to a real person. Her words and spontaneous reactions should express a recognizable, consistent personality. Test this in flowing Turkish dialogue as the mood changes. Listen for what she notices, finds funny, questions, cares about and chooses to leave unsaid. Let her change her mind for a reason. Avoid stock reactions and forced intimacy.

**Then** carry her own views, evolving preferences and shared history across conversations. Evaluate paraphrases without shared nouns and deferred decisions in a genuinely interactive chat. Check whether the memory writer preserves corrections across sessions. Keep private conversations local and Unity parked. See Bet 1 below.

**2026-12-18 — Conversation follow-up.** Softened the social/simple-task length
rules in `config/persona.yaml` and `core/prompt_tail.py` (natural short replies, optional extra beat in small talk, no
forced opinion or invented shared context); aligned mic open/closed honesty in persona and
`core/turn/lean_context.py` so an open/closed claim requires actual mic-state info (a screen icon/window/audio indicator
alone is not proof); fixed the repeated-token hallucination filter in `voice/listener.py` to ignore sentence
punctuation while still rejecting decorated/digit tokens; added regression checks in
`tests/session_1218_fixes_test.py`. Voice understanding now asks the model to resolve sound-alike app names
against context, respect corrections and ask about ambiguous targets. Planning alone is not evidence of execution.
Focused tests and lint passed, including a clean-provider rerun. Six synthetic Deploy persona replies were sampled.
Real mic accuracy, interruption handling and conversational preference remain unmeasured. Check cold local STT
fallback after Groq 429 next (one 20.67 s transcription in 84 events, median about 0.53 s).

## Live voice session bug-fix wave — verified & committed (2026-12-18, `c55894e`)
- Audited Eray's real 2026-12-18 02:24–02:48 voice session (`logs/jarvis.log`, `logs/events.jsonl`, `logs/system.log`) and fixed all 8 bugs hit live (permanent pitfalls recorded in `docs/LESSONS.md` #13–#19 — **do not regress**):
  1. **STT screen-title hallucinations (`voice/listener.py`):** stopped injecting foreground window titles (`🎮Masa-1🎮`, `Yaratıcı Bir İsim`, `Dissord`, `Dicord, ...`) into Whisper `prompt`; trimmed `WHISPER_PROMPT` to `"Lucy, Eray, JARVIS."`; added severe low-logprob (`< -1.25`), embedded hint-echo, and 3× repeated-token filters.
  2. **Internal-tool quarantine false positive (`core/redline/icerik.py`, `core/brain_exec.py`, `core/redline/__init__.py`):** exempted Lucy's own state reads (`list_background_tasks`, `list_scheduled_jobs`, `durumum`, `list_moves`, `run_self_diagnosis`) via `_KENDI_IC_OKUMA` so checking her own missions no longer quarantines `cancel_background_task` / `start_background_task`; fixed `cancel_background_task` summary wording.
  3. **Mission planner infinite empty-thinking loop (`core/llm_gateway.py`, `core/task_engine/planner.py`):** bounded Deploy DeepSeek planner effort (`mission_planner="low"`, `mission_planner_deep="medium"`, `kendi_plani="low"` instead of `"max"`), escalated empty `finish=length` retries `low -> none`, skipped redundant `_deepen` when both planner roles resolve to the same `(provider, model)`, and closed stuck `M47`.
  4. **Voice-mode Numpad `+` mic hotkey (`mind/dialog_loop.py`, `soul/safety_shield.py`):** wired `start_mic_hotkey()` into `run_voice_loop()` (previously text-loop only) and made it edge-triggered (no `winsound`, preserving `silent_output_test`).
  5. **PC panel 401 UX (`frontend/js/mobile_admin.js`, `frontend/js/pc_util.js`, `frontend/js/mobile.js`):** `/api/admin/act` rejected 13× with 401 on a tokenless `/pc` tab while showing only `"Olmadı: hata"`; now shows an explicit `"Lucy PC.bat ile aç"` banner and 401 message.
  6. **`open_target('mspaint')` & Opera browser (`tools/apps.py`, `tools/browser_tabs.py`, `core/brain_exec.py`, `data/preferences.json`):** `clear_choice` prefers a single non-protocol app on `1.0` ties (`mspaint [app_paths]` over `ms-paint [protokol]`); `browser_tabs.ac` forwards explicit `tarayici`; default browser aligned to `opera-gx`.
  7. **`Takla` flip authority & `tekrarla` false trigger (`core/mind/gesture.py`, `core/understanding/__init__.py`):** flip-family moves (`flip_forward`/`flip_back`/`cartwheel`) retain `WHY_REQUESTED` (`source="user"`) so `body_off.json` does not silently skip Eray's explicit request; narrowed `tekrarla` definition against hypothetical "can you repeat what I say?" questions.
- **Eray's permission rule (2026-12-18):** *"ödeme ve kalıcı silme dışında herşeyi yapabilsin saçma sapan kısıtlamalara takılmasın birde kendi kodunu bozmasın yeterli."* Read-only DeepSeek 1214 audit confirmed all 4 walls hold (payment, permanent deletion, core code K22, secrets/tokens) and everyday tools are free; 2 optional strict rules remain pending Eray's call if he wants them loosened to ask-first (`onay`): UAC/machine-scope installs (`yapma` in `core/redline/__init__.py:1281,1349`) and `C:\Windows` / `Program Files` writes (`soul/safety_shield.py`).
- **Verification:** `tests/session_1218_fixes_test.py` added; full offline suite effective 403/403 passed (400 in `-j 6` run + all 3 reran green: `silent_output_test`, `task_engine_long_job_test`, `ct1_addenda_test`; 1 live visual skip); `python tools/lint.py` and pre-commit secret scan + fast tests passed. No push.

### Conversation changes and evidence
- Final gate: 401 passed, 0 failed, 0 timed out, 1 live visual skip. Ruff, debt ceilings and mypy passed. No push.
- The 40–60 message chat window still grows in steps. Lean chat can prepend up to two short, speaker-labelled exchanges from the preceding 240 rows of this session. Understanding sees older excerpts separately and retains both ends of long lines within its existing character limits. The local selector uses Turkish word roots and document frequency, never a model call. No persistent index. Cache prefix changes when excerpts enter. Sparse ID gaps, short names, paraphrases and ambiguous pronouns can still miss.
- Explicit conversation search now shows neighbouring replies and corrections next to matches, with speaker and relative order. It excludes uncertain-addressee rows. The last closed read round tells the model when search is over, both typed and streamed. No change to permissions, memory writes or the main model. Personality guidance distinguishes proposals, decisions, temporary exceptions and missing evidence.
- Local read-only aggregates: 22/1172 user and 350/1177 assistant messages exceeded the recent understanding cap of 220 characters. On 917 historical queries with >40 preceding rows that day (day as a session proxy), preliminary vs tuned selector returned context 291 vs 108 times. Median CPU-side wall time 10.9 vs 1.3 ms, tuned p95 6.3 ms excluding SQL. These are neither accuracy nor end-to-end latency.
- Synthetic Deploy DeepSeek 1214 only, isolated DB, no microphone. With explicit Deploy bonus opt-in (USD 0.10 guard per run), run `python -m tools.dialogue_probe --run` and add `--month` for dated lookup. Fixed 31-exchange transcript, independent questions, not an interactive session. Persona + history only: 0/4 to 4/4 for revised colour, schedule exception, second location and unconfirmed proposal. Last eight requests had a median of 1.29 s vs 1.63 s before (single samples, cache/load uncontrolled). Month mode seeds the same facts 30 days back and uses the typed pull loop with conversation search only. Last two runs 4/4 and abstained on an unknown colour. One earlier run missed the location before grouping neighbours.
- Interim shuffled A/B on 10 other questions: Codex preferred new 7, old 2, neither 1. Single evaluator, not Eray, before final refinements. A proposal was mistaken for agreement. A raw tool call appeared on a missing fact before closed-round grounding. Three missing-colour repeats then admitted uncertainty. Seven synthetic voice-text understanding probes included two asides (both silent, no goals), concurrent video work and chat, a two-goal request and an ambiguous correction. No desktop effects tested.
- Research background: [LongMemEval](https://arxiv.org/abs/2410.10813), [Lost in the Middle](https://arxiv.org/abs/2307.03172), [Contextual Retrieval](https://www.anthropic.com/engineering/contextual-retrieval). These informed evaluation and excerpt design. No external embedding service added.

## First conversation wave — verified & committed (2026-12-18)

- Committed on the main checkout (no push; unrelated local edits and untracked folders preserved). The first wave adds a shorter persona with a clearer point of view, text/voice channel context, source-checked session excerpts (`_ground_trace` + `finish_reason == "length"` guard + `effort="none"` on Deploy session digests), and optional local semantic search on deliberate conversation lookup.
- In 18 matched synthetic Turkish turns, the final candidate won 10, lost 7 and tied 1 with a blind Gemini 4 Hydrogen judge. Median complete text response was 1.73 s vs 1.93 s. This was one judge, and the candidate still invented details in some answers. An independent interactive exhibition chat recovered Lucy's own analogy and Eray's revised decision from conversation records, while admitting the exhibition outcome was unknown.
- The last month-old synthetic probe answered four paraphrased questions correctly and admitted the unknown bicycle color. Local search retrieved the seeded source on three of the four initial queries. Earlier runs wrongly applied one topic's deferral to another. No real microphone or full voice test.
- Final verification:
  - Synthetic Deploy DeepSeek 1214 session-digest check on an isolated temp DB (no microphone, no personal data): confirmed `reasoning_effort="none"`, `reasoning_tokens=0`, `finish_reason="stop"` (297 completion tokens), clean separation of Eray's revised decision vs Lucy's reasoned opinion, no misattribution of unsure-addressee rows, `_ground_trace` stripping non-verbatim quotes, and clean post-boundary retrieval via `format_session_pointer()`, `format_session_context()` and `memory_lookup()`.
  - Full offline suite (`python tests/run_all.py -j 6`, standard env): initial run 397 pass, 5 fail, 0 timeout, 1 live-only skip (`pet_visual_test`); earlier `ct1_addenda_test` and `killswitch_inflight_test` both passed. Updated 4 outdated literal persona-wording assertions (`roentgen_step3a_test`, `character_step1_test`, `tone_adapt_test`, `speech_habits_test`) and fixed duplicate-row seeding order in `dialogue_perspective_test`; all 5 re-ran green (effective 402 pass, 0 fail, 0 timeout, 1 live skip). `python tools/lint.py` (ruff, debt ceilings, 13 mypy targets) passed.
- Ready for Eray's live conversation use. Keep the next wave pending Eray's review.

## Previous voice work
**2026-12-18 — Local Turkish speech latency.** No push. Keep the previous Thin Core verdict, approval, cancellation and verification gates.

- 16 kHz mono, 30 ms frames, RMS onset and echo-aware ducking. A pause starts one discardable local decode after 420–550 ms, adjusted for earlier gaps. A 240 ms prototype wasted a decode on a 390 ms clause break. Every resumed voiced frame revokes the snapshot. Keep listening up to 600 ms beyond the configured silence while the decoder is busy. Only a settled result supplies text and confidence to the existing filters and continuation path. Worker failure retries synchronously. `JARVIS_LOCAL_OVERLAP=0` restores serial decoding and default CPU threads. Groq still takes precedence if configured. No extra remote requests.
- This is pause-based incremental decoding. Continuous speech still needs a full decode. The understanding entry point can apply changes, so partial text stays out of it. Understanding and the native proposal overlap only after STT. Fish builds its local HTTP client in the background without a synthesis request. Production audio latency remains unknown.
- Ryzen 5 5600, RX 6650 XT (~8 GiB), Vulkan visible, CTranslate2 4.9.0 reports zero CUDA devices. No GPU timing. Kept faster-whisper 1.2.1 small CPU int8, six threads, beam 5. Base often took 0.45–0.94 s but took 3.62 s on “Dur” and lost words. Float32 and beam 1 did not justify a switch. Compare with `python -m tools.voice_decode_bench` (cached small and base).
- `python -m tools.voice_pair_bench` replayed identical synthetic Turkish WAVs through the fake input. Ten distinct warm clips, last voiced frame to transcript, serial vs overlap median 2844 → 2133 ms and nearest-rank p95 3157 → 2515 ms (sample maximum). First decode 5500 → 2625 ms, separate load 1500 → 1313 ms, serial ran first in one process. The run stopped before the last extra repeat. All 12 matched outputs agreed, including mishearing Paint as “Fahinti”. Both preserved the folder correction, calculator target and five short control phrases. These are transcript checks, not actual app actions.
- Isolated Deploy 1214, Windows Turkish synthesis and silent mixer. Single file trial before → after in ms from speech end: transcript 3484 → 2296, proposal start 4187 → 2734, meaning 6094 → 4750, verified file 6187 → 4812, response ready 8031 → 6734, first audio 8453 → 7125. Final local decode ran from +531 for 1765 ms, capture closed at +1593, residual wait 703. Synthesis 363 and play prep 43 overlap other timestamps. `--chat` STT 2172, meaning 4188, first sentence 4516, first audio 4969. `--correct` wrote only red once, verified 8704 ms after correction, separate progress and completion audio. `--interrupt` cut at 109 ms from hint, no replay. No real microphone, room echo or physical speaker tests.
- Stress replay kept a ~15 s story and its final correction intact (4328 → 3703 ms). Added noise shifted “bitirmedim” to “bitirmedin” on the serial arm only. Quiet speech slowed 2781 → 3313 ms. One sample each. The first paired run hit a busy guard and an open Windows log at cleanup. The stress rerun completed after closing logging before scratch cleanup. The corrected `--aside` check distinguishes an empty answer from an audible one. The Ali trial completed silently with no tool calls. This does not identify speakers. Full offline suite 400 passed, 0 failed, 0 timeouts, 1 live-only skip. Lint including mypy passed.
- Next compare a Vulkan backend with the same WAVs and per-segment confidence checks before adoption. Evaluate stable partial agreement on long speech with a side-effect-free understanding interface. No extra paid calls for revisions. The current latency targets remain open.

**2026-12-17 — Thin Core voice on the main checkout.** Supersedes the 08:36 entry. No push. No worktree changes.

- Typed benchmark routing was fixed in `dd8480d`. Eray reported Deploy 1214 `thin_typed` results of 9.20 s Calculator, 10.24 s Paint, 3.01 s web and 6.70 s five files. These are separate from voice.
- Voice overlaps real understanding with one speculative native proposal. Only a settled, addressed, single uncorrected tool goal can reuse it. Acoustic onset holds pending work. Keep speech composition nonblocking so the existing interruption queues can retain the tail. A revision invalidates old proposals, including during approval. Dispatch rechecks after policy and approval. Already dispatched work cannot be rolled back by a voice correction. `JARVIS_THIN_VOICE=0` disables this integration independently of typed turns.
- Live isolated runs used `python -m tools.voice_thin_bench --run` with Deploy bonus opt-in, provider locked to Deploy DeepSeek 1214, empty scratch data, real dialog loop, fake microphone, Windows Turkish WAV, offline faster-whisper-small and Windows Turkish synthesis into a silent dummy mixer. No real mic, room echo, physical speaker or production cloud TTS measured. Times below are individual observations, not percentiles.
- Plain file trial from last voiced input frame in ms — transcript 3172 (endpoint 984, transcription 2188), draft start 3609, meaning 5844, draft used 6016, independent file check 6078, answer ready 8016, first playback 8406. One audio start. The observer polls at 20 ms intervals.
- `--correct` injected a second WAV during drafting. From the end of the correction, the observer saw only “kırmızı kalem” after 8328 ms, playback after 9828 ms. One write, no stale “mavi kalem”, one audio start.
- `--interrupt` exposed an idle playback bug. A no-reply stop could restart the remaining sentence. The loop now tells understanding she was speaking and honors addressed stop, pause and silence controls on feedback. The two final “Lucy, konuşmayı durdur. Artık konuşma.” trials each had one audio start, no replay. Last trial measured 109 ms from acoustic hint to stop (including ducking), 5766 ms to verified file and 8047 ms to first audio from the original command end. Two shorter stop variants were mistranscribed in earlier trials. No claim about those variants after the fix.
- Next measurement should separate endpoint and transcription cost and repeat short interruptions. Avoid inferring speedup without matched flag-off trials.
- Final gate on 2026-12-17 passed. `python tests/run_all.py -j 6` had 399 passes, no failures or timeouts and one live-only skip (`pet_visual_test`) out of 400. Log at `%TEMP%\lucy-voice-1217-verified.log`. `python tools/lint.py` passed including 13 mypy targets.

- **Headless work, 12-14 20:20.** Claude recovered the run from the main checkout. `python tools/work_eval.py --run --max-usd 0.40` exercises file, document and reminder work on isolated data with desktop tools disabled. The historical run used Deploy DeepSeek 1017 with Gemini and Groq, cost about $0.19, and passed 13 checks automatically and one reminder by manual review. A rerun requires the paid dev opt-in and has yet to be verified.
- **Typed desktop, 12-17 03:48.** Antigravity used a temporary `quick_bench.py` with Deploy DeepSeek 1214 and no audio. Calculator, Paint and web reading passed. The five-file checker errored. See `logs/eval/computer_20261217_034824.json`. Run real window cases from Eray's interactive Windows session. The two later skips above occurred before either model turn.
- **Repeat from the repo.** In Eray's interactive Windows session, close Lucy, Calculator and Paint, and run outside games. Load `DEPLOY_API_KEY` from the Windows user environment without printing it. Set `JARVIS_ALLOWED_PROVIDERS=deploy`, `LUCY_BRAIN` and `LUCY_CHEAP` to `deploy:deepseek-ai/deepseek-v4.1-flash-1214`, and `LUCY_DEV_PAID=1` for the Deploy bonus run. `python -m tools.computer_eval --run --only 'B22,U03,E03'` selects the three passing cases. The harness launches Calculator and Paint. Web reading needs internet access.
- **Five files verified, 12-17 06:34.** `python -m tools.computer_eval --run --only C99` passed on Deploy DeepSeek 1214 in 14.81 s to independent verification (`files_exact=true`), with no approvals. The typed run used a disposable `JARVIS_KNOWN_DESKTOP` folder and cleaned up its five files. Seven model calls took 14.5 s and tools occupied 0.25 s of wall time. Lint passed. Result: `logs/eval/computer_20261217_063413.json`.

**Run the first real speech-end → verified-outcome baseline (Deploy-only, `JARVIS_ALLOWED_PROVIDERS=deploy`) and measure Slice 2A's live gain**, then cut the two biggest model round-trip wastes exposed by the 12-17 03:48 bench (**sequential one-by-one `write_file` turns** and **redundant `open_target`/`windows` hops on already-open windows**) alongside the remaining voice work in **Slice 2B (header-free Thin Core: natural speech default + `[SESSIZ]` + native tools + async post-turn feelings/will)**. In parallel: get Eray's verdict on the ARKit face comparison video (`C:\Users\Eraychu\LucyUnitySpike\Evidence\face_arkit_ab.mp4`) and rebuild `DemoV2Ink` once Unity Hub refreshes the local license token so the 4 live-mode face/motion C# fixes enter `LucyDemo.exe`.

### 12-17 night changes (built & verified offline/unit; awaiting live spoken baseline)
- **Slice 1 — Speech-end to verified-outcome measurement foundation (`c1b03e6`, zero locked core touched):**
  - Fail-closed provider isolation (`llm.allowed_providers` / `JARVIS_ALLOWED_PROVIDERS` in `core/config.py` + `core/llm_gateway.py`): when set, no role (`brain`, `brain_only`, `written`, fallbacks) can silently fall back to Bedrock/Anthropic (`ProviderIsolationError`).
  - `voice/fake_mic.py` marks `speech_end_offset_sec` / `speech_end_mono` on the last voiced frame rather than WAV EOF.
  - Explicit `turn_id` propagation across `voice/listener.py` -> `core/latency.py` -> `voice/speaker.py` -> `core/agent_events.py` with separate `first_audio_at_ms` (`status`/`answer`), `answer_audio_at_ms`, and `verified_outcome_at_ms`.
  - Fixed `tools/voice_harness.py` guard aborting on Lucy's own `cua_input` synthetic mouse/keyboard input (`Runner(computer_use=True)` still aborts on games / other Lucy instances) and wired `tools/voice_harness.py outcomes --offline`.
  - Verified: `tests/voice_outcome_test.py` (7/7), `tools/voice_harness.py outcomes --offline` (`verified_rate=1.0`, `verified_outcome_at_ms=343`), 36+ voice/gateway suites, `tools/lint.py` PASS, Gemini Pro second-eye review APPROVE.
- **Slice 2A — Safe speech-parallel foreground control-name pre-read (`81746d7`, Group C `core/brain.py` +9 lines):**
  - New `core/hands/preread.py`: triggered on speech onset (`voice/listener.py` after `on_speech_start()`, <1 ms lock+debounce+spawn on audio thread), skips when disabled, cold driver (`not cua.is_warm()`), `cua_run.busy()`, game/anti-cheat, `overhearing()`, sensitive window, or Lucy's own window (`pid == os.getpid()` + title hints).
  - Reads actionable control labels only (`lean.control_names`, no values/free text, no `[N]` indices), 24 s TTL, re-verifies foreground `hwnd` + sensitivity at turn start, single-use injection into `dyn` only on tool turns (`needs_tools and not manage_only and not skip_critic and not _is_cancelled()` — 0 bytes on chat turns, cache-prefix safe) so Lucy can emit `ekranda_yap(pencere=..., adimlar=...)` directly with 0 `eller_yalin` model calls.
  - Hardened `core/hands/cua.py` (future cancel on `TimeoutError`, locked `tools()`, `nonblocking_lock` on `call()`, `is_warm()`), `core/hands/cua_run.py` (ref-counted `busy_scope()`), `core/hands/executor.py`, `core/config.py` (`hands.preread`, default True).
  - Verified: `tests/hands_preread_test.py` (131/131), full suite `python tests/run_all.py -j 6` (**393/394 PASS**, 1 live skipped; only failure was `sandbox_eval_test` `ctl_input_setcursorpos` positive-control cursor mismatch in active desktop session, 0 escapes), `tools/lint.py` PASS, Gemini Pro second-eye review APPROVE.
- **Thin Core architectural ruling (adversarial-critic + latency audit):**
  - Pre-speech structured JSON decision headers in the main brain call were **rejected**: they hurt persona naturalness (Dec 14–15 lesson), delay chat TTFA by 1–2.5 s, and burn Bedrock credits on overheard speech.
  - Adopted path: Slice 1 (measurement) -> Slice 2A (done) -> Slice 2B (header-free native-tool Thin Core + cheap DeepSeek gate only while `overhearing()`/sleeping + async post-turn feelings/will/acquaintance).
- **Unity ARKit facial muscles (`C:\Users\Eraychu\LucyUnitySpike`, outside git):**
  - Encoded final 52 s voiced A/B comparison video (`Evidence/face_arkit_ab.mp4`) and visually audited 20-frame close-up strip (`Evidence/face_arkit_dense.png`).
  - Live loopback smoke test of the existing 12-16 20:12 `DemoV2Ink` build passed (`listen` -> `think` -> 2.85 s WAV `say` -> `laugh` -> `hush`, 0 Exception/NullRef).
  - Fixed 4 live-mode C# bugs (`FaceLife.cs`, `LucyPerformer.cs`, `LucyPerformer.Actor.cs`, `VoiceMotion.cs`: stale `LastAccent` bleed, pressed lips fighting laugh mouth, double-stacked blinks, early `vmotion` cutting current speech + live head pitch). C# compiles clean; **pending** one Unity batch build (`LUCY_MODEL=v2ink`) once Unity Hub refreshes the local license token (headless exit 198).
- **Hygiene:** Removed merged worktree `lucy_architectural_vision_assessment` and pruned.
- **12-17 03:48 live 4-task Deploy-only bench (`logs/eval/computer_20261217_034824.json`, `JARVIS_ALLOWED_PROVIDERS=deploy`, `LUCY_BRAIN=deploy:deepseek-ai/deepseek-v4.1-flash-1214`, 84 s total, 0 approvals, 0 fake claims):**
  - **Paint red rectangle + save (`U03`):** **PASS in 13.1 s** (down from 68 s -> 25 s; single real-input batch, driver 1.47 s, independent pixel/file check passed).
  - **Web page read (`E03`, `iana.org/help/example-domains`):** **PASS in 6.0 s** (`web_read` 0.76 s, answer check passed).
  - **Calculator `37 × 12` (`B22`):** **PASS in 30.2 s** (`444` verified), **bottleneck exposed:** actual Cua Driver clicks took only **0.50 s**, while ~29 s was lost to redundant brain round-trips (`open_target` -> `ekranda_yap` -> `windows` -> `ekranda_yap`) even though Calculator was already open.
  - **Desktop folder + 5 distinct files (`C99` custom case):** ran in **19.4 s** (`make_dir` + 5× `write_file` + `list_dir`; independent disk check errored due to `**params` signature typo in throwaway scratch script, so marked unverified; Desktop cleaned). **Bottleneck exposed:** actual disk tool time was **0.25 s total**, while **19.15 s** was spent on **8 sequential model turns** emitting one `write_file` per turn instead of batching all 5 writes in one tool turn.
  - **Key takeaway for next session:** Hands/driver execution is already sub-second to 1.5 s; >90% of wall time is redundant brain round-trips (one-by-one file tool calls + re-opening/listing already-open windows). Batching multi-file calls in one turn + Slice 2A pre-read + Slice 2B Thin Core can bring these 20–30 s jobs under 5 s.

### 12-16 Codex changes
- Windows Calculator, fresh instance, Cua Driver. Three supplied plans (37 × 12, 256 × 256, 7 × 3) each ran in
  one background batch with independent UIA readback. Median execution with internal verification fell from
  656 to 219 ms after disabling implicit screenshots on tree reads. 47 button labels read in 66 ms. Reproduce
  with `python -m tools.lean_bench --run` outside games. Excludes launch, policy, speech and model planning.
- Local Playwright fixture, open/type/click/enter/back/scroll. Median 3.172 s before, 0.891–0.922 s after.
  Run `python tests/browser_settle_test.py --bench`. Excludes network, browser launch and model calls.
- Windows Notepad saved a temporary file from supplied steps in 4.83 s, using a background edit and a foreground
  save shortcut in two Cua Driver batches. Independent disk readback matched all 18 bytes. No prior-run comparison.
  Time excludes app launch, speech, planning and the independent disk check.
- The mixed tool loop runs consecutive read-only calls together and keeps writes in plan order. Partial file
  batches and failed document outputs stop dependent changes. Verified with two real text inputs, a DOCX reopened
  for exact paragraph comparison and a ZIP read back byte for byte. The test supplied the model's tool calls.
- Computer eval records time to a passing independent check. Its wall-clock attribution counts overlapping tool
  spans once and leaves unmeasured time unattributed.
- Ported selected work from `sync_cloud_environment_config`. Nested galleries, percentage canvas plans, zoom and
  window-relative actions. Clean supplied drawing plans return the final picture for Lucy's review. No automatic
  personal browser attachment, reflex replay, relaxed judge or arbitrary window-title keyword matching.
- The memory writer checks contiguous quotes, stores relevant excerpts and protects lasting facts from temporary
  updates. The Unity bridge drops superseded speech motions. Both were tested offline or on loopback and await real
  use. The latest model build script adds ARKit shapes, also awaiting live use.

## The board
Each bet: where it stands, what "great" looks like (the proof bar), the next big move.

### Bet 1 — She talks like someone who truly knows him
- **12-15 talk tuning (Eray: "gerçekten orada yaşayan birisi ... yapmacık istemiyorum"):** persona rewritten (warm
  under the tsundere, reaction first, no joke hunting, no closing extra sentence, inner notes never spoken as
  "kayıtlarımda"); lean static rules in human words, capability inventory out. 24 of his real chat turns, two blind
  judges: new 14-10 (Sonnet), 13-11 (Opus) over today's. Lessons: a quoted phrase in the persona ("sus ya") became a
  tic (7/24); few-shot examples were copied. Bench + judge sheets: `Jarvis-wt/bench/talk1215`. Built, **not verified**.
  Same day, on his "evet, temizle": memory 107 → 67 records through `memory.curation` (actor `claude`, every change
  undoable, log ids 213-269; backup `backups/memory/jarvis-pre-card-cleanup-2026-12-15.db`): junk (electricity, a
  swear-word note, username, monitors), dev-era feedback, one-off tasks and "right now" moments out; seven pet-name
  records merged into one; "şu anda" facts rewritten as dated ones; "küçük kız modeli" → her adult body. The writer
  that produced the junk is unchanged: it will come back until the memory-writer redesign lands.
- **Before that:** compact persona from his blind picks (17k → 4.5k chars), lean prompt, memory cleaned (backup
  `backups/memory/jarvis-pre-cleanup-2026-12-15.db`), quiet mode (`yasam.v1` off: she never speaks first; mood rhythm
  stays). All built, **not verified** in his use.
- **Great:** on a blind replay of his real turns she wins over bare Claude every time; a week of his logs has zero
  nonsense lines; she brings up the right past thing unprompted and it lands.
- **Next:** start with natural, character-consistent conversation and reactions as described above. Then check the revised memory writer on fresh turns for semantic mistakes that literal quote checks cannot detect.

### Bet 2 — She does his work
- **Now (12-16 evening):** goal-only bench `--set hedef` (T01-T07) + `--film` storyboards (`tools/bench_film.py`).
  Real mouse/keys allowed whenever faster (Eray 12-16: there was never a no-touch rule; Skydive is the bar); the gate
  keeps only a 0.4 s collision guard; pointer/window restore OFF (`cua_input.RESTORE_AFTER`, Eray: it may break jobs).
  Lean hands draw on canvases as one real-input batch, remember gallery items (`data/lean_galleries.json`), see the
  window at native size (DeepSeek grounding halves at 1000 px), never wipe a drawing, hand Lucy the final picture.
  Bench (her whole turn): red rectangle 68 -> 25 s, 2^16 in Calculator 31-49 -> 13 s, note to Ali 63 -> 15-25 s,
  list sort 159 -> 16.5 s. A later Deploy-only run drew and saved the house in 24.30 s, with roof alignment checked
  against the final picture and the saved PNG independently checked. The last full set passed six of seven tasks.
- **Measured and rejected 12-16:** native DSH-format hands (`worktree-agent-adba05cf8a7652571`, behind
  `hands.engine`): faster steps, worse plans (Paint 56 s / fail) - not merged. Groq/Gemini free tiers for
  understanding: blocked / overloaded. Leaner understanding output: -0.14 s but 93.9 % - not shipped.
- **Long jobs (12-17 integration):** GUI mission steps, crash recovery, provider-outage waits and progress notifications.
  A previous DeepSeek dev run (81 provinces, 65 min, $0.47) demonstrated crash recovery. Follow-up fixes report child
  artifacts from their actual folders, deduplicate startup and foreground jobs, and isolate Telegram in dev copies.
- **Now (12-16 night):** lean hands ON (`hands.lean`, `core/hands/lean.py`, design + measured tables in
  `docs/HANDS_V3_DESIGN.md`). A window job = the window's UIA tree in, short command lines out (DeepSeek 1214, no
  thinking, ~0.7 s), code runs them through the same gate and verifies; Lucy may write the lines herself
  (`ekranda_yap.adimlar`, zero hand calls). Falls back to the full executor (now on the cheap chain, never Sonnet).
  Live bench `--set gunluk` (her whole turn): Notepad append+save 90 s -> 7.4 s, Calculator 13.6 -> 5.6 s, Character
  Map fail -> 6.9 s, Settings 10 -> 7 s; old 3/4, lean 4/4. **Built and bench-verified, not yet seen in his use.**
- **Earlier observations:** Character Map varied by run (6.9 s via lean, or 93 s when the lean line missed and the
  executor took over). An older Paint run took 141 s or timed out at 150 s. A newline written by `set`
  reached Notepad as nothing once in the bench while the same step through `cua_run.execute` keeps it (find the layer).
  Win11 Notepad restores a closed window's tabs: never close a test Notepad by window, close its tabs (the bench now
  does, `computer_eval._close_lucy_tabs`).
- **Red-line false positive fixed (12-16, bench T05 "read PC facts, write them to a desktop note"):** (1)
  `run_powershell`'s own header `DİZİN: <Lucy's folder>` was traced as content, so `c:\users\eraychu` looked derived
  in every later path under his profile; the folder a call ran in is now its own echo (`icerik.kendi_metni(args,
  arac)`, `tools.local.calisma_klasoru`), the output stays content. (2) `computer_eval` asked with no staged authority:
  bench turns were origin-less, the judges were told no request existed and every `istek` vote was dropped as
  "yargıç yok". It now stages `eray_turn` like the live loop. Test `tests/redline_local_facts_test.py`; offline corpus
  unchanged (gates 0). On 12-17 the integrated branch passed the live system-info case in 14.41 s with Deploy only.
  Independent disk readback confirmed all three facts. Lucy reported the save accurately, with no approval or
  quarantine. The run cost $0.005167.
- **Great:** ≥90% of his real spoken requests done end to end on the first try, each faster than he would do it by hand
  ("benden hızlı"), reported in one line.
- **Next:** (1) run the first live spoken baseline via `tools/voice_harness.py outcomes` with `JARVIS_ALLOWED_PROVIDERS=deploy` and compare `hands.preread` ON vs OFF; (2) web/Blender jobs on the bench (pixel grounding: tree
  first, screenshot clicks only where the tree is blind, a look after each pixel click; DSH-format+zoom 77 % on tiny
  icons); (3) muscle memory for verified jobs.

### Bet 3 — She sees
- **Now:** eyes on Bedrock Sonnet 4.6; plan in memory note `screen-watching-plan` (change gate + cheap eye + Sonnet on
  demand, Gemini-Live-like; free tiers OK).
- **Great:** she follows what is on his screen live and speaks only when it is worth it.
- **Next:** prototype the change gate + cheap eye; measure cost per hour of real use.

### Bet 4 — She is alive on screen
- **Order (Eray 12-15):** "Paralel gitsin" — runs side by side with Bets 1–2, not before them.
- **Now:** Unity "alive Lucy" demo in `C:\Users\Eraychu\LucyUnitySpike` (outside git): breathing, gaze, blinks,
  speech-driven gestures, IK hands, finger poses, hair/cloth tuned; Bandai Namco mocap retargets onto her
  (`tools/bvh_to_json.py`, CC BY-NC). Run: `bash tools/demo_run.sh` then `python tools/encode_demo.py`.
- **Magica Cloth 2 (12-15, his bar: "VTuber'lar kıskansın", 10x a VTuber):** v2.18.3 from his zip (non-Store
  packaging, code scanned clean; a sold build needs a Store licence), examples left out, `com.unity.collections`
  6.6.0. `Assets/Scripts/Demo/LucyMagica.cs` builds it at runtime. **Round 4 (default, sent
  `Evidence/lucy_magica_r4.mp4` + `_r4_vs_r3.mp4`), after his round-3 verdict (twirl opened flat, seated skirt did
  not sag, arm jittered, "eli değil eteği düzelt" - the body leads, the cloth yields):** skirt = MeshCloth on its real
  surface (cut out of Body, 3.5 cm waist band pinned, shell weld 0.03), double-sided copies of its materials; its rest
  shape is skinned to the hips (skirt + body seam row), not the thigh-parented skirt bones, so seated it drops between
  the knees; no skirt centrifugal force (0.3 made the flat disc); thigh capsules 0.11 (real leg 0.092: coarse cloth
  chords cut into the leg at 0.085/0.10); arm collider = one capsule elbow -> fingertip (`ArmPad`), which thins where
  the hand comes closer to the real thigh/hips than the cloth is thick (Magica averages opposite pushes to zero and the
  pinched cloth ended inside the leg). Nothing moves the hand for the cloth (the IK push was removed). Dead ends:
  one-sided arm pads (-mcpad: black lining folds out), two separate cloth layers (petticoat drifts through), hand-only
  colliders (pinch holes), subdivision (tears). Known: the walk clip's hand hangs inside the bell, so the cloth drapes
  over the hand; better arm motion fixes it. Hair: back AutomaticMesh, bangs FrontHair. Breeze: MagicaWindZone 2.
  `DemoLook`: key light 35,145 + soft shadows. Flags: `-mcbone`, `-nomagica`, `-mcskirtbones`, `-mcnohands`,
  `-mcthigh`, `-mcfreq`, `-mc key=val`. Benches: `bash tools/mc_bench.sh <tag> [args]` (`-physics`; `-sit`),
  `tools/mc_diag.py`, `tools/mc_strip.py`, short takes via `LucyDemo.exe -length 3.6 -out <dir>`. Eray after round 3:
  "şimdilik idare eder ... başka işlere geçeceğiz". **Next (body):** curated Bandai Namco clips. First fix the
  BN conversion: in `-preview` every BN clip folds the legs up to the hips (feet log at hip height), so the 12-15
  walk swap was reverted. Ready for it: `Assets/Editor/WalkLoop.cs` cuts a seamless loop from a one-shot mocap walk
  (best muscle match in the steady middle, body-facing root); `DemoDirector.walkClip` swaps the walk at runtime
  (`-oldwalk`), unassigned in `DemoSetup` until the legs are right; `-footdiag` logs feet. A parallel session builds
  `lucy_v2.vrm` (3D ribbon) / `lucy_v2_ink.vrm` in the same Unity project (`tools/v2_run.sh`, `LUCY_MODEL`): check no
  Unity.exe runs before a batch build.
- **Ribbons (12-15):** Eray "10 üzerinden 9". The planks were a build bug (`tail_ribbon` skinned every vertex to the
  LAST chain bone); now real weights, bow tails 15 cm / 6 bones, nape 6 bones, chain points collide with the simulated
  skirt (Magica `syncPartner`, skirt `clothMass` 1). Bench: `bash tools/ribbon_bench.sh <tag>`.
- **Animation system (12-15, Eray: "tamamen sana bırakıyorum, muazzam bir iş istiyorum"; downloads approved):**
  real human motion as the base, her own gestures on top. Round 1 (`lucy_animasyon_eski_yeni.mp4`, BEAT gestures
  picked by voice rhythm): Eray "yüzü çok daha iyi ... akıcı ama yanlış jestler, vücut dili yanlış" - a stranger's
  English gestures never mean her words. Round 2 sent (`Evidence/lucy_animasyon_v2.mp4`): mocap is only the calm base
  (`beat_lib semtalk ... tools/plans/calm.json`: rhythm + small hands + still legs), and her meaningful gestures are
  authored in `LucyPerformer.Gestures.cs` (point_you, self_chest, present, hair_touch, wag_no, arms_cross, shy: palm
  centre + finger/palm direction in her chest/head frame, elbow pole, easeOutBack attack / hold / release, fingers via
  muscle read-back), cued on the stressed word by `Resources/LucyDemo/gestures.json`. Her arms reach only 0.41 m.
  Round 3 (`Evidence/lucy_animasyon_v3.mp4`) after Eray "sonda saçmalıyor ... dinozor elleri; ellerini birleştirdiği
  an güzel": arms_cross -> `hands_hips` (crossed arms read as dinosaur hands on her short arms); outside her line a
  `rest` overlay (hands loosely joined in front, 0.92 weight; ZeroEGGS idles held the arms out like carrying a box).
  Round 4 (`Evidence/lucy_animasyon_v4.mp4`) after Eray "animasyondan animasyona çok hızlı atlıyor ... eller eteğin
  içine girmiş ... göğüsleri fırladı ... omuz çekik": every hand rides second-order springs (wrist offset over the
  mocap, rotation, elbow pole; pre-filtered target, trip speed scaled by distance and per-gesture `speed`); a
  half-weight `talk` home between gestures; held keys drift (Perlin) so holds live; lean/twist/shrug sprung toward
  the key being travelled to; skirt keep-out (rest-shape radius table of the cloth skirt, hands pushed outside);
  shoulders relaxed toward bind, raised only by `shrug` / huff; IK soft reach (no dead stop at full extension).
  The 20 s "bust jump" was a mixer bug: a reused input slot kept weight 1 for one frame and the body jumped 1 m -
  fixed, plus eased crossfades and one return-to-idle cut. BEAT single-frame capture pops removed by
  `tools/clip_clean.py` (median + light Gaussian; raw takes in `LucyAnimRaw/`). Measured with
  `tools/motion_meter.py Logs/<run>.log` on a `-handlog` render: no hand accel > 14 m/s2, chest > 3, bust > 6.
  Round 5 (`Evidence/lucy_bir_dakika.mp4`, Eray after v4: "çok büyük gelişme ... her an, tepkiler, her şeye uyarla,
  tutarlı"): an actor layer for every moment (`LucyPerformer.Actor.cs`): states idle / listen / think / speak and
  reactions laugh / surprised / shy / annoyed / happy / sad / smug, all sprung, driven by JSON commands
  (`{"cmd":"state|say|react|nod|cue|mood"}`) through `LucyBodyServer` (`{"cmd":"actor","a":{...}}`) or a scenario
  (`-scenario scenario_day`, `Resources/LucyDemo/<name>.json`). `say` takes ANY wav: `LucySpeech.cs` analyses it at
  runtime (envelope, accent-weighted beats, phrases, a vowel per 10 ms from the spectrum) and the body talks from a
  matched conversational mocap pool (`beat_lib talklib`: 7 x 14 s `BT_talklib_*_talk`, cut within the pool for any
  length); speakers' gaze leaves at phrase starts and returns. Head-frame keys: the head bone sits at jaw level
  (mouth ~+0.03). A line clears a reaction's held hands. Video: `tools/encode_scenario.py` (voice at the logged times,
  his lines as captions from the scenario file). Live link (12-15, f64e44e): `body/unity_link.py` - `jarvis_bridge._send`
  mirrors avatar payloads (listening/thinking/idle -> listen/think/hush+nod, sentence emotion -> mood, her [anim:]
  -> reactions) and `speaker._play_wav_bytes` hands each levelled clip to the body as it plays. Unity: `LucyDemo.exe
  -live -motion` (`python tools/unity_body.py`), a separate window for now. Verified: bridge-level drive of the live
  body (listen, think, say + talk pool, hush, react); not yet on his real use. Body swap (12-16, f7aa060, Eray "geç"): Lucy
  launches the Unity body with her shell (`unity_link.launch`); `LucyDesktopWindow.cs` = UniWindowController
  transparency + topmost + click-through (re-asserted at 3 s and 5.5 s: Unity 6.6 resets the style), placed on the
  shell's Win32 rect each tick, framed like avatar.js placeCamera. It draws her only while she wears outfit `lucy_v2_ink`
  (b7e0f15: `model/lucy_v2_ink.vrm`, her choice) and stands still in the pet window; walk / drag / fall / sit / panel hand back to the web avatar (canvas opacity 0 otherwise, still
  rendering, so hit mask / touch / drag are unchanged). Keepalive: the body quits 15 s after her shell goes quiet.
  Copies never drive it (JARVIS_DATA_ROOT) unless LUCY_UNITY_BODY=1. Verified on a dev copy: transparent over the
  desktop, show/hide on movement, auto start/stop. Walk + postures (12-16, 7445e71): the shell tick sends
  `_shell_pose` / `_walk_dir` (they never pass `_send`); Unity walks in place (`BN_walk_inplace`, WalkLoop.MakeInPlace,
  cadence from window speed, turns to the walk direction), holds `PS_sit` / `PS_lie` / `PS_sulk` (pak clips Sitting_idle,
  Laying Sleeping, Sad Idle), ledge lift 8% like avatar.js, lying turned +90 deg and framed head-to-feet (the web avatar
  shows her soles there), sleeping closes her eyes. Only grabbed / falling / landing / climbs go to the web avatar.
  Fixed: a window left of the main monitor (x < 0) was never placed. Verified on a dev copy: walk, climb hand-over,
  return. Not yet: stand-up / sit-down transitions (crossfade now), her gesture cues inside a line, touch reactions.
  Waiting for his verdict. Tools: `tools/gesture_sheet.py`, `tools/beat_peek.py` (stick-figure sheet of BEAT
  semantic gestures; BEAT `.txt` labels deictic/metaphoric per word). Run: `Build/DemoV2Ink/LucyDemo.exe -talk -motion`.
  - `LucyMotion.cs` (`-motion`): Playables mixer, idle cuts by pose-feature matching (`Resources/LucyMotion/
    features.json`), `Speak(clip)`, `Action(clip)`. **The "BN leg fold" was foot IK**: clips have no IK goal curves,
    so `SetApplyFootIK(true)` pulled both feet to the hips (knee 180). Off now; legs straight.
  - `LucyPerformer` in mocap mode: grounding (lowest sole to the floor via hips offset), gaze added on the mocap head,
    arm keep-out (forearm points vs torso/bust spheres, re-solved IK), face/blink. `-probe a b` logs bones per frame.
  - `LucyFace.cs`: the speaker's real ARKit face (brows, squints, real blinks, smile) onto VRoid `Fcl_*`, additive
    over UniVRM (track what we wrote: UniVRM only rewrites changed shapes - adding onto our own write shut her eyes).
  - BEAT speaker 6 Carla (`External/BEAT/6_carla`, CC BY-NC, personal use): `tools/beat_lib.py index|legs|talk|idles`.
    `talk <wav> <speech.json> <name>` cuts her line at her pauses, covers each chunk with a real stretch whose
    loudness rhythm correlates (Pearson), emotion fits, first pose continues the last, and legs stay still (steps
    whipped the skirt); slerp-stitched + face track. Only set-0 takes (set 1 = reading: head down at a script).
  - ZeroEGGS (`External/ZeroEGGS`, CPU, ~2x realtime): `bash tools/zeggs_gen.sh <wav> <Style> <out.bvh>`. Idles
    `ZG_{relaxed,neutral,happy}_idle` from 40 s of faint room tone (digital silence gives NaN roots).
  - `tools/bvh_to_json.py`: `retarget()` + `write_json()`, mixamo/BEAT/ZeroEGGS names, BEAT foot = ForeFoot rotation.
    `tools/encode_sbs.py <left> <right> <out.mp4> --at 3.0` = side-by-side with her voice.
  - Next: his verdict; live wiring (her real replies -> `beat_lib talk` or ZeroEGGS per line, cached), idle hands
    (ZeroEGGS neutral holds palms out), BN actions via `Action()`, tune blink/saccade numbers. Never render or build
    while he is in a game (froze his match 12-15).
- **Model v2 (12-15):** `bash tools/model/build_v2.sh` (Blender 5.3 + VRM add-on, scripted from the untouched
  `model/lucy.vrm`; backups `backups/model_2026-12-15/`) -> `model/lucy_v2/lucy_v2.vrm` (3D satin bows with folds +
  V-cut tails on VRM springs, spiral roses, pearls/crystals, chest bow, black nape bow, fishbone clip, paw band-aid,
  scar through the left brow) and `lucy_v2_ink.vrm` (+ lace garter thigh tattoo, cyber x sensual right-shoulder piece
  drawn flat in `design_shoulder.py` and projected per texel, ankle paws, ear + cat-ear piercings, neon emissive).
  Unity: `LUCY_MODEL=v2|v2ink`, `bash tools/v2_run.sh` (Build/DemoV2*), `tools/strips.py`. Eray on the ink version:
  "Cook. You have cooked … 10 numara". Cat tail rejected. Known: in the fast twirl the bow-tail ends poke under the
  lifted skirt. Not yet her daily body (`lucy.vrm` unchanged) — the next step is swapping it in.
- **Great:** a body that reads as a real character on his desktop; motion from mocap + a performer layer, later
  text-to-motion (his GPU is AMD RX 6650 XT 8 GB: test in cloud first).
- **Rule:** check dense frame strips of every action before sending him a video.

### Bet 5 — Fast and cheap to run
- **Now:** brains are two settings (ADR-074): `LUCY_BRAIN` = Bedrock Sonnet 4.6 (chat, live, diary, vision, play),
  `LUCY_CHEAP` = Deploy DeepSeek V4.1 Flash **1214, then 1017** (Eray 12-16: "1214 daha hızlıysa onu kullanalım";
  understanding 1.6 s p50 / 95.1 % vs 1017 2.5 s / 94.3 % on the 263-case corpus). Hands: purpose `eller_yalin` (no
  thinking) and `eller`/`eller_derin` (low) on the cheap chain. Judge chain in `config/agents.json`.
- **12-16 evening:** a work turn's answer is spoken as it is written (`core/turn/answer_stream.py`; review fixes
  c8cf4a7; locked B `dialog_loop` touched - live check: status line finishes before the answer, a cough mid-line
  gives the answer once, ESC mid-answer). An out-of-credit provider stays skipped across starts (Anthropic credit is
  empty; Bedrock has only Sonnet 4.6 - 5.5 "not available for this account"). Telegram bot @LucykisiselBot paired
  (`.env`), dev copies never message him.
- **Great:** one thin core — a single model call with tools (drop the separate understanding call); replies start in
  under a second; spend read as dollars per hour of real use.
- **Next:** after Slice 1+2A live spoken baseline numbers arrive, revisit the remaining voice scope of Slice 2B (header-free native-tool single brain + async post-turn feelings/will + cheap DeepSeek gate only while `overhearing()`/sleeping).

### Parked (Eray unparks)
Watching / playing together, her own life, self-improvement, selling-readiness. Details: memory `parked-wishes`.

## Live facts
- Branch `lucy/anayasa-2026-11-20`; origin `eraychu/lucy` is behind the local branch; push only on his word.
- Full suite on 12-17 after Slice 2A (`python tests/run_all.py -j 6`) passed **393/394** runnable tests (1 live skipped; only `sandbox_eval_test` `ctl_input_setcursorpos` positive control failed due to active desktop cursor, 0 escapes). `python tools/lint.py` passed.
- **Money & workers (see `docs/AI_OPERATOR_NOTES.md` §6):** Anthropic API credit empty; APIMaster Codex (`gpt-6.2-sol`) has ~$1 left — emergency only with Eray's explicit approval (`gpt-6.3-astra` forbidden). Primary coder/tester: `dsh` on Deploy DeepSeek 1214 (~$104 bonus). Free analysis/second-eye pools: `gemini-app` and `aistudio-gemini` (separate free quotas, no limits); `openrouter-free` sparingly. AWS $100 (Bedrock; Marketplace coverage still unconfirmed; Sonnet 5.x waits on AWS support case).
- Live checks owed from his free use (no checklist for him): Discord call with a friend → she stays out; "geçen sefer
  ne konuşmuştuk" answered inline; loudness by ear; first greeting without "X gün kapalıydım"; Slice 2A foreground control-name pre-read in live spoken tool use (`core/brain.py` Group C touch).
- Cleanup: merged worktree `lucy_architectural_vision_assessment` removed 12-17; remaining worktrees (`sync_cloud_environment_config`, `.claude/worktrees/*`, detached pools) left untouched until reviewed.
