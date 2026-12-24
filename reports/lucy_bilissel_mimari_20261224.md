# Lucy aynı konuşmada neden bazen çok doğal, bazen rapor okur gibi?

**24 Aralık 2026 kayıtlarının ve mevcut çalışma ağacının kök neden incelemesi** · Karar için araştırma. Uygulama yapılmadı. Öneriler Eray’ın onayladığı kararlar değildir.

## Kısa karar

Önce **aynı konuşmanın hangi hâline bakarak cevap verildiğini** düzeltmeyi öneriyorum. Lucy'nin birden çok düşünme yolu olması yararlı. Sorun, bu yolların aynı anda aynı sözü, amacı, ilişki bilgisini ve gerçekleşen işi görmemesi. Üstelik bazı yollarda sonradan gelen doğru bilgi yalnız konuşmaya izin veriyor, içeriği değiştirmiyor.

- **Kanıtlı aktarım sorunları** var. Yazı bazen ses dökümü diye sunuluyor. Beklenti alanı ayrıştırılıp yanıta bağlanmıyor. Yalın duygu özeti kullanıcı hâlinin bir bölümünü çıkarıyor. Bazı mikrofon turlarında henüz sohbet mi iş mi bilinmeden araç istemi kuruluyor ve ilk cümle tüm taslağı bekliyor.
- **Üretim sorunu da var.** Ham sözü gören model öğüt verebildi. Doğru alıntı ve yüksek çabayla bile yanlış akrabalık çıkardı. Yalnız girdi aktarımını onarmak, doğru davranış garantisi sağlamaz.
- **Tek bir üslup ayarıyla çözülemeyen bir seçim problemi var.** Lucy bazen hangi ayrıntının önemli olduğunu ve ne zaman susacağını seçebiliyor. İstenen çözüm, sıradan paylaşım, birlikte şakalaşma ve gerçek işi aynı anda ayırt etmesi gerekiyor. Tepkinin niteliğini toplam kelime sayısıyla ölçmek yanlış yönlendiriyor.
- **Kararım** sınırlı ama yapısal değişiklik. Mevcut anlama, hafıza, yetki, araç, kesme ve doğrulama yollarını koruyup ilk cümleden ve her etkiden önce hangi güncel bilgiye dayanıldığını ortaklaştırmak. Yeni sürekli bir hakem veya tüm sistemi değiştirmek için kanıt yok.

## 1. İncelemenin sınırları

