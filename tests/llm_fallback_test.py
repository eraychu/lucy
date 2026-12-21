"""P0 (2026-11-20) — DeepSeek bakiyesi bitince yedek zincir gerçekten çalışsın.

Ağ yok: slotlar sahte istemcidir. Denetlenen:
- `infer_provider`: "sağlayıcı/model" biçimi (OpenRouter kimliği) her zaman openrouter'dır;
  "deepseek/deepseek-v4.1-flash-1017" DeepSeek API'sine gitmez.
- 402 / bakiye-ödeme hatası hesap düzeyindedir: anahtar süreç boyunca kapanır, tek açık uyarı yazılır; 600 sn'de bir
  yeniden denenmez (stab1 2026-11-23, triage #1). Bakiye yüklenince yeniden başlatma geri getirir.
- Soğumadaki sağlayıcı, sağlıklı bir yedek varken her çağrıda yeniden denenmez (gecikme eklemez); hepsi soğumadaysa
  son çare olarak yine denenir.
- `_prepare`: düşünmesi kapalı amaçlarda (understand/live/critic/observer) OpenRouter'da reasoning kapalı; Groq'un
  akıl yürüten modelinde (gpt-oss) reasoning_effort düşük — yoksa akıl yürütme max_tokens'ı yiyip boş JSON bırakıyordu.
"""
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="llm_fallback_"))

from core import llm_gateway as gw  # noqa: E402
from core import metrics  # noqa: E402
from core import model_policy as mp  # noqa: E402

metrics.USAGE_PATH = Path(tempfile.mkdtemp()) / "usage.json"
metrics._usage = None

OR_DS = "deepseek/deepseek-v4.1-flash-1017"
PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _ApiError(Exception):
    def __init__(self, status, text):
        super().__init__(f"Error code: {status} - {text}")
        self.status_code = status


class _Completions:
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def create(self, **kw):
        self.calls.append(kw)
        if self.fail is not None:
            raise self.fail
        return SimpleNamespace(usage=None, model=kw.get("model"),
                               choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))])


def slot(provider, fail=None, key_id="1"):
    s = gw._Slot.__new__(gw._Slot)
    s.provider, s.key_id = provider, key_id
    s.client = SimpleNamespace(chat=SimpleNamespace(completions=_Completions(fail)))
    s.cooldown, s.errors, s.calls, s.disabled = 0.0, 0, 0, False
    return s


def install(mapping):
    with gw._LOCK:
        gw._slots.clear()
        gw._slots.update(mapping)
        gw._rr.clear()
        for name in mapping:
            gw._rr[name] = 0


class _Log:
    def __init__(self):
        self.lines = []

    def _add(self, level):
        return lambda msg, *a, **k: self.lines.append((level, str(msg)))

    def __getattr__(self, name):
        if name in ("warning", "info", "debug", "error"):
            return self._add(name)
        raise AttributeError(name)


def _quiet_metrics():
    saved = (metrics.record_call, metrics.record_llm, metrics.record_cost)
    metrics.record_call = lambda *a, **k: None
    metrics.record_llm = lambda *a, **k: None
    metrics.record_cost = lambda *a, **k: None
    return saved


def _restore_metrics(saved):
    metrics.record_call, metrics.record_llm, metrics.record_cost = saved


def calls(s):
    return s.client.chat.completions.calls


# ---------------------------------------------------------------- 1. sağlayıcı tahmini

def test_infer_provider_openrouter_kimligi():
    check(mp.infer_provider(OR_DS) == "openrouter", f"{OR_DS} → openrouter: {mp.infer_provider(OR_DS)}")
    check(mp.infer_provider("deepseek-chat") == "deepseek", "yalın deepseek-chat → deepseek")
    check(mp.infer_provider("deepseek-v4-pro") == "deepseek", "yalın deepseek-v4-pro → deepseek")
    check(mp.infer_provider("gemini-3.5-flash-lite") == "gemini", "gemini-* → gemini")
    check(mp.infer_provider("google/gemini-2.5-flash") == "openrouter", "google/gemini-* → openrouter")
    check(mp.infer_provider("meta-llama/llama-3.1-8b-instruct") == "openrouter", "meta-llama/... → openrouter")
    check(mp.infer_provider("llama-3.3-70b-versatile") == "groq", "yalın llama → groq")
    check(mp.infer_provider("claude-sonnet-5-5") == "anthropic", "claude-* → anthropic")
    check(mp.infer_provider(None) is None and mp.infer_provider("bilinmeyen") is None, "bilinmeyen → None")


