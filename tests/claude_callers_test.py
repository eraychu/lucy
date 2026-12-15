"""Adım 2 / Task 3 — Claude beyni çağıranlarda: sabit DeepSeek modeli yok, görme yolu, ölçüm aracı, anahtar kontrolü.

Ağ yok, gerçek anahtar yok (sahte "test-key"). Denetlenen:
- Kaynak: brain ve yardımcı çağıranlarda `"deepseek-chat"` / `model=DEEPSEEK_MODEL` yok; model rol zincirinden gelir.
- Yardımcı çağıranların istemcisi yalnız DeepSeek anahtarına bağlı değil (herhangi bir LLM anahtarı yeter).
- Görme: `llm.brain = "deepseek"` iken bugünkü yol aynen (geçit çağrılmaz); `"claude"` + anahtar → ilk deneme
  `llm_gateway.create("vision", ...)`, hata/boş cevapta bugünkü yola düşer.
- Ölçüm aracı: `--model` seçeneği `understand(..., model=...)` → `llm_gateway.create(model=...)`a iner.
- Beyin kurulumu: yalnız ANTHROPIC anahtarı varken "anahtar yok" diye düşmez; hiç anahtar yoksa düşer.
- Öz-farkındalık: "Chat:" etiketi etkin beyni ve zincirin gerçek ilk modelini söyler.
- İstem önbelleği (brain mesaj sırası): dinamik sistem bloğu son kullanıcı mesajından SONRA; Claude bağdaştırıcısı onu
  geçerli konuşma içi sistem mesajı olarak tutar (araç turu, "Araç sınırı doldu", ön sonuç turlarında da).
- agents.json `vision` amacındaki OpenRouter modeli `OPENROUTER_VISION_MODEL` ile aynı (ayrışma görünür olsun).
"""
import importlib
import json
import logging
import os
import re
import sys
import tempfile
import traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

logging.disable(logging.WARNING)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="claude_callers_"))

from config.settings import DEEPSEEK_MODEL, OPENROUTER_VISION_MODEL  # noqa: E402
from core import llm_gateway as gw  # noqa: E402
from core.llm.providers import anthropic_provider as AP  # noqa: E402

PASS = 0
SONNET = "claude-sonnet-5-5"

CALLERS = ["core/brain.py", "core/live_voice.py", "core/skill_learner.py", "core/task_planner.py",
           "memory/learner.py"]   # learner: hata avı A1 (2026-11-20)

_ENV_KEYS = (["DEEPSEEK_API_KEY"] + [f"DEEPSEEK_API_KEY_{i}" for i in range(2, 11)]
             + ["DEPLOY_API_KEY"] + [f"DEPLOY_API_KEY_{i}" for i in range(1, 11)]   # the Deploy backup brain's keys (b5ab976)
             + ["GROQ_API_KEY", "GEMINI_API_KEY", "GEMINI_API_KEY2", "GOOGLE_API_KEY", "OPENROUTER_API_KEY",
                "ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "ANTHROPIC_WORKSPACE_ID", "ANTHROPIC_BASE_URL",
                "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "LUCY_BRAIN", "LUCY_CHEAP", "LUCY_DEEP"])
_SAVED_ENV = {k: os.environ.get(k) for k in _ENV_KEYS}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


_BRAINS = {"claude": "anthropic:claude-sonnet-5-5", "deepseek": "deepseek:deepseek-chat"}


def env(brain=None, **keys):
    """Sağlayıcı anahtarlarını ve `llm.brain`'i yalnız verilenlerle kurar; slot önbelleğini sıfırlar."""
    for k in _ENV_KEYS:
        os.environ.pop(k, None)
    for k, v in keys.items():
        os.environ[k] = v
    if brain is not None:   # the model switch: the brain is a setting (`LUCY_BRAIN`), `gw.brain()` is derived from it
        os.environ["LUCY_BRAIN"] = _BRAINS.get(brain, brain)
    gw.reset_for_tests()


def restore_env():
    for k, v in _SAVED_ENV.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    gw.reset_for_tests()


def _resp(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text), finish_reason="stop")],
                           usage=None)


# ---------------------------------------------------------------- kaynak denetimi

def test_kaynak_sabit_deepseek_modeli_yok():
    pat = re.compile(r"""model\s*=\s*DEEPSEEK_MODEL\b|["']model["']\s*:\s*DEEPSEEK_MODEL\b|["']deepseek-chat["']""")
    # Task 0: brain.py'nin araç/istem kodu brain_agent.py + brain_context.py'ye ayrıştı; onlar da denetlenir.
    for rel in CALLERS + ["core/brain_agent.py", "core/brain_context.py"]:
        src = (ROOT / rel).read_text(encoding="utf-8")
        hits = [m.group(0) for m in pat.finditer(src)]
        check(not hits, f"{rel}: sabit DeepSeek modeli kaldı: {hits}")


