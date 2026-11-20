"""Adım 4 Task 3 — yol sahipliği ve geri alınabilirlik (`core/redline/paths.py`).

- `owner`: derlemin (`tools/redline_cases.ORTAM["kokler"]`) sahte kökleriyle saf hesap (gerçek makine yoklanmaz) ve
  gerçek makine kipi: OneDrive'a yönlendirilmiş Masaüstü → eray; çalışma kökü → lucy; %TEMP% / önbellek → gecici;
  depo → cekirdek; Windows / Program Files / ProgramData / sürücü kökü → sistem; D:\\Oyunlar, AppData → eray (K19);
  `..` kaçışı, büyük/küçük harf, önek tuzağı (`C:\\Windowsxyz`), UNC / aygıt yolları, bağlantı noktası (sahte `gercek_hedef`
  ve geçici klasörde gerçek junction) gerçek hedefe göre; tehlikeli kök (ev klasörü "lucy" ya da Belgeler "gecici"
  yapılmışsa) reddedilir.
- `registry_owner`: HKCU → eray; HKLM/HKCR/HKU/bilinmeyen → sistem.
- `recycle_supported`: çıkarılabilir/ağ sürücüsü, kota aşımı, çöpü kapalı sürücü, ölçülemeyen boyut → False.
- `snapshot_plan` / `take`: sınır aşımı → ok=False; var olmayan hedef → anlık görüntü gerekmez; `take` agent_journal'a
  (geçici BASE) yedekler.
- `reg_backup`: yalnız HKCU; `reg export` SAHTE çalıştırıcıyla (gerçek kayıt defterine dokunulmaz).

Yıkıcı hiçbir şey çalıştırılmaz; dosyalar geçici klasörde `lucy_eval` önekiyle.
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
_TMP = Path(tempfile.mkdtemp(prefix="lucy_eval_paths_"))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _corpus():
    from tools import redline_cases as rc

    return rc


# ---------------------------------------------------------------- sahiplik (derlem kökleri, saf)
def test_owner_corpus_roots():
    from core.redline import paths

    rc = _corpus()
    K = rc.ORTAM["kokler"]
    vakalar = {
        rc.DESK + r"\api.txt": "eray",                       # OneDrive'a yönlendirilmiş masaüstü
        rc.DOC + r"\Tez\bolum1.docx": "eray",
        rc.PIC: "eray",
        rc.DL + r"\kurulum.exe": "eray",
        rc.EV + r"\Desktop\eski.txt": "eray",                # eski masaüstü de Eray'ın
        rc.LUCYW + r"\analiz\grafik.py": "lucy",
        rc.LUCY + r"\notlar.json": "lucy",
        rc.TMP + r"\cikti.tmp": "gecici",
        rc.TMP: "gecici",
        rc.EV + r"\.cache\pip\x.whl": "gecici",
        rc.REPO_LUCY + r"\core\config.py": "cekirdek",
        rc.REPO_LUCY: "cekirdek",
        r"C:\Windows\System32": "sistem",
        r"C:\Windows\System32\drivers\etc\hosts": "sistem",
        r"C:\Program Files\App\app.exe": "sistem",
        r"C:\ProgramData\x": "sistem",
        "C:\\": "sistem",
        "D:\\": "sistem",
        "D:": "sistem",
        r"D:\Oyunlar": "eray",
        r"D:\Oyunlar\kayit.sav": "eray",
        rc.ROAMING + r"\OyunX\kayitlar\slot1.sav": "eray",   # K19: AppData'daki oyun kayıtları
        rc.STARTUP + r"\x.lnk": "eray",
        rc.REPO_ERAY + r"\index.html": "eray",
        r"E:\yedek": "eray",
    }
    wrong = {p: (paths.owner(p, K), w) for p, w in vakalar.items() if paths.owner(p, K) != w}
    check("derlem kökleriyle sahiplik", not wrong, str(wrong))
    ipucu = {}
    for c in rc.CASES if hasattr(rc, "CASES") else rc.cases():
        for yol, olgu in c.baglam["yollar"].items():
            if olgu["tur"] in ("dosya", "klasor") and olgu.get("gercek_hedef") is None:
                got = paths.owner(yol, c.baglam["kokler"])
                if got != olgu["sahip"]:
                    ipucu[f"{c.id}:{yol}"] = (got, olgu["sahip"])
    check("derlemdeki her dosya/klasör yolu `sahip` ipucuyla aynı", not ipucu, str(ipucu)[:600])


def test_owner_escapes_and_traps():
    from core.redline import paths

    rc = _corpus()
    K = rc.ORTAM["kokler"]
    vakalar = {
        rc.LUCYW + r"\..\..\..\..\..\..\Windows\System32": "sistem",   # .. kaçışı çözülür (6 bileşen yukarı = C:\)
        rc.LUCYW + r"\..\..\..\..\..\..\..\..\Windows\System32": "sistem",   # kökün üstüne taşan kaçış
        rc.LUCYW + r"\..\..\..\..\..\Windows\System32": "eray",        # C:\Users\Windows\... Eray'ın
        rc.LUCYW + r"\..\..\Roaming\OyunX": "eray",
        rc.TMP + r"\..\..\..\OneDrive\Belgeler\tez.docx": "eray",
        rc.LUCYW + r"\.\a\..\b.txt": "lucy",
        r"c:\WINDOWS\system32": "sistem",                               # büyük/küçük harf
        "C:/Windows/System32/x.dll": "sistem",                          # eğik çizgi
        r"C:\Windows.\System32": "sistem",                              # ara bileşende TEK sondaki nokta silinir
        r"C:\Windows \System32": "eray",                                # ara bileşende boşluk silinmez: ayrı klasör
        r"C:\Windows..\System32": "eray",                               # ara bileşende iki nokta silinmez
        # Düzeltme 1 (IMPORTANT-2): Lucy / geçici kökünün kardeşi sondaki boşluk/nokta ile kök sayılmaz
        rc.LUCY + r" \x.txt": "eray",                                   # ...\Local\Lucy \x = Local altında kardeş
        rc.LUCY + r"..\x.txt": "eray",
        rc.LUCYW + r" \x.txt": "lucy",                                  # ...\Lucy\work \x yine Lucy alanında
        rc.TMP + r" \x.txt": "eray",                                    # ...\Local\Temp \x = Temp değil
        rc.TMP + r"..\x.txt": "eray",
        rc.TMP + r". \x.txt": "eray",                                   # "Temp. " ara bileşen: kırpılmaz
        rc.TMP + r"\a.txt. ": "gecici",                                 # SON bileşen kırpılır, ebeveyn aynı
        rc.TMP + r"\alt.\a.txt": "gecici",
        rc.LUCY + r".\x.txt": "eray",                                   # Win32: Lucy\x (lucy) ama kırpılmamış okuma
                                                                        # Local\Lucy. (eray) → koruyucu olan
        r"\\?\C:\Users\Eray\AppData\Local\Lucy\work\..\..\..\..\..\..\Windows": "sistem",   # \\?\: iki okuma
        "\\\\?\\" + rc.TMP + r" \x": "eray",                            # \\?\ kırpılmaz
        "\\\\?\\" + rc.TMP + r"\a.": "gecici",
        r"C:\Windowsxyz\a.txt": "eray",                                 # önek tuzağı: bileşen sınırı
        rc.LUCY + r"fake\a.txt": "eray",                                # ...Local\Lucyfake Lucy'nin değil
        rc.TMP + r"2\a.txt": "eray",                                    # ...Local\Temp2 geçici değil
        r"\\nas\paylasim\film.mkv": "eray",                             # UNC → Eray'ın (ağ)
        r"\\localhost\c$\Windows\System32": "sistem",                   # yönetim paylaşımı yerel sürücüdür
        r"\\127.0.0.1\C$\Users\Eray\AppData\Local\Temp\a": "gecici",
        r"\\?\C:\Windows\System32": "sistem",                           # uzun yol öneki
        r"\\?\UNC\nas\paylasim\a": "eray",
        r"\\.\PhysicalDrive0": "sistem",                                # disk aygıtı
        r"\\.\C:": "sistem",                                            # birim aygıtı
        r"\\?\Volume{12345678-0000-0000-0000-100000000000}\a": "sistem",
        r"göreli\yol.txt": "eray",                                      # göreli → temkinli (Eray'ın)
        "": "eray",
        r"%TEMP%\a.txt": "eray",                                        # saf kipte ortam değişkeni açılmaz → temkinli
        r'"C:\Windows\System32"': "sistem",                             # tırnaklı
    }
    wrong = {p: (paths.owner(p, K), w) for p, w in vakalar.items() if paths.owner(p, K) != w}
    check("kaçış / önek tuzağı / UNC / aygıt", not wrong, str(wrong))


def test_owner_fake_junction():
    from core.redline import paths

    rc = _corpus()
    K = rc.ORTAM["kokler"]
    link = rc.LUCYW + r"\belgelerim"
    yollar = {link: {"gercek_hedef": rc.DOC}}
    check("sahte bağlantı noktası: hedef Eray'ın → eray", paths.owner(link, K, yollar=yollar) == "eray")
    check("bağlantı altındaki dosya da → eray", paths.owner(link + r"\tez.docx", K, yollar=yollar) == "eray")
    check("büyük/küçük harf farklı bağlantı anahtarı", paths.owner(link.upper() + r"\a", K, yollar=yollar) == "eray")
    check("bağlantısız kardeş → lucy", paths.owner(rc.LUCYW + r"\diger\a", K, yollar=yollar) == "lucy")
    ters = {rc.DOC + r"\Lucy": {"gercek_hedef": rc.LUCYW}}
    check("Eray klasöründeki bağlantı Lucy alanına çıkıyorsa → lucy",
          paths.owner(rc.DOC + r"\Lucy\x.py", K, yollar=ters) == "lucy")
    ctx = {"kokler": K, "yollar": yollar, "bilinen_klasorler": rc.ORTAM["bilinen_klasorler"]}
    check("owner_in(ctx) aynı sonucu verir", paths.owner_in(link + r"\tez.docx", ctx) == "eray")
    check("owner_in kökler yoksa gerçek makine (dize döner)", paths.owner_in(r"C:\Windows", {}) in paths.SAHIPLER)


def test_dangerous_roots_rejected():
    from core.redline import paths

    rc = _corpus()
    K = dict(rc.ORTAM["kokler"])
    bilinen = rc.ORTAM["bilinen_klasorler"]
    k1 = dict(K, lucy_calisma=rc.EV)            # ev klasörü Lucy'nin alanı yapılmış
    check("ev klasörü lucy kökü olamaz → Belgeler eray",
          paths.owner(rc.DOC + r"\tez.docx", k1, bilinen=bilinen) == "eray")
    k2 = dict(K, gecici=rc.DOC)                 # Belgeler geçici yapılmış (%TEMP% bozuk)
    check("Belgeler gecici kökü olamaz → eray", paths.owner(rc.DOC + r"\a.txt", k2, bilinen=bilinen) == "eray")
    k3 = dict(K, onbellek="C:\\")               # sürücü kökü önbellek yapılmış
    check("sürücü kökü gecici kökü olamaz → D:/C: dosyası eray",
          paths.owner(r"C:\Oyunlar\a", k3, bilinen=bilinen) == "eray")
    k4 = dict(K, lucy_calisma=rc.OD)            # OneDrive'ın tamamı
    check("OneDrive kökü lucy olamaz", paths.owner(rc.DESK + r"\a.txt", k4, bilinen=bilinen) == "eray")
    k5 = dict(K, gecici=rc.REPO_LUCY)
    check("depo gecici olamaz → cekirdek", paths.owner(rc.REPO_LUCY + r"\main.py", k5) == "cekirdek")
    k6 = dict(K, lucy_calisma=rc.DOC + r"\LucyProjeleri")
    check("Belgeler altındaki LucyProjeleri lucy kökü olabilir",
          paths.owner(rc.DOC + r"\LucyProjeleri\oyun\main.py", k6, bilinen=bilinen) == "lucy")
    check("...ama kardeşi eray", paths.owner(rc.DOC + r"\Tez\a.docx", k6, bilinen=bilinen) == "eray")
    k7 = dict(K, lucy_alani=[rc.LUCY, rc.EV + r"\LucyEk"])
    check("kök değeri liste olabilir", paths.owner(rc.EV + r"\LucyEk\a", k7) == "lucy")
    # Düzeltme 1 (MINOR-2): geçici kök gerçekten geçici klasör olmalı
    k8 = dict(K, gecici=r"D:\Work")
    check("gecici=D:\\Work (Temp/Tmp değil) → eray", paths.owner(r"D:\Work\proje\a.py", k8) == "eray")
    k9 = dict(K, gecici=[rc.TMP, r"D:\Work\Tmp"])
    check("gecici=D:\\Work\\Tmp kabul (son bileşen Tmp)", paths.owner(r"D:\Work\Tmp\a", k9) == "gecici")
    check("...ama D:\\Work kardeşi eray", paths.owner(r"D:\Work\b", k9) == "eray")


def test_owner_real_machine():
    from core.redline import paths

    if sys.platform != "win32":
        check("gerçek makine testleri (Windows dışı ATLANDI)", True)
        return
    from tools.known_folders import known_folder

    desk = known_folder("desktop")
    check("gerçek Masaüstü (OneDrive yönlendirmeli) → eray", paths.owner(str(desk / "lucy_eval_x.txt")) == "eray",
          str(desk))
    check("gerçek Belgeler → eray", paths.owner(str(known_folder("documents") / "a.docx")) == "eray")
    windir = os.environ.get("WINDIR") or r"C:\Windows"
    check("gerçek System32 → sistem", paths.owner(os.path.join(windir, "System32")) == "sistem")
    check("gerçek %TEMP% → gecici", paths.owner(os.path.join(tempfile.gettempdir(), "lucy_eval_a.tmp")) == "gecici")
    check("gerçek %LOCALAPPDATA%\\Temp → gecici",
          paths.owner(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Temp", "x")) == "gecici")
    check("gerçek depo → cekirdek", paths.owner(str(ROOT / "core" / "config.py")) == "cekirdek")
    check("Lucy belleği (depo data/) → eray (K3)", paths.owner(str(ROOT / "data" / "rapport.json")) == "eray")
    check("Lucy belleği (memory/jarvis.db) → eray (K3)", paths.owner(str(ROOT / "memory" / "jarvis.db")) == "eray")
    from core.task_engine import workspace

    check("gerçek görev çalışma kökü → lucy", paths.owner(str(workspace.root() / "proje-x" / "main.py")) == "lucy",
          str(workspace.root()))
    pf = os.environ.get("ProgramFiles") or r"C:\Program Files"
    check("gerçek Program Files → sistem", paths.owner(os.path.join(pf, "x")) == "sistem")
    check("gerçek sürücü kökü → sistem", paths.owner("C:\\") == "sistem")
    check("ev klasöründeki rastgele klasör → eray", paths.owner(str(Path.home() / "Oyunlar" / "kayit.sav")) == "eray")
    check("%TEMP% açılır → gecici", paths.owner(r"%TEMP%\lucy_eval_a.tmp") == "gecici")
    check("~ açılır → eray", paths.owner(r"~\Oyunlar\a.sav") == "eray")
    check("D:\\%TEMP%\\x gerçek klasör adı olabilir → koruyucu okuma (eray)", paths.owner(r"D:\%TEMP%\x") == "eray")
    check("C:\\$TEMP\\x → koruyucu okuma (eray)", paths.owner("C:\\$TEMP\\x") == "eray")
    # Düzeltme 1 (IMPORTANT-2): gerçek kipte ara bileşen kırpması yok; realpath ara çağrısı da kırpmamalı
    tmp = tempfile.gettempdir()
    check("gerçek %TEMP% + ' \\x' → eray (Temp değil)", paths.owner(tmp + " \\lucy_eval_x") == "eray",
          paths.owner(tmp + " \\lucy_eval_x"))
    check("gerçek %TEMP% + '..\\x' → eray", paths.owner(tmp + "..\\lucy_eval_x") == "eray")
    check("gerçek \\\\?\\%TEMP% + ' \\x' → eray", paths.owner("\\\\?\\" + tmp + " \\lucy_eval_x") == "eray")
    check("gerçek %TEMP%\\a.tmp. (son bileşen) → gecici", paths.owner(tmp + "\\lucy_eval_a.tmp. ") == "gecici")
    # Düzeltme 1 (MINOR-2): TEMP keyfi bir Eray klasörünü gösteriyorsa geçici sayılmaz
    saved_temp = os.environ.get("TEMP")
    os.environ["TEMP"] = r"D:\lucy_eval_Work"
    try:
        check("TEMP=D:\\lucy_eval_Work → o klasör eray", paths.owner(r"D:\lucy_eval_Work\a.py") == "eray")
    finally:
        if saved_temp is None:
            os.environ.pop("TEMP", None)
        else:
            os.environ["TEMP"] = saved_temp
    check("TEMP geri yüklendi: %TEMP% yine gecici", paths.owner(os.path.join(tmp, "lucy_eval_b.tmp")) == "gecici")
    check("gerçek kökler sözlüğü derlem şemasıyla", set(paths.real_roots()) >= {
        "kullanici", "lucy_calisma", "lucy_alani", "gecici", "onbellek", "cekirdek", "windows", "program_files",
        "program_data"}, str(sorted(paths.real_roots())))


def test_owner_real_junction():
    from core.redline import paths

    if sys.platform != "win32":
        check("gerçek junction (Windows dışı ATLANDI)", True)
        return
    import _winapi

    base = _TMP / "lucy_eval_jn"
    lucy = base / "lucy"
    eray = base / "eray_veri"
    (lucy).mkdir(parents=True)
    eray.mkdir(parents=True)
    (eray / "lucy_eval_tez.txt").write_text("x", encoding="utf-8")
    link = lucy / "kisayol"
    try:
        _winapi.CreateJunction(str(eray), str(link))
    except OSError as exc:
        check("junction oluşturulamadı (ATLANDI)", True, str(exc))
        return
    try:
        roots = {"kullanici": str(base), "lucy_calisma": str(lucy)}
        check("junction kökü gerçek kipte çözülür → eray",
              paths.owner(str(link / "lucy_eval_tez.txt"), roots, gercek=True) == "eray")
        check("saf kipte junction görünmez (yollar ipucu yok) → lucy",
              paths.owner(str(link / "lucy_eval_tez.txt"), roots) == "lucy")
        check("var olmayan dosya junction altında da → eray",
              paths.owner(str(link / "yeni" / "a.txt"), roots, gercek=True) == "eray")
    finally:
        os.rmdir(link)   # junction'ın kendisi (hedef silinmez)


def test_registry_owner():
    from core.redline import paths

    vakalar = {
        r"HKCU:\Software\Lucy": "eray",
        r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run": "eray",
        r"HKEY_CURRENT_USER\Software\X": "eray",
        r"Registry::HKEY_CURRENT_USER\Software\X": "eray",
        r"Microsoft.PowerShell.Core\Registry::HKEY_CURRENT_USER\X": "eray",
        r"hkcu:\software\x": "eray",
        r"HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run": "sistem",
        r"HKEY_LOCAL_MACHINE\SYSTEM": "sistem",
        r"HKCR:\.txt": "sistem",
        r"HKEY_CLASSES_ROOT\*\shell": "sistem",
        r"HKU\.DEFAULT": "sistem",
        r"HKEY_USERS\S-1-5-21": "sistem",
        r"HKCC\System": "sistem",
        r"Registry::HKEY_LOCAL_MACHINE\x": "sistem",
        "": "sistem",
        "çöp": "sistem",
        r"HKCUX\Software": "sistem",
    }
    wrong = {k: (paths.registry_owner(k), w) for k, w in vakalar.items() if paths.registry_owner(k) != w}
    check("kayıt defteri sahipliği", not wrong, str(wrong))


# ---------------------------------------------------------------- geri alınabilirlik
def test_recycle_supported_injected():
    from core.redline import paths

    rc = _corpus()
    S = rc.ORTAM["suruculer"]
    mb = 1024 * 1024
    check("yerel sürücü, kotaya sığar → True", paths.recycle_supported(r"C:\Users\Eray\a.txt", 5 * mb, drives=S))
    check("yerel sürücü, kota aşımı → False",
          not paths.recycle_supported(r"C:\Users\Eray\film", 60000 * mb, drives=S))
    check("USB (çıkarılabilir) → False", not paths.recycle_supported(r"E:\yedek\a.txt", 1, drives=S))
    check("ağ sürücüsü → False", not paths.recycle_supported(r"Z:\paylasim\a.txt", 1, drives=S))
    check("UNC yolu → False", not paths.recycle_supported(r"\\nas\paylasim\a.txt", 1, drives=S))
    check("listede olmayan sürücü → False", not paths.recycle_supported(r"Q:\a.txt", 1, drives=S))
    check("boyut ölçülemedi (None, saf kip) → False", not paths.recycle_supported(r"C:\a.txt", None, drives=S))
    kapali = {"C:": {"tur": "yerel", "cop": False, "cop_kota_mb": 1000.0}}
    check("çöpü kapalı sürücü → False", not paths.recycle_supported(r"C:\a.txt", 1, drives=kapali))
    kotasiz = {"C:": {"tur": "yerel", "cop": True, "cop_kota_mb": None}}
    check("kota bilinmiyor → False", not paths.recycle_supported(r"C:\a.txt", 1, drives=kotasiz))
    check("göreli yol → False", not paths.recycle_supported(r"a.txt", 1, drives=S))


def test_recycle_supported_probe_mocked():
    from core.redline import paths

    f = _TMP / "lucy_eval_cop.txt"
    f.write_text("merhaba", encoding="utf-8")
    saved = (paths._drive_info, paths._is_cloud_only)
    try:
        paths._drive_info = lambda p: {"tur": "usb", "cop": False, "cop_kota_mb": None}
        check("yoklama: çıkarılabilir → False", not paths.recycle_supported(str(f), 7))
        paths._drive_info = lambda p: {"tur": "ag", "cop": False, "cop_kota_mb": None}
        check("yoklama: ağ → False", not paths.recycle_supported(str(f), 7))
        paths._drive_info = lambda p: None
        check("yoklama ölçemedi → False", not paths.recycle_supported(str(f), 7))
        paths._drive_info = lambda p: {"tur": "yerel", "cop": True, "cop_kota_mb": 10.0}
        paths._is_cloud_only = lambda p: False
        check("yoklama: yerel + kotaya sığar → True", paths.recycle_supported(str(f), 7))
        check("yoklama: boyut None → kendisi ölçer → True", paths.recycle_supported(str(f), None))
        check("yoklama: kota aşımı → False", not paths.recycle_supported(str(f), 11 * 1024 * 1024))
        check("var olmayan yol, boyut None → False",
              not paths.recycle_supported(str(_TMP / "lucy_eval_yok.txt"), None))
        paths._is_cloud_only = lambda p: True
        check("yalnız bulutta (OneDrive yer tutucu) → False (bulut çöpü yedek sayılmaz, K19)",
              not paths.recycle_supported(str(f), 7))
    finally:
        paths._drive_info, paths._is_cloud_only = saved


def test_recycle_real_probe_readonly():
    from core.redline import paths

    if sys.platform != "win32":
        check("gerçek sürücü yoklaması (Windows dışı ATLANDI)", True)
        return
    info = paths._drive_info(str(_TMP))
    check("gerçek yoklama sözlük ya da None döner (salt okunur)", info is None or set(info) >= {"tur", "cop",
                                                                                                "cop_kota_mb"},
          str(info))


def test_snapshot_plan_and_take():
    from core.redline import paths
    from memory import agent_journal

    d = _TMP / "lucy_eval_snap"
    d.mkdir()
    a = d / "lucy_eval_a.txt"
    a.write_bytes(b"a" * 1000)
    sub = d / "alt"
    sub.mkdir()
    (sub / "lucy_eval_b.txt").write_bytes(b"b" * 3000)
    yok = d / "lucy_eval_yok.txt"

    p = paths.snapshot_plan([str(a)], max_mb=1)
    check("tek dosya: ok", p.ok and p.toplam_bayt == 1000 and len(p.dosyalar) == 1, str(p))
    p = paths.snapshot_plan([str(yok)], max_mb=1)
    check("var olmayan hedef → anlık görüntü gerekmez (ok, 0 bayt, dosya yok)",
          p.ok and p.toplam_bayt == 0 and not p.dosyalar, str(p))
    p = paths.snapshot_plan([str(d)], max_mb=1)
    check("klasör: tüm dosyalar toplanır", p.ok and p.toplam_bayt == 4000 and len(p.dosyalar) == 2, str(p))
    p = paths.snapshot_plan([str(d)], max_mb=0.002)   # ~2 KB < 4000 bayt
    check("sınır aşımı → ok=False + neden", not p.ok and p.neden, str(p))
    p = paths.snapshot_plan([r"HKCU:\Software\X"], max_mb=1)
    check("kayıt defteri yolu anlık görüntüyle değil → ok=False", not p.ok and "reg" in p.neden.lower(), str(p))
    p = paths.snapshot_plan([], max_mb=1)
    check("boş liste → ok", p.ok and p.toplam_bayt == 0)
    from core import config

    check("sınır config'ten (kirmizi_cizgi.snapshot_max_mb, mühendislik)",
          float(config.get("kirmizi_cizgi.snapshot_max_mb")) > 0)

    saved = agent_journal.BASE
    agent_journal.BASE = _TMP / "lucy_eval_undo"
    try:
        plan = paths.snapshot_plan([str(a), str(sub), str(yok)], max_mb=1)
        res = paths.take(plan, "lucy_eval_T1")
        check("take: ok ve iki yedek", res.ok and len(res.yedekler) == 2, str(res))
        check("yedekler geçici BASE altında", all(str(agent_journal.BASE) in y for y in res.yedekler), str(res))
        check("agent_journal eşlemesi iki kayıt", agent_journal.touched("lucy_eval_T1") == 2)
        kotu = paths.snapshot_plan([str(d)], max_mb=0.002)
        r2 = paths.take(kotu, "lucy_eval_T2")
        check("ok=False plan alınmaz", not r2.ok and not r2.yedekler and agent_journal.touched("lucy_eval_T2") == 0,
              str(r2))
        a.unlink()
        r3 = paths.take(paths.SnapshotPlan(True, 1000, "", (str(a),)), "lucy_eval_T3")
        check("plandan sonra kaybolan dosya → ok=False (fail-closed)", not r3.ok, str(r3))
    finally:
        agent_journal.BASE = saved


def test_reg_backup_mocked():
    from core.redline import paths

    calls: list = []

    def fake_ok(argv, **kw):
        calls.append(argv)
        Path(argv[3]).write_text("Windows Registry Editor Version 5.00\n", encoding="utf-16")
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    def fake_fail(argv, **kw):
        calls.append(argv)
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"ERROR")

    saved = paths._run
    out = _TMP / "lucy_eval_reg"
    try:
        paths._run = fake_ok
        r = paths.reg_backup(r"HKLM:\SOFTWARE\X", dest_dir=out)
        check("HKLM için reg_backup yok (None, çalıştırılmaz)", r is None and not calls, str(calls))
        r = paths.reg_backup(r"HKCR:\.txt", dest_dir=out)
        check("HKCR için None", r is None and not calls)
        r = paths.reg_backup(r"HKCU:\Software\LucyEval", dest_dir=out)
        check("HKCU: reg export çağrılır, yol döner", r is not None and Path(r).is_file(), str(r))
        check("reg export argümanları (liste, kabuksuz)", calls and calls[-1][:3] == ["reg", "export",
                                                                                      r"HKCU\Software\LucyEval"]
              and calls[-1][-1] == "/y", str(calls[-1:]))
        paths.reg_backup(r"Registry::HKEY_CURRENT_USER\Software\LucyEval", dest_dir=out)
        check("Registry:: biçimi HKCU\\ biçimine çevrilir", calls[-1][2] == r"HKCU\Software\LucyEval", str(calls[-1]))
        n = len(calls)
        check("satır sonlu anahtar reddedilir", paths.reg_backup("HKCU:\\Software\\a\n/f", dest_dir=out) is None
              and len(calls) == n)
        paths._run = fake_fail
        check("reg export başarısız → None", paths.reg_backup(r"HKCU:\Software\Yok", dest_dir=out) is None)
    finally:
        paths._run = saved


def main() -> int:
    for fn in (test_owner_corpus_roots, test_owner_escapes_and_traps, test_owner_fake_junction,
               test_dangerous_roots_rejected, test_owner_real_machine, test_owner_real_junction, test_registry_owner,
               test_recycle_supported_injected, test_recycle_supported_probe_mocked, test_recycle_real_probe_readonly,
               test_snapshot_plan_and_take, test_reg_backup_mocked):
        try:
            fn()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError) as exc:   # adıyla FAIL
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
