"""Araç güvenlik/izin politikası: otonom araçlar, kritik kalıplar, yönetim modu."""
import re

SENSITIVE_WINDOW_KEYWORDS = (
    "banka", "bank", "garanti", "ziraat", "akbank", "işcep", "isbank", "yapı kredi", "yapikredi",
    "enpara", "papara", "parola", "şifre", "password", "bitwarden", "1password", "keepass",
    "oturum aç", "sign in", "giriş yap", "kimlik doğrulama", "2fa", "authenticator"
)
AUTONOMOUS_TOOLS = {
    "see", "see_screen", "ui_tree", "inspect_ui_tree", "get_context_snapshot", "run_self_diagnosis", "run_multistep_plan", "wait_for_screen_change", "get_screen_change_status", "find", "read_text", "screenshot",
    "windows", "wait", "web_search", "list_dir", "search_files",
    "read_file", "write_file", "edit_file", "get_active_context",
    "media_control", "screen_click", "open_target", "open_youtube_latest", "youtube_find", "browser_tab", "browser_open", "browser_state", "browser_scroll",
    "browser_back", "browser_close",
    # R1 — kullanıcı isteğinde onaysız (ADR-030; ARCHITECTURE §5.2): nazik kapatma + doğrulama.
    "close_app",
    # R1 — geri dönüşüm kutusuna silme (geri alınabilir; ADR-036). Kalıcı silme run_powershell'de onaylı kalır.
    "delete_file",
    # R1 — geri dönüşüm kutusundan özgün yerine geri getirme (canlı test 3b).
    "restore_file",
    "list_background_tasks", "cancel_background_task",
    "schedule_job", "list_scheduled_jobs", "cancel_scheduled_job",
    "watch_context", "start_video_commentary", "stop_video_commentary",
    "set_behavior_mode",
    # R0 — CT1 B3: açık sayfanın gerçek durumunu yalnız okur (yeni araç kaydı; mevcut kararlar aynı).
    "page_state",
}

# start_background_task = model yazdığı Python kodunu çalıştırır → her zaman onay (otonom DEĞİL).

# Dış (güvenilmez) içerik getiren araçlar: web, tarayıcı, dosya, pano, ekran. Bunlardan biri bu turda
# çalıştıysa metin içine gömülü talimat (prompt injection) olabilir; aşağıdaki araçlar o tur onay ister.
UNTRUSTED_SOURCE_TOOLS = {
    "web_search", "browser_open", "browser_state", "browser_scroll", "read_file",
    "see", "see_screen", "read_text", "screenshot", "watch_context",
    "page_state",   # CT1 B3: sayfanın görüntüsünden okunan metin dış içeriktir (see_screen gibi)
}


# Sohbet (araçsız) modundayken bile, bekleyen iş/hatırlatma varken yönetilebilen güvenli araç alt kümesi.
MANAGE_TOOL_NAMES = {
    "schedule_job", "list_scheduled_jobs", "cancel_scheduled_job",
    "list_background_tasks", "cancel_background_task",
    "stop_video_commentary",
}

# Pencere durumunu değiştirebilen araçlar: çağrıdan önce/sonra pencere listesi karşılaştırılır (A1).
STATE_CHANGING_TOOLS = {
    "screen_click", "click_ui_element", "type_into_ui_element", "smooth_drag", "browser_close",
    "media_control", "open_target", "open_youtube_latest", "run_powershell", "close_app", "delete_file", "restore_file",
    "click", "press", "type", "focus", "drag", "tap", "move",
}

MANAGE_MODE_ADDON = (
    "[GÖREV YÖNETİMİ MODU]: Yalnızca zamanlanmış iş/hatırlatma ve arka plan görev yönetimi araçlarını kullanabilirsin. "
    "Eray bir hatırlatmayı, izlemeyi, yorumu ya da arka plan görevini durdurmak, değiştirmek veya sormak istiyorsa "
    "ilgili aracı GERÇEKTEN ÇAĞIR (önce list_scheduled_jobs / list_background_tasks ile bak). Aracı çağırmadan "
    "'iptal ettim / durdurdum' deme. Konu bu değilse normal sohbet et."
)

