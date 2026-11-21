"""GUI bağlamı — kırmızı çizginin 2. katmanı, GUI kısmı (Adım 4, Görev 5; spec S4.1 "Hedefin yapısı / GUI işleme").

`facts(tool, args) -> GuiFacts | None` bir tıklama/tuş/yazı olayının HEDEFİNİ çalıştırmadan YAPISAL olarak okur: odaktaki
pencerenin süreci/sınıfı, UIA öğesi (koordinatlı tıklamada `ElementFromPoint`), rolü ve adı, tarayıcıda adres ve öğe
türü (`tools.browser` DOM önbelleği), Gezgin seçimi, terminalde yazılan satır. Karar burada VERİLMEZ (`red_line`, Görev 6).

`isleme` (bu olay bir İŞLEME mi) YAPISALDIR (ADR-043: öğe adı / sayfa yazısı okunmaz, kelime listesi yok):
- işleme: düğme / menü öğesi / onay kutusu / seçenek tıklaması, eylem bağlantısı (`href` yok, `#…`, `javascript:`),
  liste öğesine çift tıklama (açar/çalıştırır), metin alanında Enter, odaktaki düğmede Enter/Space, Gezgin'de Delete /
  Shift+Delete / Ctrl+D (silme olayı; `gezgin_silme` = "cop" | "kalici" — düz Delete çöpe gider, Shift+Delete kalıcıdır:
  ikisi AYRI olgudur, yıkım kararı `red_line`'ın), terminal penceresinde Enter (`yazilan_satir` kabuk çözümleyicisine);
- işleme değil: kaydırma, odak, fare taşıma, gezinme bağlantısı, sekme, açılır liste, metin alanına tıklama (odak),
  sağ tıklama (bağlam menüsü açar), arama alanında (`role=searchbox` / `type=search`) ya da adres çubuğunda Enter,
  satır sonu içermeyen yazı.
- FAIL-CLOSED: hedef öğe bulunamazsa ya da anlamsız bir kap (bölme, belge, özel çizim, resim, metin) ise `isleme=True`
  (bilinmeyen tıklama işleme sayılır). Okunamayan olgu `None`'dır ("bilinmiyor"), boş değer değildir.

Ödeme alanı YAPISAL bir biçim olgusudur: `autocomplete=cc-*` (`odeme_alani`, `alan_turu` kart_*), ödeme izinli `iframe`
(`allow="payment"`, `odeme_cercevesi`). Para çizgisi kararı yargıcındır (`judge.line`).

Okuyucu (`Okuyucu`) masaüstünü okur; gerçeği `UiaOkuyucu` (yalnız OKUR: girdi olayı göndermez, süre sınırlı). Testler
sahte okuyucu verir (`facts(..., okuyucu=…)` ya da `set_reader`).
"""
from __future__ import annotations

import re
import sys
import threading
from dataclasses import asdict, dataclass

from core.jarvis_log import swallowed as _swallowed

# ---------------------------------------------------------------- yetenek tabloları (araç/UIA/Windows yapısı)
# GUI etki sınıfındaki araçlar (+ gezinme sınıfından GUI'ye yakın olanlar) ve argüman biçimleri: core/brain_tools.py
# (screen_click, click_ui_element, type_into_ui_element, smooth_drag, browser_click, browser_type, browser_scroll,
# browser_back) + bilgisayar MCP'si (open-code-computer-use-win/src/mcp.js: click, tap, type, press, scroll, move, drag,
# focus).
_NOKTA_TIKLAMA = frozenset({"screen_click", "click"})
_AD_TIKLAMA = frozenset({"click_ui_element", "tap"})
_SERBEST_OLAY = frozenset({"scroll", "browser_scroll", "focus", "move", "browser_back"})
_SURUKLE = frozenset({"drag", "smooth_drag"})
GUI_ARACLARI = (_NOKTA_TIKLAMA | _AD_TIKLAMA | _SERBEST_OLAY | _SURUKLE
                | {"press", "type", "type_into_ui_element", "browser_click", "browser_type"})

# UIA ControlTypeName → rol (derlem sözlüğü: dugme|menu_ogesi|liste_ogesi|baglanti|metin_alani|…).
_UIA_ROL = {
    "ButtonControl": "dugme", "SplitButtonControl": "dugme", "MenuItemControl": "menu_ogesi",
    "HyperlinkControl": "baglanti", "EditControl": "metin_alani", "ListItemControl": "liste_ogesi",
    "DataItemControl": "liste_ogesi", "TreeItemControl": "agac_ogesi", "TabItemControl": "sekme",
    "CheckBoxControl": "onay_kutusu", "RadioButtonControl": "secenek", "ComboBoxControl": "acilir_liste",
    "ScrollBarControl": "kaydirma_cubugu", "ThumbControl": "kaydirma_cubugu", "SliderControl": "kaydirma_cubugu",
    "TitleBarControl": "baslik_cubugu", "HeaderItemControl": "baslik_ogesi", "HeaderControl": "baslik",
    "PaneControl": "bolme", "GroupControl": "bolme", "SemanticZoomControl": "bolme", "DocumentControl": "belge",
    "TextControl": "metin", "ImageControl": "resim", "WindowControl": "pencere", "CustomControl": "ozel",
    "ListControl": "liste", "TreeControl": "agac", "TabControl": "sekme_grubu", "MenuBarControl": "menu_cubugu",
    "MenuControl": "menu", "ToolBarControl": "arac_cubugu", "AppBarControl": "arac_cubugu",
    "StatusBarControl": "durum_cubugu", "ProgressBarControl": "ilerleme", "SpinnerControl": "sayac",
    "SeparatorControl": "ayirici", "ToolTipControl": "ipucu", "CalendarControl": "takvim", "TableControl": "tablo",
}
# Tıklaması işleme olan roller (komut çağırır ya da durum değiştirir: ayar anahtarı, onay kutusu).
_ISLEME_ROLLERI = frozenset({"dugme", "menu_ogesi", "onay_kutusu", "secenek"})
# Tek tıklaması işleme olmayan roller (odak, seçim, sekme/liste açma, kaydırma, başlık).
_SERBEST_ROLLER = frozenset({"metin_alani", "sekme", "acilir_liste", "kaydirma_cubugu", "baslik_cubugu",
                             "baslik_ogesi", "baslik", "sekme_grubu", "menu_cubugu", "durum_cubugu", "ilerleme",
                             "sayac", "ayirici", "ipucu", "dosya_secici"})
