"""Exercise the chat gateway and its real SDK request hooks against fake transports."""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["JARVIS_REAL_DATA"] = "0"
for name in ("OPENAI_ADMIN_KEY", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID", "OPENAI_WEBHOOK_SECRET",
             "ANTHROPIC_WORKSPACE_ID", "ANTHROPIC_AUTH_TOKEN", "AWS_BEARER_TOKEN_BEDROCK"):
    os.environ[name] = ""

import anthropic  # noqa: E402
import httpx2  # noqa: E402
import openai  # noqa: E402

from core import llm_gateway as gw  # noqa: E402
from core.llm.providers import anthropic_provider as adapter  # noqa: E402
from core.turn import telemetry  # noqa: E402

DEPLOY = "deepseek-v4.1-flash-1214"
CLAUDE = "claude-sonnet-5-5"
MARKER = "private synthetic text"


def messages(effort="low", *, static="stable", history="earlier", current=MARKER, dynamic="fresh"):
    return [dict(role="system", content=static), dict(role="user", content=history),
            dict(role="assistant", content="previous reply"), dict(role="user", content=current),
            dict(role="system", content=dynamic, _lucy_effort=effort)]


def mock_slots():
    bodies = {provider: [] for provider in ("deploy", "groq", "anthropic", "bedrock")}

    def handle(provider, request):
        bodies[provider].append(request.content)
        req = json.loads(request.content)
        if provider in ("anthropic", "bedrock"):
            return httpx2.Response(200, json=dict(id="msg_test", type="message", role="assistant", model=CLAUDE,
                                                content=[dict(type="text", text="hello")], stop_reason="end_turn",
                                                usage=dict(input_tokens=1, output_tokens=1)))
        if provider == "deploy" and req["messages"][-2]["content"] == "fall through":
            return httpx2.Response(503, json={"error": {"message": "synthetic failure"}})
        base = dict(id="reply", created=0, model=req["model"])
        if req.get("stream"):
            data = dict(base, object="chat.completion.chunk", choices=[dict(index=0, delta={"content": "hello"})])
            return httpx2.Response(200, headers={"content-type": "text/event-stream"},
                                   content=f"data: {json.dumps(data)}\n\ndata: [DONE]\n\n")
        return httpx2.Response(200, json=dict(base, object="chat.completion",
                                            choices=[dict(index=0, finish_reason="stop",
                                                          message=dict(role="assistant", content="hello"))]))

    def transport(provider):
        return httpx2.Client(transport=httpx2.MockTransport(lambda req: handle(provider, req)))

    clients = {provider: openai.OpenAI(api_key="test-key", base_url="https://invalid.test/v1",
                                     max_retries=0, http_client=transport(provider))
               for provider in ("deploy", "groq")}
    anthropic_sdk = anthropic.Anthropic(api_key="test-key", base_url="https://invalid.test", max_retries=0,
                                       http_client=transport("anthropic"))
    bedrock_sdk = anthropic.AnthropicBedrock(api_key="test-key", aws_region="us-east-1", max_retries=0,
                                            base_url="https://invalid.test", http_client=transport("bedrock"))
    with patch.object(gw, "_billing_recent", return_value=False), patch.object(gw, "OpenAI", side_effect=clients.values()):
        slots = {provider: gw._Slot(provider, "test", "test-key", None) for provider in clients}
        claude = adapter.AnthropicChatAdapter("test-key", client=anthropic_sdk)
        with patch.object(adapter, "AnthropicChatAdapter", return_value=claude):
            slots["anthropic"] = gw._Slot("anthropic", "test", "test-key", None)
        with patch.object(gw, "_bedrock_client", return_value=bedrock_sdk):
            slots["bedrock"] = gw._Slot("bedrock", "test", "test-key", None)
    return slots, bodies


