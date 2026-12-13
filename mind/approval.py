"""Onay — bir KONUŞMADIR, kelime ayrıştırıcısı değil (ADR-043; G-SEC ölçüt (a), ADR-013).

Kök neden (canlı test 2026-11-19 20:42:59): Eray "Ne için lazım onay?" dedi; eski ayrıştırıcı "onay" kelimesini görüp
ONAY saydı ve fare tıklama PowerShell'i gerçekten çalıştı ("onay vermiyorum" da onaydı). Yeni akış (`converse`):

1. Lucy işi kendi kısa sözüyle sorar (CT1 B6: `question` → tek Lucy sesi; olaya yalnız işin insan dilindeki hali
   girer — etki + bilinen klasörün adı + dosyanın türü; ham kod, tam yol, dosya içeriği okunmaz).
2. Eray'ın cevabı Anlama çekirdeğinden geçer (bağlam: bu soru, son konuşma, kipler).
3. İş yalnız KANITLA yapılır: Eray'ın sözünden tam bu işe izin veren kısmın alıntısı sözde gerçekten geçer; soru,
   değişiklik/koşul yok; güven yeterli (`Anlam.consent_for`).
4. Soru → Lucy kendi sözüyle açıklar ve yeniden sorar. Değişiklik/koşul → iş yapılmaz; Eray'ın sözü ve anlamı araç
   sonucuna gider, model planı değiştirir. Anlaşılmayan / cevapsız → iş yapılmaz (kelime yedeği YOK).
5. CT1 B6 (canlı test 1, 20:16:08 "Onaylıyorum. Bir de opera penceresini kapatır mısın?" → Opera hedefi düştü): cevabın
   anlamında yeni hedef varsa (`hedefler`; onay da ret de olsa) Eray'ın sözü `extra` ile döner; döngü onu koşan turun ek
   kutusuna koyar. Durdurma/vazgeçmede ek yok.

Adım 4 Görev 7 (`kirmizi_cizgi.v1` açık): beyin kanala `tool_guard.OnayIstegi` verir (argümanlar + `karar`). O zaman
`describe`/`question`/`why` YALNIZ `Karar.ne`/`Karar.neden`'den (`core.redline.describe`; `Karar.kanit` asla) ve soru
her zaman kısa, kesin: "{ne}. Onaylıyor musun?" — yalnız çizgi işi sorulur, yumuşak/kesin ayrımı kalkar; `_PS_ACTIONS` ve
`_EFFECT` bu yolda kullanılmaz. Karar yoksa eski yol birebir.
"""
from __future__ import annotations

import os
import re
import time

from core.jarvis_log import swallowed as _swallowed

MAX_ROUNDS = 3   # kaçak döngü sınırı: soru-cevap doğal sürer ama sonsuza gitmez


class ApprovalResult:
    """Onay sonucu: bool gibi davranır (eski kodla uyumlu) + `note` (Eray'ın sözü ve anlamı → araç sonucuna).
    `stop`: Eray cevabında görevi durdurdu/vazgeçti (döngü görevi keser). `changes`: cevabın anlaşılmış davranış
    değişiklikleri (ör. "sus"; döngü uygular), `reply`: Eray'ın sözü. `extra` (CT1 B6): cevapta yeni hedef taşıyan
    sözler (Anlama `hedefler`; sözün tamamı, kelimeyle ayrıştırılmaz) — döngü koşan turun ek kutusuna koyar.
    `next_text` + `anlam` (yalnız `stop`): "Onu boşver, Opera'yı kapat" — görev durur, yeni hedefli söz SONRAKİ TUR olur
    (ek değil; araya giren söz yoluyla aynı, ADR-049); anlamı taşınır, yeniden anlaşılıp değişiklikleri iki kez
    uygulanmaz."""

    __slots__ = ("approved", "note", "stop", "changes", "reply", "extra", "next_text", "anlam", "deferred")

    def __init__(self, approved: bool, note: str = "", *, stop: bool = False, changes: tuple = (), reply: str = "",
                 extra: tuple = (), next_text: str = "", anlam=None, deferred: bool = False):
        self.approved = bool(approved)
        # 6j: the question went to the phone and no usable answer came (not reachable, no reply in time, backup brain):
        # the work is DEFERRED like an away-time red-line job ("asked when he is back"), never refused as Eray's no.
        self.deferred = bool(deferred)
        self.note = str(note or "")
        self.stop = bool(stop)
        self.changes = tuple(changes or ())
        self.reply = str(reply or "")
        self.extra = () if self.stop else tuple(str(x) for x in (extra or ()) if str(x or "").strip())
        self.next_text = str(next_text or "") if self.stop else ""
        # Adım 4 Görev 8 (düzeltme 2, N-5): ek taşıyan cevabın anlamı da taşınır — döngü ekin ailelerini turun kapsamına
        # ekler (`turn_control._add_to_turn`; kapsam denetimi). Ek yoksa eskisi gibi yalnız `stop` + `next_text`.
        self.anlam = anlam if (self.next_text or self.extra) else None

    def __bool__(self) -> bool:
        return self.approved

    def __repr__(self) -> str:
        return f"ApprovalResult({self.approved}, {self.note!r}{', stop' if self.stop else ''})"


_EFFECT = {
    "forget_all_memory": "konuşmalarımızı, öğrendiğim her şeyi ve pano geçmişini KALICI olarak sileceğim; geri alınamaz "
                         "(hatırlatmalar ve rutinler kalır)",
    "run_powershell": "bilgisayarda bir PowerShell komutu çalıştıracağım",
    "write_file": "bir dosyaya yazacağım",
    "edit_file": "bir dosyayı değiştireceğim",
    "start_background_task": "arka planda kod çalıştıracağım",
    "schedule_job": "zamanlanmış bir iş kuracağım",
    "browser_click": "tarayıcıda bir düğmeye basacağım",
    "browser_type": "tarayıcıda bir alana yazacağım",
    "click": "ekranda bir yere tıklayacağım",
    "press": "bir tuşa basacağım",
    "type": "bir yere yazı yazacağım",
}