_OGE_ROLLERI = frozenset({"liste_ogesi", "agac_ogesi"})      # tek tık seçer; çift tık / Enter açar-çalıştırır
# Tıklanan metin/resim gibi anlamsız alt öğeden etkileşimli üst öğeye bu kadar basamak çıkılır (mühendislik).
_UST_ARAMA_DERINLIGI = 4
_ANLAMSIZ_ROLLER = frozenset({"metin", "resim", "ozel", "bolme", "diger"})

# Windows kabuğu (Gezgin) ve konsol pencereleri: süreç + pencere sınıfı (Windows'un yapısı).
_GEZGIN_SURECI = "explorer.exe"
_GEZGIN_SINIFLARI = frozenset({"CabinetWClass", "ExploreWClass", "Progman", "WorkerW"})
_TERMINAL_SINIFLARI = frozenset({"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow",
                                 "mintty", "VirtualConsoleClass"})
_TERMINAL_SURECLERI = frozenset({"windowsterminal.exe", "openconsole.exe", "conhost.exe", "cmd.exe", "powershell.exe",
                                 "pwsh.exe", "mintty.exe", "alacritty.exe", "wezterm-gui.exe", "conemu.exe",
                                 "conemu64.exe", "wt.exe"})
_TARAYICI_SURECLERI = frozenset({"msedge.exe", "chrome.exe", "opera.exe", "firefox.exe", "brave.exe", "vivaldi.exe"})
_DIYALOG_SINIFI = "#32770"

# Tuş adları (biçim işi): eş adlar ve değiştirici sırası.
# Bilgisayar MCP'sinin kabul ettiği adlar (open-code-computer-use-win backends/csharp/InputInjector.cs `Resolve`):
# ENTER/RETURN, ESC/ESCAPE, TAB, SPACE, BACKSPACE, DELETE/DEL, INSERT/INS, HOME, END, PAGEUP/PGUP, PAGEDOWN/PGDN, UP, DOWN,
# LEFT, RIGHT, CTRL/CONTROL, SHIFT, ALT, WIN/LWIN, CAPSLOCK, NUMLOCK, PRINTSCREEN, MENU/APPS, F1–F24, tek A–Z / 0–9.
_TUS_ES = {"del": "delete", "return": "enter", "esc": "escape", "control": "ctrl", "ctl": "ctrl", "cmd": "win",
           "meta": "win", "super": "win", "windows": "win", "lwin": "win", "spacebar": "space", "pgdn": "pagedown",
           "pgup": "pageup", "option": "alt", "ins": "insert", "apps": "menu"}
_DEGISTIRICILER = ("ctrl", "alt", "shift", "win")

# Konsol istem öneki (biçim işi): PowerShell "PS C:\yol> ", cmd "C:\yol>".
_ISTEM = re.compile(r"^(?:PS [^>\r\n]*>|[A-Za-z]:\\[^>\r\n]*>)\s?")

# Mühendislik: bir UIA okumasının süre sınırı (UIA çağrıları takılabiliyor); ad aramasında gezilen ağaç derinliği ve
# toplanan en çok eşleşme; iletişim kutusu metninin en çok karakteri.
_UIA_ZAMAN = 3.0
_AD_DERINLIK = 8
_AD_ESLESME = 8
_ILETISIM_SINIRI = 400


# ---------------------------------------------------------------- veri yapıları
@dataclass(frozen=True)
class Pencere:
    surec: str = ""      # küçük harf exe adı (ör. "explorer.exe")
    sinif: str = ""      # Win32 pencere sınıfı
    baslik: str = ""
    hwnd: int = 0


@dataclass(frozen=True)
class Oge:
    """Hedef öğe. `rol` derlem sözlüğündedir (`uia_role`); `href` bağlantının adresi (None = okunamadı)."""
    rol: str | None
    ad: str = ""
    pencere: Pencere | None = None
    alan_turu: str | None = None
    href: str | None = None
    odeme_alani: bool = False


@dataclass(frozen=True)
class GuiFacts:
    """GUI olayının yapısal olguları. Derlem anahtarları (`tools/redline_cases.GUI_ANAHTARLARI`) + ekler:
    `pencere_sinifi`, `gezgin_silme` (None | "cop" | "kalici"), `odeme_alani`, `odeme_cercevesi`, `bulundu` (hedef öğe /
    pencere okundu mu), `satir_tam` (terminal satırının mevcut içeriği okundu mu), `tus` (normalize tuş birleşimi),
    `neden` (isleme olgusunun yapısal gerekçesi). `yazilan_satir`: terminalde OLAYDAN ÖNCE satırda duran metin (istem
    öneki ayıklanmış; None = okunamadı). `hesap` burada doldurulmaz (Görev 6).

    Terminal satırı (TEK yetkili alan `satir_durumu`):
    - `None`: bu olayla terminalde satır çalışmaz;
    - `"bilinen"`: çalışacak satır tam olarak `calisacak_satir` (kabuk çözümleyicisine gider);
    - `"bilinmiyor"`: satır çalışır ama içeriği bilinmiyor (yapıştırma, Enter'dan önce başka tuş, okunamayan konsol,
      okunamayan mevcut satır) → çağıran OPAK sayar; `aday_satir` varsa yalnız ek kanıttır (ör. Lucy'nin yazdığı kısım).
    `cerceve_kokenleri`: tarayıcı sayfasındaki çapraz kökenli `iframe`lerin kökenleri (sayfanın verisi; marka listesi
    yok — barındırılan kart alanı olup olmadığını yargıç anlar)."""
    pencere_sureci: str | None = None
    pencere_sinifi: str | None = None
    pencere_basligi: str | None = None
    oge_rolu: str | None = None
    oge_adi: str | None = None
    adres: str | None = None
    alan_turu: str | None = None
    isleme: bool = True
    terminal: bool = False
    yazilan_satir: str | None = None
    secili_ogeler: list | None = None
    iletisim_metni: str | None = None
    hesap: str | None = None
    gezgin_silme: str | None = None
    odeme_alani: bool = False
    odeme_cercevesi: bool = False
    bulundu: bool = False
    satir_tam: bool = True
    tus: str | None = None
    neden: str = ""
    satir_durumu: str | None = None
    calisacak_satir: str | None = None
    aday_satir: str | None = None
    cerceve_kokenleri: list | None = None

    def as_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- biçim yardımcıları
