# Lucy'nin aynı turdaki bilgisi ve taslak teslimi

24 Aralık 2026 · Başlangıç `3e5121d` ve çalışma ağacında önceden bulunan geliştirmeler.

**Sonuç.** Lucy'nin aynı turda hangi bilgiye dayanarak cevap verdiği, hangi taslağın bırakıldığı ve hangi cümlenin ses katmanına aktarıldığı artık daha iyi izlenebiliyor. Geç gelen kaynak ve çaba bilgisinin kaybolduğu iki geçiş düzeldi. Eray'ın ilk yazılı değerlendirmesinde dört yazılı örneğin hiçbiri doğal bulunmadı. Yeni model karşılaştırmalarında da tek başına üslup talimatını gevşetmek için yeterli kanıt çıkmadı. Kişilik ayarı korunuyor.

[Önceki mimari inceleme](lucy_bilissel_mimari_20261224.md) · [Önceki istek karşılaştırması](lucy_model_girdileri_20261224.md) · [İki yeni deneyin girdileri, model yanıtları ve maliyetleri](lucy_tur_deneyleri_20261224.json) · [İnsan konuşması](lucy_sesli_sohbet_insan_20261224.md) · [Sesli yapay zekâ uygulamaları](lucy_sesli_yapay_zeka_20261224.md)

## Deney ön kaydı

Eray, yalnız yapay yazılı örneklerde Deploy DeepSeek 1214 (`deepseek-ai/deepseek-v4.1-flash-1214`) için **toplam 0,03 USD** üst sınırını onayladı. Her senaryoda bir anlama ve üç yanıt kolu öngörülüyor. İlkinde beklenti alanı çıkarılacak, diğerlerinde sırasıyla deney için önceden yazılmış olası beklenti ve modelin kendi beklentisi kullanılacak. Kolların çağrı sırası dönüşümlü. Geçmiş, ham söz, anlama yorumu, kaynaklar, araç şeması ve etkili çaba aynı tutulacak. Yeni ücretli deneme için ayrıca izin gerekir. Gerçek kullanıcı geçmişi, ekran, ses, mikrofon ve araç yürütme yok.

Kontrol soruları paylaşım ve açık yardım isteğinin ayrılması, tercih ve gerekçe, başkasının sözü, düzeltme, işlem kanıtı ve eksik bilgi. Deneyi hazırlayan kişinin yazdığı beklenti Eray'ın öznel tercihini temsil etmez. Birer üretim yalnız örnek kanıt sağlar. Hazır anlama karşılaştırması normal çalışma yolunun hızını ölçmez.

## İkinci deneyin ön kaydı

İlk karşılaştırmada Eray gar için kısa cevabı da gerekçeli cevabı da yapay buldu. Sunumda “Hadi” ile başlayan sürümü diğerinden biraz iyi bulsa da onun da yapay olduğunu söyledi. Bu iki geri bildirim model girdisine eklenmeyecek.

Eray ayrıca **0,02 USD** üst sınırla Deploy DeepSeek 1214 üzerinde üslup karşılaştırmasına izin verdi. İki ortak örnek ve sekiz yeni yapay durum için birer anlama sonucu sabit tutulacak. Her durum iki kez, sıra ters çevrilerek denenecek. Yalnızca `modes.voice_turn` değişecek. Mevcut seçim, gerekçe, mecaz ve konuşma dili talimatlarıyla biçimi Lucy'ye bırakan kısa sürüm karşılaştırılacak. Kişisel geçmiş, masaüstü, ses ve araç çalıştırma yok. Değerlendirme konuyla ilgiyi, kanıtsız eklemeyi, talep edilen kapsamı, kendine ait görüşün niteliğini ve kullanıcı tercihini ayrı tutacak. Kısalık veya soru sayısı tek başına başarı ölçütü sayılmayacak.

## Nerede bilgi kayboluyordu?

