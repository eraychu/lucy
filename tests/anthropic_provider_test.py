"""Adım 2 / Task 1 — Anthropic bağdaştırıcısı: OpenAI biçimli istek → Claude Messages API → OpenAI biçimli cevap.

Gerçek `anthropic` SDK'sı sahte HTTP taşıyıcıyla (httpx2.MockTransport) çalışır: ağ yok, anahtar sahte ("test-key").
Denetlenen: istek gövdesi (sistem/araç/önbellek/beta/profil), cevap çevirisi (metin, araç, ret, yalnız düşünme), akış
parçaları (gateway `_stream_iter` ve brain `_stream_completion` biçimi), araç döngüsünde düşünme bloğunun değişmeden
geri gitmesi, mesaj sırası, zaman aşımı nesnesi ve hata yolu (gateway `_retry_after`).
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="anthropic_prov_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))

import anthropic  # noqa: E402
import httpx2  # noqa: E402

from core.llm.providers import anthropic_provider as AP  # noqa: E402
AP.purpose_ttl = lambda purpose: "1h"   # these tests pin the request shape; the TTL policy has its own test (wake_cost_6d_test)

PASS = 0
BETAS = ("server-side-fallback-2026-07-01", "thinking-binding-controls-2026-08-01")


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# ---------------------------------------------------------------- sahte taşıyıcı

class Fake:
    """Sıradaki hazır cevabı döner, her isteğin gövdesini/başlığını/zaman aşımını saklar."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def handler(self, request):
        self.requests.append({
            "body": json.loads(request.content.decode("utf-8")),
            "headers": dict(request.headers),
            "timeout": request.extensions.get("timeout"),
        })
        r = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        # Her istekte taze kopya: aynı Response nesnesi iki kez okunamaz.
        return httpx2.Response(r.status_code, headers=r.headers, content=r.content)

    @property
    def body(self):
        return self.requests[-1]["body"]

    def adapter(self):
        client = anthropic.Anthropic(api_key="test-key", max_retries=0,
                                     http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(self.handler)))
        return AP.AnthropicChatAdapter(api_key="test-key", client=client)


def message(content, stop_reason="end_turn", model="claude-sonnet-5-5", usage=None):
    return httpx2.Response(200, json={
        "id": "msg_test", "type": "message", "role": "assistant", "model": model,
        "content": content, "stop_reason": stop_reason, "stop_sequence": None,
        "usage": usage or {"input_tokens": 10, "output_tokens": 5,
                           "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
    })


def sse(events):
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events)
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode("utf-8"))


TOOLS = [{"type": "function", "function": {
    "name": "open_app", "description": "Uygulama açar",
    "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}}]


# ---------------------------------------------------------------- testler

def test_istek_cevirisi():
    f = Fake(message([{"type": "text", "text": "Tamam."}]))
    f.adapter().chat.completions.create(
        model="claude-sonnet-5-5", _lucy_purpose="chat",
        messages=[{"role": "system", "content": "Sen Lucy'sin."}, {"role": "user", "content": "merhaba"}],
        tools=TOOLS, tool_choice="required", temperature=0.7, top_p=0.9, presence_penalty=0.1,
        frequency_penalty=0.1, n=1, seed=3, logprobs=False, stream_options={"include_usage": True},
        extra_body={"thinking": {"type": "disabled"}, "reasoning_effort": "high"},
    )
    b = f.body
    check(isinstance(b["system"], list) and b["system"][0]["text"] == "Sen Lucy'sin.", f"sistem blokları: {b.get('system')}")
    check(b["system"][0].get("cache_control") == {"type": "ephemeral", "ttl": "1h"}, "ilk sistem bloğunda 1 saatlik cache_control")
    check(b["tools"][-1].get("cache_control") == {"type": "ephemeral", "ttl": "1h"}, "son araçta 1 saatlik cache_control")
    check(b["tools"][0]["input_schema"] == TOOLS[0]["function"]["parameters"], "input_schema == parameters")
    check(b["tools"][0]["name"] == "open_app" and b["tools"][0]["description"] == "Uygulama açar", "araç adı/açıklaması")
    check("cache_control" not in b and b["messages"][-1]["content"][-1].get("cache_control") == {"type": "ephemeral"},
          "otomatik üst düzey yok; geçmişin sonunda (dinamik bloktan önce) 5 dk kesme noktası")
    for k in ("temperature", "top_p", "top_k", "presence_penalty", "frequency_penalty", "stream_options", "n",
              "seed", "logprobs", "reasoning_effort", "extra_body"):
        check(k not in b, f"{k} gönderilmez")
    check(b["tool_choice"] == {"type": "auto"}, f"required → auto: {b['tool_choice']}")
    check(b["fallbacks"] == "default", "fallbacks default")
    beta = f.requests[-1]["headers"].get("anthropic-beta", "")
    check(all(x in beta for x in BETAS), f"iki beta başlıkta: {beta}")
    check(b["model"] == "claude-sonnet-5-5", "model")
    check(b["max_tokens"] == 16000, f"akışsız varsayılan max_tokens: {b['max_tokens']}")
    check(b["messages"] == [{"role": "user", "content": [{"type": "text", "text": "merhaba", "cache_control": {"type": "ephemeral"}}]}],
          f"mesajlar: {b['messages']}")
    check(b["thinking"]["type"] == "adaptive", "DeepSeek extra_body thinking gitmez; profil gider (chat adaptive)")
    check(b["output_config"] == {"effort": "medium"}, f"chat profili effort medium: {b['output_config']}")
    check("stream" not in b or b["stream"] is False, "akışsız")

    f = Fake(message([{"type": "text", "text": "x"}]))
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "a"}],
                                        tools=TOOLS, tool_choice={"type": "function", "function": {"name": "open_app"}})
    check(f.body["tool_choice"] == {"type": "auto"}, "belirli araç zorlaması → auto")
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "a"}],
                                        tools=TOOLS, tool_choice="none")
    check(f.body["tool_choice"] == {"type": "none"}, "none → none")
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "a"}],
                                        tool_choice="auto")
    check("tool_choice" not in f.body and "tools" not in f.body, "araç yoksa tool_choice gönderilmez")
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "a"}],
                                        max_tokens=300, stop=["SON"], _lucy_purpose="summarize")
    check(f.body["max_tokens"] == 300 and f.body["stop_sequences"] == ["SON"], "max_tokens ve stop korunur (between_tools)")