def test_kaynak_istemci_yalniz_deepseek_anahtarina_bagli_degil():
    for rel in CALLERS[1:]:
        src = (ROOT / rel).read_text(encoding="utf-8")
        check("if DEEPSEEK_API_KEY" not in src, f"{rel}: istemci hâlâ yalnız DeepSeek anahtarına bağlı")


def test_kaynak_saglayici_listesi_tek_otorite():
    """Sağlayıcı listesi yalnız llm_gateway._SPECS'te; çağıranlar `any_keys()` kullanır (kopya liste yok)."""
    pat = re.compile(r"""\(\s*["']deepseek["']\s*,\s*["']anthropic["']""")
    for rel in CALLERS:
        src = (ROOT / rel).read_text(encoding="utf-8")
        check(not pat.search(src), f"{rel}: sağlayıcı listesi kopyası kaldı")
        check("any_keys" in src, f"{rel}: any_keys kullanılmıyor")


def test_gateway_any_keys():
    try:
        env()
        check(gw.any_keys() is False, "hiç anahtar yok → False")
        for key in ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):   # the backup pool of any brain
            env(**{key: "test-key"})
            check(gw.any_keys() is True, f"yalnız {key} → True")
        # Paid DeepSeek is no backup any more: its key counts only for a DeepSeek brain.
        env(DEEPSEEK_API_KEY="test-key")
        check(gw.any_keys() is False, "varsayılan beyin + yalnız DEEPSEEK → False (ücretli DeepSeek yedek değil)")
        env(brain="deepseek", DEEPSEEK_API_KEY="test-key")
        check(gw.any_keys() is True, "deepseek beyni + DEEPSEEK → True")
        # Hata avı A2 (2026-11-20): Claude anahtarı yalnız Claude beyninde kullanılabilir (DeepSeek beyninde zincirden
        # çıkar); yalnız onunla "anahtar var" deyip her turu düşürmek yerine kurulum açık mesajla düşer.
        env(brain="claude", ANTHROPIC_API_KEY="test-key")
        check(gw.any_keys() is True, "claude beyni + yalnız ANTHROPIC → True")
        env(brain="deepseek", ANTHROPIC_API_KEY="test-key")
        check(gw.any_keys() is False, "deepseek beyni + yalnız ANTHROPIC → kullanılabilir sağlayıcı yok")
        check(set(gw._SPECS) == {"deepseek", "anthropic", "openrouter", "gemini", "groq", "deploy", "bedrock"}, f"sağlayıcılar: {gw._SPECS}")
    finally:
        restore_env()


def test_yardimci_istemci_yalniz_anthropic_anahtariyla_kurulur():
    try:
        env(brain="claude", ANTHROPIC_API_KEY="test-key")
        for name in ("core.task_planner", "core.live_voice"):
            mod = importlib.reload(importlib.import_module(name))
            check(mod._ds is not None, f"{name}: yalnız ANTHROPIC anahtarıyla istemci kurulmadı")
        env()
        for name in ("core.task_planner", "core.live_voice"):
            mod = importlib.reload(importlib.import_module(name))
            check(mod._ds is None, f"{name}: hiç anahtar yokken istemci kurulmamalı")
    finally:
        restore_env()
        for name in ("core.task_planner", "core.live_voice"):
            importlib.reload(importlib.import_module(name))


# ---------------------------------------------------------------- beyin anahtar kontrolü

def test_brain_anahtar_kontrolu():
    from core import brain as B

    try:
        env(brain="claude", ANTHROPIC_API_KEY="test-key")
        B._require_llm_key()   # düşmemeli
        check(True, "claude beyninde yalnız anthropic anahtarı yeter")
        env(brain="deepseek", ANTHROPIC_API_KEY="test-key")
        try:
            B._require_llm_key()
            msg = ""
        except RuntimeError as exc:
            msg = str(exc)
        check("anahtar" in msg, f"deepseek beyni + yalnız Claude anahtarı → açık mesajla düşer: {msg!r}")
        env(OPENROUTER_API_KEY="x")
        B._require_llm_key()
        check(True, "yalnız openrouter anahtarı yeter")
        env()
        try:
            B._require_llm_key()
            raised = False
        except RuntimeError:
            raised = True
        check(raised, "hiç LLM anahtarı yokken kurulum düşmeli")
    finally:
        restore_env()


