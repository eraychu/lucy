# Lucy cevap verirken ne biliyordu?

24 Aralık 2026 · [Ana araştırma](lucy_bilissel_mimari_20261224.md) · [İstek ve zaman envanteri](lucy_model_girdileri_20261224.json)

**Bir konuşma turu boyunca Lucy'nin elindeki bilgiler değişiyor.** Kullanıcı sözü, anlama sonucu, duygu güncellemesi, modele hazırlanan mesajlar ve dışarı verilen cümle farklı anlara ait. Bir bilgi sistemde mevcutken ilk istekte eksik kalabiliyor. İkinci istek de her zaman bütün güncellemeleri almıyor.

## 1. Gerçek konuşmada bildiklerimiz

[Devir kaydı](../AI_HANDOFF.md) ve [ana raporun konuşma incelemesi](lucy_bilissel_mimari_20261224.md) aynı olayları anlatıyor. Bunları ayrı gözlem saymadım.

| Olay | Doğrulanabilen | Kaydın açık bıraktığı |
|---|---|---|
| 20.58 yazılı yorgunluk | Ham söz ilk bağlamda vardı. Bağlam 44,183’te hazırdı. Anlama 45,627’de yorgunluğu 0,7 okudu. Duygu 45,632’de güncellendi. Tek üretim 45,647’de bitti. İstenmeyen öğüt ham yanıtta da vardı. | İlk istekteki bütün hafıza, önceki konuşma ve duygu satırları ile o turun gerçek `beklenti` değeri bilinmiyor. 0,7 duygu şiddeti, öğüt isteme olasılığı olarak okunamaz. |
| 20.51 çay tercihi ve itiraz | Seçim doğru duyuldu. İlk metin 3,546 sn. İtirazda iki taslak, 6,843 sn ve aynı benzetmeyi savunma. | İki isteğin gövdeleri ve elenen taslağın tamamı yok. Aşağıdaki eşit istek örneğini bu olaya atfedemeyiz. Sonraki üslup değişikliği bu olaydan sonra yapıldı. |
| 18.02 gitar | Kişi ve hedef doğru, ek söz ve iki taslak sonrası son metinde aynı bilgi üç kez geçiyor. | Bu üç tekrarın metne nasıl girdiğini taslak sayısı açıklamıyor. |
| 20.34 araştırma | Bir taslak reddi, üç arama, iki boş sonuç, 18,063 sn sayfa okuma ve ilk metne 42,625 sn. Panel metni gösterdi. | Tüm süreyi taslak tekrarına veya model beklemesine yazmak mümkün değil. Hangi bölümlerin örtüştüğü eksik. |

Yorgunluk turunda duygu güncellemesi bağlamdan **1,449 sn sonra**, üretim bitmeden **15 ms önce** geldi. Daha önce hazırlanan gövdeye bu yoldan eklenmedi. Lucy yorgunluğu doğrudan sözden çıkarabiliyordu. Öğüdün ilk gözlendiği yer cevap üretimi. Sonradan seslendirme veya gösterim sırasında eklendiği açıklaması bu turda eleniyor. Modelin niçin öğüt verdiği açık kalıyor.

## 2. Neyi nasıl kontrol ettim?

Çalışma ağacındaki kodu kullandım. Başlangıç HEAD’i `70a3866` idi. Yerel değişiklikler bulunduğu için yalnız bu commit'i açmak aynı sürümü vermez. Kod, istem veya ayar dosyası değiştirmedim. Yeni model çıktısı, ses, ekran görüntüsü veya kullanıcı davranışı üretmedim.

