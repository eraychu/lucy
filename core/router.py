import json
from core.jarvis_log import swallowed as _swallowed
import os
import re
import time
from enum import Enum
from typing import Dict, Optional, Tuple
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()


class IntentType(str, Enum):
    VISION = "vision"
    COMPUTER_TASK = "computer_task"
    WEB_SEARCH = "web_search"
    CHAT = "chat"


_FOLD_TR = str.maketrans("çğıöşü", "cgiosu")


def _fold_tr(s: str) -> str:
    return (s or "").replace("İ", "i").replace("I", "ı").casefold().translate(_FOLD_TR)


FAST_CHAT = re.compile(
    r"^(?:(?:hey\s+)?(?:jarvis|lucy)[,\s]+)?(?:selam|merhaba|naber|nasilsin(?:\s+iyi\s+misin)?|nasılsın(?:\s+iyi\s+misin)?|iyiyim(?:\s+sen)?|orada\s*misin|orada\s*mısın|tesekkur(?:ler|\s+ederim)|teşekkür(?:ler|\s+ederim)|sag\s*ol|sağ\s*ol|gunaydin|günaydın|iyi\s+geceler)[.!?]*$",
    re.IGNORECASE,
)

FAST_VISION = re.compile(
    r"^(?:(?:hey\s+|tamam\s+)?(?:jarvis|lucy)[,\s]+)?(?:ekran\s*görüntüsü\s*al|ekranın\s*resmini\s*çek|ekrana\s*bak|baksana\s*ekrana|ekranı\s*incele|(?:sol|sag|sağ|ana|ikinci|2\.)\s*(?:ekranda|monitorde|monitörde)\s*(?:su\s*an\s*|şu\s*an\s*)?(?:ne\s*acik|ne\s*açık|ne\s*var|ne\s*goruyorsun|ne\s*görüyorsun))[.!?]*$",
    re.IGNORECASE,
)

FAST_WEB = re.compile(
    r"^(?:(?:web|google|internette?)\s*(?:'da|\s*da)?\s*ara(?:ştır)?\s*:?.+|dolar\s*kaç\s*(?:tl|lira)?|euro\s*kaç\s*(?:tl|lira)?)$",
    re.IGNORECASE,
)

FAST_COMPUTER = re.compile(
    r"^(?:not\s*defteri(?:ni)?\s*aç|hesap\s*makinesi(?:ni)?\s*aç|pencereyi\s*kapat)$",
    re.IGNORECASE,
)

MEMORY_COMMAND_RE = re.compile(
    r"\b(hafızana?\s*(?:at|kaydet|ekle)|aklında\s*tut|bunu\s*unut|hafızandan\s*sil)\b",
    re.IGNORECASE,
)

# Hatırlatma/zamanlama ve birlikte video izleme istekleri Gemini'ye bırakılmadan araçlı yola gider.
SCHEDULE_RE = re.compile(
    r"(hatırlat|hatirlat|alarm\s*kur|zamanlayıcı\s*kur|zamanlayici\s*kur|\d+\s*(?:dakika|dk|saat|saniye|sn)\s*sonra"
    r"|(?:birlikte|beraber)\s+izle|benimle\s+(?:birlikte\s+|beraber\s+)?izle|izlerken\s+yorum|videoya\s+yorum|"
    r"video\s+hakkında\s+yorum|video\s+hakkinda\s+yorum)",
    re.IGNORECASE,
)

ACTION_HINT_RE = re.compile(
    r"\b(dosya|klasör|masaüstü|desktop|belgeler|powershell|terminal|komut|pano|clipboard|"
    r"ekran|ekrana|tıkla|kapat|başlat|çalıştır|kaydet|listele|düzenle|güncelle|test\s*et|"
    r"araştır|internette|tarayıcı|site|sayfa|url|link|indir|kur|yükle|form|doldur|giriş\s*yap|"
    r"hava\s*durumu|dolar|euro|altın|kripto|bitcoin|haber|skor|saat\s*kaç|chrome|edge|not\s*defteri|"
    r"winget|pip|git|python|kod)\b",
    re.IGNORECASE,
)