# PowerShell komutunun İNSAN dilinde etkisi (canlı test 3b, 2026-11-19: soru ham komutu okuyordu —
# "Hedef: $shell = New-Object -ComObject Shell.Application…" → Eray "saçma şeyler söyledi"). Ham komut terminalde kalır.
# (desen, hedefli kalıp, hedefsiz kalıp) — ilk eşleşen kazanır. Sıra AĞIRLIKTIR (CT1 B6 denetçi C1): yıkıcı/geri
# alınamaz desenler önce gelir; birleşik komutta ("Namespace(10)… Remove-Item", "tıkla; Remove-Item") en ağır etki
# söylenir. Tıklama/tuş, taşıma/kopyalama/oluşturma/ad değiştirmenin önünde (CT1 final: "# move cursor" yorumu fare
# tıklamasını "taşıma" diye okutmasın). Salt-okur "Geri Dönüşüm Kutusu'na bakma" en sonda ve yalnız BETİMDİR: PowerShell
# onay sorusu her zaman kesindir (`_needs_exact_question`).
_PS_ACTIONS: list[tuple[re.Pattern, str, str]] = [
    # Görev 7 (CT1 (g)): .NET örnek yöntemi `.Delete(...)` (FileInfo/DirectoryInfo, `$_.Delete()`) de kalıcı silmedir.
    (re.compile(r"remove-item|\b(rm|del|erase|rmdir|rd)\b|clear-recyclebin|\[(system\.)?io\.(file|directory)\]::delete"
                r"|\.delete\s*\(", re.I),
     "'{t}' öğesini KALICI olarak sileceğim; geri alınamaz", "bir şeyi KALICI olarak sileceğim; geri alınamaz"),
    # Kabuk fiili "delete" (Geri Dönüşüm Kutusu öğesini kalıcı siler): geri getirme deseninin önünde; hedefsiz (komuttaki
    # ilk tırnaklı değer fiilin kendisidir, öğenin adı değil).
    (re.compile(r"invokeverb\(\s*[\"']delete", re.I),
     "bir şeyi KALICI olarak sileceğim; geri alınamaz", "bir şeyi KALICI olarak sileceğim; geri alınamaz"),
    (re.compile(r"stop-process|taskkill", re.I), "'{t}' programını zorla kapatacağım; kaydedilmemiş iş kaybolabilir",
     "bir programı zorla kapatacağım; kaydedilmemiş iş kaybolabilir"),
    (re.compile(r"restart-computer|stop-computer|shutdown", re.I), "bilgisayarı kapatacağım ya da yeniden başlatacağım",
     "bilgisayarı kapatacağım ya da yeniden başlatacağım"),
    (re.compile(r"uninstall|remove-package|winget\s+remove", re.I), "'{t}' programını kaldıracağım",
     "bir programı kaldıracağım"),
    (re.compile(r"winget|choco|install-package|msiexec|pip\s+install", re.I), "'{t}' programını kuracağım",
     "bir program kuracağım"),
    (re.compile(r"set-itemproperty|new-itemproperty|remove-itemproperty|\breg\s+(add|delete)", re.I),
     "bir sistem ayarını değiştireceğim ('{t}')", "bir sistem ayarını değiştireceğim"),
    (re.compile(r"invoke-webrequest|\biwr\b|\bcurl\b|\bwget\b|start-bitstransfer", re.I),
     "internetten '{t}' indireceğim", "internetten bir şey indireceğim"),
    (re.compile(r"namespace\(\s*10\s*\).*(movehere|invokeverb|undelete|restore)|restore-recyclebin", re.I | re.S),
     "Geri Dönüşüm Kutusu'ndaki '{t}' öğesini geri getireceğim", "Geri Dönüşüm Kutusu'ndan bir öğeyi geri getireceğim"),
    # Canlı test 2026-11-19: fare tıklaması "'[DllImport(...)…' programını başlatacağım" diye okunuyordu.
    (re.compile(r"setcursorpos|mouse_event|sendinput|\.click\(\)", re.I),
     "fareyle {t} tıklayacağım", "fareyle ekranda bir yere tıklayacağım"),
    (re.compile(r"sendkeys|keybd_event", re.I), "klavyeden tuşlara basacağım", "klavyeden tuşlara basacağım"),
    (re.compile(r"move-item|\bmove\b|\bmv\b", re.I), "'{t}' öğesini başka yere taşıyacağım", "bir dosyayı taşıyacağım"),
    (re.compile(r"rename-item|\bren\b", re.I), "'{t}' öğesinin adını değiştireceğim", "bir dosyanın adını değiştireceğim"),
    (re.compile(r"copy-item|\bcopy\b|\bcp\b", re.I), "'{t}' öğesini kopyalayacağım", "bir dosyayı kopyalayacağım"),
    (re.compile(r"new-item|\bmkdir\b|\bmd\b", re.I), "'{t}' oluşturacağım", "yeni bir dosya ya da klasör oluşturacağım"),
    # "Start-Sleep" (bekle) program başlatmak değildir: tireli PowerShell komut adları hariç.
    (re.compile(r"start-process|(?<![\w-])start(?![\w-])", re.I), "'{t}' programını başlatacağım",
     "bir program başlatacağım"),
    (re.compile(r"namespace\(\s*10\s*\)|recycle", re.I),
     "Geri Dönüşüm Kutusu'na bakacağım", "Geri Dönüşüm Kutusu'na bakacağım"),
]
_QUOTED = re.compile(r"\"([^\"]+)\"|'([^']+)'")
_PATHISH = re.compile(r"[A-Za-z]:[\\/][^\s;|\"']+|[^\s;|\"']+\.[A-Za-z0-9]{1,5}\b")