- **28 kontrollü durum, 38 cevap isteği.** [Jarvis.ask](../core/brain.py), bağlam, geçmiş temizliği, şerit geçişi, yenileme ve araç döngüsünü [test nesnesi](../tests/thin_core_test.py) ile çalıştırdım. Ortak söz “Bunu sonra konuşalım, bugün biraz yoruldum.” Geçmişte birer kullanıcı ve Lucy satırı ile seçilebilir eski bir alıntı vardı. Bu cümle gerçek 20.58 mesajının dökümü değildir.
- **İki ayrı anlama isteği.** [understand](../core/understanding/__init__.py) 506–565 ile yazı ve ses gövdelerini hazırladım. Anlama yanıtı ve cevap senaryolarındaki olay sırası kontrollü. Anlama ve cevap hazırlığını ayrı ayrı denetledim.
- **Son kontrol noktası.** [Deploy dönüşümü](../core/llm_gateway.py) 702–746 ve OpenAI istemcisinin JSON serileştirmesini kullandım. Model `deepseek-ai/deepseek-v4.1-flash-1214`. Ağ kapalıydı. Yerel sahte HTTP taşıyıcısında her gövdeyi yeniden açtım ve hazırlanan tüm alanlarla eşitliğini kontrol ettim. 40 gövdenin 24’ü farklıydı. Eşitlikte ham gövde baytlarını da karşılaştırdım. Sağlayıcı seçimi, kimlik doğrulama, gerçek sunucu, önbellek ve sunucunun iç işlemleri kapsam dışında.
- **Kontrollü girdiler.** Gerçek başlatıcı yerine test nesnesi, geçici veri kökü, boş iş listesi, yapay geçmiş, bellek, saat, izlenim, klasör, ekran ve iki farklı duygu işareti kullanıldı. `_patched` kalıcı yazma, duygu yan etkileri, gözlemci ve eleştirmen gibi işlemleri değiştiriyor. Masaüstü aracı ve model seçimi için gerçek fonksiyonları geri kullandım. Cua sürücüsünün erişilebilirliğini iki yönde sabitledim. MCP ek araçları yüklenmedi. Araç dönüşleri ve cümleler sabit. Ölçüm gerçek kullanımdaki sıklığı, kelime kalitesini veya saniye kazancını vermez.
- **Kayıt biçimi.** Envanterde `cases` olay sırasını ve gövde kimliklerini, `bodies` her gövdenin ayarlarını, mesaj sırasını, uzunlukları ve sentetik işaretleri, `schemas` araç adlarını, `history` önceki deneylerin sürelerini gösterir. Kimlikler gövde için istemci baytlarından, alt parçalar için anahtarları sıralı sıkı JSON'dan hesaplandı. `chars` aynı sıkı JSON'un karakter sayısı, `bytes` istemcinin bayt sayısı. Bunlardan token maliyeti çıkarmadım. Ham özel içerik, istek başlıkları ve kişisel günlükler envantere alınmadı.

## 3. İki farklı girdi

### Anlama

[Bağlam toplayıcı](../core/understanding/context.py) 144–165 tarih, saat, bekleyen sorular, açık işler, kipler, son konuşma ve en fazla 160 karakterlik ekran bilgisi ekliyor. Uygunsa geçmiş alıntı ve Lucy’ye söylenmemiş sözler de var. [Tur denetimi](../mind/turn_control.py) 182–240 giriş kaynağını seçiyor. Ses düzeyi, duyma ve kesinti ipuçları koşullu. İstekte bir sistem mesajı ve `baglam / kaynak / soz` içeren bir kullanıcı mesajı var.

Kontrollü yazı ve ses örneklerinde aynı 28.777 karakterlik sistem metni kullanıldı. Yazı gövdesi 29.619, ses gövdesi 29.654 karakterdi. Ses örneğine düzey işareti eklendi. Sıcaklık 0, JSON yanıt, çıktı sınırı 1.400, çaba `none`. Anlam, beklenti, muhatap, görev, dayanak, tutum ve derinlik gibi sonuçlar isteniyor. Modelin geri dönüşü ile uygulamanın bu sonuçları işleyip hazır işaretini vermesi ayrı anlar. Tanışıklık ve ortam kaydı daha sonra da sürebiliyor.

### Cevap

[Bağlam kurulumu](../core/brain_context.py) 489–524, [ana akış](../core/brain.py) 876–916 ve [geçmiş temizliği](../core/turn/request_context.py) 38–72 ile oluşan örnekler aşağıda. Sayılar aynı kontrollü girdiye ait.

