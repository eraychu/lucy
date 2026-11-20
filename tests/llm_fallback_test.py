"""P0 (2026-11-20) — DeepSeek bakiyesi bitince yedek zincir gerçekten çalışsın.

Ağ yok: slotlar sahte istemcidir. Denetlenen:
- `infer_provider`: "sağlayıcı/model" biçimi (OpenRouter kimliği) her zaman openrouter'dır;
  "deepseek/deepseek-v4.1-flash-1017" DeepSeek API'sine gitmez.
- 402 / bakiye-ödeme hatası hesap düzeyindedir: anahtar uzun soğumaya (`llm.key_cooldown_max`) alınır, tek açık
  uyarı yazılır; soğuma bitince kendiliğinden yeniden denenir.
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
    s.cooldown, s.errors, s.calls = 0.0, 0, 0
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

def test_402_uzun_soguma_tek_uyari():
    s = slot("deepseek")
    old_log = gw.log
    gw.log = rec = _Log()
    try:
        t0 = time.time()
        gw._penalize(s, _ApiError(402, "Insufficient Balance"))
        check(s.cooldown >= t0 + gw.MAX_COOLDOWN - 1, f"402 → azami soğuma: {s.cooldown - t0:.0f} sn")
        warns = [m for lvl, m in rec.lines if lvl == "warning"]
        check(len(warns) == 1 and "bakiye" in warns[0].lower(), f"tek açık bakiye uyarısı: {rec.lines}")
        # Soğuma bitip yine 402 gelirse yeni uyarı yazılmaz (aynı dönem), soğuma yine uzun.
        s.cooldown = 0.0
        rec.lines.clear()
        gw._penalize(s, _ApiError(402, "Insufficient Balance"))
        check(s.cooldown >= time.time() + gw.MAX_COOLDOWN - 1, "tekrar 402 → yine azami soğuma")
        check(not [m for lvl, m in rec.lines if lvl == "warning"], f"aynı dönemde ikinci uyarı yok: {rec.lines}")
        # Metinden tanınan ödeme hataları (OpenRouter "insufficient credits", status'suz sarılmış hata).
        s2 = slot("openrouter")
        gw._penalize(s2, RuntimeError("402 Payment Required: Insufficient credits"))
        check(s2.cooldown >= time.time() + gw.MAX_COOLDOWN - 1, "metinden tanınan ödeme hatası da uzun soğuma")
        # Sıradan 500 hatası kısa soğuma kalır.
        s3 = slot("deepseek")
        gw._penalize(s3, _ApiError(500, "server error"))
        check(s3.cooldown <= time.time() + gw.COOLDOWN_ERROR + 1, f"500 kısa soğuma: {s3.cooldown - time.time():.0f}")
    finally:
        gw.log = old_log


def test_402_sonra_basari_uyari_durumu_sifirlanir():
    s = slot("deepseek")
    old_log = gw.log
    gw.log = rec = _Log()
    saved = _quiet_metrics()
    try:
        gw._penalize(s, _ApiError(402, "Insufficient Balance"))
        gw._record(s, "chat", "deepseek-chat", time.monotonic(), None, ok=True)
        rec.lines.clear()
        gw._penalize(s, _ApiError(402, "Insufficient Balance"))
        check(len([m for lvl, m in rec.lines if lvl == "warning"]) == 1, "başarıdan sonra yeni 402 yine uyarır")
    finally:
        gw.log = old_log
        _restore_metrics(saved)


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
        # Soğuma bitince kendiliğinden yeniden denenir (bakiye yüklendiyse geri döner).
        ds.cooldown = time.time() - 1
        ds.client.chat.completions.fail = None
        gw.create("understand", messages=[{"role": "user", "content": "x"}], max_tokens=10)
        check(len(calls(ds)) == 2 and len(calls(orr)) == 3, "soğuma bitince DeepSeek yeniden birincil")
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