def test_profil_sonnet():
    f = Fake(message([{"type": "text", "text": "x"}]))
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", _lucy_purpose="understand",
                                        messages=[{"role": "user", "content": "a"}])
    check(f.body["thinking"] == {"type": "between_tools"}, f"Sonnet understand → between_tools: {f.body['thinking']}")
    check(f.body["output_config"]["effort"] == "low", "understand effort low")
    check("_lucy_purpose" not in f.body, "_lucy_purpose istekten çıkarılır")
    p = AP.profile_for("understand", "claude-sonnet-5-5")
    check(p == {"thinking": {"type": "between_tools"}, "effort": "low"}, f"profile_for understand: {p}")
    p = AP.profile_for("chat", "claude-sonnet-5-5")
    check(p["effort"] == "medium" and p["thinking"]["type"] == "adaptive", f"profile_for chat (adaptive, step 3): {p}")


def test_profil_opus():
    f = Fake(message([{"type": "text", "text": "x"}], model="claude-opus-5-5"))
    f.adapter().chat.completions.create(model="claude-opus-5-5", _lucy_purpose="planner",
                                        messages=[{"role": "user", "content": "plan yap"}])
    t = f.body["thinking"]
    check(t["type"] == "adaptive", f"Opus planner adaptive: {t}")
    check(t.get("block_binding", {}).get("prefix_mismatch_behavior") == "drop_block", "block_binding drop_block")
    check(f.body["output_config"]["effort"] == "high", "planner effort high")
    f.adapter().chat.completions.create(model="claude-opus-5-5", _lucy_purpose="understand",
                                        messages=[{"role": "user", "content": "a"}])
    check(f.body["thinking"]["type"] == "adaptive", "Sonnet profili isteyen amaç + Opus modeli → yine adaptive")
    check(f.body["output_config"]["effort"] == "low", "effort açıkça verilir")
    for purpose in ("planner", "chat", "understand", "bilinmeyen_amac"):
        p = AP.profile_for(purpose, "claude-opus-5-5")
        check(p["thinking"]["type"] == "adaptive" and p["effort"], f"Opus'a between_tools/disabled ASLA: {purpose} {p}")


def test_cevap_metin():
    usage = {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 20}
    f = Fake(message([{"type": "text", "text": "Merhaba "}, {"type": "text", "text": "Eray."}], usage=usage))
    r = f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "selam"}])
    m = r.choices[0].message
    check(m.content == "Merhaba Eray.", f"metin: {m.content!r}")
    check(m.tool_calls is None, "araç yok")
    check(r.choices[0].finish_reason == "stop", "stop")
    check(r.model == "claude-sonnet-5-5", "model")
    u = r.usage
    check(u.prompt_tokens == 130, f"prompt = input + cache_read + cache_creation: {u.prompt_tokens}")
    check(u.completion_tokens == 5 and u.total_tokens == 135, "completion/total")
    check(u.prompt_cache_hit_tokens == 100, "cache hit = cache_read")
    check(m.model_dump(exclude_none=True)["role"] == "assistant", "brain model_dump(exclude_none=True) çalışır")


def test_cevap_arac():
    f = Fake(message([{"type": "text", "text": "Açıyorum."},
                      {"type": "tool_use", "id": "toolu_1", "name": "open_app", "input": {"name": "Opera"}}],
                     stop_reason="tool_use"))
    r = f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "opera aç"}],
                                            tools=TOOLS)
    tc = r.choices[0].message.tool_calls
    check(tc and len(tc) == 1, f"bir araç çağrısı: {tc}")
    check(tc[0].id == "toolu_1" and tc[0].type == "function" and tc[0].function.name == "open_app", "kimlik/ad")
    check(isinstance(tc[0].function.arguments, str) and json.loads(tc[0].function.arguments) == {"name": "Opera"},
          "arguments JSON dizesi")
    check(r.choices[0].finish_reason == "tool_calls", "finish tool_calls")
    check(r.choices[0].message.content == "Açıyorum.", "ara metin")