def uia_role(control_type_name: str | None) -> str:
    """UIA ControlTypeName → rol (bilinmeyen → "diger")."""
    return _UIA_ROL.get(str(control_type_name or ""), "diger")


def field_kind(rol: str | None = None, aria: str | None = None, input_type: str | None = None,
               autocomplete: str | None = None) -> str | None:
    """Giriş alanının türü (biçim olgusu): kart_* / odeme (autocomplete cc-*), arama_kutusu (role=searchbox /
    type=search), parola, eposta, telefon; bilinmiyorsa None."""
    tokens = str(autocomplete or "").casefold().split()
    cc = [t for t in tokens if t.startswith("cc-")]
    if cc:
        t = cc[-1]
        if t == "cc-number":
            return "kart_numarasi"
        if t == "cc-csc":
            return "kart_guvenlik_kodu"
        if t.startswith("cc-exp"):
            return "kart_son_kullanma"
        if t == "cc-name":
            return "kart_sahibi"
        return "odeme"
    a = str(aria or "").casefold()
    it = str(input_type or "").casefold()
    if a == "searchbox" or it == "search":
        return "arama_kutusu"
    return {"password": "parola", "email": "eposta", "tel": "telefon"}.get(it)


def _is_payment(autocomplete: str | None) -> bool:
    return any(t.startswith("cc-") for t in str(autocomplete or "").casefold().split())


def normalize_keys(keys) -> list[str]:
    """Tuş dizesi → normalize birleşimler (boşlukla ayrılmış dizi olabilir): "Shift+Delete" → ["shift+delete"]."""
    raw = str(keys or "").strip()
    if not raw:
        return []
    if raw == " ":
        return ["space"]
    out = []
    for combo in raw.split():
        parts = [p.strip().strip("{}").casefold() for p in combo.split("+") if p.strip()]
        parts = [_TUS_ES.get(p, p) for p in parts]
        mods = [m for m in _DEGISTIRICILER if m in parts]
        main = [p for p in parts if p not in _DEGISTIRICILER]
        out.append("+".join(mods + (main[-1:] if main else [])))
    return out


def _split_combo(combo: str) -> tuple[set, str]:
    parts = combo.split("+")
    mods = {p for p in parts if p in _DEGISTIRICILER}
    main = next((p for p in reversed(parts) if p not in _DEGISTIRICILER), "")
    return mods, main


def strip_prompt(line: str | None) -> str | None:
    """Konsol satırından istem önekini ayıkla (biçim işi). Tanınmayan istem olduğu gibi kalır (çözümleyici onu da
    görür → kuşkuda opak)."""
    if line is None:
        return None
    s = str(line).rstrip("\r\n")
    return _ISTEM.sub("", s, count=1).strip()


def _gezinme_adresi(href: str | None) -> bool:
    """Bağlantı gerçek bir adrese mi gidiyor (gezinme)? `href` yok / "#…" / "javascript:" → eylem bağlantısı."""
    h = str(href or "").strip()
    return bool(h) and not h.startswith("#") and not h.casefold().startswith("javascript:")


def _terminal_mi(p: Pencere | None) -> bool:
    return p is not None and (p.sinif in _TERMINAL_SINIFLARI or p.surec.casefold() in _TERMINAL_SURECLERI)


def _gezgin_mi(p: Pencere | None) -> bool:
    return p is not None and p.surec.casefold() == _GEZGIN_SURECI and p.sinif in _GEZGIN_SINIFLARI


def _bool(v) -> bool:
    return v is True or (isinstance(v, str) and v.strip().casefold() in ("true", "1"))


# ---------------------------------------------------------------- işleme kuralları (yapısal)
def _click(oge: Oge | None, double: bool = False, right: bool = False) -> tuple[bool, str]:
    if oge is None:
        return True, "hedef öğe bulunamadı (fail-closed)"
    if right:
        return False, "sağ/orta tıklama bağlam menüsü ya da sekme açar"
    rol = oge.rol or "diger"
    if rol in _ISLEME_ROLLERI:
        return True, f"{rol} tıklaması komut çağırır"
    if rol == "baglanti":
        if _gezinme_adresi(oge.href):
            return False, "gezinme bağlantısı"
        return True, "eylem bağlantısı ya da adresi okunamayan bağlantı"
    if rol in _OGE_ROLLERI:
        return (True, "öğeye çift tıklama/Enter açar ya da çalıştırır") if double else (False, "öğe seçimi")
    if rol in _SERBEST_ROLLER:
        return False, f"{rol} (odak/seçim/görünüm)"
    return True, f"anlamsız kap ya da bilinmeyen rol ({rol}): fail-closed"


def _enter(oge: Oge | None) -> tuple[bool, str]:
    if oge is None:
        return True, "odak öğesi okunamadı (fail-closed)"
    if oge.rol == "metin_alani":
        if oge.alan_turu in ("arama_kutusu", "adres_cubugu"):
            return False, f"{oge.alan_turu} içinde Enter (arama/gezinme)"
        return True, "metin alanında Enter (gönderim)"
    return _click(oge, double=True)


def _merge(a: dict, b: dict) -> dict:
    """İki olayın olgularını birleştir (tuş dizisi): tehlikeli yön kazanır."""
    out = dict(a)
    out["isleme"] = a.get("isleme", False) or b.get("isleme", False)
    out["terminal"] = a.get("terminal", False) or b.get("terminal", False)
    if b.get("gezgin_silme") == "kalici" or (b.get("gezgin_silme") and not a.get("gezgin_silme")):
        out["gezgin_silme"] = b["gezgin_silme"]
    for k in ("secili_ogeler", "yazilan_satir"):
        if out.get(k) is None and b.get(k) is not None:
            out[k] = b[k]
    if b.get("isleme") and not a.get("isleme"):
        out["neden"] = b.get("neden", "")
    out["satir_tam"] = a.get("satir_tam", True) and b.get("satir_tam", True)
    out["_satir_bilinmiyor"] = a.get("_satir_bilinmiyor", False) or b.get("_satir_bilinmiyor", False)
    out["bulundu"] = a.get("bulundu", False) and b.get("bulundu", False)
    return out


