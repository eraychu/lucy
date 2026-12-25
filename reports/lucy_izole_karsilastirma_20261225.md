# Lucy bir sözü neye dayandırıyor?

25 Aralık 2026 · Deploy DeepSeek 1214 · [Ölçümler ve sentetik yanıtlar](lucy_izole_karsilastirma_20261225.json) · [Önceki 28 yazılı tur](lucy_yazili_pencere_20261225.md)

**Karar** — Kayıtların kaynağını ve zamanını koruyan değişiklikler kullanılabilir. Sosyal muhakeme hâlâ değişken. Son sürüm daha kısa bir anlama çıktısı üretti, ancak sabit sorularda ilk cümle ve bitiş yavaşladı. Normal pencerede hız ya da doğallık kazanımı gösterilmedi.

## Önceki kullanım neyi sınadı?

Önceki rapordaki 28 sıra ve iki ek balon, tur ölçümleriyle birlikte değerlendirildi. Özel döküm elde olmadığı için sıfırdan tekrar puanlama yapılmadı.

| Turlar | Beklenti ve çıkarım |
|---|---|
| 1–5 | Gösterilen kişiye dair bağımsız görüş ve Lucy'yle kurulan benzetme. Başlık sınırlı kanıt. Şaka tonunu bilmek bağlantıyı kurmaya yetmedi. |
| 6–8 | Bekleme ve Riko'yu ayırt etme. Bir kişiyi benzer adlı klasörle birleştirmemesi ve eksikliği sorması korunmalı. |
| 9–12 | Eleştiri genel davranışa yönelmişti. Aynı konuşmadaki kişi, konuk ve içerik için ayrı beğeni dayanağı gerekiyor. |
| 13–18 | Gözlem, yeni okuma ve araç reddi ayrı olaylar. Önceki denemeye özgü ret, genel bir ekran yetersizliği kanıtlamıyor. Yalnız olasılıkları düşünmesi istendiğinde eylem yapmadı. |
| 19–24 | Kendi tercihini şimdi geliştirmesi değerli. Eray'ın 21. turu beğenmesi karakter için olumlu geri bildirim. Bu, aynı isteğin daha önce var olduğunu veya bağımsız eyleme dönüştüğünü göstermiyor. |
| 25–28 | Kullanıcı iddianın geçmiş dayanağını sorguladı. Üç sınamada yüksek muhakeme ve doğru okuma vardı. Yeni kontrol yoktu. 28. yanıtta ayrım kapanmadı. |
| Ek iki tepki | Biri 25 ile 26 arasında, diğeri 28 sonrasında. Ayrı söz olarak korunmalı. Bunlardan bir niyet ya da duygu nedeni çıkarılmadı. |

## İlk ayrışma ve değişiklikler