def _short(name: str, limit: int = 40) -> str:
    """Yolun yalnız son parçası (tam yol okunmaz)."""
    base = re.split(r"[\\/]", str(name or "").strip().strip("\"'"))[-1]
    return base if len(base) <= limit else base[: limit - 1] + "…"


def _ps_target(cmd: str) -> str:
    """İlk tırnaklı değer (değişken/biçim değil) ya da yol benzeri sözcük → yalnız adı."""
    for a, b in _QUOTED.findall(cmd):
        val = (a or b).strip().strip("*")
        # Kod parçası hedef adı değildir (ör. '[DllImport("user32.dll")] public static…' sesli okunuyordu).
        # Parantez kod işareti sayılmaz: "Yeni Metin Belgesi (2).txt" gerçek bir dosya adıdır.
        if val and not val.startswith(("$", "{")) and not any(ch in val for ch in "[];{}=<>"):
            return _short(val)
    m = _PATHISH.search(cmd)
    if m:
        return _short(m.group(0))
    m = re.search(r"(?:install|remove|uninstall)\s+(?:--?\w+\s+)*([\w.\-]+)", cmd, re.I)
    return _short(m.group(1)) if m else ""


# CT1 B6: dosyanın türü uzantısından (biçim işi): (uzantılar, yalın ad, belirtme hali). Dosya adı harf harf okunmaz.
_FILE_KINDS: tuple[tuple[tuple[str, ...], str, str], ...] = (
    ((".md", ".txt", ".rtf"), "not dosyası", "not dosyasını"),
    ((".docx", ".doc", ".odt", ".pdf"), "belge", "belgeyi"),
    ((".xlsx", ".xls", ".csv", ".ods"), "tablo", "tabloyu"),
    ((".py", ".js", ".ts", ".ps1", ".bat", ".cmd", ".sh", ".vbs"), "kod dosyası", "kod dosyasını"),
    ((".json", ".yaml", ".yml", ".ini", ".toml", ".cfg", ".xml"), "ayar dosyası", "ayar dosyasını"),
    ((".html", ".htm", ".css"), "web sayfası", "web sayfasını"),
)
# Bilinen klasörler (`tools/known_folders`): yönelme ("…ne") ve bulunma ("…deki") hali.
_PLACES = {"desktop": ("masaüstüne", "masaüstündeki"), "documents": ("Belgeler klasörüne", "Belgeler klasöründeki"),
           "downloads": ("İndirilenler klasörüne", "İndirilenler klasöründeki")}


def _file_kind(path: str) -> tuple[str, str]:
    ext = os.path.splitext(str(path or "").strip().strip("\"'"))[1].lower()
    return next(((yalin, belirtme) for exts, yalin, belirtme in _FILE_KINDS if ext in exts), ("dosya", "dosyayı"))


def _same_dir(a: str, b: str) -> bool:
    """İki klasör aynı mı — YOL EŞİTLİĞİ (gerçek yol + büyük/küçük harf duyarsız; CT1 (j))."""
    if not (a and b):
        return False
    try:
        a, b = os.path.realpath(a), os.path.realpath(b)
    except (OSError, ValueError):
        pass
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def _tool_path(path: str) -> str:
    """Yazma aracının kendi yol çözümü (`tools.local._resolve_path`: "masaüstü/…" önekleri, OneDrive yönlendirmesi)."""
    raw = str(path or "").strip().strip("\"'")
    try:
        from tools.local import _resolve_path

        return str(_resolve_path(raw))
    except (ImportError, OSError, ValueError):
        return raw


def _file_place(path: str) -> tuple[str, str]:
    """Dosyanın yeri insan dilinde (yönelme, bulunma): bilinen klasörse adı, değilse yalnız üst klasörün adı; tam yol
    okunmaz. Yer yoksa ("", ""). Bilinen klasör YALNIZ YOL EŞİTLİĞİYLE (Görev 7, CT1 (j)): aracın çözdüğü üst klasör
    `tools/known_folders`'ın gerçek yoluyla (OneDrive yönlendirmesi dahil) aynı olmalı — klasörün ADI yetmez
    (`D:\\X\\Desktop` masaüstü değildir)."""
    raw = str(path or "").strip().strip("\"'")
    parts = [p for p in re.split(r"[\\/]", raw) if p]
    if len(parts) < 2:
        return "", ""
    parent = os.path.dirname(_tool_path(raw).rstrip("\\/")) or "\\".join(parts[:-1])
    leaf = os.path.basename(parent.rstrip("\\/")) or parent.rstrip("\\/")
    try:
        from tools import known_folders as kf
    except ImportError:
        kf = None
    if kf is not None:
        for key, place in _PLACES.items():
            if _same_dir(parent, str(kf.known_folder(key))):
                return place
    if not leaf or leaf.endswith(":"):   # sürücü kökü ("C:") klasör adı değildir
        return "", ""
    return f"'{_short(leaf)}' klasörüne", f"'{_short(leaf)}' klasöründeki"


def _describe_file(tool_name: str, args: dict, known_only: bool = False) -> str:
    """write_file / edit_file: etki + bilinen klasörün adı + tür ("masaüstüne bir not dosyası yazacağım"). İçerik ASLA.
    `known_only`: yalnız bilinen klasörün adı (başka klasörün adı argümandan türer; model yoluna gitmez)."""
    path = str(args.get("path") or args.get("file_path") or "")
    place = _file_place(path)
    if known_only and place not in _PLACES.values():
        place = ("", "")
    (to, at), (kind, kind_acc) = place, _file_kind(path)
    if tool_name == "write_file":
        return f"{to} bir {kind} yazacağım".strip()
    return f"{at} bir {kind_acc} değiştireceğim".strip()