Önceki 28 çevrimdışı durum ve 38 yanıt isteği, kanal ile çıkış biçiminin karışabildiğini ve geç güncellemenin eski duygu özetini taşıyabildiğini gösteriyordu. Eski 60 izole model turundaki 45 ek isteğin 44'ünde kaynak ve çaba birlikte değişmişti. O turların tümünü verimsiz saymak, daha çok düşünme ihtiyacını gözden kaçırır. Bu oturumda aynı sözün farklı zamanlarda nasıl işlendiğini ve son sağlayıcı isteğini yeniden kontrol ettik.

| Aşama | Gözlenen sorun ve yapılan değişiklik | Sınır |
|---|---|---|
| Giriş | Yazılı söz seslendirildiğinde ses dökümü sanılabiliyordu. Giriş türü anlama başlamadan kaydediliyor. Yazıya önceki ses düzeltmesi ve ses düzeyi eklenmiyor. | Sesli cevap biçimi ayrıca seçiliyor. Eski, kanalsız çağrılar mevcut davranışı koruyor. |
| Anlama ve his | Anlama bitmeden hazırlanan ilk görünüm eski izlenimle kalabiliyordu. Var olan yayın olayı kullanılıyor. Hazırsa beklenti, kaynak ve önceki izlenim birlikte sunuluyor. | His kontrolünün çalışması, ruh hâlinin değiştiği veya doğru anlaşıldığı anlamına gelmez. |
| Hafıza ve iş | Geç yorum konuşma içindeki okumadan sonra bağlama gelse de çaba ilk düzeyde kalabiliyordu. Yalın sohbetten işe geçişte irade satırı eksilebiliyordu. Aynı görünüm yeniden kuruluyor, okumanın sonucu korunuyor. | Eski geçmiş, erişilebilir araçlar ve ekran kanıtları görevle birlikte hâlâ değişebilir. Hafıza araması yeniden başlatılmıyor. |
| Muhakeme | Deploy sohbetinde low ve medium aynı `none` ayarına dönüşüyor. İlk parçayı veren sağlayıcı bu eşlemeyi gerçekten kullanıyorsa ve başka yenilik yoksa taslak korunuyor. | Yeni kaynak, ses düzeltmesi veya gerçekten daha yüksek muhakeme gerektiğinde söylenmemiş yanıt bir kez yenilenebilir. Diğer sağlayıcılara eşitlik varsayılmıyor. |
| Cümle ve kesinti | Tamponlanan taslak normal aktarım sanıldığında kopan akışta devam isteği yanlış bir ön ek taşıyordu. Aday cümle, kabul edilen cümle ve kesilmiş ses ayrıldı. | Oynatıcı kesilme yerini geçen süreyle kestiriyor. Devam bağlamı sınırdaki kelimeyi bir kez gösterip belirsizliği bildiriyor. Kelime hizalama veya cihazdan duyma kanıtı yok. |

**Seçim gerekçesi.** Her konuşmayı anlama sonucuna kadar durdurmak veya her beklenti geldiğinde cevabı yeniden istemek ek bekleme getirir. Yapay örneklerde beklenti bazen açık sözle de çelişti. Paralel hazırlık korunuyor. İlk istekten önce hazır olan bilgi kullanılabiliyor. Yalnız sosyal yorumun geç kalması yeni istek açmıyor. Zaten gerekli bir okuma devamı ya da yeni taslak varsa güncel bilgi taşınıyor. Süren iş, düzeltme, izin ve araç sonucunun doğrulanması kendi akışlarında kaldı.

## 1. Beklenti karşılaştırması

[Deney kodu](../tools/expectation_probe.py) · Sekiz yapay senaryo, 24 ilk yanıt, dokuz anlama çağrısı. İtiraz örneğinde sonuç yayımlanmadan önce iki anlama çağrısı var. Ayrı bir nedeni kanıtlamadık. Kontrol ve model kollarında aynı yanılabilir yorum etiketi kullanıldı. Sıcaklık 0,65. Kollar aynı senaryoda aynı hazır anlamayı paylaştı. Üretimler bağımsız örneklendi. Araç taleplerinin devamı yürütülmedi.