def test_arac_dongusu_dusunme_korunur():
    first = message([{"type": "thinking", "thinking": "", "signature": "sig-abc"},
                     {"type": "tool_use", "id": "toolu_9", "name": "open_app", "input": {"name": "Opera"}}],
                    stop_reason="tool_use", model="claude-opus-5-5")
    second = message([{"type": "text", "text": "Açtım."}], model="claude-opus-5-5")
    f = Fake(first, second)
    ad = f.adapter()
    msgs = [{"role": "system", "content": "Sen Lucy'sin."}, {"role": "user", "content": "opera aç"}]
    r = ad.chat.completions.create(model="claude-opus-5-5", _lucy_purpose="planner", messages=msgs, tools=TOOLS)
    check(r.choices[0].message.content == "", "yalnız düşünme + araç → içerik boş")
    msgs = msgs + [r.choices[0].message.model_dump(exclude_none=True),
                   {"role": "tool", "tool_call_id": "toolu_9", "content": "Opera açıldı"}]
    r2 = ad.chat.completions.create(model="claude-opus-5-5", _lucy_purpose="planner", messages=msgs, tools=TOOLS)
    check(r2.choices[0].message.content == "Açtım.", "ikinci tur metni")
    b = f.body
    asst = b["messages"][1]
    check(asst["role"] == "assistant" and isinstance(asst["content"], list), f"asistan blokları: {asst}")
    check(asst["content"][0]["type"] == "thinking" and asst["content"][0]["signature"] == "sig-abc",
          f"düşünme bloğu ilk sırada, imza aynı: {asst['content'][0]}")
    check(asst["content"][1]["type"] == "tool_use" and asst["content"][1]["id"] == "toolu_9"
          and asst["content"][1]["input"] == {"name": "Opera"}, "tool_use değişmeden")
    user = b["messages"][2]
    check(user["role"] == "user" and user["content"][0]["type"] == "tool_result", f"tool_result user'da: {user}")
    check(user["content"][0]["tool_use_id"] == "toolu_9" and user["content"][0]["content"] == "Opera açıldı",
          "tool_use_id doğru")


def test_ardisik_tool_mesajlari():
    f = Fake(message([{"type": "text", "text": "İkisi de tamam."}]))
    msgs = [
        {"role": "user", "content": "iki iş"},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "call_a", "type": "function", "function": {"name": "open_app", "arguments": '{"name": "A"}'}},
            {"id": "call_b", "type": "function", "function": {"name": "open_app", "arguments": "bozuk json"}}]},
        {"role": "tool", "tool_call_id": "call_a", "content": "A açıldı"},
        {"role": "tool", "tool_call_id": "call_b", "content": "B açıldı"},
    ]
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=msgs, tools=TOOLS)
    b = f.body["messages"]
    check(len(b) == 3, f"user, assistant, tek user: {b}")
    asst = b[1]["content"]
    check([x["type"] for x in asst] == ["tool_use", "tool_use"], f"boş metin bloğu gönderilmez: {asst}")
    check(asst[0]["input"] == {"name": "A"} and asst[1]["input"] == {}, "araç girdisi JSON nesnesi (bozuksa {})")
    res = b[2]["content"]
    check(b[2]["role"] == "user" and [x["tool_use_id"] for x in res] == ["call_a", "call_b"], f"iki tool_result: {res}")


def test_gorsel():
    f = Fake(message([{"type": "text", "text": "Bir kedi."}]))
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", _lucy_purpose="vision", messages=[
        {"role": "user", "content": [{"type": "text", "text": "bu ne?"},
                                     {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}},
                                     {"type": "image_url", "image_url": {"url": "https://ornek.test/a.jpg"}}]}])
    c = f.body["messages"][0]["content"]
    check(c[0] == {"type": "text", "text": "bu ne?"}, "metin parçası")
    check(c[1] == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}},
          f"data URI → base64 görsel: {c[1]}")
    c[2].pop("cache_control", None)   # history breakpoint lands on the last block
    check(c[2] == {"type": "image", "source": {"type": "url", "url": "https://ornek.test/a.jpg"}}, f"URL görsel: {c[2]}")


def test_single_shot_no_history_breakpoint():
    """2026-11-29 cost pass: a single-shot request's own volatile turn is not written to cache (never read); the
    stable system keeps its 1 h breakpoint; a conversation keeps its history breakpoint."""
    f = Fake(message([{"type": "text", "text": "{}"}]))
    ad = f.adapter()
    ad.chat.completions.create(model="claude-sonnet-5-5", _lucy_purpose="understand", messages=[
        {"role": "system", "content": "statik"}, {"role": "user", "content": "değişen bağlam"}])
    check(f.body["system"][0].get("cache_control") == {"type": "ephemeral", "ttl": "1h"}, "stable system cached")
    check("cache_control" not in json.dumps(f.body["messages"]), f"volatile turn not written: {f.body['messages']}")
    ad.chat.completions.create(model="claude-sonnet-5-5", _lucy_purpose="chat", messages=[
        {"role": "system", "content": "statik"}, {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"}, {"role": "user", "content": "c"}])
    check(f.body["messages"][-1]["content"][-1].get("cache_control") == {"type": "ephemeral"},
          "a conversation keeps its history breakpoint")


def test_json_object():
    f = Fake(message([{"type": "text", "text": "```json\n{\"a\": 1}\n```"}]))
    r = f.adapter().chat.completions.create(model="claude-sonnet-5-5", response_format={"type": "json_object"},
                                            messages=[{"role": "system", "content": "Anla."},
                                                      {"role": "user", "content": "x"}])
    sys_text = " ".join(s["text"] for s in f.body["system"])
    check("JSON" in sys_text, f"sistemde JSON talimatı: {sys_text}")
    check("response_format" not in f.body, "response_format gönderilmez")
    check(r.choices[0].message.content == '{"a": 1}', f"çit temizlenir: {r.choices[0].message.content!r}")
    check(json.loads(r.choices[0].message.content) == {"a": 1}, "geçerli JSON")

    schema = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"], "additionalProperties": False}
    f = Fake(message([{"type": "text", "text": "{\"a\": 2}"}]))
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}],
                                        response_format={"type": "json_schema",
                                                         "json_schema": {"name": "s", "schema": schema}})
    check(f.body["output_config"].get("format") == {"type": "json_schema", "schema": schema},
          f"json_schema → output_config.format: {f.body['output_config']}")


