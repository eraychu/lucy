"""Uygulama/pencere kapatma aracı — R1 "geri alınabilir yerel işlem" (ADR-030; ARCHITECTURE §5.2).

Önceden pencere kapatmak için ayrı araç yoktu; model `run_powershell Stop-Process -Force` yazıyor, bu da
R2 (süreç öldürme) onayına düşüyordu → Eray "Operayı kapatır mısın?" deyince Lucy onay istedi
(canlı test 2026-11-18). Bu araç:

- pencereyi başlığından ya da süreç adından bulur,
- önce NAZİKÇE kapatır (`WM_CLOSE`; uygulama kaydetme sorusu sorabilir — o soruya bu araç CEVAP VERMEZ),
- kapanışı bir onay penceresi engelliyorsa (CT1 B7: Opera "sekmeler kapatılsın mı?") onu KENDİSİ tanır: WM_CLOSE'tan
  SONRA hedefle aynı süreçte yeni beliren, görünür ve etkin bir pencere VE (sahibi asıl pencere ya da asıl pencere yeni
  devre dışı kalmış — Win32 modal göstergesi). Varsayılan düğme YALNIZ tarayıcılarda (sekmeler oturum geri yüklemesiyle
  geri gelir; Eray kararı) ve YALNIZ o pencereye iletiyle verilir (tek deneme; öne getirme yok, başka uygulamaya tuş
  gitmez). Tarayıcı dışındaki onay (kaydetme sorusu) ve WM_CLOSE'tan ÖNCE zaten açık olan modal (yazdırma, dosya
  yükleme, "Farklı kaydet") hiç ellenmez → dürüst DOĞRULANAMADI, Eray'a sorulur,
- kapanmadıysa ve `force` istendiyse yalnız zorlamasız `taskkill /IM` dener,
- SONUCU DOĞRULAR (ilke 11: komut başarı kanıtı değildir): pencere gerçekten gitti mi?
- Lucy'nin kendi pencereleri ve sistem süreçleri asla kapatılmaz.

Dönüş metni modelin dürüst konuşması içindir: "KAPANDI (doğrulandı)" / "DOĞRULANAMADI" / "BULUNAMADI".
Win32 erişimi `os_impl` katmanından geçer (testte sahte katman; gerçek masaüstüne dokunulmaz).
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

from tools.window_state import OWN_TITLE_RE  # Lucy'nin kendi pencereleri: tek kaynak (Dilim 0)

PROTECTED_PROCS = {
    "explorer.exe", "svchost.exe", "csrss.exe", "winlogon.exe", "dwm.exe", "lsass.exe", "services.exe",
    "smss.exe", "wininit.exe", "system", "taskmgr.exe", "searchhost.exe", "startmenuexperiencehost.exe",
    "shellexperiencehost.exe", "textinputhost.exe", "sihost.exe", "ctfmon.exe",
}
VERIFY_SEC = 3.0
_POLL_SEC = 0.15
_WM_CLOSE = 0x0010
_WM_COMMAND = 0x0111
_WM_KEYDOWN = 0x0100
_WM_KEYUP = 0x0101
_VK_RETURN = 0x0D
_DM_GETDEFID = 0x0400          # WM_USER: iletişim kutusunun varsayılan düğmesi
_DC_HASDEFID = 0x534B
_IDOK = 1
_GW_OWNER = 4
_GW_ENABLEDPOPUP = 6

# Tarayıcılar kapanırken sekmeleri oturum geri yüklemesiyle saklar: sekme onayı geri alınabilir (B7, Eray kararı).
_BROWSER_STEMS = {"opera", "chrome", "msedge", "firefox", "brave", "vivaldi"}

# Konuşma dilindeki adlar → süreç adı ipucu (başlıkta geçmeyebilir).
ALIASES = {
    "opera": ("opera",), "opera gx": ("opera",), "chrome": ("chrome",), "google chrome": ("chrome",),
    "edge": ("msedge",), "firefox": ("firefox",), "spotify": ("spotify",), "discord": ("discord",),
    "not defteri": ("notepad",), "notepad": ("notepad",), "hesap makinesi": ("calculatorapp", "calc"),
    "vs code": ("code",), "vscode": ("code",), "visual studio code": ("code",), "steam": ("steam",),
    "word": ("winword",), "excel": ("excel",), "powerpoint": ("powerpnt",), "telegram": ("telegram",),
    "whatsapp": ("whatsapp",), "vlc": ("vlc",), "dosya gezgini": ("explorer",),
}


def _fold(s: str) -> str:
    return str(s or "").replace("İ", "i").replace("I", "ı").casefold().strip()


def _proc_name(hwnd: int) -> tuple[int, str]:
    if sys.platform != "win32":
        return 0, ""
    import ctypes
    from ctypes import wintypes

    pid = wintypes.DWORD(0)
    ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    try:
        import psutil

        return int(pid.value), psutil.Process(int(pid.value)).name().lower()
    except Exception:  # noqa: BLE001 — süreç o an kapanmış / erişim yok: adsız say
        return int(pid.value), ""


def _own_hwnds() -> set:
    try:
        from body import pet_windows

        return set(pet_windows.get_own_hwnds())
    except ImportError:
        return set()


def _alive(hwnd: int) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.user32.IsWindow(hwnd)) and bool(ctypes.windll.user32.IsWindowVisible(hwnd))


class _Win32:
    """Gerçek Win32 katmanı. Modül düzeyindeki `_proc_name`/`_alive`/`list_windows` çağrı anında okunur (yamalanabilir)."""

    @staticmethod
    def _u32():
        import ctypes

        return ctypes.windll.user32

    def windows(self) -> dict:
        from tools.window_state import list_windows

        return list_windows()

    def pid_of(self, hwnd: int) -> int:
        return _proc_name(hwnd)[0]

    def proc_name(self, hwnd: int) -> str:
        return _proc_name(hwnd)[1]

    def title_of(self, hwnd: int) -> str:
        try:
            from tools.window_state import _title

            return _title(hwnd)
        except (ImportError, OSError, AttributeError):
            return ""

    def is_enabled(self, hwnd: int) -> bool:
        # Var olmayan pencerenin "devre dışı" okunması modal kanıtı sayılmasın.
        u = self._u32()
        return not u.IsWindow(hwnd) or bool(u.IsWindowEnabled(hwnd))

    def owner_of(self, hwnd: int) -> int:
        return int(self._u32().GetWindow(hwnd, _GW_OWNER) or 0)

    def alive(self, hwnd: int) -> bool:
        return _alive(hwnd)

    def post_close(self, hwnd: int) -> None:
        self._u32().PostMessageW(hwnd, _WM_CLOSE, 0, 0)

    def popup_of(self, hwnd: int) -> int:
        """Devre dışı sahibin etkin açılır penceresi (modal iletişim kutusu); yoksa 0."""
        h = int(self._u32().GetWindow(hwnd, _GW_ENABLEDPOPUP) or 0)
        return 0 if h == int(hwnd) else h

    def press_default(self, hwnd: int) -> None:
        """YALNIZ bu pencereye varsayılan düğme: #32770 → WM_COMMAND (DM_GETDEFID ya da IDOK); diğerleri → RETURN.
        Tuş girdi kuyruğuna (SendInput) DEĞİL, doğrudan bu pencereye iletiyle gider: başka uygulamaya tuş kaçamaz.
        Öne getirme YOK (denetçi kararı): odak çalınırsa Eray'ın yazdığı tuşlar onay penceresine kaçabilirdi."""
        import ctypes
        from ctypes import wintypes

        u = self._u32()
        h = wintypes.HWND(hwnd)
        buf = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, buf, 64)
        if buf.value == "#32770":
            res = ctypes.c_size_t(0)
            # Asılı süreç Lucy'yi kilitlemesin: zaman aşımlı sorgu (mühendislik sınırı).
            u.SendMessageTimeoutW(h, _DM_GETDEFID, wintypes.WPARAM(0), wintypes.LPARAM(0), 0x0002, 500,
                                  ctypes.byref(res))
            val = int(res.value)
            cid = (val & 0xFFFF) if ((val >> 16) & 0xFFFF) == _DC_HASDEFID else _IDOK
            u.PostMessageW(h, _WM_COMMAND, wintypes.WPARAM(cid), wintypes.LPARAM(0))
            return
        scan = 0x1C << 16
        u.PostMessageW(h, _WM_KEYDOWN, wintypes.WPARAM(_VK_RETURN), wintypes.LPARAM(1 | scan))
        u.PostMessageW(h, _WM_KEYUP, wintypes.WPARAM(_VK_RETURN), wintypes.LPARAM(1 | scan | 0xC0000000))