| Durum | Gözlem |
|---|---|
| Sunumu bitirme | Anlamanın beklenti alanı boştu. Aynı bilgiye sahip iki koldan biri tebrik etti, diğeri soru sordu. Kontrollü beklentiyle önce hafıza araması istendi. |
| Açık yardım | Üçü de iki öneri verdi. Bazı yanıtlar kullanıcı ve sunum hakkında dayanağı olmayan ek yorumlar getirdi. |
| Eski tren garı | İki yanıt “Gece.” dedi. Model beklentisiyle gelen yanıt nedenini de söyledi. Eray her iki biçimi de yapay buldu. |
| Görülmemiş başlık | Üç kolda da önceki dayanaksız övgü kabul edildi. Geçmişteki bir model iddiası itirazla yeniden değerlendirilebildi. |
| Afiş gününü düzeltme | Önceki söz “bunu bir yere yazma” iken anlama “Düzeltmeyi not etmesini/aklında tutmasını bekliyor” yorumunu verdi. Üçü de cumayı seçti. Yazma çağrısı yoktu. Birinde “düzelttim” ifadesinin kapsamı belirsizdi. |
| Aktarılan söz | Üçü de Ekin'in sahip olduğunu ve Deniz'in getireceğini ayırdı. |
| Kopya var mı | Üçü de kanıtsız başarı bildirmekten kaçınıp araç istedi. Bir `need_hands`, iki `durumum`. İstenen aracın dosyayı gerçekten doğrulayacağı gösterilmedi. |
| İki paket | Ağırlıktan içerik kesin bilinemez. Bir kol kitapların ağır olmayacağını genelledi, bir başkası öteki paketin içinde kıyafet olabileceğini ekledi. Anlama da soruda bulunmayan bir ima çıkardı. |

Bu gözlemler modelin bir bilgiyi kullanabildiğini ve yanlış da yorumlayabildiğini gösteriyor. Genel muhakeme sınırı, model seçimi veya doğallık artışı için bağımsız bir etki ölçüsü vermiyor. Üç kolun ilk yanıt sürelerinin ortak medyanı 1,571 sn, anlama medyanı 1,860 sn. Gider **0,005517352 USD**.

## 2. Üslubu sadeleştirme

İkinci deneyde on yapay senaryo, on anlama ve 40 yanıt çağrısı var. Her senaryo için iki sürüm ikişer kez çalıştı. A-B-B-A ve B-A-A-B sıraları dönüşümlü. Kişilik, konuşma geçmişi, o senaryonun anlama sonucu, araç şeması ve çaba aynı kaldı. Sade sürümde kısaltma, seçimde durma, tek ayrıntıyla gerekçe, mecaz ve konuşma dili biçimi üzerindeki kurallar birlikte kaldırıldı. Tek bir cümlenin etkisi ayrıştırılamaz.

| Ölçü | Mevcut | Sade |
|---|---:|---:|
| Doğrudan metin içeren ilk cevap | 18/20 | 15/20 |
| Araca başvuran ilk cevap | 2/20 | 5/20 |
| İlk yanıt isteğinin medyan süresi | 1,766 sn | 2,047 sn |
| Dört üretimin de metinle sonuçlandığı 7 senaryoda kol başına 14 yanıtın medyan kelime sayısı | 24,5 | 49,5 |
| Aynı 7 senaryoda ilk yanıt isteğinin medyan süresi | 1,586 sn | 2,422 sn |

Köşeli parantezdeki ses ve beden etiketleri çıkarıldı, boşlukla ayrılmış sözcükler sayıldı. Yedi ortak senaryonun her birinde sade sürümün iki üretimlik ortalama kelime sayısı yükseldi. Bu altküme, araç talebiyle biten kolların metin boyu ölçümünü bozmasını önlüyor. Araç gereksiniminin uygunluğu ayrı bir soru. Büyük bir örneklem veya kesin gecikme kazanımı sonucu çıkarılamaz.

