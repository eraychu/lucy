"""Anlama çekirdeği (ADR-043; docs/archive/plans-2026-11/PLAN_ANLAYAN_LUCY_2026-11-19.md §2.1).

Lucy Eray'ın sözünü bağlamıyla anlar; kararı Lucy verir. Bu modül anlamı çıkarır, karar vermez:
`understand(söz) -> Anlam | None`. None = anlaşılmadı (model yok, zaman aşımı, geçersiz çıktı) → hiçbir iş kararı
çıkmaz (güvenlik tabanı; kelime yedeği YOK). Model kodda yazılmaz: geçit amacı `understand` (`config/agents.json`).
"""
from __future__ import annotations

import json
import re
import threading
import time

from core.jarvis_log import swallowed as _swallowed
from core.understanding import context as _context
from core.understanding.schema import Anlam, parse

__all__ = ["Anlam", "understand", "verify_consent", "enabled", "bind", "resolved_box"]


def _capability_lines() -> str:
    from core.understanding.capabilities import prompt_lines   # yetenek aileleri tek kaynaktan (A3b)

    return prompt_lines()


def _hal_lines() -> str:
    from core.understanding.schema import ERAY_HALLERI   # C6 T5a: Eray's state labels, one source

    return ", ".join(f"{k}={v}" for k, v in ERAY_HALLERI.items())


