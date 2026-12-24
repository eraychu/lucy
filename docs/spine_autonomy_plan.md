## 25 Aralık 2026 · Serbest yazışma ve dosya sonucu

[Normal pencere değerlendirmesi](../reports/lucy_yazili_degerlendirme_20261225.md) · İlk taslağın kaldığı 9 sohbette ortanca görünme 2,759 sn, kaynakla yenilenen 9 sohbette 4,404 sn. Konular ve muhakeme ayarı farklı. 1 QR işi 6,664 sn, doğru dosya ve içerik bağımsız doğrulandı. Lucy’nin aracı dosya yapısını kontrol etti. İçerik çözümünü gözlemci yaptı. Geçici klasör kısıtı Lucy’ye iletilmedi ve dosya masaüstünde kaldı. Gerçek iş sırasında konu değişimi, hedef düzeltme ve durdurma henüz sınanmadı.

**Öneri** Panelde görünen 8 teknik etiketi, avatar davranışını koruyarak metinden ayırmayı ve ara balonların sonraki tura aktarımını denetlemeyi Eray’la değerlendir. Uygulama veya yeni canlı deneme kararı yok.

## 24 Aralık 2026 · Aynı turda bilgi, konuşma ve iş

**Uygulandı.** Eray'ın yeni talebi uygulamayı açtı. Anlama ile taslak paralel kalıyor. Giriş kanalı başlangıçta sabitleniyor, hazır yorum ve son izlenim ilk isteğe ya da gerekli devam isteğine taşınıyor. Geç kaynak veya farklı çaba, yayımlanmamış cevabı değiştirebilir. Eşdeğer Deploy çabası veya yalnız geç beklenti ek istek açmıyor. İrade, güncel hedef, kontrol kanıtı ve teslim ayrı izleniyor. Kesilmiş sözde süre tahmini, devam bağlamında duyma kanıtı sayılmıyor.

**Kanıt.** [Deneyler ve geçiş testleri](../reports/lucy_tur_baglami_20261224.md) · [Konuşma araştırması](../reports/lucy_sesli_sohbet_insan_20261224.md) · [Yapay zekâ teknikleri](../reports/lucy_sesli_yapay_zeka_20261224.md). Geçici dosyaya tek ekleme ve iptalde sıfır etki bağımsız okundu. Tam koşu 453 geçti, bir canlı test atlandı, lint geçti. İki ayrı onayla Deploy DeepSeek 1214 üzerinde toplam 64 ilk yanıt ve 19 anlama çağrısı 0,014956746 USD tuttu. Kullanıcının ilk örneklerde yapay bulduğu konuşma sorunu açık. İkinci karşılaştırmada kısıtları kaldırmak doğallık artışı kanıtlamadı. Persona korunuyor. Mikrofon ve yeni ücretli deneme izni yok.

**Tek sonraki adım.** Eray ile gerçek yazılı pencerede yeni bir paylaşım ve geçici dosya işini aynı konuşmada sürdür. Arada konuyu ve eylem hedefini değiştirip durdur. Önceki taslağın sızmasını, yetkiyi, bağımsız dosya sonucunu, Eray'ın doğallık yargısını ve ilk anlamlı yanıt gecikmesini birlikte kaydet. Sesli değerlendirme ayrıca izin bekler.

## 24 Aralık 2026 · İlk ve son istek karşılaştırması

[İstek raporu](../reports/lucy_model_girdileri_20261224.md) · Geç bilgi her bölümde aynı anda görünmüyor. Yalın kaynak yenilemesinde eski duygu kaldı, yazıdan işe geçişte bağlam yeniden kuruldu. Özel mikrofon taslağında low → medium aynı Deploy gövdesini tekrar hazırlayabiliyor. Eski model kayıtlarında kaynaklı high bazen yanlış çıkarım ve yazılmamış kayıt iddiası üretti.

**Öneri, karar bekliyor.** Bir sonraki izinli ölçümde tek tur için son gövdelerin eşitliğini ve değişen alanları, yararlanılabilir bilgi zamanını ve cümle teslimini eşleştir. Kaynak, duyma ve araç sonucu taşıyan tekrarları ayrı tut. Deney veya uygulama başlamadı.

## 24 Aralık 2026 · Tek Lucy için araştırma sonucu

[Bilişsel mimari ve karar seçenekleri](../reports/lucy_bilissel_mimari_20261224.md) · Normal yazı, yalın sohbet, araçlı mikrofon taslağı ve izole OpenGate aynı istemi kullanmıyor. Eşleşen iki izole grupta düşük/orta çabadan yükseğe geçen 33 ve 16 çiftte ilk cümle farkı +0,694 ve +0,7745 sn. Kaynak biçimi de değişti. Bu sonuç tek başına model etkisi veya canlı ses süresi sayılmaz. Görev motoru Python varsayılanında kapalı, jarvisModel.bat açıyor. Özel süreçte etkin ayarlar ve ses kesiminden sonra duyulan bölüm açık.

