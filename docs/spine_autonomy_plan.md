# Lucy · Tek oyunculu oyunlarda bağımsız görev planı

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