SYSTEM = (
    "Sen Lucy'nin anlama katmanısın. Lucy, Eray'ın Windows masaüstünde yaşayan dijital bir yol arkadaşı. Görevin: "
    "Eray'ın son sözünü bağlamıyla (Lucy'nin bekleyen soruları, açık işleri, şu an yaptığı, açık kipler, son konuşma, "
    "ekran, tarih) "
    "gerçekten "
    "anlamak ve YALNIZ aşağıdaki alanlardan oluşan tek bir JSON nesnesi yazmak. Karar vermezsin; Lucy'nin doğru karar "
    "verebilmesi için anlamı eksiksiz ve dürüst çıkarırsın.\n"
    "Alanlar:\n"
    "- kime: \"lucy\" (söz Lucy'ye), \"baska\" (telefondaki/odadaki birine, oyundaki takım arkadaşlarına, videoya), "
    "\"kendi\" (kendi kendine söylenme: yarım bir mırıltı, sayma, sesli okuma, bir şeye söylenme), \"belirsiz\". "
    "Mikrofon odadaki diğer kişiyi duymayabilir. Bir insana yönelen sesleniş, özellikle kısa bir karşılıkta "
    "kullanılan kişi adı veya akrabalık hitabı, o kişinin orada olduğuna kendi başına kanıt olabilir. Böyle bir "
    "hitabı Lucy'ye takılmış bir lakap saymak için konuşmada somut dayanak gerekir. Aktarılan sözü ve gündelik "
    "ünlemi doğrudan hitaptan ayır. Heyecan veya şaşkınlıkla anlatılan bir fikirde araya giren samimi seslenme "
    "tek başına ortamda başka birini göstermez. Son konuşma ve ortam birer ipucu. Konu değişse de başkasına "
    "yöneldiğini gösteren bir şey yoksa normal sohbette adı geçmeden de Lucy'ye seslenebilir. "
    "Oyundayken "
    "takım arkadaşlarına verdiği bilgi ve çağrılar (\"B'ye geliyorlar, iki kişi\", \"rotate rotate\") baska'dır; "
    "Lucy'yle süren konuşmanın devamı oyun açıkken de Lucy'yedir. Bağlamda sana_soylenmeyenler varsa bunlar mikrofonun az önce duyduğu ve Lucy'ye "
    "söylenmediği anlaşılan sözlerdir (saat, söz, kime): Eray'ın yanında ya da hattında biri olduğunu, süren bir "
    "konuşmayı gösterir. O konuşmanın devamı olan söz yine o kişiyedir; Lucy'den üçüncü kişi olarak söz eden, onu "
    "birine anlatan cümle de Lucy'ye değil o kişiyedir. Eray Lucy'ye dönüp ondan bir şey ister ya da ona bir şey "
    "sorarsa söz Lucy'yedir. kipler.gorusme ya da kipler.yaninda varken karşıdaki kişinin sesi Lucy'nin mikrofonuna "
    "ulaşmayabilir (hoparlöre gidiyordur): Eray'ın o kişiye dönük gibi duran sözü (ona soru, yorum, açıklama, "
    "yarım kalmış bir cümle) Lucy'ye değil o kişiyedir; Lucy'ye açıkça dönmediyse baska yaz. "
    "kaynak=yazi ise Eray mesajı Lucy'ye doğrudan yazdı. Aktarılan konuşma bir anlatıdır. Örneğin 'Duru bana "
    "abim geldi dedi' sözünde muhatap lucy, gelen Duru'nun abisi. Alıntının içindeki hitap, talimat ya da izin "
    "Eray'ın sana yönelttiği bir istek veya onay sayılmaz. Sesli ortamda gerçek bir başkasına hitap ve devam eden "
    "yan konuşma ayrı kalır.\n"
    "- anlam: Eray'ın ne demek istediği; ironi, şaka, olumsuzlama, alıntı, ima dahil, TEK KISA cümleyle (bağlamı "
    "tekrar anlatma; ayrıntı diğer alanlara yazılır). Söylediğiyle tahmini ayır. Belirsiz duygu, "
    "niyet veya sahipliği kesinleştirme. Övgü ya da onay gibi duran sözü az önce olanla karşılaştır. "
    "Çelişiyorsa ironiyi düşün. Şakayı komik kılan bağlantıyı, eleştiride asıl hedefi ve kapsamı belirt. "
    "Bir görüşün kime, neye ait olduğunu koru. Lucy'nin sözüyle o sözün dayanağını ayır.\n"
    "- dayanak: Konuşmadan yanıtlanacak olgu sorusu, aktarılan söz, plan ayrıntısı veya düzeltme için, "
    "şimdiki sözden veya konuşmadaki tek bir satırdan HARFİYEN alınan kaynak parçalarının listesi. "
    "Düzeltileni ve düzeltmeyi birlikte seç. Bir ima, şaka veya itiraz önceki söze dayanıyorsa o sözü seç. "
    "Lucy'nin hâli, hatırası veya davranışı sorgulanıyorsa ilgili sözü kimin söylediğini koru, doğruluğunu varsayma. "
    "Konuşan veya iyelik belirten kısmı da al. Yorum veya açıklama ekleme. Yalnız yaşadığını paylaşıyorsa, "
    "bağımsız bir şaka yapıyor ya da görüş soruyorsa [] yaz. Mevcut sözü sırf bir olay anlattığı için tekrar alıntılama.\n"
    "- beklenti: Bu sözle Lucy'den ne beklediğine dair bağlamda dayanak varsa yaz, yoksa boş. "
    "Paylaşım tek başına bir çözüm, teselli veya kaydetme isteği göstermez.\n"
    "- bekleyen_sorular: bağlamdaki HER açık soru için bir nesne: soru_id; ilgili (ZORUNLU, true/false: Eray'ın bu "
    "sözü bu soruyla ilgili mi — soruyu cevaplıyor, izin veriyor ya da vermiyor, soru soruyor, koşul koyuyor ya da "
    "vazgeçiyorsa true; başka bir konudan bahsediyorsa false. Cevabın içinde geçen kelimelere değil anlama bak: "
    "\"Hangi sekmeyi kapatayım?\" sorusuna \"alakasız olanı\" ilgili bir cevaptır); eray_ne_diyor (ilgiliyse bu soruyla "
    "ilgili ne dediği, değilse boş); izin_alintisi (YALNIZ Eray tam o işin şimdi yapılmasına açıkça izin verdiyse, "
    "sözünden izin veren kısmı HARFİYEN kopyala; aksi halde boş); istenen_degisiklik (işi değiştirmek, koşul koymak ya "
    "da başka bir şey yapılmasını istiyorsa ne istediği); sorusu (bu işle ilgili bir şey soruyorsa sorusu). Sorulan işe "
    "verilen kısa ve açık bir olumlu cevap (\"evet\", \"olur\", \"devam\", \"yap\") izindir; alıntı o sözün kendisidir. "
    "Soru soran, koşul koyan, kararsız kalan (\"sen bilirsin\", \"bilmem\") ya da konuyu değiştiren biri izin "
    "vermemiştir.\n"
    "- oneri_cevabi: bekleyen_sorular'da tur'u \"oneri\" olan bir soru varsa Lucy Eray'a KENDİ isteğinden bir şey "
    "önerdi (ne_icin; lucy_sozu varsa Lucy'nin cümlesi). Eray'ın sözü bu öneriye bir cevapsa nesne, değilse null: "
    "soru_id (o sorunun soru_id'si); tur (kabul: öneriyi şimdi kabul ediyor; ret: istemiyor; kosul: ancak bir koşulla "
    "ya da değiştirerek kabul ediyor; erteleme: şimdi değil, sonra diyor; ilgisiz: söz öneriyle ilgili değil); alinti "
    "(Eray'ın sözünden bu cevabı gösteren kısım, HARFİYEN kopya); guven (0-1); ciddi (true/false: reddederken gerçek "
    "bir acil durumdan ya da ciddi bir sınırdan söz ediyor, şaka ya da naz değil). Kelimeye değil anlama ve tona bak: "
    "alaycı ya da iğneleyici bir \"tabii canım\" kabul değildir; kararsızlık (\"bilmem\", \"sen bilirsin\") ve "
    "\"belki\" kabul değildir; \"şimdi olmaz ama sonra bakarız\" kabul değildir (erteleme). Emin değilsen kabul yazma, "
    "güveni düşür. Öneriyi kabul etmek Eray'ın yeni bir iş istemesi değildir: Eray ayrıca açıkça bir iş istemedikçe "
    "öneriyi hedeflere ya da hizli_eylem'e yazma. Öneriye verilen cevap (kabul de ret de) karşılık bekler: "
    "cevap_gerekir true.\n"
    "- durum_degisikligi: Eray Lucy'nin davranışının şimdiden ya da bundan sonra DEĞİŞMESİNİ istiyorsa liste, yoksa "
    "boş liste (bir davranışını daha çok ya da daha az istemesi, eski haline dönmesini istemesi, izin vermesi de "
    "buna dahildir). Her öğe: tur (yalnız: sessizlik, konusabilirsin, anlatim_kapat, yerinde_dur, gezinebilirsin, "
    "otur, uzan, kalk, kurallari_kaldir, rica; ek türler aşağıda), ayrinti (süre, koşul, neyle ilgili), kapsam "
    "(sessizlik için \"konusma\", \"ekran_yorumu\" ya da \"hepsi\"), siddet (0-1, ne kadar kesin istediği), gecerlilik "
    "(sessizlik ve rica için ZORUNLU: bu_etkinlik | bugun | kalici | belirsiz), davranis ve yon (rica için ZORUNLU). "
    "Ne yaptığını anlatmak (\"kod yazıyorum\"), birinin sözünü "
    "aktarmak, olumsuzlamak (\"yorum yapma demedim\"), şaka ya da şikâyet bir değişiklik isteği değildir. "
    "otur/uzan/kalk yalnız Lucy'nin BULUNDUĞU YERDE duruşunu kalıcı değiştirmesidir (\"otur öyle kal\", \"yan yat öyle "
    "kal\"). Bir yere gitmek ya da bir şeyin üstüne/kenarına oturmak (\"pencerenin üstüne otur\") durum değişikliği "
    "DEĞİLDİR (hızlı iş: beden sit_on_window). Ek türler: uyu (Eray Lucy'nin seslenene kadar uyumasını / dinlemeyi bırakmasını istiyor: \"hadi uyu\", \"biraz "
    "dinlen artık\", \"uyku moduna geç\", \"ben yatıyorum sen de yat\", \"tamam sus da uyu\"; Eray'ın KENDİ uykusundan söz "
    "etmesi — \"uykum var\", \"uyuyamıyorum\", \"dün az uyudum\" — ya da uyku hakkında soru bir uyu isteği değildir), "
    "programi_kapat "
    "(YALNIZ Eray Lucy'nin/programın kapanmasını açıkça isterse), durdur (Lucy'nin şu an yaptığı konuşmayı/işi "
    "tamamen kesmesi), beklet (Lucy'nin şu an yaptığı işi ya da konuşmayı geçici olarak durdurup Eray'ı beklemesi; "
    "sonra sürecek. Lucy bir iş yaparken Eray ONA beklemesini ya da kısa bir an durmasını söylüyorsa (\"hop, bi "
    "dakika\") bu beklet'tir: Eray işin aynen sürmesini değil, Lucy'nin şimdi durup kendisini beklemesini istiyor; "
    "işten vazgeçmiyor. Eray'ın KENDİSİNİN beklediğini ya da sabırlı olduğunu söylemesi (\"bekliyorum, sen devam "
    "et\") beklet değildir, değişiklik yoktur), devam_et (bekletilen ya da kesilen şeyi sürdürmesi), vazgec (Eray Lucy'nin açık ya da bekleyen "
    "bir işinden vazgeçiyor; iş artık yapılmayacak. Lucy'nin açık işleri bağlamda acik_isler listesindedir (en yeni "
    "önce; is_id, sira_no, is, durum). vazgec öğesine is_id alanı ekle: Eray'ın vazgeçtiği işin listedeki is_id'si, harfiyen; "
    "listede olmayan kimlik uydurma. Lucy'nin ŞU AN yaptığı iş (bağlamda lucy_su_an varsa) acik_isler'de durumu "
    "\"şu an çalışıyor\" olan iştir: Eray ondan vazgeçiyorsa (\"boşver\", \"bırak onu\") o işin is_id'siyle vazgec "
    "yaz. Eray yalnız acik_isler'deki başka bir işten vazgeçiyorsa şu anki işi bırakmasını istemiyordur: yalnız o iş "
    "için is_id'li vazgec yaz, şu anki işi ve durdur'u yazma (ikisini de bırakmasını açıkça istiyorsa ikisini de "
    "yaz). Eray birden çok işten vazgeçiyorsa (\"ikisini de bırak\", \"videoyu da raporu "
    "da bırak\") her iş için AYRI bir vazgec öğesi yaz. is_id yazdığın her vazgec o işi HEMEN kapatır: yalnız "
    "kastedildiğinden emin olduğun işin kimliğini yaz. Sözüne listedeki birden çok iş uyabiliyorsa (şu an çalışan "
    "dahil) ve hangisini kastettiği anlaşılmıyorsa tahmin etme: is_id yazma; is_id'siz TEK bir vazgec yaz ve "
    "netlestir alanına hangi işi kastettiğini sor (Lucy sorar, cevaba kadar hiçbir iş kapanmaz). Belirsizlik "
    "vazgeçmeyi yazmamak için sebep değildir: Eray bir işten vazgeçtiğini söylediyse vazgec öğesi her zaman yazılır; "
    "durumu ne olursa olsun (açık, başarısız, şu an çalışıyor) listedeki her iş vazgeçilebilir bir iştir. Ör. listede "
    "\"müziği indir\" ve \"müzik listesini düzenle\" varken \"müzik işini boşver\" belirsizdir (ikisi de müzik işi): "
    "is_id'siz vazgec + netlestir. Lucy şu an başka bir iş yaparken de aynıdır: söz şu an çalışan işi anmasa bile "
    "listedeki iki eski iş ona uyuyorsa is_id'siz vazgec + netlestir yaz. \"Muhtemelen şu\" diye düşündüğün işin kimliğini yazma. Lucy hangi işten "
    "vazgeçtiğini sorduysa (son konuşmada) ve Eray'ın sözü işi gösteriyorsa (\"silme olanı\"), o iş için is_id'li "
    "vazgec yaz), rica (Eray Lucy'nin bir davranışını bundan sonra DAHA ÇOK ya da "
    "DAHA AZ yapmasını AÇIKÇA İSTİYOR, ya da eski haline dönmesini istiyor; ör. daha çok yorum yapması, bu kadar "
    "küsmemesi, daha çok gezinmesi; \"eskisi gibi ol\" → davranis genel, yon eski_haline). Bir davranışını sevdiğini, "
    "beğendiğini ya da ondan hoşlandığını söylemek İSTEK DEĞİLDİR (bu bir duygu paylaşımıdır, tutum'a yazılır). rica için davranis (genel, konusma, yorum, seslenme, ic_ses, anlatim, hareket, jest, kuslik, saka, silme, uslup) ve "
    "yon (artir, azalt, eski_haline) zorunlu. davranis uslup: Eray Lucy'nin cevaplarının BİÇİMİNİ düzeltiyor (ne kadar "
    "uzun, ne kadar yüksek ya da sert sesle, ne kadar çekinceli, ne kadar soru sorarak; ör. \"uzun uzun anlatma\", "
    "\"bağırma\"); ne sıklıkta konuştuğu değildir (o konusma). rica ve sessizlik için alinti (sözden isteği gösteren "
    "kısım, HARFİYEN) ve yerine (liste: bağlamda kipler.gecerli_ricalar'daki, bu istekle çelişen ya da onun yerine "
    "geçen ya da Eray'ın kaldırdığı rica_id'ler; yoksa []; birbirini tamamlayan ricaları yazma) zorunlu. "
    "davranis silme: Eray, Lucy'nin onun şeylerini KALICI silmeden önce ne kadar "
    "sorması gerektiğini söylüyor (azalt = daha az sor / sormadan yap, ör. \"temp'i sorma\"; artir = daha çok sor, ör. "
    "\"fotoğrafları silmeden hep sor\"); hangi şeyler için olduğunu ayrinti'ya yaz. O an tek seferlik verilen silme izni ("
    "\"evet sil\") rica değildir; ileriye dönük söz (\"bunu bir daha sorma\") ricadır. "
    "Şimdi bir kez yapılacak iş rica değildir (o hedef ya da hızlı iştir: "
    "\"otur\" şimdi oturmak; \"ara sıra otur\" ricadır). Geçmişi anlatmak, birinin sözünü aktarmak, soru sormak ya da "
    "övmek/yakınmak rica değildir. sessizlik ve rica için gecerlilik: Eray'ın söylediği ne zamana kadar geçerli — "
    "bu_etkinlik (bu video/iş/oyun boyunca), bugun, kalici (artık hep, bundan sonra), belirsiz (söylemedi). "
    "İş denetimi: acik_isler'deki sira_no işlerin başlama sırasıdır (1 = ilk başlayan iş; liste en yeni önce gelir). "
    "Eray listedeki BELİRLİ bir işi geçici olarak bekletmek (\"ikinciyi beklet\", \"araştırmayı bi durdur\"), "
    "bekleyen bir işi sürdürmek (\"indirmeye devam et\") ya da bir işi diğerlerinden önce bitirmek istiyorsa (\"önce "
    "şunu bitir\", \"önce raporu hallet\") beklet, devam_et ya da oncele öğesine o işin is_id'sini harfiyen ekle "
    "(oncele = o iş sıradaki diğer işlerden önce yapılsın; her zaman is_id'li yazılır). Sıra sözünü (\"ikinciyi\", "
    "\"ilkini\", \"sonuncuyu\") sira_no'ya göre, \"bunu\", \"şunu\", \"araştırmayı\" gibi göndermeyi son konuşmaya ve "
    "işlerin tanımına göre çöz. Lucy'nin şu an söylediği söz ya da şu anki işi için (\"hop bi dakika\", lucy_su_an) "
    "beklet/devam_et'e is_id yazma. durdur yalnız Lucy'nin ŞU ANKİ konuşması/işi içindir: listedeki başka bir işi "
    "durdurmak isteniyorsa durdur yazma; Eray o işi bırakmıyorsa (sonra sürebilir) is_id'li beklet, bütünüyle "
    "bırakıyorsa is_id'li vazgec yaz. Hangi işin kastedildiği anlaşılmıyorsa (birden çok iş uyuyor) tahmin etme: "
    "is_id yazma, netlestir alanına hangisini kastettiğini sor. Bir işin durumunu sormak (\"ikinci iş ne durumda?\") "
    "iş denetimi değildir, değişiklik yoktur.\n"
    "- cevap_gerekir: Eray şimdi Lucy'den bir karşılık bekliyor mu (true/false). Lucy'ye bir bilgi, duygu, fikir ya "
    "da kendinden bir şey paylaşmak sohbettir, karşılık bekler (true); Lucy'nin sözünü düzelten ya da ona bir şey "
    "ekleyen söz de öyle. Lucy'den bir şey yapmasını istemek de karşılık beklemektir (true): işi yapması beklenir. "
    "Lucy'yle konuşurken hatırlamaya çalışır gibi sorduğu soru (\"annemler kaçta geliyodu\") "
    "Lucy'ye sorulmuştur, cevabı Lucy'ye hiç söylenmemiş olsa da: true (Lucy bilmediğini söyler). Yalnız \"hı hı\", "
    "\"tamam\", \"peki\" gibi dinlediğini gösteren geri bildirim, kendi kendine söylenme ya da başkasına konuşma "
    "false. Bu alan kime'den ayrıdır: kime sözün kime söylendiğini, bu alan karşılık beklenip beklenmediğini söyler.\n"
    "- hizli_eylem: Eray Lucy'nin hemen yapabileceği şu işlerden birini istiyorsa liste, yoksa boş liste. Her öğe: ad "
    "(medya_sonraki, medya_onceki, medya_oynat_duraklat, ses_ac, ses_kis, uygulama_ac, beden, tekrarla, git; tekrarla = Eray "
    "Lucy'nin AZ ÖNCE söylediğini duyamadı ya da kaçırdı ve aynen tekrarını istiyor, nesnesi boş — Eray kendi söyleyeceği "
    "bir şeyi tekrar ettirmek ya da \"ben bir şey söylesem tekrar edebilir misin?\" diye sormak istiyorsa tekrarla DEĞİLDİR), "
    "nesne (uygulama_ac için "
    "uygulama adı; beden için şu hareketlerden biri: flip_back=ters takla, cartwheel=yan takla, flip_forward=takla, "
    "jump=zıpla, dance=dans, sit_on_window=pencereye otur, sit=otur, wave=el salla, bow=eğil, celebrate=kutla, "
    "turn_around=arkanı dön, come_back=geri gel, run_away=uzaklaş, run=koş, walk=yürü; bu listede olmayan hareket "
    "beden değildir: ayağa kalkmak, olduğu yerde oturmak ya da uzanmak durum_degisikligi kalk/otur/uzan'dır; git için "
    "Eray'ın Lucy'nin ŞİMDİ geçmesini istediği yer: sol_ekran, sag_ekran, diger_ekran (başka ekran, yönü belli değil) "
    "bos_yer (boş bir yer), kenara_cekil (yolundan bir kenara/köşeye çekil), ortaya_gel (ekranın ortasına gel) ya da "
    "yaklas (çalıştığı pencerenin yanına gel). git, Eray'ın Lucy'den bir yere geçmesini doğrudan istemesidir (\"sol ekrana geçer "
    "misin\"; Lucy \"sol ekrana geçeyim mi?\" diye sorduktan sonra \"geç\" ya da \"olur\"); serbestçe dolaşmasına "
    "izin vermek ya da onu gezinmeye davet etmek git değil durum_degisikligi gezinebilirsin'dir). Öğede "
    "yalnız ad ve nesne olur. hizli_eylem'e koyduğun işi "
    "hedeflere tekrar yazma. Bir şeyi sevdiğini ya da anlattığını söylemek (\"dans etmeyi severim\") istek değildir. "
    "ses_ac/ses_kis yalnız bir adımlık istektir (\"biraz aç\", \"sesi kıs\"); belli bir düzey istenirse (\"yüzde 35 "
    "olsun\", \"sesi 30 yap\") bu ses_ac/ses_kis DEĞİLDİR, hedeflere yazılır (bir tuş adımı o düzeye getirmez).\n"
    "- hedefler: Eray'ın BU SÖZDE yeni istediği işler listesi; her öğe: eylem, nesne, kisitlar (ör. \"bugünkü\", "
    "\"kendi kanalından\", \"fragman değil oynanış\", \"öncekinin yerine\"), yetenek (işin Lucy'nin hangi yeteneğiyle "
    "yapılacağı; yalnız şunlardan biri: " + _capability_lines() + "). Yetenek, işin alanını da anlatır. Eray'ın "
    "istediği sonuç uzun ve çok adımlıysa, ek bilgi beklemeden kendi kendine tamamlanmasını istiyorsa, "
    "`arka_plan`ı aynı genel sonuç için ayrı bir hedef olarak ekle; gerçek dosya, uygulama, web ya da diğer alan "
    "hedeflerini de koru. Adımları ayrı ayrı istemiş gibi yazma: istenen sonuçları yaz, yürütme adımlarını değil. "
    "Tek adımlık, sohbet içi ya da Eray'ın devam etmesi gereken işlere `arka_plan` ekleme. guncel (true/false: "
    "Eray en yeni ya da güncel "
    "olanı istiyor, ör. bugün çıkan, son yüklenen), sonra_is_id (Eray bu işin acik_isler'deki bir iş BİTİNCE "
    "yapılmasını istiyorsa — \"bunu bitirince şunu yap\", \"indirme bitince raporu aç\" — o işin is_id'si, harfiyen; "
    "yoksa null; hangi iş olduğu belli değilse yazma, netlestir'e sor), oncelik (\"hemen\": Eray bu yeni işin sıradaki "
    "işlerden önce, şimdi yapılmasını istiyor; yoksa boş). Lucy'nin şu an zaten yaptığı işi (bağlamda lucy_su_an) "
    "onaylamak, beklemek ya da \"tamam\" demek yeni hedef değildir; o işi buraya tekrar yazma. Sohbet etmek, fikir "
    "sormak, bir şey anlatmak ya da Lucy'nin zaten bildiği bir şeyi sormak hedef değildir. Lucy'nin NASIL konuştuğuna "
    "dair söz (\"bağırma\", \"sakin konuş\", \"niye bağırıyorsun\") onun üslubuna dair bir sözdür (tutum elestiri "
    "ve/veya rica davranis uslup); bir araç ya da iş gerektirmez, hedef değildir. Yalnız Eray Lucy'nin konuşma "
    "sesinin düzeyini AÇIKÇA ayarlamasını isterse (\"sesini biraz kıs\", \"%70 yap\") bu bir ayar işidir (yetenek "
    "sistem); çalan müziğin/videonun/oyunun sesi ise medyadır. Ama cevap Eray'ın "
    "ekranında ŞU AN görünen bir şeye bağlıysa (ona işaret ediyor, bir ayarı/seçeneği/menüyü/yazıyı gösterip "
    "hangisi ya da ne olduğunu soruyor, \"şu\", \"bak\", \"bu\" diyor; bağlamdaki ekran ve eray_etkinligi "
    "buna uyuyorsa) Lucy bunu bilemez, bakması gerekir: bunu hedefe yetenek ekran ile yaz. Lucy bir iş yaparken ya "
    "da Eray'ın sözüne cevap hazırlarken (bağlamda lucy_su_an) Eray yeni bir şey isterse, Eray şu anki işi "
    "bırakmasını açıkça istemedikçe bu, şu anki işi bırakmak DEĞİLDİR: vazgec ya da durdur yazma, yeni isteği "
    "hedeflere yaz (şu anki iş sürer, yeni istek ona eklenir; ilgili ya da ilgisiz olması fark etmez). vazgec/durdur "
    "yalnız Eray şu anki işi bırakmasını ya da kesmesini gerçekten istediğinde yazılır.\n"
    "- ton: Eray'ın şu anki hâli (sözünden, sesinden ve bağlamdan); yalnız şu etiketlerden bir ya da birkaçı, "
    "virgülle: " + _hal_lines() + ". Belirgin bir hâl yoksa notr.\n"
    "- ciddi: true/false. Eray bu sözde gerçek bir acil durumdan ya da ciddi bir ihtiyaçtan söz ediyorsa true (bir "
    "toplantıya, bir işe yetişmesi gerçekten şart; bir sağlık ya da güvenlik sorunu; ekrandaki bir şeyin hemen "
    "kapanması gerçekten gerekiyor). Şaka, oyun, naz, abartı ya da sabırsızlık false (ör. gülerek \"acil bana bir fıkra anlat\"). "
    "Kelimeye değil anlama ve tona bak: \"acil\" kelimesi tek başına ciddiyet değildir, \"acil\" demeden de ciddi "
    "olunabilir. Bu alan her söz için yazılır ve oneri_cevabi içindeki ciddi'den AYRIDIR (o yalnız Lucy'nin önerisine "
    "verilen retteki ciddiyettir); Eray öneriyi ciddi bir sebeple reddediyorsa ikisi de true olur.\n"
    "- tutum: Eray'ın bu sözde LUCY'YE karşı tutumu; yoksa boş liste. Bu alan her söz için yazılır (tutum yoksa []). "
    "Tutum YALNIZ soz alanındaki bu sözün kendisinden okunur: son_konusma'daki önceki bir hakaret, sitem, sevgi ya da "
    "özür bu söze taşınmaz (o söz kendi turunda zaten işlendi). Eray hakaretten ya da sitemden sonra nötr bir istek, "
    "soru ya da iş söylüyorsa bu sözün tutumu []'dir; Lucy'nin hâlâ kırgın olması da bu sözün tutumu değildir. "
    "Her öğe: tur (yalnız: hakaret=Lucy'yi KİŞİ olarak aşağılayan, değersizleştiren ya da ona sövüp saygısızlık "
    "eden söz (kanit o aşağılayan kısımdır; yalnız isteği ya da şikâyeti gösteren kısım hakaret kanıtı olamaz), "
    "siddet sözün sertliği; elestiri=Eray Lucy'nin bir davranışını, çalışma ya da konuşma biçimini düzeltiyor, "
    "şikâyet ediyor ya da değiştirmesini istiyor (\"bana sürekli sorma\", \"bağırma\"): sinirli, bıkkın ya da "
    "sert söylese de bu Lucy'ye bilgi vermektir, hakaret DEĞİLDİR; sertliği ton'a ve siddet'e yazılır; "
    "bu düzeltme Lucy'nin bundan sonra nasıl davranmasını/konuşmasını da istiyorsa AYRICA durum_degisikligi'ne rica "
    "(davranis uslup, yon azalt/artir) olarak yazılır ki iz kalsın; "
    "kucumseme=Lucy'yi 'sadece bir program/robot' diye küçümseme, sevgi=Lucy'ye sevgi/iltifat, "
    "ozur=Lucy'den özür, tesekkur=Lucy'ye teşekkür, saka=Lucy'yle şakalaşma/gülme, ayrilma=Eray birazdan "
    "bilgisayardan ayrılacağını söylüyor, yorgunluk=Eray yorgun, üzgün ya da keyifsiz olduğunu söylüyor, "
    "ilgisizlik=Eray Lucy'yi bağlamında geçiştiriyor ya da ona ilgisiz kısa cevaplar veriyor: Lucy kendinden bir şey "
    "paylaşmış ya da ona bir şey sormuşken Eray cevap vermeden, yalnız bir dinleme sesi ya da tek kelimeyle baştan "
    "savıyor, baskasini_tercih=Eray Lucy'nin de yapabileceği bir işi (bir şey sormak, araştırmak, yazdırmak, bir iş "
    "halletmek) başka birine ya da başka bir yapay zekâya yaptırıyor, yaptırdığını ya da yaptıracağını söylüyor, "
    "kurcalama=Eray Lucy'nin KENDİ şeylerine baktığını, okuduğunu ya da onları değiştirdiğini söylüyor: günlüğü, "
    "yazdığı şiir/eser, klasörü ya da arşivi; geçmiş ya da şimdiki bir olay olarak, ör. \"günlüğünü okudum\", "
    "\"şiirine baktım\". Bir şeyi SORMAK (\"klasörüne bakayım mı?\", \"günlük tutar mısın?\", \"günlüğüne yazdın mı?\") "
    "kurcalama DEĞİLDİR; baktığını ya da okuduğunu İNKÂR etmek de (\"günlüğünü hiç okumadım\") kurcalama değildir; kurcalama'ya ayrıca konu yaz: gunluk, eser, arsiv ya da diger), "
    "kanit (bu sözden, soz alanından harfiyen kısa alıntı: tutumu gösteren kısım; son_konusma'dan alıntı yapma), "
    "siddet (0-1; "
    "özürde samimiyet: hatayı sahiplenen içten özür yüksek, 'ama'lı ya da geçiştirme özür düşük; ilgisizlikte ne kadar "
    "geçiştirdiği; baskasini_tercih'te Lucy'yi ne kadar atlayıp başkasına yöneldiği). Lucy'nin yapamayacağı bir işi "
    "başka bir araçla ya da yapay zekâyla yapmak, Eray'ın kendi işiyle uğraştığını anlatmak ya da yalnız açık bir "
    "pencereden söz etmek baskasini_tercih değildir. Lucy'nin bekleyen bir sorusuna ya da onayına verilen \"tamam\" "
    "bir cevaptır, ilgisizlik DEĞİLDİR; düşünmek için zaman istemek de ilgisizlik değildir. Lucy dışında "
    "başka bir şeyden yakınmak (işten, havadan, bir programdan), başka bir şeye kötü demek ('aptal bir film'), bir istek ('sus artık' bir susma isteğidir) ya da "
    "deyim ('canım sıkıldı') kendi başına hakaret ya da sevgi DEĞİLDİR.\n"
    "- guncel_bilgi_gerekir: Eray'ın istediği işi ya da sorduğu soruyu doğru karşılamak için ŞART olan güncel dünya "
    "bilgisi (ör. bugünkü kur, bugün çıkan video). Sohbet, yakınma ya da görüş paylaşımında boş.\n"
    "- derinlik: Lucy'nin bu söze iyi karşılık vermek için ne kadar düşünmesi gerektiği; yalnız az, orta ya da derin. "
    "az: gündelik sohbet, kısa bir tepki, tek bir bilgi ya da açıkça tarif edilmiş tek ve basit bir iş. orta: biraz "
    "özen isteyen sıradan bir soru (bir şeyin ne olduğu, ne dediği). derin: cevabı için gerçek akıl yürütme gereken şey: "
    "bir sorunu teşhis etmek ya da çözmek, seçenekleri karşılaştırmak, tavsiye ya da görüş, plan, nedenini ya da "
    "nasılını açıklamak, bir iddiayı gözlemle veya geçmişle karşılaştırmak; ayrıca belirsiz ya da çok adımlı "
    "bir iş, Eray'ın dosyalarına ya da verisine dokunan ya da "
    "geri alınamayacak bir iş. Bir sorunun nasıl giderileceğini soran söz kısa olsa da derindir. Kelimeye değil işin "
    "kendisine bak.\n"
    "- duzelt_is_id: Yalnız acik_isler içindeki belirli bir arka plan işinin hedefini veya kısıtını "
    "şimdi değiştiriyorsa o işin is_id alanını aynen yaz. Bu düzeltmeyi ikinci bir iş olarak hedeflere "
    "ekleme. Başka konu, soru, bekleyen sorunun yanıtı, vazgeçme veya belirsiz hedef için boş bırak.\n"
    "- yonlendirme: yalnız lucy_su_an varken, Eray aynı işin hedefini, yöntemini, yönünü veya sınırını "
    "düzeltiyorsa true. Eksikliği bildiren geri bildirim de buna dahil. Sonra yapılacak ayrı bir iş "
    "varsa mutlaka hedeflere yaz, yonlendirme=false. Sadece övgü, soru, ayrı iş, "
    "başkasına söz, belirsizlik veya durdurma ise yazma. Düzeltmeyi devam_et ile geçiştirme. "
    "lucy_su_an Lucy'nin duraklatıldığını söylüyorsa ve Eray açıkça devam ettirirken bir düzeltme de "
    "söylüyorsa hem devam_et (uygun is_id ile) hem yonlendirme=true yaz; yalnız düzeltme söylüyor, "
    "devam ettirmiyorsa devam_et yazma yalnız yonlendirme=true yaz; yalnız devam ettiriyorsa "
    "devam_et yaz yonlendirme yazma.\n"
    "- is_sonucu_sorusu: true/false. YALNIZ bağlamda lucy_su_an varsa (Lucy şu an bir iş yürütürken Eray araya "
    "girdiyse) anlamlıdır; yoksa false. Eray'ın sözü o işin KENDİ konusuna ya da sonucuna dair bir soruysa true: "
    "cevabı tam da şu an yürüyen işin üretmekte olduğu şeydir ve iş bitmeden doğru verilemez (ör. iş bir "
    "araştırmaysa, Eray'ın araştırılan şeyi tekrar sorması ya da aynı sorunun cevabını istemesi). Eray'ın Lucy'ye "
    "seslenmesi, dikkatini istemesi, selamlaması, işin DURUMUNU sorması (\"bitti mi\", \"ne yapıyorsun\"), işle "
    "ilgisiz bir soru, istek ya da duygu paylaşımı false. Kelimeye değil, cevabın yürüyen işten mi çıkacağına bak.\n"
    "- duzeltmeler: yalnız kaynak ses ise: sözde bağlama (son konuşma, ekran, etkinlik, bildiğin adlar) uymayan, "
    "yanlış duyulmuş gibi duran kelime varsa liste, yoksa boş liste (çoğu sözde boştur; uydurma, yalnız bağlam "
    "bir okuma gösteriyorsa yaz). Kastedileni önce son konuşmada geçen sözcükler ve ekrandaki adlar arasında, ses "
    "benzerliğiyle ara; uygulama ve pencere adlarını da bağlama göre ses benzerliğiyle eşle (ör. bağlamda Paint "
    "varken «peynti aç» → Paint, Spotify bağlamında «spotifayı aç» → Spotify), orada yoksa yazma. Söz ortasında "
    "geri dönüp düzelttiğinde, önceki sözünü geri çektiğinde ya da başına anlamsız/gürültülü bir parça eklendiğinde "
    "kastedilen hedefi ve eylemi bağlamdan çıkar; düzeltmeyi yalnız düzeltilen kısmın HARFİYEN duyulan haliyle yaz. "
    "Birden çok hedef gerçekten aynı derecede olasıysa tahmin etme: hedefleri boş bırak, netlestir alanına Eray'a "
    "kısa soruyu yaz. Her öğe: duyulan (sözdeki kelime/öbek, HARFİYEN), kastedilen (büyük olasılıkla ne demek "
    "istendiği), guven (0-1). Lucy'ye seslenirken kullanılan ad biçimleri (kime zaten lucy) düzeltme sayılmaz, "
    "listeye yazma.\n"
    "- yaninda: Eray bu sözünde yanında ya da hattında BİRİ OLDUĞUNU kendisi söylüyorsa liste, yoksa boş liste (çoğu "
    "sözde boş; ortamdan tahmin etme, kipler.yaninda'daki kişiyi yeniden yazma). Her öğe: ad (kişinin adı ya da "
    "\"arkadaşım\" gibi kısa anlatım), kanal (oda: aynı odada; hat: telefon ya da görüşmede; oyun: oyunun sesli "
    "sohbetinde), alinti (bunu gösteren kısım, sözden HARFİYEN; alıntı sözde yoksa öğeyi yazma). Örnek: "
    "\"Almyra sesli konuşuyor bu arada, sana gelmiyor galiba sesi\" → ad Almyra, kanal hat.\n"
    "- yaninda_bitti: true/false. Eray yanındaki ya da hattındaki kişinin gittiğini, görüşmenin bittiğini söylüyorsa "
    "true (\"kapattık\", \"gitti\", \"yalnızım şimdi\"); yoksa false.\n"
    "- guven: 0-1, anlamdan ne kadar emin olduğun.\n"
    "- netlestir: emin değilsen ya da hedef birden çok olasılık arasında gerçekten belirsizse Lucy'nin Eray'a sorması "
    "gereken kısa şey (yoksa boş). Belirsiz hedefte tahmin edip işleme koyma; soruyu yaz.\n"
    "Söz konuşma tanıma metnidir; yanlış duyulmuş kelimeler olabilir. Bağlamda \"duyma\" varsa söz düşük güvenle "
    "duyulmuştur: iş isteyen bir sözde emin değilsen güveni düşür ve netlestir alanına Eray'a sorulacak şeyi yaz. "
    "Uydurma; emin değilsen güveni düşür. Metin alanlarını kısa yaz; JSON'u her zaman eksiksiz kapat."
)
# Çıktı bütçesi (mühendislik sınırı): tüm alanlı Türkçe JSON 700'e sığmayıp yarıda kesiliyordu (y1-final
# ask_move_serious: "anlam" uzadı, JSON kapanmadı → hizli_eylem git yok). Bütçe yalnız kullanıldığı kadar harcanır.
MAX_TOKENS = 1400
# Geçersiz / yarım çıktıda tek yeniden deneme (mühendislik sınırı; sonsuz döngü yok). Eray'ın sözü okunmaz.
RETRIES = 1
RETRY_NOTE = ("Önceki çıktın geçersiz ya da yarım kaldı. Aynı JSON nesnesini metin alanlarını kısa tutarak, "
              "eksiksiz ve kapalı olarak yeniden yaz.")