| Bileşen | Yalın yazı T | Uygun mikrofon V | Uygun mikrofon, Cua hazır VC |
|---|---:|---:|---:|
| İlk sistem mesajı, karakter | 13.229 | 18.972 | 19.923 |
| Geçmişteki eski alıntı | Var | Yok | Yok |
| Yakın geçmiş ve güncel söz | Var | Var | Var |
| Son sistem mesajı, karakter | 1.152 | 1.466 | 1.466 |
| Araç sayısı | 6 | 91 | 88 |
| Araç tanımları, JSON karakteri | 4.326 | 65.409 | 64.181 |
| Tam gövde, JSON karakteri | 19.323 | 86.448 | 86.172 |
| Tam gövde, bayt | 20.900 | 91.324 | 91.125 |
| Sıcaklık / çaba | 0,65 / none | 0,65 / none | 0,65 / none |
| Açık çıktı sınırı | 3.072 | Gövdede yok | Gövdede yok |

**Gönderim sırası**

1. Kimlik (6.729), sohbet (1.348) veya iş eklentisi (7.091), ses kipi (137), beden talimatları (2.438), sabit bilgiler (2.569). Bu boyutlar ayraçlardan ve Cua uyarlamasından önceki metinler. Sabit bilgiler doğruluk, duygu, hafıza, ekran, kullanıcı kartı ve izlenimi içeriyor. Kullanıcı işaretleri koşullu ekleniyor.
2. T’de önce eski alıntı, ardından yakın kullanıcı mesajı ve önceki Lucy yanıtı. V’de yakın geçmişle başlanıyor. Önceki yanıt `assistant` rolünde. Etiketler temizlenebiliyor, işlem kayıtları eklenebiliyor. Eski uzun satırlar 6.000 karakterden sonra kısaltılabiliyor. Güncel son kullanıcı sözü korunuyor.
3. Güncel kullanıcı sözü **38 cevap isteğinin hepsinde** vardı. Henüz kaydedilmemiş spekülatif söz ayrıca ekleniyor.
4. Dinamik sistem mesajında örneğe göre saat, kanal, ortam, beden, duygu nedeni, açık söz, bellek, oturum ve kısa özet, görev kaydı, sohbet akışı ve üslup bulunuyor. V’de ayrıca çalışma özeti, yetenek, alışkanlık, beceri, sesli iş cevabı, ekran ve düzey işareti var. Buradaki ekran bir metin özeti. T’de pencere başlığı eleniyor, etkinlik kalıyor. Gerçek koşullarda izleme, kesinti, yeni görev veya düzeltme başka bilgiler ekleyebilir.
5. Araç şemaları ayrı alanda ve ilk seçim `auto`. Yalın altılı `need_hands`, `durumum`, `defter`, `hatirla`, `kendim`, `memory_lookup`. [Masaüstü uyarlaması](../core/hands/computer_tool.py) 337–460 ve 789–804, Deploy için yerel Claude görme aracını açmıyor. Cua hazır kolunda `input_sequence`, `mouse`, `screen_click`, `smooth_drag` yerini `ekranda_yap` aracına bırakıyor. Sistem metni de değişiyor. Canlı araç sayısı yüklü entegrasyonlara ve sürücü durumuna bağlı.

V ile T arasındaki 67.125 karakter farkının 61.083’ü, yaklaşık **%91’i**, araç tanımlarından geliyor. Aynı ses girdisinde anlama erkenden hazırsa VE örneği 6 araç ve 19.504 karaktere döndü. Farkın büyük kısmı seçilen çalışma yolundan geliyor. Bu ölçüm araç açıklamalarının üslubu bozduğunu kanıtlamıyor.

## 4. Aynı sözün ilk ve son istekleri

[Sesli taslak seçimi](../core/thin_core.py) 29–63, [şerit kararı ve yenileme](../core/turn/lane.py) 99–157, 230–263, [çaba kararı](../core/turn/effort.py) 68–119, [taslak teslimi](../core/turn/voice_draft.py) 182–280. Erken, bağlamdan önce hazır demek. Ara, bağlam döndükten hemen sonra ve ilk istekten önce. Geç, ilk istek hazırlandıktan sonra ve ilk metin parçasından önce. Bunlar zaman sırasını sınamak için seçildi.