_MANAGE_RE = re.compile(
    r"(iptal|vazgeç|vazgec|durdur|bırak|birak|gerek\s*yok|gerekmiyor|yapma|kaldır|kaldir|sil\b|artık|artik|"
    r"hatırlat|hatirlat|alarm|zamanlay|ne\s*zaman|kaç\s*dakika|kac\s*dakika|kurduğun|kurdugun|zamanlanmış|"
    r"zamanlanmis|görev|gorev|arka\s*plan|bitti\s*mi|ne\s*durumda|izleme|yorum|takip)",
    re.IGNORECASE,
)
_EXPLICIT_SCHEDULE_RE = re.compile(
    r"(hatırlat|hatirlat|alarm\s*kur|zamanlayıcı\s*kur|\d+\s*(?:dakika|dk|saat|saniye|sn)\s*sonra)",
    re.IGNORECASE,
)

ROUTINE_GUI_TOOLS = {
    "focus", "move", "scroll", "click", "tap", "drag", "type", "press", "click_ui_element", "type_into_ui_element", "smooth_drag",
}

# Step 5 T3: no round / tool-call cap (ADR-044); a turn or background task stops on the loop fuse
# (`core/loop_fuse.py`), on cancel/ESC, or on the gateway's runaway fuse.
MAX_TOOL_RESULT_CHARS = 14000   # engineering limit (ADR-044): one tool result's share of the context window


# ================================================================ eski yol (kirmizi_cizgi.v1 kapalı) — canlı test 2 sonrası silinecek
# Adım 4 Görev 7: aşağıdakiler YALNIZ bayrak kapalıyken okunur (`brain_exec._needs_approval` eski kapısı, `brain.py`
# iki dalga, `mind/approval` eski betim/gerekçe). Bayrak açıkken onay kararı `core.redline.red_line`'dandır.
RISKY_AFTER_UNTRUSTED = {"write_file", "edit_file", "schedule_job", "start_background_task"}

# Çalıştırılabilir/otomatik başlayan dosyalara yazmak her zaman onay ister. Görev 7 (CT1 (b), bilinçli ekleme):
# .bat/.cmd/.exe/.msi de çalıştırılabilir (yeni yolda bu yapısal olgudur: `core/redline` paths/shell).
EXECUTABLE_EXTS = (".ps1", ".psm1", ".py", ".pyw", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".hta",
                   ".lnk", ".reg", ".scr", ".com", ".url", ".bat", ".cmd", ".exe", ".msi")
AUTOSTART_PATH_PARTS = (r"\startup", "start menu", r"\appdata\roaming\microsoft\windows")

CRITICAL_POWERSHELL_PATTERNS = (
    "remove-item", "rm ", "rm -", "del ", "erase ", "rmdir", "rd ",
    "format-volume", "clear-disk", "stop-computer", "restart-computer",
    "shutdown", "reg delete", "net user", "runas", "start-process -verb runas",
    "send-mailmessage", "şifre", "sifre", "password", "ödeme", "odeme",
    "c:\\windows", "c:/windows", "program files",
)

CRITICAL_BROWSER_PATTERNS = (
    "ödeme", "odeme", "satın al", "satin al", "siparişi onayla", "siparisi onayla",
    "pay now", "checkout", "purchase", "place order", "buy now",
    "hesabı sil", "hesabi sil", "delete account",
    "mail gönder", "send email", "send message", "şifre", "sifre", "password",
)

DESTRUCTIVE_TYPE_PATTERNS = (
    "rm ", "rm -", "del ", "erase ", "rmdir ", "remove-item",
    "format ", "reg delete", "shutdown", "şifre", "sifre", "password",
)

CRITICAL_CLICK_WORDS = (
    "sil", "delete", "kaldır", "kaldir", "kalıcı sil",
    "ödeme", "odeme", "satın al", "satin al", "siparişi onayla",
    "gönder", "send mail", "hesabı sil",
)