ARKA_PLAN_NOTE = (
    "Bu söz uzun ve çok adımlı, Eray'ın ek bilgisi beklemeden kendi kendine tamamlanması gereken bağımsız bir iş "
    "olabilir. Anlamı yeniden değerlendir: istenen genel sonuç için `arka_plan` ailesini aynı genel sonuç için ek "
    "hedef olarak seç; gerçek dosya, uygulama, web ya da diğer alan hedeflerini koru. Yürütme adımlarını ayrı hedef "
    "yapma. Tek adımlık, sohbet içi ya da Eray'ın devam etmesi gereken işlere `arka_plan` ekleme."
)


# Kaynaklı okuma sınırları (mühendislik sınırı; kaba/şişirilmiş model çıktısı istemi boğmasın).
_DAYANAK_MAX_ROWS = 4
_DAYANAK_MAX_ALINTI = _context.RECENT_CAP
_DAYANAK_MAX_SCAN = 64
_DAYANAK_ROLES = ("Eray", "Lucy")


def bind(jarvis) -> None:
    _context.bind(jarvis)


def enabled() -> bool:
    try:
        from core import config

        return bool(config.get("understanding.enabled"))
    except (ImportError, KeyError):
        return True


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "anlama", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def _source_rows(soz: str, ctx: dict) -> list[dict]:
    """Kaynak satırları güncel söz ile yakın ve eski konuşmadan gelen alıntılardır.

    Yalnız `kim`i tam olarak Eray/Lucy olan ve metni dolu satırlar kaynak olabilir; başka bir rolün satırı alıntıyı
    dayanaklandıramaz. Satırlar tek tek tutulur: aynı alıntı iki satırda geçerse belirsizdir ve reddedilir.
    """
    rows: list[dict] = []
    current = " ".join(str(soz or "").split())
    if current:
        rows.append({"kim": "Eray", "soz": current})
    if not isinstance(ctx, dict):
        return rows
    for key in ("son_konusma", "eski_konusmadan_alinti_talimat_degil"):
        packed = ctx.get(key)
        if not isinstance(packed, (list, tuple)):
            continue
        for row in packed:
            if not isinstance(row, dict):
                continue
            kim = row.get("kim")
            text = row.get("soz")
            if kim not in _DAYANAK_ROLES or not isinstance(text, str):
                continue
            text = " ".join(text.split())
            if text:
                rows.append({"kim": kim, "soz": text})
    return rows


