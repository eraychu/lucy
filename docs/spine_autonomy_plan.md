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
