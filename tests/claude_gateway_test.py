"""Adım 2 / Task 2 (model switch, 2026-12-15) — Claude beyni ağ geçidinde: `llm.brain_model` ayarı, anthropic slotu,
rol zincirleri, profil.

Ağ yok: anthropic slotları gerçek SDK + sahte HTTP taşıyıcıyla (httpx2.MockTransport) kurulur, öteki sağlayıcılar sahte
istemcidir. Anahtarlar sahte ("test-key", "x"). Denetlenen:
- Beyin tek ayar (`LUCY_BRAIN`, `provider:model`); `gw.brain()` ondan TÜRER ("claude" ilk çift anthropic|bedrock ise).
- Rol zincirleri: brain = beyin + yedek havuzu; brain_only = yalnız beyin (zayıf model yok); cheap = yalnız havuz;
  written = agents.json'daki yazılı zincir (kırmızı çizgi yargıcı).
- Slot = `AnthropicChatAdapter`; `_prepare` yalnız anthropic'e `_lucy_purpose` ekler; uçtan uca `create` + metrics;
  429 + retry-after → soğuma ve sıradaki sağlayıcı.
- `model_policy`: fiyatlar, rol tablosu, `anthropic_profile` (thinking + effort; model alanı yok).
"""
import json
import logging
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

logging.disable(logging.WARNING)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="claude_gw_"))

import anthropic  # noqa: E402
import httpx2  # noqa: E402

from config.settings import DEEPSEEK_MODEL, OPENROUTER_VISION_MODEL  # noqa: E402
from core import config  # noqa: E402
from core import llm_gateway as gw  # noqa: E402
from core import metrics  # noqa: E402
from core import model_policy as mp  # noqa: E402
from core.llm.providers import anthropic_provider as AP  # noqa: E402

metrics.USAGE_PATH = Path(tempfile.mkdtemp()) / "usage.json"
metrics._usage = None

PASS = 0
SONNET = "claude-sonnet-5-5"
OPUS = "claude-opus-5-5"
DS = DEEPSEEK_MODEL
OR_FLASH = "deepseek/deepseek-v4.1-flash-1017"
OR_LLAMA = "meta-llama/llama-3.1-8b-instruct"
GEM = "gemini-3.5-flash-lite"
GEM3 = "gemini-3-flash-preview"
GROQ = "openai/gpt-oss-120b"

# Per-purpose Claude request profile (thinking, effort); the MODEL is no longer part of it (it comes from the chain).
LOW = ("understand", "live", "router", "observer")
CONVERSE = ("summarize", "vision")
DEEP = ("planner", "recovery", "mission_planner_deep", "mission_critic_deep")
TABLE = {
    **{p: ({"type": "between_tools"}, "low") for p in LOW},
    **{p: ({"type": "between_tools"}, "medium") for p in CONVERSE},
    **{p: ({"type": "adaptive"}, "high") for p in DEEP},
    # 2026-11-29 evening: the advisor made Lucy sit silent 17 s mid-turn at high effort; medium.
    "advisor": ({"type": "adaptive"}, "medium"),
    # 2026-12-13 (audit D8): the critic reasons before its verdict: adaptive.
    "critic": ({"type": "adaptive"}, "high"),
    "mission_planner": ({"type": "adaptive"}, "high"),
    "mission_critic": ({"type": "adaptive"}, "high"),
    "learn": ({"type": "adaptive"}, "medium"),
    "mission_worker": ({"type": "adaptive"}, "high"),
    # step 3 of "one set of hands": chat + its tool loop think adaptively; per-turn effort is a per-message level
    "chat": ({"type": "adaptive"}, "medium"),
}
BRAIN_ROLE = ("chat", "live", "gunluk")
BRAIN_ONLY = ("vision", "play", "yasam_kapi")
# Purposes written as cheap (any other / unknown purpose is cheap too).
CHEAP = tuple(p for p in TABLE if p not in BRAIN_ROLE + BRAIN_ONLY) + ("__bilinmeyen__",)


def _dedupe(chain):
    out = []
    for p in chain:
        if p not in out:
            out.append(p)
    return out


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# ---------------------------------------------------------------- ortam yalıtımı