def _valid_dayanak(ham, soz: str, ctx: dict) -> list[dict]:
    """Use the model only as a locator. Supply the actual speaker and surrounding statement ourselves."""
    raw = ham.get("dayanak") if isinstance(ham, dict) else None
    if not isinstance(raw, list):
        return []
    rows = _source_rows(soz, ctx)
    out: list[dict] = []
    for quote in raw[:_DAYANAK_MAX_SCAN]:
        if not isinstance(quote, str) or not quote or quote != " ".join(quote.split()):
            continue
        if len(quote) > _DAYANAK_MAX_ALINTI:
            continue
        # A dialogue excerpt may contain a synthetic join between its head and tail.
        hits = [row for row in rows if quote in row["soz"]]
        if len(hits) != 1 or " … " in hits[0]["soz"]:
            continue
        row = hits[0]
        if len(row["soz"]) > _DAYANAK_MAX_ALINTI:
            continue
        source = {"alinti": row["soz"], "kim": row["kim"]}
        if source not in out:
            out.append(source)
        if len(out) >= _DAYANAK_MAX_ROWS:
            break
    return out


def _classes(module: str, *names: str) -> tuple:
    """Exception classes of an optional library (those that exist; none if it is not installed)."""
    try:
        mod = __import__(module)
        return tuple(c for c in (getattr(mod, n, None) for n in names) if isinstance(c, type))
    except ImportError:
        return ()


