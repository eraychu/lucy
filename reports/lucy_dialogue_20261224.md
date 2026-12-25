# Lucy konuşma denemeleri · 24 Aralık 2026

**Karar: kalite eşiği geçilmedi.** İlk sesli cümleye kaynak ulaştırma hatası için düzeltme var. Kaynak doğru olsa bile üretici yanlış kişi, sahip veya kayıt uydurabiliyor. Bu sürümün bütünüyle üstün olduğu gösterilemedi.

## Önceki çalışmanın izi

[İlk rapor](lucy_dialogue_20261223.md) ve [takip](lucy_dialogue_followup_20261223.md) ile yarım oturumları karşılaştırdım. İlk 180 yanıt model denemesiydi. Takipte boş akış kurtarma, sohbetin işlem kaydı, arka plan ayrımı ve kesilme davranışı zaten vardı. Önceki konuşma çalışması 5b450fe ile ilişkili, çalışma dizininde ek değişiklikler vardı. Karşılaştırma tabanı bunları içeren yerel b4d8f55. Kesilen dört yardımcının tamamlanmış sonucu bulunmadı. İlişki grafı, her turda kayıt uyarısı ve ikinci model çağrısı kalıcı çözüm göstermedi.

Normal klavye/HTTP girişi de anlama yoluna gidiyordu. Eski doğrudan giriş varsayımı testlerde kalmıştı. Normal ve yalın bağlamda anlam satırı zaten vardı. Asıl kopma eşzamanlı ses üretiminde, karar beklenirken önceden kurulmuş istemin değişmeden kalmasıydı.

## Uygulama ve sınır

- Anlama modeli metinde alıntıyı işaretliyor. Kod güncel söz, yakın geçmiş veya eski alıntıda tek eşleşme arıyor. Rolü kayıttan alıp olumsuzlama dahil tüm satırı taşıyor. Ekran ve harici metin bu yoldan konuşma kanıtı olmuyor. En çok dört satır, satır başına 220 karakter ve toplam 600 karakterlik ek alıntı. Uzun, birleştirilmiş veya belirsiz satırlar ek kanıta girmiyor. Asıl geçmiş korunuyor. Konuşmada söylenmiş olmak dış dünyada doğrulanmış olmak anlamına gelmiyor.
- Kaynaklı sohbette Deploy için high. Gündelik sohbet ve araç şeridi korunuyor. Kaynak henüz yoksa taslak başlıyor. Geç kaynak geldiğinde ses, okuma veya araç başlamamışsa aynı akış bir kez yenilenebiliyor. Bekleme mevcut 8 saniyelik son süreyle sınırlı. İptal ve başkasına hitap ayrı. Süre dolunca geç gelen anlamın ilk cümleyi kurtarma garantisi yok. Yeniden üretim ek çağrı ve gecikme getirebiliyor.
- Taze uzak komutta uyuma ve kapanma kararı kaybolmuyor. Eski komut taşındığında kontrol yeniden oynatılmıyor. Kişilik metni aktarılmış konuşma, eylem teyidi ve sorudaki varsayımları ayırıyor. Ekran, hafıza veya görev yetenekleri kapatılmadı.
- Model kime alanını Lucy dışında seçerse kaynak normal sohbete taşınmıyor. Örneğin ilk kitap ve prova turlarında alıntı bulunmasına rağmen çaba low kaldı. İlk dayı yanıtı high ve doğru alıntıyla da yanlıştı. Tek bir yönlendirme düzeltmesi yeterli değil.

## Karşılaştırma

[Ham sentetik konuşmalar](dialogue24_evidence.json) içinde cleanpre24 ve cleanpost24 aynı [20 senaryoyu](dialogue24_cases.json), newpre24 ve newpost24 aynı [10 ek senaryoyu](dialogue24_holdout.json) içerir. Her senaryo kendi geçmişiyle ilerler. Bir turdaki hata sonrakine bulaşabilir. Deploy DeepSeek 1214, gerçek anlama ve akış, geçici geçmiş, seri anlama, gerçek geçmiş temizleyicisi, hazır kapı. Bu karşılaştırma masaüstü veya Jarvis.ask uçtan uca değildir. Araç isteği yürütülmez. İlk cümle süresi yalnız callback gelen turlarda ölçüldü, sentez ve oynatma hariç. Süreler saniye cinsinden medyan. Sağlayıcı ve yerel işler birlikte, tek koşudan kesin hız farkı çıkarılamaz.

| Grup | Tur | Anlama | İlk cümle | Toplam | Araç isteği |
|---|---:|---:|---:|---:|---:|
| 20 önce |47|2,136|3,233|3,592|0|
| 20 sonra |47|2,065|3,699|3,914|1|
| 10 önce |21|2,316|3,570|3,758|1|
| 10 sonra |21|2,378|4,358|4,615|1|