Başlangıç noktası [devir kaydı](../AI_HANDOFF.md), [plan](../docs/spine_autonomy_plan.md), [Tek Lucy](../docs/LUCY_VISION.md#tek-lucy), [güncel kararlar](../docs/ERAY_VIZYON_VE_KARARLAR.md) ve [ADR-043, 044, 073](../docs/ARCHITECTURE_DECISIONS.md). Kod için HEAD `e0ab86f` üzerine hem hazırlanmış hem hazırlanmamış değişiklikler ve Git dışında dosyalar var. Yalnız HEAD incelense son akış kaçırılır. Devir ve planın aynı cümleleri tek tanıklıktır.

**Kanıt sınıfları** aşağıdaki ayrımı korur.

| Tür | Ne söyleyebiliriz? | Sınır |
|---|---|---|
| Gerçek kullanım | Eray'ın yargısı, duyduğu veya gördüğü sonuç, o sırada raporlanan süre ve olay sırası | Her turun ham sağlayıcı isteği, ses kaydı ve eksiksiz zaman çizelgesi yok. Gün içinde sürüm değişti. |
| İzole gerçek model | Kaydedilmiş yanıtı, çağrı ve ölçüm alanlarını yeniden inceleyebiliriz | Kullanıcı sözleri sentetik olabilir. Hazır kapı, başka geçmiş, işlemeyen araçlar, geçici işçi ve yapay süreler var. |
| Kod | Hangi koşulda ne okunur, kesilir, eklenir ve hangi dal erişilebilir? | O anda o bayrağın açık olduğunu, gerçek modelin neye dikkat ettiğini veya gerçek sıklığı göstermez. |
| Hipotez | Karşı deneyle çürütülebilir açıklama | Kullanıcı şikâyetini otomatik teknik teşhise çevirmedim. |

Üç APIMaster Sol incelemesi tur kararı, iç durum ve bilgisayar yürütmesini ayrı değerlendirdi. Kritik sonuçları kod, başlatıcı ve ham **deney raporları** ile karşılaştırdım. Örneğin görev motoru hakkında yalnız Python varsayılanına bakmak yanıltıcı çıktı. Mikrofon, Lucy süreci, özel günlükler, gerçek veri tabanı ve ortam sırlarına dokunulmadı. Yeni model deneyi, sentez ve kullanıcı denemesi yok. Yeni Deploy ve Fish maliyeti **0 USD**.

### Kanıtın sürümü

Çalışma dosyalarının inceleme öncesi kısa Git nesne kimlikleri aşağıda. Gün içinde çalışan süreçlerin birebir sürümleri oldukları varsayılmadı.

| Dosya | Kimlik | Dosya | Kimlik |
|---|---|---|---|
| `core/brain.py` | `f43441dc9b66` | `mind/dialog_loop.py` | `ee7d3dff3647` |
| `core/turn/lane.py` | `b296d3798e81` | `core/turn/voice_draft.py` | `e2bab6446706` |
| `core/turn/lean_context.py` | `49111dc8e362` | `config/persona.yaml` | `6facb7c63e94` |
| `core/llm_gateway.py` | `b52d0155a359` | `tools/dialogue_audit24.py` | `030e564c86f5` |
| `reports/dialogue24_evidence.json` | `d24419141e5b` | `AI_HANDOFF.md` | `85c3d7c506bf` |

## 2. Aynı gün ne iyi gitti, ne bozuldu?

Saatler [24 Aralık devir kaydının](../AI_HANDOFF.md) ilgili güncellemeleridir. İlk ses, ilk metin, tam yanıt ve konuşma uzunluğunu ayrı tutuyorum. 19.54 sonrasındaki ses çıkışsız denemelerden duyulan ses süresi çıkarılamaz.

| Güncelleme | Kanıt ve karşı örnek | İlk ayrışma veya açık soru |
|---|---|---|
| 16.46 | Kulaklıkta sessiz kontrolde yanlış kesme yok. Durma ve tarih düzeltmesinde tetikten durdurma dönüşüne iki kez 125 ms. Ayrı yazılı turda gün değişti, dosya bilgisi korundu. | Ses durdurma çalışabiliyor. Doğru yeni karar ve eski etkinin iptali ayrı testler. |
| 18.02 | Gitarın sahibi ve hedefi doğru. Ek söz geldi, iki taslak ve son üretim oldu. Metin aynı bilgiyi üç kez söyledi. İtirazda ses kesildi. | Algı doğruyken tekrar var. Taslak sayısı ile metin içindeki üç tekrarın eşit çıkması aynı mekanizmayı kanıtlamaz. |
| 18.26–18.41 | Tanıma ipucundaki isimler döküme sızdı. Başka bir turda alıcı sahibi sayıldı, itirazda düzeldi. Selin ve ekrandaki Atölye 14.30 birleşti ama ilk satır ile en erken saat ayrımı kayboldu. Kısa isteği konuşmayı 18,6'dan 5,4 sn'ye indirdi. | İlkinde algı, ikincide ilişki çıkarımı, üçüncüde istenen alanın seçimi. Kısaltmak cevapsız kalan saat sorusunu çözmedi. |
| 18.55–19.26 | Başkasına kapı ricasında sessiz kaldı ve sonra aktardı. Anneye söyleneni şaka sandığı da oldu. Adsız konu değişimine cevap verdi. İki özel ad yanlış duyuldu, anlama birini düzeltti, diğerinde yanıldı. İkisi de ilk cümleye yetişmedi. | Geçmiş muhatap için yardımcı olabiliyor, tek başına belirleyici olamaz. Duyma önerisi de hatalı olabilir. Döküm çıkmayan tekrarın nedeni bilinmiyor. |
| 19.26–19.54 | İlk örneğe referanssız kısık dedi, sonraki farkı sayıyla açıkladı. Göreli ipucuna geçince üç turda sayı yoktu, birinde döküm ve ton konuşuldu. Oyun adını buldu, sohbeti kaçırdı. Şakalaşmadaki özgün son katkıyı Eray doğal buldu. | Bilgiyi iç değerlendirmede kullanmakla kullanıcıya anlatmak farklı. Oyunda doğru konu adı, doğru sosyal karşılık anlamına gelmedi. Doğal örnek 17,6 sn'lik dört klipti. |
| 20.03–20.09 | Düzey ipucunun araç taslağını engellediği bulundu. Düzey tek başına engel olmaktan çıktı. Yoklama sonundaki başlangıç için sınırlı pay eklendi. | Bunlar birer mühendislik sorunu. Önceki her kaçan sözü ya da yavaşlığı açıklamaz. Fonksiyonun tekrar etkinleşmesi aynı zamanda ilk istemi değiştiriyor. |
| 20.34 | Bir taslak reddedildi. Üç aramanın ikisi boş. Sayfa okuma 18,063 sn. İlk metin 42,625 sn. Ana pencere yanıtı göstermedi, geçici panel gösterdi. Takipte aramasız Rose seçimi 2,65 sn ama tekrarlı ve anonslu. | Araştırma zinciri, panel teslimi ve dil farklı sorunlar. Araçsız takip de yapay olduğundan araçlar tek açıklama olamaz. |
| 20.47–20.58 | Altı izole koşudan sonra gerçek çay tercihi doğru duyuldu. Benzetme yapay bulundu. İtirazda iki taslakla aynı benzetmeyi savundu. Daha sonra H üslubu uygulandı. | Önceki yönlendirme gerekçeyi teşvik ediyordu. Bu örneği daha sonra uygulanan H'ye yüklemek kronoloji hatası olur. Son mikrofon turu hedef sorunun tekrarı değildi. |
| 20.58 yazılı tur, 21.03 ve 21.12 incelemesi | İşin ne olduğunu netleştirmesi yerindeydi. Ardından yorgunluğu tekrarladı ve istenmeyen öğüt verdi. Ham çıktı da böyleydi. | Tek cevap içinde bir bölüm yerinde, bir bölüm gereksiz. Ses tanıma, Fish veya panel bu öğüdü eklemedi. Gerçek beklenti alanının değeri bilinmiyor. |

**Yorgunluk turunun zaman sırası** aynı dakikanın saniyeleriyle şöyledir.

```text
44,183   bağlam hazır, kullanıcının kendi cümlesi var
   │     bu içerikle tek üretim
45,627   anlama sonucunda yorgunluk 0,7            +1.444 ms
45,632   duygu güncellemesi                       +1.449 ms
45,647   ham üretim bitti                         +1.464 ms
```

15 ms sonra biten üretim kendiliğinden yeni durumu göremez. Bu, güncellemenin bu yoldan o cevabı şekillendirmediğini gösterir. Modelin yorgunluğu anlamadığını göstermez. Zaten cevabında bundan söz etti. Açık soru, neden o noktada öğüt vermeyi seçtiği. Olasılıklar arasında öğrendiği yardımcı alışkanlığı, yakın geçmiş, H'nin fazla düzleştirici etkisi ve sohbet amacının yanlış okunması var. Hiçbiri ayrı ayrı ölçülmüş değil.

## 3. Gerçek çalışma yolu

```mermaid
flowchart TD
  A[Mikrofon] --> B[Ses bölütleme ve tanıma]
  B --> C[Metin, kaynak, duyma ve düzey ipuçları]
  D[Qt veya HTTP yazısı] --> C
  C --> E[Anlama ve tur kararı]
  C --> F[Bellek ön getirme ve plan]
  E --> G[Muhatap, kontrol, görev, duygu ve irade]
  F --> H{İstem kurulduğunda ne hazır?}
  G -. erken ise .-> H
  H --> I[Yalın sohbet ve kayıt okuma]
  H --> J[Uygun mikrofonda araçlı ilk taslak]
  H --> K[Bilinen iş veya yönetim]
  I --> L[Konuşma ve işlem öncesi karar]
  J --> L
  G --> L
  L --> M[Sessiz kal, netleştir veya kontrolü uygula]
  L --> N[Mevcut metni geçir veya sınırlı yenile]
  L --> K
  K --> O[Araç, gözlem, doğrulama, gerekirse düzeltme]
  O --> P[Sonuçla üretim]
  N --> Q[Cümle kuyruğu, panel, geçmiş]
  P --> Q
  Q --> R[Sentez, oynatma, kesme ve devam]
  G --> S[Tanışıklık ve daha sonraki değerlendirme]
```

Şemadaki kutular ayrı model çağrıları anlamına gelmiyor. Panel, geçmiş ve oynatma da farklı zamanlarda tamamlanabiliyor.

### 3.1 Ses, yazı ve muhatap

- [Dinleyici](../voice/listener.py) 936–1256, 1394–1484, 1507–2040. Ses başlangıcı ve sonu, yankı, ipucu tekrarı, düşük güven, devam parçası ve mikrofon nesli kontrol ediliyor. Koşula göre Groq isteği, hazır yerel Whisper ile gecikmeli yedek, yerel tanıma veya erken çözümleme var. İlk parçada tanıma ipucunun tam parçası şüphesi hazır yerel modelle ipucusuz denetim alabiliyor. Devam sözü ayrı işleniyor. Cihazın açık kalması, başlangıcın yakalanması, döküm çıkması ve kabul edilmesi ayrı olaylar. 19.54'te döküm yokluğu tek başına dinleyicinin kaçırdığını kanıtlamaz.
- [Düzey takibi](../voice/input_level.py) 22–67 etkin karelerin ortancasını, önceki örneği ve en çok 15 kabulün geçmişini kullanıyor. İlk örnekte referans yok. Bu sinyal ses şiddeti hakkında sınırlı kanıt. Konuşanın kimliğini, alayı, duyguyu ya da muhatabı belirlemez. [Dinleme döngüsü](../mind/dialog_loop.py) 1651, 1726–1746 bu bilgiyi alıp duyma uyarısından ayrı taşıyor.
- [Tur denetimi](../mind/turn_control.py) 182–239, 529–538 normal Qt/HTTP için de anlamayı başlatıyor. `source=yazi` ile `voice` ayrılıyor. Buna karşılık döngü 1249–1260 aynı `voice_mode=True` ve cümle alıcısını veriyor. [Yalın sohbet](../core/turn/lean_context.py) 284–310 bu **çıktı** bayrağından “Eray sesli konuşuyor” sonucunu çıkarıyor. Yazılanın seslendirilmesi meşru bir tercih olabilir. Girdinin ses diye bildirilmesi yanlış olgudur. Araç bloğu bu kanal satırını atlar, ses yönergesi yine eklenebilir. Bu yüzden her yazılı yol aynı çelişkiyi taşımıyor.
- [Anlama](../core/understanding/__init__.py) 33–297, 506–571 tek JSON okumada muhatap, anlam, beklenti, dayanak, açık sorular, hedefler, düzeltmeler, değişiklikler, tutum ve derinlik gibi farklı kararları birleştiriyor. [Girdi](../core/understanding/context.py) 22–24, 123–165 son 20 satırı, en yeni altısında 220, diğerlerinde 140 karaktere kadar alıyor. Zaman, açık sorular ve işler, kipler, başlık, ilgili eski alıntı, yan konuşma ve ipuçları da bulunabilir. Ana yanıtın gördüğü geçmiş farklı. Aynı model ailesi bile iki çağrıda farklı kanıtla çıkarım yapıyor.
- [Muhatap kararı](../core/understanding/turn.py) 90–156 ile [yetki ve geçmiş](../core/turn/chat_escape.py) 183–225 farklı sorulara cevap veriyor. Güvenli biçimde başkasına yönelik bulunan söze sessiz kalınabilir. Belirsiz bir söze karşılık vermek, onunla işlem yapma yetkisi elde etmek anlamına gelmez. Başkasına ait ses yan kayıt olarak kalabilir. Yazılı kapının muhatap varsayımı farklı. Muhatabın yanlış seçilmesi hem konuşmayı hem kaynak ve duygu aktarımını etkileyebiliyor. Bunun için olumlu örnek kapı ricası, olumsuz örnek anneye hitap. Hoparlörün sahibini tanıyan bir kimlik kanıtı yok.

### 3.2 Anlama ile üretimin buluştuğu yerler

[Döngü](../mind/dialog_loop.py) 1737–1786 belleği önceden ister. [Plan](../core/turn/pipeline.py) 147–196 anlamayı beklerken belleği paralel alır. Bellek bekleme bütçesi 4 sn, aşılırsa o plan boş bellekle ilerleyebilir. [Beyin](../core/brain.py) 783–813 normal cümle akışında baştan özel anlama beklemesi koymaz. Yan konuşma hâlinde 3 sn, cümle alıcısı olmayan çağrıda 4 sn sınırı kullanabilir. Bellek veya başka hazırlık sürerken anlama yetişebilir. Bu yüzden “paralel” her turda “anlama kayboldu” demek değildir.

| İstem hazırlanırken | Yanıtın kullanabildiği bilgi | Sonradan ne olabilir? |
|---|---|---|
| Anlama hazır | Şerit, ilgili etkin iş, uygun olursa yorum veya alıntı, eylem sonucu ve çaba. Durum örneği güncellemeyi yakalayabilir. | `beklenti` için açık aktarım yine yok. |
| Anlama bekleniyor, yalın sohbet | Ham söz, seçilmiş geçmiş ve o anki durum. Kayıtlara bakma ve araç isteme imkânı. | Muhatap ve şerit kararı, geç kaynak veya duyma düzeltmesi. Her yeni sosyal okuma yeniden üretim başlatmaz. |
| Anlama bekleniyor, `drafting=True` | Mantıksal plan hâlâ sohbetken araçlı bağlam, geniş araç tanımları ve iş kuralları. | Metin tamamlandıktan sonra kapıya gider. Uygun tek araç önerisi gerçek iş turunda tekrar kullanılabilir. Çaba artışı da yenilemeyi tetikleyebilir. |
| Cümle geçti veya kayıt okuma başladı | Söylenmiş söz ve okuma akışı korunur. | Geç gelen görev hâlâ araca geçirebilir. İlk cümleyi sessizce geri almak mümkün olmaz. |
| Ortak süre bitti | Geçici sohbet kararı verilebilir. | Gecikmiş iş yeniden ele alınabilir. Geç sosyal bilgi ve kaynak için ilk cümle güvencesi yok. |

[LaneGate](../core/turn/lane.py) 82–158, 179–263, 377–389 ve [TurnVerdict](../core/turn/verdict.py) 31–46 kritik. Normal konuşma eşiği 3 sn olarak dursa da `spoken_chat` spekülatif kapıda `source_context` atıyor. İlk cümle bu durumda ortak **8 sn son süresinin kalanını** bekleyebilir. Bu değişiklik henüz alıntı gelip gelmeyeceği bilinmeyen sohbeti de kapsar. Her tur 8 sn beklemez, süreler birbirine eklenmez. HEAD karşılaştırmasında eski ilk beklemenin bu ayrımı yapmadığı görülüyor. Geç kaynak kurtarma ile kuyruk gecikmesi arasında gerçek bir ödünleşim var. 10–15 saniyelik her örneğin nedeni bu değişiklik sayılamaz.

**Kritik fark** geç bilginin tura ulaşmasıyla metne ulaşması arasında. `_start_understanding` önce duyma satırını, kontrol değişikliklerini, görev yanıtını, duygu ve iradeyi işler. Ardından `ev` açılır. Tanışıklık ve ortam kaydı sonra gelir. Kapıyı bekletmek, önceden gönderilmiş isteği değiştirmez. [Yenileme](../core/turn/lane.py) yeni alıntı veya doğrulanmış duyma satırını mevcut dinamik metne ekleyerek bir kez üretir. Duygu, irade, bellek ve kullanıcı hâlini baştan toplamıyor. `high` tek başına eski bağlamın güncellenmesi anlamına gelmez.

### 3.3 Birbiriyle karıştırılan iki taslak

1. **Yalın sohbet akışı** [brain.py 519–540, 966–979](../core/brain.py), [pull.py 340–374](../core/turn/pull.py). Cümleler hazır oldukça kapıya iletilebilir. `need_hands` ve kayıtlı olduğu ölçüde `memory_lookup`, `hatirla`, `durumum`, `defter`, `kendim` okuma araçları var. İki okuma turuna kadar, boş yanıtta belirli koşullarda araçları kapalı telafi var. Bu okumaların ardından gelen ikinci üretim çöpe atılmış bir taslak olmayabilir.
2. **İlk araç çağrısını da hazırlayan mikrofon taslağı** [thin_core.py 29–61](../core/thin_core.py), [brain.py 876–916](../core/brain.py), [voice_draft.py 182–285](../core/turn/voice_draft.py). Taze uygun mikrofon sözü, açık soru/iş ve yan konuşma gibi engellerin olmaması, hazırlık bayrakları, anlamın hâlâ beklenmesi, cümle ve şerit alıcıları ile araç tanımları gerekir. Salt düzey ipucu artık engellemez. Yazılı `dispatch_hold` bu taslağı tek başına açmaz.

İkinci yolda `needs_tools or drafting` bağlamı araç yoluna geçiriyor. `_lean_turn=False` olsa da genel yalın ayar açıksa **yalın araç bloğu** kuruluyor. [Araç başlığı](../core/turn/lean_context.py) 438–473 çalışma zamanı, yetenek, alışkanlık, beceri ve sonuç anlatımı ekleyebiliyor. Ekran başlığını sohbetten çıkaran koşul devre dışı. Eski alıntı arayan `_chat_history` yerine normal pencere, sohbetin kayıt teyidi eki yerine iş kuralları kullanılıyor. Eski bilgilerin tümü kaybolmuyor. Bu yolun farkı yalnız araç sayısı değil.

[Akış tüketicisi](../core/turn/answer_stream.py) 25–52, 103–148 parçaları alıyor. Ancak özel taslakta alıcı boş bir işlev. Biriken cümleler ancak istek döndükten ve sonradan araç çağrısı eklenmediği anlaşıldıktan sonra kapıya veriliyor. Bu, erken yanlış başarı sözü verilmesini engelliyor. Karşılığında uzun bir sohbet cevabında ilk cümle de sonunu bekleyebiliyor. Sadece kaynak/çaba yenilemesi gerektiğinde bu yolun durdurma koşulu her zaman eski akışı erken kapatmıyor. Ekran için geçersizleşme ve iptal ayrı. Normal akış parça alırken `tripped` kontrol ediyor.

Araç önerisinin yeniden kullanımı dar tutulmuş. Değişmemiş söz, kesin muhatap, tek hedef, uygun plan, izinli şema, tek ve metinsiz geçerli çağrı gibi koşullar aranıyor. Derin model, yeni ekran ihtiyacı veya müdahale varsa yeniden kullanılamayabilir. **Taslağın üretilmesi eylem yetkisi vermez.** `no_draft` da tek başına hiç üretim olmadığı anlamına gelmez. [brain.py 1227–1228, 1283–1303](../core/brain.py) iş döngüsüne taşınan öneriyi ölçüyor.

## 4. Modele ne gidiyor?

[İstem kurulumu](../core/brain_context.py) 500–524, [mesaj sırası](../core/brain.py) 890–916 ve [sağlayıcı dönüşümü](../core/llm_gateway.py) 702–746 üzerinden aşağıdaki şema çıkar. Bu, isteğin yapısının koddan yeniden kurulmasıdır. Özel kullanıcı içeriğiyle birebir API kaydı yok.

| Sıra | Olağan içerik | Etkisi ve sınırı |
|---|---|---|
| 1. Sabit sistem | Kimlik, varsa Eray'ın işaretleri, sohbet veya iş talimatı, ses biçimi, beden hareketleri ve etiketleri, sabit doğruluk, hafıza ve ekran kuralları, varsa kullanıcı kartı ve izlenim | Kişilik hem burada hem sonraki yönlendirmelerde. Profil her turda güncel sosyal niyetin yerini tutamaz. |
| 2. Geçmiş | Yalın sohbette gerektiğinde aynı oturumdan eski alıntılar, ardından güncel pencere, temizlenmiş asistan metinleri ve işlem izleri | Üslup örneği ve ilişki devamlılığı sağlıyor. Önceki hatalı varsayım da aynı yolla örnek olabilir. |
| 3. Kullanıcı | Kaydedilmiş son kullanıcı satırı veya spekülatif turda henüz kaydedilmemiş ham sözün eklenmesi | Anlama gelmese de söz var. Konuşmada bu, tanımanın ürettiği metin. |
| 4. Dinamik sistem | Saat, kanal, seçilmiş ortam, durum, tutulan sözler, hafıza, işler, kesinti, izleme, akış notu, varsa alıntı. Sonra ses düzeyi, üslup ve koşullu ekler | Son söz her zaman kullanıcı satırı veya akış notu olmuyor. Geç kaynak, eylem bilgisi ve araç yönlendirmesi sırayı yine değiştirebilir. |
| Ayrı API alanları | Araç şemaları, seçim kipi, sıcaklık, çaba, akış, varsa model seçimi | Şema tanımının görünmesi işlem yapıldığı anlamına gelmez. Araç döngüsünde sonuçlar ve görsel parçalar ayrıca eklenir. |

**Ölçek.** [Kimlik](../config/persona.yaml) yer tutucular çözüldükten ve uç boşluklar çıktıktan sonra 6.729 karakter. Sabit ses satırı 137, dinamik H metni 615 karakter. [Araç ekinin](../core/brain_prompts.py) 88. satırdaki ilk sabiti 6.344 karakter, gerçek ek klasör ve yetki kurallarıyla değişiyor. Bunlar token sayısı değil. [Beden talimatı](../core/brain_context.py) 169–222 kataloğa göre büyüyor. [4.000 karakterlik hedef](../core/config.py) 77–80 yalnız yalın dinamik bölüm için. [Bütçe](../core/brain_prompt.py) 43–79 korunan bölümlere ve kısa satırlara dokunamadığında aşılabiliyor. Geçmiş, şemalar, sabitler ve sonradan eklenen satırlar dahil değil. [Görev özeti](../core/turn/lean_context.py) 405–431 kesilirse aktif görevlerin kısa görünümü ile görev kayıtlarını korumaya çalışıyor.

**Çelişen ağırlıklar.** Kimlikte küçük ayrıntının anlamını keşfetme, fikri gerekçeye dayandırma ve merak vurgusu var. Aynı kimlik sıradan bir sözde kısa kalmayı ve alışkanlıkla öğüt vermemeyi de söylüyor. H seçimi tek başına bırakmayı ve gündelik mecazı bastırmayı istiyor. İş talimatları sonuca ve ispatına odaklanıyor. Doğruluk ve kayıt uyarıları birden çok yerde. Kimlik ayrıca her turda ekran bilgisinin geleceğini söylüyor, yalın sohbet bazen özellikle başlığı çıkarıyor. Bu, aşırı açıklama ve kendi iç notunu anlatma için makul bir bağlam. Hangi parçanın ne kadar etki ettiğini söylemek için aynı geçmişte tek değişkenli karşılaştırma gerekiyor.

### Deploy DeepSeek 1214 ve gerçek muhakeme ayarı

24 Aralık deney kayıtlarının modeli Deploy DeepSeek 1214. [Yapılandırma](../core/config.py) 42–53 ham `brain_model` varsayılanını Bedrock, `cheap_model` zincirini Deploy 1214 ardından 1017 olarak tanımlıyor. Projede seçilen canlı sağlayıcı, Python varsayılanı ve her isteğin gerçekten hizmet aldığı model ayrı kanıtlar. Sır dosyalarını veya çalışan süreci okumadan her çağrının sunucusunu doğrulamadım.

| Yol | Kodun istediği | Deploy'a dönüşümü |
|---|---|---|
| Anlama | JSON, sıcaklık 0, 1.400 çıktı sınırı. Geçersiz çıktı/uygun hata için bir yeniden deneme. Derin ve çoklu işte koşullu arka plan incelemesi | `none`. Her turda bir kezle sınırlı olmayabilir. |
| Yalın sohbet akışı | 0,65 ve 3.072 çıktı sınırı, anlam yoksa `low` | `low` ve `medium` → `none`. `high` → `high`. `xhigh` ve `max` → `max`. |
| Özel mikrofon taslağı | 0,65, otomatik araç seçimi. Bu çağrı yerinde 3.072 sınırı belirtilmemiş | İstem araçlı olsa da ilk çaba asıl planın `needs_tools` değerinden. |
| Akışsız sohbet ve ana araç döngüsü | Genellikle 0,75. Araçlar kapalı son adımda bile şemalar kalabilir. | İşe, yeniden denemeye ve amaç adına göre değişir. Sohbet yolundaki yüksek dayanak tabanı her araç adımına otomatik uygulanmaz. |
| Diğer amaçlar | Eleştirmen, canlı söz, el, planlama ve çalışma ayrı adlarla gider | Örneğin `critic/live` için `none`, yalın el için `none`, diğer el çağrılarında `low`, görev planlayıcıda `low/medium`, birçok araştırma ve öğrenme çağrısında `max`. |

Dayanaklar [effort.py 34–87, 111–119](../core/turn/effort.py), [llm_gateway.py 591–600, 625–649, 724–746, 862–872](../core/llm_gateway.py), [brain.py 519–529, 1077–1085, 1271–1302](../core/brain.py). Bunlar bağdaştırıcının istek alanları. Sağlayıcının içeride tam olarak ne hesapladığı ölçülmedi.

**Gizli maliyet adayı.** `brain.py:970` yalnız `_lean_turn` yanlışsa genel çaba yenilemesini açıyor. Özel mikrofon taslağı buna dahil. Geç anlama yalnız `orta` istiyorsa, ek kaynak/duyma veya şerit değişikliği yoksa, `low → medium` artışı ikinci üretimi tetikleyebilir. Sağlayıcıda ikisi de `none`, özel işaret mesajdan çıkarılıyor. İkinci örnek farklı çıkabilir ama daha yüksek muhakeme istenmiş olmuyor. Bu kod yolu mümkün. İki taslaklı canlı itirazın sebebi olduğu kanıtlanmadı. Yalın sohbetin sırf derinlik arttı diye yenilenmemesi de ters yönde bir risk. Alıntısız zor soruda ilk düşük çaba kalabilir.

## 5. Kişilik, duygu, hafıza ve irade

### Bilgi nerede kayboluyor?

| Bilgi | Nasıl oluşuyor? | Yanıta taşınan ve açık kalan |
|---|---|---|
| Şu anki sosyal beklenti | [Anlama talimatı](../core/understanding/__init__.py) 68 ve [şema](../core/understanding/schema.py) 233, 555. Boş olabilen serbest metin. | `core`, `mind`, `soul`, `memory`, `voice` Python dosyalarında açık alan okuması bulunmadı. [meaning_line](../core/understanding/turn_facts.py) 92–122 bunu göndermiyor. Genel anlam cümlesi aynı bilgiyi örtük taşıyabilir. Alanın doğruluğu ve gerçek turdaki değeri bilinmiyor. `guven` tüm okumaya ait, beklenti için ayrı ölçü değil. |
| Tutum ve duygu | [Tur denetimi](../mind/turn_control.py) 44–92, [şema](../core/understanding/schema.py) 288–299. Lucy'ye yönelik sözde önceki turdan taşınmış alıntı elenir. Kanıtsız eski biçimler kalabilir. Aynı metnin 20 sn içinde iki kez işlenmesine karşı koruma var. | [Ruh hâli](../soul/mood.py) 755–766 yorgunluğu bu dalda doğru/yanlış işaretine dönüştürüyor. [Değerlendirme](../soul/affect/appraisal.py) 167–169 bir şefkat nedeni kaydedebiliyor. 0,7, Lucy'nin duygu ekseninde 0,7 artış veya öğüt talimatı değil. Aynı cümle gerçekten tekrarlandıysa çift işlem koruması yeni olayı da bastırabilir. O turda kanıtı yok. |
| İç durum ve ifade | [Bilinç görünümü](../core/nervous_system/consciousness.py) 342–378, 455–483. Beden, yüz, doğrulanmış etkinlik ve seçili duygu satırları. | Yeni duygu biçiminde “Eray'ın şu anki hâli”, son konuşma tonu, eğilim ve uzun kırgınlık satırları açıkça düşüyor. Kalan nedenler ve ham söz ipucu verebilir. Eski biçim farklı kısaltılıyor. Avatarın değişmesi metnin de değiştiğini ispatlamaz. |
| İlişki | [Tanışıklık](../core/mind/acquaintance.py) 305, 364, 1030–1111 olayları biriktirir, uygun sınırda değerlendirebilir. [Yalın görünüm](../core/turn/lean_context.py) 133–149, 228–260 profil kartını, izlenimleri, geçerli anlaşmaları ve önceki konuşma özetini ayırır. | Tanışıklık kaydı `ev.set()` sonrasında. Aynı turda yansıyacağı beklenemez. O anki ihtiyacın, uzun süreli tercihin ve birlikte yaşanmış olayın kanıtı farklı. |
| İrade ve kendi fikri | [İrade](../core/mind/will.py) 881, 982, [yanıt kaydı](../core/turn/speech.py) 192–199, 222–289. Ham etiketler içeride işlenir. | [Kimlik yükleyici](../soul/persona.py) 106–118 yalnız yer tutucu varsa irade metnini ekliyor. Güncel kimlikte yok. Tam görünümdeki açık öneri/müzakere, özel düşünce ve son karar satırları yalın duygu satırlarında yok. Başka kayıt veya okuma araçları olabilir. Kimlikte genel tavır bulunması, o güne özel bir fikrin sebebinin geri geldiğini göstermez. |
| Bağımsız girişim | [İnisiyatif](../core/mind/initiative.py) 678–707, 2114–2135 ve [yaşam döngüsü](../core/mind/self_loop.py) 251–255, 1233–1245. | `yasam.v1` kodda kapalı gelir. Kullanıcının verdiği işi yapma, kendi kendine bir iş başlatma ve sohbette özgün fikir söyleme ayrı yetenekler. Birini açmak diğerlerini otomatik düzeltmez. |

### Geçmiş neden hem yararlı hem riskli?

- [Yakın pencere](../core/brain.py) 160–162, 463–480 yaklaşık 40'tan 60 mesaja büyüyüp geri çekilmek üzere tasarlanmış. [Temizleme](../core/turn/request_context.py) 6, 38–72 eski iletileri 6.000 karakterde sınırlar, teknik etiketleri süzer, iç işçi raporunu kullanıcıya söylenmemiş diye ayırır, gerektiğinde işlem izini ekler. Önceki asistan cümlesinin yapay üslubu korunur. Bu, aktarım kanalıdır. Sonraki cevabı taklit ettirdiğini kanıtlamak için aynı olgular ve farklı önceki üslup gerekir.
- [Eski alıntı](../memory/dialogue.py) 24–72 aynı oturumun pencere dışındaki en çok 240 satırından görece ayırt edici kelimelerle yakın değiş tokuşları seçer. [Sohbet geçmişinde](../core/brain_context.py) 489–498 eski söz güncel talimattan ayrılır. Başka oturuma geçmez. Konu adı değişen, yalnız zamir içeren veya örtük bağlantılı sözler kaçabilir. Bu alıntı elinde işlem izi taşımaz. Birinin söylediği şeyin gerçekleştiği sonucu çıkarılamaz.
- [Uzun süreli erişim](../memory/retrieval.py) 569–619, 646–654 en iyi kayıtların ayrı kısa biçimini tutar. Sohbette en çok üç, araç yolunda beş kayıt. Bu bölüm tam ilişki ağını taşımaz. Kullanıcı kartı ve son oturum özeti ayrıca gelebilir. [Sorgu anahtarı](../memory/retrieval.py) metne bağlı olduğu için eşzamanlı özdeş sorgularda farklı bağlamların karışması test edilmeli. Gerçek bir karışma gösterilmedi.
- [Kaynak eşleştirme](../core/understanding/__init__.py) 337–390 o anki söz, yakın geçmiş ve eski konuşma alıntılarında benzersiz eşleşme arar. En çok dört satır, satır başına 220 karakter. [Biçimlendirme](../core/understanding/turn_facts.py) 64–122 toplam 600 karaktere kadar. Kaynak sadece `kime=lucy` için gösteriliyor. Yapılandırılmış alıntı varsa anlam yorumunun yerine alıntı ve çıkarım uyarıları döner. Girdi bağlamı önceden kısaltılmış olabilir. Dış sayfa kanıtı ve konuşma kanıtı birbirine çevrilmiyor.
- [Tekrar önlemi](../core/brain_context.py) 56–69, 463–480 ve [yalın akış](../core/turn/lean_context.py) 393–404 daha önce konuşulan kaygının gereksiz tekrarını ve kalıp hitapları hedefliyor. Aynı cevabın içinde aynı fikri farklı sözcüklerle üç kez anlatmayı doğrudan sınamıyor. Yorumdaki eski kaygı tekrarı 12/40 → 5/40 sonucu bu dar amaçla ilgili. Yeni görevler için geçerli başarı oranı sayılamaz.

**Kişilik ölçütüm** aynı cümleyi veya aynı şakayı tekrarlaması değil. Bir konuda neyi tercih ettiğini kime ait olduğunu karıştırmadan hatırlaması, yalnız sosyal baskıyla dönmemesi, yeni kanıtla düzelmesi ve Eray'ın başka seçimini uygulayabilmesi. Öykü sonunu kalabalığa rağmen koruduğu örnek olumlu. Kahve benzetmesini eleştiriye rağmen savunmak farklı. Eleştiri seçime mi, gerekçeye mi, anlatım biçimine mi gelmişti? Bunu ayıramamak tutarlılık görüntüsü altında yanlış şeyi korur. Öznel bilinç hakkında teknik veriden sonuç çıkarmıyorum.

## 6. Ekran, araç ve gerçek iş

**Görmek birkaç farklı düzeyde gerçekleşiyor.** Anlama [ön plan başlığını](../core/understanding/context.py) 78–81, 157 alabilir. Yalın sohbet anlama beklenirken veya hedefi olmayan Lucy hitabında, izleme yoksa başlığı ve ortam satırındaki kopyasını saklıyor. Etkinliğin genel türü kalabiliyor. [Ekran bölümü](../core/turn/lean_context.py) 168–198, 302–317 mevcut ekran durumunu, yoksa açıkça yalnız başlığı kullanır. Yeni görüntü isteyen işte [erken yakalama](../core/brain.py) 1048–1052 ve araç sonucu başka kanıtlar. Başlık, okunmuş ekran, eski izleme özeti ve eylem sonrası durum aynı şey değil. Doğru pencere, aynı an ve doğru satır/sütun ayrı doğrulanmalı.

**Sohbetten işe geçiş.** [Şerit seçimi](../core/turn/lane.py) 293–342 açık iş, düzeltme, devam ve yalnız bellek okumayı ayırıyor. [Beyin](../core/brain.py) 918–963, 1110–1135 yalın sohbetten geçişte araç bloğunu kuruyor, önceki sözü, gösterilmemiş öneriyi ve denetim sonucunu ayırıyor. [Yeniden kurulum](../core/turn/lean_context.py) 477–492 sonradan eklenen üslubu korur. Zaten araçlı başlayan özel taslakta `_was_lean=False` olduğundan aynı yeniden kurulum çalışmaz. Geç anlamın tamamının yeni araç isteminde olduğunu varsaymamak gerekir.

**Araçtan sonra kişilik silinmiyor.** Kimlik ve ses kuralı hâlâ orada. Araç ekinde, beceri ve çalışma özetlerinde, görev odaklı yönergelerde ve sonuçlarda daha fazla teknik içerik var. [Araç dönüşünde](../core/brain.py) 1469–1488 metin ve görseller ekleniyor, eski görseller kısaltılabiliyor. İlk aramanın sebebi olan sohbet amacı için karşılaştırılabilir, açık bir güncelleme yok. Doğru oyun adını bulup Eray'ın sohbetine dönmemek buna uyuyor. Soyut “araçlar kişiliği bozuyor” iddiasını aramasız yapay takip ve araçsız izole hatalar zayıflatıyor. Aynı soru ve aynı doğrulanmış bulguyla araç dökümü uzunluğunu, konuşma amacını ve dönüşteki üslubu ayrı sınamak gerekir.

**Etki ve tamamlanma.** [Etki denetimi](../core/turn/effect_verify.py) 58–78 geri okunmuş işlemi, zaten istenen içerikle eşleşmeyi ve değişim bekleyen tıklamayı ayırır. [Ana döngü](../core/brain.py) 1288–1303, 1475–1533 kanıt eksikliği, müdahale, tekrar, eleştiri ve kurtarma koşullarını değerlendirir. [Yalın el](../core/hands/lean.py) 1087 çevresinde eski durumun yeni etki sayılmasına karşı kontrol var. [Diğer yürütücü](../core/hands/executor.py) 591–595 model yeni çağrı vermediğinde yerel olarak `bitti` diyebiliyor. Tek başına bu, hedefin gerçekleştiği veya kullanıcıya kesin başarı dendiği anlamına gelmez. Kanıtın üst katmana nasıl ulaştığıyla birlikte değerlendirilmeli.

**Görev motoru hakkında önemli düzeltme.** [Python varsayılanları](../core/config.py) 85, 108–124, 289–293 kapalı olsa da [jarvisModel.bat](../jarvisModel.bat) 19–31 görev motorunu, özerklik ayarını ve yalın bağlamı açarak başlatıyor. Bu dosyada yaşam döngüsünü açan satır görmedim. [Kendi işine izin](../core/mind/autonomy.py) 67–78 ayrıca tek karar kapısına bağlı. [Arka plan işi](../core/brain_exec.py) 1367–1388 motor açıksa görev kancalarına, kapalıysa kapanışta devam garantisi olmayan yöneticiye gider. [Motor](../core/task_engine/engine.py) ve [kancalar](../core/task_engine/hooks.py) adım ve son ölçütlerini, kesilen işi sürdürürken yeniden denetimi destekler. Özel test başlatıcısı, bu kabuk ve gerçek masaüstü aynı ayarlara sahip sayılmamalı.

**Sınanan bağımsızlık.** [23 Aralık takip](lucy_dialogue_followup_20261223.md) kontrollü işte 5050, gerçek model işçisinde bir başarılı ve iki başarısız okumayı ayırdı. [24 Aralık](lucy_dialogue_20261224.md) `task24check` içinde 18 turluk gerçek `Jarvis.ask` ile kontrollü işçi 1035 üretti. Dosya ayrıca okundu, hikâye konuşması işten ayrıldı ve yazılmış sayılmadı. Aynı koşuda kitap sahipliği ve kanıtsız not hatası var. [23 Aralık görev kaydı](../docs/spine_autonomy_plan.md) başka model ve ayrı motor ayarıyla iki adımlı izole kanıt içeriyor. Görünür masaüstünde aynı hedef pencerenin görseli ve UIA ağacından başlayıp düzeltme sonrası son etkiye kadar kullanıcı kurtarması olmadan başarı hâlâ açık.

**Gerçek pencere karşı örneği.** 22 Aralık tarihli `e0ab86f:AI_HANDOFF.md` kaydında iki gerçek Qt penceresi ve izole `Jarvis.ask` kullanıldı. Seçimden sonra durduğu 6,62 sn'lik koşuda görev yarım kaldı. UIA çağrısı sonrasında değişen komşu durum bilgisi görünür olduğunda diğer koşuda doğru pencerede seçim ve kayıt birer kez yapıldı, rastgele kod doğruydu, öbür pencere korunmuştu. 30,90 sn sürdü. Tek eşleşmeden genelleme yapamam. Yine de hangi durumun değiştiğini göstermek bağımsızlığı artırabilecek bir kanıt. Aynı dönemde Windows OCR denemesi daha hızlı taramasına rağmen bir sayaç metnini kaybetti, `256994c` ile önceki OCR davranışına dönüldü. Bir bileşenin hızlanması kullanıcı hedefi için yeterli değil.

### Söz kesme, oynatma ve geçmiş

[Döngü](../mind/dialog_loop.py) 58–71, 751–759, 1060–1193, 1274–1530 ve [SpeechHold](../core/turn/voice_draft.py) 88–161 sesin kesilmesini, etkinin bekletilmesini ve söz değiştiğinde eski önerinin geçersizleşmesini ayırır. Anlaşılmayan ses sonrası kaldığı yerden devam, anlaşılmış kesintide yeni tur veya işe ekleme farklıdır. Yazılı müdahale bekleyen işlem gönderimini duraklatabilir. Başlamış bir dış etkiyi geri alamaz. Sonucu belirsizse önce gözlem gerekir.

Normal akışta [konuşma biçimlendirme](../core/turn/speech.py) 46–80, 179–199 irade etiketlerini ayırır. Talimatsız özet yolu ek model çağrısı yapmaz. Özel talimatlı bildirim yolu yeni üretim yapabilir. [Konuşmacı](../voice/speaker.py) 113–178, 712–789, 1168–1299 duygu ifadesi, sentez, kuyruk ve oynatmayı yönetiyor. [Ekran değişimi](../voice/speaker.py) 895–918, 952–1046 söylenmemiş bölüm varsa ayrı karar isteyebilir. `canli_soz` varsayılanında 0,5 sn örnekleme, cümle sınırında en çok 1 sn tutma ve 4 sn karar zaman aşımı farklı süreler. Kayıttaki 1,02 sn ara bu mekanizmayla uyumlu. Her aranın kaynağı olduğu kanıtlanmadı.

**Ölçüm açığı.** [Kapı](../core/turn/lane.py) 36–44, 214–227 alıcıya verdiği cümleyi sayıyor. [Kayıt](../core/brain.py) 989–1015, 1041–1046, 1555–1568 ve [panel](../mind/dialog_loop.py) 1817–1823 ile gerçek oynatma ayrı. Bir cümlenin kapıdan çıkmış, kuyruğa girmiş, panelde görünmüş, sesinin başlamış ve sonuna kadar duyulmuş olması beş farklı durum. Özellikle kesilmede geçmişe söylenmiş görünen fakat duyulmayan bir kuyruk parçası yazılabilir. Böyle bir kayıp için somut tur kimliği yok. Bu nedenle ilk cümlenin tamamını duyduğunu varsayarak sonraki turu değerlendirmemek gerekir.

## 7. Kayıtları yeniden hesaplayınca

### 7.1 Karşılaştırmaların gücü

[23 Aralık ilk rapor](lucy_dialogue_20261223.md) 180 izole yanıtı birkaç sürüm ve tekrar halinde topladı. İlk eşleşen 46 turda toplam süre medyanı 2,03 → 2,165 sn, sonraki tekrarda 2,28 sn. Açık iyelik bazen doğru, bazen belirsiz sayıldı. [Takip](lucy_dialogue_followup_20261223.md) ayrı ilişki grafının açık sahipliği de bozabildiğini ve ek modelin çelişkileri güvenilir biçimde çözmediğini kaydetti. [24 Aralık raporu](lucy_dialogue_20261224.md) yorumla kaynağı birleştirme, her turda işlem notu, karşı örnek üretimi ve en yüksek çabanın güvenilir üstünlük vermediğini gösteriyor. 28 kısa denetim hata kaçırdı. Yüksek çabalı 28 denetimin 10'u boştu, medyan 6,258 sn. Bu, her turda ek hakeme karşı somut bir maliyet ve kalite uyarısı.

[Deney aracı](../tools/dialogue_audit24.py) 100–144 anlama çağrısını **önce tamamlıyor**. Varsayılan anlama kaynağı `voice`. Bekleyen işler boş, bağlam elle verilen senaryo geçmişi, sistem kimlik ve sabitler ile isteğe bağlı ses metni. Gerçek `_build_context`, canlı beden/ortam oluşturma, işaret bölümü ve aynı şerit seçimi yok. `OpenGate` ile `_stream_completion` kullanılıyor. `pull` nesnesi verilmediğinden normal yalın kayıt okuma seti de yok, [kaçış aracı](../core/turn/chat_escape.py) 30–38 var. Araç talebi tamamlanmış iş sayılmadı. Her senaryoda geçmiş sıfırlanıyor ve önceki yanıt diğer tura taşınıyor. Gerçek model var, günlük masaüstü koşullarının tamamı yok.

**Üslup denemeleri** için [A](voice_style_2034_a.jsonl) ile [E](voice_style_2034_e.jsonl) arasındaki beş koşunun kullanıcı sıraları aynı. Her birinde beş metin yanıtı, bir yürütülmeyen araç talebi var. Boşluk ayrımıyla toplam kelime sırasıyla 279, 347, 231, 188, 183. Film sorusu A'da 117, B'de 139, E'de 72 kelime. Açıklama da istenmişti. Düz bir uzunluk cezası kaliteyi yanlış ölçer. [F](voice_style_2034_f_hold.jsonl) başka altı turda denendi. Dondurma örneğinde yeniden nesneye iddia atfetti.

| Aynı sorularda kayıt | İyileşme | Yan etki veya karşı kanıt |
|---|---|---|
| [G](voice_style_2034_g_daily.jsonl) ve [H](voice_style_2034_h_daily.jsonl) | İki yalın tercih 7 ve 13 kelimeden birer kelimeye indi. Sonraki neden sorusuna 23 kelime, iki örnek isteğine 92 kelime verdi. | H'de geçmiş sorusu araç talebinde kaldı. H'nin dinamik metni güncel YAML ile eşleşiyor. İzole ve gerçek sabit ses yönergesi aynı değildi. |
| [I](voice_style_2034_i_social.jsonl), [J](voice_style_2034_j_social.jsonl), [K](voice_style_2034_k_social.jsonl) | İlk dört sosyal paylaşımda soru işareti içeren yanıt sayısı 4 → 0 → 2. K daha kısa kaldı. | I yaşanmamış otobüs deneyimi anlattı. J dinlenme yönünde talimat ve çizim sonrası boşluk varsaydı. K çizimin açılabileceğini ima etti, kavanozda duyguyu varsaydı. Üçünde de açık masa düzenleme yardımına cevap var. K uygulanmadı. |
| [18.23 A](voice_ab1823a2.jsonl) ve [B](voice_ab1823b2.jsonl) | İkisinde de paket alıcısıyla sahibi ayrıldı, gün düzeldi. Emeğin görülmemesinde birinde sorgulama, diğerinde takdir var. | Ayrıntı ekleyen koşul takvim düzeltmesini yeniden anlattı. Her iki koşuda iki araç isteği sonuçlanmadı. |

Bu değişimler modelin farklı biçimler üretebildiğini gösteriyor. Doğal tepkilerin kaynağı yalnız `high` olamaz. G/H'nin iki basit tercihi de `low`, I/J/K'nin ilk dört turu da `low`. Karşılıklı örneklerde çaba aynıyken sosyal tavır değişiyor. Sabit sıcaklıkta bile örnekleme, yeni anlama çıktısı ve sonraki geçmiş farkları var. Tek tekrardan yönergenin bağımsız etkisi çıkarılamaz.

### 7.2 Kaynak, çaba ve ilk cümlenin bedeli

[Ham kayıt](dialogue24_evidence.json) üzerinden ilk cümle alanını ve eşleşen kullanıcı metnini yeniden hesapladım. İlk cümle, senaryonun başlangıcından metin alıcısına kadar geçen süre. Aşağıdaki değerler saniye cinsinden medyan. İlk cümle sütununda yalnız zaman damgası olanlar, anlama ve toplamda tüm turlar kullanıldı.

| Grup | Tur / ilk cümle ölçülen | Anlama | İlk cümle | Tur bazında ilk cümle eksi anlama | Toplam |
|---|---:|---:|---:|---:|---:|
| cleanpre24 | 47 / 47 | 2,136 | 3,233 | 1,114 | 3,592 |
| cleanpost24 | 47 / 46 | 2,065 | 3,699 | 1,610 | 3,914 |
| newpre24 | 21 / 21 | 2,316 | 3,570 | 1,179 | 3,758 |
| newpost24 | 21 / 20 | 2,378 | 4,358 | 1,842 | 4,615 |

Son sütundan önceki süre salt sağlayıcı zamanı değildir. Mesaj hazırlığı, model çağrısı, ilk sözcük ve cümle sınırına kadar üretim içerir. Grup medyanlarını birbirinden çıkarmadım. `newpre24` içinde araç isteyen bir turun ilk cümlesi de var. Bu yüzden yalnız callback saymak başarı ölçütü olamaz.

| Aynı söz, iki tarafta ilk cümle ve araç talebi yok | Çift | Sonra eksi önce, ilk cümle | Anlama sonrası bölümün farkı |
|---|---:|---:|---:|
| İlk grup, düşük/orta → yüksek | 33 | +0,694 | +0,716 |
| İlk grup, aynı düzey | 13 | −0,131 | −0,006 |
| Ek grup, düşük/orta → yüksek | 16 | +0,7745 | +0,866 |
| Ek grup, aynı düzey | 4 | +0,160 | −0,038 |

Tüm karşılaştırılabilir çiftlerde ilk grup +0,448 sn, ek grup +0,724 sn. İlkinde 33/46, ikincide 15/20 çift yavaşladı. **Fark özellikle yüksek çabaya geçilen yanıtlarda yoğunlaşıyor.** Kaynak biçimi, geçmiş ve talimat da değiştiğinden bunu salt muhakeme süresi diye sunmuyorum. Son iki grubun yüksek çabalı turlarında 19/36 ve 10/18 kez tek kaynak satırı mevcut kullanıcı sözünün harfiyen kendisi. Ek geçmiş olgusu yok. Bu, 29 çağrı gereksizdi demek değildir. İç içe alıntıda konuşanı belirtmek ve dikkatli çıkarım yapmak değerli olabilir. Kaynak seçimiyle düşünme düzeyinin neden ayrı değerlendirilmesi gerektiğini gösterir.

**Neden “kaynağı daima öne koy” demiyorum?** `cleanpost24` 1'de doğru dış konuşan satırını ve `high` alan model annenin dayısını annenin kardeşi yaptı. 8'de aynı biçimle halanın babasını doğru buldu. Dış satırın söyleyeni Eray, iç alıntıda “ben” diyen başka biri. Birincisi doğru etiketlenince ikincisi kendiliğinden çözülmüyor. 2'de teslim/mülkiyet, 4'te kayıt teyidi yanlış. 12'de gerekçeli bağımsız fikir, 13'te açık dinleme isteği, 19'da ara konudan sonra fikir sahibi, 20'de şakadan gerçek soruya dönüş çoğunlukla başarılı. Model bazı durumlarda gerekli ayrımı yapabiliyor. Aynı modelin veya başka bir modelin üst sınırı bu veriden ölçülemez.

[Geç kaynak deneyinde](dialogue24_evidence.json) `voice24parallel` yanlış ilk cümleyi 3,081 sn'de, anlamayı 4,185 sn'de kaydetti. `voice24check` içinde yapay olarak geciktirilmiş karşılığı 4,190 sn anlama ve 5,500 sn doğru ilk cümle. Sekiz turun **yedisinde** kaynaksız `low` ardından kaynaklı `high` var. Diğerinde iki `low`, arada `durumum` okuması ve dalgınlık karşısında saatle başlayan, aynı soruyu yineleyen yanıt var. Bu sekiz seçilmiş tur günlük yenileme oranı değildir. Yenileme bazen hatayı kurtarıyor, bazen çıktı hâlâ yanlış.

[Kayıt teyidi denemesi](lucy_note_receipts_20261224.md) ayrı bir sürüm. Son 12 yazılı turda yanlış kayıt sözü gözlenmedi. Beş kontrollü geçmişte başarı ve başarısızlık ayrıldı. İşlem sonuçları deney tarafından geçmişe kondu. Paralel akışta yanlış teyit yeniden çıktı, geç kaynak düzeltmesi sonrası tek olumlu tekrar var. İkinci turun ayrı yeniden oynatılması kesintisiz kanıt sayılmaz.

<details>
<summary>Rakamları yalnız yerel raporlardan yeniden üretme</summary>

Aşağıdaki Python parçası depo kökünden sadece deney dosyalarını okur. Uygulama modülü yüklemez. Aynı senaryonun turları bağımsız örnekler değildir.

```python
import json
from pathlib import Path
from statistics import median

root = Path("reports")
data = json.loads((root / "dialogue24_evidence.json").read_text(encoding="utf-8-sig"))
for prefix in ("clean", "new"):
    before, after = [data[prefix + stage + "24"] for stage in ("pre", "post")]
    for group in (before, after):
        first = [r for r in group if r["first_s"] is not None]
        print(len(group), len(first), median(r["understand_s"] for r in group),
              median(r["first_s"] for r in first),
              median(r["first_s"] - r["understand_s"] for r in first),
              median(r["total_s"] for r in group))
    pairs = []
    for x, y in zip(before, after, strict=True):
        assert (x["case"], x["user"]) == (y["case"], y["user"])
        if None in (x["first_s"], y["first_s"]) or x["hands"] or y["hands"]:
            continue
        delta = y["first_s"] - x["first_s"]
        up = x["effort"] in ("low", "medium") and y["effort"] == "high"
        pairs.append((up, delta, delta - (y["understand_s"] - x["understand_s"])))
    print(len(pairs), median(p[1] for p in pairs), sum(p[1] > 0 for p in pairs))
    for up in (True, False):
        g = [p for p in pairs if p[0] == up]
        print(len(g), median(p[1] for p in g), median(p[2] for p in g))
    high = [r for r in after if r["effort"] == "high"]
    print(len(high), sum(r["sources"] == [{"kim": "Eray", "alinti": r["user"]}] for r in high))
for path in sorted(root.glob("voice_style_2034_*.jsonl")):
    group = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line]
    print(path.stem, sum(len(r["reply"].split()) for r in group),
          sum("?" in r["reply"] for r in group[:4]), sum(r["hands"] for r in group))
```
</details>

## 8. Bekleme nereden geliyor?

```text
Sözün sonu → bitiş algısı ve tanıma → kullanılabilen döküm
                                       ├─ anlama → değişiklikler → karar
                                       └─ bellek → istem → üretim → cümle veya tam taslak
                                         iki yolun gerekli kısmı bitince
                           → gerekirse yenileme veya araç zinciri ve doğrulama
                           → cümle kabulü → hazır olmayan sentez ve ses kuyruğu → ilk gerçek cevap sesi
```

Bekleme eşzamanlı kolların toplamı değildir. Bazı cümleler karar beklenirken önceden sentezlenebilir. Onlar atıldığında maliyet oluşabilir. [Ölçüm](../core/latency.py) 6–15, 200–289 ilk durum sesini gerçek cevap sesinden ayırabiliyor. Tekrarlanan aynı işaretlerin yalnız ilkini tutabilmesi ve [tur olaylarının](../core/turn/telemetry.py) sınırlı alanları tüm denemeleri çözümlemeye yetmiyor.

| Sınıf | Ayrıştırılabilen | Ayrıştırılamayan |
|---|---|---|
| Olağan 4–6 sn | Gerçek ilk sesler arasında 4,187 / 4,313 / 4,485 / 4,813 / 5,078 / 5,546 / 5,656 sn var. Yazılı yorgunluk turu 2,72 sn. | Eşleşen aynı söz ve başlangıç saati yok. Aradaki farkı doğrudan STT veya Fish sayamayız. |
| Ekranlı 9–10 sn | 9,594 ve 10,203 sn ilk ses. İkinci cevap daha kısa. | Görsel alma, şerit değişimi, muhakeme ve TTS payları tek tek ölçülmemiş. |
| Ek sözlü 14,797 sn | İlk söz sonundan ölçüm. Ek sözün tanınmasından itibaren 5,21 sn. İki başlangıç arasında 9,587 sn var. | Bu farkın içinde insanın ek konuşması da olabilir. Tamamı sunucu beklemesi sayılamaz. |
| Oyun hakkında 13,813 sn | Anlama 5,12 sn, web araması 2,328 sn. `no_draft` gözlendi. | İşlemler örtüşebilir. Kalanı tek bir çağrıya yükleyemeyiz. Düzey ipucu gerilemesinin bu tura katkısı belirsiz. |
| Araştırmalı 42,625 sn | 18,063 sn sayfa okuma, üç arama, iki boş sonuç, ilk taslağın reddi, ayrıca ana panel sorunu. Okuma tek başına toplamın yaklaşık %42,4'ü uzunluğunda. | 24,562 sn aritmetik fark. Sağlayıcı süresi veya tasarruf garantisi değil. İlk metin ölçümü, hoparlör kapalı. |

### Ayrı bir karşılaştırma kaynağı

[19 Aralık A/B](task_latency_ab_rows.json) ve [tekrar](task_latency_repeat_dec19.json) her biri 44 izole satır. Gerçek Deploy, sentetik girdiler ve ayrı süreçler. Aşağıda yalnız `kind=cold`, `channel=voice` ve kol başına sekiz satır alındı. Her süre kendi alanının medyanı. Başarısızlar da süreye dahil. Tarihsel dosya görevi, 24 Aralık gündelik hız tahmini değil.

| Koşu / kol | STT alanı | Bağlam | İlk chat çağrısı | İlk araç | Cevap | Başarı |
|---|---:|---:|---:|---:|---:|---:|
| A/B eski | 2,961 | 0,375 | 1,954 | 8,031 | 12,024 | 6/8 |
| A/B yeni | 3,031 | 0,398 | 1,789 | 5,703 | 10,391 | 7/8 |
| Tekrar eski | 3,094 | 0,430 | 1,703 | 8,586 | 12,602 | 7/8 |
| Tekrar yeni | 3,524 | 0,462 | 2,117 | 6,446 | 11,274 | 8/8 |

Kaynak alanları sırasıyla `timings_ms.stt_ms`, `context_build_ms`, `calls` içinde ilk `purpose=chat` için `duration_ms`, `timings_ms.first_tool_ms`, `answer_ms` ve satırın `success` değeri. Çağrı süresi ağ ve istemciyi de içerir. Her kolda sekiz taslak da yeniden kullanılmış. İlk chat çağrısında 84 şema ve 64.298 şema baytı medyanı var. Bu sayı güncel sohbetin şema sayısı değil. Özellikle tekrarda ilk çağrı uzarken ilk araç ve yanıt erkene geldi. Yalnız model süresini iyileştirmek bütün beklemeyi açıklamıyor. O eski örneklerdeki sağlayıcı isteği bugünkü eşlemeyle karıştırılmamalı.

**Öncelikli hız fırsatları**

1. Sağlayıcıya giden etkili ayar, bilgi, araçlar ve yetki aynı kaldığında yalnız iç etiket artışı için tekrar üretme ihtiyacını ölç. Doğru geç kaynak, kesme ve gerçek düşünme artışını koru.
2. Özel taslakta artık kullanılamayacağı kesinleşen üretimin kalanını, yararlı bir araç önerisini veya ilk doğru cümleyi kaybetmeden iptal etme olanağını ölç. Erken doğrulanmamış metni çalmak çözüm değil.
3. Başarısız aramalarda aynı sorgu/URL sonuçlarını ve önceden edinilmiş kanıtı koru. Bağımsız ve yetkili salt okumaları çakıştır. Yeni kaynak gereken yeri, durma kararını ve araştırmanın asıl soruya katkısını Lucy seçsin. Etkili işlemleri yarışa sokma.
4. Bitiş algısı, STT, kuyruk ve TTS için ayrı kayıt tut. [0,65 sn](../core/config.py) kod varsayılanı, [latency.py](../core/latency.py) başındaki eski yaklaşık 1,25 sn örneğiyle aynı şey değil. [İki Fish örneğinde](lucy_dialogue_20261224.md) sentez 0,995 ve 0,823 sn, klipler 1,579 ve 5,526 sn. Konuşma süresi ilk ses gecikmesiyle karıştırılmamalı. Daha kısa sessizlik, sözün devamını bölüp yeniden üretimi artırabilir.
5. Ana panelde kabul, ilk görünür cevap ve tam yanıt olaylarını ayır. Arka plandaki iş veya durum sözü ilk faydalı cevap sayılmasın. Kullanıcıya sırf hızlı görünmek için dolgu sözü verme.

## 9. Hangi teşhis ne kadar güçlü?

| İddia | Destek | Karşı kanıt ve gerekli ayrım |
|---|---|---|
| Anlama geç kalabiliyor | Zaman sırası, spekülatif dal ve eski 3,081 sn örneği | Erken geldiğinde de hatalar var. İlk istek, son istek ve kabul edilen cümleyi ayrı izle. |
| Beklenti kullanılmıyor | Şema alanının yanıt yolunda açık tüketicisi yok | Ham söz ve anlam cümlesi aynı bilgiyi taşıyabilir. Önce beklentinin doğru ve yeni bilgi içerip içermediğini değerlendir. |
| Duygu aynı turu etkileyemiyor | Geç güncelleme eski isteği değiştirmiyor, bazı satırlar filtreleniyor | Her tur için geçerli değil. Hazır durum, neden satırı, avatar ve ses ifadesi farklı zamanlarda etkilenebilir. |
| Kişilik yönergelerine uyulmuyor | Öğüt, yankı ve varsayım yönergelere rağmen var | Öykü tercihi, şaka ve açık dinleme isteği olumlu. Birden çok makul hedefi tartma sorunu var. |
| Yazı ses gibi işleniyor | Normal döngüde aynı çıktı kipi ve yalın sohbette hatalı giriş tanımı | Anlama kaynakları farklı. Konsol, doğrudan akışsız çağrı ve araç bloğu aynı değil. |
| Çift üretim gereksiz | Aynı etkili çabaya dönebilen özel taslak ve kendi sözünü yeniden alıntılama var | Geç akrabalık düzeltmesi, kayıt okuma, araç sonucu ve yeni söz için sonraki üretim değerli olabilir. |
| Geç bilgi seçici kullanılıyor | Alıntı ve duyma için açık yenileme, sosyal bilgi için yok | Okuma başladığında, muhatap farklıysa, süre geçerse veya konuşma başladıysa koruyucu sınırlar var. |
| İzole sonuç canlıya taşınmıyor | Anlama sırası, kapı, araçlar, geçmiş ve sabit metin farklı | İzole test çıkarım ve biçim hatasını yine de gösterebilir. Yalnız günlük etkiyi ölçemez. |
| Eski yapay üslup kendini besliyor | Önceki asistan yanıtı tekrar modele gidiyor | Sıfır geçmişli ilk sorularda da yapaylık var. Aynı olguyla geçmiş biçimini tek başına değiştir. |
| Araçlar karakteri söndürüyor | İlk taslakta iş bağlamı, dönüşte yoğun teknik kanıt, kaçan sohbet | Kimlik korunuyor ve araçsız örnekte de hata var. Aynı bilgiyle dönüş biçimini karşılaştır. |

### Belgelerle uygulama arasındaki farklar

- [Mimari §9 ve 29. ilke](../docs/ARCHITECTURE.md) eski yönlendiriciyi ve Claude hedefini anlatıyor. Normal kutulu yolda [pipeline.py 147–196](../core/turn/pipeline.py) anlama üzerinden ilerler. Her sohbete ek bir niyet modeli yazmak hatalı süre hesabı olur. 24 Aralık Deploy bulguları farklı model profillerine taşınamaz.
- [Durum sözleşmesi](../docs/LUCY_STATE_CONTRACT.md) girişinde yalın bağlamın kodda kapalı olduğu yazıyor. [Ayarlar](../core/config.py) 79 ve başlatıcıda açık. Yalınlaştırma araç yolunda da var. [Modül haritası](../docs/MODULE_MAP.md) 45 ve 78'deki el modeli ve irade metni bilgisi güncel kodla uyuşmuyor.
- `thin_core.start_direct_turn` hâlâ tanımlı. [Normal giriş](../mind/turn_control.py) 529–538 çalışma ağacında onu çağırmıyor. HEAD ve eski doğrudan yazı testleri bugünü temsil etmiyor. `modes.text` varlığı normal yazı turunda seçildiğini kanıtlamaz.
- `effort.py` giriş açıklaması Claude dışındaki sağlayıcıların işareti attığını söylüyor. Deploy işareti kaldırmadan önce okuyor. `flow_note` açıklamasındaki “daima son” da geçerli değil. Alıntı, dinamik ses satırı ve araç ekleri sonra gelebiliyor.
- 24 Aralık öncesindeki kör persona tercihi ve kısa bağlam karşılaştırmaları değerli tarihsel veri. O dönemin istemi, modeli ve soruları değişti. Seçilmiş raporlardaki tam test ve lint durumu yeşil değil. Bu araştırma bunları tekrar çalıştırmadı.

### Model mi, mimari mi?

**Mimarinin doğrudan sorumluluğu** yanlış kanal bilgisi, seçilmeyen veya zamanında ulaşmayan alan, farklı geçmiş, bağlamı yenilemeyen kapı, araç öncesi tamponlama ve yanlış eşdeğer sayılan deneyler. Modeli değiştirsek bu mekanizmalar kalır.

**Mevcut üretim düzeninin sorumluluğu** doğru kanıttan yanlış sonuç çıkarma, söylenmeyen sahiplik, gerçekleşmeyen işlem teyidi, gereksiz öğüt ve başka biçimde aynı fikre dönme. Bunlar modelin salt kapasitesini ölçmüyor. Talimat rekabeti, örnekleme, rol ayrımı ve sağlayıcı ayarı birlikte etkiliyor. Aynı model doğru örnekler de veriyor. 1214'ün Türkçe sosyal muhakemede erişebileceği üst sınırı veya başka bir modelin daha iyi olacağını bu oturumdan çıkaramayız.

**Modeli değerlendirme sırası** önce 1214'e aynı kanıtın aynı anda gittiğini doğrula. Ardından aynı sağlayıcıda içerik ve çabayı birbirinden ayır. Aynı giriş, tek fark, tekrarlı örnekleme ve kör insan değerlendirmesiyle kalan hatayı ölç. Ancak o zaman izin verilen bir model kıyasının maliyeti savunulabilir. Daha çok düşünme ile daha doğal karşılık verme aynı hedef değil.

## 10. Dış araştırmadan Lucy’ye taşınabilecekler

| Birincil kaynak | Sınırlı çıkarım ve kullanım |
|---|---|
| [Liu ve diğerleri, Lost in the Middle](https://aclanthology.org/2024.tacl-1.9/) | Uzun bağlamdaki ilgili bilginin yeri, çalışmadaki arama ve soru yanıtlama başarısını etkiledi. Lucy'de talimatların yerini aynı uzunlukta değiştirerek ölçmek mantıklı. Türkçe şakanın ortadaki bilgi yüzünden kaçtığını kanıtlamıyor. |
| [Laban ve diğerleri, LLMs Get Lost in Multi-Turn Conversation](https://arxiv.org/abs/2505.06120) | Eksik bilginin aşamalı verildiği görevlerde erken yanlış varsayımlardan dönmek zor olabiliyor. Tek tur yerine yanlış başlangıç, düzeltme ve ilgisiz ara konudan sonra dönüşü ölç. Çalışmanın yüzdesini Lucy'ye aktarma. |
| [Liu ve diğerleri, Towards Emotional Support Dialog Systems](https://aclanthology.org/2021.acl-long.269/) | Dinleme, destek ve somut öneri farklı ihtiyaçlara yanıt veriyor. Bu ayrımı etiketleme ve değerlendirmede kullan. Gündelik sohbet için sabit danışmanlık sırası kurma. |
| [DECODE, Addressing Contradictions in Dialogue Modeling](https://aclanthology.org/2021.acl-long.134/) | Konuşan ve söz sırasını koruyarak çelişkiyi değerlendirmek yararlı. Lucy'de tercih, aktarılan söz ve gerçekleşen olay için ayrı doğruluk ölç. Her görüş değişimini çelişki sayma. |
| [LongMemEval](https://arxiv.org/abs/2410.10813) ve [LoCoMo](https://arxiv.org/abs/2402.17753) | Uzun süreli hafızada bilgi güncelleme, zaman, oturumlar arası ilişki ve kanıtsızken hüküm vermeme ayrı yetenekler. Önce doğru kayıt geri geldi mi, sonra doğru yorumlandı mı sorularını ayır. Daha çok geçmiş otomatik çözüm sunmuyor. |
| [LiveKit, erken üretim](https://docs.livekit.io/agents/multimodality/audio/) ve [söz kesme](https://docs.livekit.io/agents/logic/turns/) | Bağlam veya araçlar değişince erken yanıtın geçersizleşmesi, ön sentezin boşa gidebilmesi ve kesilmede geçmişin duyulan parçayla uzlaştırılması somut tasarım örnekleri. Lucy'de söz sonundan önce üretim ile anlamadan önce üretim farklı. Tüm altyapıyı değiştirmek gerekmiyor. |
| [OSWorld](https://arxiv.org/abs/2404.07972) ve [Anthropic, Building effective agents](https://www.anthropic.com/research/building-effective-agents) | Başlangıç durumunu sabitleme ve hedefi bağımsız yürütme kontrolüyle değerlendirme, masaüstünde “yaptım” sözünden daha güçlü kanıt sağlar. Ek model döngülerinin kazancını maliyet ve gecikmeyle birlikte ölç. Bir sağlayıcının düzenini aynen taşımak için gerekçe yok. |

Bu yayınlar ve teknik belgeler yöntem seçimine yardımcı oluyor. Hiçbiri Lucy'nin bu sürümünü sınamıyor. Deploy dönüşümleri için yerel bağdaştırıcıyı esas aldım. Sunucunun bu model sürümüne ait iç davranışını doğrulayacak bağımsız belge elde etmedim.

## 11. Önerilen mimari ve seçenekler

**Bir turda tek güncel durum, amaca göre farklı görünümler.** Mevcut `anlam_box`, `TurnVerdict`, `SpeechHold`, işlem izi ve ses teslim kayıtlarını temel al. Aynı olay için birbirinden bağımsız yeni bir hafıza veya sürekli ikinci konuşmacı oluşturma.

```mermaid
flowchart TD
  A[Girdi ve gerçek kanalı] --> B[Tur kimliği ve sürümü]
  B --> C[Ham söz, yakın bağlam, açık işler]
  B --> D[Anlama, duyma, muhatap ve sosyal okuma]
  B --> E[İlgili hafıza, ekran ve işlem kanıtı]
  C --> F[Konuşma veya araç önerisi]
  D --> G[Ortak güncel durum]
  E --> G
  F --> H{Öneri hâlâ geçerli mi?}
  G --> H
  H -->|Geçerli| I[Konuşma veya yetkili işlem]
  H -->|Kararı değiştiren yeni bilgi| J[Henüz söylenmeyen kısmı yeniden değerlendir]
  J --> G
  I --> K[Görünen, oynatılan ve doğrulanan sonucu ayır]
  K --> G
  L[Düzeltme veya dur] --> M[Eski sürümün bekleyen etkisini tut]
  M --> G
```

1. **Ortak durum** girdi kanalı ile istenen çıktı biçimini, ham sözü ve düzeltmeyi, kimin söylediğini, hangi bilgiye dayandığını, güncelliğini, yetkiyi, konuşulan konuyu, açık iş kimliğini ve son kullanıcı müdahalesini ayrı tutsun. Anlama alanı yoksa “bilinmiyor” kalsın. Bir çıkarım kullanıcı iznine, ortak hatıraya veya kesin olguya dönüşmesin.
2. **Erken taslağın geçerliliği** hangi kullanıcı sözüne, durum sürümüne, araca, kaynağa ve fiilen hangi çabaya dayandığıyla izlensin. Metnin başka biçimde tekrarlanması tek başına yeni olgu sayılmasın. Konuşan, olumsuzluk, zaman, yeni bağ veya düzeltme değişmiş olabilir. Bunu sözcük benzerliğiyle atlama. Kod aynı kayıt kimliği ve aynı kapsamı anlayabilir, farkın sosyal önemini Lucy değerlendirsin.
3. **Sosyal okuma** ayrı bir ezber yanıt sınıfı olmasın. Mevcut anlamanın varsa beklentisi, dayanağı ve belirsizliği kısa bir yorum olarak kullanılabilir. Önce yanlış yorum oranı ölçülsün. İlk öneri ile yeni okuma arasında önemli farkı belirleme, var olan anlama/üretim kararına bağlansın. Her geç his için tekrar çağrı yapma. Yanlış veya aşırı kesin okumanın ham sözü ezmesine izin verme.
4. **İş ve sohbet** aynı konu ve hedef bağını korusun. Ayrıntılı uygulama talimatı gerektiği anda erişilebilir olsun. Basit sohbete her araç kuralının girmesinin etkisini sınarken hızlı araç erişimini ve ilk öneri yeniden kullanımını koru. Araç döndüğünde asıl söz, neyi öğrenmek için bakıldığı, doğrulanmış kısa sonuç, belirsizlik ve zaten söylenenler aynı üreticiye ulaşsın. Ham sonuç gerektiğinde erişilebilir kalsın. İstenen ayrıntı kaybolmasın.
5. **Hafıza ve fikirler** için kaynağı ve tarihi olan gözlemler, Lucy'nin kendi önerisi, Eray'ın kabulü, geçici tercih ve gerçek işlem ayrı kalsın. Yeni bir bilgi yalnız değiştirdiği alanı geçersiz kılsın. Daha önceki bir görüşün gerekçesi gerçekten kaydedilmediyse sonradan yaşanmış anı üretme. Bütün iç sesi her mesaja doldurmak yerine ilgili açık düşünceyi geri çağırmayı sına.
6. **Teslim** panelde görünen metni, oynatılan kısmı, kesilen kuyruğu ve doğrulanmış fiziksel etkiyi ayırmalı. Sonraki tur bir şeyin söylenip söylenmediğine buradan bakabilsin. Kesme önce bekleyen etkiyi tutar. Dış etki çoktan olduysa geri alma izni varsaymadan güncel durum okunur.

### Kararı kim vermeli?

| Deterministik işlem | Lucy'nin muhakemesi | Sınır |
|---|---|---|
| Düzey ölçümü, zaman, sıra, iptal, aynı kaynak satırı ve konuşan bilgisi | İroni, niyet, muhatap, verilecek karşılığın katkısı | Şiddet veya tek kelime niyet kararı vermesin. |
| Kayıt erişimi, süre, izin, kaynak ve sürüm takibi | Neyin ilgili olduğu, fikrini değiştirecek kanıt ve belirsizlik | Eski alıntı yeni talimat değildir. |
| Etkili sağlayıcı parametrelerinin eşitliği, iptal ve önbellek | Daha zor çıkarım gereksinimi ve yeni bilgiyle tutarlılık | Sırf daha kısa olsun diye düşünme kesilmesin. |
| Doğru dosyayı geri okuma, pencere eşleşmesi, çalıştırma sonucu, geçerli onay | İşin amacına ulaşılıp ulaşılmadığı, alternatif yol, açıklama gereği | Başarı sözü ve araç dönüş kodu tek başına hedef kanıtı olmasın. |

### Alternatifler

Aşağıdaki maliyet ve süreler yön tahminidir. Yeni deney yapılmadı.

| Seçenek | Doğallık ve muhakeme | Hız ve çağrı maliyeti | Karmaşıklık, bakım ve yetenek riski |
|---|---|---|---|
| Yalnız persona ve üslup düzenlemesi | Yerel iyileşme mümkün, aktarım ve kaynak hataları kalır | Düşük ek maliyet | Kolay başlar, çelişkili kurallar birikir. H, I, J, K bu sınırı gösteriyor. |
| Her tur anlamayı bekletmek | Aynı ana ait daha fazla bilgi mümkün. Yanlış yorum da daha baskın hâle gelebilir. | Paralellik kaybı, bazı ikinci çağrılar azalabilir | Basit karşılaştırma kolu. Hızlı araç hazırlama ve doğal ritim riskte. |
| Her tur tek büyük araçlı model | Tek üreticide yorum ve seçim. Gerçekten gerekli olmayan iş bilgisi baskın olabilir. | Bir çağrı azalabilir, şema ve ilk çıktı maliyeti artabilir. | Muhatap, müdahale ve eylem yetkisini kaybetme riski yüksek. Eldeki özel taslak zaten kısmi örnek. |
| Her cevaba ikinci hakem veya yeniden yazıcı | Bazı açık yanlışları bulur. Yeni varsayım, düzleşme ve boş yanıt riski var. | Genellikle yeni bir seri çağrı | İki konuşmacıyı tutarlı tutmak güç. İlk cümle çıktıysa geç kalır. |
| Modeli değiştirmek ya da sürekli yüksek çaba | Bazı çıkarımları düzeltebilir. Eksik kanalı, yanlış geçmişi veya kayıp teslimi gidermez. | Sağlayıcıya bağlı, mevcut yüksek çaba grupları daha yavaş | Yeniden kıyas ve uyarlama gerekir. Bu aşamada üstünlüğü gösterilmedi. |
| **Ortak durum ve seçici yenileme** | İlgili bilgi, kişilik ve iş kanıtı birlikte kalabilir. Yanlış önem kararı başlıca risk. | Sabit yeni çağrı gerektirmez. Gerçek uyuşmazlıkta yeniden üretim bedeli var. | Orta düzey yapısal iş. Mevcut kapılarla adım adım sınanabilir, ayrı yollar azaltılabilir. |

## 12. Doğrulama sırası ve karar kapıları

**İlk adım sadece ölçüm tasarımı.** Uygulama kararı gelirse aynı normal girişte her denemeyi ortak tur ve öneri kimliğiyle bağla. Var olan telemetriyi genişlet. Kişisel içerik, ham ekran, konuşma, anahtar veya iç muhakeme dökümü saklama. Alanın varlığı, kaynak türü, rol, kesilme, uzunluk, zaman, adayın kabul/ret nedeni ve gerçek sağlayıcı ayarı çoğu ayrım için yeterli. Semantik doğruluk için gönüllü olarak seçilmiş örnekleri yerel ve kör incele. Dinamik satırların sürümü, işaretler ve şema kimliği ayrıca izlenmeli. [prompt_v](../core/brain_prompt.py) 84–91 yalnız [birleştirilmiş sabit parçaları](../core/brain.py) 902–914 görüyor.

| Sıra | En küçük ayırt edici karşılaştırma | Ne olursa fikrimi değiştiririm? |
|---|---|---|
| 0. Mevcut yol | Aynı yeni konuşma ailesinde normal yazı, normal mikrofon, hazır anlama ve geciktirilmiş anlama. Hangi şerit, hangi alan, hangi sürüm gerçekten çıktı? | Sosyal okuma çoğunlukla zamanında ve doğru gidiyorsa aktarım yerine üretim ve geçmişi öne alırım. |
| 1. Kanal ve tekrar maliyeti | Önce yalnız girdi etiketini düzelt. Ayrı kolda yalnız aynı etkili çaba ve değişmemiş içerik için yenilemeyi ayır. | Yeni araç gecikmesi, kötü düzeltme veya daha çok yanlış ilk cümle çıkarsa değişikliği ayırıp geri al. |
| 2. Beklenti ve zamanlama | Aynı ham söz ve geçmişte mevcut yol, zamanında okuma ama beklenti yok, aynı okuma ile doğru olduğu kontrol edilmiş beklenti, modelin kendi beklentisi. Çaba, üslup ve araçlar aynı. | İnsan denetimli beklenti bile doğallığı artırmıyorsa bu alanı büyütme. Yalnız denetimli olan yarıyorsa asıl sorun okumanın kalitesi. |
| 3. Araçlı taslak | Aynı girdi ve görevde sohbet görünümü ile araç görünümünü, ardından tamponlamayı ayrı karşılaştır. Geçerli öneriyi tekrar kullanabilme ve ilk doğru işlem süresini izle. | Sohbet kazancı uğruna iş başlaması yavaşlıyor, araç kaçıyor veya yanlış başarı sözü artıyorsa tek görünümü genelleme. |
| 4. Geçmiş ve dönüş | Aynı olguları koruyup önceki Lucy yanıtının üslubunu değiştir. Ayrı deneyde aynı kanıtı kısa sonuç ve tam araç geçmişiyle sun. Eski alıntı ile gerçek işlemi ayrı doğrula. | Geçmiş farkı sonuç vermiyorsa hatırayı budama. Kısa sonuç ayrıntı kaybettiriyorsa kanıta erişimi düzelt. |
| 5. Muhakeme | Aynı doğrulanmış girdide çaba ve alıntı biçimini ayrı ayrı karşılaştır. Dış konuşan, iç alıntı, sahiplik, düzeltme, belirsizlik ve gerçek işlem karşıtları. | Doğru kanıta rağmen aynı hata tekrarlanırsa model veya çıkarım tasarımı öncelik kazanır. |
| 6. Günlük kabul | Aynı oturumda sohbet, araştırma, görünür zararsız PC işi, araya başka konu, hedef düzeltmesi, durma ve geri dönüş. | Tek bir ciddi yetki veya yanlış etki hatası bile ortalama üslup puanıyla kapatılamaz. |

**Değerlendirme düzeni.** Eski örnekler gerileme kontrolünde kalsın. Yeni konular ve başka kelimelerle, açıkça yardım isteyen ile yalnız paylaşan, ayrıntı isteyen ile tercih soran, üçüncü kişiye seslenen ile konu değiştiren çiftler kullan. Bir grubun geçmişini sabitleyip doğrudan etkiyi, diğerinde gerçek yanıtların sonraki tura taşınmasıyla birikimi gözle. Sıra ve sürüm adını gizle, aynı koşulu tekrarla, gerçek kullanıcı tercihini ayrı kaydet. Kullanıcıdan kurtarma isteme ile gerekli netleştirmeyi ayır. Örneklem küçükse ham sayıları ver. Medyan ve yüksek gecikme yüzdeliklerini yeterli olay olduğunda aynı giriş sınıfı içinde raporla. Belirsizliği tur yerine senaryo düzeyinde değerlendir.

**Başarı ölçüsü** ilk doğru ve faydalı cümleye kadar süre, ilk gerçek ses, tamamlanma, cümleler arası boşluk, yanlış veya kaçırılmış muhatap, gereksiz öğüt, anlamsal tekrar, özgün katkı, istenen ayrıntı, yanlış sahiplik ve işlem iddiası, düzeltmeden kalan eski bilgi, hedefin bağımsız doğrulanması, boşa giden çağrı/sentez, maliyet ve insan müdahalesi. İlk taslak ve son yanıt ayrı puanlanmalı. Aynı sürede daha az doğru cevap veya daha hızlı fakat kurtarma isteyen iş kazanç değildir.

**Önerdiğim karar** ilk uygulama paketini tur kanıtı, doğru kanal bilgisi ve gerçek sağlayıcı ayarıyla sınırlı tutmak. Bunlar doğrulandıktan sonra sosyal okumanın zamanlaması ile araçlı ilk taslağı ayrı deneylerde ele almak. Yeni yönerge serisi, sürekli hakem, model değişimi ve büyük yeniden yazım şimdilik beklesin. Araştırma burada tamamlandı. Kullanıcıyla değerlendirme yapılmadan uygulama, canlı deney, mikrofon veya yeniden başlatma yok.
