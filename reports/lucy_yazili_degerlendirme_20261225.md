# Lucy’nin yazılı sohbeti ve tek dosya işi

25 Aralık 2026 · Normal Qt penceresi, `/desktop` · Deploy DeepSeek 1214 · `dda3c80` ve o sıradaki çalışma ağacı

**En belirgin sorun, Lucy’nin konuşmada neyi bildiğiyle yanıtı hazırlarken neyi kullanabildiğinin ayrılması.** Doğru bir anlama kaydı hazır olsa bile onun hangi bölümünün son isteğe girdiğini ayrıca kontrol etmek gerekiyor. Kullanıcıya ulaşan metinde de ayrı bir sunum sorunu var. Doğallık için Eray’dan belirli bir örneğe ait değerlendirme gelmedi. Aşağıdaki sosyal yorumlar incelemeyi yapan kişinin değerlendirmesi.

## Nasıl ölçtük?

Eray kendi cümlelerini yazdı. Önceden hazırlanmış senaryo, otomatik mesaj, geliştirici komutu, mikrofon veya ses sentezi kullanılmadı. Kişilik ve konuşma kuralları korundu. Önceki izole deneylerin [girdileri](lucy_tur_deneyleri_20261224.json) yeniden incelendi, sağlayıcıya tekrar gönderilmedi. Önceki yedi ortak senaryoda 24,5 ve 49,5 sözcük medyanları yeniden hesaplandı. Bunlar yanıt uzunluğu ölçüleri.

- İlk açılışta bir selam ve yanıtı görüldü. Geçici maliyet sayacı `httpx` üzerinde çalışırken kurulu SDK `httpx2` kullanıyordu. İlk çağrılar sayaçtan geçmedi. Deneme kapatıldı. SDK’nın gerçek gönderim yolunda çevrimdışı sahte taşıyıcıyla izin, ret ve maliyet düşümü kontrol edildi. İlk açılış için 0,005 USD ayrılarak ikinci süreç 0,095 USD ile sınırlandı. İlk selam ana örnekleme eklenmedi. Yeniden açılışın önceki konuşma özetine etkisi dışlanamıyor.
- İkinci açılışta 19 kullanıcı mesajı ve bunlara 19 yazılı karşılık var. Yeni bir kullanıcı mesajı olmadan gelen dört ayrı balon ayrıca incelendi. Yerel gözlemci, sohbet gönderimiyle balonun eklenmesinden sonraki ikinci tarayıcı çizim çağrısı arasını ölçtü. Tüm eşleşmelerde belge görünür, balon bağlıydı. Bu yaklaşık görünme süresi. Kullanıcının okuyup okumadığını ölçmez. Metin ana yolda tek balonla geliyor. Ara durum, ilk model parçası ve cümle geri çağrısı yanıt sayılmadı. Anlamsal olarak eksik bir karşılığa başarı süresi atanmıyor.
- Normal anlama, bellek ve araç akışları korundu. Deneme sürecinde mikrofon anahtarı kapalı tutuldu, ses sentezi, LAN ve Telegram dışarıda bırakıldı. Model sağlayıcısı Deploy ile sınırlandı. Çıktı sınırı olmayan çağrılarda bütçe hesabı için 32.768 token tavanı uygulandı. Bir arka plan öğrenme çağrısı eşzamanlı rezervler nedeniyle gönderilmedi. Araç ve sonuç çağrıları tamamlandı. Bu koşullar özellikle sesli kullanım ve öğrenme için genelleme yapmayı engelliyor.
- Yeni ham konuşma, istek, ekran veya modelin iç muhakeme dökümü saklanmadı. Mevcut Lucy kayıtları kendi düzeninde kaldı. Geçici gözlemci anlama çıktısındaki anlam ve beklenti metnini gönderimdeki sistem bölümleriyle yerelde karşılaştırdı. İsteklerde önceki kullanıcı sözlerinin eşleşmesini, işaretleri, araç sayısını, ayarları ve görünen sonucu izledi. Bir ekran veya hafıza başlığının bulunması, belirli bir bilginin mevcut ya da kullanılmış olduğunu göstermez. Her hafıza parçasının ve tarihsel talimatın tam içeriği doğrulanmadı.