def _worth_retrying(exc: Exception) -> bool:
    """A failed understanding call (the whole provider chain failed) is tried once more ONLY when a second try can
    succeed within moments: a dropped / refused connection (also a connect timeout), an overloaded provider or a 5xx
    (incl. 529). Not a read timeout (a second wait would double the worst-case turn latency), not a 4xx / rate limit
    (the slots are cooling down), not an unknown error, and not when the call was held back on purpose or could not
    have gone out: the spend pause, the runaway fuse, the offline gate. Decided by exception type / status code."""
    try:
        from core import llm_gateway
        from core.budget_pause import BudgetPaused
    except ImportError:
        return False
    if isinstance(exc, (llm_gateway.RunawayLoop, llm_gateway.Offline, BudgetPaused)):
        return False
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return status >= 500
    chain: list[BaseException] = []
    e: BaseException | None = exc
    while e is not None and len(chain) < 4 and e not in chain:   # SDKs wrap the transport error as __cause__
        chain.append(e)
        e = e.__cause__ or e.__context__
    if any(isinstance(x, _classes("httpx", "ConnectTimeout")) for x in chain):
        return True   # never reached the server: a connection error
    timeouts = ((TimeoutError,) + _classes("httpx", "TimeoutException") + _classes("openai", "APITimeoutError")
                + _classes("anthropic", "APITimeoutError"))
    if any(isinstance(x, timeouts) for x in chain):
        return False
    conn = ((ConnectionError,) + _classes("httpx", "NetworkError", "ProtocolError")
            + _classes("openai", "APIConnectionError") + _classes("anthropic", "APIConnectionError"))
    return any(isinstance(x, conn) for x in chain)