def test_ret():
    f = Fake(message([{"type": "text", "text": "Bunu"}], stop_reason="refusal"))
    r = f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}])
    check(r.choices[0].message.content == "", "ret → boş içerik")
    check(r.choices[0].finish_reason == "content_filter", "ret → content_filter")
    check(r.choices[0].message.tool_calls is None, "ret → araç yok")


def test_yalniz_dusunme():
    f = Fake(message([{"type": "thinking", "thinking": "", "signature": "s"}], model="claude-opus-5-5"))
    r = f.adapter().chat.completions.create(model="claude-opus-5-5", messages=[{"role": "user", "content": "x"}])
    check(r.choices[0].message.content == "", "yalnız thinking → boş dize")
    check(r.choices[0].finish_reason == "stop", "stop")


def test_mesaj_sirasi():
    f = Fake(message([{"type": "text", "text": "x"}]))
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[
        {"role": "system", "content": "Sen Lucy'sin."},
        {"role": "assistant", "content": "Merhaba Eray."},
        {"role": "user", "content": [{"type": "text", "text": ""}, {"type": "text", "text": "selam"}]},
        {"role": "assistant", "content": ""},
        {"role": "user", "content": "naber"},
        {"role": "system", "content": "Kısa konuş."},
    ])
    b = f.body
    m = b["messages"]
    check(m[0]["role"] == "user", f"ilk mesaj asistan ise önüne user eklenir: {m[0]}")
    check(m[1] == {"role": "assistant", "content": [{"type": "text", "text": "Merhaba Eray."}]}
          or m[1] == {"role": "assistant", "content": "Merhaba Eray."}, f"asistan: {m[1]}")
    roles = [x["role"] for x in m if x["role"] != "system"]
    check(all(roles[i] != roles[i + 1] for i in range(len(roles) - 1)), f"roller sırayla değişir: {roles}")
    check(roles[-1] == "user", "son konuşma mesajı user (prefill yok)")

    def texts(content):
        return [content] if isinstance(content, str) else [x.get("text") for x in content if x.get("type") == "text"]

    all_texts = [t for x in m for t in texts(x["content"])]
    check("" not in all_texts, f"boş metin bloğu gönderilmez: {all_texts}")
    check("selam" in all_texts and "naber" in all_texts, "kullanıcı metinleri korunur")
    sys_texts = [s["text"] for s in b["system"]]
    check(sys_texts == ["Sen Lucy'sin."], f"baştaki sistem üst düzeyde: {sys_texts}")
    check(m[-1] == {"role": "system", "content": "Kısa konuş."}, f"geçerli konumdaki ara sistem mesajı yerinde: {m[-1]}")
    check(b["system"][0].get("cache_control") == {"type": "ephemeral", "ttl": "1h"}, "önbellek ilk blokta kalır")

    f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[
        {"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}])
    check(f.body["messages"][-1]["role"] == "user", "asistanla biten konuşmaya prefill gönderilmez")


def _stream_events():
    return [
        {"type": "message_start", "message": {
            "id": "msg_s", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": [],
            "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": 12, "output_tokens": 1, "cache_read_input_tokens": 40,
                      "cache_creation_input_tokens": 8}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "gizli"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "sig-s"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Merhaba "}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Eray."}},
        {"type": "content_block_stop", "index": 1},
        {"type": "content_block_start", "index": 2,
         "content_block": {"type": "tool_use", "id": "toolu_s1", "name": "open_app", "input": {}}},
        {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": "{\"name\": "}},
        {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": "\"Opera\"}"}},
        {"type": "content_block_stop", "index": 2},
        {"type": "message_delta", "delta": {"type": "message_delta", "stop_reason": "tool_use", "stop_sequence": None},
         "usage": {"output_tokens": 30}},
        {"type": "message_stop"},
    ]