_ENV_KEYS = (["DEEPSEEK_API_KEY"] + [f"DEEPSEEK_API_KEY_{i}" for i in range(2, 11)]
             + ["GROQ_API_KEY", "GEMINI_API_KEY", "GEMINI_API_KEY2", "GOOGLE_API_KEY", "OPENROUTER_API_KEY",
                "ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "ANTHROPIC_WORKSPACE_ID", "ANTHROPIC_BASE_URL",
                "LUCY_BRAIN", "LUCY_CHEAP", "LUCY_DEEP"]
             + ["DEPLOY_API_KEY"] + [f"DEPLOY_API_KEY_{i}" for i in range(1, 11)]   # Deploy keys stay out of the fakes
             + ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"])   # and AWS (Bedrock) keys
_SAVED_ENV = {k: os.environ.get(k) for k in _ENV_KEYS}
ALL_KEYS = {"DEEPSEEK_API_KEY": "x", "GROQ_API_KEY": "x", "GEMINI_API_KEY": "x", "OPENROUTER_API_KEY": "x",
            "ANTHROPIC_API_KEY": "test-key"}


def _reset_slots():
    gw.reset_for_tests()


_BRAINS = {"claude": f"anthropic:{SONNET}", "deepseek": f"deepseek:{DS}"}


def env(brain=None, **keys):
    """Sağlayıcı anahtarlarını ve beyni (`LUCY_BRAIN`) yalnız verilenlerle kurar; slot önbelleğini sıfırlar.
    `brain`: "claude" | "deepseek" | a `provider:model` string; None = the default brain (Bedrock Sonnet)."""
    for k in _ENV_KEYS:
        os.environ.pop(k, None)
    for k, v in keys.items():
        os.environ[k] = v
    if brain is not None:
        os.environ["LUCY_BRAIN"] = _BRAINS.get(brain, brain)
    _reset_slots()


def restore_env():
    for k, v in _SAVED_ENV.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    _reset_slots()


# ---------------------------------------------------------------- sahte taşıyıcı / slot

class Fake:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def handler(self, request):
        self.requests.append({"body": json.loads(request.content.decode("utf-8")), "headers": dict(request.headers)})
        r = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        return httpx2.Response(r.status_code, headers=r.headers, content=r.content)

    @property
    def body(self):
        return self.requests[-1]["body"]

    def adapter(self):
        client = anthropic.Anthropic(api_key="test-key", max_retries=0,
                                     http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(self.handler)))
        return AP.AnthropicChatAdapter(api_key="test-key", client=client)


def message(text, model=SONNET):
    return httpx2.Response(200, json={
        "id": "msg_test", "type": "message", "role": "assistant", "model": model,
        "content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 0,
                  "cache_creation_input_tokens": 0},
    })


class _FakeCompletions:
    def __init__(self):
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(usage=None, model=kw.get("model"),
                               choices=[SimpleNamespace(message=SimpleNamespace(content="yedek"))])


def slot(provider, client):
    s = gw._Slot.__new__(gw._Slot)
    s.provider, s.key_id, s.client = provider, "1", client
    s.cooldown, s.errors, s.calls, s.disabled = 0.0, 0, 0, False
    return s


def fake_openai_slot(provider):
    return slot(provider, SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions())))


def install(mapping):
    with gw._LOCK:
        gw._slots.clear()
        gw._slots.update(mapping)
        gw._rr.clear()
        for name in mapping:
            gw._rr[name] = 0


# ---------------------------------------------------------------- testler: geçiş anahtarı