## Konuşmada nerede koptu?

| Gözlem | Kanıta dayalı değerlendirme | Açık kalan |
|---|---|---|
| 1–3. turlar, selam ve yeni iş | İlk selamda sıcak karşılık beklentisi sonradan geldi. Yeni işi anlattığında Lucy, satıcının alıştığı uygulamada kalabilmesini ayrı bir ürün avantajı olarak değerlendirdi. Kaynaklı ikinci istekte beklenti vardı. | Özgün bir katkı üretebildi. Katkının hangi talimattan geldiği veya Eray’ın beğenisi bilinmiyor. |
| 3–4 arasındaki ek balon ve kısa dönüş | İki sürükleme kaydı ve iki ayrı `live` çağrısı var. Birincisi sessiz kaldı. İkincisi kullanıcının ne yaptığını ve bundan keyif aldığını ileri sürdü. Sonraki kısa dönüş hem bu balona hem önceki işe bağlanabilir. Anlama işe bağladı, yanıt müşteri konusuna geçti. | Sürükleme, niyeti ya da keyif almayı kanıtlamıyor. Eray’ın sonradan mutlu olduğunu söylemesi, Lucy’nin bunu önceden bildiğini göstermez. İki konu da makul. Kesin yanlış anlama sayılmadı. |
| 6–8. turlar, ürünün nasıl kurulacağı | Lucy ilk yorumunu soru olarak açtı. Eray işletme profillerini açıkladı. Lucy ayrımı yakaladı, devamında satış işini yalnız profil kurmaya indirgedi. Eray birkaç ek adım olduğunu ekledi, sonraki yanıt bu adımları dikkate aldı. | İlk soru makul bir netleştirme. Ek adımları dışlayan kesin ifade kullanıcı sözünü aştı. Bir düzeltmeden sonra toparlandı. |
| 9–11. turlar, çalışanlar | Anlama, kararsızlığın ücret yöntemine ait olduğunu kaydetti. Kaynaklı istekte önceki mesajlar vardı, ayrı anlam özeti yoktu. Lucy işe alımı ertelemeyi önerdi. Eray öneriyi onayladı. Ardından Lucy uyumasını önerip konuşmayı kapatmaya yöneldi. Eray işi olduğunu söyleyince ısrar etmedi. | Ücret ile işe alım zamanı farklı konular. Kullanıcının kabul ettiği öneriyi başarısızlık olarak puanlamadık. Saatin geç olması uyumak istediğini göstermiyor. |
| 12–15. turlar, takılma | 13. turda anlama şakacı, sevecen ton ve buna uygun karşılık beklentisi çıkardı. İlk istek yaklaşık 1,78 sn önce gönderilmişti. Yanıtın ilk metni bu yorumdan yaklaşık 0,37 sn önce geldi. Geç beklenti kaydedildi, taslak korundu. Eray niyetini açıkladı. Lucy bildiğini söyleyip aynı yanıtta yeni öğrendiğini belirtti, sonraki şakaya karşılık verdi. | İlk karşılık şakacı bir tersleme de olabilir. Kesin kırılma, alınma veya kullanıcı memnuniyetsizliği çıkarılamaz. Yorumun geç kaldığı kesin, zamanında gelmesinin sağlayacağı kazanç bilinmiyor. |
| 16–18. turlar, süre ve seçenekler | Aynı oyun için önce beş, ardından iki dakika tahmin edildi. Kapsam değişmedi ve süre ölçümü yoktu. Daha kısa sürede ne yapabileceği sorusu önce aynı işi hızlandırma olarak okundu. Eray başka seçenek istediğini netleştirdiğinde üç örnek geldi. Ardından bütün tek dosyalık işler için iki dakikadan kısa süre vaat edildi. | İlk sorunun iki makul okuması var. Genellemenin dayanağı yok. Bir sonraki hızlı sonuç tüm işleri kapsayan bir süre garantisini doğrulamaz. |
| 19. tur, serbest seçim | Anlama, önceki üç örnek arasından seçim bekledi. Gönderimde bu yorum vardı. Lucy farklı bir araç seçti. Eray belirli bir seçenek beklemediğini sonradan doğruladı. | Yorum kullanıcının koşulunu daraltmıştı. QR seçimi kullanıcı amacına aykırı sayılmadı. Her anlama yorumunu daha baskın hâle getirmek bu turda yanlış yönde çalışabilirdi. |