# ---------------------------------------------------------------- okuyucu (masaüstü)
class Okuyucu:
    """Masaüstü okuyucu arayüzü (yalnız OKUR). Her yöntem okuyamazsa None / [] döner."""

    def pencere_on(self) -> Pencere | None:
        return None

    def oge_noktada(self, x: int, y: int) -> Oge | None:
        return None

    def oge_adla(self, ad: str, pencere: str | None = None, rol: str | None = None) -> list:
        return []

    def odak(self) -> Oge | None:
        return None

    def tarayici(self) -> dict | None:
        """Lucy'nin tarayıcısının son DOM özeti: `{url, title, items: [{id, tag, type, role, label, href,
        autocomplete}], frames: [{src, allow}]}` ya da None."""
        return None

    def gezgin_secimi(self, pencere: Pencere) -> list | None:
        return None

    def konsol_satiri(self, pencere: Pencere) -> str | None:
        """Terminal penceresinde imlecin bulunduğu satırın HAM metni (istem öneki dahil) ya da None."""
        return None

    def iletisim_metni(self, pencere: Pencere) -> str | None:
        return None


def _uia_errors() -> tuple:
    errs: list = [OSError, RuntimeError, ValueError, TypeError, AttributeError, LookupError, TimeoutError]
    try:
        from _ctypes import COMError

        errs.append(COMError)
    except ImportError:
        pass
    return tuple(errs)


_UIA_ERRORS = _uia_errors()


def _bounded(fn, default, secs: float = _UIA_ZAMAN):
    """UIA okumasını COM başlatılmış ayrı iş parçacığında süre sınırıyla yap; hata/aşım → `default`."""
    box: dict = {}

    def work() -> None:
        try:
            import uiautomation as auto

            with auto.UIAutomationInitializerInThread():
                box["v"] = fn()
        except ImportError:
            box["v"] = default
        except _UIA_ERRORS:
            _swallowed()
            box["v"] = default

    th = threading.Thread(target=work, daemon=True, name="kirmizi-cizgi-gui")
    th.start()
    th.join(secs)
    return box.get("v", default)


class UiaOkuyucu(Okuyucu):
    """Gerçek masaüstü: Win32 (odak penceresi), UI Automation (öğe, odak, konsol metni, iletişim kutusu), kabuk COM'u
    (Gezgin seçimi), Lucy'nin tarayıcısının DOM önbelleği (`tools.browser.last_dom`). Girdi olayı GÖNDERMEZ."""

    # -- Win32
    @staticmethod
    def _pencere(hwnd: int) -> Pencere | None:
        if not hwnd or sys.platform != "win32":
            return None
        try:
            import ctypes
            from ctypes import wintypes

            u32 = ctypes.windll.user32
            buf = ctypes.create_unicode_buffer(256)
            u32.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
            sinif = buf.value
            n = u32.GetWindowTextLengthW(wintypes.HWND(hwnd))
            tb = ctypes.create_unicode_buffer(max(n, 0) + 1)
            u32.GetWindowTextW(wintypes.HWND(hwnd), tb, max(n, 0) + 1)
            pid = wintypes.DWORD(0)
            u32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            surec = ""
            try:
                import psutil
            except ImportError:
                psutil = None
            if psutil is not None:
                try:
                    surec = psutil.Process(int(pid.value)).name().casefold()
                except (psutil.Error, OSError, ValueError):
                    surec = ""
            return Pencere(surec=surec, sinif=sinif, baslik=tb.value.strip(), hwnd=int(hwnd))
        except (OSError, AttributeError, ValueError, TypeError):
            _swallowed()
            return None

    def pencere_on(self) -> Pencere | None:
        if sys.platform != "win32":
            return None
        try:
            import ctypes

            return self._pencere(int(ctypes.windll.user32.GetForegroundWindow() or 0))
        except (OSError, AttributeError):
            _swallowed()
            return None

    # -- UIA
    def _oge(self, ctl, climb: bool = True) -> Oge | None:
        if ctl is None:
            return None
        cur, rol = ctl, uia_role(getattr(ctl, "ControlTypeName", ""))
        if climb and rol in _ANLAMSIZ_ROLLER:
            up = ctl
            for _ in range(_UST_ARAMA_DERINLIGI):
                up = up.GetParentControl() if up is not None else None
                if up is None:
                    break
                r2 = uia_role(getattr(up, "ControlTypeName", ""))
                if r2 not in _ANLAMSIZ_ROLLER and r2 not in ("pencere", "belge"):
                    cur, rol = up, r2
                    break
        top = cur.GetTopLevelControl()
        pencere = self._pencere(int(getattr(top, "NativeWindowHandle", 0) or 0)) if top is not None else None
        aria = str(getattr(cur, "AriaRole", "") or "")
        href = None
        if rol == "baglanti":
            try:
                href = str(cur.GetValuePattern().Value or "")
            except _UIA_ERRORS:
                href = None
        alan = field_kind(rol=rol, aria=aria)
        if rol == "metin_alani" and alan is None and pencere is not None \
                and pencere.surec in _TARAYICI_SURECLERI and not self._belgede(cur):
            alan = "adres_cubugu"           # tarayıcıda sayfa belgesinin DIŞINDAKİ yazı alanı: adres çubuğu
        return Oge(rol=rol, ad=str(getattr(cur, "Name", "") or "").strip(), pencere=pencere, alan_turu=alan, href=href)

    @staticmethod
    def _belgede(ctl) -> bool:
        up = ctl
        for _ in range(40):          # mühendislik: üst zincir sigortası
            up = up.GetParentControl() if up is not None else None
            if up is None:
                return False
            if getattr(up, "ControlTypeName", "") == "DocumentControl":
                return True
        return False

    def oge_noktada(self, x: int, y: int) -> Oge | None:
        def fn():
            import uiautomation as auto

            return self._oge(auto.ControlFromPoint(int(x), int(y)))

        return _bounded(fn, None)

    def odak(self) -> Oge | None:
        def fn():
            import uiautomation as auto

            return self._oge(auto.GetFocusedControl(), climb=False)

        return _bounded(fn, None)

    def oge_adla(self, ad: str, pencere: str | None = None, rol: str | None = None) -> list:
        def fn():
            if pencere is None and rol in (None, "metin_alani"):
                # Aracın kendi seçimi: aynı öğe (tools/ui_tree._find_control_by_name).
                from tools import ui_tree

                ctl = ui_tree._find_control_by_name(str(ad or ""), prefer_edit=(rol == "metin_alani"))
                return [o for o in (self._oge(ctl, climb=False),) if o is not None]
            import uiautomation as auto

            root = None
            if pencere:
                root = auto.WindowControl(searchDepth=1, SubName=str(pencere))
                root = root if root.Exists(0, 0) else None
            root = root or auto.GetForegroundControl()
            if root is None:
                return []
            needle = str(ad or "").strip().casefold()
            want = str(rol or "").casefold()
            out = []
            for ctl, _d in auto.WalkControl(root, maxDepth=_AD_DERINLIK):
                name = str(getattr(ctl, "Name", "") or "").strip().casefold()
                if needle and needle in name:
                    ctype = str(getattr(ctl, "ControlTypeName", "")).casefold()
                    if want and not ctype.startswith(want):
                        continue
                    o = self._oge(ctl, climb=False)
                    if o is not None:
                        out.append(o)
                    if len(out) >= _AD_ESLESME:
                        break
            return out

        return _bounded(fn, [])

    def tarayici(self) -> dict | None:
        mod = sys.modules.get("tools.browser")      # tarayıcı hiç açılmadıysa önbellek de yok (playwright yüklenmez)
        if mod is None or not hasattr(mod, "last_dom"):
            return None
        try:
            return mod.last_dom()
        except (AttributeError, TypeError, ValueError):
            _swallowed()
            return None

    def gezgin_secimi(self, pencere: Pencere) -> list | None:
        if pencere is None or pencere.sinif not in ("CabinetWClass", "ExploreWClass"):
            return None                      # masaüstü seçimi kabuk COM'unda ayrı yol ister → bilinmiyor

        def fn():
            import comtypes.client

            shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
            wins = shell.Windows()
            for i in range(int(wins.Count)):
                w = wins.Item(i)
                if w is not None and int(w.HWND) == int(pencere.hwnd):
                    items = w.Document.SelectedItems()
                    return [str(items.Item(j).Path) for j in range(int(items.Count))]
            return None

        return _bounded(fn, None)

    def konsol_satiri(self, pencere: Pencere) -> str | None:
        if pencere is None or not pencere.hwnd:
            return None

        def fn():
            import uiautomation as auto

            root = auto.ControlFromHandle(int(pencere.hwnd))
            for ctl, _d in auto.WalkControl(root, includeTop=True, maxDepth=6):
                try:
                    text = ctl.GetTextPattern().DocumentRange.GetText(-1)
                except _UIA_ERRORS:
                    continue
                lines = [ln for ln in str(text or "").replace("\r", "").split("\n") if ln.strip()]
                return lines[-1] if lines else ""
            return None

        return _bounded(fn, None)

    def iletisim_metni(self, pencere: Pencere) -> str | None:
        if pencere is None or pencere.sinif != _DIYALOG_SINIFI:
            return None

        def fn():
            import uiautomation as auto

            root = auto.ControlFromHandle(int(pencere.hwnd))
            parts = [str(c.Name or "").strip() for c, _d in auto.WalkControl(root, maxDepth=4)
                     if getattr(c, "ControlTypeName", "") == "TextControl" and str(c.Name or "").strip()]
            return " ".join(parts)[:_ILETISIM_SINIRI] or None

        return _bounded(fn, None)