def test_ayar_varsayilan():
    env()
    check(config.get("llm.brain_model") == "bedrock:eu.anthropic.claude-sonnet-4-6", f"beyin varsayılanı: {config.get('llm.brain_model')}")
    check(config.get("llm.cheap_model") == "deploy:deepseek-ai/deepseek-v4.1-flash-1214,deploy:deepseek-ai/deepseek-v4.1-flash-1017",
          "ucuz model varsayılanı (1214 önde, 1017 yedek: 12-16 ölçümü)")
    check(config.get("llm.deep_model") == "" and mp.deep_model() is None, "derin model varsayılanı boş")
    for key, envname in (("llm.brain_model", "LUCY_BRAIN"), ("llm.cheap_model", "LUCY_CHEAP"), ("llm.deep_model", "LUCY_DEEP")):
        check(config.SETTINGS[key].env == envname, f"{key} env adı: {config.SETTINGS[key]}")
    check("llm.brain" not in config.SETTINGS, "eski llm.brain anahtarı kalktı")
    check(gw.brain() == "claude", "brain() varsayılan (Bedrock Claude) → claude")
    # brain() is DERIVED from the setting's first pair: claude iff anthropic|bedrock.
    for raw, want in ((f"anthropic:{SONNET}", "claude"), ("bedrock:eu.anthropic.claude-sonnet-4-6", "claude"),
                      (f"deepseek:{DS}", "deepseek"), ("deploy:deepseek-ai/deepseek-v4.1-flash-1214", "deepseek"),
                      (f"gemini:{GEM}", "deepseek")):
        os.environ["LUCY_BRAIN"] = raw
        check(gw.brain() == want, f"brain({raw!r}) == {want}: {gw.brain()}")
    os.environ["LUCY_DEEP"] = f"anthropic:{OPUS}"
    check(mp.deep_model() == f"anthropic:{OPUS}", f"deep_model: {mp.deep_model()}")
    # An empty env value means the default, so "empty cheap model = the brain" is checked on the setting itself.
    orig = config.get
    config.get = lambda key, *a, **k: "" if key == "llm.cheap_model" else orig(key, *a, **k)
    try:
        check(mp.cheap_pairs() == mp.brain_pairs(), "boş ucuz model = beyin")
    finally:
        config.get = orig


def test_brain_deepseek():
    env(brain="deepseek", **ALL_KEYS)
    chain = gw.build_chain("chat")
    check(chain[0] == ("deepseek", DS), f"chat zinciri deepseek beyniyle başlar: {chain}")
    for purpose in list(TABLE) + ["__bilinmeyen__"]:
        check(all(p != "anthropic" for p, _ in gw.build_chain(purpose)), f"{purpose}: anthropic yok")


def test_rol_zincirleri():
    """Rol → zincir: brain = beyin + havuz; brain_only = yalnız beyin; cheap = yalnız havuz (beyin yok)."""
    from core import brain_fallback as bf
    free = {(p, m) for p, m, _l in bf.FREE_CANDIDATES}
    for name, brain in (("claude", ("anthropic", SONNET)), ("deepseek", ("deepseek", DS))):
        env(brain=name, **ALL_KEYS)   # no Deploy key: the cheap model drops out, the pool is the free candidates
        for purpose in BRAIN_ROLE:
            chain = gw.build_chain(purpose)
            check(mp.role_of(purpose) == "brain" and chain[0] == brain, f"{name} {purpose}: beyin başta: {chain}")
            check(len(chain) > 1 and all(pair in free for pair in chain[1:]), f"{name} {purpose}: yedekler ücretsiz: {chain}")
        for purpose in BRAIN_ONLY:
            check(mp.role_of(purpose) == "brain_only" and gw.build_chain(purpose) == [brain],
                  f"{name} {purpose}: yalnız beyin (zayıf yedek yok): {gw.build_chain(purpose)}")
        for purpose in CHEAP:
            chain = gw.build_chain(purpose)
            check(mp.role_of(purpose) == "cheap" and brain not in chain and chain and all(pair in free for pair in chain),
                  f"{name} {purpose}: yalnız havuz, beyin yok: {chain}")
    # Paid DeepSeek is never a silent backup of a Claude brain; the judge keeps its own written chain.
    env(brain="claude", **ALL_KEYS)
    check(all(p != "deepseek" for p, _ in gw.build_chain("chat")), "ücretli DeepSeek Claude beyninin yedeği değil")
    judge = gw.build_chain("kirmizi_cizgi")
    check(mp.role_of("kirmizi_cizgi") == "written" and judge[0] == ("anthropic", SONNET)
          and ("deepseek", DS) in judge, f"yargıç yazılı zincirini korur: {judge}")
    # The written chain is unchanged by the brain setting.
    env(brain="deepseek", **ALL_KEYS)
    check(gw.build_chain("kirmizi_cizgi") == judge, "yargıç zinciri beyin ayarından etkilenmez")


