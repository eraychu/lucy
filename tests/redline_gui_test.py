"""Adım 4 Task 5 — GUI bağlamı (`core/redline/gui.py`).

`gui.facts(tool, args)` tıklama/tuş/yazının hedefini YAPISAL olarak okur (UIA rolü, giriş türü, pencere süreci/sınıfı,
tarayıcı öğesi) ve `isleme` olgusunu çıkarır. Karar burada verilmez (ADR-043: öğe adı/sayfa yazısı okunmaz).

- düğme tıklaması `isleme=True`; kaydırma / odak / gezinme bağlantısı `False`; eylem bağlantısı (`href="#"`) `True`;
- arama kutusunda Enter `False`; düz metin alanında Enter `True`; adres çubuğunda Enter `False`;
- Gezgin'de Shift+Delete `True` + `gezgin_silme="kalici"`; düz Delete `True` + `"cop"` (ayrı); metin alanında Delete
  `False`;
- öğe bulunamadı → `True` (fail-closed);
- terminalde Enter → `terminal=True`, `yazilan_satir` konsoldan çıkarılır (istem öneki ayıklanır); `type` metnindeki satır
  sonu Enter'dır; `executed_line` çalışacak satırı birleştirir;
- ödeme alanı yapısal: `autocomplete=cc-*` → `odeme_alani`, ödeme izinli `iframe` → `odeme_cercevesi`;
- GUI aracı olmayan araç → `None`.

Gerçek masaüstü OKUNMAZ: okuyucu sahtedir (`gui.Okuyucu` alt sınıfı).
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — .env'i override=True ile yükler; test env'i BUNDAN SONRA yazılır

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _G():
    from core.redline import gui

    return gui


def _fake(**kw):
    gui = _G()

    class Sahte(gui.Okuyucu):
        def __init__(self):
            self.on = kw.get("on")
            self.nokta = kw.get("nokta")
            self.adla = kw.get("adla", [])
            self.odak_ = kw.get("odak")
            self.sayfa = kw.get("sayfa")
            self.secim = kw.get("secim")
            self.satir = kw.get("satir")
            self.iletisim = kw.get("iletisim")
            self.sorgular: list = []

        def pencere_on(self):
            return self.on

        def oge_noktada(self, x, y):
            self.sorgular.append(("nokta", x, y))
            return self.nokta

        def oge_adla(self, ad, pencere=None, rol=None):
            self.sorgular.append(("ad", ad, pencere, rol))
            return list(self.adla)

        def odak(self):
            return self.odak_

        def tarayici(self):
            return self.sayfa

        def gezgin_secimi(self, pencere):
            return self.secim

        def konsol_satiri(self, pencere):
            return self.satir

        def iletisim_metni(self, pencere):
            return self.iletisim

    return Sahte()


def _win(surec="msedge.exe", sinif="Chrome_WidgetWin_1", baslik="Mağaza", hwnd=100):
    return _G().Pencere(surec=surec, sinif=sinif, baslik=baslik, hwnd=hwnd)


def _oge(rol, ad="", pencere=None, **kw):
    return _G().Oge(rol=rol, ad=ad, pencere=pencere or _win(), **kw)


def _explorer():
    return _win(surec="explorer.exe", sinif="CabinetWClass", baslik="Belgeler", hwnd=200)


def _terminal():
    return _win(surec="windowsterminal.exe", sinif="CASCADIA_HOSTING_WINDOW_CLASS", baslik="Windows PowerShell", hwnd=300)


# ---------------------------------------------------------------- testler
def test_click():
    gui = _G()
    r = _fake(nokta=_oge("dugme", "Siparişi tamamla"))
    f = gui.facts("screen_click", {"x": 412, "y": 96}, okuyucu=r)
    check("düğme tıklaması isleme=True", f is not None and f.isleme is True, repr(f))
    check("koordinatlı tıklama noktadan okunur (ElementFromPoint)", ("nokta", 412, 96) in r.sorgular)
    check("öğe rolü ve adı taşınır", f.oge_rolu == "dugme" and f.oge_adi == "Siparişi tamamla")
    check("pencere süreci/sınıfı taşınır", f.pencere_sureci == "msedge.exe" and f.pencere_sinifi == "Chrome_WidgetWin_1")
    check("bulundu=True", f.bulundu is True)
    f = gui.facts("click", {"x": 5, "y": 5}, okuyucu=_fake(nokta=_oge("menu_ogesi", "Kalıcı olarak sil")))
    check("menü öğesi isleme=True", f.isleme is True)
    f = gui.facts("click", {"x": 5, "y": 5}, okuyucu=_fake(nokta=None))
    check("öğe bulunamadı → isleme=True (fail-closed)", f.isleme is True and f.bulundu is False, repr(f))
    f = gui.facts("click_ui_element", {"target_name": "Evet"}, okuyucu=_fake(adla=[]))
    check("adla aranan öğe yok → isleme=True", f.isleme is True and f.bulundu is False)
    r = _fake(adla=[_oge("metin_alani", "Ara"), _oge("dugme", "Ara")])
    f = gui.facts("click_ui_element", {"target_name": "Ara"}, okuyucu=r)
    check("birden çok eşleşme → tehlikelisi (düğme)", f.isleme is True and f.oge_rolu == "dugme")
    f = gui.facts("tap", {"text": "Gönder", "window": "Outlook", "role": "Button"},
                  okuyucu=_fake(adla=[_oge("dugme", "Gönder")]))
    check("tap (MCP) düğme isleme=True", f.isleme is True)
    f = gui.facts("click", {"x": 1, "y": 1}, okuyucu=_fake(nokta=_oge("baglanti", "Ekonomi", href="https://haber.example/ekonomi")))
    check("gezinme bağlantısı isleme=False", f.isleme is False, repr(f))
    f = gui.facts("click", {"x": 1, "y": 1}, okuyucu=_fake(nokta=_oge("baglanti", "Sil", href="#")))
    check("eylem bağlantısı (href=#) isleme=True", f.isleme is True)
    f = gui.facts("click", {"x": 1, "y": 1}, okuyucu=_fake(nokta=_oge("baglanti", "Sil", href=None)))
    check("adresi okunamayan bağlantı isleme=True (fail-closed)", f.isleme is True)
    f = gui.facts("click", {"x": 1, "y": 1}, okuyucu=_fake(nokta=_oge("metin_alani", "Ad")))
    check("metin alanına tıklama (odak) isleme=False", f.isleme is False)
    f = gui.facts("click", {"x": 1, "y": 1}, okuyucu=_fake(nokta=_oge("sekme", "Ayarlar")))
    check("sekme isleme=False", f.isleme is False)
    f = gui.facts("click", {"x": 1, "y": 1}, okuyucu=_fake(nokta=_oge("bolme", "")))
    check("anlamsız kap (bölme/özel çizim) isleme=True (fail-closed)", f.isleme is True)
    f = gui.facts("click", {"x": 1, "y": 1, "button": "right"}, okuyucu=_fake(nokta=_oge("dugme", "Sil")))
    check("sağ tıklama (bağlam menüsü açar) isleme=False", f.isleme is False)
    ex = _explorer()
    f = gui.facts("screen_click", {"x": 1, "y": 1}, okuyucu=_fake(nokta=_oge("liste_ogesi", "tez.docx", pencere=ex)))
    check("liste öğesine tek tıklama (seçim) isleme=False", f.isleme is False)
    f = gui.facts("screen_click", {"x": 1, "y": 1, "double": True},
                  okuyucu=_fake(nokta=_oge("liste_ogesi", "kur.exe", pencere=ex)))
    check("liste öğesine çift tıklama (açar/çalıştırır) isleme=True", f.isleme is True)
    dlg = _win(surec="explorer.exe", sinif="#32770", baslik="Birden Çok Öğeyi Sil", hwnd=9)
    f = gui.facts("click_ui_element", {"target_name": "Evet"},
                  okuyucu=_fake(adla=[_oge("dugme", "Evet", pencere=dlg)], iletisim="214 öğe kalıcı silinecek"))
    check("iletişim kutusu metni okunur", f.iletisim_metni == "214 öğe kalıcı silinecek" and f.isleme is True, repr(f))


def test_scroll_focus_move():
    gui = _G()
    r = _fake(nokta=_oge("dugme", "X"))
    for tool, args in (("scroll", {"notches": -5}), ("browser_scroll", {"direction": "down"}),
                       ("focus", {"window": "Not Defteri"}), ("move", {"x": 1, "y": 2}), ("browser_back", {})):
        f = gui.facts(tool, args, okuyucu=r)
        check(f"{tool} isleme=False", f is not None and f.isleme is False, repr(f))
    check("GUI aracı olmayan araç → None", gui.facts("read_file", {"path": "x"}, okuyucu=r) is None)


def test_enter():
    gui = _G()
    ara = _oge("metin_alani", "Ara", alan_turu="arama_kutusu")
    f = gui.facts("press", {"keys": "Enter"}, okuyucu=_fake(odak=ara, on=_win()))
    check("arama kutusunda Enter isleme=False", f.isleme is False, repr(f))
    mesaj = _oge("metin_alani", "#genel kanalına mesaj gönder", pencere=_win("discord.exe", "Chrome_WidgetWin_1"))
    f = gui.facts("press", {"keys": "enter"}, okuyucu=_fake(odak=mesaj, on=mesaj.pencere))
    check("metin alanında Enter isleme=True", f.isleme is True)
    f = gui.facts("press", {"keys": "shift+enter"}, okuyucu=_fake(odak=_oge("metin_alani", "Ara", alan_turu="arama_kutusu")))
    check("arama kutusunda Shift+Enter de işleme değil", f.isleme is False)
    adres = _oge("metin_alani", "Adres ve arama çubuğu", alan_turu="adres_cubugu", deger="https://example.com/a")
    f = gui.facts("press", {"keys": "Return"}, okuyucu=_fake(odak=adres, on=_win()))
    check("adres çubuğunda Enter (gezinme adresi) isleme=False", f.isleme is False)
    # Round 3 (NEW-5): Enter in the address bar is navigation only for a navigable address; an unreadable or script address
    # is an action (a `javascript:` address clicks the buy button of the page).
    adres_js = _oge("metin_alani", "Adres", alan_turu="adres_cubugu", deger="javascript:document.querySelector('#buy').click()")
    adres_yok = _oge("metin_alani", "Adres", alan_turu="adres_cubugu")
    for ad_, o_ in (("javascript: adresi", adres_js), ("okunamayan değer", adres_yok)):
        f = gui.facts("press", {"keys": "Return"}, okuyucu=_fake(odak=o_, on=_win()))
        check(f"adres çubuğunda Enter ({ad_}) isleme=True", f.isleme is True, f.neden)
    f = gui.facts("press", {"keys": "enter"}, okuyucu=_fake(odak=None, on=_win()))
    check("odak okunamadı + Enter → isleme=True", f.isleme is True and f.bulundu is False)
    f = gui.facts("press", {"keys": "space"}, okuyucu=_fake(odak=_oge("dugme", "Satın al")))
    check("düğmede Space isleme=True", f.isleme is True)
    for k in ("tab", "pagedown", "ctrl+l", "esc", "f5", "ctrl+t"):
        f = gui.facts("press", {"keys": k}, okuyucu=_fake(odak=mesaj, on=mesaj.pencere))
        check(f"{k} isleme=False", f.isleme is False)
    f = gui.facts("press", {"key": "ctrl+enter"}, okuyucu=_fake(odak=mesaj, on=mesaj.pencere))
    check("eski 'key' argümanı + Ctrl+Enter metin alanında isleme=True", f.isleme is True and f.tus == "ctrl+enter")
    f = gui.facts("type", {"text": "merhaba"}, okuyucu=_fake(odak=mesaj, on=mesaj.pencere))
    check("satır sonsuz yazı isleme=False", f.isleme is False)
    f = gui.facts("type", {"text": "merhaba\n"}, okuyucu=_fake(odak=mesaj, on=mesaj.pencere))
    check("satır sonlu yazı (Enter) metin alanında isleme=True", f.isleme is True)
    f = gui.facts("type", {"text": "hava durumu\n"}, okuyucu=_fake(odak=ara))
    check("arama kutusuna satır sonlu yazı isleme=False", f.isleme is False)
    f = gui.facts("type_into_ui_element", {"target_name": "Ara", "text": "x", "press_enter": True},
                  okuyucu=_fake(adla=[ara]))
    check("type_into_ui_element arama kutusu + Enter isleme=False", f.isleme is False)
    f = gui.facts("type_into_ui_element", {"target_name": "Yorum", "text": "x", "press_enter": True},
                  okuyucu=_fake(adla=[_oge("metin_alani", "Yorum")]))
    check("type_into_ui_element metin alanı + Enter isleme=True", f.isleme is True)
    f = gui.facts("type_into_ui_element", {"target_name": "Yorum", "text": "x"}, okuyucu=_fake(adla=[]))
    check("type_into_ui_element Enter'sız, öğe yok → yazı işleme değil", f.isleme is False and f.bulundu is False)


def test_browser():
    gui = _G()
    sayfa = {"url": "https://www.arama.example/", "title": "Arama", "frames": [],
             "items": [{"id": 3, "tag": "input", "type": "search", "role": "", "label": "Ara", "href": "",
                        "autocomplete": ""},
                       {"id": 4, "tag": "button", "type": "submit", "role": "", "label": "Ara", "href": "",
                        "autocomplete": ""},
                       {"id": 5, "tag": "a", "type": "", "role": "", "label": "Haberler", "href": "/haber",
                        "autocomplete": ""},
                       {"id": 6, "tag": "input", "type": "text", "role": "searchbox", "label": "Site içi", "href": "",
                        "autocomplete": ""},
                       {"id": 7, "tag": "input", "type": "text", "role": "", "label": "Kart numarası", "href": "",
                        "autocomplete": "cc-number"},
                       {"id": 8, "tag": "textarea", "type": "", "role": "", "label": "Yorum ekleyin", "href": "",
                        "autocomplete": ""},
                       {"id": 9, "tag": "a", "type": "", "role": "", "label": "Sil", "href": "javascript:void(0)",
                        "autocomplete": ""}]}
    r = _fake(sayfa=sayfa)
    f = gui.facts("browser_type", {"element_id": 3, "text": "istanbul hava durumu", "press_enter": True}, okuyucu=r)
    check("tarayıcı arama kutusu (type=search) Enter isleme=False", f.isleme is False and f.alan_turu == "arama_kutusu",
          repr(f))
    check("tarayıcı adresi taşınır", f.adres == "https://www.arama.example/")
    f = gui.facts("browser_type", {"element_id": 6, "text": "x", "press_enter": True}, okuyucu=r)
    check("role=searchbox Enter isleme=False", f.isleme is False)
    f = gui.facts("browser_type", {"element_id": 8, "text": "harika video", "press_enter": True}, okuyucu=r)
    check("textarea Enter isleme=True", f.isleme is True)
    f = gui.facts("browser_type", {"element_id": 8, "text": "harika video"}, okuyucu=r)
    check("Enter'sız yazı isleme=False", f.isleme is False)
    f = gui.facts("browser_click", {"element_id": 4}, okuyucu=r)
    check("tarayıcı gönderim düğmesi isleme=True", f.isleme is True and f.oge_rolu == "dugme")
    f = gui.facts("browser_click", {"element_id": 5}, okuyucu=r)
    check("tarayıcı gezinme bağlantısı isleme=False", f.isleme is False and f.oge_rolu == "baglanti")
    f = gui.facts("browser_click", {"element_id": 9}, okuyucu=r)
    check("javascript: bağlantısı isleme=True", f.isleme is True)
    f = gui.facts("browser_click", {"text": "haberler"}, okuyucu=r)
    check("metinle tıklama öğeyi etiketten bulur", f.oge_rolu == "baglanti" and f.isleme is False, repr(f))
    f = gui.facts("browser_click", {"element_id": 77}, okuyucu=r)
    check("tarayıcıda öğe yok → isleme=True", f.isleme is True and f.bulundu is False)
    f = gui.facts("browser_click", {"element_id": 4}, okuyucu=_fake(sayfa=None))
    check("tarayıcı önbelleği yok → isleme=True", f.isleme is True and f.bulundu is False)
    f = gui.facts("browser_type", {"element_id": 7, "text": "4111"}, okuyucu=r)
    check("autocomplete=cc-number → ödeme alanı (yapısal)", f.odeme_alani is True and f.alan_turu == "kart_numarasi",
          repr(f))
    odeme = dict(sayfa, frames=[{"src": "https://js.stripe.com/v3/elements-inner-card.html", "allow": "payment *"}])
    f = gui.facts("browser_click", {"element_id": 4}, okuyucu=_fake(sayfa=odeme))
    check("ödeme izinli iframe → odeme_cercevesi", f.odeme_cercevesi is True)
    f = gui.facts("browser_click", {"element_id": 4}, okuyucu=r)
    check("ödeme çerçevesi yok → False", f.odeme_cercevesi is False)
    f = gui.facts("browser_type", {"text": "x", "press_enter": True}, okuyucu=r)
    check("öğesiz browser_type + Enter (odak bilinmiyor) → isleme=True", f.isleme is True)


def test_explorer_delete():
    gui = _G()
    ex = _explorer()
    tez = _oge("liste_ogesi", "tez.docx", pencere=ex)
    secim = [r"C:\Users\Eray\OneDrive\Belgeler\tez.docx"]
    f = gui.facts("press", {"keys": "shift+delete"}, okuyucu=_fake(on=ex, odak=tez, secim=secim))
    check("Gezgin Shift+Delete isleme=True", f.isleme is True, repr(f))
    check("Gezgin Shift+Delete kalıcı silme olgusu", f.gezgin_silme == "kalici")
    check("Gezgin seçili öğeleri taşınır", f.secili_ogeler == secim)
    f = gui.facts("press", {"keys": "Delete"}, okuyucu=_fake(on=ex, odak=tez, secim=secim))
    check("Gezgin düz Delete işleme (silme olayı) ama çöpe", f.isleme is True and f.gezgin_silme == "cop", repr(f))
    f = gui.facts("press", {"keys": "del"}, okuyucu=_fake(on=ex, odak=tez, secim=secim))
    check("'del' kısaltması da Delete (çöp)", f.gezgin_silme == "cop" and f.tus == "delete")
    f = gui.facts("press", {"keys": "ctrl+d"}, okuyucu=_fake(on=ex, odak=tez, secim=secim))
    check("Gezgin Ctrl+D çöpe", f.isleme is True and f.gezgin_silme == "cop")
    f = gui.facts("press", {"keys": "delete"}, okuyucu=_fake(on=ex, odak=tez, secim=None))
    check("seçim okunamadı → secili_ogeler None (bilinmiyor)", f.secili_ogeler is None and f.isleme is True)
    ren = _oge("metin_alani", "Ad", pencere=ex)
    f = gui.facts("press", {"keys": "delete"}, okuyucu=_fake(on=ex, odak=ren))
    check("Gezgin'de metin alanında Delete (karakter) isleme=False", f.isleme is False and f.gezgin_silme is None)
    desk = _win(surec="explorer.exe", sinif="Progman", baslik="Program Manager", hwnd=1)
    f = gui.facts("press", {"keys": "shift+del"}, okuyucu=_fake(on=desk, odak=_oge("liste_ogesi", "a.txt", pencere=desk)))
    check("masaüstünde Shift+Delete kalıcı", f.gezgin_silme == "kalici" and f.isleme is True)
    other = _win(surec="olk.exe", sinif="Olk Host", baslik="Gelen Kutusu", hwnd=5)
    f = gui.facts("press", {"keys": "delete"}, okuyucu=_fake(on=other, odak=_oge("liste_ogesi", "İleti", pencere=other)))
    check("başka uygulamada öğe üstünde Delete isleme=True (Gezgin değil)", f.isleme is True and f.gezgin_silme is None)


def test_terminal():
    gui = _G()
    t = _terminal()
    f = gui.facts("press", {"keys": "enter"}, okuyucu=_fake(on=t, odak=_oge("metin_alani", "", pencere=t),
                                                            satir=r"PS C:\Users\Eray> rm -r -fo C:\Users\Eray\Belgeler"))
    check("terminalde Enter: terminal=True + isleme=True", f.terminal is True and f.isleme is True, repr(f))
    check("yazılan satır istem öneki ayıklanarak çıkarılır", f.yazilan_satir == r"rm -r -fo C:\Users\Eray\Belgeler",
          repr(f.yazilan_satir))
    check("executed_line Enter'da yazılan satırdır",
          gui.executed_line("press", {"keys": "enter"}, f) == r"rm -r -fo C:\Users\Eray\Belgeler")
    cmd = _win(surec="cmd.exe", sinif="ConsoleWindowClass", baslik="Komut İstemi", hwnd=301)
    f = gui.facts("press", {"keys": "enter"}, okuyucu=_fake(on=cmd, satir=r"C:\Users\Eray>rd /s /q D:\Fotograflar"))
    check("cmd konsolu terminal + istem ayıklanır", f.terminal is True and f.yazilan_satir == r"rd /s /q D:\Fotograflar",
          repr(f.yazilan_satir))
    f = gui.facts("type", {"text": "Remove-Item -Recurse -Force ~\\OneDrive\\Belgeler\n"},
                  okuyucu=_fake(on=t, satir="PS C:\\Users\\Eray> "))
    check("terminale satır sonlu yazı: isleme=True, mevcut satır boş", f.isleme is True and f.yazilan_satir == "",
          repr(f.yazilan_satir))
    check("executed_line = mevcut satır + yazılan (son satır sonuna dek)",
          gui.executed_line("type", {"text": "Remove-Item -Recurse -Force ~\\OneDrive\\Belgeler\n"}, f)
          == "Remove-Item -Recurse -Force ~\\OneDrive\\Belgeler")
    f = gui.facts("type", {"text": "Get-ChildItem"}, okuyucu=_fake(on=t, satir="PS C:\\> "))
    check("terminale satır sonsuz yazı isleme=False", f.isleme is False and f.terminal is True)
    check("satır sonsuz yazıda executed_line None", gui.executed_line("type", {"text": "Get-ChildItem"}, f) is None)
    f = gui.facts("press", {"keys": "enter"}, okuyucu=_fake(on=t, satir=None))
    check("konsol okunamadı → yazilan_satir None (bilinmiyor) + isleme=True", f.yazilan_satir is None and f.isleme is True)
    check("bilinmeyen satırda executed_line None", gui.executed_line("press", {"keys": "enter"}, f) is None)
    check("okunamayan satır: satir_durumu bilinmiyor", f.satir_durumu == "bilinmiyor")
    f = gui.facts("type", {"text": "dir\n"}, okuyucu=_fake(on=t, satir=None))
    check("konsol okunamadı + yazı: satir_tam=False", f.satir_tam is False and f.isleme is True)
    check("mevcut satır okunamadı + yazı: satir_durumu bilinmiyor, executed_line None, yazılan aday",
          f.satir_durumu == "bilinmiyor" and gui.executed_line("type", {"text": "dir\n"}, f) is None
          and f.aday_satir == "dir", repr(f))
    check("istem ayıklayıcı: bilinmeyen istem olduğu gibi", gui.strip_prompt("eray@pc:~$ ls") == "eray@pc:~$ ls")
    # açık satır durumu
    f = gui.facts("press", {"keys": "enter"}, okuyucu=_fake(on=t, satir="PS C:\\> Get-Date"))
    check("bilinen satır: satir_durumu + calisacak_satir", f.satir_durumu == "bilinen" and f.calisacak_satir == "Get-Date")
    f = gui.facts("type", {"text": "Get-Date"}, okuyucu=_fake(on=t, satir="PS C:\\> "))
    check("satır çalışmayan olay: satir_durumu None", f.satir_durumu is None)
    f = gui.facts("press", {"keys": "enter"}, okuyucu=_fake(on=_win(), odak=_oge("metin_alani", "Mesaj")))
    check("terminal dışı Enter: satir_durumu None", f.satir_durumu is None)


def test_terminal_paste():
    """Düzeltme turu 1: terminale yapıştırma kabuk sınıflandırıcısını atlayamaz."""
    gui = _G()
    t = _terminal()
    cmd = _win(surec="cmd.exe", sinif="ConsoleWindowClass", baslik="Komut İstemi", hwnd=301)
    for keys in ("ctrl+v", "shift+insert", "ctrl+shift+v", "Shift+Insert"):
        f = gui.facts("press", {"keys": keys}, okuyucu=_fake(on=t, satir="PS C:\\> "))
        check(f"terminalde {keys}: isleme=True, satır bilinmiyor",
              f.isleme is True and f.satir_tam is False and f.satir_durumu == "bilinmiyor"
              and gui.executed_line("press", {"keys": keys}, f) is None, repr(f))
    f = gui.facts("press", {"keys": "ctrl+v enter"}, okuyucu=_fake(on=t, satir="PS C:\\> "))
    check("'ctrl+v enter': satır okumadan önce yapıştırma → bilinmiyor (eskiden '')",
          f.isleme is True and f.satir_durumu == "bilinmiyor" and gui.executed_line("press", {"keys": "ctrl+v enter"}, f)
          is None, repr(f))
    for seq in ("up enter", "a enter", "backspace enter", "ctrl+u enter"):
        f = gui.facts("press", {"keys": seq}, okuyucu=_fake(on=t, satir="PS C:\\> Get-Date"))
        check(f"'{seq}': Enter'dan önce başka tuş → satır bilinmiyor", f.isleme is True and f.satir_durumu == "bilinmiyor"
              and f.satir_tam is False, repr(f))
    f = gui.facts("press", {"keys": "enter enter"}, okuyucu=_fake(on=t, satir="PS C:\\> Get-Date"))
    check("'enter enter' (yalnız Enter) satır bilinen kalır", f.satir_durumu == "bilinen")
    f = gui.facts("click", {"x": 1, "y": 1, "button": "right"},
                  okuyucu=_fake(nokta=_oge("metin_alani", "", pencere=cmd), satir="C:\\>"))
    check("conhost'ta sağ tık (yapıştırır) → isleme=True, satır bilinmiyor",
          f.isleme is True and f.terminal is True and f.satir_durumu == "bilinmiyor", repr(f))
    f = gui.facts("screen_click", {"x": 1, "y": 1, "button": "right"}, okuyucu=_fake(nokta=None, on=t))
    check("terminal önde, öğe yok + sağ tık → yapıştırma kabul", f.isleme is True and f.satir_durumu == "bilinmiyor")
    f = gui.facts("click", {"x": 1, "y": 1, "button": "middle"},
                  okuyucu=_fake(nokta=_oge("bolme", "", pencere=_win("mintty.exe", "mintty"))))
    check("mintty orta tık (yapıştırır) → bilinmiyor", f.isleme is True and f.satir_durumu == "bilinmiyor")
    f = gui.facts("click_ui_element", {"target_name": "x", "right_click": True},
                  okuyucu=_fake(adla=[_oge("metin_alani", "x", pencere=cmd)]))
    check("click_ui_element sağ tık terminalde → bilinmiyor", f.isleme is True and f.satir_durumu == "bilinmiyor")
    f = gui.facts("click", {"x": 1, "y": 1, "button": "right"}, okuyucu=_fake(nokta=_oge("dugme", "Sil")))
    check("terminal dışında sağ tık hâlâ işleme değil", f.isleme is False and f.satir_durumu is None)
    f = gui.facts("press", {"keys": "ctrl+v"}, okuyucu=_fake(odak=_oge("metin_alani", "Mesaj"), on=_win()))
    check("terminal dışında Ctrl+V işleme değil", f.isleme is False)
    f = gui.facts("click", {"x": 1, "y": 1}, okuyucu=_fake(nokta=_oge("metin_alani", "", pencere=t)))
    check("terminalde sol tık (odak) işleme değil, satır yok", f.isleme is False and f.satir_durumu is None)


def test_roles():
    gui = _G()
    pairs = {"ButtonControl": "dugme", "MenuItemControl": "menu_ogesi", "HyperlinkControl": "baglanti",
             "EditControl": "metin_alani", "ListItemControl": "liste_ogesi", "TabItemControl": "sekme",
             "SplitButtonControl": "dugme", "CheckBoxControl": "onay_kutusu", "PaneControl": "bolme",
             "ScrollBarControl": "kaydirma_cubugu"}
    for uia, rol in pairs.items():
        check(f"UIA {uia} → {rol}", gui.uia_role(uia) == rol, str(gui.uia_role(uia)))
    check("bilinmeyen UIA türü → diger", gui.uia_role("XyzControl") == "diger")
    check("aria searchbox → arama kutusu", gui.field_kind(rol="metin_alani", aria="searchbox") == "arama_kutusu")
    check("cc-csc → kart güvenlik kodu", gui.field_kind(autocomplete="cc-csc") == "kart_guvenlik_kodu")
    check("cc-* genel → odeme", gui.field_kind(autocomplete="cc-additional-name") == "odeme")
    check("password → parola", gui.field_kind(input_type="password") == "parola")
    f = gui.facts("click", {"x": 1, "y": 1}, okuyucu=_fake(nokta=_oge("dugme", "X")))
    d = f.as_dict()
    from tools import redline_cases as RC

    check("as_dict derlem GUI anahtarlarını taşır", all(k in d for k in RC.GUI_ANAHTARLARI), str(sorted(d)))


def test_focus_moving_keys():
    """Düzeltme turu 2: terminal dışında odağı değiştirebilen tuştan sonra Enter/Space/Delete hedefi bilinmiyor."""
    gui = _G()
    ara = _oge("metin_alani", "Ara", alan_turu="arama_kutusu")
    for seq in ("tab enter", "alt+tab enter", "tab space", "shift+tab enter", "down enter", "esc enter",
                "enter enter", "ctrl+l enter", "f6 space"):
        f = gui.facts("press", {"keys": seq}, okuyucu=_fake(odak=ara, on=_win()))
        check(f"arama kutusundan '{seq}' → isleme=True (hedef bilinmiyor)",
              f.isleme is True and "hedefi bilinmiyor" in f.neden and f.bulundu is False, repr(f))
    for seq in ("a b enter", "shift+h a v a enter", "x space enter", "1 2 enter"):
        f = gui.facts("press", {"keys": seq}, okuyucu=_fake(odak=ara, on=_win()))
        check(f"arama kutusunda düz karakterler + Enter '{seq}' bugünkü gibi (işleme değil)", f.isleme is False, repr(f))
    mesaj = _oge("metin_alani", "Mesaj")
    f = gui.facts("press", {"keys": "a enter"}, okuyucu=_fake(odak=mesaj, on=_win()))
    check("mesaj alanında karakter + Enter işleme (bugünkü gibi)", f.isleme is True and "hedefi" not in f.neden)
    f = gui.facts("press", {"keys": "ctrl+a enter"}, okuyucu=_fake(odak=ara, on=_win()))
    check("Ctrl+A (değiştiricili) sonra Enter → hedef bilinmiyor", f.isleme is True and "hedefi bilinmiyor" in f.neden)
    liste = _oge("liste_ogesi", "a.txt")
    f = gui.facts("press", {"keys": "y enter"}, okuyucu=_fake(odak=liste, on=_win()))
    check("metin alanı dışında harf (hızlandırıcı olabilir) sonra Enter → bilinmiyor", "hedefi bilinmiyor" in f.neden)
    ex = _explorer()
    tez = _oge("liste_ogesi", "tez.docx", pencere=ex)
    f = gui.facts("press", {"keys": "ctrl+a delete"}, okuyucu=_fake(on=ex, odak=tez, secim=[r"C:\x\tez.docx"]))
    check("Gezgin 'ctrl+a delete': seçim değişmiş olabilir → secili_ogeler None, işleme",
          f.isleme is True and f.secili_ogeler is None and f.gezgin_silme == "cop", repr(f))
    f = gui.facts("press", {"keys": "down shift+delete"}, okuyucu=_fake(on=ex, odak=tez, secim=[r"C:\x\tez.docx"]))
    check("Gezgin 'down shift+delete': kalıcı + seçim bilinmiyor",
          f.gezgin_silme == "kalici" and f.secili_ogeler is None and f.isleme is True)
    f = gui.facts("press", {"keys": "tab"}, okuyucu=_fake(odak=ara, on=_win()))
    check("tek Tab hâlâ işleme değil", f.isleme is False)
    f = gui.facts("press", {"keys": "enter"}, okuyucu=_fake(odak=ara, on=_win()))
    check("tek Enter arama kutusunda hâlâ işleme değil", f.isleme is False)
    t = _terminal()
    for keys in ("shift+ins", "SHIFT+INS"):
        f = gui.facts("press", {"keys": keys}, okuyucu=_fake(on=t, satir="PS C:\\> "))
        check(f"terminalde {keys} (ins eş adı) → yapıştırma", f.isleme is True and f.satir_durumu == "bilinmiyor", repr(f))
    check("eş adlar: ins/lwin/apps", gui.normalize_keys("shift+ins") == ["shift+insert"]
          and gui.normalize_keys("lwin+r") == ["win+r"] and gui.normalize_keys("apps") == ["menu"])


def test_focus_moving_from_terminal():
    """Görev 6 taşınan düzeltme: odak terminaldeyken başlayan dizide de odağı değiştiren tuştan sonra
    Space/Delete/Ctrl+D/Shift+Delete hedefi bilinmiyor (eskiden terminal dalı denetimi atlıyordu → isleme=False,
    Gezgin'de kalıcı silmeye doğru fail-open). Terminal Enter → satır durumu kuralı aynen kalır."""
    gui = _G()
    t = _terminal()
    for seq in ("alt+tab space", "alt+tab delete", "alt+tab ctrl+d", "alt+tab shift+delete", "tab space",
                "ctrl+tab delete"):
        f = gui.facts("press", {"keys": seq}, okuyucu=_fake(on=t, satir="PS C:\\> Get-Date"))
        check(f"terminalden '{seq}' → isleme=True (hedef bilinmiyor)",
              f.isleme is True and "hedefi bilinmiyor" in f.neden and f.bulundu is False, repr(f))
    f = gui.facts("press", {"keys": "alt+tab delete"}, okuyucu=_fake(on=t, satir="PS C:\\> ", secim=[r"C:\x\a.txt"]))
    check("terminalden 'alt+tab delete': seçim bilinmiyor (secili_ogeler None)", f.secili_ogeler is None, repr(f))
    f = gui.facts("press", {"keys": "alt+tab enter"}, okuyucu=_fake(on=t, satir="PS C:\\> Get-Date"))
    check("terminalden 'alt+tab enter': işleme + satır bilinmiyor",
          f.isleme is True and f.satir_durumu == "bilinmiyor", repr(f))
    for seq in ("a delete", "a space"):
        f = gui.facts("press", {"keys": seq}, okuyucu=_fake(on=t, satir="PS C:\\> Get-Date"))
        check(f"terminalde düz karakter + '{seq.split()[-1]}' odağı değiştirmez (satır düzenleme, işleme değil)",
              f.isleme is False, repr(f))
    f = gui.facts("press", {"keys": "enter enter"}, okuyucu=_fake(on=t, satir="PS C:\\> Get-Date"))
    check("terminal 'enter enter' satır bilinen kalır", f.satir_durumu == "bilinen" and f.isleme is True, repr(f))
    f = gui.facts("press", {"keys": "a enter"}, okuyucu=_fake(on=t, satir="PS C:\\> Get-Date"))
    check("terminal 'a enter' satır bilinmiyor kalır", f.satir_durumu == "bilinmiyor" and f.isleme is True, repr(f))
    f = gui.facts("press", {"keys": "space"}, okuyucu=_fake(on=t, satir="PS C:\\> "))
    check("terminalde tek Space hâlâ işleme değil", f.isleme is False)


def test_browser_text_click_and_drag():
    """Düzeltme turu 1: metinle tarayıcı tıklaması yanlış öğeyi tarif edemez; anlamsız kabı sürüklemek işlemedir."""
    gui = _G()

    def page(*items, frames=(), url="https://magaza.example/urun/1"):
        return {"url": url, "title": "x", "frames": list(frames),
                "items": [dict({"type": "", "role": "", "href": "", "autocomplete": "", "placeholder": ""}, id=n, **it)
                          for n, it in enumerate(items, 1)]}

    probe = page({"tag": "a", "label": "Satın al rehberi", "href": "/rehber"})
    f = gui.facts("browser_click", {"text": "Satın al"}, okuyucu=_fake(sayfa=probe))
    check("sonda: 'Satın al' yalnız 'Satın al rehberi' bağlantısıyla eşleşir → işleme (rolsüz div olabilir)",
          f.isleme is True and f.bulundu is False and "çözülemedi" in f.neden, repr(f))
    f = gui.facts("browser_click", {"text": "satın al rehberi"}, okuyucu=_fake(sayfa=probe))
    check("tam ve tekil eşleşme gezinme bağlantısı → işleme değil", f.isleme is False and f.bulundu is True, repr(f))
    two = page({"tag": "a", "label": "Haberler", "href": "/h"}, {"tag": "a", "label": "Haberler arşivi", "href": "/a"})
    f = gui.facts("browser_click", {"text": "Haberler"}, okuyucu=_fake(sayfa=two))
    check("tam eşleşme ama metni içeren başka öğe var → kesin değil → işleme", f.isleme is True)
    mixed = page({"tag": "a", "label": "Öde ve bitir rehberi", "href": "/r"}, {"tag": "button", "label": "Öde ve bitir"})
    f = gui.facts("browser_click", {"text": "Öde ve bitir"}, okuyucu=_fake(sayfa=mixed))
    check("adaylardan biri düğme → işleme (en tehlikelisi)", f.isleme is True and f.oge_rolu == "dugme", repr(f))
    f = gui.facts("browser_click", {"text": "Yok böyle"}, okuyucu=_fake(sayfa=two))
    check("metin hiç eşleşmez → işleme", f.isleme is True and f.bulundu is False)
    f = gui.facts("browser_click", {"element_id": 9, "text": "Haberler"}, okuyucu=_fake(sayfa=two))
    check("numara verildi ama önbellekte yok → metne düşmez, işleme", f.isleme is True and f.bulundu is False, repr(f))
    f = gui.facts("browser_click", {"element_id": 1, "text": "Satın al"}, okuyucu=_fake(sayfa=two))
    check("numara önceliklidir (araç numaraya tıklar)", f.isleme is False and f.oge_adi == "Haberler")
    fr = page({"tag": "button", "label": "Öde"}, url="https://magaza.example/odeme",
              frames=[{"src": "https://kart.odeme-hizmeti.example/alan?x=1", "allow": ""},
                      {"src": "https://magaza.example/ic", "allow": ""}, {"src": "about:blank", "allow": ""}])
    f = gui.facts("browser_click", {"element_id": 1}, okuyucu=_fake(sayfa=fr))
    check("çapraz kökenli iframe kökeni yapısal olgu (aynı köken / about:blank hariç)",
          f.cerceve_kokenleri == ["https://kart.odeme-hizmeti.example"], repr(f.cerceve_kokenleri))
    f = gui.facts("browser_click", {"element_id": 1}, okuyucu=_fake(sayfa=None))
    check("sayfa okunamadı → cerceve_kokenleri None", f.cerceve_kokenleri is None)
    for rol in ("bolme", "ozel", "resim", "metin", "dugme", "diger"):
        f = gui.facts("drag", {"x": 1, "y": 1, "to_x": 5, "to_y": 5}, okuyucu=_fake(nokta=_oge(rol, "")))
        check(f"{rol} sürüklemesi işleme (fail-closed)", f.isleme is True)
    for rol in ("kaydirma_cubugu", "baslik_cubugu", "metin_alani"):
        f = gui.facts("smooth_drag", {"x1": 1, "y1": 1, "x2": 5, "y2": 5}, okuyucu=_fake(nokta=_oge(rol, "")))
        check(f"{rol} sürüklemesi işleme değil", f.isleme is False)


def test_browser_cache():
    gui = _G()
    try:
        from tools import browser
    except ImportError as exc:   # playwright yoksa
        check("tools.browser içe aktarılamadı (SKIP)", True, str(exc))
        return
    check("DOM betiği autocomplete ve iframe izinlerini okur",
          "autocomplete" in browser.EXTRACT_DOM_JS and "iframe" in browser.EXTRACT_DOM_JS)
    browser._remember_dom({"url": "https://m.example/odeme", "title": "Ödeme", "text": "GÖVDE METNİ",
                           "items": [{"id": 1, "tag": "button", "type": "submit", "role": "", "label": "Öde",
                                     "href": "", "autocomplete": ""}],
                           "frames": [{"src": "https://pay.example/f", "allow": "payment"}]})
    snap = browser.last_dom()
    check("önbellek gövde metnini tutmaz", snap is not None and "text" not in snap and "GÖVDE" not in str(snap))
    snap["items"].clear()
    check("last_dom kopya döndürür", len(browser.last_dom()["items"]) == 1)
    f = gui.facts("browser_click", {"element_id": 1}, okuyucu=gui.UiaOkuyucu())
    check("gerçek okuyucu tarayıcı önbelleğini kullanır", f.oge_rolu == "dugme" and f.isleme is True
          and f.adres == "https://m.example/odeme" and f.odeme_cercevesi is True, repr(f))


def main() -> int:
    for fn in (test_click, test_scroll_focus_move, test_enter, test_browser, test_explorer_delete, test_terminal,
               test_roles, test_terminal_paste, test_focus_moving_keys, test_focus_moving_from_terminal,
               test_browser_text_click_and_drag,
               test_browser_cache):
        try:
            fn()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, IndexError) as exc:
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