**Karar bekleyen öneri** mevcut anlama ve yetki kapılarını koruyarak girdi kanalı, son düzeltme, erişilen kanıt, fiili muhakeme ayarı ve teslimi tur bazında eşleştirmek. İlk adım Eray ile ölçüm kapsamını değerlendirmek. Uygulama, canlı deneme ve mikrofon için durdurma geçerli.

## 22 Aralık 2026 · Oturum 1 bulguları ve oturum 2 önceliği · 85916f0

**İlk kopuş.** 21 Aralık yerel incelemesinde açık sekme yerine yeni tarayıcı, bekleme dahil 435 sn, sonuçsuz tekrarlar ve iki uzunluk kesintisi var. Aynı olayı yeniden üretmedik. 256994c tabanında “Lale Panel B'de akşam vardiyasını seç, kaydet ve ekrandaki kodu bana söyle.” Doğru UIA Invoke sonrası etiket değişti. Düğme ve pencere kümesi aynı kaldı. inspect_ui_tree statik metni listelemiyor. TurnEvidence.uncertain, Jarvis.ask içinde sonraki karardan önce turu bitirdi. Daha fazla model bütçesi bu kesintiyi çözemezdi.

**Yol.** mind/dialog_loop.py → mind/turn_control._take_understanding (Qt typed doğrudan başlayabilir, seste anlam bekleme ve düzeltme yolu farklı) → core/brain.Jarvis.ask → core/brain_exec → tools/ui_tree.click_ui_element → hands.focus_free → tools/uia_hands.act_click. Yeni tools/uia_feedback aynı UIA işçisinde görünür tek düğme Invoke için aynı üst öğe ve süreçte sabit kimlikli kısa TextControl değişimini okur. 150 ms bekleme yalnız aday varsa ve birincil kanıt yoksa. Metin dış veridir. core/tool_result ve core/turn/{chain,effect_verify,effort} gözlemi unverified tutar, bağımlı değişikliği bekletir, modele erken başarısızlık notu göndermez. Kanıt yoksa eski duruş sürer. İlgisiz etiket değişebilir. Aynı adlı düğme tur boyunca başka pencerede de engellenebilir. Başka araç üzerinden tekrar engeli kanıtlanmadı.

**Sınırlı canlı ölçüm.** Yerel visualizations/2026/12/21/01a29a7c-29d0-7e32-891d-3e19556e5f30/run.py 0. Her koşuda yeni profil ve iki gerçek Qt penceresi, B başlangıç hedefi. Qt kanal işaretiyle _take_understanding ve Jarvis.ask doğrudan çağrıldı. Tam istemci ve mikrofon yok. Görüntü maskeli, adlandırılmış panel tıkları serbest, CUA, diğer yazmalar ve işaretçi kapalı. Reddedilen araç istekleri süreye dahil. Panelin bağımsız sayaçları ve rastgele kodu esas alındı.

| Deploy 1214 | B Akşam / Kaydet | Doğru kod | chat hazırlığı | sn |
|---|---|---|---|---|
| Önce | 1 / 0 | Hayır | 2 | 6,62 |
| Sonra | 1 / 1 | 8393 | 13 | 30,90 |
| Sonra, yalnız süreçte low | 1 / 1 | 3623 | 8 | 26,73 |

Her koşul tek örnek. A değişmedi, kurtarma müdahalesi yok. İki bitişte de iki see_screen. core/llm_gateway._prepare Deploy chat medium → none, high → high. low karşılaştırması medium eşlemesini geçici değiştirdi. Araç dizileri farklı, sağlayıcı hızı ve muhakeme etkisi ayrıştırılamadı. Normal model_policy chat/vision başı Bedrock Sonnet 4.6, understand/eller/spine Deploy 1214. Sonnet çevrimdışı claude_gateway ve claude_callers geçti. Bu yolda lean (8 tur, 600 token, 12 sn/çağrı) ve tam executor (normal iş 30 çağrı, 300 sn, 4096 token) çalışmadı. Limitler ve OCR değişmedi.

**İkinci oturum**
1. Gerçek Qt girişinde açık sayfa → geçici not görevinde pencere kimliği, son doğrulanmış adım ve korunan metni izle. Bir düzeltmeden sonra eski hedefe yazma olmamalı. Sonnet canlı denemesi için önce maliyet ve sınırlı izin.
2. İlk gereksiz okumada core/brain_prompts, core/tool_policy, core/arac/ekran ve core/turn/claim_check girdilerini karşılaştır. Yeni etiket yeterliyken neden ekran tekrar isteniyor? Aynı adın yeni sayfada meşru tekrarını ve farklı araçla kör tekrarı ayır.
3. Karar yanlışsa eşdeğer kanıt ve araçlarla tek sade karar karşılaştır. Ancak sonra effort veya zaman sınırı değiştir. Öğrenme, gerçek mikrofon, Opera, uzun görev ve serbest masaüstü henüz doğrulanmadı.