def test_acik_model_deepseek():
    env(**ALL_KEYS)
    check(gw.build_chain("chat", "deepseek-v4-pro")[0] == ("deepseek", "deepseek-v4-pro"), "açık deepseek modeli başta")
    check(gw.build_chain("chat", f"deepseek:{DS}")[0] == ("deepseek", DS), "açık provider:model çifti başta")


def test_brain_claude():
    env(brain="claude", **ALL_KEYS)
    check(gw.build_chain("chat")[0] == ("anthropic", SONNET), f"chat: {gw.build_chain('chat')}")
    # Claude is the brain only: the understanding / planning purposes are cheap-role and carry no Claude.
    check(all(p != "anthropic" for p, _ in gw.build_chain("planner")), f"planner Claude'suz: {gw.build_chain('planner')}")
    check(gw.build_chain("vision") == [("anthropic", SONNET)], "vision yalnız Claude (hata avı A3)")


def test_anahtar_yoksa_atlanir():
    from core import brain_fallback as bf
    keys = dict(ALL_KEYS)
    keys.pop("ANTHROPIC_API_KEY")
    env(brain="claude", **keys)
    chain = gw.build_chain("chat")
    check(chain[0][0] != "anthropic", f"anahtarsız Claude atlanır: {chain}")
    free = {(p, m) for p, m, _l in bf.FREE_CANDIDATES}
    check(chain[0] in free, f"ücretsiz yedek devralır (ücretli DeepSeek değil): {chain}")
    check(gw.has_keys("anthropic") is False, "anthropic anahtarı yok")


def test_acik_model_istisnasi():
    env(**ALL_KEYS)
    base = gw.build_chain("understand")
    chain = gw.build_chain("understand", SONNET)
    check(chain[0] == ("anthropic", SONNET), f"açık claude-* başta: {chain}")
    check(chain[1:] == base, f"gerisi aynı rol zinciri: {chain}")
    chain = gw.build_chain("planner", SONNET)
    check(chain[0] == ("anthropic", SONNET) and [p for p, _ in chain].count("anthropic") == 1,
          f"yalnız istenen Claude çifti kalır: {chain}")


def test_slot_adaptor():
    env(DEEPSEEK_API_KEY="x", ANTHROPIC_API_KEY="test-key")
    slots = gw.slots_for("anthropic")
    check(len(slots) == 1 and isinstance(slots[0].client, AP.AnthropicChatAdapter), f"slot adaptör: {slots}")
    check(slots[0].provider == "anthropic", "sağlayıcı adı")
    check(isinstance(gw.slots_for("deepseek")[0].client, gw.OpenAI), "deepseek slotu OpenAI istemcisi kalır")
    env(ANTHROPIC_API_KEY="test-key", ANTHROPIC_BASE_URL="http://127.0.0.1:9/")
    base = str(gw.slots_for("anthropic")[0].client.client.base_url)
    check(base.startswith("http://127.0.0.1:9"), f"ANTHROPIC_BASE_URL kullanılır: {base}")
    env()
    check(gw.slots_for("anthropic") == [], "anahtar yoksa slot yok")
    check(gw._SPECS.get("anthropic") is not None, "anthropic _SPECS'te")


def test_reset_for_tests():
    env(ANTHROPIC_API_KEY="test-key")
    first = gw.slots_for("anthropic")[0]
    gw.reset_for_tests()
    check(gw.slots_for("anthropic")[0] is not first, "reset_for_tests slot önbelleğini temizler")


def test_prepare():
    kw = {"messages": [], "max_tokens": 5}
    out = gw._prepare("anthropic", "understand", kw)
    check(out.get("_lucy_purpose") == "understand", f"anthropic'e amaç gider: {out}")
    check("extra_body" not in out, "anthropic'e DeepSeek extra_body eklenmez")
    check("_lucy_purpose" not in kw, "girdi sözlüğü değişmez")
    ds = gw._prepare("deepseek", "understand", kw)
    check("_lucy_purpose" not in ds and ds["extra_body"] == {"thinking": {"type": "disabled"}}, f"deepseek aynı: {ds}")
    check("_lucy_purpose" not in gw._prepare("groq", "chat", kw), "öteki sağlayıcılara amaç gitmez")