def test_build_chain_acik_openrouter_modeli():
    os.environ["OPENROUTER_API_KEY"] = os.environ.get("OPENROUTER_API_KEY") or "x"
    gw.reset_for_tests()
    try:
        chain = gw.build_chain("understand", OR_DS)
        check(chain[0] == ("openrouter", OR_DS), f"açık OpenRouter modeli OpenRouter'a gider: {chain}")
        check(("deepseek", OR_DS) not in chain, f"DeepSeek API'sine OpenRouter kimliği gitmez: {chain}")
    finally:
        gw.reset_for_tests()


# ---------------------------------------------------------------- 2. 402 = hesap düzeyi

def test_402_surec_boyunca_kapali_tek_uyari():
    s = slot("deepseek")
    old_log = gw.log
    gw.log = rec = _Log()
    try:
        gw._penalize(s, _ApiError(402, "Insufficient Balance"))
        check(s.disabled, "402 → anahtar süreç boyunca kapalı")
        warns = [m for lvl, m in rec.lines if lvl == "warning"]
        check(len(warns) == 1 and "bakiye" in warns[0].lower() and "süreç boyunca" in warns[0],
              f"tek açık bakiye uyarısı: {rec.lines}")
        rec.lines.clear()
        gw._penalize(s, _ApiError(402, "Insufficient Balance"))
        check(not rec.lines, f"ikinci 402 yeni satır yazmaz: {rec.lines}")
        # Metinden tanınan ödeme hataları (OpenRouter "insufficient credits", status'suz sarılmış hata).
        s2 = slot("openrouter")
        gw._penalize(s2, RuntimeError("402 Payment Required: Insufficient credits"))
        check(s2.disabled, "metinden tanınan ödeme hatası da kapatır")
        # Anthropic's empty credit comes as HTTP 400 (2026-12-15: every vision call paid one failed Claude try first).
        s4 = slot("anthropic")
        gw._penalize(s4, _ApiError(400, "Your credit balance is too low to access the Anthropic API. Please go to "
                                        "Plans & Billing to upgrade or purchase credits."))
        check(s4.disabled, "Anthropic 'credit balance is too low' (HTTP 400) is a billing error: key off")
        # Sıradan 500 hatası kısa soğuma kalır, anahtar kapanmaz.
        s3 = slot("deepseek")
        gw._penalize(s3, _ApiError(500, "server error"))
        check(not s3.disabled and s3.cooldown <= time.time() + gw.COOLDOWN_ERROR + 1,
              f"500 kısa soğuma: {s3.cooldown - time.time():.0f}")
    finally:
        gw.log = old_log


def test_kapali_anahtar_secilmez():
    ds_a, ds_b = slot("deepseek", key_id="1"), slot("deepseek", key_id="2")
    install({"deepseek": [ds_a, ds_b]})
    try:
        ds_a.disabled = True
        check(all(gw._pick("deepseek") is ds_b for _ in range(3)), "kapalı anahtar sırada atlanır")
        check(gw.has_keys("deepseek"), "kullanılabilir anahtar varken sağlayıcı sayılır")
        ds_b.disabled = True
        check(gw._pick("deepseek") is None and not gw.has_keys("deepseek"), "hepsi kapalıysa sağlayıcı yok")
    finally:
        gw.reset_for_tests()


# ---------------------------------------------------------------- 3. soğumadaki sağlayıcı atlanır

def test_sogumadaki_saglayici_her_cagrida_denenmez():
    gw.reset_fuse_for_tests()
    ds = slot("deepseek", fail=_ApiError(402, "Insufficient Balance"))
    orr = slot("openrouter")
    install({"deepseek": [ds], "openrouter": [orr]})
    saved = _quiet_metrics()
    old_chain = gw.build_chain
    gw.build_chain = lambda purpose, model=None: [("deepseek", "deepseek-chat"), ("openrouter", OR_DS)]
    old_log = gw.log
    gw.log = _Log()
    try:
        for _ in range(3):
            r = gw.create("understand", messages=[{"role": "user", "content": "x"}], max_tokens=10)
            check(r.choices[0].message.content == "{}", "yedek cevapladı")
        check(len(calls(ds)) == 1, f"402'den sonra DeepSeek yeniden denenmez: {len(calls(ds))} çağrı")
        check(len(calls(orr)) == 3, f"OpenRouter her turda cevaplar: {len(calls(orr))}")
        # 600 sn sonra da yeniden denenmez (triage #1: her soğuma sonunda bir başarısız çağrı + gecikme).
        ds.cooldown = time.time() - 1
        gw.create("understand", messages=[{"role": "user", "content": "x"}], max_tokens=10)
        check(len(calls(ds)) == 1 and len(calls(orr)) == 4, "bakiyesi biten DeepSeek süreç boyunca denenmez")
    finally:
        gw.build_chain = old_chain
        gw.log = old_log
        _restore_metrics(saved)
        gw.reset_for_tests()


