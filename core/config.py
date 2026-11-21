"""Tek ayar katmanı.

    from core import config
    config.get("router.budget_sec")      # -> 1.8 (float)
    config.get("watch.react_min_gap_sec")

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
    "agents.code_synthesis": Setting(bool, False, "LLM'in yazdığı Python'u onaysız üretip çalıştırma (işçi ajan). G-SEC (ADR-013) kapanana kadar KAPALI", prefs=True),
    "memory.clipboard_retention_days": Setting(int, 7, "Pano geçmişi kaç gün saklanır (0 = sınırsız)", prefs=True),
    # ---- Görev Motoru (ADR-041) ----
    "task_engine.enabled": Setting(bool, False, "Görev Motoru: tek istekten çok adımlı işi planlayıp kanıtla bitirme (ADR-041; S8 canlı denemesine kadar KAPALI)", prefs=True),
    "task_engine.workspace_root": Setting(str, "", "Görev projelerinin kök klasörü (boş = Belgeler\\LucyProjeleri)", prefs=True),
    "task_engine.run_free": Setting(bool, False, "ESKİ YOL (kirmizi_cizgi.v1 kapalıyken): temiz taramalı proje kodunu onaysız çalıştır (KAPALI: görev başına bir onay). Bayrak açıkken kullanılmaz: karar red_line'dan, proje kodu çalıştırma serbest (Adım 4 Görev 9)", prefs=True),
    "task_engine.speak_gap_sec": Setting(float, 60.0, "Görev sırasında iki kendiliğinden ilerleme cümlesi arası en az süre (sn)", prefs=True),
    "task_engine.max_minutes": Setting(float, 30.0, "Bir görevin en uzun süresi (dk); aşılınca dürüst başarısızlık", prefs=True),
    # ---- Kırmızı çizgi (Adım 4) ----
    # mühendislik: bir işten önce alınacak agent_journal anlık görüntüsünün toplam sınırı; aşılırsa iş geri alınamaz sayılır
    "kirmizi_cizgi.snapshot_max_mb": Setting(float, 512.0, "Üzerine yazma öncesi anlık görüntü toplam sınırı (MB; mühendislik değeri)"),
    # Görev 6: tek karar işlevi `core.redline.red_line`. Kapalıyken eski `_needs_approval` yolu birebir (Görev 11'e dek
    # varsayılan kapalı; açılış Görev 12 + Eray'ın canlı testi).
    "kirmizi_cizgi.v1": Setting(bool, True, "Onay kararı kırmızı çizgi işlevinden (S4.1/S4.2; Adım 4 sonu varsayılan AÇIK); kapalıyken eski yol (canlı test 2 sonrası silinir)"),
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
    "canlilik.v1": Setting(bool, True, "Canlılık (ADR-044, Adım 3): kendiliğinden söz dürtü motoru ve konuşma zemininden "
                           "doğar (core/mind/urges); kapalıyken eski kota/sabit sohbet kilidi yolu aynen çalışır",
                           prefs=True),
    "affect.v2": Setting(bool, True, "Duygu otoritesi v2: nedenli duygu bloğu, kırgınlık defteri, şefkatte yumuşak/kısık ses (ADR-031)", prefs=True),
    "laughter.enabled": Setting(bool, False, "Gerçek gülme algısı (YAMNet, gölge mod: yalnız ölçer/loglar)", prefs=True),
    "laughter.threshold": Setting(float, 0.35, "Gülme sayılacak YAMNet olasılığı (laugh_probe ile ayarlanır)", prefs=True),
    "omni.hide_self_from_capture": Setting(bool, True, "Lucy'nin penceresi ekran görüntülerinden gizlensin (kapatınca SS'de görünür; yeniden başlatma gerekir)", prefs=True),
    "omni.tick_sec": Setting(float, 1.0, "Ekran fark kontrol aralığı (sn)", prefs=True),
    "omni.frame_sec": Setting(float, 1.0, "Halkaya kare ekleme aralığı (sn)", prefs=True),
    "omni.change_threshold": Setting(float, 0.035, "SCREEN_CHANGED için en az piksel farkı", prefs=True),
    "omni.interest_threshold": Setting(float, 0.6, "Bu ilginçlik skorunun üstünde kolaj VLM'e bakılır", prefs=True),
    "omni.collage_per_hour": Setting(int, 30, "Saatte en fazla kolaj VLM çağrısı", prefs=True),
    # Ekran Durumu (ADR-043 A4): değişimde net görme + izlerken hızlı duyma. Bütçe tavanı yok; kaçak döngü sigortası var.
    "screen.vision_on_change": Setting(bool, True, "Medya sayfası değişince/oynarken medya penceresine bakılsın", prefs=True),
    "screen.vision_refresh_sec": Setting(float, 12.0, "Oynarken sahne değiştiyse en geç bu kadar sn'de yeniden bakılır", prefs=True),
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
    "watch.react_min_gap_sec": Setting(float, 25.0, "İki izleme yorumu arası en az süre", prefs=True),
    "watch.react_max_per_10min": Setting(int, 6, "10 dakikada en fazla yorum", prefs=True),
    "watch.react_max_per_hour": Setting(int, 90, "Saatte en fazla yorum", prefs=True),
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