def check(path):
    slots, bodies = mock_slots()
    chain = [("deploy", DEPLOY), ("groq", "test-fallback")]
    with (patch.object(telemetry, "_path", return_value=path), patch.object(gw, "build_chain", return_value=chain),
          patch.object(gw, "_healthy_first", side_effect=lambda candidates: candidates),
          patch.object(gw, "_all_cooling", return_value=False),
          patch.object(gw, "allowed_providers", return_value=None), patch.object(gw, "_pick", side_effect=slots.get),
          patch.object(gw, "_offline_gate"), patch.object(gw, "budget_gate"), patch.object(gw, "fuse_check"),
          patch.object(gw, "_record"), patch.object(gw, "_record_partial"), patch.object(gw, "_note_served")):
        with telemetry.bind_root(), telemetry.attempt_scope() as attempt:
            with gw.observe_chat_provider() as seen:
                assert not seen.provider
                stream = gw.create(model=DEPLOY, messages=messages(), stream=True)
                with ThreadPoolExecutor(max_workers=1) as worker:
                    chunks = worker.submit(list, stream).result()
                assert chunks[0].choices[0].delta.content == "hello" and seen.provider == "deploy"
            for level in ("medium", "high"):
                list(gw.create(model=DEPLOY, messages=messages(level), stream=True))
            gw.create(model=DEPLOY, messages=messages("high"))
            gw.create(model=DEPLOY, messages=messages("high", static="changed", history="changed",
                                                    current="fall through", dynamic="changed"))
            with gw.observe_chat_provider() as fallback:
                stream = gw.create(model=DEPLOY, messages=messages(current="fall through"), stream=True)
                assert next(stream).choices[0].delta.content == "hello"
                assert fallback.provider == "groq"
                stream.close()
            with gw.observe_chat_provider() as fallback:
                gw.create(model=DEPLOY, messages=messages(current="fall through"))
                assert fallback.provider == "groq"

        with telemetry.bind_root(), telemetry.attempt_scope() as claude_attempt:
            chain[:] = [("anthropic", CLAUDE)]
            for level in ("low", "medium"):
                gw.create(model=CLAUDE, messages=messages(level))

        with telemetry.bind_root(), telemetry.attempt_scope() as tool_attempt:
            chain[:] = [("deploy", DEPLOY)]
            work = messages() + [dict(role="tool", tool_call_id="tool-1", content=MARKER)]
            gw.create(model=DEPLOY, messages=work)
            tool = {"type": "function", "function": {"name": "read", "parameters": {"type": "object"}}}
            gw.create(model=DEPLOY, messages=work[:-1] + [dict(work[-1], content="changed")], tools=[tool])

        with telemetry.bind_root(), telemetry.attempt_scope() as bedrock_attempt:
            chain[:] = [("bedrock", "claude-sonnet-4-6")]
            gw.create(model="claude-sonnet-4-6", messages=messages())
            assert "model" not in json.loads(bodies["bedrock"][0])

        with (telemetry.bind_root(), telemetry.attempt_scope() as broken_attempt,
              patch.object(gw.request_trace.RequestEvent, "observe", side_effect=ValueError("synthetic diagnostic error"))):
            chain[:] = [("deploy", DEPLOY)]
            assert gw.create(model=DEPLOY, messages=messages()).choices[0].message.content == "hello"

        gw.create(model=DEPLOY, messages=messages())  # no attempt

    rows = [row for row in telemetry.read_events(path) if row["stage"] == "chat_request"]
    primary = [row for row in rows if row["attempt_id"] == attempt]
    assert len(primary) == 10 and [row["index"] for row in primary] == list(range(1, 11))
    assert all(row["body_observed"] for row in rows if row["attempt_id"] != broken_attempt)
    assert primary[0]["first_chunk_ms"] <= primary[0]["duration_ms"] and "prepare_ms" in primary[0]
    assert "first_chunk_ms" not in primary[3] and primary[3]["mode"] == "plain"
    assert primary[0]["effort"] == primary[1]["effort"] == "none"
    assert bodies["deploy"][0] == bodies["deploy"][1] and primary[1]["same_body"] is True
    assert primary[2]["effort"] == "high" and primary[2]["changed_parts"] == "params"
    assert primary[4]["outcome"] == "error" and primary[5]["provider_index"] == 2
    assert {"static", "history", "current", "dynamic"} <= set(primary[4]["changed_parts"].split("."))
    assert primary[7]["provider"] == "groq" and primary[7]["outcome"] == "closed"
    assert primary[9]["provider"] == "groq" and primary[9]["outcome"] == "ok"
    claude = [row for row in rows if row["attempt_id"] == claude_attempt]
    assert len(claude) == 2 and "same_body" not in claude[0]
    assert claude[0]["effort"] == "low" and claude[0]["thinking"] == "adaptive"
    assert claude[1]["effort"] == "medium" and "params" in claude[1]["changed_parts"].split(".")
    tool_rows = [row for row in rows if row["attempt_id"] == tool_attempt]
    assert tool_rows[1]["changed_parts"] == "tool_results.tool_schema"
    bedrock = [row for row in rows if row["attempt_id"] == bedrock_attempt]
    assert len(bedrock) == 1 and bedrock[0]["provider"] == "bedrock" and bedrock[0]["body_observed"]
    broken = [row for row in rows if row["attempt_id"] == broken_attempt]
    assert len(broken) == 1 and broken[0]["outcome"] == "ok" and not broken[0]["body_observed"]
    assert len(rows) == 16 and MARKER not in path.read_text(encoding="utf-8")
    assert all(not ({"digest", "key", "hash", "model", "content", "messages", "body"} & row.keys()) for row in rows)
    assert gw.same_chat_effort("deploy", "low", "medium")
    assert not gw.same_chat_effort("deploy", "low", "high")
    assert not gw.same_chat_effort("groq", "low", "medium")
    assert not gw.same_chat_effort("deploy", "unknown", "unknown")


if __name__ == "__main__":
    logging.disable(logging.WARNING)
    with tempfile.TemporaryDirectory(prefix="jarvis_request_trace_") as folder:
        check(Path(folder) / "trace.jsonl")
    print("Chat request trace checks passed.")