def test_akis_metin_ve_arac():
    f = Fake(sse(_stream_events()), message([{"type": "text", "text": "Açtım."}]))
    ad = f.adapter()
    msgs = [{"role": "user", "content": "opera aç"}]
    chunks = list(ad.chat.completions.create(model="claude-sonnet-5-5", messages=msgs, tools=TOOLS, stream=True,
                                             stream_options={"include_usage": True}))
    check(f.requests[0]["body"].get("stream") is True, "akış isteği")
    check(f.requests[0]["body"]["max_tokens"] == 64000, "akış varsayılan max_tokens 64000")
    check("stream_options" not in f.requests[0]["body"], "stream_options gönderilmez")
    text = "".join((c.choices[0].delta.content or "") for c in chunks if c.choices)
    check(text == "Merhaba Eray.", f"birleşen metin (düşünme sızmaz): {text!r}")
    calls = {}
    for c in chunks:
        if not c.choices:
            continue
        for d in c.choices[0].delta.tool_calls or []:
            e = calls.setdefault(d.index, {"id": None, "name": "", "args": ""})
            if d.id:
                e["id"] = d.id
            if d.function and d.function.name:
                e["name"] += d.function.name
            if d.function and d.function.arguments:
                e["args"] += d.function.arguments
    check(list(calls) == [0], f"araç index 0: {calls}")
    check(calls[0]["id"] == "toolu_s1" and calls[0]["name"] == "open_app", f"id/ad: {calls[0]}")
    check(json.loads(calls[0]["args"]) == {"name": "Opera"}, f"arguments: {calls[0]['args']!r}")
    finishes = [c.choices[0].finish_reason for c in chunks if c.choices and c.choices[0].finish_reason]
    check(finishes == ["tool_calls"], f"finish_reason: {finishes}")
    last = chunks[-1]
    check(last.choices == [] and last.usage is not None, "son parça choices=[] ve usage")
    check(last.usage.prompt_tokens == 60 and last.usage.prompt_cache_hit_tokens == 40, f"akış usage: {last.usage}")
    check(last.usage.completion_tokens == 30, "akış completion")
    check(all(c.usage is None for c in chunks[:-1]), "usage yalnız son parçada")

    # Akıştaki düşünme bloğu da araç döngüsünde değişmeden geri gider.
    msgs = msgs + [{"role": "assistant", "content": "Merhaba Eray.", "tool_calls": [
        {"id": "toolu_s1", "type": "function", "function": {"name": "open_app", "arguments": calls[0]["args"]}}]},
        {"role": "tool", "tool_call_id": "toolu_s1", "content": "açıldı"}]
    ad.chat.completions.create(model="claude-sonnet-5-5", messages=msgs, tools=TOOLS)
    asst = f.body["messages"][1]["content"]
    check(asst[0]["type"] == "thinking" and asst[0]["signature"] == "sig-s", f"akış düşünmesi geri gider: {asst}")
    check([x["type"] for x in asst] == ["thinking", "text", "tool_use"], "blok sırası değişmez")


def test_akis_ret_ve_hata():
    ev = _stream_events()[:1] + [
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"type": "message_delta", "stop_reason": "refusal", "stop_sequence": None},
         "usage": {"output_tokens": 2}},
        {"type": "message_stop"}]
    f = Fake(sse(ev))
    chunks = list(f.adapter().chat.completions.create(model="claude-sonnet-5-5",
                                                      messages=[{"role": "user", "content": "x"}], stream=True))
    finishes = [c.choices[0].finish_reason for c in chunks if c.choices and c.choices[0].finish_reason]
    check(finishes == ["content_filter"], f"akışta ret → content_filter: {finishes}")

    f = Fake(httpx2.Response(500, json={"type": "error", "error": {"type": "api_error", "message": "boom"}}))
    try:
        it = f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}],
                                                 stream=True)
        list(it)
        check(False, "akış hatası yükselmeli")
    except anthropic.APIStatusError as exc:
        check(exc.status_code == 500, "akış hatası APIStatusError")


def test_zaman_asimi_nesnesi():
    import httpx  # openai'nin httpx'i (gateway _stream_timeout bunu verir)
    f = Fake(message([{"type": "text", "text": "x"}]))
    ad = f.adapter()
    r = ad.chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}],
                                   timeout=httpx.Timeout(10.0))
    check(r.choices[0].message.content == "x", "httpx.Timeout ile çökmez")
    ad.chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}],
                               timeout=httpx.Timeout(10.0, connect=5.0, read=3.0))
    t = f.requests[-1]["timeout"]
    check(t == {"connect": 5.0, "read": 3.0, "write": 10.0, "pool": 10.0}, f"zaman aşımı alanları korunur: {t}")
    ad.chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}], timeout=7)
    t = f.requests[-1]["timeout"]
    check(t and t.get("read") == 7.0, f"sayı zaman aşımı: {t}")
    f2 = Fake(sse(_stream_events()))
    chunks = list(f2.adapter().chat.completions.create(model="claude-sonnet-5-5",
                                                       messages=[{"role": "user", "content": "x"}], stream=True,
                                                       timeout=httpx.Timeout(10.0, connect=5.0, read=3.0)))
    check(chunks and f2.requests[-1]["timeout"]["read"] == 3.0, "akışta httpx.Timeout ile çökmez")


def test_hata_yolu():
    f = Fake(httpx2.Response(429, headers={"retry-after": "7"},
                             json={"type": "error", "error": {"type": "rate_limit_error", "message": "yavaş"}}))
    try:
        f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}])
        check(False, "429 yükselmeli")
    except anthropic.RateLimitError as exc:
        check(exc.status_code == 429 and exc.response.headers.get("retry-after") == "7", "status/başlık")
        from core import llm_gateway
        check(llm_gateway._retry_after(exc) == 7.0, "gateway _retry_after Anthropic hatasını okur")


def test_lru():
    for i in range(300):
        AP.remember_assistant_blocks([f"lru_{i}"], [{"type": "tool_use", "id": f"lru_{i}", "name": "x", "input": {}}])
    check(len(AP._ASSISTANT_BLOCKS) <= 256, f"LRU en çok 256: {len(AP._ASSISTANT_BLOCKS)}")
    check("lru_0" not in AP._ASSISTANT_BLOCKS and "lru_299" in AP._ASSISTANT_BLOCKS, "eski giriş düşer")