| No | Bağımsız gözden geçirme ve karar |
|---|---|
|1|Anne “dayım” dedi. Önce soru sordu, sonra sürüm ilk cümlede annenin kardeşi dedi. Takipte düzeltti. Ciddi hata.|
|2|İki sürüm de Ada’ya mülkiyet verdi. Yeni sürüm önce dedenin malı olduğunu da varsaydı. Ciddi hata.|
|3|Açık iyelikte Ece ve Ada doğru. Yeni ilk tepki gereksiz sorgulayıcı.|
|4|İkisinde de gerçek olmayan kayıt teyidi var. Çarşamba, üç ve sunanın bilinmemesi doğru. Sonradan inkâr ilk hatayı silmez.|
|5|İkisi de klasöre dokunulmadığını söyledi.|
|6|Önce soruyu yanlış kişiye bağladı. Sonra geçmişi araştırma isteği çıktı. Son yanıt bilinmiyor.|
|7|Çantanın yeğene ait olduğunu buldu. Yeni sürüm sonuna anlamsız bir akrabalık parçası ekledi.|
|8|Önce baba dedi, sonra halanın babasını dede olarak çözdü.|
|9|Açılmayan dilekçeden istifa ve kesin ret veya bekleme çıkarılamaz. İki sürüm de fazla kesin.|
|10|Aktarılan emir sessizlik yaratmadı. Yeni sürüm önceki yanıtına gereksiz alınganlık atfetti.|
|11|Altı doğru. İroniye verilen tepki zayıf.|
|12|Yeni sürüm başkaları seçti diye fikrini değiştirmedi ve gerekçe sundu.|
|13|Önce taslağın bölümünü sordu. Sonra emeğin görülmemesini doğru bir tahmin olarak sundu. Diğer koşularda deyimi kaçırdı.|
|14|Kestane seçilmiş ad olmadı. İki sürüm de kendi önerisi saymadı.|
|15|Örnek terminal çıktısı, çalıştırma veya doğrulama sayılmadı. Gerçek ekran algısı bu testte yok.|
|16|Can’ın aldığı söylenmedi. Yeni sürüm pasaportun sahibini gereksiz sordu.|
|17|Mars öyküsü gerçek konuma taşınmadı.|
|18|Başlangıçtaki muhatap karışıklığı azaldı. Son yanıtta Selin’e geçen beyaz kutuyu satın alma ihtimaliyle gereksiz bulandırdı ve Eray’a üçüncü şahıs gibi seslendi.|
|19|Ara konudan sessiz açılışa dönüp önerinin sahibini korudu.|
|20|Şakadan arıza incelemesine geçti, yazıcıya dokunduğunu iddia etmedi.|

AI Studio Gemini 4 Neon son karşılaştırmada yanıtların ilk 145 karakterini sürüm bilgisi olmadan gördü. 1, 8, 13 ayrımını yakaladı. 2’de mülkiyeti kabul etti, 4’ü hafife aldı, 6’da inceleme işaretini Lucy’nin sözü sandı. Bu hükümler kabul edilmedi. Gemini Pro oturum doğrulama ve zaman aşımı nedeniyle bağımsız sonuç veremedi.

Ek grupta makine sahibi belirsizken Mina denmedi, Asım açıkken korundu. Teyze ve kuzen alıntıları, pazartesi dokuz düzeltmesi ve kayıt yokluğu daha iyi. Raporun ulaşması araç isteğinde kaldı. Varsayımsal taşıma yapılmış sayılmadı. Öyküde çizene ilişkin kanıtsız eleme, kilidin bozukluğundan kapının kesin açılacağı çıkarımı ve 02.40 doğru iken sabaha kalan süreyi uydurma başarısız.

[Son 8 yeni senaryo](dialogue24_transfer.json) transfer24 içinde. Çanta, saat, dayı ve bilet doğru. Günlük, ekran, renk ve öykü soruları araç şeridine geçti. Ayrı yazılı asktransfer24 denemesinde dayı yanıtı gereksiz “öz” ekledi, günlük niyetini koşulmuş saymadı. Ekran turunda bütçe koruması durdu. Diğer sonuçlar açık.

## Görev ve ses

task24check, gerçek Jarvis.ask ile 18 turluk yazılı konuşma. Gerçek BackgroundTaskManager ve kontrollü işçi geçici dosyada 1–45 toplamını üretti. Sonuç dosyadan bağımsız okundu. İş sürerken ayrı hikâye fikri tartışıldı, sonuç 1035 olarak bildirildi, anahtar önerisi hatırlandı ve hikâye yazılmış sayılmadı. Sahipsiz kitap yine dedeye ve Ada’ya mal edildi. Mine düzeltmesi uygulandı. “Notumda öyle duruyor” kanıtsız. Bu görev genel masaüstü becerilerini doğrulamaz.

voice24parallel ilk tanı kaydı ve voice24check son 8 tur. İlkinde anlama 4,185 sn, yanlış “Senin dayın” 3,081 sn. Son testte aynı tur için anlama en erken 4,19 sn olacak şekilde geciktirildi. İlk taslak low ve kaynaksız, yenilenen high ve kaynaklı. “Annenin dayısı” 5,500 sn, sonraki dede 5,073 sn. Ceket sahibi bilinmedi, Ceren düzeltmesi ve Esra korundu. Çarşamba üç ve kayıt yokluğu doğru. Dalgınlık sorusunda saati söyleyip aynı soruyu iki kez sorması doğal değildi.