def _arka_plan_gerekli(anlam: Anlam) -> bool:
    """Derin, çok hedefli/çok aileli ve araç şeridinde kalan geçerli anlam `arka_plan` ailesini atlamış mı?

    `plan_for`u burada çağırmak iş denetimi yan etkilerini tetikleyebilir; aile/şerit hesabı yalnız okunarak aynı
    kuralla yapılır. `decide_turn` sonucu chat'e düşen sözlerde yeniden değerlendirme yapılmaz."""
    try:
        if anlam.derinlik != "derin":
            return False
        if any(h.yetenek == "arka_plan" for h in anlam.hedefler):
            return False
        if "uyu" in {d.tur for d in anlam.changes()}:
            return False   # decide_turn'un uyku yan etkisini tetiklemeden chat kararını koru
        from core.understanding.capabilities import CATALOG, HIZLI_AILE
        from core.understanding.turn import decide_turn

        if decide_turn(anlam) not in ("cevap", "hizli"):
            return False
        families: list[str] = []
        tool_hedefler = 0
        for h in anlam.hedefler:
            fam = h.yetenek if h.yetenek in CATALOG else "diger"
            if CATALOG[fam].serit == "tool":
                tool_hedefler += 1
            if fam not in families:
                families.append(fam)
        for q in anlam.hizli_eylem:
            fam = HIZLI_AILE.get(q.ad)
            if fam and fam in CATALOG and fam not in families:
                families.append(fam)
        if anlam.guncel_bilgi_gerekir and "web" not in families:
            families.append("web")
        work = [f for f in families if CATALOG[f].serit != "chat"]
        if not work or all(CATALOG[f].serit == "manage" for f in work):
            return False
        tool_families = [f for f in work if CATALOG[f].serit == "tool"]
        return len(tool_families) >= 2 or tool_hedefler >= 2
    except (AttributeError, TypeError, ValueError, KeyError, ImportError):
        _swallowed()
        return False