ROUTER_SYSTEM_PROMPT = """Sen Jarvis asistanının hızlı niyet sınıflandırıcısısın.
Kullanıcının SON mesajını (varsa son sohbet bağlamıyla birlikte) analiz et ve SADECE şu JSON formatında yanıt ver:
{"intent": "<chat | web_search | vision | computer_task>", "needs_tools": <true|false>, "query": "<arama veya görev özeti>"}

KURALLAR:
1. "chat" (needs_tools: false):
- Selamlaşma, sohbet, dertleşme, şaka, tavsiye, kısa fikir alışverişi (bilgisayarda işlem yapmadan).
- KİŞİSEL HAFIZA / SECOND BRAIN soruları ("Adım ne?", "Hedeflerim nelerdi?", "Bunu aklına kaydet", "Unut").
- Asistanın kendi özellikleri/durumu hakkında sorular.

2. "web_search" (needs_tools: true):
- YALNIZ güncel/canlı veri: döviz, altın, kripto, hava durumu, haberler, spor skoru, fiyat.
- Kullanıcı açıkça "araştır / internette ara / güncel bilgi" derse.
- Genel bilgi, tanım, sohbet, fikir/tavsiye veya modelin zaten bildiği konular → "chat".
- Bağlam devamı: Az önce "Hangi şehir?" diye sorulmuşsa ve kullanıcı şehir adı verdiyse.

3. "vision" (needs_tools: true):
- Ekranda açık olan bir şeyi görmek/okumak veya koordinat bulmak istendiğinde ("ekranda ne var", "bu hata ne diyor").

4. "computer_task" (needs_tools: true):
- Bilgisayarda dosya/kod yazma, düzenleme, çalıştırma, test etme, program/paket indirme veya kurma.
- Gerçek tarayıcıda site açma, gezinme, tıklama, form doldurma, arama yapma.
- Uygulama açma/kapatma, PowerShell komutu, pano, fare/klavye kontrolü ve çok adımlı karma görevler.

5. İZLEME BAĞLAMI (önemli):
- Video/film izleniyor olsa bile kullanıcı sohbet ediyor, duygu/düşünce paylaşıyor veya genel bir soru
  soruyorsa "chat" seç. Ekranı görmek zorunlu değildir.
- "vision" YALNIZCA kullanıcı açıkça ekranı görmeni/okumanı isterse ("ekranda ne var", "bunu oku",
  "ne görüyorsun") seçilir. Video bağlamı tek başına vision sebebi değildir.

SADECE GEÇERLİ JSON DÖNDÜR."""

# Router TOPLAM süre bütçesi (sn). OpenAI istemcisinin varsayılan 2 yeniden denemesi
# kapalı: eskiden Groq 1,2 sn x 3 + Gemini 2,5 sn x 3 = ~11 sn'ye kadar bekleniyordu.
from core import config as _config  # noqa: E402
ROUTER_BUDGET_SEC = _config.get("router.budget_sec")

_groq_client: Optional[OpenAI] = None
_gemini_client: Optional[OpenAI] = None


def _get_api_key(key_name: str) -> Optional[str]:
    val = os.getenv(key_name)
    if not val:
        try:
            from config import settings
            val = getattr(settings, key_name, None)
        except Exception:
            _swallowed()
    return val


def _get_groq_client() -> Optional[OpenAI]:
    global _groq_client
    if _groq_client is None:
        key = _get_api_key("GROQ_API_KEY")
        if key:
            _groq_client = OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1",
                                  timeout=1.2, max_retries=0)
    return _groq_client


def _get_gemini_client() -> Optional[OpenAI]:
    global _gemini_client
    if _gemini_client is None:
        key = _get_api_key("GEMINI_API_KEY") or _get_api_key("GOOGLE_API_KEY")
        if key:
            _gemini_client = OpenAI(
                api_key=key,
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                timeout=2.5,
                max_retries=0,
            )
    return _gemini_client


def _build_router_input(message: str, recent_history=None) -> str:
    if not recent_history:
        return message
    lines = []
    for item in recent_history[-3:]:
        role = "ERAY" if item.get("role") == "user" else "ASİSTAN"
        content = str(item.get("content", "")).strip()
        if content:
            if len(content) > 160:
                content = content[:157] + "..."
            lines.append(f"{role}: {content}")
    if not lines:
        return message
    return "SON SOHBET BAĞLAMI:\n" + "\n".join(lines) + "\n\nSON MESAJ:\n" + message


def _parse_router_json(raw: str) -> Optional[Dict]:
    try:
        data = json.loads(raw)
        intent_str = str(data.get("intent", "chat")).lower().strip()
        query_str = str(data.get("query", "")).strip()
        matched_intent = IntentType.CHAT
        for intent in IntentType:
            if intent.value == intent_str:
                matched_intent = intent
                break
        needs_tools = bool(data.get("needs_tools", matched_intent != IntentType.CHAT))
        if matched_intent != IntentType.CHAT:
            needs_tools = True
        return {"intent": matched_intent, "needs_tools": needs_tools, "query": query_str}
    except Exception:
        return None


