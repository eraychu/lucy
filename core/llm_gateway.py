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
import json
import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar

from openai import OpenAI

from core import metrics
from core.budget_pause import BudgetPaused, scoped_own, work_scope  # noqa: F401 — re-exported
from core.jarvis_log import get_logger
from core.model_policy import chain_for, infer_provider, is_claude_provider, price_for
from core.turn import request_trace, telemetry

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
                   "understand": 14.0, "vision": 20.0, "advisor": 60.0,
                   # C6 T3: background boundary evaluation (Opus adaptive/high on a multi-section JSON).
                   "tanima": 90.0, "gunluk": 90.0}
# 6i: the deep (Opus) half of the mission engine answers like its Sonnet twin did before; no entry = DEFAULT_TIMEOUT.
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
    except (ImportError, AttributeError, TypeError, ValueError):
        return total

_LOCK = threading.Lock()
_slots: dict[str, list["_Slot"]] = {}
_rr: dict[str, int] = {}
_LAST_SERVED = threading.local()
_SPINE_RETRY_DELAYS = (0.35, 0.8)


class _ChatProvider:
    def __init__(self):
        self.provider = ""
        self.active = True

    def note(self, provider: str) -> None:
        if self.active:
            self.provider = provider


_CHAT_PROVIDER: ContextVar[_ChatProvider | None] = ContextVar("lucy_chat_provider", default=None)


@contextmanager
def observe_chat_provider():
    """Observe the latest provider that returned a chat response in this scope."""
    seen = _ChatProvider()
    token = _CHAT_PROVIDER.set(seen)
    try:
        yield seen
    finally:
        seen.active = False
        _CHAT_PROVIDER.reset(token)


def last_served() -> tuple[str, str] | None:
    """Return the `(provider, served_model)` pair that answered the latest `create()` call on this thread."""
    pair = getattr(_LAST_SERVED, "pair", None)
    return pair if isinstance(pair, tuple) and len(pair) == 2 else None


def _is_transient_error(exc: Exception) -> bool:
    if _is_request_fault(exc):
        return False
    status = getattr(exc, "status_code", None)
    text = str(exc).lower()
    if _is_billing(status, text) or status in (401, 403):
        return False
    if status in (500, 502, 503, 504):
        return True
    return type(exc).__name__ in (
        "InternalServerError", "APIConnectionError", "APITimeoutError",
        "ReadTimeout", "ConnectError", "ConnectTimeout", "RemoteProtocolError", "ConnectionError",
    )


class ProviderIsolationError(RuntimeError):
    """The configured provider allowlist leaves no usable route."""


def allowed_providers() -> frozenset[str] | None:
    value = str(_config.get("llm.allowed_providers") or "").strip()
    if not value:
        return None
    return frozenset(name.strip().lower() for name in value.split(",") if name.strip())


def _provider_allowed(provider: str) -> bool:
    allowed = allowed_providers()
    return allowed is None or provider in allowed


def _isolation_error(purpose: str) -> ProviderIsolationError:
    names = ", ".join(sorted(allowed_providers() or ())) or "(boş)"
    return ProviderIsolationError(
        f"{purpose}: JARVIS_ALLOWED_PROVIDERS ({names}) içinde kullanılabilir sağlayıcı/anahtar yok")


# A "no balance" (402) answer is remembered across restarts: every new process used to pay one failed call per dead
# provider before falling through (2026-11-29: DeepSeek and OpenRouter both at zero, Lucy restarted many times a
# day). After this long the key gets one fresh try; saving a key in the admin panel clears the memory at once.
_BILLING_RETRY_SEC = 6 * 3600.0


def _billing_file():
    return metrics.USAGE_PATH.with_name("llm_billing_off.json")