def _ps_action(cmd: str) -> tuple | None:
    """PowerShell komutunun `_PS_ACTIONS` eşleşmesi (ilk eşleşen) ya da None."""
    return next((a for a in _PS_ACTIONS if a[0].search(cmd)), None)


def _karar(arguments):
    """Görev 7: beynin kanala verdiği kırmızı çizgi kararı (`tool_guard.OnayIstegi.karar`) ya da None (eski yol)."""
    return getattr(arguments, "karar", None)


def _karar_metni(karar) -> tuple[str, str]:
    """(ne, neden) — yalnız `Karar.ne`/`Karar.neden` (`core.redline.describe`); `Karar.kanit` ASLA (yargıcın serbest
    metin gerekçesi olabilir; sayfa Eray'ın sorusunu yönlendiremesin)."""
    from core.redline import describe as _redline_describe

    return _redline_describe(karar)


def _tekrar(rep: float) -> str:
    """Tekrar aralığı insan dilinde (biçim işi)."""
    for birim, ad, tekil in ((1440.0, "günde", "her gün"), (60.0, "saatte", "her saat")):
        if rep % birim == 0:
            n = rep / birim
            return tekil if n == 1 else f"her {n:g} {ad} bir"
    return f"her {rep:g} dakikada bir"


def _describe_job(args: dict) -> str:
    """CT1 (f): zamanlanmış işin TÜRÜ (hatırlatma / Lucy'nin kendi yürüteceği görev) ve tekrarı insan dilinde."""
    kind = str(args.get("kind") or "reminder").strip().casefold()   # yürütücünün varsayılanı: reminder
    tur = "bir hatırlatma" if kind == "reminder" else "kendi başıma yürüteceğim bir görev"
    title = str(args.get("title") or "").strip()
    ad = f": '{title if len(title) <= 40 else title[:39] + '…'}'" if title else ""
    try:
        rep = float(args.get("repeat_minutes") or 0)
    except (TypeError, ValueError):
        return f"{tur} kuracağım{ad} — tekrarı anlaşılamadı"
    if rep <= 0:
        return f"{tur} kuracağım{ad} — bir kez"
    return f"{tur} kuracağım{ad} — {_tekrar(rep)} tekrarlanacak"


def describe(tool_name: str, arguments: dict | None = None) -> str:
    """Onay gereken işin insan dilinde etkisi + hedefin adı (ham komut/tam yol değil). Dosya yazma/değiştirmede
    bilinen klasörün adı + dosyanın türü; dosya adı ve içerik girmez (CT1 B6). Görev 7: karar varsa `Karar.ne`."""
    k = _karar(arguments)
    if k is not None:
        return _karar_metni(k)[0]
    args = arguments if isinstance(arguments, dict) else {}
    if tool_name in ("write_file", "edit_file"):
        return _describe_file(tool_name, args)
    if tool_name == "schedule_job":
        return _describe_job(args)
    if tool_name == "run_powershell":
        cmd = str(args.get("command") or "")
        t = _ps_target(cmd)
        pos = re.search(r"setcursorpos\(\s*(-?\d+)\s*,\s*(-?\d+)\s*\)", cmd, re.I)
        if pos:   # fare tıklaması: hedef, ekrandaki yerin insan dilindeki adı
            t = "ekranın üst kısmına" if int(pos.group(2)) < 120 else "ekranda bir yere"
        act = _ps_action(cmd)
        if act is not None:
            _rx, with_t, without_t = act
            return "PowerShell komutuyla " + (with_t.format(t=t) if t and "{t}" in with_t else without_t)
        return "bilgisayarda bir PowerShell komutu çalıştıracağım" + (f" ('{t}' ile ilgili)" if t else "")
    effect = _EFFECT.get(str(tool_name), f"{str(tool_name).replace('_', ' ')} aracını çalıştıracağım")
    target = ""
    for key in ("path", "file_path", "title", "url", "text"):
        val = str(args.get(key) or "").strip()
        if val:
            if key in ("path", "file_path"):
                target = _short(val)
            elif key == "url":
                target = re.sub(r"^\w+://(www\.)?", "", val).split("/")[0]
            else:
                target = val if len(val) <= 40 else val[:39] + "…"
            break
    return effect + (f": '{target}'" if target else "")


def _cap(text: str) -> str:
    t = str(text or "")
    return ("İ" if t[:1] == "i" else t[:1].upper()) + t[1:]


# CT1 B6 + final dalga (denetçi I1, C1, I-A): Lucy YALNIZ iki geri alınabilir, salt yerel işi kendi sözüyle sorar:
# (a) BİLİNEN bir klasöre (masaüstü, Belgeler, İndirilenler) sıradan dosya yazma/değiştirme (çalıştırılabilir ya da
# otomatik başlayan yer değil); (b) tekrarsız hatırlatma kurma. Geri kalan her şey KESİN soruyla sorulur — etki + hedef
# (+ dosyada onayın asıl nedeni) olduğu gibi: HER PowerShell komutu (bakma deseni silmeyi/geri getirmeyi örtemez),
# bilinmeyen klasöre yazma, otonom görev ya da tekrarlayan iş kurma, kalıcı silme, bellek silme, zorla kapatma,
# kaldırma/kurma, tıklama ve tuş, arka planda kod, tarayıcıda/ekranda yazma-tıklama, tanınmayan araç. Bilinçli onay
# olasılığa bırakılmaz. Sınıf yapısal: aracın adı, argümanları ve beynin onay kuralının dosya ölçütü (`core/brain_policy`).


def _file_risk(path: str) -> str:
    """Dosya yazma/değiştirmenin onay nedeni (beynin onay kuralıyla aynı kaynak: `core/brain_policy`) ya da ""."""
    from core.brain_policy import AUTOSTART_PATH_PARTS, EXECUTABLE_EXTS

    p = str(path or "").casefold().replace("/", "\\")
    if any(part in p for part in AUTOSTART_PATH_PARTS):
        return "bu, bilgisayar açılınca kendiliğinden çalışan bir yer"
    if p.endswith(EXECUTABLE_EXTS):
        return "bu dosya çalıştırılabilir"
    return ""