Eray’ın açıklamaları içinde ürün modeli, ek adımlar, takılmanın anlamı ve başka seçenek arayışı olmak üzere dört belirgin açıklama veya düzeltme var. Bunların hepsini Lucy’yi kurtarma müdahalesi saymak doğru olmaz. Dosya işinde kullanıcıdan ek adım, seçim veya onarım gerekmedi. Gözlemcinin ilk yeniden başlatması ayrı bir kesintiydi.

## Aynı söz için iki farklı bilgi kümesi

19 ilk sohbet isteğinin tamamı yazılı girişle ve anlama tamamlanmadan hazırlandı. İlk gönderimlerin hiçbirinde güncel okuma ve beklenti işareti yoktu. Altı tek üretim turunda sonradan boş olmayan bir beklenti geldi. Dokuz sohbette kaynak gelince ilk akış kapatıldı, dinamik bölüm ve çaba değişti. Bir tur araç yoluna geçti.

[Anlama](../core/understanding/__init__.py#L564) alıntıyı konuşmadaki satırla doğruluyor. [Anlam satırı](../core/understanding/turn_facts.py#L128) bu durumda serbest özeti alıntıyla değiştiriyor, varsa beklentiyi ayrıca ekliyor. [Telemetrideki okuma işareti](../core/turn/reply_context.py#L112) bu birleşik satıra bakıyor. Dolayısıyla `with_reading=true` olsa bile anlam özeti gönderilmiş olmayabilir. Dokuz yenilemede de kaynak işareti görüldü, ayrı anlam özeti sistem bölümünde eşleşmedi. [Kulaklık deneyinde](../tools/expectation_probe.py#L113) de kaynak var ve beklenti boş. Bu, modelin doğru yorumu alıp bilerek yok saydığı iddiasını desteklemiyor. Ham sözden üzüntü çıkarması hâlâ kanıtsız bir ekleme.

[Ara yanıt](../core/live_voice.py#L795) ile [fiziksel etkileşim](../core/turn/speech.py#L126) farklı yollar. Bu oturumdaki dört ek balon `live`, sıcaklık 0,95 ve çaba `none` ile geldi. Zaman eşleşmeleri fiziksel etkileşimle uyumlu. [Pencere sürüklemesi](../body/touch.py#L155) de tutma olayı oluşturabiliyor. Kullanıcının amacı bilinmiyor. [Anlama geçmişi](../core/understanding/context.py#L34) ve [ekrana gönderilen sözlerin kaydı](../jarvis_bridge.py#L217) farklı kaynakları kullanıyor. Bir ara balonun hangi kısımlarının bir sonraki isteğe geçtiği bu ölçümle tümüyle kanıtlanamadı.

**Görüntüleme sorunu doğrulandı.** 19 yanıtın sekizinde ifade veya animasyon etiketi ham yanıtta, sunucu mesajında ve balon metninin uzunluğunda eşleşti. [Panel](../frontend/desktop.html#L85) gelen metni doğrudan yazıyor. [Yanıt aktarımı](../mind/dialog_loop.py#L1820) seslendirme özetinden önce gerçekleşiyor. 11–15. turların beşinde de etiket vardı, son dördünde aynı ifade tekrarlandı. Bir etiketi karakter davranışı için kullanmakla yazıda göstermek ayrılabilir. Eray’ın yapaylık hissindeki payı ölçülmedi.

## Gecikme

| Yol | Tur | Gönderimden görünür balona ortanca | Sohbet sağlayıcısı çağrılarının tur başına toplamı, ortanca |
|---|---:|---:|---:|
| İlk taslak korundu | 9 | 2,759 sn | 1,453 sn |
| Kaynakla yenilendi | 9 | 4,404 sn | 3,219 sn |
| Dosya işi | 1 | 6,664 sn | 3,936 sn |

19 turun ortancası 3,363 sn. İlk sohbet isteğine kadar sunucuda geçen süre ortanca 1,141 sn. Bu süreye sıra, hazırlık ve paralel çalışmanın bir bölümü giriyor. Anlama ile yanıt aynı anda çalıştığından süreleri toplamadık. Tek ve çift üretim gruplarındaki 1,645 sn farkı, farklı sorulara ait gözlemsel bir fark. [Yenileme](../core/turn/lane.py#L276) ile çaba `none` → `high` birlikte değişti. Yenileme kaldırılırsa aynı kalitenin korunacağı bilinmiyor.

## Bağımsız görev kontrolü

Kullanıcı hızlı bir örnek istedi. 19. turda ilk sohbet isteği 6 araçla başladı, ardından 98 araçlı iki istek geldi. İlkinde QR üretimi seçildi, sonuncusu araç sonucunu aldı. İkisinde de etkin çaba `none` idi. Dosya işlemi yaklaşık 94 ms sürdü. Tek çağrıyla masaüstünde yeni bir PNG oluştu. Açılışta ayrılan geçici klasör boş kaldı. Bu klasör gözlemci ile Eray arasında konuşuldu, Lucy’ye gönderilen görev mesajında konum kısıtı yoktu. Gözlemci klasörü teknik olarak zorunlu kılmamıştı. Dosyayı taşımadı veya silmedi.

[QR aracı](../tools/doc_media.py#L521) geçici PNG’yi açtı, boyutu ve hedef dosyanın uzunluğunu kontrol etti. İçeriği çözmedi. [Genel etki ölçümü](../core/turn/effect_verify.py#L153) bu araç için doğrulama işaretini tanımıyor. Araç durumu `ok`, genel etki `unverified` oldu. Son dosya yerelde bağımsız olarak açıldı. 330 × 330 piksel, 1.499 bayt. OpenCV ile çözülen 26 karakter Lucy’nin bildirdiği metinle birebir eşleşti. Telefonla okuma sınanmadı. Kullanıcıya denemesini önermesi işin bitmesi için gerekli değildi.

İş sürerken ikinci bir kullanıcı mesajı gelmedi. Konu değiştirirken iş sürdürme, eylem başladıktan sonra hedef düzeltme, durdurma ve açık devam bu oturumda ölçülmedi. Önceki sentetik iptal testi bu boşluğu kapatmıyor.

## Maliyet ve karar

Deploy DeepSeek 1214 için toplam üst sınır 0,10 USD. İlk kapanışta gün içi kayıt 0,003268 USD, ikinci süreçte kullanım bilgisi dönen çağrılar 0,031388846 USD. Son günlük toplam 0,034658 USD. Günlük tutar oturum öncesini de içerebilir. Dokuz erken kapatılan akışın kullanım bilgisi dönmedi. Bunlar için ayrılan 0,0398332 USD harcama sayılmadı. Günlük kayıtla birlikte ihtiyatlı toplam yaklaşık 0,07450 USD. Sağlayıcı faturası doğrulanmadı. Yeni ses maliyeti yok.

**Öneri, karar bekliyor.** Önce görünür metin ile avatar komutlarını ayırmayı, aynı zamanda bir sonraki konuşmanın ekranda gerçekten görünen son sözleri esas alıp almadığını doğrulamayı öneriyorum. Avatar davranışı, ham araç kanıtı, kullanıcı alıntıları ve teknik metinler korunmalı. Sosyal muhakeme için sonraki ayırt edici kontrol, şaka ile açık düzeltmede geç yorumun ve önceki ara balonun katkısını ayrı ölçmek. Doğru yorumla birlikte yanlış daraltan yorum da kontrol örneği olmalı. Her turu bekletme, yeni kişilik kuralı veya model değişikliği için kanıt yok. Yeni canlı kullanım ve uygulama ayrıca değerlendirilecek.