def _billing_load() -> dict:
    try:
        d = json.loads(_billing_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _billing_recent(provider, key_id) -> bool:
    try:
        return time.time() - float(_billing_load().get(f"{provider}#{key_id}") or 0.0) < _BILLING_RETRY_SEC
    except (TypeError, ValueError):
        return False


def _billing_write(d: dict) -> None:
    try:
        _billing_file().write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        _swallowed()


def billing_forget(provider: str | None = None) -> None:
    """Forget remembered "no balance" answers: all of them (a key was saved), or only `provider`'s (it just answered).
    A brain probe that reached Bedrock used to forget Anthropic's record too: every start then paid 4-6 s on the first
    red-line judge call, which tried the out-of-credit first-party key again (measured 12-16)."""
    d = _billing_load()
    if not d:
        return
    keep = {k: v for k, v in d.items() if provider is not None and not k.startswith(f"{provider}#")}
    if keep != d:
        _billing_write(keep)


def billing_retry() -> int:
    """Re-open every key this process closed for "no balance" and forget the record (12-16 long jobs: a job that waits on
    credit asks again whether Eray topped up; the next 402 closes the key again). Returns how many keys were re-opened."""
    n = 0
    with _LOCK:
        for slots in list(_slots.values()):
            for s in slots:
                if getattr(s, "disabled", False):
                    s.disabled = False
                    s.errors = 0
                    n += 1
    billing_forget()
    return n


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
        elif provider == "bedrock":
            # Claude on Amazon Bedrock: the same adapter around the SDK's Bedrock client (SigV4, one slot).
            from core.llm.providers.anthropic_provider import AnthropicChatAdapter
            self.client = AnthropicChatAdapter(api_key, client=_bedrock_client(api_key))
        else:
            # max_retries=0: SDK'nın kendi tekrar denemesi zaman aşımını 3'e katlıyordu (critic 26 sn asılı kaldı).
            self.client = OpenAI(api_key=api_key, base_url=base_url, max_retries=0)
        request_trace.install_hook(self.client, wrapped=is_claude_provider(provider))
        self.cooldown = 0.0
        self.errors = 0
        self.calls = 0
        # Hesap bakiyesi/ödeme hatası (402) aldı: süreç boyunca kullanılmaz (stab1). Bakiye bir süreç içinde kendiliğinden
        # dolmaz; her 600 sn'de bir yeniden denemek yalnız başarısız bir çağrı ve gecikme ekliyordu (triage #1).
        self.disabled = _billing_recent(provider, key_id)


def _bedrock_keys() -> list[tuple[str, str]]:
    """One slot when both AWS keys are set (IAM user, SigV4). The slot's "api key" is the access key id; the secret and
    the region are read again by `_bedrock_client`. `AWS_BEARER_TOKEN_BEDROCK` is deliberately not used (Eray's
    organization blocks bearer tokens by an SCP)."""
    ak, sk = (os.getenv("AWS_ACCESS_KEY_ID") or "").strip(), (os.getenv("AWS_SECRET_ACCESS_KEY") or "").strip()
    return [("1", ak)] if ak and sk else []


_BEDROCK_BEARER_LOCK = threading.Lock()


def _bedrock_client(access_key: str):
    """`anthropic.AnthropicBedrock` with explicit SigV4 credentials, no retries (the gateway retries).

    The SDK has no way to say "no bearer token": `api_key=None` falls back to `AWS_BEARER_TOKEN_BEDROCK`, and a bearer
    token next to explicit AWS credentials raises "Cannot specify both `api_key` and AWS credentials". The variable is read
    only inside the constructor (the client keeps the result), so it is taken out of the environment for those few
    lines under a lock and put back at once: the process environment is otherwise untouched."""
    import anthropic

    bearer = "AWS_BEARER_TOKEN_BEDROCK"
    with _BEDROCK_BEARER_LOCK:
        saved = os.environ.pop(bearer, None)
        try:
            return anthropic.AnthropicBedrock(
                aws_access_key=access_key, aws_secret_key=(os.getenv("AWS_SECRET_ACCESS_KEY") or "").strip(),
                aws_session_token=(os.getenv("AWS_SESSION_TOKEN") or "").strip() or None,
                aws_region=(os.getenv("AWS_REGION") or "").strip() or "eu-central-1", max_retries=0)
        finally:
            if saved is not None:
                os.environ[bearer] = saved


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


def _deploy_keys() -> list[tuple[str, str]]:
    """Deploy (deploy.com, OpenAI-compatible) keys: DEPLOY_API_KEY and DEPLOY_API_KEY_1 ... _10 (Eray 2026-12-14)."""
    out = []
    if os.getenv("DEPLOY_API_KEY"):
        out.append(("0", os.getenv("DEPLOY_API_KEY")))
    for i in range(1, 11):
        v = os.getenv(f"DEPLOY_API_KEY_{i}")
        if v:
            out.append((str(i), v))
    return out


_SPECS = {
    "deepseek": ("DEEPSEEK_BASE_URL", "https://api.deepseek.com", _deepseek_keys),
    "deploy": ("DEPLOY_BASE_URL", "https://api-cdn.deploy.com/api/v1", _deploy_keys),
    "groq": ("GROQ_BASE_URL", "https://api.groq.com/openai/v1",
             lambda: [("1", os.getenv("GROQ_API_KEY"))] if os.getenv("GROQ_API_KEY") else []),
    "gemini": ("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/",
               # GEMINI_API_KEY2: a second PROJECT's key (Gemini limits are per project) = a second quota pool.
               lambda: [(n, k) for n, k in (("1", os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
                                            ("2", os.getenv("GEMINI_API_KEY2"))) if k]),
    "openrouter": ("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1",
                   lambda: [("1", os.getenv("OPENROUTER_API_KEY"))] if os.getenv("OPENROUTER_API_KEY") else []),
    # Claude (first-party API): no base URL -> the SDK's default. In a chain only when a setting or a written chain
    # names it, or a caller asks for a claude-* model explicitly (build_chain).
    "anthropic": ("ANTHROPIC_BASE_URL", None,
                  lambda: [("1", anthropic_key())] if anthropic_key() else []),
    # Claude on Amazon Bedrock (2026-12-15): no base URL (the region decides); only an explicit chain entry or model uses it.
    "bedrock": ("ANTHROPIC_BEDROCK_BASE_URL", None, _bedrock_keys),
}

def brain() -> str:
    """"claude" when the brain's first pair (`llm.brain_model` / LUCY_BRAIN) is a Claude model, else "deepseek" (a
    non-Claude brain: no pictures, no Claude-only features). Derived, never set."""
    from core import model_policy

    return "claude" if model_policy.brain_is_claude() else "deepseek"


# Providers that spend Eray's money. Only the Lucy he runs may call them (Eray 2026-12-15: his $100 Anthropic credit was
# spent ~80% by dev copies and evals whose spend never reached her ledger). A copy, a bench root or a dev tool needs
# LUCY_DEV_PAID=1, set on purpose after the cost is stated to him.
PAID_PROVIDERS = frozenset({"anthropic", "bedrock", "deploy", "deepseek"})
_paid_lock_logged = False


def paid_allowed() -> bool:
    """May this process spend money on a model? Eray's own Lucy (and her children) yes; offline tests yes (real keys are
    stripped there); a copy with its own data root, a bench or a dev tool only with LUCY_DEV_PAID=1."""
    if os.getenv("LUCY_DEV_PAID") == "1":
        return True
    from core import data_paths

    if data_paths.under_tests():
        return True
    if data_paths.isolated_root() is not None:
        return False
    return data_paths.real_data()


def _build(provider: str) -> list[_Slot]:
    global _paid_lock_logged
    spec = _SPECS.get(provider)
    if not spec:
        return []
    if provider in PAID_PROVIDERS and not paid_allowed():
        if not _paid_lock_logged:
            _paid_lock_logged = True
            log.warning("ücretli model kilidi: bu süreç Eray'ın Lucy'si değil (kopya / bench / geliştirme aracı); "
                        "anthropic, bedrock, deploy, deepseek kapalı. Bilerek açmak için LUCY_DEV_PAID=1 (önce maliyet).")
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
    if not _provider_allowed(provider):
        return []
    with _LOCK:
        if provider not in _slots:
            _slots[provider] = _build(provider)
            _rr.setdefault(provider, 0)
        return _slots[provider]


def has_keys(provider: str) -> bool:
    """Sağlayıcının KULLANILABİLİR anahtarı var mı (bakiyesi biten, süreç boyunca kapalı anahtar sayılmaz)."""
    return any(not s.disabled for s in slots_for(provider))


def any_keys() -> bool:
    """Can the brain's chain answer at all: a provider of the `chat` chain (brain + backup pool) has a usable key."""
    return any(has_keys(p) for p in {prov for prov, _m in chain_for("chat")} if p in _SPECS)


PROVIDER_TIMEOUT_COOLDOWN = 60.0   # engineering: a provider that just timed out is skipped this long when a backup exists


def _is_timeout(exc: Exception) -> bool:
    chain, e = [], exc
    while e is not None and len(chain) < 4 and e not in chain:
        chain.append(e)
        e = e.__cause__ or e.__context__
    return any(type(x).__name__ in ("APITimeoutError", "ReadTimeout", "TimeoutException", "TimeoutError") for x in chain)


def _all_cooling(provider: str) -> bool:
    """Every usable key of the provider is cooling down (a backup later in the chain should go first)."""
    slots = [s for s in slots_for(provider) if not s.disabled]
    now = time.time()
    return bool(slots) and all(s.cooldown > now for s in slots)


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


# Hesap düzeyi ödeme hatası (DeepSeek "Insufficient Balance", OpenRouter "Insufficient credits", Anthropic HTTP 400
# "Your credit balance is too low"): HTTP 402 ya da durum kodu kaybolmuş sarılı hata metni. Biçim tanıma (sağlayıcı hata
# metni), anlam kararı değil.
_BILLING_HINTS = ("insufficient balance", "insufficient credits", "payment required", "insufficient_quota",
                  "credit balance is too low")


def _is_billing(status, text: str) -> bool:
    return status == 402 or any(h in text for h in _BILLING_HINTS)


# A refused REQUEST (HTTP 400 bad request / 413 too large: an oversized picture, a malformed message) says nothing about
# the key or the service: cooling the key down and calling it a Claude outage (backup brain) made one bad look take the
# whole brain away (security review 2026-12-08 #5). A 400 whose text names the account (credit balance) or the API key is
# still an account / key problem: it keeps its old handling. Format recognition of the provider's error text, no decision.
_KEY_HINTS = ("credit balance", "api key", "api_key", "authentication")


def _is_request_fault(exc) -> bool:
    status = getattr(exc, "status_code", None)
    if status not in (400, 413):
        return False
    text = str(exc).lower()
    return not _is_billing(status, text) and not any(h in text for h in _KEY_HINTS)


def _drop_pictures(kw) -> bool:
    """Take the pictures out of a refused request's messages IN PLACE (the tool loop's own list: the next round does not
    send them again; core/turn/eyes.trim_old leaves a one-line note). True when there was a picture to drop."""
    msgs = kw.get("messages") if isinstance(kw, dict) else None
    if not isinstance(msgs, list):
        return False
    from core.turn import eyes

    return bool(eyes.trim_old(msgs, keep=0))


_FAST_TIMEOUT_PURPOSES = frozenset({"live", "learn", "summarize", "tanima", "observer"})


def _penalize(slot: _Slot, exc: Exception, purpose: str = ""):
    """Hataya göre anahtarı kısa süre devre dışı bırak (429 ise daha uzun; 401/403/402 azami)."""
    status = getattr(exc, "status_code", None)
    text = str(exc).lower()
    if _is_request_fault(exc):
        log.warning(f"{slot.provider}#{slot.key_id} isteği reddetti (HTTP {status}); anahtar soğumaya alınmadı "
                    f"({type(exc).__name__}: {str(exc)[:90]})")
        return
    if _is_billing(status, text):
        # Bakiye bitti: hesap düzeyinde, süreç içinde kendiliğinden düzelmez. Anahtar bu süreç boyunca kapanır (tek
        # uyarı); yedek sağlayıcılar devralır. Bakiye yüklenince Lucy yeniden başlatılınca geri gelir.
        slot.errors += 1
        if not slot.disabled:
            slot.disabled = True
            _billing_write({**_billing_load(), f"{slot.provider}#{slot.key_id}": time.time()})
            log.warning(f"{slot.provider}#{slot.key_id} hesap bakiyesi/ödeme hatası (HTTP {status}); bu süreç boyunca "
                        f"devre dışı, yedek sağlayıcılar devralıyor ({str(exc)[:70]})")
        return
    rate_limited = status == 429 or "rate limit" in text or "quota" in text
    # Bedrock: AccessDenied (403) is also "model access / use-case form not approved yet": a temporary unavailability that
    # the console can fix while Lucy runs, so it cools down like any error instead of for MAX_COOLDOWN.
    auth_failed = status in (401, 403) and slot.provider != "bedrock"
    slot.errors += 1
    wait = COOLDOWN_429 if rate_limited else COOLDOWN_ERROR * min(4, slot.errors)
    hint = _retry_after(exc) if rate_limited else 0.0
    if hint > 0:
        wait = max(1.0, min(hint + 0.5, MAX_COOLDOWN))
    if auth_failed:
        # Geçersiz/iptal anahtar: tekrar denemek sadece gecikme ekler, uzun süre devre dışı bırak.
        wait = MAX_COOLDOWN
    now = time.time()
    slot.cooldown = now + wait
    if not rate_limited and not auth_failed and _is_timeout(exc):
        if purpose in _FAST_TIMEOUT_PURPOSES:
            # Fast paths (live voice, learning, summaries) must recover quickly; do not freeze the provider's other keys.
            wait = min(wait, 5.0)
            slot.cooldown = now + wait
        else:
            has_alternative = any(
                p != slot.provider and _provider_allowed(p) and any(not s.disabled for s in slots)
                for p, slots in list(_slots.items())
            )
            if has_alternative:
                # A read timeout is the provider (its CDN / model host) being slow, not this key: every key of it would
                # wait the same seconds again. Live 12-15: Deploy timed out key after key and each turn lost 17-25 s
                # before the backup.
                wait = max(wait, PROVIDER_TIMEOUT_COOLDOWN)
                for s in slots_for(slot.provider):
                    s.cooldown = max(s.cooldown, now + wait)
                slot.cooldown = now + wait
            else:
                # No backup provider: freezing for a minute only adds dead time before the same provider is retried.
                wait = min(wait, 10.0)
                slot.cooldown = now + wait
    if auth_failed:
        log.warning(f"{slot.provider}#{slot.key_id} anahtar geçersiz (HTTP {status}); {wait:.0f} sn devre dışı "
                    f"({type(exc).__name__}: {str(exc)[:70]})")
    else:
        log.warning(f"{slot.provider}#{slot.key_id} {wait:.0f} sn soğumaya alındı ({type(exc).__name__}: {str(exc)[:90]})")


def _num(usage, name: str) -> int:
    """usage nesnesi/dict'inden token sayısı (yoksa 0)."""
    if name == "prompt_cache_hit_tokens":
        return metrics.cached_input(usage)
    if usage is None:
        return 0
    if isinstance(usage, dict):
        return int(usage.get(name) or 0)
    try:
        return int(getattr(usage, name, 0) or 0)
    except (TypeError, ValueError):
        return 0


_WARNED: set = set()


def _warn_once(key, msg: str) -> None:
    """One warning line per process and key, in the system log (tag `llm`) so the day digest shows it."""
    if key in _WARNED:
        return
    _WARNED.add(key)
    log.warning(msg)
    try:
        from core.system_log import system_log

        system_log("warn", "llm", msg, echo_console=False)
    except Exception:  # noqa: BLE001 — a log line never breaks a call
        _swallowed()


def _dearest_claude_price() -> tuple:
    """The most expensive Claude price we know (by output, then input): what an unknown Claude id is booked at."""
    from core import model_policy

    known = [v for k, v in model_policy._PRICING.items() if str(k).startswith("claude")]
    return max(known, key=lambda v: (v[1], v[0])) if known else (4.0, 20.0, 0.20)


def _record_cost(provider: str, model: str, usage, purpose: str = ""):
    """Token kullanımından tahmini maliyeti hesaplayıp metrics'e yazar (fiyat yoksa atlar); Lucy'nin kendi işi ayrıca
    kendi havuzuna yazılır (`llm.own_work_monthly_usd`)."""
    price = price_for(provider, model)
    if usage is None:
        return
    if not price and (is_claude_provider(provider) or str(model or "").startswith("claude")):
        price = _dearest_claude_price()
        _warn_once(("unpriced", model), f"UNPRICED MODEL: {model} ({purpose}) is not in the price table; recorded at the "
                   f"dearest known Claude rate (${price[0]}/{price[1]} per 1M), never as $0")
    pt0, hit0 = _num(usage, "prompt_tokens"), _num(usage, "prompt_cache_hit_tokens")
    w5, w1 = _num(usage, "cache_write_5m_tokens"), _num(usage, "cache_write_1h_tokens")
    tokens = {"uncached": max(0, pt0 - hit0 - w5 - w1), "cache_write_5m": w5, "cache_write_1h": w1, "cache_read": hit0,
              "out": _num(usage, "completion_tokens")}
    if not price:
        if any(tokens.values()):
            metrics.note_model_tokens(model, tokens)   # no known price: $0.00 in the ledger, but the tokens are seen
        return
    try:
        p_in, p_out, p_hit = price
        pt = _num(usage, "prompt_tokens")
        ct = _num(usage, "completion_tokens")
        hit = min(_num(usage, "prompt_cache_hit_tokens"), pt)
        usd = ((pt - hit) * p_in + hit * p_hit + ct * p_out) / 1_000_000
        # Claude cache writes cost more than plain input: 5 m = 1.25x, 1 h = 2x (the 1x part is already in pt).
        usd += (_num(usage, "cache_write_5m_tokens") * 0.25 + _num(usage, "cache_write_1h_tokens") * 1.0) * p_in / 1_000_000
        own = bool(purpose) and _is_work(purpose) and _lucy_own_work(purpose)
        metrics.record_cost(model, usd, own_work=own, tokens=tokens)
        if bool(purpose) and (_is_ambient(purpose) or own):
            metrics.note_background_spend(usd)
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
NO_THINKING_PURPOSES = {"critic", "observer", "live", "understand", "ext", "yasam"}
# Her hands: every step is waited for. Lean lines with no thinking: 0.67 s, right buttons (probe 12-16, the real Calculator
# request; low 0.8-1.0 s). After a failed check the executor no longer jumps to "high": Paint 12-16 had single calls of
# 13-31 s there (Eray: "bazı adımlarda dondu").
DEPLOY_HANDS_EFFORT = {"eller": "low", "eller_derin": "low", "eller_yalin": "none", "play": "low", "spine": "none"}
# 12-18 live: Deploy DeepSeek at "max" spent all 16k tokens thinking on mission_planner / mission_planner_deep and
# returned empty content (`finish=length`) 10+ times in a row (M47 stuck in 'planlanıyor' for 15 min). Bounded effort
# leaves budget for the JSON plan itself; retry drops to "none" if still truncated.
DEPLOY_PLANNER_EFFORT = {"mission_planner": "low", "mission_planner_deep": "medium", "kendi_plani": "low"}
DEPLOY_MAX_PURPOSES = frozenset({"summarize", "gunluk"})   # nobody waits for these: Deploy DeepSeek thinks at max


def _strip_gemini_extras(messages: list) -> list:
    """Gemini `extra_content` (e.g. `thought_signature`) on tool_calls is rejected by non-Gemini providers."""
    out_msgs = None
    for idx, m in enumerate(messages):
        if not isinstance(m, dict):
            continue
        tcs = m.get("tool_calls")
        if not isinstance(tcs, list) or not any(isinstance(tc, dict) and "extra_content" in tc for tc in tcs):
            continue
        if out_msgs is None:
            out_msgs = list(messages)
        new_tcs = [{k: v for k, v in tc.items() if k != "extra_content"} if isinstance(tc, dict) else tc for tc in tcs]
        out_msgs[idx] = {**m, "tool_calls": new_tcs}
    return out_msgs if out_msgs is not None else messages


_EFFORT_MARK = "_lucy_effort"   # core/turn/effort.MARK: only the Claude adapter renders it (per-message effort)
_THINK_MARK = "_lucy_think"     # same for the "chat stream without up-front thinking" mark (Claude adapter only)
_NOCACHE_MARK = "_lucy_nocache"   # a user message the Claude adapter writes no history breakpoint for (play call)
_PRIVATE_MARKS = (_EFFORT_MARK, _THINK_MARK, _NOCACHE_MARK)


_DEPLOY_CHAT_EFFORT = {"low": "none", "medium": "none", "high": "high", "xhigh": "max", "max": "max"}


def same_chat_effort(provider: str, before: str, after: str) -> bool:
    """Whether two turn effort levels have a known identical provider mapping."""
    return (provider == "deploy" and before in _DEPLOY_CHAT_EFFORT
            and _DEPLOY_CHAT_EFFORT[before] == _DEPLOY_CHAT_EFFORT.get(after))


def _extract_effort_mark(messages: list) -> str:
    """Return the last `_lucy_effort` marker in `messages` (before `_strip_effort_marks` drops it), or ""."""
    found = ""
    for m in messages:
        if isinstance(m, dict) and _EFFORT_MARK in m:
            val = str(m.get(_EFFORT_MARK) or "").strip().lower()
            if val:
                found = val
    return found


def _strip_effort_marks(messages: list) -> list:
    """Other providers never see the private effort / thinking keys; a message that only carried them is dropped."""
    if not any(isinstance(m, dict) and any(k in m for k in _PRIVATE_MARKS) for m in messages):
        return messages
    out = []
    for m in messages:
        if isinstance(m, dict) and any(k in m for k in _PRIVATE_MARKS):
            m = {k: v for k, v in m.items() if k not in _PRIVATE_MARKS}
            if m.get("role") == "system" and not str(m.get("content") or "").strip():
                continue
        out.append(m)
    return out


_CACHE_MARK = "_lucy_cache"   # a text part of a message that ends a cache breakpoint: only the Claude adapter renders it


def _strip_cache_marks(messages: list) -> list:
    """Other providers never see the private cache mark: a message whose parts carried one becomes one plain text."""
    out = None
    for i, m in enumerate(messages):
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(p, dict) and _CACHE_MARK in p for p in c):
            if out is None:
                out = list(messages)
            out[i] = {**m, "content": "\n\n".join(str(p.get("text") or "") for p in c
                                                  if isinstance(p, dict) and p.get("type") == "text")}
    return out if out is not None else messages


# DeepSeek V4.1 Flash 1214+ reads pictures and is trained for computer use (DeepSeek 2026-12-14; api-docs.deepseek.com
# guides/computer_use): its screenshots go through as `image_url` parts. Live probe 12-15 on Deploy: a screenshot inside a
# tool result accepted, ~1.1k prompt tokens, 3.5 s to the first action.
SEEING_MODELS = ("deepseek-v4.1-flash-1214", "deepseek-v4.1-flash-1017", "deepseek-flash")   # 1017: probed 12-15, sees


def model_sees(provider: str, model: str) -> bool:
    """A non-Claude model that takes pictures (Claude: always, through its adapter)."""
    m = str(model or "").lower()
    return provider in ("deploy", "deepseek") and any(m.endswith(x) for x in SEEING_MODELS)


def _strip_tool_images(messages: list) -> list:
    """A tool result may carry the screen look as a picture (core/turn/eyes.py), and so may the user-turn message of a look
    that rode ahead with the turn (core/turn/look_ahead.py): only the Claude adapter renders it. Another provider (a backup
    brain, which cannot see) gets the text plus a note that the picture was left out."""
    out = None
    for i, m in enumerate(messages):
        c = m.get("content") if isinstance(m, dict) else None
        if m.get("role") in ("tool", "user") and isinstance(c, list) and any(isinstance(p, dict) and p.get("type") == "image_url" for p in c):
            if out is None:
                out = list(messages)
            text = "\n".join(str(p.get("text") or "") for p in c if isinstance(p, dict) and p.get("type") == "text")
            out[i] = {**m, "content": f"{text}\n[Ekran görüntüsü bu modele iletilemedi: bu model görüntü alamıyor.]".strip()}
    return out if out is not None else messages


def _function_tools_only(tools: list) -> list:
    """An Anthropic-defined tool (the native `computer` tool, core/hands/computer_tool.py) exists only on Claude: a backup
    provider gets the plain function tools (a Bedrock 400 falling through to DeepSeek must not carry it)."""
    return [t for t in tools if not isinstance(t, dict) or "function" in t or t.get("type") in (None, "function")]


def _prepare(provider: str, purpose: str, kw: dict) -> dict:
    """Sağlayıcıya özel istek hazırlığı: DeepSeek thinking modu; Claude'a amaç (rol profili seçimi)."""
    out = dict(kw)
    session_digest = out.pop("_session_digest", False)
    if provider != "gemini" and isinstance(out.get("messages"), list):
        out["messages"] = _strip_gemini_extras(out["messages"])
    if is_claude_provider(provider):
        # Bağdaştırıcı bu özel anahtarla düşünme/effort profilini seçer ve istekten çıkarır.
        out["_lucy_purpose"] = purpose
        return out
    out.pop("_lucy_no_dyn_cache", None)
    turn_effort = ""
    if isinstance(out.get("messages"), list):
        turn_effort = _extract_effort_mark(out["messages"])
        msgs = _strip_cache_marks(_strip_effort_marks(out["messages"]))
        out["messages"] = msgs if model_sees(provider, str(out.get("model") or "")) else _strip_tool_images(msgs)
    if isinstance(out.get("tools"), list):
        out["tools"] = _function_tools_only(out["tools"])
        if not out["tools"]:
            out.pop("tools")
            out.pop("tool_choice", None)
            out.pop("parallel_tool_calls", None)
    if provider == "deploy":
        # Deploy's DeepSeek Flash reasons at "high" by default (docs.deploy.com/reasoning): off where the purpose wants no
        # thinking (a JSON budget would be eaten), "max" where nobody waits for the answer (her work, summaries, diary:
        # Eray 2026-12-15 "deepseek 1214 iyi bir model, maxta kullanabilirsin"; reasoning output is $0.35 per 1M), "high"
        # elsewhere ("sürekli yüksekte kullanmak mantıklı olmaz mı"): measured 12-15 on a chat question, low / high / max
        # all gave the first word in 1.8-3.0 s (the model sizes its thinking to the question); only none is faster
        # (0.8 s), and that is kept where latency or a JSON budget decides.
        # Extracting yesterday's conversation needs visible text. Max reasoning exhausted even 4096
        # tokens without returning a summary. Other summarize calls keep their existing profile.
        if purpose in NO_THINKING_PURPOSES or (purpose == "summarize" and session_digest):
            effort = "none"
        elif purpose in DEPLOY_HANDS_EFFORT:
            effort = DEPLOY_HANDS_EFFORT[purpose]   # her hands: every step is waited for
        elif purpose in DEPLOY_PLANNER_EFFORT:
            effort = DEPLOY_PLANNER_EFFORT[purpose]
        elif _is_work(purpose) or purpose in DEPLOY_MAX_PURPOSES:
            effort = "max"
        elif purpose == "chat" and turn_effort in _DEPLOY_CHAT_EFFORT:
            effort = _DEPLOY_CHAT_EFFORT[turn_effort]
        else:
            effort = "high"
        out.setdefault("reasoning_effort", effort)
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
    asked = (slot.provider, model)   # the pair the chain asked for (a Claude server-side fallback may answer as another)
    if not ok and exc is not None:
        _penalize(slot, exc, purpose=purpose)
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
        served = str(getattr(resp, "model", "") or "") if resp is not None else ""
        if slot.provider == "anthropic" and served and served != model:
            # The API's server-side fallback (`fallbacks: "default"`) answered with ANOTHER Claude: that model's tokens
            # are billed on the console, so the ledger prices the served one and the digest shows the switch.
            _warn_once(("served", model, served), f"SERVED MODEL DIFFERS: asked {model}, the API answered with {served} "
                       f"({purpose}); priced as {served}")
            model = served
        _record_cost(slot.provider, model, usage, purpose)
    if ok and purpose in SPOKEN_TALLY and is_claude_provider(slot.provider):
        try:   # day digest: which model served the spoken paths, and when (6i)
            metrics.note_spoken_model(purpose, model)
        except Exception:  # noqa: BLE001 — day-digest bookkeeping never breaks a call
            _swallowed()
    log.debug(f"llm {slot.provider}#{slot.key_id} {model} {purpose} {secs:.2f}s ok={ok}")
    try:   # backup-brain bookkeeping (core/brain_fallback): the brain's failures and recoveries, a dead free model id
        from core import brain_fallback
        from core import model_policy
        if asked in model_policy.brain_pairs():
            if ok:
                brain_fallback.note_primary_ok()
            elif not _is_request_fault(exc):   # a refused request is not an outage of the brain
                brain_fallback.note_primary_failure(exc)
        elif not ok:
            brain_fallback.note_free_failure(slot.provider, model, exc)
    except Exception:  # noqa: BLE001 - bookkeeping never breaks a call
        _swallowed()


def _record_partial(slot: _Slot, purpose: str, model: str, usage, stream) -> None:
    """Tokens (and cost) of a stream closed before its end: only the token ledger, no call/health bookkeeping."""
    try:
        if usage is None:
            part = getattr(stream, "partial_usage", None)
            usage = part() if callable(part) else None
        if usage is None:
            return
        metrics.record_llm(slot.provider, purpose, usage)
        _record_cost(slot.provider, model, usage, purpose)
    except Exception:  # noqa: BLE001 - bookkeeping never breaks a call
        _swallowed()


def anthropic_key() -> str:
    """The Claude key: `ANTHROPIC_API_KEY`, or `CLAUDE_API_KEY` (the name Eray used in `.env`, 2026-11-28)."""
    return (os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_API_KEY") or "").strip()


# Budget shape (2026-11-29, Eray: "günlük 3 $ sınır bitince bir anda kapanmasın ... kendi işleri için aylık limiti
# olması lazım"). Eray's own turns (chat, understand, router, vision, recovery) and the red-line judge
# (kirmizi_cizgi) are never touched by any of it.
# - Daily soft line (`metrics.daily_limit_usd`; floating = what the monthly ceiling has left ÷ days left, or the fixed
#   `llm.daily_budget_usd` override): past it she is in ECONOMY MODE (`economy()`), not cut off and never
#   moved to weak fallback models (only pure spoken conversation goes to Haiku, 6i): her life loop takes fewer urge-only looks (`self_loop`), optional evaluations wait
#   (`BUDGET_DEFER`, e.g. the acquaintance evaluation), the state is a fact in her snapshot and on the day card.
# - Her own work (missions, research, learning) spends from a MONTHLY pool (`llm.own_work_monthly_usd`): unevenly if
#   she wants (a big session one day, nothing the next); balance and days left are in her snapshot (`own_work_pool`).
#   An empty pool pauses her own work resumably (`BudgetPaused`). Work Eray asked for is not hers and never paused.
# - Monthly ceiling (`llm.monthly_ceiling_usd`): the source of the floating daily line. Past it only her OWN work
#   pauses until the month turns (and the daily line is 0: economy all the time); her mind, Eray's turns and requests
#   and the judge go on. The runaway-loop fuse is the only hard stop.
SPOKEN_TALLY = frozenset({"chat", "live", "yasam"})   # purposes whose serving model the day digest shows
BUDGET_AMBIENT = frozenset({"live", "tanima", "yasam", "yasam_kapi", "summarize", "observer", "critic", "gunluk"})
BUDGET_WORK = frozenset({"learn", "research", "research_routine", "research_extract", "planner", "kendi_plani"})
BUDGET_BACKGROUND = BUDGET_AMBIENT | BUDGET_WORK
BUDGET_DEFER = frozenset({"tanima"})   # optional evaluations that wait in economy mode (nothing is lost; evidence kept)
_budget = {"day": None, "tripped": False, "spent": 0.0, "limit": 0.0, "month": None, "own_tripped": False,
           "ceiling_tripped": False}
_reset_hooks: list = []


def _is_work(purpose: str) -> bool:
    return purpose in BUDGET_WORK or purpose.startswith(("research", "mission_"))


def _is_ambient(purpose: str) -> bool:
    return purpose in BUDGET_AMBIENT


def _is_background(purpose: str) -> bool:
    return _is_ambient(purpose) or _is_work(purpose)


def on_budget_reset(fn) -> None:
    """Register a no-argument callback fired once when a tripped budget resets (a new day ends economy mode, a new
    month refills her pool): paused work may resume."""
    if fn not in _reset_hooks:
        _reset_hooks.append(fn)


def _lucy_own_work(purpose: str) -> bool:
    """Is this work call Lucy's own (pausable)? Scope set by the engine wins; else the thread's provenance (Eray's
    request / Lucy's goal); with no provenance at all `planner` (Eray's task planning) is Eray's, the rest is hers."""
    own = scoped_own()
    if own is not None:
        return own
    try:
        from core.turn import provenance

        y = provenance.current()
    except (ImportError, AttributeError):
        _swallowed()
        y = None
    if y is not None:
        return y.kaynak != "eray_istegi"
    return purpose != "planner"


def _fire_resets() -> None:
    for fn in list(_reset_hooks):
        try:
            fn()
        except (OSError, ValueError, TypeError, RuntimeError, AttributeError):   # a hook never breaks a call
            _swallowed()


def over_budget(now_day: str | None = None) -> bool:
    """True once today's recorded spend exceeds the daily line (`metrics.daily_limit_usd`: floating = what the monthly
    ceiling has left ÷ days left; `llm.daily_budget_usd` > 0 fixes it, < 0 turns it off): economy mode, not a
    cut-off. Logs the trip and the daily reset."""
    fire = False
    try:
        limit = metrics.daily_limit_usd()
        day = now_day or metrics._today()
        if _budget["day"] != day:
            if _budget["tripped"]:
                log.info("LLM daily soft budget reset (%s): economy mode ends", day)
                fire = True
            _budget["day"], _budget["tripped"] = day, False
        if limit is None:
            return False
        spent = metrics.today_cost_usd()
        _budget["spent"], _budget["limit"] = spent, limit
        over = spent > limit
        if over and not _budget["tripped"]:
            _budget["tripped"] = True
            log.warning("LLM daily soft budget passed: spent $%.2f > $%.2f. ECONOMY MODE until the reset: fewer "
                        "own-initiative looks, optional evaluations wait (%s); pure spoken conversation on Haiku (llm.economy_haiku); Eray's tool/task turns "
                        "and the red-line judge unchanged", spent, limit, ", ".join(sorted(BUDGET_DEFER)))
        return over
    except Exception:  # noqa: BLE001 — the budget check never breaks a call
        _swallowed()
        return False
    finally:
        if fire:
            _fire_resets()


def economy() -> bool:
    """Economy mode (today past the soft daily budget). The one answer her life loop, her snapshot and the day card
    read."""
    return over_budget()


def _budget_key() -> str:
    """What the trips of her own-work pool / the ceiling reset on: the month, or — while a budget period runs — the
    period itself (Dec 1 inside a week must not refill her pool)."""
    per = metrics.period()
    if per is not None and per["durum"] == "surer":
        return "P" + per["bas"]
    return metrics._today()[:7]


def _month_check() -> None:
    month = _budget_key()
    if _budget["month"] != month:
        fire = _budget["own_tripped"] or _budget["ceiling_tripped"]
        _budget["month"], _budget["own_tripped"], _budget["ceiling_tripped"] = month, False, False
        if fire:
            log.info("LLM month turned (%s): her own-work pool is full again; background resumes", month)
            _fire_resets()


def over_ceiling() -> bool:
    """Past the monthly ceiling (`llm.monthly_ceiling_usd`, 0 = off): her own work pauses (`budget_gate`)."""
    try:
        _month_check()
        per = metrics.period()
        if per is not None and per["durum"] == "surer":
            cap, spent = per["tavan"], per["harcanan"]
        else:
            cap = float(_config.get("llm.monthly_ceiling_usd"))
            if cap <= 0:
                return False
            spent = metrics.month_cost_usd()
        over = spent > cap
        if over and not _budget["ceiling_tripped"]:
            _budget["ceiling_tripped"] = True
            log.warning("LLM monthly ceiling passed: $%.2f > $%.2f. Her OWN work pauses until the month turns and the "
                        "daily line is 0 (economy mode all the time); her mind, Eray's chat/requests and the "
                        "red-line judge continue", spent, cap)
        return over
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()
        return False


def own_work_pool(now: float | None = None) -> tuple[float, float, int]:
    """(left $, pool $, days left in the month) of her own-work pool (`llm.own_work_monthly_usd`; pool 0 = off ->
    (inf, 0, days))."""
    import calendar
    from datetime import date

    d = date.fromtimestamp(now) if now is not None else date.today()
    days_left = calendar.monthrange(d.year, d.month)[1] - d.day + 1
    try:
        _month_check()
        per = metrics.period()
        if per is not None and per["durum"] in ("once", "surer") and per["kendi"] > 0:   # her share INSIDE the period
            pool, days_left = per["kendi"], max(1, per["kalan_gun"])
            # before the period starts, what her own work already spent this month eats the share (conservative)
            left = max(0.0, pool - (per["kendi_harcanan"] if per["durum"] == "surer" else metrics.month_own_work_usd()))
            if left <= 0 and not _budget["own_tripped"]:
                _budget["own_tripped"] = True
                log.warning("LLM own-work share of the period spent ($%.2f): her own work PAUSES until the period ends",
                            pool)
            return left, pool, days_left
        pool = float(_config.get("llm.own_work_monthly_usd"))
        if pool <= 0:
            return float("inf"), 0.0, days_left
        left = max(0.0, pool - metrics.month_own_work_usd())
        if left <= 0 and not _budget["own_tripped"]:
            _budget["own_tripped"] = True
            log.warning("LLM own-work pool of the month spent ($%.2f): her own work PAUSES until the month turns",
                        pool)
        return left, pool, days_left
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()
        return float("inf"), 0.0, days_left


def own_work_paused() -> bool:
    """Is Lucy's own work paused (her monthly pool spent, or the monthly ceiling passed)? The one source her snapshot
    and her own-goal decision read. Her mind and Eray's requests are not affected."""
    return over_ceiling() or own_work_pool()[0] <= 0


def fuse_tripped() -> bool:
    """The DOLLAR fuse (`metrics.fuse_usd_state`): background spend of the last hour is far above the day line's hourly
    share. Background purposes pause; Eray's chat / requests and the judge never read this."""
    try:
        return bool(metrics.fuse_usd_state()["atti"])
    except Exception:  # noqa: BLE001
        _swallowed()
        return False


def budget_gate(purpose: str) -> None:
    """Raise `BudgetPaused` for: her OWN work once her monthly pool is spent or the monthly ceiling is passed; an
    optional evaluation (`BUDGET_DEFER`) in economy mode. Her mind (`yasam` and the other ambient purposes), Eray's
    turns and requests and the judge never stop here (2026-11-29: the ceiling no longer silences her mind; the
    runaway-loop fuse is the only hard stop)."""
    if not _is_background(purpose):
        return
    if (_is_ambient(purpose) or _lucy_own_work(purpose)) and fuse_tripped():
        st = metrics.fuse_usd_state()
        raise BudgetPaused(purpose, st["saat_harcama"], float(st["esik"] or 0.0))
    if purpose in BUDGET_DEFER and economy():
        raise BudgetPaused(purpose, _budget["spent"], _budget["limit"])
    if _is_work(purpose) and _lucy_own_work(purpose):
        if over_ceiling():
            raise BudgetPaused(purpose, metrics.month_cost_usd(), float(_config.get("llm.monthly_ceiling_usd")))
        left, pool, _days = own_work_pool()
        if left <= 0:
            raise BudgetPaused(purpose, metrics.month_own_work_usd(), pool)


def explicit_pair(model: str | None) -> tuple[str, str] | None:
    """A caller's explicit model: `provider:model` or a bare id whose provider the id tells (`infer_provider`)."""
    if not model:
        return None
    prov, sep, rest = str(model).partition(":")
    if sep and rest and prov in _SPECS:
        return (prov, rest)
    prov = infer_provider(model)
    return (prov, str(model)) if prov else None


def build_chain(purpose: str, model: str | None = None) -> list[tuple[str, str]]:
    """The explicit model (if any) + the purpose's chain (`model_policy.chain_for`, derived from its role); the backup
    pool comes in the order `brain_fallback.candidates` gives for this call (keyed, dead ids skipped, healthy first).
    Providers without a usable key drop out."""
    chain: list[tuple[str, str]] = []
    explicit = explicit_pair(model)
    if explicit:
        chain.append(explicit)
    try:
        from core import brain_fallback

        pool = brain_fallback.candidates(purpose)
    except Exception:  # noqa: BLE001 - ordering never breaks a call: the static pool
        _swallowed()
        pool = None
    for pair in chain_for(purpose, backup=pool):
        if pair not in chain:
            chain.append(pair)
    if purpose == "spine":
        explicit_claude = bool(explicit and is_claude_provider(explicit[0]))
        if not explicit_claude:
            chain = [p for p in chain if not is_claude_provider(p[0])]
        seeing = [p for p in chain if (explicit is not None and p == explicit) or model_sees(p[0], p[1])]
        if seeing:
            chain = seeing
    chain = [p for p in chain if _provider_allowed(p[0])]
    usable = [p for p in chain if has_keys(p[0])]
    return usable or chain[:1]


def _note_served(chain, idx: int, provider: str, model_name: str, purpose: str, request_fault: bool = False,
                 explicit: tuple[str, str] | None = None) -> None:
    """An answer: brain_fallback decides whether it was a fall below the brain (a brain-role purpose answered by another
    pair). `request_fault`: the brain refused THIS request (HTTP 400/413), it was not unavailable: no backup period.
    `explicit`: the pair the caller asked for by name; its own answer is no fall (live 12-15: the hands executor asked
    for DeepSeek by name and every job put Lucy into "backup brain" with Bedrock up, telling her her brain had changed)."""
    if explicit and (provider, model_name) == tuple(explicit):
        return
    if not request_fault:
        try:
            from core import brain_fallback
            brain_fallback.note_served(provider, model_name, purpose)
        except Exception:  # noqa: BLE001 - bookkeeping never breaks a call
            _swallowed()


class _Resp:
    """Streaming'de son parçadan toplanan usage için küçük taşıyıcı."""

    __slots__ = ("usage",)

    def __init__(self, usage=None):
        self.usage = usage


def _stream_iter(purpose, start_index, kw, timeout, chain, trace_ctx=None, seen=None):
    """Akışı zincirdeki adaylar üzerinden dener; ilk parça gelmeden hata olursa sonrakine geçer."""
    last = None
    for idx in range(start_index, len(chain)):
        provider, model_name = chain[idx]
        if not _provider_allowed(provider):
            continue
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
        trace = request_trace.start(trace_ctx, provider, idx + 1, True, kw2)
        outcome = "error"
        ended = None
        try:
            stream = request_trace.dispatch(trace, slot.client.chat.completions.create,
                                            timeout=_stream_timeout(timeout), stream=True, **kw2)
            try:
                for chunk in stream:
                    if not got:
                        if trace is not None:
                            trace.first_chunk()
                        if seen is not None:
                            seen.note(provider)
                    got = True
                    u = getattr(chunk, "usage", None)
                    if u is not None:
                        usage = u
                    yield chunk
            except GeneratorExit:
                # The reader closed the stream early (the speculative chat stream discarded when understanding says
                # "tool", a barge-in): the provider still bills the prompt and the output so far, but no usage chunk
                # came. 2026-11-30: every tool turn started such a stream and its cost was in no ledger.
                outcome = "closed"
                ended = time.monotonic() if trace is not None else None
                _record_partial(slot, purpose, model_name, usage, stream)
                raise
            ended = time.monotonic() if trace is not None else None
            _record(slot, purpose, model_name, t0, _Resp(usage), ok=True)
            _note_served(chain, idx, provider, model_name, purpose, explicit=explicit_pair(kw.get("model")))
            outcome = "ok" if got else "empty"
            return
        except Exception as exc:
            ended = time.monotonic() if trace is not None else None
            last = exc
            _record(slot, purpose, model_name, t0, None, ok=False, exc=exc)
            if got:
                # Yarım kalan akışı yeniden denemek çift cevap üretir; burada dur.
                log.warning(f"{purpose}: akış yarıda kesildi ({type(exc).__name__}); tekrar denenmiyor")
                return
            log.warning(f"{purpose}: {provider}/{model_name} akışı başlamadı, sıradaki denenecek")
            continue
        finally:
            if trace is not None:
                trace.finish(outcome, ended)
    if last is not None:
        raise last
    if allowed_providers() is not None:
        raise _isolation_error(purpose)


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
    reset_fuse_for_tests()


class Offline(ConnectionError):
    """She is offline (`core/net_state`): no provider is tried. A connection error callers already handle."""


def _offline_gate(purpose: str) -> None:
    """Slice 6h: while `core/net_state` confirms the network is down, a model call cannot succeed; walking six providers
    would only write ~18 log lines per call. One clear error instead; calls proceed normally when the network returns."""
    try:
        from core import net_state

        down = net_state.offline()
    except ImportError:
        _swallowed()
        return
    if down:
        raise Offline(f"internet yok (net_state): '{purpose}' çağrısı yapılmadı; bağlantı gelince kendiliğinden devam eder")


def create(purpose="chat", timeout=None, **kw):
    """LLM çağrısı: zincirdeki sağlayıcıları sırayla dener, ilk başarılı yanıtı döndürür.

    OpenAI `chat.completions.create` ile aynı parametreleri alır (model, messages, tools, ...).
    """
    _offline_gate(purpose)
    fuse_check(purpose)
    budget_gate(purpose)
    _LAST_SERVED.pair = None
    stream = bool(kw.pop("stream", False))
    chain = build_chain(purpose, kw.get("model"))
    if not kw.get("model"):   # 6i: speech paths (pure conversation) on Haiku, decided per call
        try:
            from core import model_policy

            chain = model_policy.speech_adjust(purpose, chain, kw)
        except Exception:  # noqa: BLE001 - the policy never breaks a call
            _swallowed()
    chain = _healthy_first([pair for pair in chain if _provider_allowed(pair[0])])
    if allowed_providers() is not None and not any(has_keys(p) for p, _ in chain):
        raise _isolation_error(purpose)
    timeout = timeout_for(purpose, timeout)
    trace_ctx = telemetry.capture_context() if purpose == "chat" and telemetry.current_requests() is not None else None
    seen = _CHAT_PROVIDER.get() if purpose == "chat" else None
    if stream:
        return _stream_iter(purpose, 0, kw, timeout, chain, trace_ctx, seen)

    last = None
    request_fault = False   # Claude refused this request (400/413): the answer of a later candidate is not an outage
    for idx, (provider, model_name) in enumerate(chain):
        if not _provider_allowed(provider):
            continue
        if idx < len(chain) - 1 and _all_cooling(provider) and any(not _all_cooling(p) for p, _m in chain[idx + 1:]):
            continue   # every key of it is cooling (e.g. it just timed out): the ready backup answers first
        slot = _pick(provider)
        if slot is None:
            continue
        kw2 = _prepare(provider, purpose, {**kw, "model": model_name})
        kw2["model"] = model_name
        t0 = time.monotonic()
        max_retries = len(_SPINE_RETRY_DELAYS) if purpose == "spine" else 0
        resp = None
        last_exc = None
        for attempt in range(max_retries + 1):
            trace = request_trace.start(trace_ctx, provider, idx + 1, False, kw2)
            try:
                resp = request_trace.dispatch(trace, slot.client.chat.completions.create, timeout=timeout, **kw2)
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                if attempt < max_retries and _is_transient_error(exc):
                    delay = _SPINE_RETRY_DELAYS[attempt]
                    log.warning(f"{purpose}: {provider}/{model_name} geçici hata ({type(exc).__name__}: {str(exc)[:60]}); "
                                f"{delay:.2f}s sonra tekrar ({attempt + 1}/{max_retries})")
                    time.sleep(delay)
                    continue
                break
            finally:
                if trace is not None:
                    trace.finish("ok" if resp is not None else "error" if last_exc is not None else "empty")
        if last_exc is None and resp is not None:
            served = str(getattr(resp, "model", "") or "")
            served_model = served if (slot.provider == "anthropic" and served and served != model_name) else model_name
            _LAST_SERVED.pair = (provider, served_model)
            if seen is not None:
                seen.note(provider)
            _record(slot, purpose, model_name, t0, resp, ok=True)
            _note_served(chain, idx, provider, model_name, purpose, request_fault, explicit=explicit_pair(kw.get("model")))
            return resp
        exc = last_exc
        last = exc
        _record(slot, purpose, model_name, t0, None, ok=False, exc=exc)
        if is_claude_provider(provider) and _is_request_fault(exc):
            request_fault = True
            if _drop_pictures(kw):   # a picture was part of the refused request: this model once more, without it
                chain.insert(idx + 1, (provider, model_name))
        log.warning(f"{purpose}: {provider}/{model_name} başarısız ({type(exc).__name__}: {str(exc)[:80]}) -> sıradaki")
        continue
    if last is None and allowed_providers() is not None:
        raise _isolation_error(purpose)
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