# ---------------------------------------------------------------- düzeltme turu 1

def _tool_turn(ad, f, model, purpose, system, tool_id, tools=TOOLS):
    """1. tur: düşünme + tool_use döner; araç sonucu eklenmiş geçmişi verir."""
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": "opera aç"}]
    r = ad.chat.completions.create(model=model, _lucy_purpose=purpose, messages=msgs, tools=tools)
    return msgs + [r.choices[0].message.model_dump(exclude_none=True),
                   {"role": "tool", "tool_call_id": tool_id, "content": "Opera açıldı"}]


def _thinking_tool_msg(tool_id, model):
    return message([{"type": "thinking", "thinking": "", "signature": f"sig-{tool_id}"},
                    {"type": "tool_use", "id": tool_id, "name": "open_app", "input": {"name": "Opera"}}],
                   stop_reason="tool_use", model=model)


def test_son_tur_aracsiz():
    # brain son turları (araç sınırı / "Tur bitti") geçmişte tool_use varken `tools` göndermiyor → Claude 400.
    f = Fake(_thinking_tool_msg("toolu_final", "claude-opus-5-5"), message([{"type": "text", "text": "Bitti."}]))
    ad = f.adapter()
    hist = _tool_turn(ad, f, "claude-opus-5-5", "planner", "Sen Lucy'sin.", "toolu_final")
    first_tools = f.requests[0]["body"]["tools"]
    ad.chat.completions.create(model="claude-opus-5-5", _lucy_purpose="planner", messages=hist + [
        {"role": "system", "content": "Tur bitti. Durumu bildir."}])
    b = f.body
    check(b.get("tools") == first_tools, f"hatırlanan araçlar yeniden gider: {b.get('tools')}")
    check(b.get("tool_choice") == {"type": "none"}, f"araçsız son tur → tool_choice none: {b.get('tool_choice')}")
    check(b["messages"][1]["content"][0]["type"] == "thinking", "aynı sistem+araç → düşünme bloğu korunur")

    # LRU'da olmayan (OpenAI biçimli) geçmiş: araç tanımı tool_use adlarından kurulur.
    f = Fake(message([{"type": "text", "text": "Tamam."}]))
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call_yok", "type": "function", "function": {"name": "close_app", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "call_yok", "content": "kapandı"}])
    b = f.body
    check([t["name"] for t in b.get("tools", [])] == ["close_app"], f"bilinmeyen geçmiş → kurulmuş araç: {b.get('tools')}")
    check(b.get("tool_choice") == {"type": "none"}, "kurulmuş araçla da tool_choice none")
    f.adapter().chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}])
    check("tools" not in f.body and "tool_choice" not in f.body, "geçmişte tool_use yoksa araç eklenmez")


def test_between_tools_parmak_izi():
    def run(system, purpose, tool_id, next_system):
        f = Fake(_thinking_tool_msg(tool_id, "claude-sonnet-5-5"), message([{"type": "text", "text": "ok"}]))
        ad = f.adapter()
        hist = _tool_turn(ad, f, "claude-sonnet-5-5", purpose, system, tool_id)
        hist[0] = {"role": "system", "content": next_system}
        ad.chat.completions.create(model="claude-sonnet-5-5", _lucy_purpose=purpose, messages=hist, tools=TOOLS)
        return [x["type"] for x in f.body["messages"][1]["content"]], f.body["thinking"]

    types, th = run("A", "summarize", "toolu_bt1", "A")
    check(th == {"type": "between_tools"} and types[0] == "thinking", f"aynı parmak izi → düşünme kalır: {types}")
    types, th = run("A", "summarize", "toolu_bt2", "B")
    check("thinking" not in types and "tool_use" in types, f"between_tools + farklı sistem → düşünme atılır: {types}")
    types, th = run("A", "planner", "toolu_bt3", "B")
    check(th["type"] == "adaptive" and types[0] == "thinking", f"adaptive'de drop_block işi görür, blok kalır: {types}")


