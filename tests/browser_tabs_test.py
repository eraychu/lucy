"""A2 — Lucy'nin açtığı sekmeler: takip, aynı sekmede açma, onaysız ve doğrulanmış kapatma (ADR-043 plan §6B).

Kök neden (2026-11-19): her video yeni sekmede açılıyordu (sekmeler birikiyordu); "ilk açılanı kapat" için uygun araç
yoktu → Lucy ham PowerShell ile koordinata tıkladı ve her tık için onay istedi. Güvenlik: kısayol (Ctrl+L / Ctrl+W)
yalnız Lucy'nin sekmesi bir tarayıcı penceresinin AKTİF sekmesiyse ve o pencere öndeyse gönderilir; başka bir
uygulamanın sekmesi asla kapanmaz. Sahte işletim sistemi: gerçek masaüstüne dokunulmaz.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from tools import hands  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class FakeOS:
    """Tarayıcı penceresi = aktif sekmenin başlığını gösterir. Tuşlar yalnız öndeki pencereye gider."""

    def __init__(self):
        self.win = {1: ["Visual Studio Code", "code.exe"], 2: ["YouTube - Opera", "opera.exe"]}
        self.fg = 1
        self.keys = []
        self.opened = []
        self.t = 0.0
        self.titles_by_url = {}
        self.typed = ""
        self.focus_ok = True

    def windows(self):
        return [(h, t, p) for h, (t, p) in self.win.items()]

    def foreground(self):
        return self.fg

    def focus(self, hwnd):
        if self.focus_ok and hwnd in self.win:
            self.fg = hwnd
            return True
        return False

    def hotkey(self, *keys):
        self.keys.append((self.fg, "+".join(keys)))
        if keys == ("ctrl", "w") and self.win.get(self.fg, ["", ""])[1] == "opera.exe":
            self.win[self.fg][0] = "Başka sekme - Opera"
        if keys == ("ctrl", "l"):
            self.typed = ""

    def write(self, text):
        self.keys.append((self.fg, f"yaz:{text}"))
        self.typed += text

    def press(self, key):
        self.keys.append((self.fg, key))
        if key == "enter" and self.win.get(self.fg, ["", ""])[1] == "opera.exe":
            self.win[self.fg][0] = self.titles_by_url.get(self.typed, "Yeni sayfa") + " - Opera"

    def open_url(self, url):
        self.opened.append(url)
        self.win[2][0] = self.titles_by_url.get(url, "Yeni sayfa") + " - Opera"
        self.fg = 2
        return f"Açıldı: {url}"

    def sleep(self, sec):
        self.t += sec

    def now(self):
        return self.t


A = "https://www.youtube.com/watch?v=AAA"
B = "https://www.youtube.com/watch?v=BBB"


def _no_page_check(window_title, expect_media, wait_sec=6.0, **kw):
    """CT1 B3: açma sonucu sayfa durumu taşır; bu testte gerçek SMTC/ses/görme okunmaz (ayrıntı ct1_page_check_test)."""
    from tools import page_check

    return page_check.PageState(None, "", "", "", "bilinmiyor", False)


def setup():
    from tools import browser_tabs as T
    from tools import page_check

    page_check.check = _no_page_check
    os_ = FakeOS()
    os_.titles_by_url = {A: "Elraenn GTA 6 Fragman Tepki - YouTube", B: "GRAND THEFT AUTO VI | BÖLÜM 1 - YouTube"}
    T.reset_for_tests(os_)
    return T, os_


def open_and_track():
    T, os_ = setup()
    r = T.ac(A, nerede="yeni", baslik="Elraenn GTA 6 Fragman Tepki")
    check("DOĞRULANDI" in r and os_.opened == [A], f"yeni sekmede açılır ve başlıkla doğrulanır: {r}")
    check("Fragman" in T.durum(), "Lucy açtığı sekmeyi bilir")


def replace_in_same_tab():
    T, os_ = setup()
    T.ac(A, nerede="yeni", baslik="Elraenn GTA 6 Fragman Tepki")
    os_.fg = 1   # Eray VS Code'a geçti
    r = T.ac(B, nerede="ayni", baslik="GRAND THEFT AUTO VI | BÖLÜM 1")
    check(os_.opened == [A], f"ikinci video YENİ sekme açmaz (sekmeler birikmez): {os_.opened}")
    check((2, "ctrl+l") in os_.keys and (2, f"yaz:{B}") in os_.keys and (2, "enter") in os_.keys,
          f"Lucy'nin sekmesi öne getirilip aynı sekmede açılır: {os_.keys}")
    check(all(h == 2 for h, _k in os_.keys), "tuşlar yalnız tarayıcı penceresine gider (VS Code'a hiç tuş gitmez)")
    check("AYNI SEKMEDE" in r and "DOĞRULANDI" in r, f"aynı sekme + doğrulama: {r}")


def replace_when_not_active():
    T, os_ = setup()
    T.ac(A, nerede="yeni", baslik="Elraenn GTA 6 Fragman Tepki")
    os_.win[2][0] = "Gmail - Opera"   # Eray sekmeyi değiştirdi: Lucy'nin sekmesi artık aktif değil
    os_.keys.clear()
    r = T.ac(B, nerede="ayni", baslik="GRAND THEFT AUTO VI | BÖLÜM 1")
    check(not any(k in ("ctrl+l", "ctrl+w") for _h, k in os_.keys),
          f"Lucy'nin sekmesi aktif değilken kısayol GÖNDERİLMEZ (Gmail'in üstüne yazılmaz): {os_.keys}")
    check(B in os_.opened and "önceki" in r.casefold(), f"yeni sekmede açar ve bunu dürüstçe söyler: {r}")


def close_verified():
    T, os_ = setup()
    T.ac(A, nerede="yeni", baslik="Elraenn GTA 6 Fragman Tepki")
    os_.fg = 1
    os_.keys.clear()
    r = T.kapat()
    check(os_.keys == [(2, "ctrl+w")], f"yalnız Lucy'nin sekmesi kapanır, tuş tarayıcıya gider: {os_.keys}")
    check("KAPATILDI" in r and "DOĞRULANDI" in r, f"kapatma doğrulanır: {r}")
    r2 = T.kapat()
    check("KAPATILACAK" in r2 or "yok" in r2.casefold(), f"kapalı sekme ikinci kez kapatılmaz: {r2}")


def close_refuses_wrong_tab():
    T, os_ = setup()
    T.ac(A, nerede="yeni", baslik="Elraenn GTA 6 Fragman Tepki")
    os_.win[2][0] = "Önemli belge - Opera"
    os_.keys.clear()
    r = T.kapat()
    check(os_.keys == [] and "KAPATILAMADI" in r, f"aktif sekme Lucy'nin değilse hiçbir sekme kapanmaz: {r}")
    T2, os2 = setup()
    T2.ac(A, nerede="yeni", baslik="Elraenn GTA 6 Fragman Tepki")
    os2.focus_ok = False
    os2.fg = 1
    os2.keys.clear()
    r = T2.kapat()
    check(os2.keys == [] and "KAPATILAMADI" in r, f"pencere öne gelmezse tuş gönderilmez (VS Code'a gitmez): {r}")


def url_typed_layout_safe():
    """Hata avı C5: pyautogui.write Türkçe harfleri (ç, ş…) düşürüyor, Türkçe-Q düzende '@' '#' hiç yazılmıyordu."""
    import types
    from unittest.mock import patch
    from tools import browser_tabs as T

    import ctypes

    calls = []
    clip_calls = []
    pg = types.SimpleNamespace(write=lambda text, interval=0: calls.append(("write", text)),
                               hotkey=lambda *k: calls.append(("hotkey", k)),
                               press=lambda k: calls.append(("press", k)))
    # Tur 2 N4: pano hiç kullanılmaz (ekran görüntüsü/dosya kaybı; yarışta Eray'ın panosu adres çubuğuna gidiyordu).
    pc = types.SimpleNamespace(copy=lambda t: clip_calls.append(("copy", t)),
                               paste=lambda: clip_calls.append(("paste",)) or "")
    sent = []

    def fake_send(n, arr, size):
        for i in range(n):
            ki = arr[i].u.ki
            sent.append((ki.wVk, ki.wScan, ki.dwFlags))
        return n

    url = "https://tr.wikipedia.org/wiki/Çağlayan_Şelalesi#Tarih?q=@Elraenn~$[1]😀"
    with patch.dict(sys.modules, {"pyautogui": pg, "pyperclip": pc}), patch("time.sleep"), \
            patch.object(ctypes.windll.user32, "SendInput", fake_send):
        T.RealOS().write(url)
    check(clip_calls == [], f"N4: pano okunmaz/yazılmaz (Eray'ın panosu korunur): {clip_calls}")
    check(not any(c[0] in ("write", "hotkey") for c in calls), f"URL pyautogui ile tuş tuş yazılmaz: {calls}")
    UNICODE, UP = 0x0004, 0x0002
    downs = [s for _vk, s, f in sent if f == UNICODE]
    check(all(vk == 0 and f & UNICODE for vk, _s, f in sent) and len(sent) == 2 * len(downs),
          f"N4: her karakter düzenden bağımsız KEYEVENTF_UNICODE bas/bırak olarak gider: {sent[:4]}")
    typed = b"".join(c.to_bytes(2, "little") for c in downs).decode("utf-16-le")
    check(typed == url, f"N4: AltGr karakterleri (# ~ $ [ ] @) ve Türkçe harfler aynen: {typed!r}")
    check(any(f == UNICODE | UP for _vk, _s, f in sent), "N4: tuş bırakma olayları da gider")

    # Tur 3 #6: SendInput engellenirse (UIPI / BlockInput) BAŞKA bir URL yazılmaz (eski yedek '#'yi %23 yapıp sayfanın
    # anlamını değiştiriyordu; pyautogui de aynı engele takılır). Yazım başarısız döner; çağıran dürüst davranır.
    calls.clear()
    with patch.dict(sys.modules, {"pyautogui": pg, "pyperclip": pc}), patch("time.sleep"), \
            patch.object(ctypes.windll.user32, "SendInput", lambda n, arr, size: 0):
        ok = T.RealOS().write("https://tr.wikipedia.org/wiki/Şelale#Tarih")
    check(ok is False, f"#6: yazılamadıysa başarısız döner: {ok!r}")
    check(not [c for c in calls if c[0] == "write"], f"#6: yüzde-kodlu başka bir URL yazılmaz: {calls}")
    check(clip_calls == [], "N4: başarısız yolda da pano kullanılmaz")
    check(not hasattr(T, "_fallback_ascii"), "#6: anlam değiştiren yedek yazım kaldırıldı")


def same_tab_write_blocked():
    """Tur 3 #6: aynı sekmeye adres yazılamazsa yarım adres Esc ile geri alınır, sayfa yeni sekmede açılır ve bu
    dürüstçe söylenir ('aynı sekmede açıldı' denmez)."""
    T, os_ = setup()
    T.ac(A, nerede="yeni", baslik="Elraenn GTA 6 Fragman Tepki")
    os_.write = lambda text: os_.keys.append((os_.fg, f"yaz:{text}")) or False
    os_.titles_by_url[B] = "Oynanış"
    r = T.ac(B, nerede="ayni", baslik="Oynanış")
    check("AYNI SEKMEDE" not in r and "YENİ SEKMEDE" in r and B in os_.opened,
          f"#6: yazılamayınca yeni sekmede açılır: {r}")
    check((2, "esc") in os_.keys and "yazamad" in r, f"#6: yarım adres geri alınır, not dürüst: {r} {os_.keys}")
    check(not any(k == (2, "enter") for k in os_.keys), f"#6: yarım adresle Enter'a basılmaz: {os_.keys}")


def same_tab_unknown_title_not_verified():
    """Hata avı C5: başlık bilinmiyorsa 'önceki başlık kayboldu' doğru sayfa kanıtı değildir (404 da olur)."""
    from unittest.mock import patch

    T, os_ = setup()
    T.ac(A, nerede="yeni", baslik="Elraenn GTA 6 Fragman Tepki")
    with patch("tools.youtube_find.title_for", return_value=""):
        r = T.ac("https://tr.wikipedia.org/wiki/Çağlayan_Şelalesi", nerede="ayni")
    check("AYNI SEKMEDE" in r and "(DOĞRULANDI)" not in r,
          f"başlık bilinmeden 'DOĞRULANDI' denmez: {r}")


def policy_wiring():
    from core import brain_policy, tool_policy
    from core.brain_tools import BUILTIN_TOOL_DEFINITIONS, EXTRA_AUTONOMOUS_DEFS

    defs = list(BUILTIN_TOOL_DEFINITIONS) + list(EXTRA_AUTONOMOUS_DEFS)
    names = {d["function"]["name"] for d in defs}
    check({"browser_tab", "youtube_find"} <= names, "araçlar modele sunulur")
    check({"browser_tab", "youtube_find"} <= brain_policy.AUTONOMOUS_TOOLS, "sekme ve video bulma onaysız (R0/R1)")
    check({"browser_tab", "youtube_find"} <= tool_policy.ALWAYS, "kelime kuralından bağımsız, her zaman sunulur")
    # Step 5 T8: no word filter left; every lane sends the full list, so the tab tool is always offered.
    check(not hasattr(tool_policy, "filter_definitions") and any(d["function"]["name"] == "browser_tab" for d in defs),
          "2026-11-19 cümlesinde sekme aracı sunulur (eskiden yalnız close_app/PowerShell vardı)")


def tabs_scope_note():
    import types
    from core.arac.tarayici import ARACLAR
    from tools import browser as B

    tarif = next(t.tarif for t in ARACLAR if t.ad == "browser_workspace_tabs")
    check("Lucy" in tarif and "harici" in tarif and "kapsam dışıdır" in tarif,
          f"sekme aracı tarifi kapsamı açıkça söyler: {tarif}")

    bos = B._BrowserActor._handle_tabs(types.SimpleNamespace(), {"operation": "list"})
    check("Açık sekme yok." in bos and "Lucy" in bos and "harici" in bos and "kapsam dışıdır" in bos,
          f"boş sekme listesi kapsam notunu taşır: {bos}")

    kapali = types.SimpleNamespace(is_closed=lambda: True)
    actor2 = types.SimpleNamespace(_managed_tabs=lambda: {1: kapali})
    bos2 = B._BrowserActor._handle_tabs(actor2, {"operation": "list"})
    check(bos2 == bos, f"iki boş liste yolu aynı kapsam notunu verir: {bos2}")

    acik = types.SimpleNamespace(is_closed=lambda: False)
    actor3 = types.SimpleNamespace(
        _managed_tabs=lambda: {1: acik},
        _tab_summary=lambda page: ("Örnek", "https://example.test"),
        _page=acik,
    )
    dolu = B._BrowserActor._handle_tabs(actor3, {"operation": "list"})
    check("Açık sekmeler" in dolu and "Lucy" in dolu and "harici" in dolu and "kapsam dışıdır" in dolu,
          f"dolu sekme listesi başlığı kapsamı açıkça söyler: {dolu}")
    check("[1] Örnek (etkin) — https://example.test" in dolu, f"sekme satırı biçimi korunur: {dolu}")


def main():
    open_and_track()
    replace_in_same_tab()
    replace_when_not_active()
    close_verified()
    close_refuses_wrong_tab()
    url_typed_layout_safe()
    same_tab_write_blocked()
    same_tab_unknown_title_not_verified()
    policy_wiring()
    tabs_scope_note()
    print(f"SEKME TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