# Sağlayıcı başına devre kesici. Canlı test 3 (2026-11-18): Groq 15 Kasım'dan beri HER çağrıda başarısızdı,
# hata yutuluyordu; her tur bütçenin bir kısmını yiyip Gemini'yi süre sınırına itiyordu → komutlar sohbete düşüyordu.
BREAKER_FAILS = 3
BREAKER_OPEN_SEC = 15 * 60
_BREAKER: Dict[str, dict] = {}


def _breaker(provider: str) -> dict:
    return _BREAKER.setdefault(provider, {"fails": 0, "open_until": 0.0, "logged": False})


def _provider_open(provider: str) -> bool:
    """True: sağlayıcı şu an atlanıyor (art arda hata)."""
    return time.monotonic() < float(_breaker(provider)["open_until"])


def _provider_result(provider: str, ok: bool, exc: Exception | None = None) -> None:
    b = _breaker(provider)
    if ok:
        b.update(fails=0, open_until=0.0, logged=False)
        return
    b["fails"] = int(b["fails"]) + 1
    if not b["logged"]:
        b["logged"] = True
        try:
            from core.system_log import system_log
            detail = f"{type(exc).__name__}: {str(exc)[:160]}" if exc else "geçersiz/boş cevap"
            system_log("warning", "router", f"{provider} başarısız ({detail})", echo_console=False)
        except (ImportError, OSError):
            _swallowed()
    if b["fails"] >= BREAKER_FAILS:
        b["open_until"] = time.monotonic() + BREAKER_OPEN_SEC
        try:
            from core.system_log import system_log
            system_log("warning", "router", f"{provider} {BREAKER_FAILS} kez üst üste başarısız → "
                       f"{BREAKER_OPEN_SEC // 60} dk atlanacak", echo_console=False)
        except (ImportError, OSError):
            _swallowed()


def _record_router(provider, model, t0, resp=None, ok=True):
    """Router çağrısını kullanım/gecikme defterine yazar (S9: router görünmüyordu)."""
    try:
        from core import metrics
        metrics.record_call(provider, "router", time.monotonic() - t0, ok=ok, model=model)
        if resp is not None:
            metrics.record_llm(provider, "router", getattr(resp, "usage", None))
    except Exception:
        _swallowed()


def _classify_with_groq(user_payload: str) -> Optional[Dict]:
    if _provider_open("groq"):
        return None
    t0 = time.monotonic()
    resp = None
    try:
        client = _get_groq_client()
        if not client:
            return None
        resp = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[
                {"role": "system", "content": ROUTER_SYSTEM_PROMPT},
                {"role": "user", "content": user_payload},
            ],
            response_format={"type": "json_object"},
            temperature=0.0,
            # gpt-oss düşünen model: 80 belirteçlik sınırı düşünmeye gidiyor, JSON yarım kalıyordu → Groq 400
            # "Failed to validate JSON" (15 Kasım'dan beri her çağrı; canlı test 3b, 2026-11-19).
            max_tokens=400,
            extra_body={"reasoning_effort": "low"},
        )
        out = _parse_router_json(resp.choices[0].message.content or "")
        _record_router("groq", "openai/gpt-oss-20b", t0, resp, ok=bool(out))
        _provider_result("groq", bool(out))
        return out
    except Exception as exc:
        _record_router("groq", "openai/gpt-oss-20b", t0, resp, ok=False)
        _provider_result("groq", False, exc)
        return None


def _classify_with_gemini(user_payload: str, timeout: float = 2.5) -> Optional[Dict]:
    if _provider_open("gemini"):
        return None
    t0 = time.monotonic()
    resp = None
    try:
        client = _get_gemini_client()
        if not client:
            return None
        resp = client.with_options(timeout=max(0.3, float(timeout))).chat.completions.create(
            model="gemini-flash-lite-latest",
            messages=[
                {"role": "system", "content": ROUTER_SYSTEM_PROMPT},
                {"role": "user", "content": user_payload},
            ],
            response_format={"type": "json_object"},
            temperature=0.0,
            max_tokens=200,
        )
        out = _parse_router_json(resp.choices[0].message.content or "")
        _record_router("gemini", "gemini-flash-lite-latest", t0, resp, ok=bool(out))
        _provider_result("gemini", bool(out))
        return out
    except Exception as exc:
        _record_router("gemini", "gemini-flash-lite-latest", t0, resp, ok=False)
        _provider_result("gemini", False, exc)
        return None