def test_create_uctan_uca():
    env(brain="claude", **ALL_KEYS)
    gw.reset_fuse_for_tests()
    f = Fake(message("Tamam, anladım."))
    ds = fake_openai_slot("deepseek")
    install({"anthropic": [slot("anthropic", f.adapter())], "deepseek": [ds], "groq": [fake_openai_slot("groq")]})
    seen = []
    orig_call, orig_llm = metrics.record_call, metrics.record_llm
    metrics.record_call = lambda *a, **k: seen.append(("call", a, k))
    metrics.record_llm = lambda *a, **k: seen.append(("llm", a, k))
    try:
        # understanding is cheap-role (no Claude in its chain): a Claude request names the model explicitly
        resp = gw.create("understand", model=SONNET, messages=[{"role": "user", "content": "aç şunu"}], max_tokens=50,
                         temperature=0)
    finally:
        metrics.record_call, metrics.record_llm = orig_call, orig_llm
    check(resp.choices[0].message.content == "Tamam, anladım.", f"içerik: {resp.choices[0].message.content!r}")
    b = f.body
    check(b["model"] == SONNET, f"model: {b['model']}")
    check("temperature" not in b and "extra_body" not in b and "_lucy_purpose" not in b, f"gövde temiz: {sorted(b)}")
    check(b["thinking"] == {"type": "between_tools"} and b["output_config"] == {"effort": "low"},
          f"understand profili: {b['thinking']} {b['output_config']}")
    check(b["max_tokens"] == 50, f"max_tokens: {b['max_tokens']}")
    calls = [x for x in seen if x[0] == "call"]
    check(len(calls) == 1 and calls[0][1][0] == "anthropic" and calls[0][1][1] == "understand"
          and calls[0][2].get("ok") is True and calls[0][2].get("model") == SONNET, f"metrics çağrı kaydı: {calls}")
    check(any(x[0] == "llm" and x[1][0] == "anthropic" for x in seen), "metrics token kaydı")
    check(ds.client.chat.completions.calls == [], "başarılıysa yedeğe gidilmez")


def test_hata_yolu():
    env(brain="claude", **ALL_KEYS)
    gw.reset_fuse_for_tests()
    f = Fake(httpx2.Response(429, headers={"retry-after": "3"},
                             json={"type": "error", "error": {"type": "rate_limit_error", "message": "yavaş"}}))
    a = slot("anthropic", f.adapter())
    ds = fake_openai_slot("deepseek")
    orr = fake_openai_slot("openrouter")
    install({"anthropic": [a], "deepseek": [ds], "groq": [fake_openai_slot("groq")], "openrouter": [orr],
             "gemini": [fake_openai_slot("gemini")]})
    t0 = time.time()
    from core import brain_fallback as bf
    bf.reset_for_tests()
    bf._PROBE_CALL = lambda p, m: None
    bf._PRIMARY_PROBE = lambda: (False, "test")
    # `chat` is brain-role: the brain first, then the free backup pool.
    resp = gw.create("chat", messages=[{"role": "user", "content": "x"}], max_tokens=50, temperature=0)
    check(resp.choices[0].message.content == "yedek", "sıradaki sağlayıcı (ücretsiz yedek) cevapladı")
    check(len(f.requests) == 1, "Claude bir kez denendi")
    check(t0 + 3.0 <= a.cooldown <= time.time() + 4.0, f"retry-after (3 sn) soğuması: {a.cooldown - t0:.2f}")
    check(a.errors == 1, "hata sayıldı")
    check(ds.client.chat.completions.calls == [], "ücretli DeepSeek artık sessiz yedek değil")
    check(bf.state()["active"] is True, "yedek beyin dönemi başladı")
    bf.reset_for_tests()
    # The free backup keeps understanding's request shape (reasoning off) when a Claude call of it falls over.
    env(brain="claude", **ALL_KEYS)
    gw.reset_fuse_for_tests()
    f2 = Fake(httpx2.Response(429, headers={"retry-after": "3"},
                              json={"type": "error", "error": {"type": "rate_limit_error", "message": "yavaş"}}))
    fakes = {n: fake_openai_slot(n) for n in ("deepseek", "groq", "openrouter", "gemini")}
    install({"anthropic": [slot("anthropic", f2.adapter())], **{n: [sl] for n, sl in fakes.items()}})
    gw.create("understand", model=SONNET, messages=[{"role": "user", "content": "x"}], max_tokens=50, temperature=0)
    served = [(n, sl.client.chat.completions.calls[0]) for n, sl in fakes.items() if sl.client.chat.completions.calls]
    check(len(served) == 1 and served[0][0] != "deepseek", f"tek ücretsiz yedek cevapladı: {[n for n, _ in served]}")
    kw = served[0][1]
    check("_lucy_purpose" not in kw, f"ücretsiz yedek isteği temiz: {kw}")
    if served[0][0] == "openrouter":
        check(kw.get("extra_body") == {"reasoning": {"enabled": False}}, "understand: akıl yürütme kapalı kalır")
    bf.reset_for_tests()