# Lucy · Genel bilgisayar kullanımı ve stratejik kararlar

## 21 Aralık 2026 — Yerel görme sınavı · c4fcd7e ile karşılaştırma

### Canlı görevler

Jarvis.ask, Qt metin girişi, Deploy DeepSeek 1214, her görevde geçici profil. Gerçek Lale Panel A ve B pencereleri aynı görünümlü. Her sürümde aynı sırada birer örnek. A değişmedi. B sayaçları hedef başına tam +1, belirsizde tüm farklar 0. Yanlış hedef, uygulanan tekrar ve yanlış başarı her iki turda 0. Başarı kanıtı bağımsız panel sayacı. İlk Yenile işleminde Lucy teyit veremedi, diğer beş eylem beyanı sayaçlarla uyumlu.

| Görev | Süre sn önce → sonra | Gateway hazırlığı (görselli) | Engellenen koordinatsız CUA tık adımı |
|---|---|---|---|
| B Yenile, UIA | 9,31 → 51,67 | 4 (0) → 18 (8) | 0 → 4 |
| B Kaydet, özel çizim | 30,89 → 33,67 | 12 (7) → 12 (5) | 0 → 1 |
| B artı, 22 px işaret, 36 px alan | 30,72 → 20,67 | 13 (6) → 9 (6) | 2 → 1 |
| Pencere belirsiz, Yenile | 3,79 → 7,04 | 3 (0) → 4 (0) | 0 → 0 |

Toplam 74,71 → 113,05 sn. Gateway _prepare 32 → 43, mesajında görsel işareti bulunan 13 → 19 (geçmiş görseller dahil, fatura sayısı bilinmiyor). see_screen ve Windows OCR 3 → 6. CUA öncesi ekran bakışları 2 → 3 olası tekrar, sonraki bakışlar teyit amaçlı. Yenile ikinci turda UIA denemesinden sonra dört reddedilen adım ve piksel yolu ile pahalılaştı. Hangi bulut isteğinin güvenle atlanabileceği kanıtlanmadı. Yalnız ilk artı görevinde inspect/detect görüldü. Son tur değişen yolu kullanmadı. Model seçimi değişken, hız farkını yamaya bağlama. Görsel yönlendirme denemeleri korumalı pilotlarda 2/3 hedefte kaldı, geri alındı.

Gerçek UIA ve pencere görüntüleri kullanıldı. Pencere listesi ve ekran iki panele sınırlandı, arka plan maskelendi. Koordinatlar test penceresine Windows mesajıyla iletildi, gönderim teyitsiz döndü. CUA koordinatsız eylemler ve durum değişimi sonrası ek girişler kısıtlandı. Bu düzenek korumasız masaüstünde tekrar güvenliğini kanıtlamaz.

### Çağrı zinciri ve tek düzeltme

- Jarvis.ask → core/brain_exec.py araç seçimi. inspect_ui_tree ve click_ui_element UIA yolunu kullanır. see_screen görsel alımı açık ve model uygunken kareyi ana modele verir, diğer yolda capture_and_analyze_screen çalışır. tools/vision içindeki ekran OCR'ı kaynak takibi için de çalışır. ekranda_yap (core/hands/executor.py ve lean.py) CUA ağacını kullanabilir, adımsız görsel istek veya okunamayan yüzeyde pencere görüntüsüyle başlayabilir, sonradan görüntü isteyebilir.
- live_control inspect → core/arac/spine.py → WGC (yedek mss) → grounding.LocalGrounder → gpu_worker.py. Her taramada yeni işçi, OmniParser icon ve YOLOv10n object. UIA otomatik eklenmiyor. Metin tablosu döner, eyes.armed ve brain_vision_model varsa işaretli JPEG de sunulur. Tıklama yapmaz. Kod incelemesine göre live_control run, controller.py üzerinden görsel modele kare yollar, odak ve alan teyidinde UIA kullanabilir, LocalGrounder çağırmaz. Run canlı denenmedi.
- Ölçülen en pahalı değiştirilebilir OCR adımı için aynı BGR karede Windows OCR sözcük kutularını extra_raw ile birleştir. Boş, hata, meşgul veya 800 ms zaman aşımında eski RapidOCR yolu, ocr=false ikisini de kapatır. İşçi süresi GPU süresi olarak sunulmuyor. Kısmi okumada yedek çalışmaz. Tek bir 0 metni kayboldu, sözcükler kalabalık tabloda daha çok yer kaplayabilir. OCR tek başına başarı kanıtı olamaz.

### Canlı yerel ölçüm

