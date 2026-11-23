"""Çoklu sağlayıcı + çoklu anahtar LLM geçidi.

- OpenAI uyumlu sağlayıcılar (DeepSeek, Groq, Gemini, OpenRouter): tek arayüz.
- Anahtar havuzu: round-robin, 429'da soğuma, hatada sonraki anahtar/sağlayıcı.
- Fallback zinciri `core.model_policy` içinden gelir; streaming'de de geçerlidir.
- Her çağrı `core.metrics`e yazılır (süre, başarı, token, anahtar, model) + tahmini maliyet.

Not (15.11.2026 doğrulandı): sağlayıcı limitleri **hesap/organizasyon/kota** düzeyinde.
DeepSeek: "concurrency limits are calculated at the account level, regardless of which
API Key is used" (flash 2500 eşzamanlı). OpenRouter: "additional accounts or API keys
will not affect your rate limits". Groq: "rate limits apply at the organization level".
Yani aynı hesaptan ek anahtar hız kazandırmaz; havuz yalnızca yedeklilik sağlar.
Gerçek kapasite artışı sağlayıcı çeşitlendirmesiyle olur (DeepSeek + OpenRouter gibi).

Kullanım (mevcut kodla uyumlu):
    from core.llm_gateway import make_client
    client = make_client("chat")
    resp = client.chat.completions.create(model="deepseek-chat", messages=[...], tools=[...])
"""
from core.jarvis_log import swallowed as _swallowed
import os
import threading
import time
from collections import deque

from openai import OpenAI

from core import metrics
from core.jarvis_log import get_logger
from core.model_policy import chain_for, infer_provider, price_for

log = get_logger("llm")

from core import config as _config  # noqa: E402
COOLDOWN_429 = _config.get("llm.key_cooldown_429")
COOLDOWN_ERROR = _config.get("llm.key_cooldown_err")
# Sağlayıcı `retry-after` başlığı gönderdiyse onu kullan (Groq/OpenRouter gönderiyor);
# makul bir üst sınırla: dakikalarca kilitlenmesin.
MAX_COOLDOWN = _config.get("llm.key_cooldown_max")
DEFAULT_TIMEOUT = _config.get("llm.timeout")
# Amaç başına zaman aşımı (çağıran açıkça vermediyse). Eskiden her şey 60 sn bekliyordu:
# asılı bir DeepSeek çağrısı yedeğe geçişi bir dakika geciktiriyordu.
PURPOSE_TIMEOUT = {"chat": 40.0, "router": 6.0, "live": 12.0, "observer": 15.0, "critic": 20.0,
                   "summarize": 30.0, "learn": 30.0, "planner": 30.0, "recovery": 40.0,
                   "understand": 8.0, "vision": 20.0,
                   # C6 T3: background boundary evaluation (Opus adaptive/high on a multi-section JSON).
                   "tanima": 90.0}
# Akışta ilk parça (ve parçalar arası) en fazla bu kadar beklenir; gelmezse sıradaki sağlayıcı.
STREAM_READ_TIMEOUT = _config.get("llm.stream_read_timeout")
# Akış sonunda token kullanımı gönderen sağlayıcılar (stream_options.include_usage).
USAGE_IN_STREAM = {"deepseek", "openrouter", "groq"}


def timeout_for(purpose: str, explicit=None) -> float:
    return float(explicit or PURPOSE_TIMEOUT.get(purpose) or DEFAULT_TIMEOUT)


def _stream_timeout(total: float):
    try:
        import httpx
        return httpx.Timeout(total, connect=min(5.0, total), read=min(STREAM_READ_TIMEOUT, total))
    except Exception:
        return total

_LOCK = threading.Lock()
_slots: dict[str, list["_Slot"]] = {}
_rr: dict[str, int] = {}


