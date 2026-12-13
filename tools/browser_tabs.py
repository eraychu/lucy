"""Lucy'nin açtığı tarayıcı sekmeleri — takip, aynı sekmede açma, onaysız ve doğrulanmış kapatma (ADR-043 plan §6B).

Kök neden (canlı test 2026-11-19): her video yeni sekmede açılıyordu (sekmeler birikiyordu); "ilk açılanı kapat"
için araç yoktu → Lucy ham PowerShell ile koordinata tıkladı, her tık için onay istedi.

Güvenlik (R1, onaysız ama dikkatli): klavye kısayolu (Ctrl+L / Ctrl+W) YALNIZ Lucy'nin sekmesi bir tarayıcı penceresinin
AKTİF sekmesiyse (pencere başlığı beklenen başlığı içeriyorsa) ve o pencere öne getirilebildiyse gönderilir. Aksi halde
kısayol gönderilmez, dürüstçe söylenir — başka bir uygulamanın ya da Eray'ın başka bir sekmesi asla kapanmaz/üstüne
yazılmaz. Her işin sonucu doğrulanır (başlık değişti mi). Seçim (hangi sekme, yeni mi aynı mı) Lucy'nindir; araç uygular.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

from core.jarvis_log import swallowed as _swallowed
from core.task_engine.resources import own_input

BROWSER_PROCS = {"opera.exe", "opera_gx.exe", "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "vivaldi.exe"}
VERIFY_OPEN_SEC = 10.0
VERIFY_CLOSE_SEC = 3.0
_POLL = 0.25


@dataclass
class Tab:
    url: str
    title: str
    opened_at: float
    closed: bool = False


def _anticheat() -> str:
    """HARD LIMIT (PLAY_LOOP_DESIGN AM-1): "" or the fact line saying a kernel-anti-cheat-protected game is running; then
    nothing here sends a key or takes the foreground. Reads fresh (the entry of a call). No override."""
    from tools import hands

    return hands._anticheat_refusal()


def _refused():
    from tools import hands

    return hands.InputRefused


def _gate() -> None:
    """The lowest layer of the senders below (`RealOS.focus / hotkey / write / press`, `_send_unicode`): raises
    `hands.InputRefused` (its text is the fact line) so no key leaves, whoever calls."""
    block = _anticheat()
    if block:
        from tools import hands

        raise hands.InputRefused(block)


class RealOS:
    """Gerçek masaüstü: pencere listesi, öne getirme, tuşlar, tarayıcıda açma. `focus / hotkey / write / press` inject
    input or take the foreground: they raise `hands.InputRefused` while a protected game runs (`ac` / `kapat` turn it into
    their result text). `windows / foreground / open_url` do not inject (open_url goes through the OS's own launcher)."""

    def windows(self) -> list[tuple[int, str, str]]:
        from tools.close_app import _proc_name
        from tools.window_state import list_windows

        out = []
        for hwnd, title in list_windows().items():
            try:
                out.append((int(hwnd), str(title), str(_proc_name(int(hwnd))[1] or "").casefold()))
            except Exception:  # noqa: BLE001 — pencere o an kapanmış olabilir
                _swallowed()
        return out

    def foreground(self) -> int:
        import ctypes

        return int(ctypes.windll.user32.GetForegroundWindow() or 0)

    def focus(self, hwnd: int) -> bool:
        import ctypes

        _gate()
        u = ctypes.windll.user32
        try:
            if u.IsIconic(hwnd):
                u.ShowWindow(hwnd, 9)          # SW_RESTORE
            # Windows'un öne getirme kısıtını aşmak için bir girdi olayı (son girdi bu süreçten olsun). Alt DEĞİL: Opera'da
            # tek Alt ana menüyü açar, ardından gelen Ctrl+W/Ctrl+L menüye gidip boşa düşüyordu (E2E 2026-11-21: ilk
            # kapatma "doğrulanamadı", ikinci deneme). F24 hiçbir uygulamada işlev taşımaz.
            with own_input():                  # Lucy's injected input: not counted as Eray's activity
                u.keybd_event(0x87, 0, 0, 0)   # VK_F24
                u.keybd_event(0x87, 0, 2, 0)
            u.SetForegroundWindow(hwnd)
        except Exception:  # noqa: BLE001 — öne getirilemezse aşağıdaki kontrol yakalar
            _swallowed()
        time.sleep(0.15)
        return self.foreground() == int(hwnd)

    def hotkey(self, *keys: str) -> None:
        import pyautogui

        _gate()
        with own_input():
            pyautogui.hotkey(*keys)

    def write(self, text: str) -> bool:
        """Metni klavye düzeninden bağımsız yaz (hata avı C5 + tur 2 N4): `pyautogui.write` ASCII dışını (ç, ş, ğ…)
        düşürüyor, Türkçe-Q düzende AltGr gerektiren '@' '#' '$' '[' ']' '~' hiç yazılmıyordu. Pano KULLANILMAZ: geri
        koyma yalnız metni tutabiliyordu (ekran görüntüsü / kopyalanmış dosyalar siliniyordu) ve tarayıcı meşgulken
        Ctrl+V geri konmuş panoyu (Eray'ın kopyaladığı şey, parola olabilir) adres çubuğuna yapıştırıp Enter'a
        gidiyordu. `SendInput` + `KEYEVENTF_UNICODE` karakterin kendisini gönderir (tek çağrı: araya kullanıcı girdisi
        girmez). Dönüş: hepsi gitti mi. Tur 3 #6: gitmediyse (UIPI / BlockInput) yedek yazım YOK — eski yüzde-kodlu
        yedek '#'yi %23 yapıp başka bir sayfa istiyordu ve pyautogui de aynı engele takılır; çağıran dürüst davranır."""
        _gate()
        sent, total = _send_unicode(text)
        return bool(total) and sent == total

    def press(self, key: str) -> None:
        import pyautogui

        _gate()
        with own_input():
            pyautogui.press(key)

    def open_url(self, url: str) -> str:
        from tools.local import open_url

        return open_url(url)

    def sleep(self, sec: float) -> None:
        time.sleep(sec)

    def now(self) -> float:
        return time.monotonic()


_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004


def _send_unicode(text: str) -> tuple[int, int]:
    """Her UTF-16 birimi için KEYEVENTF_UNICODE bas + bırak; (gönderilen, toplam) olay sayısı döner."""
    import ctypes
    from ctypes import wintypes

    ulong_ptr = ctypes.c_size_t

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ulong_ptr)]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ulong_ptr)]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    raw = str(text or "").encode("utf-16-le")
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    if not units:
        return 0, 0
    if _anticheat():   # the lowest layer of the sender: nothing is sent while a protected game runs
        return 0, 2 * len(units)
    arr = (_INPUT * (2 * len(units)))()
    for i, unit in enumerate(units):
        for j, flags in enumerate((_KEYEVENTF_UNICODE, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP)):
            ev = arr[2 * i + j]
            ev.type = 1   # INPUT_KEYBOARD
            ev.u.ki.wVk, ev.u.ki.wScan, ev.u.ki.dwFlags = 0, unit, flags
    try:
        with own_input():   # one SendInput call: Eray input cannot interleave, so no chunking is needed
            sent = int(ctypes.windll.user32.SendInput(len(arr), arr, ctypes.sizeof(_INPUT)) or 0)
    except Exception:  # noqa: BLE001 — SendInput yoksa yazılamadı sayılır (çağıran yeni sekmede açar)
        _swallowed()
        sent = 0
    return sent, len(arr)