# (test_brain_hizli_model_beyne_gore dropped: `brain._fast_model` is gone; the model always comes from the chain.)


# ---------------------------------------------------------------- görme

def test_vision_deepseek_degismez():
    from tools import vision as V

    calls = []
    try:
        env(brain="deepseek", ANTHROPIC_API_KEY="test-key", OPENROUTER_API_KEY="x")
        with patch.object(gw, "create", lambda *a, **k: calls.append((a, k)) or _resp("CLAUDE")), \
             patch.object(V, "_analyze_with_openrouter", lambda *a, **k: "ESKİ"):
            out = V._send_vision_request("QUJD", "image/png", "ne var?")
        check(out == "ESKİ", f"deepseek beyninde bugünkü yol: {out}")
        check(not calls, f"deepseek beyninde geçit çağrılmamalı: {calls}")
    finally:
        restore_env()


def test_vision_claude_ilk():
    from tools import vision as V

    calls = []

    def fake_create(purpose, **kw):
        calls.append((purpose, kw))
        return _resp("<think>x</think>CLAUDE GÖRDÜ")

    try:
        env(brain="claude", ANTHROPIC_API_KEY="test-key")
        with patch.object(gw, "create", fake_create), \
             patch.object(V, "_analyze_with_openrouter", lambda *a, **k: "ESKİ"):
            out = V._send_vision_request("QUJD", "image/png", "ne var?")
        check(out == "CLAUDE GÖRDÜ", f"claude beyninde ilk deneme geçit: {out}")
        check(len(calls) == 1 and calls[0][0] == "vision", f"amaç vision: {calls}")
        content = calls[0][1]["messages"][0]["content"]
        check(calls[0][1]["messages"][0]["role"] == "user" and content[0] == {"type": "text", "text": "ne var?"},
              f"metin parçası: {content}")
        check(content[1] == {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}},
              f"görüntü parçası: {content}")
        check(calls[0][1].get("max_tokens"), "max_tokens verilir")

        def boom(purpose, **kw):
            raise RuntimeError("claude yok")

        with patch.object(gw, "create", boom), \
             patch.object(V, "_analyze_with_openrouter", lambda *a, **k: "ESKİ"):
            out = V._send_vision_request("QUJD", "image/png", "ne var?")
        check(out == "ESKİ", f"hata → bugünkü yol: {out}")

        with patch.object(gw, "create", lambda purpose, **kw: _resp("")), \
             patch.object(V, "_analyze_with_openrouter", lambda *a, **k: "ESKİ"):
            out = V._send_vision_request("QUJD", "image/png", "ne var?")
        check(out == "ESKİ", f"boş cevap → bugünkü yol: {out}")

        # Anahtar yoksa geçit hiç denenmez.
        env(brain="claude")
        calls.clear()
        with patch.object(gw, "create", fake_create), \
             patch.object(V, "_analyze_with_openrouter", lambda *a, **k: "ESKİ"):
            out = V._send_vision_request("QUJD", "image/png", "ne var?")
        check(out == "ESKİ" and not calls, f"anahtarsız claude beyni: {out} {calls}")
    finally:
        restore_env()


def test_vision_amaci_yalniz_claude():
    """Hata avı A3 (2026-11-20): `vision` amacı yalnız anthropic çifti. Claude denemesi geçitte ağır OpenRouter qwen
    modeline düşüp `_send_vision_request`'in hızlı/bugünkü yolunu atlamasın (yedek orada: adım 1)."""
    from core import model_policy as mp

    raw = json.loads((ROOT / "config" / "agents.json").read_text(encoding="utf-8"))
    vision = (raw.get("purposes") or {}).get("vision") or []
    check(not vision, f"agents.json no longer writes a vision chain (role brain_only): {vision}")
    check(mp.role_of("vision") == "brain_only", f"vision role: {mp.role_of('vision')}")
    try:
        env(brain="claude", ANTHROPIC_API_KEY="test-key", OPENROUTER_API_KEY="x")
        # create("vision") bu zinciri dener: Claude düşerse geçit OpenRouter'a geçmez, çağıran bugünkü yola döner.
        ch = gw.build_chain("vision")
        # brain_only: the brain's own pairs and nothing else; never a weak backup (OpenRouter).
        check(ch == [("anthropic", SONNET)], f"geçit zinciri: {ch}")
    finally:
        restore_env()