class APITimeoutError(Exception):
    """Same class name as the SDKs' read timeout (the gateway matches by name across openai / anthropic / httpx)."""


def test_zaman_asimi_saglayicinin_tum_anahtarlarini_sogutur():
    # Live 12-15: Deploy timed out on key 1, then keys 2-4 were tried in later turns, each costing the full 8 s.
    gw.reset_fuse_for_tests()
    d1, d2, d3 = (slot("deploy", fail=APITimeoutError("Request timed out."), key_id=str(i)) for i in (1, 2, 3))
    bk = slot("bedrock")
    install({"deploy": [d1, d2, d3], "bedrock": [bk]})
    saved = _quiet_metrics()
    old_chain = gw.build_chain
    gw.build_chain = lambda purpose, model=None: [("deploy", "deepseek-flash"), ("bedrock", "eu.anthropic.claude")]
    old_log = gw.log
    gw.log = _Log()
    try:
        for _ in range(3):
            r = gw.create("understand", messages=[{"role": "user", "content": "x"}], max_tokens=10)
            check(r.choices[0].message.content == "{}", "the backup answered")
        tried = len(calls(d1)) + len(calls(d2)) + len(calls(d3))
        check(tried == 1, f"one timeout, then no Deploy key is waited on again: {tried} Deploy calls")
        check(len(calls(bk)) == 3, f"the backup answers every turn: {len(calls(bk))}")
        check(all(s.cooldown > time.time() + 30 for s in (d1, d2, d3)), "every Deploy key cools down together")
    finally:
        gw.build_chain = old_chain
        gw.log = old_log
        _restore_metrics(saved)
        gw.reset_for_tests()


def test_hepsi_sogumadaysa_yine_denenir():
    gw.reset_fuse_for_tests()
    ds = slot("deepseek")
    orr = slot("openrouter", fail=_ApiError(500, "x"))
    future = time.time() + 300
    ds.cooldown = future
    orr.cooldown = future - 100
    install({"deepseek": [ds], "openrouter": [orr]})
    saved = _quiet_metrics()
    old_chain = gw.build_chain
    gw.build_chain = lambda purpose, model=None: [("deepseek", "deepseek-chat"), ("openrouter", OR_DS)]
    old_log = gw.log
    gw.log = _Log()
    try:
        r = gw.create("chat", messages=[{"role": "user", "content": "x"}], max_tokens=10)
        check(r.choices[0].message.content == "{}", "hepsi soğumadayken son çare denenir ve cevap gelir")
        check(len(calls(ds)) == 1, "soğumadaki DeepSeek son çare olarak denendi")
        # Hepsi soğumadayken en erken açılan önce: 402'li (600 sn) DeepSeek, 10 sn'lik OpenRouter'ın önüne geçmez.
        check(gw._healthy_first([("deepseek", "deepseek-chat"), ("openrouter", OR_DS)])[0][0] == "openrouter",
              "hepsi soğumadaysa en erken açılan sağlayıcı önce")
    finally:
        gw.build_chain = old_chain
        gw.log = old_log
        _restore_metrics(saved)
        gw.reset_for_tests()


def test_akista_da_sogumadaki_atlanir():
    gw.reset_fuse_for_tests()

    class _StreamComps(_Completions):
        def create(self, **kw):
            self.calls.append(kw)
            if self.fail is not None:
                raise self.fail
            return iter([SimpleNamespace(usage=None, choices=[])])

    ds = slot("deepseek")
    ds.client.chat.completions = _StreamComps()
    ds.cooldown = time.time() + 300
    orr = slot("openrouter")
    orr.client.chat.completions = _StreamComps()
    install({"deepseek": [ds], "openrouter": [orr]})
    saved = _quiet_metrics()
    old_chain = gw.build_chain
    gw.build_chain = lambda purpose, model=None: [("deepseek", "deepseek-chat"), ("openrouter", OR_DS)]
    try:
        list(gw.create("chat", messages=[{"role": "user", "content": "x"}], stream=True))
        check(len(calls(ds)) == 0 and len(calls(orr)) == 1, "akışta da soğumadaki sağlayıcı yedekten sonra")
    finally:
        gw.build_chain = old_chain
        _restore_metrics(saved)
        gw.reset_for_tests()