def _needs_exact_question(tool_name: str, arguments: dict | None = None) -> bool:
    """Onay sorusu kesin (deterministik) mi olmalı? Yalnız geri alınabilir, salt yerel işler Lucy'nin kendi sözüyle."""
    args = arguments if isinstance(arguments, dict) else {}
    if tool_name in ("write_file", "edit_file"):
        path = str(args.get("path") or args.get("file_path") or "")
        return bool(_file_risk(path)) or _file_place(path) not in _PLACES.values()
    if tool_name == "schedule_job":
        kind = str(args.get("kind") or "reminder").strip().casefold()   # yürütücünün varsayılanı: reminder
        try:
            repeat = float(args.get("repeat_minutes") or 0)
        except (TypeError, ValueError):
            return True   # anlaşılmayan tekrar → kesin
        return kind != "reminder" or repeat != 0
    return True


def _effect_only(tool_name: str, arguments: dict | None = None) -> str:
    """Model yolunun olay metni: işin etkisi + (dosyada) yalnız BİLİNEN klasörün adı. Argümandan türeyen hedef adı
    (dosya/klasör adı, başlık, komut parçası) modele gitmez."""
    args = arguments if isinstance(arguments, dict) else {}
    if tool_name in ("write_file", "edit_file"):
        return _describe_file(tool_name, args, known_only=True)
    return _EFFECT.get(str(tool_name), f"{str(tool_name).replace('_', ' ')} aracını çalıştıracağım")


def question(tool_name: str, arguments: dict | None = None, request: str = "") -> str:
    """Onay sorusu (CT1 B6). Geri alınabilir yerel işte Lucy'nin kendi kısa sözü (tek Lucy sesi): modele giden olayda
    yalnız Eray'ın isteği + işin etkisi + bilinen klasörün adı (ham kod, yol, dosya adı/içerik YOK; G-SEC ölçüt a).
    Model susarsa, bitti derse ya da yoksa tek yedek: işin kendisi + "olur mu?" (bilgi taşır, ADR-048). Geri alınamaz /
    yıkıcı işte soru KESİN: etki + hedef + "Onaylıyor musun?" (`_needs_exact_question`). Görev 7 (karar
    varsa): yalnız çizgi işi sorulur → her zaman kısa ve kesin, `Karar.ne`'den (model çağrısı yok)."""
    ne = describe(tool_name, arguments)
    if _karar(arguments) is not None:
        return f"{_cap(ne)}. Onaylıyor musun?"
    if _needs_exact_question(tool_name, arguments):
        args = arguments if isinstance(arguments, dict) else {}
        sebep = _file_risk(str(args.get("path") or args.get("file_path") or "")) \
            if tool_name in ("write_file", "edit_file") else ""
        return f"{_cap(ne)}{f'; {sebep}' if sebep else ''}. Onaylıyor musun?"
    yedek = f"{_cap(ne)}, olur mu?"
    try:
        from core.live_voice import generate_live_reaction
    except ImportError:
        return yedek
    istek = " ".join(str(request or "").split())[:200] or "bilinmiyor"
    soz = generate_live_reaction(
        f"Eray'ın isteği: «{istek}». Bunu yapmak için şunu yapacaksın: {_effect_only(tool_name, arguments)}. Onayını "
        "kendi sözünle çok kısa sor; dosya yolunu, içeriği ya da komutu okuma.", fallback=yedek, forbid_done=True)
    return soz or yedek


def console_detail(tool_name: str, arguments: dict | None = None) -> str:
    """Yazılı mod konsol onay satırı (CT1 B6): önce işin insan dilindeki hali, sonra argümanlar. Yalnız dosya içeriği
    (`content`) uzunluğuyla gösterilir; komut ve yol TAM yazılır (Eray e/H'yi gördüğü komuta verir)."""
    args = arguments if isinstance(arguments, dict) else {}
    parts = [f"content=<{len(str(v))} karakter>" if k == "content" else f"{k}={v}" for k, v in args.items()]
    return describe(tool_name, args) + (f" ({'; '.join(parts)})" if parts else "")


def why(tool_name: str, arguments: dict | None = None) -> str:
    """Bu iş neden onay istiyor — Eray "ne için lazım?" diye sorarsa Lucy'nin açıklamasına giren gerçek neden. Görev 7:
    karar varsa `Karar.neden` (gerçek gerekçe çizginin kendisidir)."""
    k = _karar(arguments)
    if k is not None:
        return _karar_metni(k)[1]
    if tool_name == "run_powershell":
        return ("PowerShell komutu bilgisayarda değişiklik yapabildiği için yalnız okuma yapan komutları sormadan "
                "çalıştırıyorum; bu komut okumanın ötesine geçiyor")
    if tool_name in ("write_file", "edit_file"):
        args = arguments if isinstance(arguments, dict) else {}
        risk = _file_risk(str(args.get("path") or args.get("file_path") or ""))
        if risk:
            return risk
        # Riskli olmayan dosyada onay yalnız güvenilmeyen içerik okunduktan sonra istenir (`core/brain_policy`
        # RISKY_AFTER_UNTRUSTED): gerçek gerekçe budur (yalnız metin; onay kararı değişmez).
        eylem = "dosyaya yazmadan" if tool_name == "write_file" else "dosyayı değiştirmeden"
        return f"az önce dış bir kaynak okudum; okuduğum bir şey beni yönlendirmiş olmasın diye {eylem} önce soruyorum"
    return "bu iş bilgisayarda kalıcı bir değişiklik yapabilir"


