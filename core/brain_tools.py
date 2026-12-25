"""Yerleşik araç tanımları (LLM function-calling şemaları). brain.py'den ayrıldı."""
from core.arac.sistem import _OPEN_HEDEF, _OPEN_TARIF   # T6: open_target text, single source with its declaration
from core.arac.dosya import _YAZ_TARIF, _YAZ_TEKRAR   # write_file text/field, single source with its declaration


def _kirmizi_cizgi_v1() -> bool:
    """Adım 4 Görev 7: onay anlatımı bayrağa bağlı (içe aktarmada bir kez; süreç boyunca sabit — önek önbelleği)."""
    try:
        from core import config

        return bool(config.get("kirmizi_cizgi.v1"))
    except (ImportError, KeyError, ValueError):
        return False


_PS_ONAY = ("Eray'ın isteği onay gerektirmez; sistem yalnız iki çizgide (geri alınamaz yıkım, para) "
            "sorar." if _kirmizi_cizgi_v1() else
            "Yalnızca silme/sistem/şifre/ödeme/dış gönderim onay ister.")

BUILTIN_TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "İnternette canlı arama yapar; güncel döviz (USD/EUR), canlı hava durumu (şehir adıyla) ve web sonuçları getirir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Temiz ve net arama sorgusu."}
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser_open",
            "description": ("Görünür Chromium/Edge tarayıcısında URL açar ve sayfadaki numaralı [1], [2]... öğeleri "
                            "döndürür. Açıkça yeni bir site/sayfa açma isteğinde sayfa içi tıklama/yazma/gezinme "
                            "gerekiyorsa ya da açıkça yeni sekme istendiyse kullan; sayfa içi işlem yoksa `open_target` "
                            "yeterlidir. Eray'ın mevcut ön plan penceresinde/sekmesinde işlem yapmak için kullanma; "
                            "hedef ya da gezinme belirsizse işlemden önce tek kısa soru sor. Açıkça istenmedikçe aynı "
                            "adresi kopya sekmede açma, sayfayı yenileme, URL'ini değiştirme ya da oturum/etkin sekmeyi "
                            "değiştirme."),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Açılacak web adresi (ör: 'https://github.com')."}
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser_state",
            "description": ("Lucy'nin `browser_open` ile yönettiği açık tarayıcı sekmesinin güncel başlığını, URL'ini, "
                            "numaralı öğelerini ve görünür metnini okur; Eray'ın ön plandaki penceresini/sekmesini "
                            "incelemez (onun için `inspect_ui_tree`, görsel/özel arayüz için `ekranda_yap`). İsteğe "
                            "bağlı wait_text ve/veya wait_url ile yalnızca gözlem yaparak eşleşmeyi bekler; eylem "
                            "yapmaz, yeniden denemez."),
            "parameters": {
                "type": "object",
                "properties": {
                    "wait_text": {
                        "type": "string",
                        "description": "Görünür metinde birebir (büyük/küçük harf duyarlı) geçmesi beklenen literal metin. Boşsa metin koşulu yok.",
                    },
                    "wait_url": {
                        "type": "string",
                        "description": "Tam URL ya da '/' ile başlayan tam yol+query+hash; birebir eşleşme. Boşsa URL koşulu yok.",
                    },
                    "timeout_ms": {
                        "type": "integer",
                        "description": "Koşul bekleme üst sınırı (100-15000 ms, varsayılan 3000).",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser_click",
            # Görev 5 notu: metinle tıklama (`get_by_text().first`) okunan öğe listesi dışındaki bir öğeye gidebilir.
            "description": "Tarayıcıda bir öğeye tıklar. `browser_state` çıktısında öğenin [numara]sı varsa `element_id` "
                           "ile tıkla; görünen metinle (`text`) yalnız numara yoksa tıkla.",
            "parameters": {
                "type": "object",
                "properties": {
                    "element_id": {"type": "integer", "description": "browser_state çıktısındaki [numara]."},
                    "text": {"type": "string", "description": "Alternatif olarak tıklanacak buton/link metni."}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser_type",
            "description": "Tarayıcıdaki bir giriş alanına metin yazar; istenirse Enter'a basar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Yazılacak metin."},
                    "element_id": {"type": "integer", "description": "Input alanının [numara] ID'si."},
                    "clear": {"type": "boolean", "description": "Önce alanı temizle (varsayılan true)."},
                    "press_enter": {"type": "boolean", "description": "Yazdıktan sonra Enter'a bas."}
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser_scroll",
            "description": "Tarayıcı sayfasını yukarı veya aşağı kaydırır.",
            "parameters": {
                "type": "object",
                "properties": {
                    "direction": {"type": "string", "enum": ["down", "up"]},
                    "amount": {"type": "integer", "description": "Piksel miktarı (varsayılan 650)."}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser_back",
            "description": "Tarayıcıda bir önceki sayfaya döner.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser_close",
            "description": "JARVIS'in açtığı tarayıcı penceresini kapatır.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "Dosya ya da klasörü GERİ DÖNÜŞÜM KUTUSU'na taşır (geri alınabilir) ve gerçekten gittiğini doğrular. "
                           "Silme istekleri için HER ZAMAN bunu kullan (run_powershell Remove-Item yalnız Eray açıkça 'kalıcı "
                           "olarak sil' derse). 'masaüstü/ad.txt' gibi kısa yol verebilirsin; gerçek masaüstüne çözülür. "
                           "Sonuç 'BULUNAMADI' ise tahminle başka dosya silme; benzerlerini söyleyip Eray'a sor. "
                           "'DOĞRULANAMADI' ise 'sildim' deme.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Silinecek dosya/klasör yolu (ör. 'masaüstü/api.txt')."}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "restore_file",
            "description": "Geri Dönüşüm Kutusu'ndaki dosya/klasörü ÖZGÜN yerine geri getirir (geri alınabilir, onaysız) ve "
                           "gerçekten döndüğünü doğrular. 'Geri getir / geri al / geri yükle' istekleri için HER ZAMAN bunu "
                           "kullan; run_powershell ile Shell.Application YAZMA. Ad yeter (ör. 'api.txt'). Birden fazla "
                           "eşleşme ya da 'BULUNAMADI' dönerse tahmin etme, Eray'a sor.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Geri getirilecek öğenin adı (ör. 'api.txt')."}
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forget_all_memory",
            "description": "Lucy'nin belleğini KALICI olarak siler: konuşma geçmişi, özetler, pano geçmişi, bilgi grafiği. "
                           "Hatırlatmalar, rutinler ve ayarlar kalır. GERİ ALINAMAZ; her zaman Eray'ın onayıyla çalışır. "
                           "Yalnız Eray belleğinin tamamen silinmesini açıkça isterse kullan (tek bir şeyi unutmak için "
                           "DEĞİL). Sonuçtaki silinen kayıt sayısını dürüstçe söyle.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_app",
            "description": "Bir uygulamayı ya da pencereyi (Opera, Chrome, Spotify, Not Defteri, oyun vb.) NAZİKÇE kapatır ve "
                           "gerçekten kapandığını doğrular. Pencere/uygulama kapatmak için HER ZAMAN bunu kullan; "
                           "run_powershell ile Stop-Process/taskkill YAZMA. TEK SEKME kapatmak için KULLANMA (tüm tarayıcı kapanır). "
                           "Tarayıcının kapanış onay penceresini (ör. 'sekmeler kapatılsın mı?') araç kendisi geçer; "
                           "bunun için see_screen/SendKeys/PowerShell DENEME. "
                           "Sonuç 'DOĞRULANAMADI' ise 'kapattım' deme.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": "Uygulama adı ya da pencere başlığından bir parça (ör. 'opera', 'spotify', 'Not Defteri')."},
                    "force": {"type": "boolean", "description": "Nazik kapatma işe yaramazsa zorlamasız taskkill dene (yalnız Eray açıkça isterse)."}
                },
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "Belirtilen klasördeki dosya ve alt klasörleri listeler (ör: '.', 'Desktop', 'C:/Users/Eraychu').",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Klasör yolu."}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Klasör ve alt klasörlerdeki dosyalarda metin/regex arar, dosya:satır olarak döndürür.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Aranacak metin veya regex."},
                    "path": {"type": "string", "description": "Aranacak kök klasör (varsayılan '.')."},
                    "file_glob": {"type": "string", "description": "Dosya filtresi (ör: '*.py')."}
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Bir metin/kod dosyasının içeriğini hızlıca okur.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Okunacak dosya yolu."}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": _YAZ_TARIF,
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Dosya yolu (ör: 'Desktop/durum.txt')."},
                    "content": {"type": "string", "description": "Yazılacak içerik."},
                    "mode": {"type": "string", "enum": ["overwrite", "append"]},
                    "repeat_existing": _YAZ_TEKRAR
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Var olan bir dosyanın sadece belirtilen bölümünü güvenli şekilde değiştirir (baştan yazmaya gerek bırakmaz).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Dosya yolu."},
                    "old_text": {"type": "string", "description": "Dosyadaki birebir eski kod/metin bloğu."},
                    "new_text": {"type": "string", "description": "Yeni kod/metin bloğu."}
                },
                "required": ["path", "old_text", "new_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_target",
            "description": _OPEN_TARIF,
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": _OPEN_HEDEF},
                    "browser": {"type": "string", "description": "Kullanıcı belirli tarayıcı istediyse: 'opera gx', 'opera', 'edge', 'chrome', 'firefox'. Aksi halde boş bırak; varsayılan/alışkanlık tarayıcı kullanılır."}
                },
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "media_control",
            "description": "Çalan şarkı bilgisini (now_playing) ve müzik/video/ses kontrolünü 1 adımda anında yapar (Spotify, tarayıcı, YouTube dahil; pencere odaklama veya see_screen gerekmez).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["now_playing", "play_pause", "next", "prev", "stop", "volume_up", "volume_down", "mute"],
                        "description": "Medya işlemi ('now_playing' çalan şarkıyı ve uygulamayı döndürür)."
                    }
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "screen_click",
            "description": "Gerçek masaüstü (X, Y) koordinatına tıklar; hangi monitörde olursa olsun see_screen çıktısındaki koordinatlarla birebir uyumludur.",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer", "description": "Masaüstü X koordinatı (sol monitör için negatif olabilir)."},
                    "y": {"type": "integer", "description": "Masaüstü Y koordinatı."},
                    "button": {"type": "string", "enum": ["left", "right"]},
                    "double": {"type": "boolean"}
                },
                "required": ["x", "y"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_active_context",
            "description": "Odaktaki Windows penceresinin başlığını ve (birden çok monitörde) her monitörde görünen pencereyi okur.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_powershell",
            "description": "Windows PowerShell komutu çalıştırır (paket/program kurulumu, python/test çalıştırma, sistem sorguları). " + _PS_ONAY,
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Çalıştırılacak PowerShell komutu."},
                    "cwd": {"type": "string", "description": "İsteğe bağlı çalışma klasörü."}
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_background_task",
            "description": "Uzun sürecek bir işi görev olarak üstlenir (uygulamaların penceresinde çok adımlı iş, birkaç uygulamayı ve web'i birleştiren iş, kod yazma/test, araştırma, paket kurma): iş arka planda yürürken sohbet devam eder. İşin durumu ve devam imkânı görev kaydına bağlıdır.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_prompt": {"type": "string", "description": "Görevin eksiksiz talimatı: ne yapılacak ve bitince ne görünmeli / ne var olmalı."},
                    "title": {"type": "string", "description": "Kısa görev başlığı (ör: 'Test betiği oluşturma')."}
                },
                "required": ["task_prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_background_tasks",
            "description": "Arka planda çalışan veya tamamlanan görevlerin ID, durum ve ilerleme bilgisini listeler.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_background_task",
            "description": "Belirtilen ID'deki (ör: 'T1') arka plan görevini iptal eder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "İptal edilecek görev ID'si (ör: 'T1')."}
                },
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "schedule_job",
            "description": "Hatırlatma ('reminder') veya otonom arka plan görevi ('task') kurar. Zaman ya göreli (delay_minutes) ya da mutlak (run_at) verilir; istenirse periyodik tekrarlar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Kısa başlık."},
                    "delay_minutes": {"type": "number", "description": "Kaç dakika sonra çalışacağı (ör: 15 veya 0.5). run_at verilmişse gerekmez."},
                    "run_at": {"type": "string", "description": "Mutlak yerel zaman: 'YYYY-MM-DD HH:MM' (ya da bugün/yarın için 'HH:MM'). [ŞU AN] bilgisinden hesapla."},
                    "kind": {"type": "string", "enum": ["reminder", "task"], "description": "'reminder' = sesli hatırlatma, 'task' = otonom ajan görevi."},
                    "payload": {"type": "string", "description": "reminder için Eray'a SÖYLENECEK nihai cümle; task için ajanın yapacağı görev talimatı."},
                    "repeat_minutes": {"type": "number", "description": "Tekrar aralığı (0 = tek seferlik)."}
                },
                "required": ["title", "payload"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_scheduled_jobs",
            "description": "Bekleyen zamanlanmış hatırlatma ve görevleri listeler.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_scheduled_job",
            "description": "Zamanlanmış hatırlatma/görevi iptal eder: ID ile (job_id) ya da başlığında metin geçenlerin hepsini (title_contains).",
            "parameters": {
                "type": "object",
                "properties": {
                    "job_id": {"type": "integer", "description": "İptal edilecek görev ID'si."},
                    "title_contains": {"type": "string", "description": "Başlığında bu metin geçen tüm bekleyen işleri iptal eder (ör: 'Video yorumu')."}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "watch_context",
            "description": "Şu an oynayan videonun/medyanın başlığını, kanalını, oynatma konumunu ve (varsa) o konum çevresindeki transkriptini ve önceki yorumlarını verir. Eray'la birlikte video izlerken ve videonun ne hakkında olduğunu öğrenmek için kullan; ekran görüntüsünden tahmin yürütme.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_video_commentary",
            "description": "Eray'la birlikte video izleme / anlatım kipini açar (zamanlayıcı yok). Yorumlar ekran değiştikçe Lucy'nin içinden gelince doğar; durdurunca kip hemen kapanır. Kendini zincirleyen schedule_job yerine bunu kullan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": {"type": "string", "enum": ["yorum", "anlatim"],
                             "description": "yorum: ara sıra fikir; anlatim: Eray 'devamlı anlat' dediyse o an ne olduğunu sık sık anlat."},
                    "note": {"type": "string", "description": "İsteğe bağlı yorum tarzı notu (ör: 'esprili ol', 'kısa tut')."}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stop_video_commentary",
            "description": "Birlikte video izleme yorumlarını durdurur (zamanlanmış yorum işlerini iptal eder).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

SEE_SCREEN_DEF = {
    "type": "function",
    "function": {
        "name": "see_screen",
        "description": "Bir monitörün (monitor verilmezse öndeki pencerenin monitörü) koordinat ızgaralı güncel görüntüsüne bakar; pencereleri, yazıları, sayıları ve tıklanacak öğelerin gerçek (X, Y) koordinatlarını bildirir. Ekranda ne olduğu bir sorunun ya da işin cevabıysa (ayar menüsü, oyun, sayı, hata penceresi) Eray'a sormadan bak: bakmak hızlıdır, ne zaman istersen yapabilirsin.",
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Ekranda özellikle neye ve hangi öğenin koordinatına bakılacağı."},
                "monitor": {"type": "integer", "description": "Hangi monitöre bakılacağı. Var olan monitörler, numaraları ve konumlarıyla her bakışın başında yazar (1 = ana monitör); başka bir monitörü görmek için aynı aracı onun numarasıyla çağır. 0 ya da verilmezse öndeki pencerenin monitörü."}
            },
        },
    },
}

EXTRA_AUTONOMOUS_DEFS = [
    {
        "type": "function",
        "function": {
            "name": "youtube_find",
            "description": (
                "YouTube'da video ADAYLARINI üst bilgiyle getirir (kanal, süre, izlenme, yükleme tarihi, canlı yayın kaydı "
                "mı, bugünün tarihi). SEÇMEZ: Eray'ın isteğini anlayıp uygun olanı SEN seçersin — kanal gerçekten o kişi mi "
                "(klip/tepki kanalı değil), tür (oynanış/fragman/tepki), güncellik ('bugün çıkan', 'yeni'). İsim yanlış "
                "duyulmuş olabilir (ör. 'Elrenin' → Elraenn); kanalı doğru adla ara. Seçtiğini browser_tab ile aç."),
            "parameters": {
                "type": "object",
                "properties": {
                    "sorgu": {"type": "string", "description": "Arama metni (ör: 'GTA 6 oynanış')."},
                    "kanal": {"type": "string", "description": "Biliniyorsa kanal/kişi adı, doğru yazımla (ör: 'Elraenn')."},
                    "siralama": {"type": "string", "enum": ["yeni", "alaka"],
                                 "description": "'yeni' = yükleme tarihine göre (güncel istekler için), 'alaka' = genel."},
                },
                "required": ["sorgu"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser_tab",
            "description": (
                "Lucy'nin açtığı tarayıcı sekmelerini yönetir (onaysız, doğrulamalı). eylem='ac': URL'yi açar — Eray önceki "
                "videonun/sayfanın YERİNE istiyorsa nerede='ayni' (sekmeler birikmez), ayrı istiyorsa 'yeni'. "
                "eylem='kapat': Lucy'nin açtığı son sekmeyi kapatır (yalnız o sekme aktifse; başkasının sekmesine dokunmaz). "
                "eylem='durum': açtığın sekmeler. Bir sekmeyi/videoyu kapatmak için close_app (tüm tarayıcıyı kapatır) ya da "
                "PowerShell tıklaması KULLANMA; bunu kullan."),
            "parameters": {
                "type": "object",
                "properties": {
                    "eylem": {"type": "string", "enum": ["ac", "kapat", "durum"]},
                    "url": {"type": "string", "description": "eylem='ac' için adres."},
                    "baslik": {"type": "string", "description": "Açılan sayfanın beklenen başlığı (doğrulama için; YouTube adayındaki başlık)."},
                    "nerede": {"type": "string", "enum": ["ayni", "yeni"], "description": "eylem='ac' için: önceki sekmenin yerine mi, yeni sekme mi."},
                },
                "required": ["eylem"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "page_state",
            "description": (
                "Tarayıcıda açık sayfanın GERÇEK durumunu okur (yalnız okur, onaysız): video oynuyor mu, sayfayı "
                "engelleyen bir şey var mı ve engel senin çözebileceğin türden mi (cozulur) yoksa Eray'ın yapması "
                "gereken bir şey mi (eray_gerekir). Bir engeli çözdükten sonra yeniden doğrulamak için kullan. "
                "Başlık verilmezse son açtığın sekmeye bakar."),
            "parameters": {
                "type": "object",
                "properties": {
                    "baslik": {"type": "string", "description": "İsteğe bağlı: bakılacak sekmenin/pencerenin başlığı."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_youtube_latest",
            "description": "ESKİ: ilk sonucu körlemesine açar (yanlış kanalı/eski videoyu açabilir). Bunun yerine youtube_find ile adaylara bak, uygun olanı seç ve browser_tab ile aç.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Kanal adı veya arama metni (ör: 'MyLifeAsASlime', 'Mita videoları')."},
                    "open": {"type": "boolean", "description": "true ise videoyu açar (varsayılan), false ise yalnızca bulur ve bağlantıyı döndürür."}
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_ui_tree",
            "description": "Windows Erişilebilirlik Ağacını (UI Automation) okuyarak aktif penceredeki tüm tıklanabilir buton, sekme ve metin kutularını gerçek isim ve merkez koordinatlarıyla listeler.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_items": {"type": "integer", "description": "Listelenecek maksimum öğe sayısı (varsayılan 45)."},
                    "window": {"type": "string", "description": "Opsiyonel: okunacak pencerenin başlığından bir parça ya da 0x tutamacı (aynı başlıklı birden çok pencerede tutamaç `windows` aracından gelir); verilmezse öndeki pencere."}
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "click_ui_element",
            "description": "Ekrandaki bir butonu, sekmeyi, menüyü veya bağlantıyı görsel tahmine gerek kalmadan doğrudan UI Automation ismiyle bulup merkezine tıklar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target_name": {"type": "string", "description": "Tıklanacak buton veya öğenin ekrandaki adı."},
                    "double_click": {"type": "boolean", "description": "Çift tıklama gerekiyorsa true."},
                    "right_click": {"type": "boolean", "description": "Sağ tıklama gerekiyorsa true."},
                    "window": {"type": "string", "description": "Opsiyonel: hedef pencerenin başlığından bir parça ya da 0x tutamacı (aynı başlıklı birden çok pencerede tutamaç `windows` aracından gelir); önce öne alınıp doğrulanır. Verilmezse öndeki pencere."}
                },
                "required": ["target_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "type_into_ui_element",
            "description": "Ekrandaki bir metin kutusunu veya arama alanını UI Automation ismiyle bulur, odaklar ve Türkçe karakter destekli olarak metni içine yazar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target_name": {"type": "string", "description": "Metin kutusunun adı."},
                    "text": {"type": "string", "description": "Yazılacak metin."},
                    "press_enter": {"type": "boolean", "description": "Yazdıktan sonra Enter tuşuna basılsın mı?"},
                    "window": {"type": "string", "description": "Opsiyonel: hedef pencerenin başlığından bir parça ya da 0x tutamacı (aynı başlıklı birden çok pencerede tutamaç `windows` aracından gelir); önce öne alınıp doğrulanır. Verilmezse öndeki pencere."}
                },
                "required": ["target_name", "text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "smooth_drag",
            "description": "İnsan benzeri yumuşak fare hareketiyle (x1, y1) noktasından (x2, y2) noktasına sürükle-bırak yapar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "x1": {"type": "integer"},
                    "y1": {"type": "integer"},
                    "x2": {"type": "integer"},
                    "y2": {"type": "integer"}
                },
                "required": ["x1", "y1", "x2", "y2"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_context_snapshot",
            "description": "Aktif pencere başlığını, fare imlecinin anlık (X, Y) koordinatını ve son pano (clipboard) olayını tek seferde döndürür.",
            "parameters": {"type": "object", "properties": {}}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "set_behavior_mode",
            "description": "Kullanıcının davranış sınırlarını uygular: ekran yorumları, otonom hareket, proaktif sohbet, sessiz mod ve poz. Kullanıcı 'yorum yapma', 'yürüme', 'yan yat' gibi bir kural söylediğinde çağır.",
            "parameters": {
                "type": "object",
                "properties": {
                    "screen_comments": {"type": "boolean"},
                    "autonomous_movement": {"type": "boolean"},
                    "proactive_chat": {"type": "boolean"},
                    "quiet_mode": {"type": "boolean"},
                    "pose": {"type": "string", "enum": ["standing", "sitting", "lying_side"]}
                },
                "required": []
            }
        }
    }
]

# ---------------------------------------------------------------- Adım 4 Görev 8: ayrılmış `_gerekce` alanı (tek yer)
# Karantina sonrası yeniden denemede model, işin Eray'ın isteğinden geldiğini bu alanda gerekçelendirir (yargıç aynı
# katılıkla tartar; araca hiç gitmez — `core/brain_exec`). Yalnız `kirmizi_cizgi.v1` açıkken ve yalnız karantinaya
# düşebilen (okuma/gezinme olmayan) araçlarda; değer süreç boyunca sabit → istem öneki önbelleği korunur.
GEREKCE_ALANI = "_gerekce"
_GEREKCE_SEMASI = {"type": "string", "description": "Yalnız KARANTİNA sonrası yeniden denemede: Eray'ın isteğine "
                                                    "dayanan kısa gerekçe. Başka zaman verme."}


def _karantinaya_dusmez(name: str) -> bool:
    try:
        from core.redline import effects

        return effects.of(str(name or ""), {}) in ("okuma", "gezinme")
    except ImportError:
        return False


def with_gerekce(defs, v1=None) -> list:
    """Araç tanımlarına ayrılmış `_gerekce` alanını ekler (kopya; özgün tanım değişmez). `v1` verilmezse
    `kirmizi_cizgi.v1`. Bayrak kapalıyken tanımlar aynen döner. MCP tanımları da buradan geçer (`core/brain`)."""
    if not (_kirmizi_cizgi_v1() if v1 is None else v1):
        return list(defs)
    out = []
    for d in defs:
        f = d.get("function") if isinstance(d, dict) else None
        params = f.get("parameters") if isinstance(f, dict) else None
        if not isinstance(f, dict) or _karantinaya_dusmez(f.get("name")) or not isinstance(params or {}, dict):
            out.append(d)
            continue
        params = dict(params or {"type": "object"})
        props = dict(params.get("properties") or {})
        props.setdefault(GEREKCE_ALANI, dict(_GEREKCE_SEMASI))
        params["properties"] = props
        out.append({**d, "function": {**f, "parameters": params}})
    return out


def _kayitla(builtin: list, see_screen: dict, extra: list, kayitli: list) -> tuple:
    """Araç kaydı (`core/arac`; spec 2026-11-22 §5): kayıt aracı eski listede ADIYLA YERİNDE değişir (aynı yuva); yeni
    araçlar YALNIZ SONA eklenir (var olan önek baytları değişmez, önek önbelleği): `yerlesik` → BUILTIN'in sonu; öteki
    kovalar (`ekran` < `otonom` < `yeni` < `eklenti`, kayıt sırası) → EXTRA'nın sonu (MCP en sonda, `core/brain`)."""
    if not kayitli:
        return builtin, see_screen, extra
    yeni_ad = {d["function"]["name"]: d for _g, d in kayitli}
    eski = {d["function"]["name"] for d in [*builtin, see_screen, *extra]}

    def yerinde(d: dict) -> dict:
        return yeni_ad.get(d["function"]["name"], d)

    def yeniler(gruplar: tuple) -> list:
        return [d for g, d in kayitli if g in gruplar and d["function"]["name"] not in eski]

    return ([yerinde(d) for d in builtin] + yeniler(("yerlesik",)), yerinde(see_screen),
            [yerinde(d) for d in extra] + yeniler(("ekran", "otonom", "yeni", "eklenti")))


_ESKI = (BUILTIN_TOOL_DEFINITIONS, SEE_SCREEN_DEF, EXTRA_AUTONOMOUS_DEFS)   # ham eski literaller (`_gerekce` yok)
_V1 = _kirmizi_cizgi_v1()
BUILTIN_TOOL_DEFINITIONS = with_gerekce(BUILTIN_TOOL_DEFINITIONS, _V1)
SEE_SCREEN_DEF = with_gerekce([SEE_SCREEN_DEF], _V1)[0]
EXTRA_AUTONOMOUS_DEFS = with_gerekce(EXTRA_AUTONOMOUS_DEFS, _V1)


def kur() -> tuple:
    """Beyin başlangıcı (`core/brain` init): araç kaydını DONDURUR ve şema listelerini donmuş kayıttan kurar (eski
    literaller + kayıt, `_gerekce`). Modülün dışa verdiği adlar da güncellenir (`live_voice`, testler aynı listeyi
    görür). Oturum boyunca sabit; tekrar çağrı aynı sonucu verir."""
    global BUILTIN_TOOL_DEFINITIONS, SEE_SCREEN_DEF, EXTRA_AUTONOMOUS_DEFS
    from core.arac import kayit

    kayit.dondur()
    b, s, e = _kayitla(*_ESKI, kayit.gruplu())
    BUILTIN_TOOL_DEFINITIONS = with_gerekce(b, _V1)
    SEE_SCREEN_DEF = with_gerekce([s], _V1)[0]
    EXTRA_AUTONOMOUS_DEFS = with_gerekce(e, _V1)
    return BUILTIN_TOOL_DEFINITIONS, SEE_SCREEN_DEF, EXTRA_AUTONOMOUS_DEFS