def find_windows(target: str, os_impl=None) -> list[tuple[int, str, str]]:
    """(hwnd, başlık, süreç) — hedefe uyan, kapatılabilir pencereler."""
    impl = os_impl or _Win32()
    want = _fold(target)
    if not want:
        return []
    hints = ALIASES.get(want, ())
    own = _own_hwnds()
    me = os.getpid()
    by_proc, by_title = [], []
    for hwnd, title in impl.windows().items():
        if hwnd in own or OWN_TITLE_RE.search(title or ""):
            continue
        pid, proc = _proc_name(hwnd) if os_impl is None else (impl.pid_of(hwnd), impl.proc_name(hwnd))
        if pid == me or proc in PROTECTED_PROCS:
            continue
        stem = proc[:-4] if proc.endswith(".exe") else proc
        if stem and (stem == want or stem in hints or stem.replace("64", "") == want):
            by_proc.append((hwnd, title, proc))
        elif want in _fold(title):
            by_title.append((hwnd, title, proc))
    # Süreç adı eşleşmesi önceliklidir ("opera" → Opera'nın pencereleri; başlığında "opera" geçen
    # bir Not Defteri dosyası değil).
    return by_proc or by_title


def _stem(proc: str) -> str:
    p = str(proc or "").lower()
    return p[:-4] if p.endswith(".exe") else p