_LOCK = threading.Lock()
_S: dict[str, Any] = {"os": RealOS(), "tabs": []}


def reset_for_tests(os_impl=None) -> None:
    with _LOCK:
        _S["os"] = os_impl or RealOS()
        _S["tabs"] = []


def _fold(s: str) -> str:
    return " ".join(str(s or "").casefold().split())


def _key(title: str) -> str:
    """Pencere başlığında aranacak parça: beklenen başlığın ilk 40 karakteri (YouTube sonek/kırpma payı)."""
    t = _fold(title)
    for suffix in (" - youtube",):
        if t.endswith(suffix):
            t = t[: -len(suffix)]
    return t[:40]


def _browser_windows(os_) -> list[tuple[int, str]]:
    return [(h, t) for h, t, p in os_.windows() if p in BROWSER_PROCS]


def _window_showing(os_, title: str) -> int:
    """Lucy'nin sekmesini AKTİF sekme olarak gösteren tarayıcı penceresi (yoksa 0)."""
    k = _key(title)
    if not k:
        return 0
    for h, t in _browser_windows(os_):
        if k in _fold(t):
            return h
    return 0


def _wait(os_, cond, timeout: float) -> bool:
    end = os_.now() + timeout
    while True:
        if cond():
            return True
        if os_.now() >= end:
            return False
        os_.sleep(_POLL)