def _explain_default(ctx: dict) -> str:
    """Lucy, Eray'ın onayla ilgili sorusunu kendi sözüyle cevaplar ve yeniden sorar (hazır cümle yok)."""
    try:
        from core.live_voice import generate_live_reaction

        return generate_live_reaction(
            f"Eray'a şu iş için onay sordun: {ctx['ne']}. Eray'ın isteği: {ctx.get('istek') or 'bilinmiyor'}. "
            f"Neden onay gerekiyor: {ctx['neden']}. Eray şunu dedi: «{ctx['soz']}» (anlamı: {ctx['anlam']}). "
            "Sorusunu kendi sözünle, kısa ve dürüst cevapla; sonunda bu işi yapıp yapmamanı tekrar sor.",
            fallback=ctx["soru"])
    except ImportError:
        return ctx["soru"]


def _speak(speaker, text: str) -> None:
    """CT1 B4 I4: soru/açıklama BEKLEMEDEN söylenir; dinleme (`_listen_reply`) söz sürerken de açıktır — Eray soruyu
    bitirmeden cevap verebilir ya da araya girip susturabilir (eskiden block=True: soru kesilemiyordu)."""
    if text:
        try:
            import jarvis_bridge
            jarvis_bridge.send_chat("assistant", text)
        except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
            _swallowed()
    if speaker is None or not text:
        return
    try:
        speaker.speak(text, block=False, living=False)   # the question is never revised mid-line (canli_soz)
    except Exception:  # noqa: BLE001 — ses düşse de onay kararı güvenli kalır (iş yapılmaz)
        _swallowed()


# Lucy'nin sorusu sürerken dinleme kısa yoklamalarla döner; soru bitince cevap için tam bekleme (mühendislik).
_REPLY_POLL_SEC = 0.5
_REPLY_TIMEOUT_SEC = 12
_SPEECH_GUARD_SEC = 90.0   # kaçak sigortası: konuşma bayrağı takılırsa dinleme sonsuza dek yoklamasın


def _pop_remote(since: float = 0.0) -> str:
    """The next queued typed command as THE ANSWER to the open red-line question (6m, F1b/c). Typed text counts as an
    answer only when it was typed into Lucy's OWN window — the message proved the per-process secret only that window holds
    (`core/local_session`; the queue item's `qt` flag) — and only when it arrived AFTER the question was asked (`since` =
    the moment of the ask; text queued before it is ordinary chat for the normal turn flow, never this question's answer).
    Everything else — the browser /pc page, the phone, the dev driver, anything holding just the API token — stays in the
    queue (put back in order, not lost) as an ordinary request. No `since` = no typed answer (the caller must always pass
    it). His voice is the other channel (`_listen_reply`'s microphone listening)."""
    if not since:
        return ""

    def accept(it) -> bool:
        return it.get("qt") is True and not it.get("remote") and float(it.get("at") or 0.0) >= since

    try:
        from perception import remote_input
        return str(remote_input.pop_remote_command(accept=accept) or "").strip()
    except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
        return ""


def _listen_reply(speaker, listener, since: float = 0.0) -> tuple[str, str | None]:
    """Onay cevabını dinler → (söz, duyma ipucu). Lucy soruyu söylerken barge-in açık (kısma ipucu + tetikte kesme;
    ADR-043: kelime yok); cevap zaman aşımı soru BİTTİKTEN sonra sayılır. Barge yeteneği olmayan konuşmacıda eski tek
    dinleme. İpucu: dinleyicinin o söz için bıraktığı `last_hearing_hint` (ör. "yankı olabilir … örtüşme %40"; CT1
    final) — Anlama'ya gider, kararı model verir."""
    from voice.listener import barge_listen_kwargs

    def _heard(reply):
        text = str(reply or "").strip()
        return text, (getattr(listener, "last_hearing_hint", None) or None) if text else None

    r = _pop_remote(since)
    if r:
        return r, None

    kw = barge_listen_kwargs(speaker, listener)
    if kw:
        guard = time.monotonic() + _SPEECH_GUARD_SEC
        while kw["is_speaking_fn"]() and time.monotonic() < guard:
            r = _pop_remote(since)
            if r:
                return r, None
            reply = listener.listen_once(timeout=_REPLY_POLL_SEC, silence_duration=0.95, smart_endpoint=False, **kw)
            if reply:
                return _heard(reply)
        deadline = time.monotonic() + _REPLY_TIMEOUT_SEC
        while time.monotonic() < deadline:
            r = _pop_remote(since)
            if r:
                return r, None
            slice_t = min(_REPLY_POLL_SEC, max(0.05, deadline - time.monotonic()))
            reply = listener.listen_once(timeout=slice_t, silence_duration=0.95, smart_endpoint=False, **kw)
            if reply:
                return _heard(reply)
        return "", None
    return _heard(listener.listen_once(timeout=_REPLY_TIMEOUT_SEC, silence_duration=0.95, smart_endpoint=False, **kw))


# ---------------------------------------------------------------- 6j: the red-line question on Eray's phone
# He is away from the PC but reachable on the phone: the SAME question (same text, `Karar.ne`/`neden`) goes to the phone
# page; his answer is typed there and understood like a spoken one (same `understand_fn` + `consent_for` + independent
# verifier: no second understanding path). The answer is bound to this one ask (`core.mind.pending`: id + content
# digest, single use, dead with the question) and arrives only through the authenticated route (`server`); typed text in
# the ordinary chat box is NOT an answer here. No reply in time / no phone / backup brain: the work stays deferred.
_PHONE_WAIT_SEC = 240.0   # engineering: how long one ask waits for the phone; nothing proceeds when it runs out
_PHONE_POLL_SEC = 0.5
_TELEFON_YOK = ("Eray telefondan da ulaşılamıyor ya da beyin şu an yedek modelde; kırmızı çizgi işi yedek modelle "
                "sorulup onaylanmaz. Soru sorulmadı, iş yapılmadı; Eray dönünce sorulacak.")