def test_learner_beyne_gore_model():
    """Hata avı A1 (2026-11-20): bellek öğrenimi Claude beyninde "learn" rol zincirinden (Opus); DeepSeek beyninde
    bugünkü hızlı model; Claude-only kurulumda "DeepSeek anahtarı yok" diye düşmez."""
    from memory import learner as L

    seen = []

    class _Stop(Exception):
        pass

    class _Client:
        class chat:   # noqa: N801 — OpenAI istemci biçimi
            class completions:   # noqa: N801
                @staticmethod
                def create(**kw):
                    seen.append(kw.get("model", "YOK"))
                    raise _Stop()

    class _DB:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, *a):
            return SimpleNamespace(fetchone=lambda: None)

    msg = "Ben İstanbul'da yaşıyorum ve her sabah kahve içerim."
    try:
        with patch.object(L, "initialize_knowledge", lambda: None), patch.object(L, "connect", lambda: _DB()),              patch.object(L, "_load_existing_entities", lambda *a, **k: ({}, {}, "")):
            # the model switch: the learner never names a model, whatever the brain is (the `learn` chain picks it)
            for brain, want in (("deepseek", None), ("claude", None)):
                env(brain=brain, ANTHROPIC_API_KEY="test-key", DEEPSEEK_API_KEY="test-key")
                seen.clear()
                try:
                    L.learn_from_message(msg, client=_Client())
                except _Stop:
                    pass
                check(seen == [want], f"{brain} beyni öğrenme modeli: {seen} (beklenen {want})")
            env(brain="claude", ANTHROPIC_API_KEY="test-key")
            seen.clear()
            with patch("core.llm_gateway.make_client", lambda purpose="chat", timeout=None: _Client()):
                try:
                    L.learn_from_message(msg)
                except _Stop:
                    pass
            check(seen == [None], f"yalnız Claude anahtarıyla öğrenme istemcisi kurulur: {seen}")
    finally:
        restore_env()


# ---------------------------------------------------------------- ölçüm aracı

def test_eval_model_secenegi():
    from tools import understand_eval as UE

    seen = {}

    def fake_run_live(model=None, sample=None, grup=None):
        seen["model"] = model
        return {"satirlar": [], "dogruluk": 1.0, "yanlis_izin": 0, "yanlis_degisiklik": 0,
                "yanlis_karar_tehlikeli": 0, "yanlis_serit": 0, "yanlis_devam": 0, "yanlis_vazgec": 0, "yanlis_kirginlik": 0, "anlasilamadi": 0,
                "gecikme_p50": 0, "gecikme_max": 0, "dosya": "-"}

    with patch.object(UE, "run_live", fake_run_live):
        rc = UE.main(["--live", "--model", SONNET])
    check(seen.get("model") == SONNET and rc == 0, f"--model iletildi: {seen} rc={rc}")
    with patch.object(UE, "run_live", fake_run_live):
        UE.main(["--live"])
    check(seen.get("model") is None, f"--model yoksa None: {seen}")

    # run_live → understand(..., model=...)
    from core import understanding as U
    from tools import understand_cases as UC

    got = []
    tmp = Path(tempfile.mkdtemp(prefix="ueval_"))
    with patch.object(UE, "ROOT", tmp), \
         patch.object(UC, "CASES", [{"soz": "selam", "baglam": "serbest", "degisiklik": []}]), \
         patch.object(U, "understand", lambda *a, **k: got.append(k.get("model"))):
        UE.run_live(model=SONNET)
    check(got == [SONNET], f"understand model aldı: {got}")

    # understand(model=...) → llm_gateway.create(model=...)
    sent = []

    def fake_create(purpose, **kw):
        sent.append((purpose, kw))
        raise ConnectionError("ağ yok")   # a connection error: the retry matrix tries it once more

    with patch.object(U, "enabled", lambda: True), patch.object(gw, "create", fake_create):
        U.understand("selam", pending=[], context={}, model=SONNET)
        U.understand("selam", pending=[], context={})
    # a failed call is tried once more (2026-12-05): two requests per `understand`, the same request both times
    check(len(sent) == 2 * (1 + U.RETRIES), f"each failed understand is tried once more: {len(sent)}")
    check(sent[0][0] == "understand" and sent[0][1].get("model") == SONNET, f"create model: {sent[:1]}")
    check("model" not in sent[-1][1], f"model verilmezse istek bugünküyle aynı: {sent[-1:]}")


# ---------------------------------------------------------------- öz-farkındalık

