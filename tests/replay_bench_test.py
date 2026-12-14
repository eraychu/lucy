"""tools/replay_bench.py pure helpers: sessions, request split, variants, blind sheet and decoding (no network)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import replay_bench as RB  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


rows = [(1, "user", "2026-12-08 08:00:00"), (2, "assistant", "2026-12-08 08:00:05"),
        (3, "user", "2026-12-08 09:30:00"), (4, "assistant", "2026-12-08 09:30:04")]
ss = RB.split_sessions(rows)
check("sessions split on a long gap", [s[0][0] for s in ss] == [1, 3], str([s[0][0] for s in ss]))

req = {"system": [{"type": "text", "text": "PERSONA"}, {"type": "text", "text": "LANE"}],
       "messages": [{"role": "user", "content": "(devam)"},
                    {"role": "assistant", "content": [{"type": "text", "text": "selam"}]},
                    {"role": "user", "content": "naber"},
                    {"role": "system", "content": "[HAFIZA — x]\n- a\n\n[ŞU AN]: saat\n\n[ÖNCEKİ KONUŞMALARIN ÖZETİ]\n- b"}]}
p = RB.split_request(req)
check("system parts joined", p["system"] == "PERSONA\n\nLANE")
check("conversation flattened, filler dropped", p["conv"] == "Lucy: selam\nEray: naber", repr(p["conv"]))
check("per-turn block found", p["dynamic"].startswith("[HAFIZA"))
nm = RB.variant_prompt("no_memory", p)
check("no_memory drops memory and summary blocks", "[HAFIZA" not in nm and "ÖZETİ" not in nm and "[ŞU AN]" in nm)
check("persona has no per-turn block", "[ŞU AN]" not in RB.variant_prompt("persona", p))
check("bare is the short persona", RB.variant_prompt("bare", p) == RB.BARE)
try:
    RB.variant_prompt("nope", p)
    check("unknown variant refused", False)
except ValueError:
    check("unknown variant refused", True)

check("tags stripped", RB.strip_tags("[anim: nod, ifade: mutlu] Tamam [pause] gel") == "Tamam gel")
md, key = RB.make_sheet([{"turn": 5, "text": "selam", "prev": None, "answers": {"full": "a", "bare": "b", "x": ""}}], 7)
check("sheet hides empty answers", len(key["1"]) == 2 and "C)" not in md)
check("sheet key covers variants", set(key["1"].values()) == {"full", "bare"})
letter_full = next(L for L, v in key["1"].items() if v == "full")
check("decode single pick", RB.decode(f"1{letter_full}", key) == {"1": ["full"]})
check("decode two picks with 've'", RB.decode("1A ve B", key)["1"] == [key["1"]["A"], key["1"]["B"]])
check("decode unknown letter marked", RB.decode("1Z", key) == {"1": ["?Z"]})

# ---------------------------------------------------------------------------------------- deploy runner (fake gateway)
import argparse  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import types  # noqa: E402


class FakeGateway:
    def __init__(self, model=None, keys=True, tokens=(1000, 0, 100)):
        self.calls, self.chains, self.keys = [], [], keys
        self.model, self.tokens = model, tokens
        self.build_chain = lambda purpose, model=None: [("anthropic", "claude-x"), ("deploy", RB.DEPLOY_MODEL)]

    def has_keys(self, provider):
        return self.keys

    def create(self, purpose="chat", **kw):
        self.chains.append(self.build_chain(purpose, kw.get("model")))
        self.calls.append((purpose, kw))
        pt, hit, ct = self.tokens
        usage = types.SimpleNamespace(prompt_tokens=pt, completion_tokens=ct,
                                      prompt_tokens_details=types.SimpleNamespace(cached_tokens=hit))
        msg = types.SimpleNamespace(content="cevap")
        return types.SimpleNamespace(model=self.model or kw["model"], usage=usage,
                                     choices=[types.SimpleNamespace(message=msg)])


def fake_args(out, gw, turns="1", variants="", max_usd=0.25):
    return argparse.Namespace(out=str(out), turns=turns, variants=variants, env_variant=["lean:JARVIS_PROMPT_LEAN=1"],
                              j=1, runner="deploy", max_usd=max_usd, gateway=gw)


def seed_captures(out, turns):
    (out / "captures").mkdir(parents=True, exist_ok=True)
    for t in turns:
        for tag in ("base", "lean"):
            (out / "captures" / f"{t}_{tag}.json").write_text(json.dumps({
                "turn": t, "text": "naber", "prev": None, "original": "iyi", "created_utc": "2026-12-08 08:00:00",
                "chat_req": req}), encoding="utf-8")


msgs = RB.deploy_messages(req, "full")
check("deploy messages keep roles unflattened",
      [m["role"] for m in msgs] == ["system", "user", "assistant", "user", "system"], str([m["role"] for m in msgs]))
check("deploy messages carry persona and history", msgs[0]["content"] == "PERSONA\n\nLANE" and msgs[3]["content"] == "naber")
check("persona variant drops the per-turn block", all("[HAFIZA" not in m["content"] for m in RB.deploy_messages(req, "persona")))

with tempfile.TemporaryDirectory() as td:
    out = Path(td)
    seed_captures(out, [1, 2])
    gw = FakeGateway()
    RB._DEPLOY_FACTS.clear()
    RB.cmd_run(fake_args(out, gw, "1,2"))
    res = json.loads((out / "results.json").read_text(encoding="utf-8"))
    kw = gw.calls[0][1]
    check("deploy runner sends chat messages, not one flattened user message",
          len(kw["messages"]) == 5 and kw["messages"][0]["role"] == "system", str(len(kw["messages"])))
    check("deploy runner uses Deploy model and chat settings",
          kw["model"] == RB.DEPLOY_MODEL and kw["temperature"] == 0.75 and gw.calls[0][0] == "chat")
    check("gateway chain forced to Deploy only", all(c == [("deploy", RB.DEPLOY_MODEL)] for c in gw.chains), str(gw.chains[0]))
    check("gateway chain restored afterwards", len(gw.build_chain("chat")) == 2)
    row = res["rows"][0]["variants"]["lean"]
    check("usage priced and written per answer", row["usage"]["input"] == 1000 and row["usage"]["output"] == 100
          and row["usage"]["usd"] > 0 and row["ok"], str(row))
    check("run total written", res["runner"] == "deploy" and res["total_usd"] > 0 and res["answers_ok"] == 2
          and res["tokens"]["input"] == 2000, str({k: res[k] for k in ("total_usd", "answers_ok")}))
    # cached tokens priced at the hit rate
    cheap = RB.usage_cost(types.SimpleNamespace(prompt_tokens=1000, completion_tokens=0,
                          prompt_tokens_details=types.SimpleNamespace(cached_tokens=1000)))
    full = RB.usage_cost(types.SimpleNamespace(prompt_tokens=1000, completion_tokens=0, prompt_tokens_details=None))
    check("cached input is cheaper and counted", cheap["cached_input"] == 1000 and cheap["usd"] < full["usd"])

with tempfile.TemporaryDirectory() as td:   # a non-Deploy answer is refused
    out = Path(td)
    seed_captures(out, [1])
    RB._DEPLOY_FACTS.clear()
    RB.cmd_run(fake_args(out, FakeGateway(model="claude-sonnet-5-5")))
    res = json.loads((out / "results.json").read_text(encoding="utf-8"))
    v = res["rows"][0]["variants"]["lean"]
    check("non-Deploy fall-through fails the answer", not v["ok"] and "not Deploy" in v["answer"], v["answer"])
    check("failed answer counted", res["answers_failed"] == 1 and res["total_usd"] == 0)

with tempfile.TemporaryDirectory() as td:   # no Deploy key: no other provider is used
    out = Path(td)
    seed_captures(out, [1])
    gw = FakeGateway(keys=False)
    RB._DEPLOY_FACTS.clear()
    RB.cmd_run(fake_args(out, gw))
    res = json.loads((out / "results.json").read_text(encoding="utf-8"))
    check("no Deploy key: nothing sent", not gw.calls and not res["rows"][0]["variants"]["lean"]["ok"])

with tempfile.TemporaryDirectory() as td:   # cost cap
    out = Path(td)
    seed_captures(out, [1, 2, 3])
    gw = FakeGateway(tokens=(1_000_000, 0, 100_000))   # $0.135 per answer
    RB._DEPLOY_FACTS.clear()
    RB.cmd_run(fake_args(out, gw, "1,2,3", max_usd=0.25))
    res = json.loads((out / "results.json").read_text(encoding="utf-8"))
    check("cost cap stops the run", len(gw.calls) < 3 and res["stopped_by_cap"], f"calls={len(gw.calls)}")
    check("total stays near the cap", res["total_usd"] <= 0.25 + 0.14, str(res["total_usd"]))

# sheet mixing two run dirs
with tempfile.TemporaryDirectory() as td:
    a_dir, b_dir = Path(td) / "a", Path(td) / "b"
    for d, ans in ((a_dir, "deep"), (b_dir, "claude")):
        d.mkdir()
        (d / "results.json").write_text(json.dumps({"rows": [{"turn": 1, "text": "naber", "prev": None, "original": "orj",
                                        "variants": {"lean": {"answer": ans}}}]}), encoding="utf-8")
    RB.cmd_sheet(argparse.Namespace(dir=str(a_dir), turns=None, seed=3, no_original=False, also=[f"{b_dir}:lean"]))
    k = json.loads((a_dir / "sheet_key.json").read_text(encoding="utf-8"))["key"]["1"]
    check("sheet mixes original + own lean + other run's lean", sorted(k.values()) == ["lean", "lean@b", "original"], str(k))

for line in RESULTS:
    print(line)
print(f"\nreplay_bench_test: {len(RESULTS) - len(FAILS)}/{len(RESULTS)} PASS")
sys.exit(1 if FAILS else 0)