_TELEFON_SESSIZ = "Eray'a telefondan soruldu ama cevap gelmedi; iş yapılmadı, Eray dönünce yeniden sorulacak."
_TELEFON_YEDEK = ("Eray telefondan cevap verdi ama beyin şu an yedek modelde; kırmızı çizgi işi yedek modelle "
                  "onaylanmaz. İş yapılmadı; Eray dönünce sorulacak.")


def _beyin_yedekte() -> bool:
    try:
        from core import brain_fallback

        return bool(brain_fallback.state().get("active"))
    except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError, KeyError):
        return True   # cannot tell: treat as backup, a red-line approval is never carried on a guess


def telefon_hazir() -> bool:
    """A red-line question can be asked on the phone right now: Eray is reachable there (`presence.remote_reachable`)
    and the brain is on its main model (a backup model never carries a red-line approval, slice 6a)."""
    try:
        from core import config, presence

        if not config.get("redline.phone_ask"):   # 6l: the one switch (default off = the pre-6j deferral, exactly)
            return False
        return bool(presence.remote_reachable()) and not _beyin_yedekte()
    except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError, KeyError):
        return False


def _telefon_cevabi(q, soru: str, speaker, listener) -> tuple[str, str | None, bool]:
    """Arm this round's phone ask (fresh digest, pages told) and wait for the bound answer. Returns (söz, ipucu,
    hala_telefonda): `hala_telefonda` False = Eray is back at the PC (or the emergency stop is on): the round was (or
    is) the PC's, the usual listening, typed chat included."""
    from core.mind import pending
    from soul import safety_shield

    pending.arm_remote(q.id, soru, ttl_sec=_PHONE_WAIT_SEC)
    end = time.monotonic() + _PHONE_WAIT_SEC
    while time.monotonic() < end:
        said = pending.wait_remote(q.id, _PHONE_POLL_SEC)
        if said:
            return said, None, True   # (`pending.STOP` = his stop on the phone ended the wait; `converse` reads it)
        cur = pending.get(q.id)
        if cur is None or cur.status != "acik":
            return "", None, True   # closed from elsewhere: nothing to wait for
        if safety_shield.is_killed():
            return "", None, False
        try:
            from core import presence

            back = not presence.is_away()
        except ImportError:
            back = False
        if back:
            # 6l: from this moment the PC conversation: phone chat typed during the wait is not an answer (see `_pop_remote`)
            r, hint = _listen_reply(speaker, listener, since=time.time())
            return r, hint, False
    return "", None, True


def _silme_ogren(arguments, soru_id: str, anlam, onay: bool) -> None:
    """Judged deletion: Eray's answer to a PERMANENT-delete question becomes (or reinforces / weakens) an izlenim with
    evidence (`core.redline.silme.cevaptan_ogren`; ADR-044). The meaning is the understanding layer's structured answer
    (approved by `consent_for` + the verifier / refused with no condition, question or permission quote) — never his
    words. Learning never changes this decision, so any failure is swallowed."""
    karar = _karar(arguments)
    if karar is None:
        return
    try:
        from core.redline import silme

        silme.cevaptan_ogren(karar, soru_id, anlam, onay)
    except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        _swallowed()   # learning never changes the approval decision