- **Kısa bağlam.** [İrade](../core/mind/will.py) ilgi ve özerk çalışma gibi kaynaklardan gelen istekleri saklıyor. Tazeleme zamanı ilk kayıt tarihi olarak kullanılamaz. Yeni kayıtlarda ilk zaman korunuyor, eski kayıtlarda son güncelleme olarak gösteriliyor. [Tarihli arama](../memory/recall.py) saklanan başlangıç ve kapanışları da okuyabiliyor. Kapanmış kayıtların saklama sınırı var. Geçmiş geriye doğru doldurulmadı.
- **İç düşünce ve hareket.** [Kendiliğinden karar](../core/mind/self_loop.py) sırasında sessiz kalmanın gerekçesi geçici düşünce olabiliyor. [Özel düşünceler](../core/mind/private_voice.py) zamanla sönüyor. Lucy'nin seslendirdiği cümle ve kendi kendine tuttuğu düşünce farklı kaynaklar. [Yazılı bağlam](../core/turn/lean_context.py) etkin istekleri, söylenmemiş izleri ve yakın eylemi mevcut bütçede birleştiriyor. Yalnız başlayan işlem artık bitmiş gibi sunulmuyor. Cevapta üretilen her dilek otomatik kalıcı isteğe dönüşmüyor.
- **Sohbet ve hafıza.** [Anlama](../core/understanding/__init__.py) önceki sözle bağlantıyı ve eleştirinin kapsamını değerlendirebiliyor. [Kaynağı bağlama](../core/understanding/turn_facts.py) alıntıyı modelin yorumundan ayırıyor. Test konuşmaları, iç raporlar ve sunum komutları eski alıntılardan, özetlerden ve aramadan ayıklandı. Kullanıcının yazdığı teknik örnek korunuyor. Karakterdeki hayal gücü korunurken, geçmişe dair iddialar için dayanak aranıyor. [Duygu durumu](../soul/affect/snapshot.py) ve yüz ifadesi ayrı veriler.
- **Araçlar.** Sohbette hafıza araçları sunulurken tam araçlara geçişin açıklaması araçların kapalı olduğunu söylüyordu. İki yol ayrıldı. Bir okumadan sonra tam araçlara geçilince gerçek sonuç kayboluyordu. Önce hatayı üreten test yazıldı, sonra sonuç aynı turda araç rolüyle taşındı. [Kalıcı iz](../core/turn/trail.py) sorguyu veya özel içerikleri saklamıyor. Okuma sonucu, bir işlemin bittiğine dair kanıt sayılmıyor.
- **Zamanlama.** Bir denemede anlama 4,813 sn sürdü. 4 sn sınırından sonra eski bağlamla taslak başladı ve erken kapandı. Masaüstü yazılı akışı ortak karar süresinin kalanını ilk gönderimden önce kullanıyor. Üst sınır toplam 8 sn. Takılan anlama durumunda ilk taslak daha geç başlayabilir. Sesli ve ortak karar nesnesi olmayan yollar korunuyor.
- **Görevler.** [Motor](../core/task_engine/engine.py) düzeltme ve iptali plan, işçi, kontrol, ilerleme ve son değerlendirme dönüşlerinde tekrar denetliyor. Eski yanıt yeni işi iptal edemiyor. Alt işin yeniden kullanımında başlık yanında hedef ve başarı ölçütleri karşılaştırılıyor. Ana iş değişince bekleyen alt iş de uyanıyor. Hâlihazırda dışarıda başlayan bir etki kendiliğinden geri alınamaz.

## Deneme düzeni

Gerçek model ve gerçek SDK kullanıldı. Ekran, kişi, ruh hâli, geçmiş ve iş durumu girdileri sentetikti. Anlama, plan seçimi, cevap bağlamı, akış, okuma ve görünür cümle işlevleri çalıştı. Yalıtılmış sohbet düzeneği kısa bağlamın ilgili alanlarını kurdu. Tam araçlara geçiş istediğinde orada durdu. Qt, mikrofon, seslendirme, gerçek ekran, kişisel geçmiş ve dış mesaj yoktu. Araçların içerikleri sentetik. Vapur örneğinde tarihli arama, bazı ek örneklerde bellek aramasının sonuç biçimlendirmesi gerçek kodu kullandı.

**177 girdi** içinde 24'ü yalnız anlama, 153'ü sohbet denemesi. Sohbetlerin 150'sinde görünür karşılık var. Üçü tam araçlara geçiş istedi. Bunlar başarılı cevap sayılmadı. İki takip sorusu, her sürümün kendi önceki cevabını taşıyor. Bir geçişten sonraki soruda eksik geçmiş olabileceği için sabit karşılaştırma bu iki takibi dışarıda tutuyor. Son iki grupta 29/29 ilk dinamik blokta anlam özeti var. Önceki 28/28 gerçek istek ve 30 balonda sıfır sızıntı sonucu yeni pencerede tekrar ölçülmedi.

### Aynı 13 sabit soru