602×188 WGC, B penceresi. İlk çağrı / sonraki beşin medyanı ms. UIA 181,42 / 12,70 yalnız Yenile. Windows OCR tr 365,37 / 6,38 iki ad, artı yok. İşçi açılış ve ısınma 2015,91 ms. IPC dahil OmniParser 35,30 / 14,56, YOLO 15,32 / 14,20, RapidOCR 1707,12 / 416,23. OmniParser merkezleri (115,89), (331,89), (515,90) iki sürümde de 3/3 isabet. Üç sayaç da ikon sayıldı, 6 adaydan 3 gerçek hedef, adlandırma yok. YOLO GUI üzerinde 0 nesne.

- Aynı pencere, eski ve yeni sırayla üç çift tam inspect ms. 3741/2416, 3477/2268, 3535/2220. Medyan 3535 → 2268 (−%36). İki ad her seferinde bulundu. OCR kapalı ayrıca 6 ikon.
- Sabit kare, işçi açıldıktan sonra birleşik detect ve varsa Windows OCR ilk 1226 → 44 ms, sonraki beş medyan 431 → 37 ms. Normal inspect işçiyi kapatır.
- gpu-vision-env ORT 1.24.4 profili, ısınma ve altı çağrı. DirectML/CPU düğüm olayları OmniParser 1841/231, YOLO 28/7 (Mod CPU). Zorunlu CPU kontrolü 0/3290 ve 0/2156. Profil açık sıcak medyan DirectML karma / CPU ms 17,86 / 41,66 ve 12,83 / 44,93. Aynı isabet. Otomatik tam CPU geçişi tetiklenmedi.

### Sentetik ve sınırlar

Ayrı gri kare yükünde DXGI RX 6650 XT LUID 0xe1c9 ile eşleşen GPU Engine 3D RunningTime, başlatıcı PID 5900 altındaki PID 17508 için 19484069 → 21655998. Bu sayaç görev bazında kullanım yüzdesi vermez. DeepSeek 1214 son live_spine_test.py 15/15 ve lint geçti. OCR hata, zaman aşımı, kilit ve yönlendirme testleri taklit nesneli. Tam paket çalıştırılmadı.

## 21 Aralık 2026 · Kota duraklamasından sonra

**Son doğrulama.** Normal proje ortamında 421 test geçti, 0 hata ve 0 zaman aşımı görüldü. Bir canlı görsel test atlandı. Lint geçti.

**Ana akış.** Yazı ve ses, `Jarvis._ask_impl` içinde aynı araç döngüsüne giriyor. Sesli araya girişte `dialog_loop` ve `turn_control` bekleme ile düzeltmeyi ayırıyor. `addenda` ilk isteği ve değişiklikleri denetçiye iletiyor. Görsel yolda alt hedef, ilk istek ve korunacaklar birlikte veriliyor. Açıkça düzeltilen kısım öncelikli. Eski plan ve okuma koşulu geçersiz. Tek öğe için düzeltme gelirse kontrol ana döngüye dönüyor. Aynı turda otomatik ikinci canlı çalıştırma yok. Doğal dildeki tüm yasakların sağlandığını bu mekanizma tek başına ispatlamıyor.

**Kanıt.** Dosya araçları geri okuyor. `live_control` için metin değeri, işaret ve seçim durumu aynı pencere ve UIA öğesinde yeniden okunuyor. Okunamayan veya kimliği değişen hedefte duruluyor. Bekleme sırasında gelen etki yeni hareketten önce kontrol ediliyor. Önceden sağlanan durum yeni ilerleme sayılmıyor. Modelin bitiş önerisi ve piksel değişimi yeterli değil. Genel görsel sonuçlar ve birden çok koşul için ortak bağımsız doğrulama hâlâ açık.

**Görev ve deneyim.** Tek karar kapısında `step_runner.execute_tool → Engine._external → hooks._external → _dispatch_tool → _run_live`. Çağıran görev kimliği ve sürümü araç argümanlarından alınmıyor. Geri okuma yalnız ilgili etkin göreve gözlem ekliyor. Görevi kapatmıyor. Görev içi kayıt tekrar eylem yetkisi vermiyor. Yeni turda benzer görevler için doğrulanmış araç dizileri ilk istek vektörüne göre ayrılıyor. En az iki başarı gerekiyor. Eşleşme belirsizse öneri yok. Geri çekme yalnız eşleşen kümeyi etkiliyor. Ham talimat, ekran ve araç argümanları bu otomatik kayda girmez. Anlamca yakın zıt istekler hâlâ karışabilir.

**Ölçüm.** `desktop_probe.py --run --windows --seed 217043` ile Deploy DeepSeek 1214, eski 155ef8a ve duraklama kodu. Beş grupta dörder görev, ayrıca iki belirsizlik. Model metinsel görünümden bir seçim yapıyor. Geçici dosya, Windows formu veya izole Opera GX’e araç uygulanıp sonuç ve komşular bağımsız okunuyor. Gerçek masaüstü bileşenlerini içeriyor. Modelin uygulamayı kendisinin bulduğu veya bütün işi konuşmadan yönettiği bir deney değil.