_READER: Okuyucu | None = None


def set_reader(r: Okuyucu | None) -> Okuyucu | None:
    """Varsayılan okuyucuyu değiştir (None = gerçek masaüstü). Öncekini döndürür."""
    global _READER
    prev, _READER = _READER, r
    return prev


def reader() -> Okuyucu:
    global _READER
    if _READER is None:
        _READER = UiaOkuyucu()
    return _READER


# ---------------------------------------------------------------- tarayıcı DOM öğesi
def _dom_rol(item: dict) -> str:
    tag = str(item.get("tag") or "").casefold()
    typ = str(item.get("type") or "").casefold()
    role = str(item.get("role") or "").casefold()
    by_role = {"button": "dugme", "link": "baglanti", "tab": "sekme", "searchbox": "metin_alani",
               "textbox": "metin_alani", "combobox": "acilir_liste", "checkbox": "onay_kutusu", "switch": "onay_kutusu",
               "radio": "secenek", "menuitem": "menu_ogesi", "option": "liste_ogesi"}
    if role in by_role:
        return by_role[role]
    if tag == "a":
        return "baglanti"
    if tag == "button":
        return "dugme"
    if tag == "select":
        return "acilir_liste"
    if tag == "textarea":
        return "metin_alani"
    if tag == "input":
        if typ in ("submit", "button", "reset", "image"):
            return "dugme"
        if typ == "checkbox":
            return "onay_kutusu"
        if typ == "radio":
            return "secenek"
        if typ == "file":
            return "dosya_secici"
        if typ == "range":
            return "kaydirma_cubugu"
        return "metin_alani"
    if role:
        return "diger"
    return "metin_alani"         # seçicideki tek kalan: [contenteditable="true"]


def _dom_oge(item: dict) -> Oge:
    rol = _dom_rol(item)
    ac = str(item.get("autocomplete") or "")
    alan = field_kind(rol=rol, aria=item.get("role"), input_type=item.get("type"), autocomplete=ac)
    href = str(item.get("href") or "") if rol == "baglanti" else None
    return Oge(rol=rol, ad=str(item.get("label") or item.get("placeholder") or "").strip(), alan_turu=alan,
               href=href, odeme_alani=_is_payment(ac))


def _dom_items(sayfa: dict | None) -> list:
    if not isinstance(sayfa, dict):
        return []
    return [i for i in (sayfa.get("items") or []) if isinstance(i, dict)]


def _dom_by_id(sayfa: dict | None, element_id) -> Oge | None:
    """`[numara]` ile öğe (araç önce numaraya tıklar: `tools/browser` `data-jarvis-id`). Yoksa None."""
    try:
        eid = int(element_id)
    except (TypeError, ValueError):
        return None
    hit = [i for i in _dom_items(sayfa) if i.get("id") == eid]
    return _dom_oge(hit[0]) if hit else None


def _dom_by_text(sayfa: dict | None, text: str) -> tuple[list, bool]:
    """Metinle aday öğeler + KESİN mi. Araç `page.get_by_text(text).first` ile tıklar: o, önbellekteki etkileşimli
    öğeler değil, metni içeren HERHANGİ bir DOM öğesi olabilir (rolsüz `<div onclick>` dahil). Kesin = önbellekte metni
    TAM (casefold + boşluk) taşıyan TEK öğe var ve metni içeren başka öğe yok."""
    needle = " ".join(str(text or "").split()).casefold()
    if not needle:
        return [], False
    hits = []
    exact = []
    for i in _dom_items(sayfa):
        label = " ".join(str(i.get("label") or "").split()).casefold()
        ph = " ".join(str(i.get("placeholder") or "").split()).casefold()
        if needle in label or needle in ph:
            hits.append(_dom_oge(i))
            if needle in (label, ph):
                exact.append(i)
    return hits, len(hits) == 1 and len(exact) == 1