# ---------------------------------------------------------------- testler: model politikası

def test_politika_varsayilanlari():
    # (DEFAULT_MODEL["anthropic"/"bedrock"] are gone: a Claude model always comes from a setting or an explicit id.)
    check("anthropic" not in mp.DEFAULT_MODEL and "bedrock" not in mp.DEFAULT_MODEL, f"DEFAULT_MODEL: {mp.DEFAULT_MODEL}")
    check("haiku" not in json.dumps(mp.DEFAULT_MODEL), "eski haiku varsayılanı gitti")
    check(mp.price_for("anthropic", SONNET) == (2.0, 10.0, 0.10), f"sonnet fiyatı: {mp.price_for('anthropic', SONNET)}")
    check(mp.price_for("anthropic", OPUS) == (4.0, 20.0, 0.20), f"opus fiyatı: {mp.price_for('anthropic', OPUS)}")
    check(mp._PRICING.get(SONNET) == (2.0, 10.0, 0.10) and mp._PRICING.get(OPUS) == (4.0, 20.0, 0.20),
          "kod fiyat tablosu (agents.json yokken)")
    check(gw.PURPOSE_TIMEOUT.get("vision"), "vision zaman aşımı")
    check(mp.infer_provider(SONNET) == "anthropic" and mp.infer_provider(OPUS) == "anthropic", "claude-* → anthropic")
    check(mp.ROLES["chat"] == mp.ROLES["live"] == mp.ROLES["gunluk"] == "brain", "chat/live/gunluk = brain")
    check(mp.ROLES["vision"] == mp.ROLES["play"] == mp.ROLES["yasam_kapi"] == "brain_only", "gözler / oyun / yaşam kapısı = brain_only")
    check(mp.role_of("__bilinmeyen__") == "cheap" and mp.role_of("understand") == "cheap", "geri kalan her amaç cheap")
    check(mp.role_of("kirmizi_cizgi") == "written", "yargıç = written")


def test_politika_zincirleri():
    env(brain="claude", **ALL_KEYS)
    brain = ("anthropic", SONNET)
    for purpose in TABLE:
        chain = mp.chain_for(purpose)
        role = mp.role_of(purpose)
        if role == "brain":
            check(chain[0] == brain and len(chain) > 1, f"{purpose} (brain): beyin + havuz: {chain}")
        elif role == "brain_only":
            check(chain == [brain], f"{purpose} (brain_only): yalnız beyin: {chain}")
        else:
            check(brain not in chain and chain == mp.backup_pool(), f"{purpose} (cheap): yalnız havuz: {chain}")
    vision = mp.chain_for("vision")
    # Hata avı A3 (2026-11-20): Claude görme denemesi yalnız Claude; OpenRouter yedeği tools/vision.py'nin bugünkü yolunda.
    check(vision and all(p == "anthropic" for p, _m in vision), f"vision zinciri yalnız anthropic: {vision}")
    check(("openrouter", OPENROUTER_VISION_MODEL) not in vision, "OpenRouter görme yedeği geçitte değil")
    # Without config/agents.json the same chains come from the code (the judge's written chain included).
    old = mp.CONFIG_PATH
    try:
        mp.CONFIG_PATH = Path(tempfile.mkdtemp()) / "yok.json"
        for purpose in TABLE:
            if mp.role_of(purpose) == "brain":
                check(mp.chain_for(purpose)[0] == brain, f"kod varsayılanı {purpose} başı beyin")
        check(mp.chain_for("vision") == [brain], "vision beyin-yalnız (agents.json yokken)")
        check(mp.role_of("kirmizi_cizgi") == "written" and mp.chain_for("kirmizi_cizgi")[0] == ("anthropic", SONNET),
              f"yargıç yazılı zinciri (agents.json yokken): {mp.chain_for('kirmizi_cizgi')}")
    finally:
        mp.CONFIG_PATH = old
    # Several brain pairs = fallback order; a bare model id gets its provider from the id.
    os.environ["LUCY_BRAIN"] = f"anthropic:{SONNET}, {DS}"
    check(mp.brain_pairs() == [("anthropic", SONNET), ("deepseek", DS)], f"beyin çiftleri: {mp.brain_pairs()}")
    check(mp.chain_for("vision") == mp.brain_pairs(), "brain_only tüm beyin çiftlerini alır")