def test_self_awareness_etkin_beyin():
    from core import self_awareness as SA

    try:
        with patch.object(SA, "load_manifest", lambda: {"version": "t"}), \
             patch.object(SA, "get_memory_stats", lambda: (0, 0)):
            env(brain="deepseek")
            s = SA.get_runtime_summary()
            check(f"Chat: {DEEPSEEK_MODEL}" in s and "deepseek" in s.split("Chat:")[1].split("|")[0],
                  f"deepseek beyni: {s}")
            check(SONNET not in s and f"Vision: {OPENROUTER_VISION_MODEL}" in s, f"deepseek beyninde bugünkü: {s}")
            env(brain="claude", ANTHROPIC_API_KEY="test-key")
            s = SA.get_runtime_summary()
            check(f"Chat: {SONNET}" in s and "claude" in s.split("Chat:")[1].split("|")[0], f"claude beyni: {s}")
            check(f"Vision: {SONNET}" in s, f"claude beyninde görme Claude: {s}")
            env(brain="claude", DEEPSEEK_API_KEY="x")   # anahtarsız Claude: gerçekte giden model söylenir
            s = SA.get_runtime_summary()
            check(f"Chat: {DEEPSEEK_MODEL}" in s, f"anahtarsız claude beyni: {s}")
    finally:
        restore_env()


# ---------------------------------------------------------------- brain mesaj sırası (istem önbelleği)

def test_brain_dinamik_blok_kullanicidan_sonra():
    from core import brain as B

    static = {"role": "system", "content": "STATİK"}
    hist = [{"role": "user", "content": "dün"}, {"role": "assistant", "content": "evet"},
            {"role": "user", "content": "bugün"}]
    msgs = [static] + hist
    idx = B._put_dynamic(msgs, None, "SAAT 12:00")
    check([m["role"] for m in msgs] == ["system", "user", "assistant", "user", "system"] and idx == 4,
          f"sıra: {[m['role'] for m in msgs]} idx={idx}")
    check(msgs[-2]["content"] == "bugün" and msgs[-1]["content"] == "SAAT 12:00", "son kullanıcı → dinamik")
    check(B._put_dynamic(msgs, idx, "SAAT 12:00\n\nİPUCU") == 4 and msgs[4]["content"].endswith("İPUCU")
          and len(msgs) == 5, "güncelleme yerinde")
    check(B._put_dynamic(list(msgs[:4]), None, "") is None, "boş dinamik blok eklenmez")

    # Önek turlar arası bayt bayt aynı: sonraki turun mesajları bu turun dinamik-öncesi kısmıyla başlar.
    nxt = [static] + hist + [{"role": "assistant", "content": "cevap"}, {"role": "user", "content": "yarın"}]
    B._put_dynamic(nxt, None, "SAAT 12:01")
    check(nxt[:4] == msgs[:4], "statik önek + geçmiş sabit kalır")

    # Claude bağdaştırıcısı: dinamik blok konuşma içi sistem mesajı olarak yerinde kalır.
    system, out, _ = AP._convert_messages(msgs, SONNET)
    check(system == ["STATİK"], f"üst düzey yalnız statik: {system}")
    check(out[-1]["role"] == "system" and "SAAT" in out[-1]["content"], f"dinamik en sonda yerinde: {out[-1]}")

    # Araç turu: asistan (tool_calls) + araç sonucu + "Araç sınırı doldu" → hepsi geçerli konum.
    tool_turn = msgs + [
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "t1", "type": "function", "function": {"name": "x", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "t1", "content": "sonuç"},
        {"role": "system", "content": "Araç sınırı doldu."},
    ]
    system, out, _ = AP._convert_messages(tool_turn, SONNET)
    roles = [m["role"] for m in out]
    check(system == ["STATİK"], f"araç turunda üst düzey yalnız statik: {system}")
    check(roles[-5:] == ["user", "system", "assistant", "user", "system"], f"araç turu sırası: {roles}")

    # Ön sonuç / boş cevap yeniden denemesi: dinamik bloğun hemen ardından sistem → tek konuşma içi mesaj.
    system, out, _ = AP._convert_messages(msgs + [{"role": "system", "content": "[ÖN SONUÇ]"}], SONNET)
    check(system == ["STATİK"] and out[-1]["role"] == "system" and "ÖN SONUÇ" in out[-1]["content"]
          and "SAAT" in out[-1]["content"], f"ardışık sistemler birleşir: {out[-1]}")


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
        print(f"CLAUDE CAGIRANLAR TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        sys.exit(1)
    print(f"CLAUDE CAGIRANLAR TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
