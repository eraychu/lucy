"""Step 5 T6 — open any installed app by name (`tools/apps.py`, `tools/local.open_target`, quick path).

1. formatting helpers: Turkish-folded names, OS executable types (PATHEXT + installers), URI schemes;
2. resolution over fake OS sources: exact > strong (all tokens) > weak; one entry per name (Start menu preferred);
   protocol schemes only by exact name; a miss rebuilds the index at most once per window;
3. clear choice / candidates text (not counted as success by `tool_result`);
4. verified launch on fake window/process layers: related new window, related process, app in front, nothing
   (DOĞRULANAMADI), unrelated window (DOĞRULANAMADI), start error;
5. `open_target` routing: URL, protocol, browser key, folder, any document type, executable (verified launch),
   protected secret, missing path, plain name → `apps.open_app`; no SAFE_APP_ALIASES / SAFE_DOC_EXTS / _SAFE_APPS;
6. effect class from args (registry): executable → komut, else gezinme; quick path rules.
No real launches, no desktop access.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# the real anti-cheat sensor must not leak into this test (a game running on the machine would change the paths under test)
from perception import anticheat as _ac  # noqa: E402

_ac._scm_reader = lambda names: {n: _ac.ABSENT for n in names}
_ac._proc_reader = lambda: []
_ac.reset()

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

_TMP = Path(tempfile.mkdtemp(prefix="jarvis_test_apps_"))
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(_TMP / "logs")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(_TMP / "tool_effects.json")

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _fake_sources():
    from tools.apps import Aday

    start = [Aday("Not Defteri", "baslat", "Microsoft.WindowsNotepad!App"),
             Aday("Visual Studio Code", "baslat", "Microsoft.VisualStudioCode"),
             Aday("Opera GX tarayıcı", "baslat", "Opera.GX"),
             Aday("Google Chrome", "baslat", "Chrome"), Aday("Chrome Remote Desktop", "baslat", "CRD"),
             Aday("Görev Yöneticisi", "baslat", "Taskmgr"), Aday("Görev Zamanlayıcı", "baslat", "Taskschd"),
             Aday("Spotify", "baslat", "Spotify.App")]
    app_paths = [Aday("notepad", "app_paths", r"C:\Windows\notepad.exe"),
                 Aday("Spotify", "app_paths", r"C:\Users\E\AppData\Roaming\Spotify\Spotify.exe")]
    path = [Aday("calc", "path", r"C:\Windows\System32\calc.exe"), Aday("code", "path", r"C:\VS\bin\code.cmd")]
    proto = [Aday("file", "protokol", "file:"), Aday("steam", "protokol", "steam:")]
    return (lambda: start, lambda: app_paths, lambda: path, lambda: proto)


def test_formatting() -> None:
    from tools import apps

    check("Türkçe katlama", apps.norm("Görev  Yöneticisi!") == "gorev yoneticisi" and apps.norm("İŞLEM") == "islem")
    exe = {"C:/x/setup.exe": True, "kurulum.msi": True, "a.bat": True, r"C:\x\run.cmd": True, "betik.ps1": True,
           "file:///C:/x/a.exe": True, "C:/x/a.com": True, "youtube.com": False, "https://x.test/a.exe": False,
           "notepad": False, "C:/x/rapor.pdf": False, "": False, "ms-settings:display": False,
           '"C:\\Program Files\\App\\app.exe"': True}
    bad = {k: apps.executable_target(k) for k, v in exe.items() if apps.executable_target(k) != v}
    check("çalıştırılabilir tür (PATHEXT + kurulum türleri)", not bad, str(bad))
    check("URI şeması", apps.uri_scheme("ms-settings:display") == "ms-settings" and apps.uri_scheme("spotify:")
          == "spotify" and apps.uri_scheme("C:/x") == "" and apps.uri_scheme("not defteri") == "")


def test_resolve() -> None:
    from tools import apps

    apps.reset()
    with patch.object(apps, "_SOURCES", _fake_sources()), patch.object(apps, "_signature", lambda: ("s",)):
        r = apps.resolve("not defteri")
        check("tam ad → tek açık aday", apps.clear_choice(r) is not None and apps.clear_choice(r).ad == "Not Defteri",
              str(r[:3]))
        r = apps.resolve("SPOTIFY")
        pick = apps.clear_choice(r)
        check("aynı ad tek giriş, Başlat menüsü tercih", pick is not None and pick.kaynak == "baslat"
              and sum(1 for a in r if apps.norm(a.ad) == "spotify") == 1, str(r[:3]))
        pick = apps.clear_choice(apps.resolve("opera gx"))
        check("bütün sözcükler önek → güçlü tek aday", pick is not None and pick.ad == "Opera GX tarayıcı")
        r = apps.resolve("chrome")
        check("iki güçlü aday → seçim modele", apps.clear_choice(r) is None and len(r) >= 2, str(r[:3]))
        r = apps.resolve("vs code")
        check("kısaltma eşleşmesi açılmaz, aday olarak döner (Lucy anlamdan seçer)", apps.clear_choice(r) is None
              and any(a.ad == "Visual Studio Code" for a in r), str(r[:4]))
        r = apps.resolve("not defterı")
        check("ı/i yazım farkı katlanır (tam ad)", apps.clear_choice(r) is not None, str(r[:3]))
        check("protokol yalnız tam adla", all(a.kaynak != "protokol" for a in apps.resolve("fil"))
              and apps.clear_choice(apps.resolve("steam")).kaynak == "protokol")
        check("görev yöneticisi (ö/ğ katlanır)", apps.clear_choice(apps.resolve("gorev yoneticisi")) is not None)
        builds = []
        orig = apps._build

        def counting():
            builds.append(1)
            return orig()

        apps.reset()
        with patch.object(apps, "_build", counting):
            apps.resolve("not defteri")
            apps.resolve("hiçolmayanuygulama")
            apps.resolve("hiçolmayanuygulama")
        check("ıska dizini pencere başına en çok bir kez yeniler (döngü yok)", len(builds) == 1, str(len(builds)))
        apps._S["built"] -= apps._MISS_REBUILD_SEC + 1
        with patch.object(apps, "_build", counting):
            apps.resolve("hiçolmayanuygulama")
        check("eski dizin ıskada yenilenir", len(builds) == 2, str(len(builds)))
    apps.reset()


def test_candidates_text() -> None:
    from core import tool_result
    from tools import apps

    apps.reset()
    with patch.object(apps, "_SOURCES", _fake_sources()), patch.object(apps, "_signature", lambda: ("s",)):
        r = apps.open_app("chrome")
        check("belirsiz ad: adaylar döner, başlatılmaz", "Google Chrome" in r and "Chrome Remote Desktop" in r
              and not tool_result.is_ok(r, "open_target"), r)
        r = apps.open_app("hiçolmayanuygulama")
        check("bulunamadı başarı sayılmaz", r.startswith("BULUNAMADI") and not tool_result.is_ok(r, "open_target"), r)
    apps.reset()


class _Desk:
    def __init__(self, after_w=None, after_p=None, fg="", fg0=""):
        self.started = []
        self.w = {1: "Masaüstü"}
        self.p = {10, 11}
        self.after_w, self.after_p, self.fg_after, self.fg = after_w or {}, after_p or {}, fg, fg0

    def start(self, a):
        self.started.append(a)
        self.fg = self.fg_after or self.fg
        self.w.update(self.after_w)
        self.p |= set(self.after_p)

    def patches(self):
        from tools import apps

        return (patch.object(apps, "_windows", lambda: dict(self.w)), patch.object(apps, "_pids", lambda: set(self.p)),
                patch.object(apps, "_foreground", lambda: self.fg),
                patch.object(apps, "_proc_names", lambda ps: [self.after_p[p] for p in ps if p in self.after_p]),
                patch.object(apps, "VERIFY_SEC", 0.3), patch.object(apps, "_POLL_SEC", 0.05))


def _launch(desk, aday):
    from tools import apps

    ps = desk.patches()
    for p in ps:
        p.start()
    try:
        return apps.launch_verified(aday, starter=desk.start)
    finally:
        for p in reversed(ps):
            p.stop()


def test_launch_evidence() -> None:
    from core import tool_result
    from tools.apps import Aday

    a = Aday("Not Defteri", "baslat", "Notepad!App")
    r = _launch(_Desk(after_w={2: "Adsız - Not Defteri"}), a)
    check("ilgili yeni pencere → doğrulandı", "doğrulandı" in r and tool_result.verified(r, "open_target"), r)
    r = _launch(_Desk(after_p={99: "Spotify.exe"}), Aday("Spotify", "app_paths", r"C:\S\Spotify.exe"))
    check("ilgili yeni süreç → doğrulandı", "yeni süreç Spotify.exe" in r, r)
    r = _launch(_Desk(fg="Spotify Premium"), Aday("Spotify", "baslat", "Spotify.App"))
    check("tek örnekli uygulama öne geldi → doğrulandı", "öne geldi" in r, r)
    # Review fix: a window that was ALREADY in front is no launch evidence; a loose substring is not a match.
    r = _launch(_Desk(fg0="notes.md - Visual Studio Code"), a)
    check("önceden öndeki ilgisiz pencere ('notes') kanıt değil", r.startswith("DOĞRULANAMADI"), r)
    r = _launch(_Desk(fg0="Adsız - Not Defteri"), a)
    check("zaten önde olan uygulama dürüstçe söylenir", "zaten" in r and not r.startswith("DOĞRULANAMADI"), r)
    r = _launch(_Desk(after_w={4: "Notion"}), a)
    check("kısa ad parçası ('not' ⊂ 'notion') eşleşme sayılmaz", r.startswith("DOĞRULANAMADI"), r)
    r = _launch(_Desk(), a)
    check("kanıt yok → DOĞRULANAMADI", r.startswith("DOĞRULANAMADI") and not tool_result.is_ok(r), r)
    r = _launch(_Desk(after_w={3: "Windows Güvenlik Bildirimi"}), a)
    check("ilgisiz pencere → DOĞRULANAMADI (başlık söylenir)", r.startswith("DOĞRULANAMADI") and "Güvenlik" in r, r)

    def boom(_a):
        raise OSError("yok")

    from tools import apps

    with patch.object(apps, "_windows", lambda: {}), patch.object(apps, "_pids", lambda: set()):
        r = apps.launch_verified(a, starter=boom)
    check("başlatma hatası dürüst", r.startswith("AÇMA HATASI") and not tool_result.is_ok(r), r)


def test_open_target_routing() -> None:
    from tools import apps, local

    check("eski listeler kalktı", not hasattr(local, "SAFE_APP_ALIASES") and not hasattr(local, "SAFE_DOC_EXTS"))
    started, opened = [], []
    doc = _TMP / "Rapor Son.xyzdoc"
    doc.write_text("x", encoding="utf-8")
    exe = _TMP / "araç.exe"
    exe.write_bytes(b"MZ")
    secret = _TMP / ".env"
    secret.write_text("K=V", encoding="utf-8")
    with patch.object(os, "startfile", lambda p: started.append(str(p)), create=True), \
            patch.object(apps, "open_app", lambda n: opened.append(n) or f"Uygulama açıldı (doğrulandı): {n}"), \
            patch.object(apps, "launch_verified", lambda a, starter=None: f"Uygulama başlatıldı (doğrulandı): {a.hedef}"), \
            patch.object(local, "_launch_browser", lambda n, url="", explicit=False: f"{n} başlatıldı."), \
            patch("tools.page_check.browser_titles", lambda: []), \
            patch("tools.page_check.line_for", lambda *a, **k: ""), \
            patch.object(local, "open_url", lambda u, b="": f"Varsayılan tarayıcıda açıldı: {u}"):
        r = local.open_target("Not Defteri")
        check("düz ad → ad çözümleme", opened == ["Not Defteri"] and "doğrulandı" in r, r)
        r = local.open_target("ms-settings:display")
        check("protokol adresi işletim sistemi işleyicisiyle", started[-1:] == ["ms-settings:display"], r)
        r = local.open_target("opera gx")
        check("tarayıcı adı → tarayıcı yolu (alışkanlık)", r == "opera-gx başlatıldı.", r)
        r = local.open_target("youtube.com")
        check("URL tarayıcıda", "tarayıcıda" in r, r)
        r = local.open_target("notepad.exe")
        check("'notepad.exe' URL sanılmaz", "tarayıcıda" not in r and opened[-1] == "notepad.exe", r)
        r = local.open_target(str(_TMP))
        check("klasör açılır", r.startswith("Klasör açıldı") and started[-1] == str(_TMP.resolve()), r)
        r = local.open_target(str(doc))
        check("her belge türü varsayılan programla (uzantı listesi yok)", r.startswith("Dosya açıldı"), r)
        r = local.open_target(str(exe))
        check("çalıştırılabilir → doğrulanmış başlatma", "doğrulandı" in r and str(exe.resolve()) in r, r)
        n = len(started)
        r = local.open_target(str(secret))
        check("gizli dosya açılmaz", r.startswith("HATA") and len(started) == n, r)
        r = local.open_target(str(_TMP / "yok" / "x.txt"))
        check("olmayan yol tahminle açılmaz", r.startswith("BULUNAMADI") and opened[-1] == "notepad.exe", r)
        r = local.open_target(r"C:\Program Files\Hiç\uygulama.exe")
        check("Program Files yolu engelli değil (yoksa bulunamadı)", r.startswith("BULUNAMADI"), r)


def test_effect_and_quick_path() -> None:
    from core.arac import kayit
    from core.redline import effects
    from core.understanding import turn as T
    from tools import apps

    kayit.topla()
    cases = {"C:/x/setup.exe": "komut", "kurulum.msi": "komut", "notepad": "gezinme", "https://x.test": "gezinme",
             "C:/x/rapor.pdf": "gezinme", "": "gezinme"}
    bad = {t: effects.of("open_target", {"target": t}) for t, v in cases.items()
           if effects.of("open_target", {"target": t}) != v}
    check("open_target etki sınıfı argümandan (çalıştırma = komut)", not bad, str(bad))
    a = kayit.get("open_target")
    check("etki_ust komut (bilinmeyen argüman tehlikeli yöne)", a is not None and a.etki_ust == "komut")
    check("_SAFE_APPS kalktı", not hasattr(T, "_SAFE_APPS"))
    apps.reset()
    with patch.object(apps, "_SOURCES", _fake_sources()), patch.object(apps, "_signature", lambda: ("s",)):
        check("hızlı yol: tek açık aday açılır", T._quick_app("not defteri"))
        check("hızlı yol: belirsiz ad tam tura", not T._quick_app("görev"))
        check("hızlı yol: tarayıcı adı", T._quick_app("opera gx"))
        check("hızlı yol: yol/URL/çalıştırılabilir yok", not any(T._quick_app(x) for x in (
            "C:/Windows/System32/cmd.exe", "setup.exe", "ms-settings:", "~/x")))
    apps.reset()


def main() -> int:
    for fn in (test_formatting, test_resolve, test_candidates_text, test_launch_evidence, test_open_target_routing,
               test_effect_and_quick_path):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 — a crashing test group is a failure, the others still run
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