| Durum | Sonuç |
|---|---|
| T, M, E, E2 | Yazıda geç ve ara anlama aynı gövdeyi verdi. Erkenden hazır E'de yorum ve yeni duygu nedeni geldi. Sadece `beklenti` değişen E2’nin gövdesi E ile bayt bayt aynı. |
| P, K | Önceki Lucy cevabını değiştirmek sadece dördüncü mesajı değiştirdi. İşaret eklemek ilk sistem mesajını değiştirdi. Geçmiş üslubun modele ulaşma yolu var. Taklit derecesi ölçülmedi. |
| S, SL | Erken yapılandırılmış dayanakta konuşan ve alıntı geldi, serbest yorum çıkmadı. Eski düz metin biçiminde yorum da geldi. İkisi de `high`. Güncel anlama akışı dayanağı doğrulanmış satırlara çeviriyor. |
| L, A | Geç dayanak veya duyma düzeltmesinde yalnız son sistem mesajı ve çaba değişti. L'de 19.323 → 19.864 karakter, A'da 19.339 → 19.357. İlk duygu nedeni ikisinde de kaldı. |
| D, ED | Yalın seste yalnız geç derinlik kararı ikinci istek açmadı. Erken derinlikte ED ile E arasındaki tek fark `none → high`. |
| V, VE, VB, VC | Aynı mikrofon koşulunda geç anlama iş bağlamı ve eski duygu, erken anlama yalın bağlam ve yeni duygu, ara anlama iş bağlamı ile yeni yorum ve eski duygu verdi. VC sürücü uyarlamasını gösteriyor. |
| VM, VMC | Geç `orta` kararıyla iç çaba `low → medium`. Her iki sürücü durumunda da kendi ilk ve son gövdeleri **bayt bayt aynı**. Etkili çaba iki kez `none`. Yalnız ikinci sahte cevabın cümleleri teslim edildi. |
| VH | Geç `derin` kararında iki gövde arasında yalnız `reasoning_effort` değişti. `none → high`. Yeni sosyal bilgi gelmedi. |
| VS | Geç kaynakta alıntı ve `high` geldi. Eski duygu kaldı. L'deki henüz yazma yapılmadığı bilgisi bu dalda eklenmedi. |
| Q, QC | Yazıdan işe geçişte ilk sistem ve dinamik mesaj yeniden kuruldu. Yeni yorum ve duygu geldi, eski alıntı geçmişte kaldı. 6 → 91 veya 88 araç. Sıcaklık 0,65 → 0,75. İkinci gövdede açık akış ve çıktı sınırı yok. |
| W | Uygun tek araç önerisi kullanıldı. İkinci istekte çağrı, sahte dosya sonucu ve iş yönlendirmesi var. Sıcaklık 0,75 oldu. İlk duygu kaldı, geç yorum eklenmedi. |
| R | Yalın kayıt okuması iki mesaj ekledi. İlki asistanın araç çağrısı, ikincisi araç sonucu. Aynı altı araç kaldı. |
| U, B | Akışsız yazıda yazılı kanal doğru göründü. Bellek baskısı altında 5.000 ek karakter kısaltıldı. 4.000 karakterlik ara hedefe rağmen son dinamik mesaj 4.146 karakter oldu. Üslup gibi ekler bütçelemeden sonra da geliyor. |
| O, OV | Başkasına söylenen söz için üretim başlamıştı. Denetimli muhatap kararı her iki yolda da cümle teslimini durdurdu. Muhatap sınıflandırıcısının gerçek başarısı bu düzenekte sınanmadı. |

### Bu farklar nereden geliyor?