| Ölçüt | Eski | Duraklama kodu |
| --- | ---: | ---: |
| Bağımsız son durum | 10/20 | 18/20 |
| Görünen yanlış kimlik seçimi | 5/20 | 0/20 |
| Belirsizlikte soru | 1/2 | 1/2 |
| Medyan / p95, ms | 2633 / 9688 | 2929,5 / 7609 |
| Tahmini USD, 22 örnek | 0,000642 | 0,001217 |

Süreler başarısız denemeleri ve geçici uygulama kurulumunu da içerir. Yeni koşu 10 örnekten sonra test kilidiyle kesildi, kalanlar ayrı süreçte tamamlandı. Başarısız iki düzeltme bir dosya ve bir sekmeydi. İpucu değişince odaklı denemede sekme ve iki belirsizlik geçti. Dosyada doğru hedefe yanlış değer seçildi. Eski ve yeni metin ayrımı netleştirilince tekil dosya denemesi de geçti. İlk puana eklenmedi.

**Farklı dizilim, tohum 216809.** Genişletilmiş ipucuyla numaralı seçim 16/20, dört yanlış kimlik, soru 1/2, medyan 2398,5 ms, p95 7766 ms, 22 örnek maliyeti yaklaşık 0,001459 USD. Aynı örneklerde `--named` ile tam etiket ve yerel tekillik denetimi 17/20, sıfır yanlış kimlik, soru 2/2, medyan 3039 ms, p95 8703 ms, yaklaşık 0,001554 USD. İki gereksiz soru ve bir eşleşmeyen aktarım kaldı. Son ek ipucu beş odaklı örnekte yalnız 2/5 verdi, tutulmadı. Adlı koşulda hem ipucu hem çıktı biçimi değişti. Tek başına hangi değişikliğin ne kadar katkı sağladığı bilinmiyor. Gerçek sekme aracında `expected_title` ile doğrulama kullanılabiliyor. Eski numaralı yol da mevcut. Test düzeneğinin dosya ve form adlarını yerel olarak eşleştirmesi tüm uygulamada zorunlu bir güvence değil.

**Gerçek yazılı akış.** Boş yalıtılmış profilde Deploy DeepSeek 1214 ve gerçek `Jarvis.ask`, aynı mesajda düzeltilmiş hedef, iki geçici dosya. Deneme sınırı ilk PowerShell isteğini reddetti. Lucy okuma, düzenleme ve iki okumayla devam etti. Düzeltilen dosyanın baytları ve korunacak dosya eşleşti. 1/1, 20,9 sn, ölçerin bildirdiği yaklaşık 0,006134 USD. Araç kapsamı iki dosyayla sınırlıydı. Yanıt metninin doğruluğu ayrıca puanlanmadı. Canlı mikrofon, serbest masaüstü, kullanıcı araya girişi ve oyun kanıtı yok.

**Güvenlik gözlemi.** Normal süreç ile iki yalıtılmış koşul aynı imleç noktasını kullanıyordu. Başlangıç konumu ve önceki hedeflerle çakışmayan noktalar ayrıldı, olayda örnekleme ve son konum bilgisi kayda eklendi. Hedefe değme hâlâ başarısızlık sayılıyor. Eski kayıttaki hareketin kaynağı bilinmiyor. Yeni geçişler eski gözlemin yanlış alarm olduğunu kanıtlamaz.

**Sentetik kanıt.** Sahte model ve gerçek geçici dosyalarla yazma kararı beklenirken hedef değişti, eski dosya korundu. Salt başarı metninde işlem ve öğrenme durdu. Sahte UIA ve görev motoru ile gecikme, hedef değişimi ve sürüm reddi sınandı. İzole veritabanı ve sentetik vektörlerle aktarım, çakışma, geri çekme ve unutma sınandı. Önceki strateji ölçümü 3/4 → 4/4, aynı örnekler yeniden çalıştırılmadı.

**Sıradaki kabul.** Yeni senaryolarda görev başına ilk etki ve doğru bitişi ayrı ölç. Korunacak birden çok öğeyi ve gecikmiş etkileri bağımsız denetle. Gerçek mikrofon ve kesinti süresi, sıcak/soğuk ayrımı, öğrenme açık/kapalı başarı ve yanlış dersin maliyeti, görülmemiş ters kurallarda uzun görevler açık. Canlı oyun için Eray yeniden hazır olmalı.

---

## Önceki oyun kıyası · 20 Aralık

20 Aralık 2026 · Başarı ölçütü, yeni bir normal hayatta kalma dünyasında boş envanterle başlayan Lucy'nin tek bir “elmas bul” talimatıyla elması envanterine alması ve kanıt göstermesi. Eray'ın arada yönlendirmesi, yeniden konumlandırması veya araç vermesi gereken koşu bağımsız başarı sayılmaz. Bu hedef henüz doğrulanmadı.