def route_request(message: str, recent_history=None) -> Dict:
    if not message or not message.strip():
        return {"intent": IntentType.CHAT, "needs_tools": False, "query": ""}

    clean = message.strip()

    folded = _fold_tr(clean)
    if FAST_CHAT.search(clean) or FAST_CHAT.search(folded):
        return {"intent": IntentType.CHAT, "needs_tools": False, "query": ""}
    if FAST_VISION.search(clean) or FAST_VISION.search(folded):
        return {"intent": IntentType.VISION, "needs_tools": True, "query": clean}
    if FAST_WEB.search(clean):
        return {"intent": IntentType.WEB_SEARCH, "needs_tools": True, "query": clean}
    if FAST_COMPUTER.search(clean):
        return {"intent": IntentType.COMPUTER_TASK, "needs_tools": True, "query": clean}
    if MEMORY_COMMAND_RE.search(clean) and not ACTION_HINT_RE.search(clean):
        return {"intent": IntentType.CHAT, "needs_tools": False, "query": ""}
    if SCHEDULE_RE.search(clean) or SCHEDULE_RE.search(folded):
        return {"intent": IntentType.COMPUTER_TASK, "needs_tools": True, "query": clean}

    # Hızlı semantic rota: yüksek güvenliyse LLM router'a hiç gitme.
    try:
        from core.semantic_router import route_fast
        semantic = route_fast(clean)
    except Exception:
        semantic = None
    if semantic:
        try:
            from core import metrics
            metrics.record_call("semantic", "router", semantic.get("secs", 0.0), model="local")
        except Exception:
            _swallowed()
        return {
            "intent": IntentType(semantic["intent"]),
            "needs_tools": semantic["needs_tools"],
            "query": clean,
        }

    payload = _build_router_input(clean, recent_history=recent_history)

    has_file_or_fx = bool(re.search(r"(?:\.[a-z0-9]{2,4}\b|\bdolar\b|\beuro\b|\bhava\s*durumu\b)", clean, re.IGNORECASE))

    # Önce hızlı Groq (≤1,2 sn); kalan bütçe yeterse Gemini; yoksa yerel rota.
    t_start = time.monotonic()
    res = _classify_with_groq(payload)
    if not res:
        left = ROUTER_BUDGET_SEC - (time.monotonic() - t_start)
        if left >= 0.4:
            res = _classify_with_gemini(payload, timeout=left)
    if res:
        if not res["needs_tools"] and has_file_or_fx:
            res["intent"] = IntentType.COMPUTER_TASK
            res["needs_tools"] = True
        res["query"] = res["query"] or clean
        return res

    return fallback_route(clean)


def local_route(message: str) -> Dict:
    """LLM'siz yerel rota: `route_request`'in regex kısmı. `fast_lane` "command" dediğinde kullanılır.

    Komut kesin olduğu için varsayılan ARAÇLI rotadır (COMPUTER_TASK); görme/web/sohbet kalıpları niyeti inceltir.
    Canlı test 3: komutlar LLM yönlendiricinin çökmesi yüzünden sohbete düşüyordu.
    """
    clean = str(message or "").strip()
    folded = _fold_tr(clean)
    if FAST_VISION.search(clean) or FAST_VISION.search(folded):
        return {"intent": IntentType.VISION, "needs_tools": True, "query": clean}
    if FAST_WEB.search(clean):
        return {"intent": IntentType.WEB_SEARCH, "needs_tools": True, "query": clean}
    return {"intent": IntentType.COMPUTER_TASK, "needs_tools": True, "query": clean}


def fallback_route(message: str) -> Dict:
    """LLM'siz yerel rota (router sağlayıcıları yanıt vermezse ya da süre aşılırsa)."""
    clean = str(message or "").strip()
    fallback_tools = bool(ACTION_HINT_RE.search(clean))
    if not fallback_tools:
        # Komut fiili (kibar ekleriyle) ya da dosya uzantısı varsa araçlı rota (eskiden "siler misin" sohbet sayılıyordu).
        try:
            from core import fast_lane

            fallback_tools = fast_lane.classify(clean) == "command"
        except ImportError:
            fallback_tools = False
        fallback_tools = fallback_tools or bool(re.search(r"\.[a-z0-9]{2,4}\b", clean, re.IGNORECASE))
    return {
        "intent": IntentType.COMPUTER_TASK if fallback_tools else IntentType.CHAT,
        "needs_tools": fallback_tools,
        "query": clean,
    }