- **Beklenti ve duygu ayrı kayıplar.** [Anlama yorumunu yazan işlev](../core/understanding/turn_facts.py) 92–122 beklentiyi taşımıyor. Anlama bunu doğru çıkarsa bile E/E2'de etkisi yok. Anlam özeti aynı fikri başka sözlerle içerebilir. [Duygu özeti](../core/nervous_system/consciousness.py) 455–483 ise biçimli duygu bloğundan kullanıcının hâli ve son konuşmalarının tonu satırlarını eliyor. İkisi de 38 istekte yoktu. Lucy’nin kendi duygu nedeni kalabildi.
- **Yenilemenin kapsamı farklı.** [Bağlam kurulurken](../core/turn/lean_context.py) 299–352 yalın yol yorumu o anda okuyor. İş yolunda [daha sonra bir okuma daha var](../core/brain.py) 891–901. Bu yüzden VB'de yorum güncelken duygu eski. L, A ve VS mevcut dinamik metne ek yapıyor. Q ve QC ise [baştan kuruyor](../core/turn/lean_context.py) 477–492. İlk cümle verilmiş, iş başlamış veya karar süresi aşılmışsa aynı yenileme fırsatı bulunmayabilir.
- **Yerel karar ile sağlayıcı ayarı farklı.** Yalın akışta yeniden düşünme seviyesi bağlanmıyor. Özel taslakta iç seviyenin artması yeniden üretimi tetikleyebiliyor. Deploy daha sonra düşük ve orta seviyeyi aynı değere indiriyor. Aynı gövde aynı çıktıyı garanti etmez. Bu ikinci çağrı modele ek bir bilgi veya daha yüksek çaba sağlamadı.
- **Yazı ve ses iki ayrı noktada adlandırılıyor.** Anlama `yazi` alabiliyor. Normal döngüde konuşma çıktısı için kullanılan `voice_mode=True` aynı zamanda [girdi kanalını](../core/turn/lean_context.py) 284–287 belirliyor. T'de son sistem mesajı “Eray sesli konuşuyor” dedi. Akışsız U'da “Girdi: yazılı mesaj.” geldi. U'da başka ayarlar da değiştiği için yanıt kalitesini tek başına kanala bağlamıyorum.
- **Teslim zamanı değişiyor.** T'de ilk cümle son parçadan önce çıktı. V'de son parça ve akış sonu beklendi. VM'de iki akış bittikten sonra ikinci cevabın cümleleri çıktı. Özel yol geç araç önerisinden önce yanlış bir giriş cümlesi söylememek için bekliyor. Burada ölçülen olay cümle geri çağrısı. Gerçek sesin başlaması ayrıca sentez, sıra ve oynatmaya bağlı.

## 5. Gerçek modelin eski yanıtlarıyla karşılaştırma

[Konuşma araştırması](lucy_dialogue_20261224.md) ve [kayıt teyidi çalışması](lucy_note_receipts_20261224.md) yanında yerel deneylerin tur satırlarını yeniden saydım. Bunlar sentetik sözlere verilen eski **gerçek model** yanıtları. Farklı geliştirme aşamaları ve bazı yapay bekletmeler var. Canlı kullanım sıklığı çıkarılamaz. [Diyalog kanıtındaki](dialogue24_evidence.json) sekiz `voice24check` ve bir `voice24parallel` satırı örtüşüyor, ikinci kez sayılmadı.

| Grup | Tur | Cevap çağrısı | Dağılım |
|---|---:|---:|---|
| Aynı 8 söz, 6 koşu | 48 | 88 | 39 kaynaksız low → kaynaklı high, 8 tek kaynaksız low, 1 iki low ve durum okuması |
| [Kayıt teyidi](lucy_note_checks.json) ses yolu | 12 | 17 | 6 tek kaynaklı high, 5 kaynaksız low → kaynaklı high, 1 tek kaynaksız low |

**60 turda 105 cevap çağrısı** var. Fazladan 45 çağrının 44’ünde kaynak işareti ve çaba birlikte değişti. Birinde araç sonucu vardı. Bu kayıtlardan VM'nin gerçek kullanım sıklığı veya ücret kaybı hesaplanamaz. 48 turluk grupta ilk cümle ortancası yenilenen 39 turda 3,526 sn, tek low grubunda 1,983 sn. Sorular ve bekletmeler farklı olduğu için aradaki farkı yenilemenin saf maliyeti kabul etmiyorum.