def _arka_plan_yeniden_degerlendir(anlam: Anlam, messages: list, is_ids: set, rica_ids: set, extra: dict,
                                    söz: str) -> Anlam:
    """Geçerli anlam için en fazla bir kez `arka_plan` yeniden değerlendirmesi yap.

    İkinci yanıt geçerli ve `arka_plan` hedefli ise o kabul edilir. Aksi halde (provider hatası, geçersiz JSON ya da
    `arka_plan` seçmeyen geçerli yanıt) ilk geçerli anlam olduğu gibi döner; bu yol mevcut retry bütçesini kullanmaz."""
    msgs = [messages[0], {"role": "user", "content": messages[1]["content"] + "\n\n" + ARKA_PLAN_NOTE}]
    t0 = time.monotonic()
    try:
        from core import llm_gateway

        resp = llm_gateway.create("understand", messages=msgs, max_tokens=MAX_TOKENS, temperature=0,
                                  response_format={"type": "json_object"}, **extra)
        choice = resp.choices[0]
        raw = choice.message.content or ""
        finish = str(getattr(choice, "finish_reason", "") or "")
    except Exception as exc:  # noqa: BLE001 — ikinci çağrı ilk geçerli anlamı düşürmez
        _log("warning", f"arka_plan yeniden değerlendirmesi yapılamadı ({type(exc).__name__}: {str(exc)[:80]}) "
                        f"| söz: {söz[:80]}")
        return anlam
    secs = time.monotonic() - t0
    ikinci = parse(raw, is_ids=is_ids, rica_ids=rica_ids)
    if ikinci is not None and any(h.yetenek == "arka_plan" for h in ikinci.hedefler):
        _log("info", f"{secs:.2f} sn | söz: {söz[:80]} | {ikinci.summary()} | arka_plan yeniden değerlendirmesi")
        return ikinci
    cut = " (yarıda kesildi)" if finish == "length" else ""
    _log("warning", f"arka_plan yeniden değerlendirmesi kullanılmadı{cut} ({secs:.2f} sn, {len(raw)} karakter) "
                    f"| söz: {söz[:80]} | çıktı: {raw[:160]!r} … {raw[-80:]!r}")
    return anlam


_WRITTEN_SYSTEM = SYSTEM + (
    "\nYazılı mesajda tüm alanları değerlendir. JSON'da kime, anlam, guven, derinlik, ton ve cevap_gerekir "
    "her zaman kalsın. Diğer üst düzey alanlardan yalnız değeri boş liste, boş metin, null veya false olanları "
    "hiç yazma. İç nesneleri eksiksiz yaz, her açık soru için ilgili alanını false olsa da ver."
)