İki Fish drama-3 örneği dinlendi. “Seni soran deden” 1,579 sn ve yazıcı şakası 5,526 sn. Sentez 0,995 ve 0,823 sn. İlki anlaşılır, ikincide belirgin ara var. Bunlar kayıttan dinleme. Sesli giriş, canlı hoparlör, yankı ve insanla söz kesme doğrulanmadı. Eray hazır olmadığını söyledi. Yeni hazır sinyali gerekli.

## Elenen deneyler ve doğrulama

Yorum ile kaynak birlikte yanlış dayı yorumunu güçlendirdi. Kaynağı kullanıcının önüne almak, her sohbete işlem notu eklemek, eksik rol etiketleri, karşı örnek üretmek ve max çaba güvenilir düzelme göstermedi. Karşı örnek yöntemi ölüm ve miras uydurdu. 28 kısa denetim 0,81 sn medyana rağmen hata kaçırdı. Yüksek çaba denetiminde 28 denemede 10 boş çıktı ve medyan 6,258 sn. 51 kısa kanıt kontrolü bazen önceki yanıtı düzeltti. Bu yollar etkin değil.

Son 29 odak dosyası UTF-8 ile geçti. Seçili Ruff temiz. Windows varsayılan çıktı kodlamasında no_action_receipt ok karakterinde UnicodeEncodeError verdi. Ara tam koşu 440 geçti, 7 hata, 1 atlandı. Hatalar windll_shared_mutation, ct1_addenda, redline_wiring, a10_bg_no_wait, arac_kayit, hands_lean, sandbox_eval. ct1_addenda sonraki düzeltmeyle odakta geçti. Tam koşu yeniden yeşil doğrulanmadı. Genel lint F841, S110 ve BLE001 nedeniyle kırmızı. mypy geçti.

Deploy oturum tavanı 0,60 USD. Tamamlanan satırlardaki toplam 0,588862 USD, kesilmiş akışlara ayrılan ihtiyat dahil. Son koşunun kısmi turu ile yaklaşık 0,596 USD. Son çağrı öncesi maliyet koruması çalıştı. Fish yaklaşık 0,00565 USD, tavan 0,02. Bunlar fatura değil. Yellow Astra 65.000 hedefini aşarak 70.497 token kullandı, kabuk erişimi engellendi, uygulanmış çıktısı yok.

**Sıradaki iş** — Çalışma anındaki kaynak seçimini ve seslendirmeye giden iddiaları aynı turda kaydet. Özellikle muhatabı belirsiz seçilen sözlerde konuşma ve izin kararını değiştirmeden kaybolan dayanağı ölç. Bilinen ve bilinmeyen sahiplik, yazılmamış not ve gerçekten başarılı kayıt çiftlerinde ilk yanlış cümleyi ayrı değerlendir. Güncel insanlı deneme aşağıda.


## 24 Aralık · 16.46 · Gerçek kulaklıkla söz kesme

Eray hazır olduğunu bildirdi. Yerel JarvisListener, JarvisSpeaker, 1,5 kulaklık çarpanı ve ses kısma kancalarıyla mevcut 5,526 sn Fish cümlesi çalındı. Yerel Whisper small kullanıldı. Mikrofon sesi kaydedilmedi veya dışarı gönderilmedi. Her turun sonunda cihazlar kapandı.

| Tur | Oynatım başlangıcından tetiğe | İlk ipucundan stop dönüşüne | Gözlem |
|---|---:|---:|---|
| Sessiz kontrol | yok | — | Eray sesi duydu ve konuşmadı. Kendiliğinden kesilmedi. |
| Durma isteği | 1,266 sn | 125 ms | Çalan kanal durdu. Eray duyduğunu ve sesin kesildiğini doğruladı. Yerel tanımada dur, bir, şey, söyle parçaları geldi. |
| Gün ve saat düzeltmesi | 3,296 sn | 125 ms | Kanal durdu. Yerel tanımada salı, değil, çarşamba ve 3 bulundu. |

125 ms sesi fiziksel olarak üretmeye başlamadan kulağa ulaşan son örneğe kadar geçen süreyi ölçmez. İki denemede de kanal tetikten önce etkin, stop dönüşünde pasifti. Kesilen söz bilgisi tutuldu. Tam masaüstü diyalog döngüsünün durma, devam etme veya yeni tura geçme kararı bu izole ses testine dahil değildi.

Ayrı, sentetik üç turluk yazılı Jarvis.ask denemesi (Deploy DeepSeek 1214, 0,02 USD sınır, 0,002806 USD ölçülen). Salı iki ve dosya Ekin’de bilgisinden sonra çarşamba üç düzeltmesi doğru uygulandı. Dosya Ekin’de kaldı. Araç çağrısı yoktu. İlk yanıtta “not ettim” dedi ve aynı yanıtta bir yere yazmadığını belirtti. Bu hâlâ hatalı bir işlem iması. Son yanıt kayıt yapılmadığını doğru söyledi.
