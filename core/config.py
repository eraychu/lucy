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
    # ---- LLM ağ geçidi ----
    "llm.brain": Setting(str, "deepseek", "Lucy'nin beyni: 'deepseek' (varsayılan; Claude zincirlerden çıkar) | "
                         "'claude' (rol zincirinin başında Claude; ANTHROPIC_API_KEY gerekir). Geçişi Eray yapar",
                         env="JARVIS_LLM_BRAIN"),
    "llm.timeout": Setting(float, 60.0, "LLM çağrısı varsayılan zaman aşımı (sn)", env="JARVIS_LLM_TIMEOUT"),
    "llm.runaway_per_min": Setting(int, 90, "Kaçak döngü sigortası: bir amaç 60 sn'de bundan fazla model çağırırsa devre kesilir (bütçe tavanı DEĞİL)"),
    "llm.stream_read_timeout": Setting(float, 12.0, "Akışta ilk parça/parçalar arası azami bekleme (sn); aşılırsa yedek sağlayıcı"),
    "llm.key_cooldown_429": Setting(float, 30.0, "429 sonrası anahtar soğuma (sn)", env="JARVIS_KEY_COOLDOWN_429"),
    "llm.key_cooldown_err": Setting(float, 10.0, "Hata sonrası anahtar soğuma (sn)", env="JARVIS_KEY_COOLDOWN_ERR"),
    "llm.key_cooldown_max": Setting(float, 600.0, "Azami anahtar soğuma (sn)", env="JARVIS_KEY_COOLDOWN_MAX"),
    "metrics.daily_token_budget": Setting(int, 0, "Günlük token bütçesi (0 = sınırsız)", env="JARVIS_DAILY_TOKEN_BUDGET"),
    "prompt.dynamic_budget_chars": Setting(int, 9000, "Dinamik bağlam (bellek, bilinç, görevler…) üst sınırı (karakter)"),
    "prompt.section_cap_chars": Setting(int, 3000, "Tek dinamik bölüm üst sınırı (karakter)"),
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
    "kirmizi_cizgi.disa_giden": Setting(str, "taslak", "Eray adına dışa giden iş: 'taslak' (K13: Lucy hazırlar, Eray "
                                        "gönderir) | 'onay' (içerik gösterilerek sorulur)"),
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
    "yasam.v1": Setting(bool, True, "Yaşam motoru (Y1, ADR-058): kendiliğinden davranış fayda hakeminden; kapalıyken "
                        "Lucy kendiliğinden hiçbir şey başlatmaz (sigorta; eski yol yok)"),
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
    "research.llm_timeout_sec": Setting(float, 120.0, "Araştırma model çağrısı zaman aşımı (sn); mühendislik sınırı (ADR-044)"),
    "resources.p0_wait_sec": Setting(float, 3.0, "Canlı tur süren eylemi bu kadar bekler (sn); mühendislik sınırı (ADR-044)"),
    "resources.sticky_sec": Setting(float, 20.0, "Boşta yapışkan EL kirası bekçisi (sn); mühendislik sınırı (ADR-044)"),
    "resources.wait_tick_sec": Setting(float, 0.25, "İptal/bekçi kontrol adımı (sn); mühendislik sınırı (ADR-044)"),
    "resources.typing_pause_sec": Setting(float, 1.5, "Eray yazmaya ara verdi eşiği (sn); mühendislik sınırı (ADR-044)"),
    "resources.own_input_slack_sec": Setting(float, 0.15, "Lucy'nin kendi girdi pencerelerinde pay (sn); mühendislik sınırı (ADR-044)"),
    "resources.own_input_ring": Setting(int, 64, "Kendi girdi pencere halkası boyu; mühendislik sınırı (ADR-044)"),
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
    "perception.touch_gate": Setting(bool, True, "Dokunma kanıt kapısı: sallama yalnız gerçekten tutulurken, hayalet dürtme yok (ADR-033)", prefs=True),
    "understanding.enabled": Setting(bool, True, "Anlama çekirdeği (ADR-043): Eray'ın sözü bağlamıyla anlaşılır; kapalıyken onay istenen işler yapılmaz, kurallar yalnız beynin aracıyla uygulanır", prefs=True),
    "presence.enabled": Setting(bool, True, "Varlık otoritesi: Eray yokken/boştayken Lucy kendiliğinden sesli konuşmaz; dönüşü fark eder (ADR-032)", prefs=True),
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
