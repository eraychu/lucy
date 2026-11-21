"""Araç adı → insan dilinde etkinlik (CT1 B1, canlı test 1 bulgu 10).

Durum metni (`brain._set_status`) ve Lucy'nin "ne yapıyorsun" cevabı ham araç adını (`get_active_context`)
taşımaz. Bu sözlük yalnız biçim eşlemesidir, karar değildir (ADR-043): hangi aracın çalışacağına beyin karar verir;
burada yalnız o işin okunur adı var. Bilinmeyen araç → genel "bir iş yapıyorum" (adı hiçbir zaman sızmaz).
"""

_LABELS = {
    "web_search": "internette arıyorum",
    "browser_open": "tarayıcıda sayfa açıyorum",
    "browser_state": "tarayıcıdaki sayfaya bakıyorum",
    "browser_click": "tarayıcıda tıklıyorum",
    "browser_type": "tarayıcıya yazıyorum",
    "browser_scroll": "sayfayı kaydırıyorum",
    "browser_back": "önceki sayfaya dönüyorum",
    "browser_close": "tarayıcı sekmesini kapatıyorum",
    "browser_tab": "tarayıcı sekmesiyle uğraşıyorum",
    "page_state": "sayfanın durumuna bakıyorum",
    "delete_file": "dosyayı siliyorum",
    "restore_file": "dosyayı geri getiriyorum",
    "forget_all_memory": "hafızamı temizliyorum",
    "close_app": "uygulamayı kapatıyorum",
    "list_dir": "klasöre bakıyorum",
    "search_files": "dosyaları arıyorum",
    "read_file": "dosyayı okuyorum",
    "write_file": "dosyaya yazıyorum",
    "edit_file": "dosyayı düzenliyorum",
    "open_target": "bir şey açıyorum",
    "media_control": "medyayı ayarlıyorum",
    "screen_click": "ekranda tıklıyorum",
    "get_active_context": "açık pencereye bakıyorum",
    "get_context_snapshot": "açık pencereye bakıyorum",
    "run_powershell": "bilgisayarda komut çalıştırıyorum",
    "start_background_task": "arka planda bir iş başlatıyorum",
    "list_background_tasks": "arka plandaki işlere bakıyorum",
    "cancel_background_task": "arka plandaki bir işi durduruyorum",
    "schedule_job": "bir işi zamanlıyorum",
    "list_scheduled_jobs": "zamanlanmış işlere bakıyorum",
    "cancel_scheduled_job": "zamanlanmış bir işi iptal ediyorum",
    "watch_context": "ne izlediğine bakıyorum",
    "start_video_commentary": "videoyu birlikte izlemeye hazırlanıyorum",
    "stop_video_commentary": "video yorumlarını bırakıyorum",
    "see_screen": "ekrana bakıyorum",
    "see": "ekrana bakıyorum",
    "screenshot": "ekrana bakıyorum",
    "youtube_find": "YouTube'da arıyorum",
    "open_youtube_latest": "YouTube'da video açıyorum",
    "inspect_ui_tree": "penceredeki düğmelere bakıyorum",
    "click_ui_element": "ekranda tıklıyorum",
    "type_into_ui_element": "bir kutuya yazıyorum",
    "smooth_drag": "fareyle sürüklüyorum",
    "run_multistep_plan": "çok adımlı bir işi yürütüyorum",
    "set_behavior_mode": "davranış ayarımı değiştiriyorum",
}
_UNKNOWN = "bir iş yapıyorum"

# Zamansız ad öbeği: sözde araç adı geçerken (bitmiş/takılmış işin özeti) "internet araması zaman aşımına uğradı" —
# fiil zamanı sözün kendisinde kalır, adın yerine "şu an yapıyorum" girmez.
_NOUNS = {
    "web_search": "internet araması",
    "browser_open": "sayfa açma",
    "browser_state": "sayfa okuma",
    "browser_click": "tarayıcı tıklaması",
    "browser_type": "tarayıcıya yazma",
    "browser_scroll": "sayfa kaydırma",
    "browser_back": "geri dönme",
    "browser_close": "sekme kapatma",
    "browser_tab": "tarayıcı sekmesi",
    "page_state": "sayfa durumu okuma",
    "delete_file": "dosya silme",
    "restore_file": "dosya geri getirme",
    "forget_all_memory": "hafıza temizliği",
    "close_app": "uygulama kapatma",
    "list_dir": "klasör listeleme",
    "search_files": "dosya araması",
    "read_file": "dosya okuma",
    "write_file": "dosyaya yazma",
    "edit_file": "dosya düzenleme",
    "open_target": "açma işi",
    "media_control": "medya ayarı",
    "screen_click": "ekran tıklaması",
    "get_active_context": "açık pencere okuma",
    "get_context_snapshot": "açık pencere okuma",
    "run_powershell": "komut çalıştırma",
    "start_background_task": "arka plan işi",
    "list_background_tasks": "arka plan işleri",
    "cancel_background_task": "arka plan işini durdurma",
    "schedule_job": "zamanlanmış iş",
    "list_scheduled_jobs": "zamanlanmış işler",
    "cancel_scheduled_job": "zamanlanmış işi iptal",
    "watch_context": "izleme bilgisi",
    "start_video_commentary": "birlikte izleme",
    "stop_video_commentary": "video yorumu",
    "see_screen": "ekran bakışı",
    "see": "ekran bakışı",
    "screenshot": "ekran bakışı",
    "youtube_find": "YouTube araması",
    "open_youtube_latest": "YouTube videosu açma",
    "inspect_ui_tree": "pencere düğmelerine bakış",
    "click_ui_element": "ekran tıklaması",
    "type_into_ui_element": "kutuya yazma",
    "smooth_drag": "fareyle sürükleme",
    "run_multistep_plan": "çok adımlı iş",
    "set_behavior_mode": "davranış ayarı",
}
_UNKNOWN_NOUN = "bir araç"


def label(tool_name: str) -> str:
    """Aracın insan dilindeki etkinlik adı (birinci tekil kişi, şimdiki zaman)."""
    return _LABELS.get(str(tool_name or "").strip(), _UNKNOWN)


def noun(tool_name: str) -> str:
    """Aracın zamansız ad öbeği ("internet araması"); bilinmeyen → "bir araç"."""
    return _NOUNS.get(str(tool_name or "").strip(), _UNKNOWN_NOUN)


def is_label(text: str) -> bool:
    """Metin bu sözlüğün ürettiği bir etkinlik adı mı (durum metni zaten insan dilinde mi)?"""
    t = " ".join(str(text or "").split())
    return bool(t) and (t == _UNKNOWN or t in _LABELS.values())