def _last_open() -> Tab | None:
    return next((t for t in reversed(_S["tabs"]) if not t.closed), None)


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "sekme", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def pencere_basligi(baslik: str = "") -> str:
    """Okunacak tarayıcı penceresinin gerçek başlığı: `baslik` sekmesini aktif gösteren pencere; başlık yoksa ön plandaki
    tarayıcı penceresi; bulunamazsa verilen başlık (biçim işi — CT1 B3 sayfa durumu için)."""
    os_ = _S["os"]
    wins = _browser_windows(os_)
    k = _key(baslik)
    if k:
        return next((t for _h, t in wins if k in _fold(t)), str(baslik or ""))
    fg = os_.foreground()
    return next((t for h, t in wins if h == fg), "")


def tarayici_basliklari() -> list[str]:
    """Şu an görünen tarayıcı pencerelerinin başlıkları (CT1 B3: açmadan önceki durum)."""
    return [t for _h, t in _browser_windows(_S["os"])]


def son_sekme() -> tuple[str, str]:
    """Lucy'nin son açtığı (kapanmamış) sekmenin (adres, başlık) çifti; yoksa ("", "")."""
    with _LOCK:
        tab = _last_open()
        return (tab.url, tab.title) if tab is not None else ("", "")


def ac(url: str, nerede: str = "yeni", baslik: str = "") -> str:
    """URL'yi aç ve sonuca sayfanın GERÇEK durumunu ekle (CT1 B3: komut başarı kanıtı değildir — oynuyor mu, engel var
    mı, engel Lucy'nin mi Eray'ın mı). Kontrol `_LOCK` DIŞINDA: görme birkaç saniye sürebilir, sekme kapatmayı kilitlemez.
    `_open_new` sonucu da bu yoldan geçer (yeni sekme ve aynı-sekme yedeği)."""
    from tools import page_check

    onceki = page_check.browser_titles()   # açmadan ÖNCE: sonra eski sayfaya bakılmasın (başlık yarışı)
    from tools import hands

    try:
        res, tab = _ac(url, nerede, baslik)
    except hands.InputRefused as refused:   # a protected game started under the call: nothing was sent
        return str(refused)
    if tab is None:   # açılmadı: bakılacak sayfa yok
        return res
    # Bu çağrının açtığı sekme (paralel turda "son sekme" başkası olabilir). Açılış mesajı (başlık sayfanındır) veri,
    # SAYFA DURUMU yönergesi aracın kendi metni (Adım 4 Görev 8 düzeltme 1; düz str gibi davranır).
    from core.redline.icerik import birlestir

    return birlestir(res, "\n", page_check.line_for(tab.title, tab.url, onceki))


def _ac(url: str, nerede: str = "yeni", baslik: str = "") -> tuple[str, Tab | None]:
    """(sonuç, açılan sekme ya da None) — URL'yi aç. nerede="ayni": Lucy'nin son sekmesi aktifse onun yerine (Ctrl+L), değilse yeni sekme + dürüst not."""
    url = str(url or "").strip()
    if not url:
        return "HATA: URL yok.", None
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    os_ = _S["os"]
    baslik = str(baslik or "").strip()
    if not baslik:   # YouTube adayı ise başlık son aramadan bilinir (doğrulama için)
        from tools.youtube_find import title_for
        baslik = title_for(url)
    with _LOCK:
        prev = _last_open()
        note = ""
        if str(nerede).startswith("ayn") and prev is not None and prev.title:
            hwnd = _window_showing(os_, prev.title)
            if hwnd:
                block = _anticheat()
                if block:   # HARD LIMIT: the same-tab route needs keys (Ctrl+L, the address, Enter); her move is not swapped
                    return block, None
            if hwnd and os_.focus(hwnd) and os_.foreground() == hwnd:
                os_.hotkey("ctrl", "l")
                os_.sleep(0.15)
                if os_.foreground() != hwnd:   # odak kaydıysa yazma (başka uygulamaya metin gitmesin)
                    return "AÇILAMADI: tarayıcı penceresi öndeyken odak kaydı; hiçbir şey yazılmadı.", None
                if os_.write(url) is False:
                    # Tur 3 #6: klavye girdisi engellendi (UIPI / BlockInput). Yarım adres Esc ile geri alınır (Enter'a
                    # basılmaz), sayfa klavyesiz yoldan yeni sekmede açılır ve bu dürüstçe söylenir.
                    os_.press("esc")
                    note = (" Not: adresi aynı sekmeye yazamadım (Windows klavye girdisini engelledi); yeni sekmede "
                            f"açtım, önceki '{prev.title}' sekmesi açık duruyor.")
                    return _open_new(os_, url, baslik, note)
                os_.press("enter")
                prev.closed = True
                tab = Tab(url=url, title=baslik, opened_at=os_.now())
                _S["tabs"].append(tab)
                ok = _wait(os_, lambda: bool(baslik) and _window_showing(os_, baslik) == hwnd
                           or (not baslik and _key(prev.title) not in _fold(dict(_browser_windows(os_)).get(hwnd, ""))),
                           VERIFY_OPEN_SEC)
                # Hata avı C5: başlık bilinmiyorsa "önceki başlık kayboldu" doğru sayfanın kanıtı değildir (yanlış
                # yazılmış adres / 404 de onu sağlar) → DOĞRULANDI denmez, yeni başlık aynen söylenir.
                if baslik:
                    durum = "DOĞRULANDI" if ok else "DOĞRULANAMADI: başlık henüz değişmedi"
                elif ok:
                    now_title = dict(_browser_windows(os_)).get(hwnd, "")
                    durum = (f"önceki sayfa kapandı, yeni başlık '{now_title}'; beklenen başlık bilinmediği için doğru "
                             "sayfa olduğu DOĞRULANAMADI — ekrana bakıp emin ol")
                else:
                    durum = "DOĞRULANAMADI: başlık henüz değişmedi"
                _log(f"aynı sekmede açıldı ({durum[:40]}): {url}")
                return f"AYNI SEKMEDE AÇILDI ({durum}): {baslik or url} — önceki '{prev.title}' sekmesinin yerine.", tab
            note = (f" Not: önceki sekme ('{prev.title}') şu an aktif değil; Eray'ın başka bir sekmesinin üstüne yazmamak "
                    "için yeni sekmede açtım.")
        return _open_new(os_, url, baslik, note)