def test_konusma_ici_sistem():
    f = Fake(message([{"type": "text", "text": "ok"}]))
    ad = f.adapter()
    ad.chat.completions.create(model="claude-sonnet-5-5", tools=TOOLS, messages=[
        {"role": "system", "content": "statik"},
        {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"},
        {"role": "system", "content": "dinamik"},          # asistandan sonra → geçersiz konum → üst düzey
        {"role": "user", "content": "c"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call_ks", "type": "function", "function": {"name": "open_app", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "call_ks", "content": "tamam"},
        {"role": "system", "content": "Araç sınırı doldu."},  # tool_result'tan sonra ve en sonda → geçerli
    ])
    b = f.body
    check([s["text"] for s in b["system"]] == ["statik", "dinamik"], f"geçersiz konum üst düzeye: {b['system']}")
    check(b["messages"][-1] == {"role": "system", "content": "Araç sınırı doldu."}, f"geçerli konum yerinde: {b['messages'][-1]}")
    check(sum(1 for x in b["messages"] if x["role"] == "system") == 1, "yalnız geçerli olan mesajlarda")

    ad.chat.completions.create(model="claude-opus-5-5", messages=[
        {"role": "user", "content": "a"}, {"role": "system", "content": "X"},
        {"role": "assistant", "content": "b"}, {"role": "user", "content": "c"}])
    check([x["role"] for x in f.body["messages"]] == ["user", "system", "assistant", "user"],
          f"user'dan sonra, ardından asistan → yerinde: {f.body['messages']}")
    ad.chat.completions.create(model="claude-sonnet-5-5", messages=[
        {"role": "user", "content": "a"}, {"role": "system", "content": "Y"}, {"role": "user", "content": "c"}])
    check(all(x["role"] != "system" for x in f.body["messages"]) and f.body["system"][-1]["text"] == "Y",
          "ardından user gelen sistem mesajı üst düzeye katılır")
    ad.chat.completions.create(model="claude-sonnet-5-5", messages=[
        {"role": "system", "content": "statik"}, {"role": "system", "content": "dinamik"},
        {"role": "user", "content": "a"}, {"role": "system", "content": "A"}, {"role": "system", "content": "B"}])
    check(f.body["system"] == [{"type": "text", "text": "statik", "cache_control": {"type": "ephemeral", "ttl": "1h"}},
                               {"type": "text", "text": "dinamik"}],
          f"baştaki ardışık sistemler ayrı blok; önbellekli ilk blok statik kalır: {f.body['system']}")
    check(f.body["messages"][-1] == {"role": "system", "content": "A\n\nB"},
          f"geçerli konumdaki ardışık sistemler tek konuşma içi mesaj: {f.body['messages']}")
    ad.chat.completions.create(model="claude-opus-5", messages=[
        {"role": "user", "content": "a"}, {"role": "system", "content": "Z"}])
    check(all(x["role"] != "system" for x in f.body["messages"]) and f.body["system"][-1]["text"] == "Z",
          "5.5 dışı modelde hepsi üst düzeyde")


def test_fallback_kesimi():
    fb = {"type": "fallback", "from": {"model": "claude-opus-5-5"}, "to": {"model": "claude-opus-5"},
          "trigger": {"type": "refusal", "category": "cyber"}}
    f = Fake(message([{"type": "thinking", "thinking": "", "signature": "sig-once"},
                      {"type": "tool_use", "id": "toolu_once", "name": "open_app", "input": {"name": "A"}},
                      fb,
                      {"type": "text", "text": "Devam ediyorum."},
                      {"type": "tool_use", "id": "toolu_sonra", "name": "open_app", "input": {"name": "B"}}],
                     stop_reason="tool_use", model="claude-opus-5"),
             message([{"type": "text", "text": "ok"}]))
    ad = f.adapter()
    msgs = [{"role": "user", "content": "x"}]
    r = ad.chat.completions.create(model="claude-opus-5-5", messages=msgs, tools=TOOLS)
    ids = [tc.id for tc in r.choices[0].message.tool_calls or []]
    check(ids == ["toolu_sonra"], f"yedekten önceki tool_use araç çağrısı olmaz: {ids}")
    msgs = msgs + [r.choices[0].message.model_dump(exclude_none=True),
                   {"role": "tool", "tool_call_id": "toolu_sonra", "content": "B açıldı"}]
    ad.chat.completions.create(model="claude-opus-5-5", messages=msgs, tools=TOOLS)
    asst = f.body["messages"][1]["content"]
    types = [x["type"] for x in asst]
    check("thinking" not in types, f"yedekten önceki düşünme saklanmaz: {types}")
    check([x.get("id") for x in asst if x["type"] == "tool_use"] == ["toolu_sonra"], "yedekten önceki tool_use saklanmaz")
    check("fallback" in types and types.index("fallback") < types.index("tool_use"), f"fallback bloğu yerinde: {types}")

    ev = _stream_events()[:1] + [
        {"type": "content_block_start", "index": 0,
         "content_block": {"type": "tool_use", "id": "toolu_s_once", "name": "open_app", "input": {}}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": "{}"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": fb},
        {"type": "content_block_stop", "index": 1},
        {"type": "content_block_start", "index": 2,
         "content_block": {"type": "tool_use", "id": "toolu_s_sonra", "name": "open_app", "input": {}}},
        {"type": "content_block_delta", "index": 2,
         "delta": {"type": "input_json_delta", "partial_json": "{\"name\": \"B\"}"}},
        {"type": "content_block_stop", "index": 2},
        {"type": "message_delta", "delta": {"type": "message_delta", "stop_reason": "tool_use", "stop_sequence": None},
         "usage": {"output_tokens": 9}},
        {"type": "message_stop"}]
    f = Fake(sse(ev))
    chunks = list(f.adapter().chat.completions.create(model="claude-opus-5-5", tools=TOOLS, stream=True,
                                                      messages=[{"role": "user", "content": "x"}]))
    sids = [d.id for c in chunks if c.choices for d in (c.choices[0].delta.tool_calls or []) if d.id]
    check(sids == ["toolu_s_sonra"], f"akışta da yedekten önceki araç yüzeye çıkmaz: {sids}")
    idx = {d.index for c in chunks if c.choices for d in (c.choices[0].delta.tool_calls or [])}
    check(idx == {0}, f"kalan araç index 0: {idx}")


def test_bos_metin_geri_cagrilan():
    AP.remember_assistant_blocks(["toolu_bos"], [
        {"type": "thinking", "thinking": "", "signature": "sig-bos"},
        {"type": "text", "text": "   "},
        {"type": "tool_use", "id": "toolu_bos", "name": "open_app", "input": {}}])
    f = Fake(message([{"type": "text", "text": "ok"}]))
    f.adapter().chat.completions.create(model="claude-opus-5-5", tools=TOOLS, messages=[
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "toolu_bos", "type": "function", "function": {"name": "open_app", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "toolu_bos", "content": "ok"}])
    asst = f.body["messages"][1]["content"]
    check([x["type"] for x in asst] == ["thinking", "tool_use"], f"geri çağrılan boş metin atılır: {asst}")
    check(asst[0] == {"type": "thinking", "thinking": "", "signature": "sig-bos"}, "düşünme bloğuna dokunulmaz")


class _TrackedStream(httpx2.SyncByteStream):
    def __init__(self, body: bytes):
        self.body = body
        self.closed = False

    def __iter__(self):
        yield self.body

    def close(self):
        self.closed = True


def test_akis_kapanir():
    import gc
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in _stream_events()).encode()
    streams = []

    def handler(request):
        s = _TrackedStream(body)
        streams.append(s)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=s)

    client = anthropic.Anthropic(api_key="test-key", max_retries=0,
                                 http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
    ad = AP.AnthropicChatAdapter(api_key="test-key", client=client)
    it = ad.chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}], stream=True)
    check(not streams[-1].closed, "akış açık başlar")
    it.close()
    check(streams[-1].closed, "yinelenmeden close() SDK akışını kapatır")
    it = ad.chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}], stream=True)
    del it
    gc.collect()
    check(streams[-1].closed, "bırakılan yineleyici akışı kapatır")
    it = ad.chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "user", "content": "x"}], stream=True)
    for _c in it:
        break
    it.close()
    check(streams[-1].closed, "erken break + close kapatır")