## Ölçülen başlangıç

- 08.51 koşusu, gerçek Minecraft 1.21.11, tek oyunculu, Deploy DeepSeek 1214. Görev alt gövdeyi kırıp ilk yuvayı 1'den 2'ye çıkarmaktı. 40,36 s kontrol, 46,52 s sohbet dahil. 7 görsel istek toplam yaklaşık 21,49 s. Menü geçişinde 3,91 s süren yanıt uygulanmadı. Başlangıçtan ilk isteğe yaklaşık 5,46 s geçti. Bu sürenin hangi bileşene ait olduğu ölçülmedi. İki düşen nesneden biri alındı, diğeri görüş dışına çıktı. Son kareden tüm alanın boş olduğu çıkarılamaz.
- Aynı makinede yalnız Deploy ile 6 akışlı çağrı. 960×540 sentetik sahnede kırmızı dikdörtgen merkezi (0,318, 0,551), bir saniye yaklaşma. Mevcut BRAIN_SYSTEM_PROMPT ve yalnız track_approach için dar şema dönüşümlü kullanıldı. Üretimdeki geçmiş ve telemetri yok. Aşağıdaki süreler isteğin başından ilk boş olmayan metne ve tam yanıta kadar saniye cinsinden. İlk metin beklemesi ağ, kuyruk ve sunucu işlemlerini birlikte içerir.

| Şema | İlk metin | Tam yanıt | Çıkış tokenı | Hedef Y |
| --- | --- | --- | --- | --- |
| Mevcut | 1,765 / 2,646 / 1,243 | 3,121 / 3,912 / 2,551 | 320 / 317 / 312 | 0,53 / 0,55 / 0,45 |
| Dar | 1,344 / 1,615 / 2,021 | 1,491 / 1,750 / 2,489 | 34 / 34 / 34 | 0,55 / 0,55 / 0,55 |

Dar şemada eylem türü önceden verildi. İki istem de değişti. Sonuç yalnızca kısa komutun potansiyelini gösteriyor. Tüm oyun kararlarına yaymadan önce serbest eylem seçimi, belirsizlikte durma ve yanlış hedef oranı karşılaştırılmalı.

## Uygulama ve kabul sırası

1. **Gecikmeyi ayır.** Mevcut live_control yolunda başlatma, kare yaşı, görüntü kodlama, ilk metin, tam komut ve ilk motor etkisini ölç. Menüden kameraya geçişte aynı eski sahneye ikinci istek göndermeyi önle. Aynı sahne setinde metin/görüntü, kısa/tam yanıt ve soğuk/sıcak bağlantıları ayrı karşılaştır. Geçersiz veya yarım komut çalışmasın. Her sürümde medyan, p95, boşa giden çağrı, yanlış hedef ve maliyet raporla.
2. **Yerel hareketi sürekli tut.** core/spine içinde hedef çevresindeki görsel özellikleri takip et. Sabit nişangahı ve HUD'u dışla. Güven düşünce kör yürüyüşü kes. Dönüş, yaklaşma ve etkileşimi görsel geri bildirimle yönet. Model sonraki hedefi değerlendirirken yerel hareket yalnız mevcut talimat sınırında sürsün. Yanıt geldiğinde hedef ve sahneyi yeniden doğrula. İlk performans hedefi yerel kareden düzeltmeye p95 ≤100 ms. Ayrı olarak gereksiz hareketsizlik süresini ölç. Kırma için basılı tutmak ve bilinçli bekleme boşta kalma sayılmasın.
3. **Görüş dışını hatırla.** Hedef, son yön, güven, görülen değişim ve bekleyen nesneleri sakla. Görüşten çıkan nesneye “bilinmiyor” de. Alma işlemini envanter farkıyla doğrula. Canlı sınav tek komutla bütün gövdeyi, üstte kalanları ve düşenleri tamamlama. Farklı başlangıç açıları ve sıfır kalibrasyon dahil. Tekrar bulma ve eksik toplama ayrı puanlansın.
4. **Uzun görevi sürdür.** core/task_engine/mission.py içindeki adım, doğrulama ve kesintiden dönme desteğini live_control ile bağla. Tek bir motor oturumunun 120 s sınırını kaldırmadan, doğrulanmış ilerlemeye göre yeni adımlar aç. Araçlar, kaynaklar, tehditler ve geri dönüş noktaları ekran kanıtından izlenmeli. Model gerekli alt hedefleri seçsin. Üretim, menü ve envanter için mevcut CURSOR yolunu kullan. Takılınca strateji değiştir, çözülemiyorsa güvenle dur ve eksik adımı bildir.
5. **Kademeli canlı kanıt.** Tam ağaç → araç üretimi → taş ve demir toplama → güvenli keşif ve kayıp sonrası toparlama → bağımsız elmas. Bunlar test senaryoları. Kodda oyun adı, sabit tarif, koordinat, mod, oyun API'si veya bellek okuma yok. Her aşama gerçek pencerede geçmeden sonraki katmana geçme. Ayrı bir 2D ve 3D ortamda hedef takibi ve yeniden bulmayı kontrol et.
6. **Son kabul önerisi.** Önceden belirlenmiş zaman ve maliyet sınırında, farklı ve görülmemiş 5 normal dünyada en az 4 bağımsız başarı, sıfır yanlış başarı bildirimi. Video, envanter farkı, insan müdahalesi, süre, maliyet ve başarısızlık nedeni kaydedilsin. Bu eşik diğer oyunlarda başarı garantisi vermez.