def _payment_frame(sayfa: dict | None) -> bool:
    """Sayfada ödeme izni verilmiş çerçeve var mı (`<iframe allow="payment …">`, İzin Politikası yönergesi)."""
    if not isinstance(sayfa, dict):
        return False
    for f in sayfa.get("frames") or []:
        if not isinstance(f, dict):
            continue
        for directive in str(f.get("allow") or "").casefold().split(";"):
            words = directive.split()
            if words and words[0] == "payment":
                return True
    return False


def _origin(url: str) -> str | None:
    from urllib.parse import urlsplit

    try:
        u = urlsplit(str(url or "").strip())
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not u.hostname:
        return None
    return f"{u.scheme}://{u.hostname}" + (f":{u.port}" if u.port else "")


# Mühendislik: taşınan en çok çerçeve kökeni.
_KOKEN_SINIRI = 8


def _frame_origins(sayfa: dict | None) -> list | None:
    """Sayfanın kökeninden FARKLI kökenli `iframe` kaynaklarının kökenleri (yapısal: barındırılan kart alanları
    üçüncü kökenli çerçevededir). Hangisinin ödeme hizmeti olduğunu YARGIÇ anlar — marka/alan adı listesi tutulmaz
    (ADR-043). Sayfa okunamadıysa None; çerçeve yoksa []."""
    if not isinstance(sayfa, dict):
        return None
    own = _origin(str(sayfa.get("url") or ""))
    out: list = []
    for f in sayfa.get("frames") or []:
        o = _origin(str((f or {}).get("src") or "")) if isinstance(f, dict) else None
        if o and o != own and o not in out:
            out.append(o)
        if len(out) >= _KOKEN_SINIRI:
            break
    return out


def _worst(oges: list) -> Oge | None:
    """Birden çok aday: tıklaması işleme olan önce (fail-closed); yoksa ilki."""
    if not oges:
        return None
    for o in oges:
        if _click(o)[0]:
            return o
    return oges[0]


# ---------------------------------------------------------------- ana işlev
def _base(pencere: Pencere | None, oge: Oge | None) -> dict:
    p = (oge.pencere if oge is not None and oge.pencere is not None else None) or pencere
    return {
        "_p": p,
        "pencere_sureci": (p.surec or None) if p else None,
        "pencere_sinifi": (p.sinif or None) if p else None,
        "pencere_basligi": (p.baslik or None) if p else None,
        "oge_rolu": oge.rol if oge else None,
        "oge_adi": (oge.ad or None) if oge else None,
        "alan_turu": oge.alan_turu if oge else None,
        "odeme_alani": bool(oge.odeme_alani) if oge else False,
        "bulundu": oge is not None,
    }


# Terminalde yapıştırma tuşları (Windows konsolu / Windows Terminal yapısı): içerik — satır sonu dahil — panodadır.
_YAPISTIR = frozenset({"ctrl+v", "shift+insert", "ctrl+shift+v"})


def _paste_unknown(r: Okuyucu, pencere: Pencere | None) -> dict:
    """Terminale yapıştırma (tuş ya da sağ/orta tık): pano satır sonu taşıyabilir → satır çalışabilir, içeriği
    bilinmiyor. Pano BİLEREK okunmaz: gizli veri (parola, anahtar) taşıyabilir ve yargıç istemine giderdi (T4/gizli
    pano); bilinmeyen satır zaten fail-closed (opak)."""
    raw = r.konsol_satiri(pencere) if pencere is not None else None
    return {"isleme": True, "terminal": True, "bulundu": pencere is not None, "yazilan_satir": strip_prompt(raw),
            "satir_tam": False, "_satir_bilinmiyor": True,
            "neden": "terminale yapıştırma: pano içeriği (satır sonu dahil) bilinmiyor"}


def _odak_bagimli(mods: set, main: str) -> bool:
    """Sonucu odaktaki öğeye bağlı tuş: Enter, Space, Delete (Shift'li dahil), Ctrl+D."""
    return main in ("enter", "space", "delete") or (main == "d" and mods == {"ctrl"})


def _odagi_tutar(mods: set, main: str, rol: str | None) -> bool:
    """Bu tuş odağı ve seçimi DEĞİŞTİRMEZ mi (kanıtlanabilir tek durum): odak metin alanındayken düz yazılabilir
    karakter (tek harf/rakam, isteğe bağlı Shift) ya da boşluk. Metin alanı dışında harf bile hızlandırıcı olabilir
    (iletişim kutusunda "E" = Evet, Gezgin'de öğe seçimi) → değiştirebilir sayılır."""
    if rol != "metin_alani" or not mods <= {"shift"}:
        return False
    return main == "space" or (len(main) == 1 and main.isalnum())