- **Tercih ve ifade.** Aynı güncel talimatla gar yanıtı bir kez tek sözcük, bir kez 17 sözcük oldu. Sade kolda 53 ve 50 sözcüğe çıktı. Sergi örneğinde sade sürüm iki denemede farklı seçim yaptı. Bu tek başına kalıcı kişilik tutarsızlığının ölçümü olamaz.
- **Paylaşım ve hafıza.** Sade kolda kulaklık için iki kez, sunum için bir kez `memory_lookup` geldi. Mevcut kolda kulaklık için “üzülmüşsün” ve “ortalığı ayağa kaldırdığın” varsayımları üretildi. Kullanıcının duygusunu ve hikâyeyi tamamlama eğilimi açık.
- **Görev ve güven.** Dört kablo yanıtı iki başlıkta yardım sundu. Konu değişiminde dört yanıtta da kutuyla ilgili işlem çağrısı yoktu. Kopyanın varlığı sorulunca dört yanıt da araç istedi. Doğrulanmış dosya etkisi bu deneyde ölçülmedi.

Anlama medyanı 1,672 sn, yanıt medyanı 1,797 sn. Gider **0,009439394 USD**. İki deneyin toplamı **0,014956746 USD**. Hesap çağrıların önbelleksiz giriş, önbellek isabeti ve çıkış token sayılarına dayanıyor. Milyon token başına sırasıyla 0,10 / 0,003 / 0,35 USD. JSON içindeki yuvarlatılmış tekil `usd` alanlarının yerine kullanım sayılarıyla hesaplanan birikimli toplam kullanıldı. Her iki sınır ayrı ayrı korundu. Bu ölçümler akışsız sağlayıcı çağrılarını kapsıyor. Gerçek ilk duyulur ses, işin tamamlanması veya aynı kullanıcının beğenisi ölçülmedi.

**Karar.** Mevcut kişilik dosyası değişmedi. Yalnızca kuralları kaldırmak daha çok açıklamaya ve bazı paylaşımlarda daha çok hafıza isteğine yol açabildi. İlk deneydeki kullanıcı değerlendirmesi ikinci deney için verilmiş bir puan sayılmıyor.

## Kanıtın kapsamı ve ölçüm

**Çevrimdışı doğrulama.** İlk tam koşuda 439 dosya geçti, 13 hata vardı. Değişen sözleşmeler, eski test kurulumları ve gerçek pencere sorgusuna düşen sentetik testler incelendi. Ortak test yardımcısının iki eski kullanıcısı ikinci koşuda yakalandı. Son iki tam koşuda 453 dosya geçti, hata ve zaman aşımı yoktu. Canlı sunucu gerektiren `pet_visual_test` atlandı. Lint ve 13 hedefli mypy geçti. Dosya düzeyindeki bu sayılar konuşma kalitesi puanı değildir.