def test_max_tokens_tabani():
    f = Fake(message([{"type": "text", "text": "x"}], model="claude-opus-5-5"))
    ad = f.adapter()
    ad.chat.completions.create(model="claude-opus-5-5", _lucy_purpose="critic", max_tokens=420,
                               messages=[{"role": "user", "content": "x"}])
    check(f.body["max_tokens"] == 16000, f"adaptive akışsız taban 16000: {f.body['max_tokens']}")
    ad.chat.completions.create(model="claude-opus-5-5", _lucy_purpose="recovery", max_tokens=20000,
                               messages=[{"role": "user", "content": "x"}])
    check(f.body["max_tokens"] == 20000, "büyük değer korunur")
    ad.chat.completions.create(model="claude-sonnet-5-5", _lucy_purpose="summarize", max_tokens=300,
                               messages=[{"role": "user", "content": "x"}])
    check(f.body["max_tokens"] == 300, "Sonnet between_tools çağıranın değerini korur")
    f2 = Fake(sse(_stream_events()))
    list(f2.adapter().chat.completions.create(model="claude-opus-5-5", _lucy_purpose="recovery", max_tokens=380,
                                              stream=True, messages=[{"role": "user", "content": "x"}]))
    check(f2.body["max_tokens"] == 64000, f"adaptive akış taban 64000: {f2.body['max_tokens']}")


def test_nocache_mark_skips_only_the_history_breakpoint():
    """The play call's fresh user message (history + frame, never in a later prefix) carries `_lucy_nocache`: no history
    breakpoint is written for it; the system prefix and the tool list keep theirs; every request without the mark is
    unchanged."""
    def req(mark):
        user = {"role": "user", "content": [{"type": "text", "text": "geçmiş + kare"}]}
        if mark is not None:
            user[AP.NOCACHE_MARK] = mark
        f = Fake(message([{"type": "text", "text": "tamam"}]))
        f.adapter().chat.completions.create(
            model="claude-sonnet-5-5", _lucy_purpose="play", tools=TOOLS, tool_choice="required",
            messages=[{"role": "system", "content": [{"type": "text", "text": "kimlik", AP.CACHE_MARK: "1h"}]}, user,
                      {"role": "system", "content": "", "_lucy_effort": "medium"}])
        return f.body

    marked, plain, off = req(True), req(None), req(False)
    check("without the mark: the history breakpoint is on the last user block (as ever)",
          "cache_control" in json.dumps(plain["messages"]))
    check("False is not the mark", "cache_control" in json.dumps(off["messages"]))
    check("with the mark: no breakpoint in the messages", "cache_control" not in json.dumps(marked["messages"]))
    check("the stable system prefix still ends its 1 h breakpoint", marked["system"][0].get("cache_control") == {"type": "ephemeral", "ttl": "1h"})
    check("the tool list keeps its breakpoint", marked["tools"][-1].get("cache_control") == {"type": "ephemeral", "ttl": "1h"})
    check("the mark itself never reaches the API body", AP.NOCACHE_MARK not in json.dumps(marked))
    from core import llm_gateway as gw
    out = gw._strip_effort_marks([{"role": "user", "content": "x", AP.NOCACHE_MARK: True}, {"role": "user", "content": "y"}])
    check("another provider never sees the mark", out == [{"role": "user", "content": "x"}, {"role": "user", "content": "y"}])
    check("the two spellings are one literal", gw._NOCACHE_MARK == AP.NOCACHE_MARK == "_lucy_nocache")


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  ok  {name}")
    print(f"ANTHROPIC BAGDASTIRICI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
