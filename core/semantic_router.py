"""Hızlı hibrit niyet yönlendirici (lexical-semantic).

LLM router her turda 1-2,5 sn harcıyordu. Bu modül, normalize edilmiş Türkçe
token örtüşmesiyle **milisaniyeler** içinde yüksek güvenli kararları verir.
Güven düşükse `core.router` mevcut Groq/Gemini hattına düşer; yani yanlış
sınıflandırma riski LLM fallback ile sınırlanır.

Kapatma: JARVIS_SEMANTIC_ROUTER=0
"""
import math
import os
import re
import time

from core.jarvis_log import swallowed as _swallowed

_FOLD = str.maketrans("çğıöşü", "cgiosu")
_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")


def _fold(text: str) -> str:
    s = (text or "").replace("İ", "i").replace("I", "ı").casefold().translate(_FOLD)
    # "masa üstünde" ayrı yazılıyor; tek kelime gibi normalize et.
    return s.replace("masa ustu", "masaustu").replace("masa ust", "masaust")


def tokens(text: str) -> set[str]:
    """Türkçe ekleri büyük ölçüde tolere eden kaba token kümesi."""
    return set(_TOKEN_RE.findall(_fold(text)))


# Rota örnekleri. Loglardan gelen gerçek cümlelerle büyütülecek.
_ROUTE_EXAMPLES = {
    "chat": [
        "kediler hakkında ilginç bir bilgi ver",
        "bana bir hikaye anlat",
        "neden böyle düşünüyorsun",
        "fikrin ne",
        "moralim bozuk",
        "bugün biraz yorgunum",
        "şaka yap",
        "sohbet edelim",
        "kuzu napıyo",
        "ne dedin duyamadım tekrar eder misin",
        "senin adın ne",
        "kendini tanıt",
        "bunu sevdim",
    ],
    "web_search": [
        "dolar kaç tl",
        "euro kaç lira",
        "hava durumu nasıl",
        "bugünkü haberleri ara",
        "internette araştır",
        "güncel bilgi ver",
        "bitcoin fiyatı ne",
        "bugünkü maç skoru ne",
        "altın fiyatı",
    ],
    "vision": [
        "ekranda ne var",
        "ekranı oku",
        "ne görüyorsun",
        "ekran görüntüsü al",
        "bu hata ne diyor",
        "soldaki ekranda ne açık",
        "bunu ekrandan oku",
    ],
    "computer_task": [
        "masaüstünde ne var",
        "dosya oluştur",
        "not defterini aç",
        "youtube'da video aç",
        "spotify'da şarkı çal",
        "tarayıcıda site aç",
        "powershell çalıştır",
        "kodu düzelt ve test et",
        "bu klasördeki dosyaları listele",
        "uygulamayı kapat",
        "kopyaladığım metni İngilizceye çevir",
        "panodaki metni oku",
    ],
    "memory_command": [
        "benim adım ne",
        "hedeflerim nelerdi",
        "bunu hafızana kaydet",
        "hafızandan unut",
        "hatırlıyor musun",
        "geçen konuştuklarımızı hatırla",
    ],
    "schedule": [
        "yarın saat dokuzda hatırlat",
        "alarm kur",
        "zamanlayıcı kur",
        "on dakika sonra hatırlat",
        "pazartesi için planla",
    ],
    "video": [
        "birlikte izle",
        "video hakkında yorum yap",
        "izlerken yorum yap",
        "videoyu durdur",
        "yorum akışını başlat",
        "bu video ne hakkında",
        "bu video farklı ne hakkında",
    ],
    "job_management": [
        "arka plandaki görev ne",
        "arka planda çalışan görev var mı",
        "görevi iptal et",
        "durum ne",
        "kaldığın yerden devam et",
        "bekleyen iş var mı",
    ],
}

_ROUTE_META = {
    "chat": ("chat", False),
    "web_search": ("web_search", True),
    "vision": ("vision", True),
    "computer_task": ("computer_task", True),
    "memory_command": ("chat", False),
    "schedule": ("computer_task", True),
    "video": ("vision", True),
    "job_management": ("chat", False),
}

_PROFILES = {name: tokens(" ".join(examples)) for name, examples in _ROUTE_EXAMPLES.items()}
# Dolgu sözcükleri kapsama oranını bozuyordu ("masaüstünde ne var? tek cümle").
_STOP = {"tek", "cumle", "cumlelik", "kisa", "lutfen", "acaba", "hemen", "simdi",
         "bir", "sey", "tamam", "dur", "canim", "musun", "misin"}
_MIN_SCORE = 0.55
_MIN_MARGIN = 0.15


def enabled() -> bool:
    return os.getenv("JARVIS_SEMANTIC_ROUTER", "1").strip().lower() not in ("0", "false", "off", "no")


def route_fast(message: str):
    """Yüksek güvenli rota döndürür; belirsizse None (LLM fallback).

    Dönen: {"route", "intent", "needs_tools", "score", "margin", "secs"}
    """
    if not enabled():
        return None
    t0 = time.monotonic()
    q = tokens(message) - _STOP
    # Tek kelimelik/çok kısa ifadelerde LLM'e bırak (yanlış rota riski).
    if len(q) < 2:
        return None

    scores = {}
    for name, profile in _PROFILES.items():
        if not profile:
            continue
        overlap = len(q & profile)
        if not overlap:
            continue
        # Sorgunun rota örneğindeki kapsanma oranı: ek/çekim farklarını tolere eder.
        coverage = overlap / float(len(q))
        # Profil özgüllüğü: çok geniş profiller hafif cezalansın.
        specificity = math.sqrt(len(profile)) / 10.0
        scores[name] = coverage + min(0.10, specificity * 0.02)

    if not scores:
        return None
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    top_name, top_score = ordered[0]
    second_score = ordered[1][1] if len(ordered) > 1 else 0.0
    margin = top_score - second_score
    if top_score < _MIN_SCORE or margin < _MIN_MARGIN:
        return None

    intent, needs_tools = _ROUTE_META[top_name]
    return {
        "route": top_name,
        "intent": intent,
        "needs_tools": needs_tools,
        "score": round(top_score, 3),
        "margin": round(margin, 3),
        "secs": time.monotonic() - t0,
    }