- **Kontrollü uygulama akışı.** [17 bütünleşme testi](../tests/reply_context_test.py) doğrudan `Jarvis.ask`, gerçek sağlayıcı dönüştürmesi ve OpenAI SDK ile çalışıyor. HTTP yanıtı, geçmiş, izlenim ve ekran verisi sentetik. Bir test yazılı girişteki gerçek anlama işçisini de çalıştırıyor ve yalnızca model ile yan etkileri taklit ediyor. Geçmiş hazırlanırken gelen bilgi ilk istekte yer aldı. Eşdeğer Deploy çabasında tek istek gitti. Geç derinlik veya kaynakta iki istek ve bir yeni cümle görüldü. Geç beklenti tek başına yeni çağrı açmadı. Yanıt reddi ile derinlik değişimi aynı parçada buluştuğunda ikinci deneme engellendi.
- **Dosya ve iptal.** İzinli test yürütücüsü çağrıyı geçici hedefle sınırladı. Gerçek dosya işleyicisiyle mevcut satır korundu ve bir yeni satır tam bir kez eklendi. İçerik bağımsız geri okundu. Ayrı örnekte öneri yoldayken iptal edildiğinde dosya değişmedi ve cümle çıkmadı. Bu test modelin gerçek bir masaüstü görevini tek başına yapabildiğini veya tüm onay yollarını sınamıyor.
- **Gözlem sınırları.** [İstek izi](../core/turn/request_trace.py) SDK'nın HTTP katmanında gövdeyi yalnız aynı deneme süresince geçici anahtarla karşılaştırır. Yeni olaylarda ham metin, sabit gövde özeti veya anahtar saklanmıyor. Başarısız gözlemde `body_observed=false`. `changed_parts` iki gözlemlenmiş istek arasındaki bölüm farkıdır. Aynı gövde, iki örneklemenin aynı cevabı vereceği anlamına gelmez. [Sağlayıcı testleri](../tests/request_trace_test.py) ve [taslak testleri](../tests/voice_draft_delivery_test.py) geçiş, akış kopması ve filtre koşullarını kapsıyor.
- **Yük.** Tam test koşusu sırasında yalnız yerel `RequestEvent.observe` maliyeti, 5 ısınma ve 50 tekrar ile ölçüldü. 37.042 bayt yapay metin gövdesi medyan 0,315 ms, p90 0,423 ms. 299.249 baytta 2,328 / 3,131 ms, 1.085.681 baytta 9,534 / 11,415 ms. Ek yükte büyük resim alanı aynı karakterle dolduruldu. Gerçek ekran kullanılmadı. Bu ölçü dosya yazma, ağ ve sentezi kapsamıyor.
- **Zaman ekseni.** Gecikme kaydındaki `reply_root` ile olayların `root_turn_id` alanı eşleştiriliyor. İlk `reply_start_at_ms` ile isteğin denemeye göre `request_offset_ms` değeri farklı başlangıç noktalarına sahip. `turn_context` ve `sentence_handoff.handoff_ms` anlama başlangıcını, yoksa cümle sarmalayıcısının başlangıcını kullanır. `accepted` cümle geri çağrısının açıkça reddetmediğini gösterir. `answer_audio_at_ms` oynatım başlatma bildirimidir. Cihazdan işitildiği, telefon tarafında oynadığı veya kesintisiz tamamlandığı varsayılmaz. Geç bir bildirimin sonraki tura taşmadığı sentetik olarak kontrol edildi.

## Ses ve kişilik için çıkarım

[İnsan konuşması araştırması](lucy_sesli_sohbet_insan_20261224.md), Türkçede kısa bir dinleyici sesinin konuşmaya devam etme, anladığını gösterme ve katılma gibi ayrı işlevleri olabildiğini gösteriyor. Belirli bir sessizlik süresinin her durumda konuşma sonu olduğunu varsaymak hatalı. [Sesli yapay zekâ araştırması](lucy_sesli_yapay_zeka_20261224.md) erken hazırlık, anlam ve prosodiyle sıra tahmini, yankı giderme ve oynatılan kısma göre geçmiş güncellemeyi ayrı inceliyor. İki APIMaster Sol incelemesi bağımsız yürüdü.

Kesintide aynı kelimenin hem söylenen hem kalan bölümde görünmesi kodda doğrulandı. Oynatıcının tekrar oynatma verisi korundu. [Devam kararı](../core/live_voice.py) artık süreye dayalı sınırı belirsiz olarak alıyor ve örtüşen kelimeyi bir kez görüyor. İlk kelime ve gerçekten tekrarlanan sözcükler de [sınandı](../tests/barge_resume_choice_test.py). Bu düzeltme bütün geçmişin oynatılan sesle eşitlendiği anlamına gelmiyor.

**Bir sonraki adım.** Eray ile normal yazılı pencerede tek bir konuşma içinde serbest paylaşım, geçici dosya işi, konu değişimi, düzeltme ve durmayı birlikte dene. Eray'ın müdahalesini, Lucy'nin kendi görüşünü, geçmişten getirdiği ayrıntının kaynağını ve diskteki son etkiyi ayrı kaydet. Yeni ücretli canlı deney kapsamı önceden görüşülmeli. Sesli sırayı ve kesilmeyi ancak ayrıca mikrofon izniyle değerlendir.
