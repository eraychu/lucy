"""Onay ayrıştırıcı + onay sorusu — G-SEC kapanış ölçütü (a) (ADR-013).

Eski ayrıştırıcı alt dize arıyordu: "onaylıyorum" içinde "onayla" yok → RET sayıldı (canlı test 2026-11-18:
Eray "Onaylıyorum" dedi, Lucy "İptal ettin" dedi); "yapma" içinde "yap", "devam etme" içinde "devam" var →
ONAY sayılıyordu (güvenlik açığı). Kurallar:

1. Ret sözcüğü her zaman kazanır (olumsuzluk eki dahil: yapma, etme, onaylamıyorum, istemiyorum).
2. Onay yalnız açık olumlu sözcükle (sözcük başı eşleşme).
3. Belirsiz / boş / zaman aşımı = RET.
4. Soru aracın adını ve etkisini söyler.
"""
from __future__ import annotations

import re

_W = r"(?<![0-9a-zçğıöşüâîû])"

_NO_RE = re.compile(
    _W + r"(hay[ıi]r|yok|iptal|vazge[çc]|dur\b|durdur|bo[şs]ver|olmaz|sak[ıi]n|"
    r"yapma|etme|onaylam|istem|kabul etm|devam etme|ge[çc]me|bekle)", re.IGNORECASE)
_YES_RE = re.compile(
    _W + r"(evet|onay|tamam|olur|yap|devam|kabul|aynen|tabii|tabi\b|peki|he\b|hee|elbette|ok\b|okey)",
    re.IGNORECASE)


def _norm(text: str) -> str:
    return " ".join(str(text or "").replace("İ", "i").replace("I", "ı").casefold().split())


def parse(reply: str) -> bool:
    """True yalnız açık onayda. Ret, belirsizlik, boşluk → False."""
    t = _norm(reply)
    if not t:
        return False
    if _NO_RE.search(t):
        return False
    return bool(_YES_RE.search(t))


_EFFECT = {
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
# (desen, hedefli kalıp, hedefsiz kalıp) — ilk eşleşen kazanır.
_PS_ACTIONS: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"namespace\(\s*10\s*\).*(movehere|invokeverb|undelete|restore)|restore-recyclebin", re.I | re.S),
     "Geri Dönüşüm Kutusu'ndaki '{t}' öğesini geri getireceğim", "Geri Dönüşüm Kutusu'ndan bir öğeyi geri getireceğim"),
    (re.compile(r"namespace\(\s*10\s*\)|recycle", re.I),
     "Geri Dönüşüm Kutusu'na bakacağım", "Geri Dönüşüm Kutusu'na bakacağım"),
    (re.compile(r"remove-item|\b(rm|del|erase|rmdir|rd)\b|clear-recyclebin", re.I),
     "'{t}' öğesini KALICI olarak sileceğim; geri alınamaz", "bir şeyi KALICI olarak sileceğim; geri alınamaz"),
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
    (re.compile(r"move-item|\bmove\b|\bmv\b", re.I), "'{t}' öğesini başka yere taşıyacağım", "bir dosyayı taşıyacağım"),
    (re.compile(r"rename-item|\bren\b", re.I), "'{t}' öğesinin adını değiştireceğim", "bir dosyanın adını değiştireceğim"),
    (re.compile(r"copy-item|\bcopy\b|\bcp\b", re.I), "'{t}' öğesini kopyalayacağım", "bir dosyayı kopyalayacağım"),
    (re.compile(r"new-item|\bmkdir\b|\bmd\b", re.I), "'{t}' oluşturacağım", "yeni bir dosya ya da klasör oluşturacağım"),
    (re.compile(r"start-process|\bstart\b", re.I), "'{t}' programını başlatacağım", "bir program başlatacağım"),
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
        if val and not val.startswith(("$", "{")):
            return _short(val)
    m = _PATHISH.search(cmd)
    if m:
        return _short(m.group(0))
    m = re.search(r"(?:install|remove|uninstall)\s+(?:--?\w+\s+)*([\w.\-]+)", cmd, re.I)
    return _short(m.group(1)) if m else ""


def describe(tool_name: str, arguments: dict | None = None) -> str:
    """Onay gereken işin insan dilinde etkisi + hedefin adı (ham komut/tam yol değil)."""
    args = arguments if isinstance(arguments, dict) else {}
    if tool_name == "run_powershell":
        cmd = str(args.get("command") or "")
        t = _ps_target(cmd)
        for rx, with_t, without_t in _PS_ACTIONS:
            if rx.search(cmd):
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


def question(tool_name: str, arguments: dict | None = None) -> str:
    """Aracın (insan dilinde) adı + etkisi + hedefin adı (G-SEC ölçüt a). Sesli okunur: ham kod ve tam yol YOK."""
    return f"Onay lazım: {describe(tool_name, arguments)}. Onaylıyor musun?"