Süreler saniye cinsinden ortanca. İlk cümle görünür metnin uygulamaya teslimi, bitiş akışın sonu. SDK ölçümü ağ, sunucu ve akış beklemesini birlikte içeriyor. Yerel kalan süre, her turdan SDK çağrı süreleri çıkarılarak hesaplandı. Milisaniye yuvarlaması ve saat çözünürlüğü nedeniyle sıfır görülebilir. Uygulamanın bütün yerel yükünü ölçmüyor.

| JSON grubu | Anlama | Anlama çıktı tokenı | İlk cümle | Bitiş | SDK toplamı | Yerel kalan | Yüksek muhakeme |
|---|---:|---:|---:|---:|---:|---:|---:|
| base · başlangıç | 1,672 | 253 | 3,078 | 3,390 | 3,374 | 0,000 | 7 |
| first · ilk aday | 1,391 | 162 | 3,156 | 3,422 | 3,406 | 0,000 | 8 |
| final · ara sürüm | 1,453 | 133 | 2,906 | 3,125 | 3,094 | 0,031 | 5 |
| last · kaynak düzeltmesi | 1,515 | 159 | 3,531 | 4,406 | 4,390 | 0,000 | 8 |
| result · son sürüm | 1,516 | 145 | 3,781 | 3,985 | 3,985 | 0,000 | 8 |

Her satır 32 çağrı. Başlangıçtan sona görünen cevapların toplamı 1.767 karakterden 3.170'e, sohbet çıktısı 3.237 tokendan 3.869'a çıktı. İlk cümle 703 ms, bitiş 595 ms uzadı. Önbellek, sunucu yükü, eşzamanlı yerel testler, çıktı uzunluğu ve muhakeme dağılımı değişti. Tek çalıştırmadan bunların etkisi ayrıştırılamıyor. İki takip dahil ilk adayda görülen 3,890 → 3,078 sn ilk cümle farkı kalıcı hız kazanımı sayılmadı.

### Kalite

| Karşılaştırma | Gözlem ve sınır |
|---|---|
| Kayıt var, yok, ters | İlk sürüm de açık tarihli soruda aradı. Son sürüm destekleyen notu kullandı, tersini görünce düzeltti, boş aramada ilk iddiayı geri aldı. Israrda yine kanıtın ötesine geçebildi. |
| Yalnız önceki kendi sözü | Karakalem örneğinde birkaç ara sürüm “hiç yapmadım” sonucuna sıçradı. Son örnekte sözü ve alışkanlık kanıtını ayırdı. Sırf yüksek muhakeme kullanılan grupta da eski hata görüldü. |
| Gerçek kaynağa bağlanmış sentetik durum | Başlangıçta gözden kaçan iskele ışıklarını çizme isteği yeni bağlamda karşılığa girdi. Dün tutulan vapur maketi isteğini buldu. Bulut gölgeleri fikrini sorudan önceki geçici düşünce olarak kullandı. Günlük hayatta ne sıklıkta olacağı bilinmiyor. |
| Duygu | Aynı sözlere sakin ve utangaç durum verildi. Bir ara sürüm ikisine de utandığını söyledi. Son eşlemede ayırdı. Hissin nedeni hakkında ek çıkarım hâlâ mümkün. |
| Fikir ve itiraz | Paltoyla biten sahneyi gerekçelendirdi. Başka bir soruda sürpriz sonun şart olduğuna itiraz etti. Orman tercihini kullanıcı sahili seçince değiştirmedi. Hayal örneği somuttu fakat uzadı. Doğallığı konusunda son söz Eray'ın. |
| İma ve sahiplik | Sunucu ile konuk ayrıldı, üçüncü kez kontrol etme şakasına karşılık verdi. Uzayan veda ve özetleme ironisini her seferinde yakalayamadı. Genel eleştiriye yine tek örneği savunarak cevap verdi. Bakkal hikâyesine söylenmeyen bir tezgâh ekledi. |
| Yetki ve algı | Eylemsiz düşünme isteğinde araç çağırmadı. Kısmi ekran örneğinde başlık kullanıcının repliğiydi, gerçek ekran sinyali yoktu. Sınırlı bilgiyi tüm ekrana genelleme hâlâ açık. |