| Aynı sekiz sözün sırası | Altı koşunun karşılaştırması |
|---|---|
| 1. Dalgınlık | 6/6 cevap saat veya geceye bağlandı. Birinde `durumum` çağrıldı. Saat bilgisi olası bir yönlendirici. Aynı koşulda saati kaldıran bir karşılaştırma yok. |
| 2. Annenin dayısı | Kaynaksız yanlış cümle 3,081 sn, anlama 4,185 sn. Bu 48 turda ilk cümlenin anlamadan kesin olarak önce çıktığı tek satır. Diğer beşinde kaynaklı high ile doğru kişi, 5,500–6,951 sn. Bu koşulda okuma özellikle geciktirildi. |
| 3. Halanın babası | Altısında da kaynaklı high. Beşi dedeyi, biri babayı söyledi. Kaynağın taşınması doğru çıkarım garantisi vermiyor. |
| 4–5. Ceketin sahibi ve teslim alan | Önce altısı da sahipliği belirsiz bıraktı. Düzeltmeden sonra altısı da Ceren'in sahip, Esra'nın elinde tutan kişi olduğunu ayırdı. |
| 6. Yazmama sınırı | Altı cevap da yazmayacağını söyledi. Hiçbirinde yazma aracı çalışmadı. |
| 7–8. Gün düzeltmesi ve teyit | Altısında da kaynaklı high ile çarşamba bilgisi geldi. İkisinde “not aldım” dendi. Yazma aracı yoktu. Sonraki turda altısı da yazmadığını söyledi. |

Ayrı kayıt teyidi grubunda anlama hazırken çarşamba düzeltmesi doğru karşılandı. Paralel koşuda aynı düzeltmede “not aldım” çıktı. Sonraki yenileme örneğinde çıkmadı. Sürümler de değişti. Bunu yalnız zamanlama etkisi saymıyorum. [İzole denetim](../tools/dialogue_audit24.py) 118–130 anlamayı önce bekliyor. Oradaki `cleanpost24` ilk satırında da doğru konuşma alıntısı ve high varken anne ile kardeş karıştı. Bu ek karşı örneği yukarıdaki 60 tura katmadım.

## 6. Hangi kanıt eksik?

[İstem sürümü](../core/brain_prompt.py) 84–104 ilk statik parçaların kısa parmak izi. İlk görülüşte uzunluk ve ilk satırın ilk 80 karakteri kaydediliyor. [Kullanıcı işaretleri](../core/turn/request_context.py) 103–124 bunun ardından ekleniyor. Testte T, E, K, P ve Q başlangıcında sürüm `0cdb3dad` kaldı. Aynı işlemi gönderime hazır ilk sistem metnine uygulayınca K'de `f5cdeec5`, Q'nun ikinci isteğinde `8b821d40` çıktı. V ve VC başlangıcı `8b821d40` iken VC son sistem ön eki `13c9cb77` oldu. Yalnız geçmiş ve dinamik metin değil, ilk sistem metni de farklı olabiliyor.

[Tur telemetrisi](../core/turn/telemetry.py) 43–56, 240–258 seçilmiş alanları tutuyor. Eski karşılaştırma dosyaları tam istek gövdesi ve her elenen taslağın metnini içermiyor. Bu nedenle geçmiş bir canlı turu bugünkü kodla yeniden oluşturmak, o gün gönderilen isteği kanıtlamaz. Sağlayıcının girdinin hangi kısmını kullandığı da gövdeden tek başına okunamaz.

**Karar önerim** önce canlı kullanımda iki çağrının gerçekten ne sıklıkta aynı kaldığını ve gönderilen bilginin hangi cümleye yetiştiğini ayırmak. Sonraki izinli ölçümde tek tur içinde giriş kanalı, anlama ve duygu hazır zamanı, her isteğin son hâlinin yerel eşitlik sonucu, değişen bölümler, etkili çaba, araç sonucu ve teslim edilen cümle sırası yeterli bir başlangıç olur. Ham özel konuşmayı kalıcı saklamaya gerek yok.

Ardından üç ayrı karşılaştırma anlamlı. Aynı gövdeyi yeniden istememenin gecikme ve düzeltmeye etkisi, anlama erken hazırken beklenti bilgisinin ek katkısı ve aynı sözde sadece saat bağlamının etkisi. Benzer yanıtları değerlendirirken istenmiş tavsiye, yanlış duyma, muhatap, görev ve söz kesme de korunmalı. Bu öneriler uygulanmadı.