def converse(speaker, listener, tool_name: str, arguments: dict | None = None, *, prefix: str = "",
             request: str = "", understand_fn=None, explain_fn=None, verify_fn=None,
             question_fn=None) -> ApprovalResult:
    """Onay konuşması. İş yalnız Eray'ın sözündeki KANITLA ve bağımsız denetçinin de onayıyla yapılır; diğer her
    durumda karar Lucy'ye/modele döner. Lucy'nin gerçekten sorduğu söz bekleyen soruya yazılır (`lucy_sozu`): anlama
    ve onay denetçisi cevabı o soruya göre okur. `question_fn` (test kolaylığı): soruyu üreten işlev."""
    from core.mind import pending

    if understand_fn is None:
        from core.understanding import understand as understand_fn
    if verify_fn is None:
        from core.understanding import verify_consent as verify_fn
    explain_fn = explain_fn or _explain_default
    tel = str(getattr(arguments, "kanal", "") or "") == "telefon"   # 6j: the brain chose to ask on the phone
    if tel and not telefon_hazir():
        return ApprovalResult(False, _TELEFON_YOK, deferred=True)   # not asked at all: stays deferred
    ne = describe(tool_name, arguments)
    soru = (question_fn or question)(tool_name, arguments, request)
    asked_at = time.time()   # 6m: typed text queued before this moment is never this question's answer (`_pop_remote`)
    q = pending.open("onay", ne, details={"tool": str(tool_name), "neden": why(tool_name, arguments),
                                          "istek": str(request or "")[:200], "lucy_sozu": str(soru or "")[:300],
                                          "soru_tam": str(soru or "")},
                     **({"ttl_sec": _PHONE_WAIT_SEC} if tel else {}))
    _speak(speaker, f"{prefix}{soru}")
    changes: tuple = ()   # konuşma boyunca anlaşılan davranış değişiklikleri ("sus, ne için lazım?" kaybolmasın)
    extra: tuple = ()     # CT1 B6: yeni hedef taşıyan cevaplar (onay da ret de olsa koşan turun eki olur)
    ek_anlam = None       # Adım 4 Görev 8: son ekin anlamı (aileleri koşan turun kapsamına girer)
    for _round in range(MAX_ROUNDS):
        reply, ipucu = "", None
        try:
            if tel:
                reply, ipucu, tel = _telefon_cevabi(q, str(soru or ""), speaker, listener)
            else:
                reply, ipucu = _listen_reply(speaker, listener, since=asked_at)
        except Exception:  # noqa: BLE001 — dinleme hatası = cevap yok = iş yapılmaz
            _swallowed()
        if not reply:
            pending.resolve(q.id, "cevap yok")
            if tel:   # 6j: the phone ask got no answer: the work stays deferred, it is not refused
                return ApprovalResult(False, _TELEFON_SESSIZ, extra=extra, anlam=ek_anlam, deferred=True)
            return ApprovalResult(False, "Eray cevap vermedi; iş yapılmadı.", extra=extra, anlam=ek_anlam)
        if tel and reply == pending.STOP:   # 6l: his stop on the phone: the wait ends, the job is not run, the task stops
            pending.resolve(q.id, "durduruldu")
            return ApprovalResult(False, "Eray telefondan durdurdu; iş yapılmadı, görev durduruldu, başka araç deneme.",
                                  stop=True, extra=extra, anlam=ek_anlam)
        if tel and _beyin_yedekte():   # 6j: the brain fell back while he answered: no red-line approval on a backup model
            pending.resolve(q.id, "yedek beyin")
            return ApprovalResult(False, _TELEFON_YEDEK, extra=extra, anlam=ek_anlam, deferred=True)
        # CT1 final: dinleyicinin duyma ipucu (yankı olabilir + örtüşme) Anlama'ya ve onay denetçisine bağlam olarak
        # gider; ipucu yoksa hiç geçirilmez (karar modelde, ADR-043).
        duyma = {"hints": {"duyma": ipucu}} if ipucu else {}
        anlam = understand_fn(reply, source="telefon" if tel else "voice", pending=[q], **duyma)
        if anlam is None:
            pending.resolve(q.id, "anlaşılamadı")
            return ApprovalResult(False, f"Eray'ın cevabı anlaşılamadı («{reply}»); iş yapılmadı. Gerekirse ona sor.",
                                  extra=extra, anlam=ek_anlam)
        changes += tuple(c for c in anlam.changes() if c not in changes)
        if any(c.tur in ("durdur", "vazgec") for c in changes):
            # "dur dur, hepsini bırak": iş yapılmaz VE görev durur (eskiden "planı değiştir" denip döngü sürüyordu).
            # Durdurma/vazgeç kazanır: cevapta hedef olsa da ek yok (Review Focus 2); yeni hedef varsa söz sonraki tur.
            pending.resolve(q.id, "durduruldu")
            yeni = reply if anlam.kime == "lucy" and anlam.hedefler else ""
            return ApprovalResult(False, f"Eray'ın sözü: «{reply}». Anlamı: {anlam.anlam}. Eray görevi durdurdu; "
                                         "görev durduruldu, başka araç deneme.", stop=True, changes=changes, reply=reply,
                                  next_text=yeni, anlam=anlam)
        if anlam.kime == "lucy" and anlam.hedefler and reply not in extra:
            extra += (reply,)   # karar Anlama'dan (yapısal alan); söz kelimeyle bölünmez, tamamı ek olur
            ek_anlam = anlam
        ok, neden = anlam.consent_for(q.id, reply)
        if ok and verify_fn(reply, q, **duyma):
            pending.resolve(q.id, "onay")
            if not tel:   # 6j: a phone answer never teaches Lucy to stop asking (learning stays on the PC conversation)
                _silme_ogren(arguments, q.id, anlam, True)
            return ApprovalResult(True, f"Eray onay verdi ({neden}).", changes=changes, reply=reply, extra=extra,
                                  anlam=ek_anlam)
        if ok:   # anlama "izin" dedi ama bağımsız denetçi katılmadı → emin değiliz: Lucy yeniden sorar, iş yapılmaz
            _speak(speaker, explain_fn({"ne": ne, "neden": why(tool_name, arguments), "istek": request, "soz": reply,
                                        "anlam": f"{anlam.anlam} (Lucy bu cevaptan emin olamadı)", "soru": soru}))
            continue
        cevap = anlam.answer(q.id)
        if cevap is not None and cevap.sorusu and not cevap.istenen_degisiklik:
            _speak(speaker, explain_fn({"ne": ne, "neden": why(tool_name, arguments), "istek": request, "soz": reply,
                                        "anlam": anlam.anlam, "soru": soru}))
            continue
        pending.resolve(q.id, "yapılmadı")
        if not tel:
            _silme_ogren(arguments, q.id, anlam, False)
        ek = f" İstediği değişiklik: {cevap.istenen_degisiklik}." if cevap is not None and cevap.istenen_degisiklik else ""
        return ApprovalResult(False, f"Eray'ın sözü: «{reply}». Anlamı: {anlam.anlam}.{ek} Bu haliyle yapılmadı; "
                                     "Eray'ın istediğine göre planı değiştir ya da ona sor.", changes=changes, reply=reply,
                              extra=extra, anlam=ek_anlam)
    pending.resolve(q.id, "sonuçlanmadı")
    return ApprovalResult(False, "Onay konuşması sonuçlanmadı; iş yapılmadı.", changes=changes, reply=reply,
                          extra=extra, anlam=ek_anlam)


def _approval_followup(result, cancel_event=None):
    """Onay cevabının anlamı: davranış değişiklikleri (ör. "sus") uygulanır; durdurma/vazgeçme görevi gerçekten keser
    (`cancel_event`). Görev durduysa True."""
    from soul import self_control
    for ch in getattr(result, "changes", ()) or ():
        if ch.tur in ("durdur", "vazgec"):
            continue   # görevi durdurmak cancel_event'in işi; vazgeç eski bir işi kapatmasın
        try:
            self_control.apply_change(ch, getattr(result, "reply", ""))
        except Exception:  # noqa: BLE001 — değişiklik uygulanamazsa onay kararı yine geçerli
            _swallowed()
    if getattr(result, "stop", False) and cancel_event is not None:
        cancel_event.set()
        return True
    return False