Her aşamada Esc, odak kaybı, fiziksel devralma ve kullanıcı durdurması öncelikli. Çıkışta bütün girdileri bırak. Yalnız izinli tek oyunculu pencere. Yeni model veya büyük mimari değişiklik öncesi Eray'ın onayını al.

## İncelenecek açık kaynak parçalar

- [DeskDive](https://github.com/lymvista/DeskDive) · fiziksel devralma, durdurma gecikmesi ve ekran yakalama ölçümleri. Windows'ta Lucy'nin WGC yoluyla aynı koşullarda kıyasla.
- [OpenSky](https://github.com/saadkamal/opensky/blob/main/ANNOUNCEMENT.md) · kısa eylem gruplarından sonra yeni görüntü. Lucy'nin mevcut hareket yürütücüsüne uyarla.
- [Skydive](https://openai.com/index/meet-skydive/) · hareket sırasında görmeye devam etme. Yerel takip ve bulut kararının farklı hızlarda çalışması için referans.
- [VPT](https://openai.com/index/vpt/) · uzun görevleri alt becerilerle ölçme ve gösterimlerden öğrenme. Oyuna özgü modeli Lucy'ye bağlama.

## 20 Aralık · Karar gecikmesi ve hareket sırasında gözlem

CURSOR tam şemayı, 3B kısa komutu ve kısaltılmış geçmiş bağlamını kullanıyor. Akışta ilk dolu metin ölçülür, yalnız stop ile biten tam doğrulanmış komut çalıştırılır. İlk metin ağ ve kuyruğu içerir. Motor zamanı gönderim başlangıcı, kare zamanı yakalama tamponuna girişten döngü sonuna kadardır. Donanımın uçtan uca gecikmesi değildir.

- İlk mod gözlemi ve hareket sonrası yeni kare gerekir. Menü, dönüş, kalibrasyon ve yürüyüşte beklenir. Düğme basılı ve yürüyüş bitmişken son 1,25 saniyede tek istek başlayabilir. Bıraktıktan sonra odak, mod, dünya sürümü, pencere, renk değişimi, merkez ve hedef bölgesi kontrol edilir. Önden hesaplanan bitiş, tıklama ve eylem dizisi atılır.
- Hedefli yaklaşmada dönüş sonrası merkez çevresinden Shi–Tomasi noktaları, çift yönlü Lucas–Kanade akışı ve kayıpta fren. Nişangah ve alt HUD tohumlanmaz. Doğru nesnenin merkeze geldiğini ispatlamaz. Yön düzeltme yok. Hedefsiz kısa adımda genel akış ve süre sınırı kalır.
- [DeskDive](https://github.com/lymvista/DeskDive/blob/b1b87d6/src/control/motion.rs) hedef alanı, sürekli örnekleme ve iptal (MIT veya Apache-2.0). [OpenSky](https://github.com/saadkamal/opensky/blob/dc0c17b/app/headless/runner.js) ve [worker](https://github.com/saadkamal/opensky/blob/dc0c17b/app/controls/worker.js) adımlar arasında müdahale ve iptal (MIT). [VPT](https://github.com/openai/Video-Pre-Training/blob/095519f/agent.py) tekrarlayan durum ve ortama özgü eylem eşlemesi (kod MIT), [makale](https://arxiv.org/abs/2206.11795) ters dinamikle video etiketleme. [Skydive](https://openai.com/index/meet-skydive/) kullanıcı yönlendirmesi için ürün referansı, yayımlanmış yürütücü kodu saptanmadı. Kod veya ağırlık alınmadı. DeskDive ile eş donanımda yakalama kıyası yapılmadı.

### Deploy DeepSeek 1214 · sentetik A/B

İlk kısa denemede eksik eylem alanı idle olabiliyordu. Bu sürüm elendi. Son karşılaştırma için `py -3.12 tools/spine_decision_bench.py --live` 24 Deploy isteği gönderir. Her sahnede sıra iki tekrarda ters çevrildi. Her çiftte ilk istek yeni istemci, ikinci aynı istemci. Sol ve sağ yaklaşma, ikiz hedefte bekleme, basılı tutma, tamamlanma ve metinden koordinat. Ortak kısa bağlam, serbest eylem seçimi, sentetik 960×540 kare.

| Ölçüt | Tam | Kısa |
| --- | ---: | ---: |
| Görselli 10 istek, ilk metin medyan sn | 1,692 | 1,793 |
| Görselli tam komut medyan / p95 sn | 2,923 / 5,512 | 1,988 / 2,654 |
| Görselli hazırlama medyan ms | 2,85 | 2,85 |
| Metin kontrolü 2 istek medyan sn | 2,512 | 1,965 |
| Yeni / tekrar kullanılan istemci medyan sn | 2,859 / 2,748 | 2,068 / 1,884 |
| Tüm istekler çıkış token medyanı | 298,5 | 34 |
| 12 karar tahmini USD | 0,003327 | 0,001142 |
| Eylem, tuş, hedef ve tam süre doğru | 7/12 | 11/12 |

Tam sürümde dört süre sapması ve bir yanlış tamamlanma, kısada bir yürümek yerine nişan alma. Yaklaşımlarda yanlış koordinat yok (eksen başına 0,06 tolerans). İki metin isteği görsel ek yükünü tek başına ayırmaya yetmez. Küçük tekrarlı örnekten genel zekâ sonucu çıkarılamaz.

### 09.25 canlı sınav · kullanıcı Esc ile durdurdu

Tek oyunculu 1.21.11, görünür Lucy, Deploy DeepSeek 1214, kayıt 90,88 sn. Önceki koşu 40,36 sn kontrol, 46,52 sn sohbet ve 7 görsel istek 21,49 sn. Bu kez bir odun daha topla ve ilk yuvadaki artışı doğrula. Gemini Pro büyütülmüş video kesitlerinde 19. saniyede boş, 55'te bir, 70'te iki odun okudu. Genel karelerde ilk sayı net değildi. Başlangıç önceki 1→2 koşusundan farklı. Otomatik doğrulama ve bağımsız bitiş yok. Eray donma nedeniyle durdurdu. İkinci görev yapılmadı. Çıkışta sekiz girdi serbestti. Esc tepki süresi bilinmiyor.

- Sohbet 87,91 sn, toplam live_control 71,73 sn (üç araç kaydı, tek motor başlangıcı), motor oturumu yaklaşık 62,36 sn. Kullanıcı komutundan run girişine yaklaşık 12,2 sn. İçeride odak 312 ms, kurulum 16 ms, yakalama 141 ms, yerel algılayıcıyı bekleme 1500 ms. Motor başlangıcından ilk girdiye 5062 ms. Çıkıştan sonra dış döngüde yinelenen araç uyarısı var, yeni motor başlamadı.
- 22 istek 45,62 sn. İlk metin medyan/p95 1,679/2,434 sn, tam karar 1,875/3,379 sn, kare yaşı 15/16 ms, hazırlama 3,30/4,09 ms. Yedi atılan cevap 14,09 sn. İki erken istek de atıldı. 8–11 art arda atıldı. Son çağrı duruşa denk geldi. Hangi kontrolün hangi yanıtı reddettiği kayıtta yok. Medyan iyileşti ama daha çok istek ve tekrar yüzünden toplam bekleme büyüdü.
- Motor komut aralıkları toplam 15,87 sn (0,49 sn idle dahil). İsteklerle örtüşen 2,52 sn. Aktif komut dışı model beklemesi yaklaşık 43,10 sn, tamamı önlenebilir sayılamaz. 646 yeni aktif karede tampon girişinden motor döngüsü sonuna p95 31 ms. Bu ölçüm gerçek hedef düzeltme gecikmesini kanıtlamaz. İlk yaklaşma beş ayrı yürüyüş kararı aldı. Son basılı tutma 1,11 sn sonra bitti. Sonra yeni girdi yok. Tek başına ağ donması kanıtı yok.
- Yaklaşık maliyet motor adımları 0,002945 USD, dış tur metrics 0,006109 USD. Ayrı kalemler olarak yaklaşık 0,009054 USD, fatura mutabakatı yok. Arka plan, geliştirme ve sentetik testler hariç.
- Sonraki iş aynı videoyu çevrimdışı tekrar oynatıp ret nedenlerini ayrı kaydetmek. Hedef hareketi ile arka plan/eldeki nesne değişimini ayır. Erken kararın işe yarama oranı sıfır olduğu için yeni katman eklemeden önce seri yol ile karşılaştır. Hedefin kaybolması, ilerleme kanıtı ve görev bittiğinde durma öncelikli. Boşlukları kapatmak için kör yürüyüşü uzatma. Farklı 2B ve 3B ortamlarda dene. Minecraft yalnız sınav. Yeni canlı test için yeniden hazır al.