class _Slot:
    """Tek bir (sağlayıcı, anahtar) çifti ve sağlık durumu."""

    __slots__ = ("provider", "key_id", "client", "cooldown", "errors", "calls", "disabled")

    def __init__(self, provider, key_id, api_key, base_url):
        self.provider = provider
        self.key_id = key_id
        if provider == "anthropic":
            # Claude: OpenAI yüzlü bağdaştırıcı (kendi içinde max_retries=0). Geç içe aktarma: DeepSeek beyninde
            # anthropic SDK'sı hiç yüklenmez.
            from core.llm.providers.anthropic_provider import AnthropicChatAdapter
            self.client = AnthropicChatAdapter(api_key, base_url)
        else:
            # max_retries=0: SDK'nın kendi tekrar denemesi zaman aşımını 3'e katlıyordu (critic 26 sn asılı kaldı).
            self.client = OpenAI(api_key=api_key, base_url=base_url, max_retries=0)
        self.cooldown = 0.0
        self.errors = 0
        self.calls = 0
        # Hesap bakiyesi/ödeme hatası (402) aldı: süreç boyunca kullanılmaz (stab1). Bakiye bir süreç içinde kendiliğinden
        # dolmaz; her 600 sn'de bir yeniden denemek yalnız başarısız bir çağrı ve gecikme ekliyordu (triage #1).
        self.disabled = False


def _deepseek_keys() -> list[tuple[str, str]]:
    """DEEPSEEK_API_KEY, _2, _3 ... şeklinde kaç anahtar varsa hepsini toplar."""
    out = []
    first = os.getenv("DEEPSEEK_API_KEY")
    if first:
        out.append(("1", first))
    for i in range(2, 11):
        v = os.getenv(f"DEEPSEEK_API_KEY_{i}")
        if v:
            out.append((str(i), v))
    return out