# ---------------------------------------------------------------- 4. akıl yürütme bütçesi

def test_prepare_openrouter_reasoning_kapali():
    kw = {"messages": [], "max_tokens": 700}
    for purpose in ("understand", "live", "critic", "observer"):
        out = gw._prepare("openrouter", purpose, kw)
        check(out.get("extra_body", {}).get("reasoning") == {"enabled": False},
              f"openrouter {purpose}: reasoning kapalı: {out}")
    chat = gw._prepare("openrouter", "chat", kw)
    check("reasoning" not in (chat.get("extra_body") or {}), "sohbet tam kapasite: reasoning dokunulmaz")
    check("extra_body" not in kw, "girdi sözlüğü değişmez")


def test_prepare_groq_reasoning_dusuk():
    kw = {"messages": [], "max_tokens": 700, "model": "openai/gpt-oss-120b"}
    out = gw._prepare("groq", "understand", kw)
    check(out.get("reasoning_effort") == "low", f"groq gpt-oss understand: reasoning_effort low: {out}")
    llama = gw._prepare("groq", "understand", {**kw, "model": "llama-3.3-70b-versatile"})
    check("reasoning_effort" not in llama, "akıl yürütmeyen groq modeline parametre gitmez")
    check("reasoning_effort" not in gw._prepare("groq", "chat", kw), "groq sohbette dokunulmaz")


def test_create_model_adi_prepare_e_ulasir():
    """create, _prepare'e zincirdeki model adını verir (gpt-oss tespiti zincir modeline göre)."""
    gw.reset_fuse_for_tests()
    gq = slot("groq")
    install({"groq": [gq]})
    saved = _quiet_metrics()
    old_chain = gw.build_chain
    gw.build_chain = lambda purpose, model=None: [("groq", "openai/gpt-oss-120b")]
    try:
        gw.create("understand", messages=[{"role": "user", "content": "x"}], max_tokens=10)
        check(calls(gq)[0].get("reasoning_effort") == "low", f"zincir modeli gpt-oss → low: {calls(gq)[0]}")
    finally:
        gw.build_chain = old_chain
        _restore_metrics(saved)
        gw.reset_for_tests()


def test_bakiyesiz_anahtar_yeniden_baslatmada_hatirlanir():
    """A 402 is remembered across processes for a while; a saved key (billing_forget) clears it."""
    gw.billing_forget()
    s1 = gw._Slot("deepseek", "9", "k" * 30, "http://x")
    check(not s1.disabled, "ilk kez görülen anahtar açık başlar")
    gw._penalize(s1, Exception("Insufficient Balance"))
    check(s1.disabled and gw._billing_recent("deepseek", "9"), "bakiye hatası kaydedilir")
    check(gw._Slot("deepseek", "9", "k" * 30, "http://x").disabled, "yeni süreçte aynı anahtar kapalı başlar")
    check(not gw._Slot("deepseek", "8", "k" * 30, "http://x").disabled, "başka anahtar etkilenmez")
    eski = gw._BILLING_RETRY_SEC
    try:
        gw._BILLING_RETRY_SEC = 0.0
        check(not gw._Slot("deepseek", "9", "k" * 30, "http://x").disabled, "süre dolunca bir kez yeniden denenir")
    finally:
        gw._BILLING_RETRY_SEC = eski
    gw._penalize(gw._Slot("anthropic", "1", "k" * 30, "http://x"), Exception("Your credit balance is too low"))
    gw.billing_forget("bedrock")
    check(gw._Slot("anthropic", "1", "k" * 30, "http://x").disabled and gw._Slot("deepseek", "9", "k" * 30, "http://x").disabled,
          "başka bir sağlayıcının cevap vermesi bakiyesiz anahtarları unutturmaz (12-16: her açılışta ilk yargıç 4-6 sn)")
    gw.billing_forget("deepseek")
    check(not gw._Slot("deepseek", "9", "k" * 30, "http://x").disabled and gw._Slot("anthropic", "1", "k" * 30, "http://x").disabled,
          "cevap veren sağlayıcı yalnız kendi kaydını siler")
    gw.billing_forget()
    check(not gw._Slot("deepseek", "9", "k" * 30, "http://x").disabled, "anahtar kaydedilince unutulur")