def _open_new(os_, url: str, baslik: str, note: str) -> tuple[str, Tab]:
    """Yeni sekmede aç ve başlıkla doğrula (`_LOCK` altında çağrılır); (sonuç, açılan sekme)."""
    res = os_.open_url(url)
    tab = Tab(url=url, title=baslik, opened_at=os_.now())
    _S["tabs"].append(tab)
    ok = _wait(os_, lambda: bool(_window_showing(os_, baslik)), VERIFY_OPEN_SEC) if baslik else False
    _log(f"yeni sekme ({'doğrulandı' if ok else 'başlık doğrulanamadı'}): {url}")
    durum = "DOĞRULANDI" if ok else ("başlık doğrulanamadı" if baslik else "başlık bilinmiyor, doğrulanamadı")
    return f"YENİ SEKMEDE AÇILDI ({durum}): {baslik or url}.{note} [{res}]", tab


def kapat() -> str:
    """Lucy'nin son açtığı sekmeyi kapat — yalnız aktif sekme oysa ve pencere öne gelebildiyse."""
    os_ = _S["os"]
    with _LOCK:
        tab = _last_open()
        if tab is None:
            return "KAPATILACAK SEKME YOK: Lucy'nin açtığı açık bir sekme kayıtlı değil."
        if not tab.title:
            return ("KAPATILAMADI: bu sekmenin başlığını bilmiyorum; yanlış sekmeyi kapatmamak için dokunmadım. "
                    "Eray'a hangi sekme olduğunu sor ya da ekrana bak.")
        hwnd = _window_showing(os_, tab.title)
        if not hwnd:
            return (f"KAPATILAMADI: '{tab.title}' şu an hiçbir tarayıcı penceresinin aktif sekmesi değil; yanlış sekmeyi "
                    "kapatmamak için dokunmadım.")
        block = _anticheat()
        if block:   # HARD LIMIT: Ctrl+W is a key sent to a window
            return block
        try:
            fronted = os_.focus(hwnd) and os_.foreground() == hwnd
        except _refused() as refused:
            return str(refused)
        if not fronted:
            return "KAPATILAMADI: tarayıcı penceresi öne getirilemedi; başka bir pencereye tuş göndermemek için durdum."
        try:
            os_.hotkey("ctrl", "w")
        except _refused() as refused:   # a protected game started between the check and the key
            return str(refused)
        ok = _wait(os_, lambda: _window_showing(os_, tab.title) != hwnd, VERIFY_CLOSE_SEC)
        if ok:
            tab.closed = True
    _log(f"sekme kapatma ({'doğrulandı' if ok else 'doğrulanamadı'}): {tab.title}")
    return (f"KAPATILDI (DOĞRULANDI): '{tab.title}'." if ok else
            f"DOĞRULANAMADI: '{tab.title}' kapatma kısayolu gönderildi ama sekme hâlâ görünüyor; 'kapattım' deme.")


def durum() -> str:
    with _LOCK:
        tabs = [t for t in _S["tabs"] if not t.closed]
    if not tabs:
        return "Lucy'nin açtığı açık sekme yok."
    return "Lucy'nin açtığı sekmeler (eskiden yeniye): " + " | ".join(f"'{t.title or t.url}'" for t in tabs)
