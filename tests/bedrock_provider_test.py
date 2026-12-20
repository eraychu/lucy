"""Claude on Amazon Bedrock as the `bedrock` provider (2026-12-15), fakes only (no network, no AWS call).

Covers: the gateway slot (both AWS keys, the bearer token next to them, the SDK's own client), `infer_provider` and prices,
the explicit Bedrock model that no purpose profile / group / speech swap overwrites, the per-model request shape
(Sonnet 4.6, Opus 4.6, Haiku 4.5; first-party 5.5 stays as it was), images reaching a Bedrock Claude, cooldown (not a dead
key) on AccessDenied, and the replay bench / red-line judge entry points.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="bedrock_logs_"))

from core import llm_gateway as G  # noqa: E402
from core import model_policy as MP  # noqa: E402
from core.llm.providers import anthropic_provider as AP  # noqa: E402
from tools import replay_bench as RB  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []
SONNET46, OPUS46 = "eu.anthropic.claude-sonnet-4-6", "eu.anthropic.claude-opus-4-6-v1"
HAIKU45 = "eu.anthropic.claude-haiku-4-5-20251001-v1:0"
AWS = {"AWS_ACCESS_KEY_ID": "AKIATESTONLY", "AWS_SECRET_ACCESS_KEY": "test-secret", "AWS_REGION": "eu-west-1"}
BEARER = "AWS_BEARER_TOKEN_BEDROCK"


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def settings(brain="", cheap=""):
    """Patch the model settings (llm.brain_model / llm.cheap_model); an empty value keeps the real default."""
    from core import config as C

    real = C.get
    over = {"llm.brain_model": brain, "llm.cheap_model": cheap}
    return patch.object(C, "get", lambda k, *a: over[k] if over.get(k) else real(k, *a))


def env(**kw):
    """Environment with the AWS names cleared, then `kw` set (None removes)."""
    base = {k: None for k in (*AWS, BEARER, "AWS_SESSION_TOKEN")}
    base.update(kw)
    clean = {k: v for k, v in os.environ.items() if k not in base}
    clean.update({k: v for k, v in base.items() if v is not None})
    return patch.dict(os.environ, clean, clear=True)


# ------------------------------------------------------------------------------------------------ slot / client
with env():
    G.reset_for_tests()
    check("no AWS keys: no bedrock slot", G.slots_for("bedrock") == [] and not G.has_keys("bedrock"))
with env(AWS_ACCESS_KEY_ID="AKIA"):
    G.reset_for_tests()
    check("only the access key: no bedrock slot", G.slots_for("bedrock") == [])
with env(AWS_SECRET_ACCESS_KEY="s"):
    G.reset_for_tests()
    check("only the secret: no bedrock slot", G.slots_for("bedrock") == [])
with env(**AWS, **{BEARER: "bearer-token-blocked-by-scp"}):
    G.reset_for_tests()
    slots = G.slots_for("bedrock")
    check("both keys (and a bearer token next to them): ONE slot", len(slots) == 1 and slots[0].provider == "bedrock",
          str(slots))
    c = slots[0].client.client if slots else None
    check("the client is the SDK's Bedrock client with SigV4 keys, no bearer",
          type(c).__name__ == "AnthropicBedrock" and c.api_key is None and c.aws_access_key == AWS["AWS_ACCESS_KEY_ID"]
          and c.aws_secret_key == AWS["AWS_SECRET_ACCESS_KEY"])
    check("region from AWS_REGION, no SDK retries", c is not None and c.aws_region == "eu-west-1" and c.max_retries == 0)
    check("the bearer variable is back in the environment", os.environ.get(BEARER) == "bearer-token-blocked-by-scp")
    with patch.object(G, "has_keys", side_effect=lambda p: p == "bedrock"), \
            settings(brain="deploy:deepseek-ai/deepseek-v4.1-flash-1214", cheap="deploy:deepseek-ai/deepseek-v4.1-flash-1214"):
        check("any_keys: AWS keys alone do not open Lucy under a non-Bedrock brain", not G.any_keys())
    with patch.object(G, "has_keys", side_effect=lambda p: p == "bedrock"):
        check("any_keys: ... but they do under the default (Bedrock) brain", G.any_keys())
with env(AWS_ACCESS_KEY_ID="AKIA", AWS_SECRET_ACCESS_KEY="s"):
    G.reset_for_tests()
    c = G.slots_for("bedrock")[0].client.client
    check("region defaults to eu-central-1", c.aws_region == "eu-central-1")
    check("a bedrock slot is not billing-disabled", not G.slots_for("bedrock")[0].disabled)

# ------------------------------------------------------------------------------------------------ model policy
for mid in (SONNET46, "global.anthropic.claude-sonnet-4-6", OPUS46, HAIKU45, "anthropic.claude-x", "us.anthropic.claude-y",
            "apac.anthropic.claude-z"):
    check(f"infer_provider({mid}) = bedrock", MP.infer_provider(mid) == "bedrock")
check("infer_provider keeps first-party and others",
      MP.infer_provider("claude-sonnet-5-5") == "anthropic" and MP.infer_provider("deepseek-chat") == "deepseek"
      and MP.infer_provider("deepseek/x") == "openrouter")
check("prices: Sonnet 4.6 3/15", MP.price_for("bedrock", SONNET46) == (3.0, 15.0, 0.30))
check("prices: global Sonnet 4.6 3/15", MP.price_for("bedrock", "global.anthropic.claude-sonnet-4-6") == (3.0, 15.0, 0.30))
check("prices: Opus 4.6 5/25", MP.price_for("bedrock", OPUS46) == (5.0, 25.0, 0.50))
check("prices: Haiku 4.5 1/5", MP.price_for("bedrock", HAIKU45) == (1.0, 5.0, 0.10))
check("is_claude_provider", MP.is_claude_provider("anthropic") and MP.is_claude_provider("bedrock")
      and not MP.is_claude_provider("deploy"))
check("claude_family strips region and suffix",
      MP.claude_family(OPUS46) == "claude-opus-4-6" and MP.claude_family("claude-sonnet-4-6") == "claude-sonnet-4-6"
      and MP.claude_family(HAIKU45) == "claude-haiku-4-5-20251001")

# a bedrock entry in a chain is explicit: the group / speech swaps and the purpose profile leave its model alone
chain = [("bedrock", SONNET46), ("anthropic", "claude-opus-5-5"), ("deepseek", "deepseek-chat")]
swapped = MP._swap_claude(chain, "claude-haiku-5-5")
check("group / speech swap never rewrites a bedrock entry", ("bedrock", SONNET46) in swapped
      and not any(p == "bedrock" and m != SONNET46 for p, m in swapped), str(swapped))
with env(**AWS):
    G.reset_for_tests()
    ch = G.build_chain("chat", OPUS46)
    check("explicit bedrock model leads the chain", ch[0] == ("bedrock", OPUS46), str(ch[:2]))
    kw2 = G._prepare("bedrock", "understand", {"model": SONNET46, "messages": [{"role": "user", "content": "x"}]})
    check("_prepare gives bedrock the purpose (profile) and keeps its model",
          kw2["_lucy_purpose"] == "understand" and kw2["model"] == SONNET46)
    img = [{"role": "user", "content": [{"type": "text", "text": "bak"},
                                        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}]
    check("pictures stay for bedrock, are stripped for a non-Claude provider",
          G._prepare("bedrock", "chat", {"messages": img})["messages"] == img
          and "Ekran görüntüsü" in G._prepare("deploy", "chat", {"messages": img})["messages"][0]["content"])
    with patch.object(G.metrics, "record_cost") as rc, patch.object(G.metrics, "note_model_tokens"):
        G._record_cost("bedrock", "eu.anthropic.claude-unlisted-9", {"prompt_tokens": 1000, "completion_tokens": 100}, "chat")
        check("an unpriced bedrock Claude id is booked at the dearest Claude rate, never $0",
              rc.called and rc.call_args[0][1] > 0, str(rc.call_args))

# ------------------------------------------------------------------------------------------------ request shape
def build(model, purpose="chat", messages=None, **kw):
    msgs = messages or [{"role": "system", "content": "Sen Lucy'sin."}, {"role": "user", "content": "selam"}]
    return AP._build_request({"model": model, "messages": msgs, "_lucy_purpose": purpose, **kw}, False)[0]


r = build(SONNET46)
check("Sonnet 4.6 chat: adaptive, no block_binding, effort kept", r["thinking"] == {"type": "adaptive"}
      and r["output_config"] == {"effort": "medium"}, str(r["thinking"]) + str(r["output_config"]))
check("Sonnet 4.6: no first-party betas / server fallbacks", "betas" not in r and "fallbacks" not in r)
check("Sonnet 4.6: the Bedrock anthropic_version for the older model",
      r.get("extra_body") == {"anthropic_version": "bedrock-2023-05-31"})
check("Sonnet 4.6: adaptive thinking keeps the max_tokens floor", r["max_tokens"] >= AP.DEFAULT_MAX_TOKENS)
r = build(SONNET46, "understand")
check("Sonnet 4.6 low-latency purpose: thinking disabled (no between_tools), effort low",
      r["thinking"] == {"type": "disabled"} and r["output_config"] == {"effort": "low"}, str(r["thinking"]))
with patch.object(AP, "_raw_profile", return_value={"thinking": {"type": "adaptive"}, "effort": "xhigh"}):
    check("effort xhigh -> high on Sonnet 4.6", build(SONNET46)["output_config"]["effort"] == "high")
    check("effort xhigh -> high on Opus 4.6 too", build(OPUS46)["output_config"]["effort"] == "high")
with patch.object(AP, "_raw_profile", return_value={"thinking": {"type": "adaptive"}, "effort": "max"}):
    check("effort max: kept on Opus 4.6, clamped to high on Sonnet 4.6",
          build(OPUS46)["output_config"]["effort"] == "max" and build(SONNET46)["output_config"]["effort"] == "high")
with patch.object(AP, "_raw_profile", return_value={"thinking": {"type": "adaptive"}, "effort": "xhigh"}):
    r = build(HAIKU45)
    check("Haiku 4.5: budget thinking, no effort parameter",
          r["thinking"]["type"] == "enabled" and r["thinking"]["budget_tokens"] < r["max_tokens"]
          and "output_config" not in r, str(r.get("thinking")) + str(r.get("output_config")))
with patch.object(AP, "_raw_profile", return_value={"thinking": {"type": "between_tools"}, "effort": "medium"}):
    r = build(HAIKU45)
    check("Haiku 4.5 low-latency purpose: disabled, still no effort",
          r["thinking"] == {"type": "disabled"} and "output_config" not in r)
r = build(SONNET46, response_format={"type": "json_schema", "json_schema": {"schema": {"type": "object"}}})
check("json_schema format still rides in output_config next to the effort",
      r["output_config"]["format"]["type"] == "json_schema" and r["output_config"]["effort"] == "medium")
mid = [{"role": "system", "content": "Sen Lucy'sin."}, {"role": "user", "content": "a"},
       {"role": "assistant", "content": "b"}, {"role": "user", "content": "c"}, {"role": "system", "content": "[ŞU AN]"}]
check("no in-conversation system message for 4.6 (hoisted to the system prompt)",
      all(m["role"] != "system" for m in build(SONNET46, messages=mid)["messages"]))
r = build("claude-sonnet-5-5")
check("first-party Sonnet 5.5 request is unchanged (betas, fallbacks, block_binding)",
      r["betas"] and r["fallbacks"] == "default" and r["thinking"]["block_binding"] and "extra_body" not in r)
r = build("eu.anthropic.claude-sonnet-5-5")
check("an unlisted Bedrock id gets the reduced shape without the first-party extras",
      "betas" not in r and "fallbacks" not in r and r["thinking"] == {"type": "adaptive"})

# ------------------------------------------------------------------------------------------------ images (eyes)
from core.turn import eyes  # noqa: E402

check("eyes tier: a Bedrock id is the same model", eyes.tier_for("eu.anthropic.claude-sonnet-5-5") == eyes.HIGH_TIER
      and eyes.tier_for(SONNET46) == eyes.STANDARD_TIER)
with env(**AWS):
    G.reset_for_tests()
    with settings(brain=f"bedrock:{SONNET46}"):
        check("brain_vision_model: a Bedrock Claude head takes images", eyes.brain_vision_model() == SONNET46)
    with settings(brain="deploy:deepseek-ai/deepseek-v4.1-flash-1214"):
        with patch.object(G, "has_keys", lambda p: p == "bedrock"):
            check("brain_vision_model: Deploy without Deploy key does not see", eyes.brain_vision_model() == "")
        with patch.object(G, "has_keys", lambda p: p == "deploy"):
            check("brain_vision_model: Deploy 1214 with key sees natively",
                  eyes.brain_vision_model() == "deepseek-ai/deepseek-v4.1-flash-1214")
    with settings(brain="deepseek:deepseek-chat"):
        check("brain_vision_model: a non-seeing head does not", eyes.brain_vision_model() == "")
with env():
    G.reset_for_tests()
    with settings(brain=f"bedrock:{SONNET46}"):
        check("brain_vision_model: no AWS keys -> no images", eyes.brain_vision_model() == "")
req = build(SONNET46, messages=[{"role": "user", "content": [
    {"type": "text", "text": "bak"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}])
blocks = [b for m in req["messages"] if isinstance(m["content"], list) for b in m["content"]]
check("the picture becomes an image block in the Bedrock request",
      any(b.get("type") == "image" and b["source"]["type"] == "base64" for b in blocks))

# ------------------------------------------------------------------------------------------------ errors: cooldown, not dead
class Err(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status_code = status


with env(**AWS), tempfile.TemporaryDirectory() as td:
    G.reset_for_tests()
    slot = G.slots_for("bedrock")[0]
    with patch.object(G, "_billing_file", return_value=Path(td) / "off.json"):
        G._penalize(slot, Err(403, "AccessDeniedException: Model use case details have not been submitted for this account"))
        check("AccessDenied cools the key down shortly, never disables it",
              not slot.disabled and 0 < slot.cooldown - __import__("time").time() <= max(G.COOLDOWN_ERROR * 4, 1) + 5
              and slot.cooldown - __import__("time").time() < G.MAX_COOLDOWN)
        check("nothing written to the billing memory", not (Path(td) / "off.json").exists())
        slot.cooldown = 0.0
        G._penalize(slot, Err(404, "ResourceNotFoundException: use case form pending"))
        check("a 404 is a plain cooldown too", not slot.disabled and slot.cooldown > 0)
        # first-party keeps its long auth cooldown
        a = G._Slot.__new__(G._Slot)
        a.provider, a.key_id, a.cooldown, a.errors, a.disabled = "deepseek", "1", 0.0, 0, False
        G._penalize(a, Err(401, "bad key"))
        check("other providers keep the long cooldown for a bad key", a.cooldown - __import__("time").time() > G.COOLDOWN_ERROR * 4)

# ------------------------------------------------------------------------------------------------ replay bench
class FakeGw:
    def __init__(self, served=None, keys=True):
        self.calls, self.chains, self.keys, self.served = [], [], keys, served
        self.build_chain = lambda purpose, model=None: [("anthropic", "claude-x")]

    def has_keys(self, provider):
        return self.keys and provider == "bedrock"

    def create(self, purpose="chat", **kw):
        self.chains.append(self.build_chain(purpose, kw.get("model")))
        self.calls.append((purpose, kw))
        usage = types.SimpleNamespace(prompt_tokens=1000, completion_tokens=100,
                                      prompt_tokens_details=types.SimpleNamespace(cached_tokens=0),
                                      cache_write_5m_tokens=400, cache_write_1h_tokens=0)
        msg = types.SimpleNamespace(content="cevap")
        return types.SimpleNamespace(model=self.served or "claude-sonnet-4-6", usage=usage,
                                     choices=[types.SimpleNamespace(message=msg)])


def bench_args(out, gw, **kw):
    base = dict(out=str(out), turns="1", variants="", env_variant=["lean:X=1"], j=1, runner="bedrock", max_usd=0.25,
                gateway=gw, model=None)
    base.update(kw)
    return argparse.Namespace(**base)


def seed(out):
    (out / "captures").mkdir(parents=True, exist_ok=True)
    req = {"system": [{"type": "text", "text": "P"}], "messages": [{"role": "user", "content": "naber"}]}
    for tag in ("base", "lean"):
        (out / "captures" / f"1_{tag}.json").write_text(json.dumps({
            "turn": 1, "text": "naber", "prev": None, "original": "iyi", "created_utc": "2026-12-08 08:00:00",
            "chat_req": req}), encoding="utf-8")


with tempfile.TemporaryDirectory() as td:
    out = Path(td)
    seed(out)
    gw = FakeGw()
    RB._DEPLOY_FACTS.clear()
    RB.cmd_run(bench_args(out, gw))
    res = json.loads((out / "results.json").read_text(encoding="utf-8"))
    check("--runner bedrock: forced to the default Bedrock model, no fall-through",
          gw.calls and gw.calls[0][1]["model"] == RB.BEDROCK_MODEL == SONNET46
          and all(c == [("bedrock", SONNET46)] for c in gw.chains), str(gw.chains[:1]))
    check("--runner bedrock: the short served id is accepted, priced with cache writes",
          res["rows"][0]["variants"]["lean"]["ok"] and res["runner"] == "bedrock" and res["provider"] == "bedrock"
          and abs(res["rows"][0]["variants"]["lean"]["usage"]["usd"] - (1000 * 3 + 100 * 15 + 400 * 0.25 * 3) / 1e6) < 1e-6,
          str(res["rows"][0]["variants"]["lean"]))
    check("the gateway chain is restored afterwards", gw.build_chain("chat") == [("anthropic", "claude-x")])
with tempfile.TemporaryDirectory() as td:
    out = Path(td)
    seed(out)
    gw = FakeGw()
    RB._DEPLOY_FACTS.clear()
    RB.cmd_run(bench_args(out, gw, model=OPUS46))
    check("--model overrides the Bedrock model", gw.calls[0][1]["model"] == OPUS46)
with tempfile.TemporaryDirectory() as td:
    out = Path(td)
    seed(out)
    RB._DEPLOY_FACTS.clear()
    RB.cmd_run(bench_args(out, FakeGw(served="deepseek-chat")))
    v = json.loads((out / "results.json").read_text(encoding="utf-8"))["rows"][0]["variants"]["lean"]
    check("--runner bedrock: another model answering fails the answer", not v["ok"] and "not Bedrock" in v["answer"])
with tempfile.TemporaryDirectory() as td:
    out = Path(td)
    seed(out)
    gw = FakeGw(keys=False)
    RB._DEPLOY_FACTS.clear()
    RB.cmd_run(bench_args(out, gw))
    check("--runner bedrock without AWS keys sends nothing", not gw.calls)
with tempfile.TemporaryDirectory() as td:
    out = Path(td)
    seed(out)
    gw = FakeGw()
    RB._DEPLOY_FACTS.clear()
    RB.cmd_run(bench_args(out, gw, max_usd=0.0005))
    res = json.loads((out / "results.json").read_text(encoding="utf-8"))
    check("--max-usd stops a Bedrock run before the first call", not gw.calls and res["stopped_by_cap"])
with patch.object(sys, "argv", ["replay_bench", "run", "--turns", "1", "--runner", "bedrock", "--model", "m"]), \
        patch.object(RB, "cmd_run") as fake_run:
    RB.main(["run", "--turns", "1", "--runner", "bedrock", "--model", "m"])
    ns = fake_run.call_args[0][0]
    check("flag parsing: --runner bedrock --model", ns.runner == "bedrock" and ns.model == "m" and ns.max_usd == 0.25)
with patch.object(RB, "cmd_run") as fake_run:
    RB.main(["run", "--turns", "1", "--runner", "bedrock"])
    check("flag parsing: --model defaults to None (the bench picks the Sonnet 4.6 id)", fake_run.call_args[0][0].model is None)

# ------------------------------------------------------------------------------------------------ red-line judge
from tools import redline_eval as RE  # noqa: E402


class JudgeGw:
    def __init__(self, served):
        self.served, self.kw = served, None

    def create(self, purpose, **kw):
        self.kw = kw
        msg = types.SimpleNamespace(content="{}")
        return types.SimpleNamespace(model=self.served, choices=[types.SimpleNamespace(message=msg)])


for served, ok in (("claude-sonnet-4-6", True), ("deepseek-chat", False)):
    gw = JudgeGw(served)
    with patch.object(G, "create", gw.create):
        call = RE.forced_judge_call(f"bedrock:{SONNET46}")
        try:
            call([{"role": "user", "content": "x"}], 5.0)
            got = True
        except RuntimeError:
            got = False
    check(f"forced judge accepts Bedrock's short id only from the same model ({served})", got is ok)
    check("forced judge asks for the explicit Bedrock model", gw.kw["model"] == SONNET46)
with env(**AWS):
    G.reset_for_tests()
    check("the live-key check of --judge-model bedrock:... finds the slot", bool(G.slots_for("bedrock")))
with env():
    G.reset_for_tests()
    check("... and finds none without AWS keys", not G.slots_for("bedrock"))

G.reset_for_tests()
for line in RESULTS:
    print(line)
print(f"\nbedrock_provider_test: {len(RESULTS) - len(FAILS)}/{len(RESULTS)} PASS")
sys.exit(1 if FAILS else 0)