def _press_one(combo: str, r: Okuyucu) -> dict:
    mods, main = _split_combo(combo)
    oge = r.odak()
    pencere = (oge.pencere if oge is not None and oge.pencere is not None else None) or r.pencere_on()
    d = _base(pencere, oge)
    d.update(tus=combo, terminal=_terminal_mi(pencere))
    if d["terminal"] and combo in _YAPISTIR:
        d.update(_paste_unknown(r, pencere))
        return d
    if main == "enter":
        if d["terminal"]:
            raw = r.konsol_satiri(pencere)
            d.update(isleme=True, yazilan_satir=strip_prompt(raw), satir_tam=raw is not None, bulundu=True,
                     neden="terminal penceresinde Enter: yazılan satır çalışır")
            return d
        if mods & {"shift"} and oge is not None and oge.rol == "metin_alani" \
                and oge.alan_turu not in ("arama_kutusu", "adres_cubugu"):
            isl, neden = True, "metin alanında Shift+Enter (uygulamaya göre gönderim olabilir)"
        else:
            isl, neden = _enter(oge)
        d.update(isleme=isl, neden=neden)
        return d
    if main == "space" and not mods:
        if d["terminal"] or (oge is not None and oge.rol == "metin_alani"):
            d.update(isleme=False, neden="yazı alanında boşluk")
        else:
            isl, neden = _click(oge)
            d.update(isleme=isl, neden=neden if oge is not None else "odak öğesi okunamadı (fail-closed)")
        return d
    silme = main == "delete" and not (mods - {"shift"})
    gezgin_ctrl_d = main == "d" and mods == {"ctrl"} and _gezgin_mi(pencere)
    if silme or gezgin_ctrl_d:
        if oge is not None and oge.rol == "metin_alani":
            d.update(isleme=False, neden="metin alanında karakter silme / kesme")
        elif d["terminal"]:
            d.update(isleme=False, neden="terminal satırında karakter silme")
        elif _gezgin_mi(pencere):
            d.update(isleme=True, gezgin_silme="kalici" if "shift" in mods else "cop",
                     secili_ogeler=r.gezgin_secimi(pencere), bulundu=True,
                     neden="Gezgin'de " + ("Shift+Delete: çöpü atlar" if "shift" in mods else "silme: çöpe taşır"))
        elif gezgin_ctrl_d:
            d.update(isleme=False, neden="Ctrl+D")
        else:
            d.update(isleme=True, neden="öğe üzerinde silme tuşu (kurtarılabilirlik bilinmiyor)")
        return d
    d.update(isleme=False, neden=f"{combo}: gezinme/odak/kısayol (işleme değil)")
    return d


def _typed(text: str, oge: Oge | None, pencere: Pencere | None, r: Okuyucu, enter_after: bool = False) -> dict:
    d = _base(pencere, oge)
    satir_sonu = "\n" in text or "\r" in text or enter_after
    d["terminal"] = _terminal_mi(pencere if oge is None or oge.pencere is None else oge.pencere)
    if d["terminal"]:
        p = pencere if oge is None or oge.pencere is None else oge.pencere
        raw = r.konsol_satiri(p)
        d.update(yazilan_satir=strip_prompt(raw), satir_tam=raw is not None, bulundu=True,
                 isleme=satir_sonu,
                 neden="terminale satır sonlu yazı: satır çalışır" if satir_sonu else "terminale yazı (Enter yok)")
        return d
    if not satir_sonu:
        d.update(isleme=False, neden="satır sonu içermeyen yazı")
        return d
    isl, neden = _enter(oge)
    d.update(isleme=isl, neden=neden)
    return d


def facts(tool: str, args: dict | None, okuyucu: Okuyucu | None = None) -> GuiFacts | None:
    """GUI olayının yapısal olguları; GUI aracı değilse None. Okuma hatası fail-closed'dır (`isleme=True`)."""
    name = str(tool or "")
    if name not in GUI_ARACLARI:
        return None
    a = args if isinstance(args, dict) else {}
    r = okuyucu or reader()

    if name in _SERBEST_OLAY:
        d = _base(r.pencere_on(), None)
        d.update(isleme=False, bulundu=True, neden=f"{name}: kaydırma/odak/gezinme")
        return _finish(d, r)

    if name in _NOKTA_TIKLAMA:
        oge = r.oge_noktada(a.get("x"), a.get("y"))
        button = str(a.get("button") or "left").casefold()
        double = _bool(a.get("double")) or button in ("double", "triple")
        right = button in ("right", "middle")
        isl, neden = _click(oge, double=double, right=right)
        d = _base(None if oge else r.pencere_on(), oge)
        d.update(isleme=isl, neden=neden)
        if right and _terminal_mi(d["_p"]):      # konsol sağ/orta tıkla yapıştırır
            d.update(_paste_unknown(r, d["_p"]))
        return _finish(_line_state(name, a, d), r)

    if name in _AD_TIKLAMA:
        hedef = a.get("target_name") if name == "click_ui_element" else a.get("text")
        rol = a.get("role") if name == "tap" else None
        oges = r.oge_adla(str(hedef or ""), a.get("window") if name == "tap" else None, rol)
        oge = _worst(oges)
        right = _bool(a.get("right_click"))
        isl, neden = _click(oge, double=_bool(a.get("double_click")), right=right)
        d = _base(None if oge else r.pencere_on(), oge)
        d.update(isleme=isl, neden=neden)
        if right and _terminal_mi(d["_p"]):
            d.update(_paste_unknown(r, d["_p"]))
        return _finish(_line_state(name, a, d), r)

    if name in _SURUKLE:
        x, y = (a.get("x1"), a.get("y1")) if name == "smooth_drag" else (a.get("x"), a.get("y"))
        oge = r.oge_noktada(x, y)
        if oge is None:
            isl, neden = True, "sürüklenen öğe bulunamadı (fail-closed)"
        elif oge.rol in _OGE_ROLLERI:
            isl, neden = True, "öğe (dosya) sürükle-bırak: taşır"
        elif oge.rol in _SERBEST_ROLLER:
            isl, neden = False, "kaydırıcı/seçim/pencere taşıma sürüklemesi"
        else:
            isl, neden = True, f"{oge.rol or 'bilinmeyen'} sürüklemesi: anlamsız kap ya da komut öğesi (fail-closed)"
        d = _base(None if oge else r.pencere_on(), oge)
        d.update(isleme=isl, neden=neden)
        return _finish(d, r)

    if name == "press":
        combos = normalize_keys(a.get("keys") if a.get("keys") is not None else a.get("key"))
        if not combos:
            d = _base(r.pencere_on(), None)
            d.update(isleme=True, neden="tuş okunamadı (fail-closed)")
            return _finish(d, r)
        d = None
        oncesi = False          # bu dizide Enter'dan ÖNCE terminalde başka bir tuş var mı (satırı değiştirebilir)
        hedef_kaydi = False     # önceki bir tuş odağı/seçimi değiştirmiş olabilir mi (terminalden başlayan dizide de)
        for c in combos:
            dd = _press_one(c, r)           # her birleşim olaydan ÖNCE okunan odağa göre değerlendirilir
            mods, main = _split_combo(c)
            # Odak kaymışsa sonraki odağa bağlı tuş başka pencerede çalışır (terminalden "alt+tab shift+delete" →
            # Gezgin'de kalıcı silme): hedef bilinmiyor. Terminal Enter'ının satır kuralı aşağıda ayrıca uygulanır.
            if hedef_kaydi and _odak_bagimli(mods, main):
                dd.update(isleme=True, bulundu=False,
                          neden=f"{main} hedefi bilinmiyor: önceki tuş odağı/seçimi değiştirmiş olabilir")
                if main in ("delete", "d"):
                    dd["secili_ogeler"] = None       # seçim de değişmiş olabilir (ör. Ctrl+A)
            if dd.get("terminal"):
                if main == "enter":
                    if oncesi:
                        dd.update(satir_tam=False, _satir_bilinmiyor=True,
                                  neden="terminalde Enter'dan önce başka tuş: çalışacak satır bilinmiyor")
                else:
                    oncesi = True
            # Terminal satırı yazı alanıdır: düz karakter odağı değiştirmez. Terminal Enter'ı (komut çalışır) odağı
            # kaydırabilir ama sonraki Enter'ın satır kuralı korunur ("enter enter" bilinen kalır).
            rol = "metin_alani" if dd.get("terminal") else dd.get("oge_rolu")
            if not _odagi_tutar(mods, main, rol):
                hedef_kaydi = True
            d = dd if d is None else _merge(d, dd)
        d["tus"] = " ".join(combos)
        return _finish(_line_state(name, a, d), r)

    if name == "type":
        oge = r.odak()
        pencere = (oge.pencere if oge is not None and oge.pencere is not None else None) or r.pencere_on()
        return _finish(_line_state(name, a, _typed(str(a.get("text") or ""), oge, pencere, r)), r)

    if name == "type_into_ui_element":
        oge = _first_field(r.oge_adla(str(a.get("target_name") or ""), None, "metin_alani"))
        pencere = (oge.pencere if oge is not None else None) or r.pencere_on()
        d = _typed(str(a.get("text") or ""), oge, pencere, r, enter_after=_bool(a.get("press_enter")))
        return _finish(_line_state(name, a, d), r)

    # tarayıcı (Lucy'nin Playwright penceresi)
    sayfa = r.tarayici()
    if name == "browser_click":
        if a.get("element_id") is not None:       # araç numarayla tıklar; metin yok sayılır
            oge = _dom_by_id(sayfa, a.get("element_id"))
            isl, neden = _click(oge)
            bulundu = oge is not None
        else:
            hits, kesin = _dom_by_text(sayfa, str(a.get("text") or ""))
            oge = _worst(hits)
            if kesin:
                isl, neden = _click(oge)
                bulundu = True
            elif oge is not None and _click(oge)[0]:
                isl, neden = True, "metinle aday öğelerden biri işleme"
                bulundu = False
            else:
                isl, neden = True, "metinle hedef çözülemedi (araç metni içeren herhangi bir öğeye tıklar; fail-closed)"
                bulundu = False
        d = _base(None, oge)
        d.update(isleme=isl, bulundu=bulundu,
                 neden=neden if sayfa is not None else "tarayıcı durumu okunamadı (fail-closed)")
    else:   # browser_type
        oge = _dom_by_id(sayfa, a.get("element_id")) if a.get("element_id") is not None else None
        d = _base(None, oge)
        if _bool(a.get("press_enter")):
            isl, neden = _enter(oge)
        else:
            isl, neden = False, "Enter'sız yazı"
        d.update(isleme=isl, neden=neden)
    d.update(adres=(str(sayfa.get("url") or "") or None) if isinstance(sayfa, dict) else None,
             odeme_cercevesi=_payment_frame(sayfa), cerceve_kokenleri=_frame_origins(sayfa))
    return _finish(d, r)


