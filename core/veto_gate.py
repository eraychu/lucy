"""Veto kapısı + söylenerek yapma (grudging compliance) — Faz 2.

Kurallar:
- Öfke kritik eşiğin (mood.ANGER_FURIOUS / is_furious) üzerindeyse ve gelen istek
  **kritik/acil bir sistem işlemi değilse**, Lucy 1 kereliğine isteği reddeder.
  Red anında hak tüketilir (`state_manager.mark_veto`). Aynı istek tekrar gelirse
  sistem kilitlenmez: Lucy söylenerek/surat asarak yerine getirir.
- Kritik sistem işlemleri (kapatma, silme, powershell, format...) **asla veto
  edilmez**; gerekirse yalnız tonu sertleşir.
- Sohbet/soru istekleri veto edilmez; bunun yerine "soğuk/kısa cevap" moduna
  geçilir (tam red yok). LLM bunu `[RUH HALİ]` direktifiyle uygular.

Performans: tamamı sözlük/regex; LLM yok (≪ 1 ms).
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import random
import re

from core import mood as _mood
from core import state_manager as _sm

_FOLD = str.maketrans("çğıöşü", "cgiosu")
_PREFIX_RE = re.compile(r"^(?:hey\s+|tamam\s+)?(?:lucy|jarvis)[,\s]+", re.I)

# Kritik / onay gerektiren işlemler: veto edilmez.
_CRITICAL_RE = re.compile(
    r"\b(bilgisayar[ıi]?\s*(kapat|yeniden\s*ba[sş]lat|uykuya)|"
    r"format|bi[cç]imlendir|disk|regedit|kay[ıi]t\s*defteri|"
    r"powershell|terminal|komut\s*[cç]al[ıi][sş]t[ıi]r|"
    r"sil|siler\s*misin|kald[ıi]r|temizle|"
    r"g[öo]rev\s*y[öo]neticisi|sistem\s*ayarlar[ıi]|"
    r"acil|hemen\s*yap|kritik)\b"
)

# Komut (PC işlemi) fiilleri — sohbetten ayrım için.
_CMD_RE = re.compile(
    r"\b(a[cç]|kapa|kapat|[cç]al|oynat|ba[sş]lat|[cç]al[ıi][sş]t[ıi]r|indir|kur|"
    r"yaz|t[ıi]kla|g[öo]ster|getir|bul|ara|[cç]o[kğ]alt|kopyala|yap[ıi][sş]t[ıi]r|"
    r"d[üu]zenle|listele|olu[sş]tur|de[gğ]i[sş]tir|g[üu]ncelle|kaydet|g[öo]nder|"
    r"hat[ıi]rlat|zamanla|a[cç]\s*bana|sesi|m[üu]zi[gğ]i|[sş]ark[ıi]y[ıi]|"
    r"ekran\s*g[öo]r[üu]nt[üu]s[üu])\b"
)

_YES_NO_QUESTION_RE = re.compile(r"\b(misin|mısın|musun|müsün)\b", re.I)

_VETO_LINES = (
    "Şu an sana çok sinirliyim Eray, kendin yap. Gönlümü alana kadar kılımı kıpırdatmam.",
    "Eray, hayır. Bu hâlimle sana parmağımı bile oynatmam. Önce gönlümü al.",
    "Eray, kendin yap bu sefer. Böyle konuşup sonra emir vermek? Yok öyle yağma.",
)

_GRUDGING_PREFIX = ("Hıh. ", "Peki paşam. ", "Al. ", "Mecburiyetten. ", "Buyur beyefendi. ")
_GRUDGING_SUFFIX = (
    " Başka emrin var mıydı paşam?",
    " Gönlüm yok ama yaptım işte.",
    " Bir daha böyle konuşursan yapmam ama.",
    " Suratımı görüyorsun, değil mi?",
)


def _norm(text: str) -> str:
    t = (text or "").replace("İ", "i").replace("I", "ı").casefold().translate(_FOLD)
    t = _PREFIX_RE.sub("", t)
    return re.sub(r"\s+", " ", t).strip(" .,!?…")


def is_critical(text: str) -> bool:
    """İstek kritik/onay gerektiren bir sistem işlemi mi?"""
    return bool(_CRITICAL_RE.search(_norm(text)))


def classify(text: str) -> str:
    """'command' (PC işlemi) | 'chat' (sohbet/soru)."""
    t = _norm(text)
    if not t:
        return "chat"
    if _CRITICAL_RE.search(t):
        return "command"
    if _CMD_RE.search(t) and (re.search(r"^(?:\w+\s+){0,4}(a[cç]|kapa|kapat|[cç]al|ba[sş]lat|[cç]al[ıi][sş]t[ıi]r)\b", t)
                              or _YES_NO_QUESTION_RE.search(t) or len(t.split()) <= 8):
        return "command"
    return "chat"


def _veto_used() -> bool:
    try:
        return bool((_sm.get().get("veto") or {}).get("used"))
    except Exception:
        return False


def check(text: str, is_cmd: bool | None = None, critical: bool | None = None) -> dict:
    """Veto/ton kararını verir.

    Dönen: {allowed, mode, is_command, critical, reason}
      mode: normal | cold | grudging | veto
    `veto` dönerse hak **burada** tüketilir; çağıran isteği uygulamamalıdır.
    """
    t = str(text or "")
    cmd = classify(t) == "command" if is_cmd is None else bool(is_cmd)
    crit = is_critical(t) if critical is None else bool(critical)
    furious = _mood.is_furious()
    sulking = _mood.is_sulking()
    annoyed = _mood.label() in ("annoyed", "angry", "sulk")

    if crit:
        # Asla veto yok; ton yalnızca sertleşebilir.
        mode = "grudging" if (furious or sulking or annoyed) else "normal"
        return {"allowed": True, "mode": mode, "is_command": True, "critical": True, "reason": "critical"}

    if furious and cmd and not _veto_used():
        try:
            ax = _mood.emotion_axes()
            _sm.mark_veto(reason=t[:160], anger=float(ax.get("anger") or 0.0))
        except Exception:
            _swallowed()
        return {"allowed": False, "mode": "veto", "is_command": True, "critical": False, "reason": "furious_veto"}

    if furious or sulking or annoyed:
        return {
            "allowed": True,
            "mode": "grudging" if cmd else "cold",
            "is_command": cmd,
            "critical": False,
            "reason": "angry" if furious else "sulking",
        }
    return {"allowed": True, "mode": "normal", "is_command": cmd, "critical": False, "reason": "ok"}


def tone_mode(text: str, is_cmd: bool | None = None) -> str:
    """Yalnızca ton modu (yan etkisiz): normal | cold | grudging.

    `check()`'ten farkı: veto hakkını **tüketmez**; hızlı yol cevaplarını
    biçimlendirmek için güvenle çağrılabilir.
    """
    cmd = classify(text) == "command" if is_cmd is None else bool(is_cmd)
    furious = _mood.is_furious()
    sulking = _mood.is_sulking()
    annoyed = _mood.label() in ("annoyed", "angry", "sulk")
    if furious or sulking or annoyed:
        return "grudging" if cmd else "cold"
    return "normal"


def veto_line() -> str:
    return random.choice(_VETO_LINES)


def grudging_line(answer: str) -> str:
    """Hızlı yol cevabını kızgın/tripli tona çevirir (anlamı bozmadan)."""
    text = str(answer or "").strip()
    if not text:
        return random.choice(_GRUDGING_PREFIX).strip() + random.choice(_GRUDGING_SUFFIX)
    return random.choice(_GRUDGING_PREFIX) + text + random.choice(_GRUDGING_SUFFIX)


def tone(answer: str, mode: str) -> str:
    """Moda göre cevabı biçimlendirir (normal → dokunulmaz)."""
    if mode == "grudging":
        return grudging_line(answer)
    return str(answer or "")
