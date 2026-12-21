"""Tek ayar katmanı.

    from core import config
    config.get("router.budget_sec")      # -> 1.8 (float)
    config.get("watch.chunk_sec")

Çözüm sırası (ilk bulunan kazanır):
  1. Ortam değişkeni  JARVIS_<ANAHTAR>   ("router.budget_sec" -> JARVIS_ROUTER_BUDGET_SEC)
  2. Kullanıcı tercihi data/preferences.json  (yalnız `prefs=True` ayarlar; ör. watch.*)
  3. Aşağıdaki SETTINGS tablosundaki varsayılan

Yeni ayar = SETTINGS'e bir satır (tip, varsayılan, açıklama). `describe()` hepsini
listeler; debugPanel/dokümantasyon buradan beslenebilir. Bilinmeyen anahtar
istenirse KeyError verir (yazım hatası sessizce varsayılana düşmesin).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Setting:
    type: type
    default: Any
    help: str
    prefs: bool = False          # data/preferences.json'dan da okunabilir mi
    env: str = ""                # özel ortam değişkeni adı (boşsa JARVIS_<ANAHTAR>)


SETTINGS: dict[str, Setting] = {
    # ---- Sohbet turu / router ----
    "router.budget_sec": Setting(float, 1.8, "Router LLM toplam süre bütçesi (sn); dolunca yerel rota"),
    "semantic_router": Setting(bool, True, "Yüksek güvenli yerel (semantic) rota; LLM router'ı atlar"),
    "stt.confirm_logprob": Setting(float, -0.85, "Whisper netliği bunun altındaysa eylem komutu teyit edilir"),
    "audio.mode": Setting(str, "", "Ses çıkışı: 'headphones' | 'speakers' | '' (sor)"),
    "ses.uyku_anlama": Setting(bool, True, "Boşluktan (uzun sessizlik) uykuya geçmişken adsız bir söz kelime kapısında düşmez: aynı anlama çağrısına gider (bağlamda uykuda olduğu ve ne kadar süredir sessiz kaldığı bilgisi); söz Lucy'ye ise uyanır ve tur normal akar, başkasınaysa söz duyduklarına yazılır ve uykuda kalır. Eray'ın istediği uyku (uyu isteği, sayfa düğmesi) hep ad ister. Bedeli: boşluk uykusundayken duyulan her adsız söz için bir anlama modeli çağrısı (~2-3 sn) ve o söze cevap gecikmesi. Kapalı = eski davranış (ad yoksa söz atılır)", env="JARVIS_SES_UYKU_ANLAMA"),
    "ses.sessizlik_sn": Setting(float, 0.65, "MÜHENDİSLİK: konuşma bitti sayılmadan önce beklenen sessizlik (sn; ana sesli dinleme ve uyku dinlemesi). Kısa = Lucy daha çabuk cevap verir, ama Eray'ın düşünürken verdiği duraklarda cümle ikiye bölünebilir (bağlaçla biten söz için akıllı bitiş + devralınan metin bunu kısmen toparlar); uzun = bölünme azalır ama her tur o kadar geç başlar", env="JARVIS_SES_SESSIZLIK_SN"),
    "ses.ilk_cumle_onsentez": Setting(bool, True, "MÜHENDİSLİK (gecikme): sesli sohbet akışının ilk cümlesi anlamanın kararını beklerken sesi şimdiden sentezlenir; HİÇBİR şey çalınmaz, karar sohbet derse hazır klip çalınır (~0,3-0,8 sn kazanç). Karar araç / başkasına / iptal derse klip duyulmadan atılır (bedeli: o cümlenin TTS karakteri). Karar yine yalnız anlamadan (ADR-043). Kapalı = eski davranış", env="JARVIS_SES_ILK_CUMLE_ONSENTEZ"),
    # ---- LLM ağ geçidi ----
    # Model switch = these two settings (Eray 2026-12-15): `provider:model`, comma-separated = fallback order. Every
    # purpose chain is derived from them by its role (`core/model_policy.py` ROLES); provider quirks live in the adapters.
    "llm.brain_model": Setting(str, "bedrock:eu.anthropic.claude-sonnet-4-6",
                               "Lucy's brain: what Eray hears and sees (chat, tool lane, live, diary, eyes). `provider:model`, "
                               "comma-separated = fallback order", env="LUCY_BRAIN"),
    # 1214 first again (Eray 2026-12-16 "1214 daha hızlıysa onu kullanalım"): re-measured on Deploy, the real understanding
    # request (11k in, ~300 out, no thinking) took 1.3-1.7 s on 1214 vs 2.4-3.6 s on 1017; the hands' lean request 0.67 s vs
    # 1.1-1.7 s. 12-15 night 1214 was overloaded (4.9-10 s): 1017 stays as the next pair. The red-line judge keeps its own
    # measured chain (config/agents.json).
    "llm.cheap_model": Setting(str, "deploy:deepseek-ai/deepseek-v4.1-flash-1214,deploy:deepseek-ai/deepseek-v4.1-flash-1017",
                               "Cheap model: understanding and background work, first backup of the brain. Empty = the brain",
                               env="LUCY_CHEAP"),
    "llm.daily_budget_usd": Setting(float, 0.0, "Günlük yumuşak çizgi ($) için İSTEĞE BAĞLI sabit değer. 0 (varsayılan) = YÜZEN çizgi: (aylık tavan − bu ayın bugüne kadarki harcaması) ÷ ayın kalan günü (bugün dahil); ağır bir gün sonraki günleri biraz sıkar, hafif gün gevşetir. > 0 = sabit çizgi (üzerine yazar); < 0 = kapalı. Aşılınca EKONOMİ MODU (zayıf modele düşmeden): Lucy kendiliğinden daha seyrek bakar, isteğe bağlı değerlendirmeler (tanıma) bekler; Eray'in sohbeti ve kırmızı çizgi hakemi aynen sürer", env="JARVIS_LLM_DAILY_BUDGET_USD"),
    "llm.economy_haiku": Setting(bool, True, "Ekonomi modunda (bugünün harcaması yüzen günlük çizgiyi aştı) YALNIZ düz konuşma turları (chat, live, yaşamın sözü; araç/görev/anlama/yargıç hariç) claude-haiku-5-5 ile konuşulur ve çizgi sıfırlanınca kendiliğinden Sonnet'e döner (Eray 2026-11-29). Kapalıyken bu otomatik geçiş yok; Sonnet her zaman", env="JARVIS_LLM_ECONOMY_HAIKU"),
    "llm.own_work_monthly_usd": Setting(float, 30.0, "Lucy'nin KENDİ işlerinin (kendi görevleri, projeleri, araştırma, öğrenme) AYLIK havuzu ($): istediği gibi dağıtır (bir gün çok, bir gün hiç); bitince kendi işi ay dönene kadar duraklar (görev sürdürülebilir kalır). Aklı (yaşam döngüsü), Eray'in istekleri ve kırmızı çizgi hakemi bu havuzdan harcamaz. 0 = kapalı", env="JARVIS_LLM_OWN_WORK_MONTHLY_USD"),
    "llm.monthly_ceiling_usd": Setting(float, 130.0, "Aylık tavan ($): yüzen günlük çizginin kaynağı; aşılınca Lucy'nin KENDİ işleri (kendi etkinlikleri, okuma, araştırma) ay dönene kadar durur, günlük çizgi 0 olur (hep ekonomi modu). Aklı (yaşam döngüsü), Eray'la konuşma ve Eray'ın istekleri DURMAZ; tek sert durak kaçak döngü sigortasıdır. 0 = kapalı", env="JARVIS_LLM_MONTHLY_CEILING_USD"),
    "llm.period_budget_usd": Setting(float, 35.0, "DÖNEM bütçesi ($): `llm.period_start` gününden `llm.period_days` gün boyunca TOPLAM harcama sınırı (Eray'ın gerçek bakiyesi/haftalık bütçesi). Dönem sürerken yüzen günlük çizgi bundan türer: (dönem bütçesi − dönemin bugüne kadarki harcaması) ÷ dönemin kalan günü; ay sonu/başı bunu sıfırlamaz. Dönem harcaması aşılınca yalnız Lucy'nin KENDİ işleri durur (aklı ve Eray'la konuşma sürer). 0 = dönem kapalı (aylık mantık)", env="JARVIS_LLM_PERIOD_BUDGET_USD"),
    "llm.period_start": Setting(str, "2026-11-30", "Dönemin ilk günü (YYYY-MM-DD). Bu günden önce günlük çizgi bütçe ÷ gün sayısıdır", env="JARVIS_LLM_PERIOD_START"),
    "llm.period_days": Setting(int, 7, "Dönemin gün sayısı", env="JARVIS_LLM_PERIOD_DAYS"),
    "llm.period_own_work_usd": Setting(float, 8.0, "Dönem içinde Lucy'nin KENDİ işlerinin ($) payı (dönem bütçesinin içinde); bitince kendi işi dönem sonuna kadar duraklar. 0 = ayrı pay yok (aylık havuz geçerli)", env="JARVIS_LLM_PERIOD_OWN_WORK_USD"),
    "llm.runaway_usd_multiple": Setting(float, 8.0, "DOLAR kaçak sigortası: son 1 saatteki arka plan (Eray'ın istemediği) harcama, günlük çizginin saatlik payının (çizgi ÷ 24) bu katını aşarsa arka plan işleri duraklar (Eray'la sohbet ve istekleri asla). 0 = kapalı", env="JARVIS_LLM_RUNAWAY_USD_MULTIPLE"),
    "llm.runaway_usd_floor": Setting(float, 1.0, "DOLAR kaçak sigortasının en düşük saatlik eşiği ($): çizgi küçüldüğünde sigorta hassaslaşıp sürekli atmasın", env="JARVIS_LLM_RUNAWAY_USD_FLOOR"),
    "llm.timeout": Setting(float, 60.0, "LLM çağrısı varsayılan zaman aşımı (sn)", env="JARVIS_LLM_TIMEOUT"),
    "llm.allowed_providers": Setting(str, "", "İzinli LLM sağlayıcı listesi (virgülle ayrılmış; doluysa yalnız bu sağlayıcılar çağrılır, fail-closed)", env="JARVIS_ALLOWED_PROVIDERS"),
    "llm.runaway_per_min": Setting(int, 90, "Kaçak döngü sigortası: bir amaç 60 sn'de bundan fazla model çağırırsa devre kesilir (bütçe tavanı DEĞİL)"),
    "llm.deep_model": Setting(str, "", "Model of a tool turn understanding calls 'derin' (multi-step work, research, code, "
                              "planning), the whole tool loop of that turn (audit 2026-12-13 D7). `provider:model`; empty = the "
                              "brain as usual (Claude Opus once it is reachable: `anthropic:claude-opus-5-5`)", env="LUCY_DEEP"),
    "llm.chat_first_stream_no_think": Setting(bool, False, "true = sohbetin İLK (spekülatif, anlamadan önce başlayan) akışı düşünmesiz çalışır (Sonnet 5.5 `between_tools`, effort low). Varsayılan false: ilk akış adaptive düşünmeyle, turun effort'unda (az/henüz anlam yok = low) çalışır; model sayı/mantık gerektiren soruda kısaca düşünür, sohbette atlar (eval 2026-12-13 a4: 'dokuza üç' sorusu düşünmesiz yanlış). 'orta'/'derin' akışı yine medium/high ile yeniden yapılır. Araç turları etkilenmez", env="JARVIS_LLM_CHAT_FIRST_NO_THINK"),
    "llm.stream_read_timeout": Setting(float, 12.0, "Akışta ilk parça/parçalar arası azami bekleme (sn); aşılırsa yedek sağlayıcı"),
    "llm.key_cooldown_429": Setting(float, 30.0, "429 sonrası anahtar soğuma (sn)", env="JARVIS_KEY_COOLDOWN_429"),
    "llm.key_cooldown_err": Setting(float, 10.0, "Hata sonrası anahtar soğuma (sn)", env="JARVIS_KEY_COOLDOWN_ERR"),
    "llm.key_cooldown_max": Setting(float, 600.0, "Azami anahtar soğuma (sn)", env="JARVIS_KEY_COOLDOWN_MAX"),
    "metrics.daily_token_budget": Setting(int, 0, "Günlük token bütçesi (0 = sınırsız)", env="JARVIS_DAILY_TOKEN_BUDGET"),
    "prompt.dynamic_budget_chars": Setting(int, 24000, "Dinamik bağlam (bellek, bilinç, görevler…) üst sınırı (karakter)"),
    "prompt.section_cap_chars": Setting(int, 3000, "Tek dinamik bölüm üst sınırı (karakter)"),
    "prompt.memory_cap_chars": Setting(int, 12000, "[HAFIZA] (Eray hakkında bildikleri) kendi üst sınırı (karakter); genel bölüm sınırı ve toplam bütçe kesimi ona dokunmaz (denetim 2026-12-13 D5)"),
    "prompt.lean": Setting(bool, True, "Yalın bağlam (tasarım 2026-12-14): sohbet şeridinin tur bloğu kısa kalır (şu an, ekran, ortam, beden, duygu, tutulan sözler, en ilgili 3 kayıt, son konuşma işareti); profil ve sabit kurallar statik bölüme taşınır; geri kalanı sonraki dilimlerde çağırarak alınır. Araç şeridi eski tam bloğu korur. Yalın turda anlama 'daha çok düşün' dese de akış yeniden başlatılmaz. Kapalı = eski yol bayt bayt aynı (JARVIS_PROMPT_LEAN=0)", env="JARVIS_PROMPT_LEAN"),
    "prompt.lean_budget_chars": Setting(int, 4000, "Yalın tur bloğunun üst sınırı (karakter); korunanlar (ortam/ekran, tutulan sözler, ekran) kesilmez"),
    "desk.home_monitor": Setting(int, 0, "Eray'in isteği: Lucy'nin kendi açtığı pencereler çoğunlukla bu monitörde (1 = ana; numaralar window_control/see_screen ile aynı; 0 = istek yok). Yalnız yeni açılan pencereyi yerleştirir; var olanı taşımaz", prefs=True),
    "memory.retention_days": Setting(int, 180, "Özetlenmiş ham sohbet mesajları kaç gün saklanır (0 = sınırsız)", prefs=True),
    "memory.clipboard_retention_days": Setting(int, 7, "Pano geçmişi kaç gün saklanır (0 = sınırsız)", prefs=True),
    # ---- Görev Motoru (ADR-041) ----
    "task_engine.enabled": Setting(bool, False, "Görev Motoru: tek istekten çok adımlı işi planlayıp kanıtla bitirme (ADR-041; S8 canlı denemesine kadar KAPALI; G-SEC: tercih dosyasından açılmaz, yalnız ortam)"),
    "task_engine.workspace_root": Setting(str, "", "Görev projelerinin kök klasörü (boş = Belgeler\\LucyProjeleri)", prefs=True),
    "task_engine.run_free": Setting(bool, False, "ESKİ YOL (kirmizi_cizgi.v1 kapalıyken): temiz taramalı proje kodunu onaysız çalıştır (KAPALI: görev başına bir onay). Bayrak açıkken kullanılmaz: karar red_line'dan, proje kodu çalıştırma serbest (Adım 4 Görev 9)", prefs=True),
    # ---- Kırmızı çizgi (Adım 4) ----
    # mühendislik: bir işten önce alınacak agent_journal anlık görüntüsünün toplam sınırı; aşılırsa iş geri alınamaz sayılır
    "kirmizi_cizgi.snapshot_max_mb": Setting(float, 512.0, "Üzerine yazma öncesi anlık görüntü toplam sınırı (MB; mühendislik değeri)"),
    # Görev 6: tek karar işlevi `core.redline.red_line`. Kapalıyken eski `_needs_approval` yolu birebir (Görev 11'e dek
    # varsayılan kapalı; açılış Görev 12 + Eray'ın canlı testi).
    "kirmizi_cizgi.v1": Setting(bool, True, "Onay kararı kırmızı çizgi işlevinden (S4.1/S4.2; Adım 4 sonu varsayılan AÇIK); kapalıyken eski yol (canlı test 2 sonrası silinir)"),
    "kirmizi_cizgi.silme_yargisi": Setting(bool, True, "Yargılı kalıcı silme (RL1; tasarım 2026-11-24): Eray'ın istediği kalıcı "
                                           "silmede Lucy neyin sorulacağına kendi karar verir (serbest/söyle/sor); kapalıyken "
                                           "her kalıcı silme eski gibi sorulur"),
    "kirmizi_cizgi.ikinci_oy": Setting(bool, True, "Dış içerik okunan turda değiştiren bir işi yargıç temize çıkarırsa "
                                       "ikinci, bağımsız bir köken sorusu (bu işi Eray mı istedi?); ikisi de temize "
                                       "çıkarmazsa karantina. Temiz turda ek çağrı yok"),
    # 6l: the ONE switch of slice 6j (a red-line question on Eray's phone while he is away). Off = the pre-6j behaviour
    # exactly (the job is deferred, "asked when he is back"); never in prefs (Lucy must not open her own question door).
    "redline.phone_ask": Setting(bool, False, "Kırmızı çizgi sorusu Eray uzaktayken telefondan sorulur (6j; yalnız gerçek "
                                 "para dışındaki yıkım işleri); kapalıyken iş eskisi gibi ertelenir (Eray dönünce sorulur). "
                                 "Yalnız ortamdan/başlatıcıdan açılır"),
    # Görev 11 (S4.4): yokluk günlüğü + dönüşte tek model kararı; önemliler `seslenme` dürtüsüyle doğal söylenir.
    "donus_raporu.v1": Setting(bool, True, "Dönüş raporu (core/presence/absence): Eray yokken olanlar günlüğe, dönüşte "
                               "önemliler doğal akışta söylenir, rutinler sorulursa; kapalıyken eski toptan okuma yolu"),
    # Görev 10 (S4.3): Lucy'nin kendi bilgisayar işi (core/mind/autonomy). G-SEC (ADR-013/046): varsayılan KAPALI, yalnız
    # Eray'ın canlı testinde ortamdan açılır (tercih dosyasından açılmaz: Lucy kendi özerkliğini açamasın). Ayrıca
    # `task_engine.enabled` ve `kirmizi_cizgi.v1` gerekir (her araç çağrısı tek karar kapısından geçsin).
    "ozerklik.enabled": Setting(bool, False, "Varlığa göre özerklik: Eray yokken Lucy kendi işini görev motoruyla yapar, "
                                "Eray varken önerir (G-SEC: canlı teste dek KAPALI)"),
    # Y1 (ADR-058): yalnız sigorta (eski yol yok). Kapalıyken hakem kendiliğinden hiçbir seçenek seçmez; yanıtlar,
    # Eray'ın istekleri (kabul edilmiş iş dahil), dokunma tepkileri etkilenmez.
    # C6 (acquaintance book): LLM-call fuse (not a legacy flag) + the book's engineering bounds.
    "tanima.degerlendirme": Setting(bool, True, "Tanima: anlamli sinirda (etkinlik/sohbet bitti, Eray ayrildi) kanit "
                                    "varsa tek arka plan degerlendirmesi; kapaliyken defter yazilir, model cagrisi yok"),
    "tanima.kitap_kayit": Setting(int, 120, "Tanisiklik defteri kayit siniri (muhendislik degeri)"),
    "tanima.kitap_karakter": Setting(int, 6000, "Defterde degerlendirme istemi icin tutulan toplam satir metni (muhendislik)"),
    "tanima.tekrar_pencere_sn": Setting(float, 20.0, "Ayni sozun yeniden anlasilmasi tekrar penceresi (sn; muhendislik)"),
    # Off by default since 2026-12-15 (Eray: "kendi hayatı ve iç dünyasını şuanlık çıkarabilirsin"; mood and hurt stay).
    "yasam.v1": Setting(bool, False, "Kendi hayatı (tek zihin, ADR-065): kendiliğinden ne yapacağına yaşam döngüsü "
                        "(core/mind/self_loop) karar verir; kapalıyken Lucy kendiliğinden hiçbir şey başlatmaz (sigorta)",
                        env="JARVIS_YASAM_V1"),
    "yasam.kapi_haiku": Setting(bool, False, "YEDEK anahtar (varsayılan KAPALI): açıkken yaşam döngüsünün Sonnet uyanışından önce küçük bir istemle `claude-haiku-5-5` yalnızca \"burada dikkat edilecek bir şey var mı\" diye evet/hayır der; hayırsa Sonnet çağrılmaz. Eray'a söylenen/yazılan her şey Sonnet'ten gelir; Eray'ın doğrudan istekleri, ona borçlu olduğu cevaplar ve görev motoru bu kapıdan geçmez. Her karar günlüğe `ucuz_kapi` olarak yazılır", env="JARVIS_YASAM_KAPI_HAIKU"),
    "yasam.kapi_golge": Setting(float, 0.1, "Ucuz kapı hayır dediğinde, kapının neyi gizlediğini görmek için bu olasılıkla (0-1) yine de Sonnet uyanışı çalışır ve günlüğe `golge` diye işaretlenir (sayaç/saat değil, olasılık)", env="JARVIS_YASAM_KAPI_GOLGE"),
    # Y2 (ADR-059): Lucy's own space. Fuse only (no legacy path); the root is env-only (no prefs: Lucy cannot move
    # her own root). Empty = red-line root `lucy_alani` (%LOCALAPPDATA%\Lucy); real mode fails closed off a lucy root.
    "alan.v1": Setting(bool, True, "Kendi alanı (Y2, ADR-059): günlük/eserler/arşiv/notlar; kapalıyken bilinç satırı, "
                       "günlük yazımı, fiiller ve algı yok, dosyalar kalır (sigorta)"),
    "alan.kok": Setting(str, "", "Kendi alanı kökü (boş = %LOCALAPPDATA%\\Lucy, kırmızı çizgi kökü lucy_alani); "
                        "Lucy'ye ait olmayan kök reddedilir"),
    # ---- Adım 5 mühendislik sınırları (ADR-044; davranış değil, zaman aşımı/bellek/disk) ----
    "process_ring.max_events": Setting(int, 512, "Süreç halkası olay sayısı (bellek sınırı); mühendislik sınırı (ADR-044)"),
    "process_ring.max_familiar": Setting(int, 256, "Süreç halkası tanıdık-ad sayısı (bellek sınırı); mühendislik sınırı (ADR-044)"),
    "process_ring.poll_sec": Setting(float, 0.5, "Süreç halkası yoklama aralığı (sn; 0.25-0.5); mühendislik sınırı (ADR-044)"),
    "process_ring.familiarity_half_life_sec": Setting(float, 3600.0, "Tanıdıklık yarı ömrü (sn); mühendislik sınırı (ADR-044)"),
    "kanit.disk_tavani_mb": Setting(int, 256, "Kanıt kasası disk tavanı (MB); mühendislik sınırı (ADR-044)"),
    "kanit.index_read_tries": Setting(int, 3, "Kilitli indeks okuma denemesi; mühendislik sınırı (ADR-044)"),
    "kanit.index_read_retry_sec": Setting(float, 0.2, "İndeks okuma yeniden deneme beklemesi (sn); mühendislik sınırı (ADR-044)"),
    "proc_logs.disk_tavani_mb": Setting(int, 256, "data/proc_logs disk tavanı (MB); mühendislik sınırı (ADR-044)"),
    "web.section_chars": Setting(int, 6000, "web_read bölüm boyu (karakter); mühendislik sınırı (ADR-044)"),
    "web.read_timeout_sec": Setting(float, 20.0, "HTTP okuma zaman aşımı (sn); mühendislik sınırı (ADR-044)"),
    "web.max_bytes": Setting(int, 31457280, "Yanıt boyutu sınırı (bayt); mühendislik sınırı (ADR-044)"),
    "web.weak_text_chars": Setting(int, 200, "Bundan ince statik metin tarayıcıda çizilir (karakter); mühendislik sınırı (ADR-044)"),
    "web.doc_cache": Setting(int, 32, "Önbellekteki son belge sayısı; mühendislik sınırı (ADR-044)"),
    "browser.render_goto_ms": Setting(int, 25000, "Sayfa açma zaman aşımı (ms); mühendislik sınırı (ADR-044)"),
    "browser.render_idle_ms": Setting(int, 4000, "Ağ boşta bekleme (ms); mühendislik sınırı (ADR-044)"),
    "browser.render_timeout_sec": Setting(float, 150.0, "Çizim + engel kontrolü toplam süre (sn); mühendislik sınırı (ADR-044)"),
    "browser.download_start_ms": Setting(int, 20000, "İndirme olayı başlama bekleme (ms); mühendislik sınırı (ADR-044)"),
    "browser.download_timeout_sec": Setting(float, 1800.0, "Tek indirme toplam süre (sn); mühendislik sınırı (ADR-044)"),
    "browser.click_ms": Setting(int, 2500, "Tek kapatma tıklaması süresi (ms); mühendislik sınırı (ADR-044)"),
    "research.search_results": Setting(int, 8, "Sorgu başına arama sonucu; mühendislik sınırı (ADR-044)"),
    "research.plan_max_tokens": Setting(int, 1500, "Plan çıktı bütçesi (token); mühendislik sınırı (ADR-044)"),
    "research.synth_max_tokens": Setting(int, 6000, "Sentez çıktı bütçesi (token); mühendislik sınırı (ADR-044)"),
    "research.summary_max_tokens": Setting(int, 1500, "Özet çıktı bütçesi (token); mühendislik sınırı (ADR-044)"),
    "research.read_workers": Setting(int, 4, "Araştırmada aynı anda okunup özetlenen sayfa sayısı; mühendislik sınırı (ADR-044): sağlayıcı hız sınırı + llm_gateway kaçak döngü sigortası (research_extract dk başına 90)"),
    "research.batch_pages": Setting(int, 6, "Araştırmada bir okuma dalgasındaki sayfa sayısı; her dalgadan sonra 'yeterli mi' hükmü sorulur; mühendislik sınırı (ADR-044), sayfa tavanı DEĞİL"),
    "research.llm_timeout_sec": Setting(float, 120.0, "Araştırma model çağrısı zaman aşımı (sn); mühendislik sınırı (ADR-044)"),
    # Tur içi bakış (core/turn/look_ahead.py, core/brain_exec.py): anlama "ekran" dediğinde ilk araç çağrısı bakışı taşır.
    "turn.look_ahead": Setting(bool, True, "Anlama isteğin ekranla ilgili olduğunu söylediğinde (yetenek ailesi 'ekran') araç şeridinin İLK model çağrısı taze bir ekran bakışını (see_screen'in aynı görüntüsü ve başlığı) zaten taşır; model bakmak için ayrı bir çağrı harcamaz. Kapalıyken her şey eskisi gibi (see_screen'i model çağırır; geri alma bayrağı)"),
    "turn.look_ahead_wait_sec": Setting(float, 1.5, "Önden alınan bakışı turun beklediği en çok süre (sn); aşılırsa tur bakışsız eskisi gibi sürer; mühendislik sınırı (ADR-044)"),
    "turn.look_tree_fact": Setting(bool, True, "see_screen sonucunun 'Öndeki pencere' satırına pencerenin UI Automation ağacı hakkında bir olgu ekle (boş ağaç / N öğe); kapalıyken satır da sorgu da yok (geri alma bayrağı)"),
    "turn.look_tree_sec": Setting(float, 0.4, "Kontrol ağacı yoklamasının en çok süresi (sn; ekran yakalamayla yan yana çalışır, dolarsa olgu hiç yazılmaz); mühendislik sınırı (ADR-044)"),
    "resources.p0_wait_sec": Setting(float, 3.0, "Canlı tur süren eylemi bu kadar bekler (sn); mühendislik sınırı (ADR-044)"),
    "resources.sticky_sec": Setting(float, 20.0, "Boşta yapışkan EL kirası bekçisi (sn); mühendislik sınırı (ADR-044)"),
    "resources.wait_tick_sec": Setting(float, 0.25, "İptal/bekçi kontrol adımı (sn); mühendislik sınırı (ADR-044)"),
    "resources.typing_pause_sec": Setting(float, 1.5, "Eray yazmaya ara verdi eşiği (sn); mühendislik sınırı (ADR-044)"),
    "resources.own_input_slack_sec": Setting(float, 0.15, "Lucy'nin kendi girdi pencerelerinde pay (sn); mühendislik sınırı (ADR-044)"),
    "resources.own_input_ring": Setting(int, 64, "Kendi girdi pencere halkası boyu; mühendislik sınırı (ADR-044)"),
    "hands.drift_counts": Setting(int, 40, "Eray'ın elini hissetme: bir 0,25 sn'lik dilimde bu kadar ham fare sayımının altındaki oynama 'dokunuş' sayılmaz (sensör gürültü eşiği, yaklaşık 1 mm); mühendislik sınırı (ADR-044)"),
    # Oyun oturumu (core/play; tasarım: .superpowers/sdd/2026-12-11-limit-run/PLAY_LOOP_DESIGN.md). Hepsi mühendislik
    # sayısı (ADR-044): ne zaman/ne kadar oynanacağını belirlemez, Lucy'nin gördüğü kareyi ve istem boyunu sınırlar.
    "play.frame_long_edge": Setting(int, 1568, "Oyun karesinin uzun kenarı (px); kare bu boyuta küçültülür, HUD yazısı okunsun (Sonnet 5.5 en çok 2576 px alır; 1568x882 ≈ 1.8k görüntü tokeni, 1024x576 ≈ 0.8k); mühendislik sınırı (ADR-044)"),
    "play.jpeg_quality": Setting(int, 80, "Oyun karesinin JPEG kalitesi (1-95); mühendislik sınırı (ADR-044)"),
    "play.history_tokens": Setting(int, 1200, "Oyun çağrısındaki kayan geçmiş için yaklaşık token bütçesi; dolunca en eski girdiler düşer; mühendislik sınırı (ADR-044)"),
    "play.notes_max_chars": Setting(int, 8000, "Oyun çağrısına konan kendi oyun notunun en çok karakteri (≈2k token); uzunsa olgu olarak söylenir, kısaltmak Lucy'nin kararı; mühendislik sınırı (ADR-044)"),
    # Çekirdek hile koruması DUYUSU (perception/anticheat.py): "korumalı bir oyun açık" bir olgudur; hiçbir şeyi engellemez (Eray 2026-12-15).
    # İki ayar JSON metnidir (SETTINGS yalnız skaler tutar). Yerleşik tablonun ÜSTÜNE eklenir.
    "play.kernel_ac_on_demand": Setting(str, '["EasyAntiCheat", "EasyAntiCheat_EOS", "BEService", "FACEIT"]', "Yalnız oyunu çalışırken çalışan çekirdek hile koruma hizmetleri (JSON listesi): biri çalışıyorsa korumalı bir oyun açıktır (olgu; hiçbir şeyi engellemez). Yerleşik tablonun üstüne eklenir (azaltılamaz); sensör verisi, mühendislik (ADR-044)"),
    "play.kernel_ac_guarded": Setting(str, '{"vgc": ["VALORANT", "League of Legends", "LeagueClient"]}', "Açılıştan beri hep çalışan koruma hizmeti -> koruduğu süreç adı önekleri (JSON sözlüğü; büyük/küçük harf farkı yok): hizmet çalışıyor VE önek taşıyan bir süreç çalışıyorsa korumalı bir oyun açıktır (olgu; hiçbir şeyi engellemez). Yerleşik tablonun üstüne eklenir (azaltılamaz); sensör verisi, mühendislik (ADR-044)"),
    # Oyun oturumu: açma anahtarı ve mühendislik sayıları (PLAY_LOOP_DESIGN s.5, s.7; ADR-044: davranış saati değil).
    "play.enabled": Setting(bool, False, "Oyun oturumu aracı (`play_session`) Lucy'nin elinde: Eray 'sen oyna, ben geliyorum' dediğinde Lucy oyun penceresini kare kare görüp girdi eliyle oynar. Kapalıyken araç hiçbir kanalda görünmez; araç listesi açılışta kurulur, değişince yeniden başlat; rehearsal geçene kadar varsayılan KAPALI", prefs=True),
    "play.max_wait_sec": Setting(float, 60.0, "`bekle` elinin üst sınırı (sn); mühendislik sınırı (ADR-044), Lucy'nin ne kadar bekleyeceğini belirlemez"),
    "play.collision_quiet_sec": Setting(float, 0.6, "Eray'ın bilinçli fiziksel girdisinden sonra oturumun girdi göndermeden bekleyeceği sessizlik (sn): bir klavyenin aynı anda tek sahibi olur; mühendislik sınırı (ADR-044)"),
    "play.session_usd_fuse": Setting(float, 5.0, "Bir oyun oturumunun tahmini toplam harcaması (USD) bunu aşarsa oturum biter: kaçak döngü koruması, kota değil; Eray belirler (PLAY_LOOP_DESIGN s.5)"),
    "play.effort": Setting(str, "medium", "Oyun karar çağrısının varsayılan düşünme düzeyi (low/medium/high): Lucy `derinlik` alanıyla kendi düzeyini seçene kadar bu geçerlidir, seçince onunki geçer; kalite kısılmaz (düşük düzey gerçek zamanlı gecikme içindi, Lucy yine seçebilir); mühendislik varsayılanı"),
    "play.save_frames": Setting(bool, False, "Oyun karelerini `data/play_frames/` altına kaydet (yalnız rehearsal ölçümü için; en yeni 200 kare tutulur); varsayılan KAPALI"),
    "hands.sense_enabled": Setting(bool, True,"Eray'ın ellerini fiziksel girdiden (Raw Input) hisset; kapalıyken ya da sensör yokken eski GetLastInputInfo tiki kullanılır (geri alma bayrağı)"),
    # "Ekran girdiden sonra ne yaptı" olgusu (perception/screen_delta.py): hepsi algılama / mühendislik sayısı (ADR-044),
    # davranış saati değil; Lucy ne anlama geldiğine kendisi karar verir (ADR-073).
    "hands.screen_fact": Setting(bool, True, "Her girdi eli sonucuna 'ekran girdiden sonra ne yaptı' olgusunu ekle (girdi öncesi/sonrası küçük gri kareler); kapalıyken satır da gecikme de yok (geri alma bayrağı)"),
    "hands.eray_active_sec": Setting(float, 20.0, "Eray'ın eli bu kadar saniye içinde klavyede/faredeyse bilgisayarı kullanıyor sayılır (ön pencere ona geri verilir); duyu eşiği, mühendislik (ADR-044)"),
    "hands.screen_pre_gap_sec": Setting(float, 0.1, "Girdiden önce iki kare arası bekleme (ekran zaten hareketli mi?); algılama süresi, mühendislik sayısı (ADR-044)"),
    "hands.screen_settle_sec": Setting(float, 0.35, "Girdiden sonra son kareden önce ekranın oturmasını bekleme; algılama süresi, mühendislik sayısı (ADR-044)"),
    "hands.screen_thumb_w": Setting(int, 160, "Ekran karesi küçük resminin genişliği (piksel; yükseklik oranla); algılama çözünürlüğü, mühendislik sayısı (ADR-044)"),
    "hands.screen_box_px": Setting(int, 160, "Tıklanan noktanın etrafındaki karenin kenarı (ekran pikseli); algılama sayısı, mühendislik (ADR-044)"),
    "hands.screen_box_thumb": Setting(int, 24, "Tıklanan bölge küçük resminin kenarı (piksel); algılama çözünürlüğü, mühendislik (ADR-044)"),
    "hands.screen_pixel_diff": Setting(int, 12, "İki karede bir piksel 'değişti' sayılması için gri seviye farkı (0-255); sıkıştırma/gürültü eşiği, mühendislik (ADR-044)"),
    "hands.screen_still_frac": Setting(float, 0.005, "Tüm ekranda değişen piksel oranı bunun altındaysa 'durgun / değişmedi' denir; algılama eşiği, mühendislik (ADR-044)"),
    "hands.screen_box_still_frac": Setting(float, 0.02, "Tıklanan bölgede aynı eşik (küçük alan, daha geniş pay); algılama eşiği, mühendislik (ADR-044)"),
    "hands.screen_black_max": Setting(int, 8, "Karenin en parlak pikseli bunun altındaysa kare 'siyah / yakalanamadı' sayılır (tam ekran oyunlar siyah yakalanır); algılama eşiği, mühendislik (ADR-044)"),
    # Odaksız eller (tools/uia_hands.py, FOCUS_FREE_HANDS_DESIGN): adlandırılmış öğe önce UIA deseniyle (Invoke / Toggle /
    # Select / SetValue ...) işlenir; imleç, odak ve pano alınmaz. Canlı provadan geçene kadar KAPALI.
    "hands.focus_free": Setting(bool, True, "click_ui_element / type_into_ui_element önce UIA deseniyle (imleç, odak ve pano almadan) çalışır, olmazsa imleç-geri-koyan tık / giriş eli; kapalıyken eski pyautogui yolu (geri alma bayrağı; canlı prova 2026-12-15 geçti, AÇIK)", prefs=True),
    "kirmizi_cizgi.gui_hizli": Setting(bool, True, "Eray'ın istediği işte sıradan masaüstü girdi adımı (tık, yazı, tuş) yargıca sorulmaz; yalnız ödeme alanı/çerçevesi, Gezgin silmesi ve terminal Enter yapısal çizgi kalır, gerisi Lucy'nin kendi muhakemesi (Eray 12-15: 'her hareket güvenlik taramasından geçmesin'; geri alma bayrağı)"),
    # Hands v2 (core/hands, docs/HANDS_V2_DESIGN.md): the native Anthropic computer tool for a brain that can see.
    "hands.executor": Setting(bool, True, "Pencerede yapılan GUI işini Lucy `ekranda_yap` ile yalın bir yürütücüye verir (kendi kısa istemi, az araç, düşük effort, toplu eylem); kapalıyken Lucy `computer` aracını kendisi kullanır (geri alma bayrağı)"),
    "hands.executor_model": Setting(str, "deploy:deepseek-ai/deepseek-v4.1-flash-1214", "Yürütücünün modeli (`provider:model`); boş = beynin görebilen modeli (Bedrock Sonnet). Varsayılan DeepSeek V4.1 Flash 1214 (görüntü görür, ucuz, hızlı; ağ geçidi zinciri Sonnet'e düşer)"),
    "hands.lean": Setting(bool, True, "Yalın el (core/hands/lean.py): pencere işi önce TEK kısa model çağrısıyla (ağaç girer, kısa komut satırları çıkar, sonucu kod doğrular; DeepSeek 1214 düşünmesiz ~0.7 sn) ya da Lucy'nin kendi yazdığı satırlarla (`adimlar`, model çağrısı yok) yapılır; olmazsa tam yürütücü devralır. AÇIK 12-16: günlük set (canlı, 2. monitör) Not Defteri 90 sn -> 7.4 sn, Hesap Makinesi 13.6 -> 5.6 sn, Karakter Eşlem kaldı -> 6.9 sn, Ayarlar 10 -> 7 sn; eski yürütücü 3/4, yalın el 4/4 (Paint piksel işi tam yürütücüde). Geri alma bayrağı", env="JARVIS_HANDS_LEAN"),
    "hands.preread": Setting(bool, True, "Konuşma başlarken ön plandaki pencere denetim adlarını arka planda oku"),
    "hands.lean_model": Setting(str, "deploy:deepseek-ai/deepseek-v4.1-flash-1214", "Yalın elin modeli (`provider:model`). Ölçüm 12-16, gerçek Hesap Makinesi isteği, düşünme kapalı: Deploy DeepSeek 1214 0.67 sn doğru; 1017 1.1-1.7; Gemini 3.5 Flash 1.25-1.5; Groq gpt-oss-20b 0.5 sn ama yanlış düğmeler. Eray 12-16: eller Lucy'nin konuşma kesesini (Bedrock Sonnet) yemez: amaç `eller_yalin` ucuz zincirde, Sonnet yok", env="JARVIS_HANDS_LEAN_MODEL"),
    "hands.backend": Setting(str, "cua", "Yürütücünün elleri: `cua` = Cua Driver (arka planda UIA, tek çağrıda adım listesi, Eray'ın faresini/odağını almaz); `pixel` = eski ekran görüntüsü + tek piksel eylemi döngüsü (sürücü yoksa kendiliğinden pixel)"),
    "hands.computer_tool": Setting(bool, True, "Görebilen beyin (Claude 4.6) ekran işlerini yerel `computer` aracıyla yapar: ekran görüntüsü koordinatında tık/yazı/tuş/kaydırma/sürükleme/zoom, her eylemden sonra taze görüntü; eski see_screen/ızgara araçları o turda gizlenir (geri alma bayrağı)"),
    "hands.uia_settle_sec": Setting(float, 0.35, "UIA desen çağrısından sonra ön pencereyi izleme süresi (sn): bazı uygulamalar kendi penceresini çağrı döndükten SONRA öne alır (WinForms, canlı prova 2026-12-15); izlenmezse odak Eray'a geri verilemez; mühendislik sınırı (ADR-044)"),
    "hands.uia_call_wait_sec": Setting(float, 2.0, "UIA desen çağrısının sonucunu bekleme süresi (sn); Invoke modal diyalog açan bir düğmede çağrıyı tutar, süre dolunca sonuç 'çağrı sürüyor' olgusunu söyler; mühendislik sınırı (ADR-044)"),
    "hands.setvalue_max_chars": Setting(int, 20000, "UIA SetValue ile tek seferde yazılacak en büyük değer (karakter); üstü klavye yoluna düşer; mühendislik sınırı (ADR-044)"),
    "sysinspect.list_limit": Setting(int, 200, "Sistem denetimi liste çıktı sınırı; mühendislik sınırı (ADR-044)"),
    "sysinspect.str_limit": Setting(int, 300, "Sistem denetimi metin sınırı; mühendislik sınırı (ADR-044)"),
    "sysinspect.event_query_timeout_sec": Setting(float, 8.0, "Olay günlüğü sorgu zaman aşımı (sn); mühendislik sınırı (ADR-044)"),
    # ---- Görme ----
    "vision.fast_model": Setting(str, "qwen/qwen3-vl-8b-instruct", "Hızlı görme modeli", env="JARVIS_FAST_VISION_MODEL"),
    "vision.screen_model": Setting(str, "google/gemini-3.5-flash-lite", "Ekran görme modeli", env="JARVIS_SCREEN_VISION_MODEL"),
    # ---- Hitap filtresi ----
    "addressee.other_names": Setting(str, "", "Cümle başında geçince başkasına söylenmiş sayılacak isimler (virgülle)", prefs=True),
    # ---- Omni-Watch (algı) ----
    "omni.enabled": Setting(bool, False, "7/24 ekran+ses algısı (RAM halkası, 0 token ön eleme)", prefs=True),
    "beden.refleks": Setting(bool, True, "Reflex layer (0 tokens, vision 8C.6): a sudden sound / mouse rush / screen jolt moves her eyes or startles her through her inner state, no model call; off = she never reflexes", prefs=True),
    "beden.etkinlik_bakisi": Setting(bool, True, "Activity gaze (vision gap #5, body/activity_gaze): while a screen tool really runs her eyes are on the window / monitor it works on, released when it ends; off = no activity target (idle cursor follow, reflex and her own look stay)", prefs=True),
    "beden.anlama_oynatir": Setting(bool, False, "ROLLBACK switch (one release): on = the understanding moves her body in code when Eray asks her to sit / lie down / stand up (the pre-2026-12-12 behaviour, her posture tags play only when he asked). Off (default) = sitting, lying and standing are her own hand: a posture tag in her reply goes to the posture authority as her own decision, the understanding only records his request as a hold. Environment only (JARVIS_BEDEN_ANLAMA_OYNATIR)"),
    "perception.touch_gate": Setting(bool, True, "Dokunma kanıt kapısı: sallama yalnız gerçekten tutulurken, hayalet dürtme yok (ADR-033)", prefs=True),
    "understanding.enabled": Setting(bool, True, "Anlama çekirdeği (ADR-043): Eray'ın sözü bağlamıyla anlaşılır; kapalıyken onay istenen işler yapılmaz, kurallar yalnız beynin aracıyla uygulanır", prefs=True),
    "thin_core.enabled": Setting(bool, True, "Doğrudan yazılı tur, yanıt sonrası duygu ve kayıt", env="JARVIS_THIN_CORE_ENABLED"),
    "thin_core.voice": Setting(bool, True, "Sesli turda ilk araç çağrısını anlamayla birlikte hazırla", env="JARVIS_THIN_VOICE"),
    "presence.enabled": Setting(bool, True, "Varlık otoritesi: Eray yokken/boştayken Lucy kendiliğinden sesli konuşmaz; dönüşü fark eder (ADR-032)", prefs=True),
    "presence.away_model_calls": Setting(bool, False, "Eray bilgisayarın başında DEĞİLKEN (varlık `away`) Lucy'nin kendiliğinden model çağrısı (yaşam döngüsü `yasam`, tanışıklık değerlendirmesi `tanima`) yapıp yapmayacağı. Varsayılan KAPALI: Eray yokken kredi harcanmaz, yerel şeyler (jest, boşta animasyon) sürer; Eray'ın sebep olduğu çağrılar (tur, dürtme/davet, gerçek dönüş anı, vakti gelen hatırlatma) etkilenmez. Eray ('kurcalamayı ileride açarız') kendi hayatını yokken de açmak isteyince bu anahtar açılır", prefs=True, env="JARVIS_AWAY_MODEL_CALLS"),
    "affect.v2": Setting(bool, True, "Duygu otoritesi v2: nedenli duygu bloğu, kırgınlık defteri, şefkatte yumuşak/kısık ses (ADR-031)", prefs=True),
    "laughter.enabled": Setting(bool, False, "Gerçek gülme algısı (YAMNet, gölge mod: yalnız ölçer/loglar)", prefs=True),
    "laughter.threshold": Setting(float, 0.35, "Gülme sayılacak YAMNet olasılığı (laugh_probe ile ayarlanır)", prefs=True),
    "omni.hide_self_from_capture": Setting(bool, True, "Lucy'nin penceresi ekran görüntülerinden gizlensin (kapatınca SS'de görünür; yeniden başlatma gerekir)", prefs=True),
    "omni.tick_sec": Setting(float, 1.0, "Ekran fark kontrol aralığı (sn)", prefs=True),
    "omni.frame_sec": Setting(float, 1.0, "Halkaya kare ekleme aralığı (sn)", prefs=True),
    "omni.change_threshold": Setting(float, 0.035, "SCREEN_CHANGED için en az piksel farkı", prefs=True),
    # Ekran Durumu (ADR-043 A4): değişimde net görme + izlerken hızlı duyma. Bütçe tavanı yok; kaçak döngü sigortası var.
    "screen.vision_on_change": Setting(bool, True, "Medya sayfası değişince/oynarken medya penceresine bakılsın", prefs=True),
    "screen.vision_width": Setting(int, 1280, "Bakılan pencere karesinin en fazla genişliği (px)", prefs=True),
    "screen.vision_max_tokens": Setting(int, 160, "Bakış cevabının en fazla token'ı (sahne + okunan yazılar)", prefs=True),
    "screen.listen_while_watching": Setting(bool, True, "Medya oynamaya başlayınca sistem sesi dökümü kendiliğinden başlar", prefs=True),
    "watch.chunk_sec": Setting(float, 6.0, "İzlerken ses dökümü parça uzunluğu (sn; eskiden 14)", prefs=True),
    # ---- Sunucu ----
    "server.lan": Setting(bool, True, "Telefon/LAN erişimi (kapalıysa sunucu yalnız 127.0.0.1'i dinler)", prefs=True),
    "upload.max_mb": Setting(int, 200, "Telefondan yüklenebilecek en büyük dosya (MB)"),
    "upload.dir": Setting(str, "", "Yükleme klasörü (boş = Masaüstü/Jarvis Yüklemeleri)"),
    # ---- Kendiliğinden konuşma (preferences.json ile de ayarlanabilir) ----
    "watch.react": Setting(bool, True, "Video izlerken kendiliğinden yorum", prefs=True),
    # ---- Canlı söz (docs: .superpowers/sdd/2026-12-11-limit-run/LIVING_SPEECH_DESIGN.md) ----
    "canli_soz.enabled": Setting(bool, True, "Canlı söz ana anahtarı: AÇIKKEN konuşma akışı en çok bir cümle ilerisini sentezler, cümleler ayrı klipler olur ve söz sürerken ekran değişirse Lucy sözünü yeniden düşünebilir; KAPALIYKEN eski davranış aynen (tüm cevap peşinen sentezlenir, 220 karakterden kısa söz tek klip, izleyici ve bekleme yok)", prefs=True),
    "canli_soz.ahead_sec": Setting(float, 2.0, "Mühendislik sayısı (ADR-044): sırada bekleyen + çalmakta olan sesin bu süreden azaldığında sıradaki cümle sentezlenir (TTS p90 ~2 sn'yi kapsar; davranışı yönetmez)"),
    "canli_soz.poll_sec": Setting(float, 0.5, "Mühendislik sayısı (ADR-044): söz sürerken ekran değişimini yoklama aralığı (algı örnekleme hızı)"),
    "canli_soz.hold_max_sec": Setting(float, 1.0, "Mühendislik sayısı (ADR-044): cümle sınırında, süren bir karar için en çok bu kadar beklenir (donma güvenliği)"),
    "canli_soz.timeout_sec": Setting(float, 4.0, "Mühendislik sayısı (ADR-044): söz sürerken yeniden düşünme model çağrısının zaman aşımı (donma güvenliği)"),
    "canli_soz.hamming_min": Setting(int, 12, "Mühendislik sayısı (ADR-044): iki ekran karesi arasında (64 bitlik dHash) bu kadar bit farkı görsel değişim sayılır (algı eşiği)"),
    "canli_soz.hamming_margin": Setting(int, 6, "Mühendislik sayısı (ADR-044): ekranın kendi hareketliliğinin (aynı zaman aralığındaki %90'lık fark) üstünde gereken pay (algı eşiği)"),
    "canli_soz.persist_frames": Setting(int, 2, "Mühendislik sayısı (ADR-044): görsel değişimin art arda kaç karede sürmesi gerekir (bir parlama değişim sayılmaz; algı eşiği)"),
    "canli_soz.pace_window_sec": Setting(float, 30.0, "Mühendislik sayısı (ADR-044): ekranın hızını (kaç kez belirgin değişti) ölçerken geriye bakılan pencere"),
    # ---- Anlık seyirci (docs: .superpowers/sdd/2026-12-11-limit-run/SPECTATOR_DESIGN.md) ----
    "seyirci.enabled": Setting(bool, False, "Anlık seyirci ana anahtarı: AÇIKKEN Eray bir şey izlerken / oyun oynarken hızlı his (saniyede ~8 küçük kare + ses seviyesi; yalnız olgu üretir, 0 token) ani ekran / ses anlarını yakalar, refleks gözü o ana çevirir ve Lucy'nin yaşam döngüsü o anın iki karesiyle bir bakış atabilir (söz yine onun kararı); KAPALIYKEN bugünkü davranış aynen", prefs=True),
    "seyirci.sample_hz": Setting(float, 8.0, "Mühendislik sayısı (ADR-044): hızlı his örnekleme hızı (Hz); algı çözünürlüğü, davranışı yönetmez"),
    "seyirci.game_sample_hz": Setting(float, 4.0, "Mühendislik sayısı (ADR-044): Eray oyun oynarken hızlı hissin en yüksek örnekleme hızı (Hz); oyunda her örnek tam bir GPU->CPU kopyası, önce onun FPS'i; davranışı yönetmez"),
    "seyirci.settle_max_sec": Setting(float, 0.4, "Mühendislik sayısı (ADR-044): ani değişimden sonra 'sonra' karesi için ekranın durulmasını en çok bu kadar bekle (sn)"),
    "seyirci.frame_long_edge": Setting(int, 1024, "Mühendislik sayısı (ADR-044): bakış karelerinin uzun kenarı (px; ~1k görüntü tokeni)"),
    "seyirci.grab_method": Setting(str, "dxgi", "Mühendislik sayısı (ADR-044): hızlı his kare yakalama yöntemi: dxgi (dxcam ile DXGI masaüstü kopyalama; ekranda değişiklik yoksa 'yeni kare yok' der, ölçüm ~2 ms ve ~%0.2 CPU) / gdi (StretchBlt ile küçültme, ~20 ms) / mss (tüm monitör + seyreltme, ~20 ms); tools/fast_sense_probe.py üçünü ölçer; dxgi kurulamazsa kendiliğinden gdi'ye, gdi hata verirse mss'e düşer"),
    "seyirci.grab_ms_max": Setting(float, 6.0, "Mühendislik sayısı (ADR-044): dxgi ile gelen karelerin p90 yakalama süresi bunu aşarsa örnekleyici hızını yarıya indirir (oyunun FPS'ine zarar vermemek için); 'yeni kare yok' yanıtları sayılmaz"),
    "seyirci.grab_ms_max_slow": Setting(float, 25.0, "Mühendislik sayısı (ADR-044): gdi / mss yedek yöntemleri için aynı sınır (ölçüm: p90 ~20 ms; dxgi'nin sıkı sınırı onlara uygulanırsa hep en düşük hızda kalırlardı)"),
    "seyirci.yogunluk_pencere_sn": Setting(float, 20.0, "Algı sayısı (ADR-044): Lucy'nin bakışındaki 'ekran / oyun sesi son N sn'de ne kadar hareketliydi' olgusunun penceresi (sn); davranışı yönetmez, ne zaman konuşacağı onun kararı"),
    "seyirci.sakin_ses_sn": Setting(float, 4.0, "Algı sayısı (ADR-044): 'sakin an' olgusu için Eray'ın son anlaşılan sözünden bu kadar sn geçmiş olmalı (anlama sözün bitişinden ~1 sn sonra gelir); Lucy'nin beklettiği söz yalnız sakin bir anda çıkar"),
    "seyirci.sakin_ekran_sn": Setting(float, 3.0, "Algı sayısı (ADR-044): 'sakin an' olgusu için son ani ekran / ses değişiminden bu kadar sn geçmiş olmalı"),
    "seyirci.bekleyen_max_sn": Setting(float, 180.0, "Mühendislik sayısı (ADR-044, donma sigortası): Lucy'nin sakin bir anı bekleyen sözü bu kadar sn içinde sakin an bulamazsa düşer; düştüğü ve nedeni ona olgu olarak yazılır"),
    # ---- Arayüz ----
    "voice.level": Setting(float, 100.0, "Lucy'nin KENDİ konuşma sesi düzeyi (% — 100 normal, 10-150): her klibin sıkıştırılmış çalma düzeyinin (tipik klip ≈ -18 dBFS) üstüne çarpılır; Windows sesinden ayrı. Eray ricasıyla Lucy `system_settings action=voice` ile değiştirir; sonraki klipten itibaren, yeniden başlatmada da geçerli", prefs=True),
    "ui.click_through": Setting(bool, True, "Pencerenin çizilmediği boş yerlerinden fare tıklaması arkadaki pencereye geçer (body/hit_mask; kapatınca eski davranış: tüm pencere tıklamayı tutar; canlı okunur)", prefs=True),
    "ui.subtitles": Setting(bool, False, "Konuşurken söylenen cümle yanında altyazı olarak görünür (core/stage; varsayılan KAPALI, Eray isterse Lucy açar)", prefs=True),
}

_TRUE = {"1", "true", "on", "yes", "evet"}
_FALSE = {"0", "false", "off", "no", "hayir", "hayır", ""}


def env_name(key: str) -> str:
    s = SETTINGS.get(key)
    if s and s.env:
        return s.env
    return "JARVIS_" + key.upper().replace(".", "_")


def _coerce(t: type, value: Any) -> Any:
    if t is bool:
        if isinstance(value, bool):
            return value
        v = str(value).strip().casefold()
        if v in _TRUE:
            return True
        if v in _FALSE:
            return False
        raise ValueError(value)
    return t(value)


def _from_prefs(key: str) -> Any:
    try:
        from core import preferences

        sentinel = object()
        v = preferences.get(key, sentinel)
        return None if v is sentinel else v
    except Exception:
        return None


def get(key: str, default: Any = None) -> Any:
    """Ayarın etkin değeri. `default` yalnız tabloda olmayan anahtarlar için geçerlidir."""
    s = SETTINGS.get(key)
    if s is None:
        if default is not None:
            return default
        raise KeyError(f"bilinmeyen ayar: {key!r} (core/config.py SETTINGS'e ekleyin)")
    raw = os.getenv(env_name(key))
    if raw is not None and raw.strip() != "":
        try:
            return _coerce(s.type, raw)
        except (TypeError, ValueError):
            pass  # bozuk ortam değeri: sıradaki kaynağa düş
    if s.prefs:
        v = _from_prefs(key)
        if v is not None:
            try:
                return _coerce(s.type, v)
            except (TypeError, ValueError):
                pass
    return s.default


def source(key: str) -> str:
    """Değer nereden geldi: env | prefs | default."""
    s = SETTINGS[key]
    raw = os.getenv(env_name(key))
    if raw is not None and raw.strip() != "":
        return "env"
    if s.prefs and _from_prefs(key) is not None:
        return "prefs"
    return "default"


def describe() -> list[dict]:
    return [{"key": k, "value": get(k), "source": source(k), "env": env_name(k),
             "default": s.default, "help": s.help} for k, s in sorted(SETTINGS.items())]
