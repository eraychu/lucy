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


def question(tool_name: str, arguments: dict | None = None) -> str:
    """Aracın adı + etkisi + kısa hedef (G-SEC ölçüt a)."""
    args = arguments if isinstance(arguments, dict) else {}
    effect = _EFFECT.get(str(tool_name), f"{tool_name} aracını çalıştıracağım")
    target = ""
    for key in ("path", "file_path", "command", "title", "url", "text"):
        val = str(args.get(key) or "").strip()
        if val:
            target = val if len(val) <= 70 else val[:67] + "…"
            break
    tail = f" Hedef: {target}." if target else ""
    return f"Onay lazım: {effect} ({tool_name}).{tail} Onaylıyor musun?"