def _snapshot(impl, mains: list) -> dict:
    """WM_CLOSE'tan ÖNCEKİ durum: hangi pencereler vardı, asıl pencereler etkin miydi, hangi açılır pencereler vardı."""
    popup_of = getattr(impl, "popup_of", None)
    enabled = {h: impl.is_enabled(h) for h, _t, _p in mains}
    popups = set()
    if popup_of:
        for h, _t, _p in mains:
            if not enabled[h]:
                p = popup_of(h)
                if p:
                    popups.add(p)
    return {"wins": set(impl.windows()), "enabled": enabled, "popups": popups}


def _modal_dialogs(impl, left, snap: dict) -> list[tuple[int, str, str]]:
    """Kapanışı engelleyen onay pencereleri → (hwnd, başlık, asıl pencerenin süreç adı).

    Aday YALNIZ WM_CLOSE'tan SONRA yeni belirendir (önceden açık modal asla aday değil) ve hedefle AYNI süreçte, görünür,
    etkin; ayrıca sahiplik kanıtı ister: sahibi asıl pencere ya da asıl pencere WM_CLOSE'tan sonra devre dışı kalmış.
    Lucy'nin kendi pencereleri asla aday değildir."""
    me = os.getpid()
    by_pid = {}
    for h, _t, p in left:
        pid = impl.pid_of(h)
        if pid and pid != me:
            by_pid.setdefault(pid, p)
    if not by_pid:
        return []
    own = _own_hwnds()
    mains = {h for h, _t, _p in left}
    newly_disabled = {h for h in mains if snap["enabled"].get(h, True) and not impl.is_enabled(h)}
    owner_of = getattr(impl, "owner_of", None)
    popup_of = getattr(impl, "popup_of", None)
    now = impl.windows()
    cands = [h for h in now if h not in snap["wins"]]
    if popup_of:
        for h in newly_disabled:
            p = popup_of(h)
            if p and p not in cands:
                cands.append(p)
    out = []
    for h in cands:
        if h in mains or h in own or h in snap["wins"] or h in snap["popups"]:
            continue
        pid = impl.pid_of(h)
        if pid not in by_pid or not (impl.alive(h) and impl.is_enabled(h)):
            continue
        owned = bool(owner_of) and owner_of(h) in mains
        if not (owned or newly_disabled):
            continue
        title = now.get(h) or impl.title_of(h) or ""
        if OWN_TITLE_RE.search(title):
            continue
        out.append((h, title, by_pid[pid]))
    return out