def test_zaman_asimi_hizli_amacta_yalniz_slotu_kisa_sogutur():
    gw.reset_fuse_for_tests()
    d1, d2 = slot("deploy", fail=APITimeoutError("Request timed out."), key_id="1"), slot("deploy", key_id="2")
    bk = slot("bedrock")
    install({"deploy": [d1, d2], "bedrock": [bk]})
    saved = _quiet_metrics()
    old_chain = gw.build_chain
    gw.build_chain = lambda purpose, model=None: [("deploy", "deepseek-flash"), ("bedrock", "eu.anthropic.claude")]
    old_log = gw.log
    gw.log = _Log()
    try:
        before = time.time()
        r = gw.create("live", messages=[{"role": "user", "content": "x"}], max_tokens=10)
        after = time.time()
        check(r.choices[0].message.content == "{}", "canlı çağrıda yedek sağlayıcı cevap verir")
        check(before < d1.cooldown <= after + 5.5, f"live timeout: yalnız o slot en fazla 5 sn soğur: {d1.cooldown - after:.1f}")
        check(d2.cooldown == 0.0 and bk.cooldown == 0.0, "aynı sağlayıcının diğer anahtarı ve yedek dokunulmaz")
        check(len(calls(d2)) == 0 and len(calls(bk)) == 1, "diğer Deploy anahtarı bekletilmeden yedek denenir")
    finally:
        gw.build_chain = old_chain
        gw.log = old_log
        _restore_metrics(saved)
        gw.reset_fuse_for_tests()


def test_zaman_asimi_yedek_yoksa_on_saniye_ve_tek_slot():
    gw.reset_fuse_for_tests()
    d1, d2 = slot("deploy", key_id="1"), slot("deploy", key_id="2")
    install({"deploy": [d1, d2]})
    old_log = gw.log
    gw.log = _Log()
    try:
        before = time.time()
        gw._penalize(d1, APITimeoutError("Request timed out."), purpose="understand")
        check(before < d1.cooldown <= time.time() + 10.5, "understand, yedek yok: en fazla 10 sn soğuma")
        check(d2.cooldown == 0.0, "yedek yokken de aynı sağlayıcının diğer slotu dokunulmaz")
    finally:
        gw.log = old_log
        gw.reset_fuse_for_tests()


def test_zaman_asimi_yedek_varken_tum_saglayici_sogur_ve_iki_arguman_uyumlu():
    gw.reset_fuse_for_tests()
    d1, d2 = slot("deploy", key_id="1"), slot("deploy", key_id="2")
    bk = slot("bedrock")
    install({"deploy": [d1, d2], "bedrock": [bk]})
    old_log = gw.log
    gw.log = _Log()
    try:
        before = time.time()
        gw._penalize(d1, APITimeoutError("Request timed out."), purpose="chat")
        check(d1.cooldown >= before + 55 and d2.cooldown >= before + 55,
              "chat, yedek var: tüm Deploy slotları en az 60 sn soğur")
        check(bk.cooldown == 0.0, "yedek sağlayıcı soğutulmaz")
        gw._penalize(d2, APITimeoutError("Request timed out."))
        check(d1.cooldown >= before + 55 and d2.cooldown >= before + 55, "iki argümanlı çağrı eski davranışı korur")
    finally:
        gw.log = old_log
        gw.reset_fuse_for_tests()


def test_deploy_chat_tur_effort_isaretine_uyar():
    no_mark = gw._prepare("deploy", "chat", {"messages": [{"role": "user", "content": "selam"}]})
    check(no_mark.get("reasoning_effort") == "high", f"işaretsiz deploy chat varsayılanı high: {no_mark}")
    for mark, want in (("low", "none"), ("medium", "none"), ("high", "high"), ("xhigh", "max"), ("max", "max")):
        msgs = [{"role": "system", "content": "", "_lucy_effort": mark}, {"role": "user", "content": "selam"}]
        out = gw._prepare("deploy", "chat", {"messages": msgs})
        check(out.get("reasoning_effort") == want, f"deploy chat {mark} -> {want}: {out}")
        check(all("_lucy_effort" not in m for m in out["messages"]), f"_lucy_effort temizlenir ({mark})")


def main():
    failed = []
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
    if failed:
        print(f"LLM YEDEK ZINCIR TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        sys.exit(1)
    print(f"LLM YEDEK ZINCIR TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