_SPECS = {
    "deepseek": ("DEEPSEEK_BASE_URL", "https://api.deepseek.com", _deepseek_keys),
    "groq": ("GROQ_BASE_URL", "https://api.groq.com/openai/v1",
             lambda: [("1", os.getenv("GROQ_API_KEY"))] if os.getenv("GROQ_API_KEY") else []),
    "gemini": ("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/",
               lambda: [("1", os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))]
               if (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")) else []),
    "openrouter": ("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1",
                   lambda: [("1", os.getenv("OPENROUTER_API_KEY"))] if os.getenv("OPENROUTER_API_KEY") else []),
    # Claude (Adım 2): taban yoksa None → SDK'nın varsayılanı. Yalnız `llm.brain = "claude"` ya da açık claude-*
    # model isteğinde zincire girer (build_chain).
    "anthropic": ("ANTHROPIC_BASE_URL", None,
                  lambda: [("1", os.getenv("ANTHROPIC_API_KEY"))] if os.getenv("ANTHROPIC_API_KEY") else []),
}

BRAINS = ("deepseek", "claude")
_BRAIN_WARNED: set[str] = set()


def brain() -> str:
    """Etkin beyin (`llm.brain`): "deepseek" | "claude". Bilinmeyen değer → "deepseek" (bir kez uyarı)."""
    raw = str(_config.get("llm.brain") or "").strip().lower()
    if raw in BRAINS:
        return raw
    if raw not in _BRAIN_WARNED:
        _BRAIN_WARNED.add(raw)
        log.warning(f"llm.brain bilinmeyen değer {raw!r}; 'deepseek' kullanılıyor (geçerli: {', '.join(BRAINS)})")
    return "deepseek"


def _build(provider: str) -> list[_Slot]:
    spec = _SPECS.get(provider)
    if not spec:
        return []
    env_name, default_base, key_fn = spec
    base = os.getenv(env_name) or default_base
    slots = []
    for key_id, key in key_fn():
        if key:
            try:
                slots.append(_Slot(provider, key_id, key, base))
            except Exception as exc:
                log.warning(f"{provider} anahtarı {key_id} hazırlanamadı: {exc}")
    return slots


def slots_for(provider: str) -> list[_Slot]:
    """Sağlayıcının anahtar slotları (ilk kullanımda kurulur)."""
    with _LOCK:
        if provider not in _slots:
            _slots[provider] = _build(provider)
            _rr.setdefault(provider, 0)
        return _slots[provider]


def has_keys(provider: str) -> bool:
    """Sağlayıcının KULLANILABİLİR anahtarı var mı (bakiyesi biten, süreç boyunca kapalı anahtar sayılmaz)."""
    return any(not s.disabled for s in slots_for(provider))


def any_keys() -> bool:
    """Etkin beyin için KULLANILABİLİR bir LLM sağlayıcısının (`_SPECS`: tek otorite) anahtarı var mı? Anthropic
    yalnız `llm.brain = "claude"` iken sayılır: DeepSeek beyninde `build_chain` onu çıkarır (yalnız Claude anahtarıyla
    Lucy açılıp her turda "sağlayıcı yok" diye düşüyordu)."""
    claude = brain() == "claude"
    return any(has_keys(p) for p in _SPECS if p != "anthropic" or claude)


def _pick(provider: str):
    """Sıradaki sağlıklı anahtarı döndürür; hepsi soğumadaysa en erken açılanı. Kapalı (402) anahtar hiç dönmez."""
    slots = [s for s in slots_for(provider) if not s.disabled]
    if not slots:
        return None
    now = time.time()
    n = len(slots)
    with _LOCK:
        start = _rr.get(provider, 0)
        for k in range(n):
            idx = (start + k) % n
            s = slots[idx]
            if s.cooldown <= now:
                _rr[provider] = (idx + 1) % n
                return s
    return min(slots, key=lambda s: s.cooldown)


def _retry_after(exc: Exception) -> float:
    """Hata yanıtındaki `retry-after` başlığını saniye olarak döndürür (yoksa 0).

    Groq/OpenRouter 429'da gerçek bekleme süresini bu başlıkla bildiriyor; sabit 30 sn
    yerine onu kullanmak boşa beklemeyi önlüyor.
    """
    try:
        headers = getattr(getattr(exc, "response", None), "headers", None)
        if not headers:
            return 0.0
        raw = headers.get("retry-after") or headers.get("Retry-After")
        if raw is None:
            return 0.0
        return max(0.0, float(str(raw).strip()))
    except (AttributeError, TypeError, ValueError):
        return 0.0


# Hesap düzeyi ödeme hatası (DeepSeek "Insufficient Balance", OpenRouter "Insufficient credits"): HTTP 402 ya da
# durum kodu kaybolmuş sarılı hata metni. Biçim tanıma (sağlayıcı hata metni), anlam kararı değil.
_BILLING_HINTS = ("insufficient balance", "insufficient credits", "payment required", "insufficient_quota")


def _is_billing(status, text: str) -> bool:
    return status == 402 or any(h in text for h in _BILLING_HINTS)


def _penalize(slot: _Slot, exc: Exception):
    """Hataya göre anahtarı kısa süre devre dışı bırak (429 ise daha uzun; 401/403/402 azami)."""
    status = getattr(exc, "status_code", None)
    text = str(exc).lower()
    if _is_billing(status, text):
        # Bakiye bitti: hesap düzeyinde, süreç içinde kendiliğinden düzelmez. Anahtar bu süreç boyunca kapanır (tek
        # uyarı); yedek sağlayıcılar devralır. Bakiye yüklenince Lucy yeniden başlatılınca geri gelir.
        slot.errors += 1
        if not slot.disabled:
            slot.disabled = True
            log.warning(f"{slot.provider}#{slot.key_id} hesap bakiyesi/ödeme hatası (HTTP {status}); bu süreç boyunca "
                        f"devre dışı, yedek sağlayıcılar devralıyor ({str(exc)[:70]})")
        return
    rate_limited = status == 429 or "rate limit" in text or "quota" in text
    auth_failed = status in (401, 403)
    slot.errors += 1
    wait = COOLDOWN_429 if rate_limited else COOLDOWN_ERROR * min(4, slot.errors)
    hint = _retry_after(exc) if rate_limited else 0.0
    if hint > 0:
        wait = max(1.0, min(hint + 0.5, MAX_COOLDOWN))
    if auth_failed:
        # Geçersiz/iptal anahtar: tekrar denemek sadece gecikme ekler, uzun süre devre dışı bırak.
        wait = MAX_COOLDOWN
    slot.cooldown = time.time() + wait
    if auth_failed:
        log.warning(f"{slot.provider}#{slot.key_id} anahtar geçersiz (HTTP {status}); {wait:.0f} sn devre dışı "
                    f"({type(exc).__name__}: {str(exc)[:70]})")
    else:
        log.warning(f"{slot.provider}#{slot.key_id} {wait:.0f} sn soğumaya alındı ({type(exc).__name__}: {str(exc)[:90]})")


def _num(usage, name: str) -> int:
    """usage nesnesi/dict'inden token sayısı (yoksa 0)."""
    if usage is None:
        return 0
    if isinstance(usage, dict):
        return int(usage.get(name) or 0)
    try:
        return int(getattr(usage, name, 0) or 0)
    except (TypeError, ValueError):
        return 0


def _record_cost(provider: str, model: str, usage):
    """Token kullanımından tahmini maliyeti hesaplayıp metrics'e yazar (fiyat yoksa atlar)."""
    price = price_for(provider, model)
    if not price or usage is None:
        return
    try:
        p_in, p_out, p_hit = price
        pt = _num(usage, "prompt_tokens")
        ct = _num(usage, "completion_tokens")
        hit = min(_num(usage, "prompt_cache_hit_tokens"), pt)
        usd = ((pt - hit) * p_in + hit * p_hit + ct * p_out) / 1_000_000
        metrics.record_cost(model, usd)
    except Exception:
        _swallowed()


# DeepSeek'te thinking modu VARSAYILAN AÇIK (effort=high) ve `max_tokens` bütçesini CoT yer.
# Küçük bütçeli/gecikmeye duyarlı amaçlarda kapatıyoruz: aksi halde denetçi JSON'u kesiliyor
# (boş content) ve gereksiz yavaşlık oluşuyor. Sohbet de gecikmeye duyarlı: "chat" kapalı
# olduğunda ilk cümle ~1-2 sn daha erken gelir, cevaplar dağılmaz.
# Doküman: {"thinking": {"type": "disabled"}}.
# `chat` BİLİNÇLİ olarak dışarıda: ana sohbet tam kapasite (thinking açık) çalışır.
# Thinking yalnız hız/kota kritik yardımcı amaçlarda (critic/observer/live) kapatılır.
# `ext` = an extension's brokered utility call (Step 6 S3, ADR-056).
NO_THINKING_PURPOSES = {"critic", "observer", "live", "understand", "ext"}


def _prepare(provider: str, purpose: str, kw: dict) -> dict:
    """Sağlayıcıya özel istek hazırlığı: DeepSeek thinking modu; Claude'a amaç (rol profili seçimi)."""
    out = dict(kw)
    if provider == "anthropic":
        # Bağdaştırıcı bu özel anahtarla düşünme/effort profilini seçer ve istekten çıkarır.
        out["_lucy_purpose"] = purpose
        return out
    if purpose not in NO_THINKING_PURPOSES:
        return out
    if provider == "deepseek":
        extra = dict(out.get("extra_body") or {})
        extra.setdefault("thinking", {"type": "disabled"})
        out["extra_body"] = extra
    elif provider == "openrouter":
        # OpenRouter'daki DeepSeek de akıl yürütmeyi varsayılan açık getiriyor: 700 token'lık anlama bütçesini
        # reasoning yiyip boş içerik (finish=length) bırakıyordu → "anlaşılamadı" (P0 2026-11-20, canlı ölçüldü).
        # Birleşik parametre; akıl yürütmeyen modeller yok sayar.
        extra = dict(out.get("extra_body") or {})
        extra.setdefault("reasoning", {"enabled": False})
        out["extra_body"] = extra
    elif provider == "groq" and str(out.get("model") or "").lower().startswith("openai/gpt-oss"):
        # gpt-oss kapatılamıyor; düşük çaba bütçeyi bırakır (yoksa "Failed to validate JSON", failed_generation boş).
        out.setdefault("reasoning_effort", "low")
    return out


def _healthy_first(chain: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Bütün anahtarları soğumada olan sağlayıcıları zincirin sonuna al (sıra korunur).

    `_pick` hepsi soğumadaysa yine bir slot döndürür (son çare); bu yüzden 402/401 alan tek anahtarlı sağlayıcı her
    çağrıda yeniden deneniyordu. Sağlıklı yedek varken önce o denenir; soğumadakiler en erken açılandan başlayarak
    son çare kalır (401'li 600 sn'lik sağlayıcı, 10 sn'lik zaman aşımı soğumasındakinin önüne geçmez). Bakiyesi biten
    (402) anahtarlar süreç boyunca kapalıdır; yalnız onlardan oluşan sağlayıcı en sona düşer ve `_pick` onu atlar.
    """
    now = time.time()

    def opens_at(provider: str) -> float:
        slots = [s for s in slots_for(provider) if not s.disabled]
        return min(s.cooldown for s in slots) if slots else float("inf")

    healthy = [p for p in chain if opens_at(p[0]) <= now]
    cooling = sorted((p for p in chain if opens_at(p[0]) > now), key=lambda p: opens_at(p[0]))
    return healthy + cooling


def _record(slot: _Slot, purpose: str, model: str, t0: float, resp, ok=True, exc=None):
    secs = time.monotonic() - t0
    slot.calls += 1
    if not ok and exc is not None:
        _penalize(slot, exc)
    try:
        metrics.record_call(slot.provider, purpose, secs, ok=ok, key_id=slot.key_id, model=model)
    except Exception:
        _swallowed()
    usage = getattr(resp, "usage", None) if resp is not None else None
    if usage is not None:
        try:
            metrics.record_llm(slot.provider, purpose, usage)
        except Exception:
            _swallowed()
        _record_cost(slot.provider, model, usage)
    log.debug(f"llm {slot.provider}#{slot.key_id} {model} {purpose} {secs:.2f}s ok={ok}")


def build_chain(purpose: str, model: str | None = None) -> list[tuple[str, str]]:
    """İstenen model (varsa) + politika zinciri; anahtarı olmayan sağlayıcılar çıkarılır.

    `llm.brain != "claude"` iken anthropic çiftleri çıkarılır (bugünkü sıra aynen kalır). Tek istisna: çağıran
    açıkça bir claude-* model istediyse yalnız o çift başta kalır (ölçüm aracı).
    """
    chain: list[tuple[str, str]] = []
    explicit = None
    if model:
        prov = infer_provider(model)
        if prov:
            explicit = (prov, model)
            chain.append(explicit)
    for pair in chain_for(purpose):
        if pair not in chain:
            chain.append(pair)
    if brain() != "claude":
        chain = [p for p in chain if p[0] != "anthropic" or p == explicit]
    usable = [p for p in chain if has_keys(p[0])]
    return usable or chain[:1]



class _Resp:
    """Streaming'de son parçadan toplanan usage için küçük taşıyıcı."""

    __slots__ = ("usage",)

    def __init__(self, usage=None):
        self.usage = usage


def _stream_iter(purpose, start_index, kw, timeout, chain):
    """Akışı zincirdeki adaylar üzerinden dener; ilk parça gelmeden hata olursa sonrakine geçer."""
    last = None
    for idx in range(start_index, len(chain)):
        provider, model_name = chain[idx]
        slot = _pick(provider)
        if slot is None:
            continue
        kw2 = _prepare(provider, purpose, {**kw, "model": model_name})
        kw2["model"] = model_name
        if provider in USAGE_IN_STREAM:
            # Bu olmadan akış turlarında usage hiç gelmiyordu: ana sohbetin token/maliyeti kayıp.
            kw2.setdefault("stream_options", {"include_usage": True})
        t0 = time.monotonic()
        got = False
        usage = None
        try:
            stream = slot.client.chat.completions.create(timeout=_stream_timeout(timeout), stream=True, **kw2)
            for chunk in stream:
                got = True
                u = getattr(chunk, "usage", None)
                if u is not None:
                    usage = u
                yield chunk
            _record(slot, purpose, model_name, t0, _Resp(usage), ok=True)
            return
        except Exception as exc:
            last = exc
            _record(slot, purpose, model_name, t0, None, ok=False, exc=exc)
            if got:
                # Yarım kalan akışı yeniden denemek çift cevap üretir; burada dur.
                log.warning(f"{purpose}: akış yarıda kesildi ({type(exc).__name__}); tekrar denenmiyor")
                return
            log.warning(f"{purpose}: {provider}/{model_name} akışı başlamadı, sıradaki denenecek")
            continue
    if last is not None:
        raise last


class RunawayLoop(RuntimeError):
    """Kaçak döngü sigortası attı: bir amaç kısa sürede olağan dışı sayıda model çağırdı."""


# Eray kararı 4 (2026-11-18): maliyet tavanı YOK, yalnız kaçak döngü sınırı. Normal kullanım (sohbet, araç döngüsü,
# izleme) dakikada bunun çok altında kalır; sınır yalnız sonsuz döngü / hızlı hata sarmalını keser (P10, Dilim 0).
RUNAWAY_PER_MIN = int(_config.get("llm.runaway_per_min") or 90)
_FUSE_WINDOW_SEC = 60.0
_FUSE: dict[str, deque] = {}
_FUSE_WARNED: dict[str, float] = {}
_FUSE_LOCK = threading.Lock()


def fuse_check(purpose: str, now: float | None = None) -> None:
    """Çağrıyı say; amaç son 60 sn'de `RUNAWAY_PER_MIN`'i aştıysa `RunawayLoop` fırlat (pencere geçince düzelir)."""
    t = time.monotonic() if now is None else float(now)
    with _FUSE_LOCK:
        q = _FUSE.setdefault(purpose, deque())
        while q and t - q[0] > _FUSE_WINDOW_SEC:
            q.popleft()
        tripped = len(q) >= RUNAWAY_PER_MIN
        if not tripped:
            q.append(t)
        warn = tripped and t - _FUSE_WARNED.get(purpose, -1e9) > _FUSE_WINDOW_SEC
        if warn:
            _FUSE_WARNED[purpose] = t
    if tripped:
        msg = f"kaçak döngü sigortası: '{purpose}' son 60 sn'de {RUNAWAY_PER_MIN} çağrıyı aştı; çağrı yapılmadı"
        if warn:
            log.warning(msg)
            try:
                from core.system_log import system_log
                system_log("warning", "llm", msg)
            except (ImportError, OSError):
                _swallowed()
        raise RunawayLoop(msg)


def reset_fuse_for_tests() -> None:
    with _FUSE_LOCK:
        _FUSE.clear()
        _FUSE_WARNED.clear()


def reset_for_tests() -> None:
    """Slot önbelleği, round-robin, sigorta ve beyin uyarıları sıfırlanır (ortam değişince slotlar yeniden kurulur)."""
    with _LOCK:
        _slots.clear()
        _rr.clear()
    _BRAIN_WARNED.clear()
    reset_fuse_for_tests()


def create(purpose="chat", timeout=None, **kw):
    """LLM çağrısı: zincirdeki sağlayıcıları sırayla dener, ilk başarılı yanıtı döndürür.

    OpenAI `chat.completions.create` ile aynı parametreleri alır (model, messages, tools, ...).
    """
    fuse_check(purpose)
    stream = bool(kw.pop("stream", False))
    chain = _healthy_first(build_chain(purpose, kw.get("model")))
    timeout = timeout_for(purpose, timeout)
    if stream:
        return _stream_iter(purpose, 0, kw, timeout, chain)

    last = None
    for provider, model_name in chain:
        slot = _pick(provider)
        if slot is None:
            continue
        kw2 = _prepare(provider, purpose, {**kw, "model": model_name})
        kw2["model"] = model_name
        t0 = time.monotonic()
        try:
            resp = slot.client.chat.completions.create(timeout=timeout, **kw2)
            _record(slot, purpose, model_name, t0, resp, ok=True)
            return resp
        except Exception as exc:
            last = exc
            _record(slot, purpose, model_name, t0, None, ok=False, exc=exc)
            log.warning(f"{purpose}: {provider}/{model_name} başarısız ({type(exc).__name__}: {str(exc)[:80]}) -> sıradaki")
            continue
    raise last or RuntimeError("Kullanılabilir LLM sağlayıcısı/anahtarı yok (.env anahtarlarını kontrol et)")


class _Completions:
    def __init__(self, purpose, timeout):
        self._purpose = purpose
        self._timeout = timeout

    def create(self, **kw):
        return create(self._purpose, timeout=self._timeout, **kw)


class _Chat:
    def __init__(self, purpose, timeout):
        self.completions = _Completions(purpose, timeout)


class GatewayClient:
    """OpenAI istemcisiyle aynı arayüz: `client.chat.completions.create(...)`.

    Böylece mevcut kod tek satır değişiklikle anahtar havuzu + fallback kazanır.
    """

    def __init__(self, purpose="chat", timeout=None):
        self.purpose = purpose
        self.timeout = timeout_for(purpose, timeout)
        self.chat = _Chat(self.purpose, self.timeout)


def make_client(purpose="chat", timeout=None) -> GatewayClient:
    return GatewayClient(purpose, timeout)


def stats() -> dict:
    """Teşhis: sağlayıcı başına anahtar sayısı, soğuma ve hata durumu."""
    out = {}
    for provider in list(_SPECS):
        slots = slots_for(provider)
        if not slots:
            continue
        now = time.time()
        out[provider] = [
            {
                "key": s.key_id,
                "calls": s.calls,
                "errors": s.errors,
                "cooldown": round(max(0.0, s.cooldown - now), 1),
            }
            for s in slots
        ]
    return out