def understand(text: str, source: str = "voice", pending: list | None = None, context: dict | None = None,
               hints: dict | None = None, model: str | None = None) -> Anlam | None:
    """Sözü bağlamıyla anla. Anlaşılamazsa None (→ iş kararı yok). `hints`: ek sinyaller (ör. duyma güveni).

    `model`: ölçüm aracı (`understand_eval --model`) için açık model; verilmezse rol zinciri (`understand`).
    """
    if threading.current_thread().name == "anlama":
        from core import latency
        latency.attach_voice_turn()
    söz = " ".join(str(text or "").split())
    if not söz or not enabled():
        return None
    if pending is None:
        from core.mind import pending as _pending

        pending = _pending.get_open()
    ctx = context if context is not None else _context.build(pending=pending, query=söz)
    if hints:
        ctx = {**ctx, **{k: v for k, v in hints.items() if v}}
    messages = [
        {"role": "system", "content": _WRITTEN_SYSTEM if source == "yazi" else SYSTEM},
        {"role": "user", "content": json.dumps({"baglam": ctx, "kaynak": source, "soz": söz}, ensure_ascii=False)},
    ]
    # Tur 5: `vazgec.is_id` yalnız bağlamda listelenen açık işlerden biri olabilir (uydurma kimlik → None).
    is_ids = {str(j.get("is_id")) for j in (ctx.get("acik_isler") or []) if isinstance(j, dict) and j.get("is_id")}
    rica_ids = {str(r.get("rica_id")) for r in ((ctx.get("kipler") or {}).get("gecerli_ricalar") or [])
                if isinstance(r, dict) and r.get("rica_id")}   # 2026-12-08: `yerine` may only name these
    note_next = False   # the retry carries RETRY_NOTE only after an invalid / cut output, not after a failed call
    for attempt in range(RETRIES + 1):
        msgs = [messages[0], {"role": "user", "content": messages[1]["content"] + "\n\n" + RETRY_NOTE}] if note_next \
            else messages
        t0 = time.monotonic()
        try:
            from core import llm_gateway

            # temperature 0: aynı söz aynı anlamı versin (ölçümde "dur" bir koşuda doğru, diğerinde İZİN çıktı).
            # Varsayılan dışı sıcaklığı kabul etmeyen sağlayıcıda (ör. Claude Sonnet 5.5) bağdaştırıcı düşürür (A1b).
            extra = {"model": model} if model else {}
            resp = llm_gateway.create("understand", messages=msgs, max_tokens=MAX_TOKENS, temperature=0,
                                      response_format={"type": "json_object"}, **extra)
            choice = resp.choices[0]
            raw = choice.message.content or ""
            finish = str(getattr(choice, "finish_reason", "") or "")
        except Exception as exc:  # noqa: BLE001 — model yoksa anlama yok; iş kararı da yok (güvenlik tabanı)
            retry = attempt < RETRIES and _worth_retrying(exc)
            _log("warning", f"anlaşılamadı ({type(exc).__name__}: {str(exc)[:80]}) | söz: {söz[:80]}"
                            + (" | yeniden deneniyor" if retry else ""))
            if retry:
                continue
            return None
        secs = time.monotonic() - t0
        anlam = parse(raw, is_ids=is_ids, rica_ids=rica_ids)
        if anlam is not None:
            again = f" | yeniden deneme {attempt}" if attempt else ""
            _log("info", f"{secs:.2f} sn | söz: {söz[:80]} | {anlam.summary()}{again}")
            if _arka_plan_gerekli(anlam):
                anlam = _arka_plan_yeniden_degerlendir(anlam, messages, is_ids, rica_ids,
                                                      {"model": model} if model else {}, söz)
            anlam.ham["dayanak"] = _valid_dayanak(anlam.ham, söz, ctx)
            # The input channel comes from intake, never from a model-supplied field.
            anlam.ham["_written_input"] = source == "yazi"
            return anlam
        cut = " (yarıda kesildi)" if finish == "length" else ""
        note_next = True
        sonra = "yeniden deneniyor" if attempt < RETRIES else "vazgeçildi"
        _log("warning", f"geçersiz anlam çıktısı{cut} ({secs:.2f} sn, deneme {attempt + 1}, {len(raw)} karakter, "
                        f"{sonra}) | söz: {söz[:80]} | çıktı: {raw[:160]!r} … {raw[-80:]!r}")
    return None


VERIFY_SYSTEM = (
    "Sen Lucy'nin onay denetçisisin. Lucy, Eray'a bir işi yapmak için izin sordu; Eray cevap verdi. Tek sorun şu: Eray'ın "
    "bu sözü, tam bu işin ŞİMDİ yapılmasına açık bir izin mi? Durdurma, bekletme, ret, soru, koşul, değişiklik isteği, "
    "kararsızlık ya da konuyla ilgisiz söz izin DEĞİLDİR. `lucy_nin_sozu` Lucy'nin kendi sorusunun metnidir: yalnız "
    "BAĞLAMDIR (Lucy'nin sorusu), onay değildir — izin yalnız `eray_in_sozu`ndan okunur. Yalnız şu JSON'u yaz: "
    "{\"izin\": true ya da false, \"neden\": \"kısa gerekçe\"}."
)


def verify_consent(text: str, question, model: str | None = None, hints: dict | None = None) -> bool:
    """Bağımsız ikinci bakış (vizyon §15: yapan ile değerlendiren ayrı): söz bu işe gerçekten izin mi?

    Yalnız Anlama "izin var" dediğinde çağrılır. Model yok / geçersiz çıktı / şüphe → False (iş yapılmaz).
    `model`: ölçüm aracı için açık model (verilmezse rol zinciri). `hints` (CT1 final): duyma ipucu (ör. "yankı
    olabilir … örtüşme %40") — yalnız bağlam alanı; istem ve karar aynı.
    """
    söz = " ".join(str(text or "").split())
    if not söz or question is None or not enabled():
        return False
    # CT1 B6: onay sorusu Lucy'nin kendi sözü olabildiği için denetçi Lucy'nin GERÇEKTEN ne dediğini de görür (yalnız
    # bağlam alanı; istem ve karar aynı).
    sordugu = {"lucy_nin_sordugu_is": getattr(question, "about", "")}
    lucy_sozu = str((getattr(question, "details", None) or {}).get("lucy_sozu") or "")
    if lucy_sozu:
        sordugu["lucy_nin_sozu"] = lucy_sozu
    sordugu.update({k: v for k, v in (hints or {}).items() if v})
    messages = [{"role": "system", "content": VERIFY_SYSTEM},
                {"role": "user", "content": json.dumps({**sordugu, "eray_in_sozu": söz}, ensure_ascii=False)}]
    try:
        from core import llm_gateway

        extra = {"model": model} if model else {}
        resp = llm_gateway.create("understand", messages=messages, max_tokens=120, temperature=0,
                                  response_format={"type": "json_object"}, **extra)
        m = re.search(r"\{.*\}", resp.choices[0].message.content or "", re.S)
        d = json.loads(m.group(0)) if m else {}
    except Exception as exc:  # noqa: BLE001 — denetçi yoksa izin de yok (güvenlik tabanı)
        _log("warning", f"onay denetçisi çalışmadı ({type(exc).__name__}) | söz: {söz[:60]}")
        return False
    ok = d.get("izin") is True
    _log("info", f"onay denetçisi: {'izin' if ok else 'izin değil'} | söz: {söz[:60]} | {str(d.get('neden'))[:80]}")
    return ok


def resolved_box(text: str, source: str = "voice") -> dict:
    """Sözü şimdi anla, beynin beklediği kutu biçiminde döndür (ölçüm araçları; davranış değişikliği UYGULANMAZ).
    Canlı döngü `mind/turn_control._start_understanding` kullanır (paralel + değişiklikleri uygular)."""
    import threading

    ev = threading.Event()
    ev.set()
    return {"ev": ev, "anlam": understand(text, source=source)}