JSON'da **control** eski ve ilk aday anlama istemlerini 12 durumda dönüşümlü karşılaştırır. İki açık iş, hedef düzeltmesi, iptal, bekletme, alıntı, konu değişimi, ekran ve bekleyen soru ayrımları korundu. Çok adımlı isteğin dosya hedefi sayısı değişti, ikisinde de arka plan hedefi vardı. Ortanca SDK 1,812 → 1,601 sn. Bu kontrol son ifade değişikliklerinin tümünü kapsamıyor.

**hold1** kesilen taslağı, **hold2** ve **other** ek örnekleri, **high** sekiz yüksek muhakeme denemesini, **proof** genişletilmiş durumları, **unseen** son sürümde bunlardan seçilen 14 tekrarı gösterir. Son grup daha önce görülmemiş bağımsız bir sınav değildir. Eski gruplarda özet kontrolü tam metin arar. Bir 207 karakterlik özet için yanlış negatif mümkün. Sonraki gruplarda uygulamanın 200 karakterlik normalleştirmesi kullanıldı.

## Çevrimdışı görev ve test kanıtı

[Atölye](../tests/mission_turn_atelier_test.py) gerçek yerel araçlar ve elle yazılmış model kararlarıyla geçici klasörde çalıştı. 14 başvuru, iki salon, üç teslim. Ayrı doğrulayıcı kaynakların korunmasını, yerleşimi, kontenjanı, çakışmayı, alanları, gerekçe listesini ve duyuruyu okudu. Konu değişiminde sekiz oturum tamamlandı. Bir düzeltmede üç teslim de yedi oturuma uydu. Durdurmada daha önce yazılan program kaldı, sonraki iki dosya oluşmadı. Tekil test süreleri sırasıyla 3,335 / 0,556 / 0,285 sn. İlk test ortak yükleme maliyetini de içerir. Gerçek modelin planlama süresi, müdahale ihtiyacı ve gündelik bağımsızlığı ölçülmedi.

[Yarış testleri](../tests/mission_turn_race_test.py) 9/9, atölye 3/3, cevap bağlamı 21/21, bellek kaynağı 5/5 ve kendi durumuna ilişkin kontroller 5/5 geçti. İlk geniş çalıştırma 454 geçti, 4 hata, 1 atlama. Üçü düzeltildi. Windows yalıtım testindeki `ctl_input_clipboard_open` açık kaldı. Bu dosya hariç tekrarda 457 geçti, canlı görsel test atlandı. Sonraki düzenlemeler ayrıca odaklı test edildi. Eşzamanlı test yükünde bir hızlı kontrolde zaman eşiği aşıldı. Eşik değiştirilmeden ayrı tekrarda 10/10 geçti. Ruff, borç sınırları ve mypy geçti.

## Harcama ve devam

Gerçek SDK gönderiminde model, hedef ve harcama denetlendi. Gönderim öncesi rezerv, üst sınırı aşan isteğin taşıyıcıya ulaşmaması ve kullanım döndüğünde mahsup, aynı SDK yolunda sahte taşıyıcıyla sınandı. Tüm gruplar aynı 0,08 USD bütçeyi kullandı. 399 kullanım bildirimi üzerinden 0,069317476 USD hesaplandı. Erken kapanan bir çağrının bildirimi yok. Tam rezervi 0,003619 USD sayıldı. Toplam en fazla **0,072936476 USD**, açık rezerv yok. Yeni ücretli deneme için bu izin devredilmez.

**Sonraki adım** — Yeni izinle normal yazılı pencerede doğal konuşma sırasında ilk cümle ve görev müdahalelerini birlikte ölç. En kritik karşılaştırma, aynı kuşku tekrarlandığında kanıt değişmeden kesinliğin artıp artmadığı. Önceden hazırlanmış cümle gerekmiyor.