def _wait_gone(impl, items: list, snap: dict | None = None) -> tuple[list, list]:
    """Doğrulama: `items` kapanana dek (en fazla VERIFY_SEC) bekle. `snap` verilirse onay penceresi görünür görünmez
    beklemeyi keser. Döner: (hâlâ açıklar, onay pencereleri)."""
    deadline = time.monotonic() + VERIFY_SEC
    left = list(items)
    dialogs: list = []
    while left and time.monotonic() < deadline:
        time.sleep(_POLL_SEC)
        left = [w for w in left if impl.alive(w[0])]
        if left and snap is not None:
            dialogs = _modal_dialogs(impl, left, snap)
            if dialogs:
                break
    return left, dialogs


def _quote(titles) -> str:
    return ", ".join(f"«{(t or 'adsız')[:60]}»" for t in titles)


def _game_ac():
    """`perception.anticheat` or None (an unreadable sensor never blocks)."""
    try:
        from perception import anticheat

        return anticheat
    except Exception:  # noqa: BLE001
        return None


def close_app(target: str, force: bool = False, *, os_impl=None) -> str:
    """Kullanıcının istediği uygulamayı/pencereyi kapat ve doğrula.

    HARD LIMIT (PLAY_LOOP_DESIGN AM-1): a window of the running kernel-anti-cheat-protected game is never closed or sent a
    message (nor killed by `force`); the rest of the target still closes. While a protected game runs the default button is
    not pressed on a confirm dialog (that is a synthetic key message): the dialog is left for Eray."""
    skipped: list = []
    res = _close_app(target, force, os_impl, skipped)
    if skipped:
        names = ", ".join(sorted({(t or "adsız")[:40] for _h, t, _p in skipped}))
        res += (f" Korumalı oyunun penceresine ({names}) dokunmadım: oyunu kapatmam, ona ileti göndermem; Eray kendisi "
                "kapatır.")
    return res