def test_profil_tablosu():
    check(mp.anthropic_profile("understand")["thinking"] == {"type": "between_tools"}, "understand between_tools")
    check(mp.anthropic_profile("critic")["effort"] == "high", "critic effort high")
    for purpose, (thinking, effort) in TABLE.items():
        prof = mp.anthropic_profile(purpose)
        check(prof.get("thinking") == thinking and prof.get("effort") == effort, f"{purpose} profili: {prof}")
        check("model" not in prof, f"{purpose}: profilde model alanı yok (model zincirden gelir): {prof}")
        if purpose in DEEP:
            check(prof["thinking"]["type"] == "adaptive", f"{purpose}: derin işe between_tools/disabled gitmez")
    check(mp.anthropic_profile("__bilinmeyen__") == mp.anthropic_profile("chat"), "bilinmeyen amaç → chat profili")
    p = mp.anthropic_profile("understand")
    p["thinking"]["type"] = "bozuk"
    check(mp.anthropic_profile("understand")["thinking"] == {"type": "between_tools"}, "dönen sözlük kopyadır")
    raw = json.loads(mp.CONFIG_PATH.read_text(encoding="utf-8"))
    table = raw.get("anthropic_profiles") or {}
    for purpose, (thinking, effort) in TABLE.items():
        entry = table.get(purpose) or {}
        check(entry.get("thinking") == thinking and entry.get("effort") == effort and "model" not in entry,
              f"agents.json anthropic_profiles[{purpose}]: {entry}")
    old = mp.CONFIG_PATH
    try:
        mp.CONFIG_PATH = Path(tempfile.mkdtemp()) / "yok.json"
        for purpose, (thinking, effort) in TABLE.items():
            prof = mp.anthropic_profile(purpose)
            check((prof["thinking"], prof["effort"]) == (thinking, effort), f"kod tablosu {purpose}: {prof}")
    finally:
        mp.CONFIG_PATH = old
    # Bağdaştırıcı profili model_policy'den okur.
    check(AP.profile_for("critic", OPUS)["effort"] == "high", "adaptör critic profili")
    check(AP.profile_for("live", SONNET) == {"thinking": {"type": "between_tools"}, "effort": "low"}, "adaptör live")


def test_fiyat_agents_json():
    raw = json.loads(mp.CONFIG_PATH.read_text(encoding="utf-8"))
    pricing = raw.get("pricing") or {}
    check(pricing.get(SONNET) == [2.0, 10.0, 0.10], f"agents.json sonnet fiyatı: {pricing.get(SONNET)}")
    check(pricing.get(OPUS) == [4.0, 20.0, 0.20], f"agents.json opus fiyatı: {pricing.get(OPUS)}")
    purposes = raw.get("purposes") or {}
    check(set(purposes) == {"kirmizi_cizgi"}, f"agents.json yalnız yargıcın yazılı zincirini taşır: {sorted(purposes)}")


def main():
    failed = []
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_") and callable(fn):
                try:
                    fn()
                    print(f"  ok  {name}")
                except (AssertionError, AttributeError, KeyError, IndexError, TypeError) as exc:
                    failed.append(name)
                    print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
                    if not isinstance(exc, AssertionError):
                        traceback.print_exc(limit=3)
    finally:
        restore_env()
    if failed:
        print(f"CLAUDE AG GECIDI TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        sys.exit(1)
    print(f"CLAUDE AG GECIDI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