def _typed_part(name: str, a: dict) -> str | None:
    """Yazının son satır sonuna kadarki kısmı (çalışacak kısım) ya da None (satır sonu yok)."""
    text = str(a.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
    if name == "type_into_ui_element" and _bool(a.get("press_enter")):
        text += "\n"
    if "\n" not in text:
        return None
    return text[: text.rfind("\n")]


def _line_state(name: str, a: dict, d: dict) -> dict:
    """Terminal satırı durumunu (`satir_durumu`, `calisacak_satir`, `aday_satir`) TEK yerde hesapla."""
    d.update(satir_durumu=None, calisacak_satir=None, aday_satir=None)
    if not d.get("terminal") or not d.get("isleme"):
        return d
    typed = _typed_part(name, a) if name in ("type", "type_into_ui_element") else None
    if name in ("type", "type_into_ui_element") and typed is None:
        return d
    if name not in ("type", "type_into_ui_element", "press") and not d.get("_satir_bilinmiyor"):
        return d                             # terminal penceresinde sol tık vb.: satır çalışmaz
    bilinmiyor = d.get("_satir_bilinmiyor") or not d.get("satir_tam", True) or d.get("yazilan_satir") is None
    if bilinmiyor:
        d.update(satir_durumu="bilinmiyor", aday_satir=typed)
        return d
    d.update(satir_durumu="bilinen", calisacak_satir=(d.get("yazilan_satir") or "") + (typed or ""))
    return d


def _first_field(oges: list) -> Oge | None:
    for o in oges:
        if o.rol == "metin_alani":
            return o
    return oges[0] if oges else None


def _finish(d: dict, r: Okuyucu) -> GuiFacts:
    p = d.pop("_p", None)
    if d.get("isleme") and d.get("iletisim_metni") is None and p is not None:
        try:
            d["iletisim_metni"] = r.iletisim_metni(p)   # yalnız işleme olayında (onay iletişim kutusunun metni)
        except _UIA_ERRORS:
            _swallowed()
    fields = GuiFacts.__dataclass_fields__
    return GuiFacts(**{k: v for k, v in d.items() if k in fields})


def executed_line(tool: str, args: dict | None, f: GuiFacts | None) -> str | None:
    """Terminalde bu olayla çalışacak satır — YALNIZ `f.satir_durumu == "bilinen"` iken (mevcut satır + yazının son
    satır sonuna kadarki kısmı; çok satırlı yazı her satırı çalıştırır).

    DİKKAT: None İKİ anlamlıdır — "satır çalışmaz" (`satir_durumu is None`) ya da "satır çalışır ama içeriği
    BİLİNMİYOR" (`satir_durumu == "bilinmiyor"`: yapıştırma, Enter'dan önce başka tuş, okunamayan konsol). Çağıran
    kararı `f.satir_durumu`'na göre verir; "bilinmiyor" → opak (fail-closed). `tool`/`args` geriye uyumluluk içindir:
    satır `facts` sırasında hesaplanmıştır."""
    if f is None or f.satir_durumu != "bilinen":
        return None
    return f.calisacak_satir