def _close_app(target: str, force: bool, os_impl, skipped: list) -> str:
    impl = os_impl
    wins = find_windows(target, impl)
    if not wins:
        return f"BULUNAMADI: '{target}' adında açık bir pencere görmedim (Lucy'nin kendi penceresi ve sistem süreçleri hariç)."
    ac = _game_ac()
    game_running = bool(ac and ac.protected_game(fresh=True))
    if game_running:
        skipped.extend(w for w in wins if ac.is_game_process(w[2]))
        wins = [w for w in wins if w not in skipped]
        if not wins:
            names = ", ".join(sorted({(t or "adsız")[:40] for _h, t, _p in skipped}))
            kept = list(skipped)
            skipped.clear()   # the whole answer is the refusal; nothing to append
            return (f"YAPILMADI: «{names}» korumalı oyunun penceresi ({kept[0][2]}); onu kapatmam, ona ileti göndermem, "
                    "süreci sonlandırmam. Oyunu Eray kendisi kapatır.")
    if impl is None:
        if sys.platform != "win32":
            return "DOĞRULANAMADI: yalnız Windows'ta çalışır."
        impl = _Win32()

    snap = _snapshot(impl, wins)
    # WM_CLOSE'tan ÖNCE modal açık olan pencereye (yazdırma, dosya yükleme, "Farklı kaydet") dokunulmaz: o soru Eray'ın.
    busy = [w for w in wins if not snap["enabled"][w[0]]]
    popup_of = getattr(impl, "popup_of", None)
    busy_titles = []
    for h, t, _p in busy:
        p = popup_of(h) if popup_of else 0
        busy_titles.append((impl.title_of(p) if p else "") or t)
    busy_ids = {h for h, _t, _p in busy}
    owner_of = getattr(impl, "owner_of", None)
    # O modalın kendisi de hedef listesine düşmüş olabilir (aynı süreç): ona da WM_CLOSE gitmez.
    held = [w for w in wins if w[0] in snap["popups"] or (owner_of and owner_of(w[0]) in busy_ids)]
    busy = busy + [w for w in held if w not in busy]
    todo = [w for w in wins if snap["enabled"][w[0]] and w not in held]
    for hwnd, _t, _p in todo:
        impl.post_close(hwnd)
    left, dialogs = _wait_gone(impl, todo, snap) if todo else ([], [])
    if left and not dialogs:
        dialogs = _modal_dialogs(impl, left, snap)
    passed: list[str] = []
    stuck: list[str] = []
    press = [d for d in dialogs if _stem(d[2]) in _BROWSER_STEMS] if left else []
    held_keys: list = []
    if press and game_running:   # a protected game runs: no key message, not even to a browser's confirm dialog
        held_keys, press = [d[1] for d in press], []
    asked = [d[1] for d in dialogs if d not in press] if left else []   # tarayıcı dışı onay: tuş yok, Eray'a sorulur
    if press:
        # Tek deneme: varsayılan düğme yalnız bu onay pencerelerine; ardından yeniden doğrulama.
        for dh, _dt, _dp in press:
            impl.press_default(dh)
        rest, _ = _wait_gone(impl, left + [(dh, dt, dp) for dh, dt, dp in press])
        alive = {r[0] for r in rest}
        stuck = [dt for dh, dt, _dp in press if dh in alive]
        passed = [dt for dh, dt, _dp in press if dh not in alive]
        left = [w for w in left if w[0] in alive]
    if left and force and not stuck and not asked:
        for proc in sorted({p for _h, _t, p in left if p}):
            subprocess.run(["taskkill", "/IM", proc], capture_output=True, timeout=8, check=False)
        time.sleep(1.0)
        left = [w for w in left if impl.alive(w[0])]
    left = left + busy
    closed = len(wins) - len(left)
    names = ", ".join(sorted({t[:40] for _h, t, _p in wins}))[:160]
    if not left:
        msg = f"KAPANDI (doğrulandı): {closed} pencere — {names}"
        if passed:
            msg += f" — kapanış onay penceresi ({_quote(passed)}) varsayılan düğmeyle geçildi"
            if any(_stem(p) in _BROWSER_STEMS for _h, _t, p in wins):
                msg += "; sekmeler tarayıcının geçmişinden geri açılabilir"
        return msg
    still = ", ".join(t[:40] for _h, t, _p in left)[:160]
    head = f"DOĞRULANAMADI: {closed}/{len(wins)} pencere kapandı; hâlâ açık: {still}."
    notes = []
    if busy:
        notes.append(f"{_quote(busy_titles)} penceresi zaten açıktı, ona dokunmadım")
    if stuck:
        notes.append(f"{_quote(stuck)} onay penceresi açık kaldı")
    if asked:
        notes.append(f"{_quote(asked)} onay penceresi açık (kaydetme sorusu olabilir), cevabını ben vermedim")
    if passed:
        notes.append(f"{_quote(passed)} onay penceresi geçildi ama pencere kapanmadı")
    if held_keys:
        notes.append(f"korumalı oyun açık olduğu için {_quote(held_keys)} onay penceresine tuş iletisi göndermedim")
    if notes:
        return f"{head} " + "; ".join(notes) + "; Eray'a sor ('kapandı' deme)."
    return f"{head} Uygulama kaydetme sorusu soruyor olabilir; 'kapandı' deme, Eray'a durumu söyle."
