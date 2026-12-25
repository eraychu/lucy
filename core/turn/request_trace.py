"""Local chat request measurements at the SDK's HTTP boundary."""
from __future__ import annotations

import contextvars
import hashlib
import json
import os
import threading
import time

_DISPATCH: contextvars.ContextVar[RequestEvent | None] = contextvars.ContextVar("lucy_chat_dispatch", default=None)
_ENDPOINTS = ("/chat/completions", "/messages", "/invoke", "/invoke-with-response-stream")
_SYSTEM_ROLES = {"system", "developer"}
_EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh", "max", "auto"}
_THINKING_TYPES = {"adaptive", "between_tools", "disabled", "enabled"}


def install_hook(client, *, wrapped: bool) -> None:
    """Use the existing synchronous HTTPX transport in either SDK."""
    try:
        sdk = client.client if wrapped else client
        hooks = sdk._client.event_hooks["request"]
        if _observe_http_request not in hooks:
            hooks.append(_observe_http_request)
    except Exception:  # noqa: BLE001 - an unavailable SDK hook is reported by body_observed=False
        return


def _observe_http_request(request) -> None:
    event = _DISPATCH.get()
    if event is None or event.comparison:
        return
    try:
        if request.method == "POST" and request.url.path.endswith(_ENDPOINTS):
            event.observe(request.content)
    except Exception:  # noqa: BLE001 - the measurement cannot affect the request or record error text
        return


def dispatch(event, send, **kwargs):
    """Bind only while opening the request. A caller may consume the stream elsewhere."""
    if event is None:
        return send(**kwargs)
    token = _DISPATCH.set(event)
    try:
        return send(**kwargs)
    finally:
        _DISPATCH.reset(token)


class RequestAttempt:
    """Compare adjacent HTTP bodies within one attempt using transient, keyed digests."""

    def __init__(self) -> None:
        self.started = time.monotonic()
        self._lock = threading.Lock()
        self._key: bytes | None = None
        self._last: tuple[int, bytes, dict[str, bytes]] | None = None
        self._index = 0
        self._closed = False

    def compare(self, raw, parts) -> dict:
        with self._lock:
            if self._closed:
                return {}
            if self._key is None:
                self._key = os.urandom(16)
            key = self._key

        def digest(data):
            return hashlib.blake2b(data, key=key, digest_size=16).digest()

        whole = digest(raw)
        sections = {name: digest(json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii"))
                    for name, value in parts.items()}
        with self._lock:
            if self._closed:
                return {}
            self._index += 1
            row: dict = {"index": self._index, "body_observed": True}
            if self._last is not None:
                previous, previous_whole, previous_sections = self._last
                row.update(previous_index=previous, same_body=whole == previous_whole)
                if whole != previous_whole:
                    changed = [name for name in sections if sections[name] != previous_sections[name]]
                    row["changed_parts"] = ".".join(changed) or "order"
            self._last = (self._index, whole, sections)
            return row

    def missing(self) -> dict:
        with self._lock:
            self._index += 1
            return {"index": self._index, "body_observed": False}

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._key = self._last = None


def _sections(body: dict, static_count: int | None) -> tuple[dict, dict]:
    # Claude's adapter can move the dynamic system message into the top-level system blocks.
    claude_system = body.get("system") or []
    static = list(claude_system[:static_count]) if static_count is not None else []
    dynamic = list(claude_system[static_count:]) if static_count is not None else []
    params = {k: v for k, v in body.items() if k not in {"messages", "system", "tools"}}
    message_params = []
    dialogue: list[dict] = []
    tool_results = []
    current = None
    for message in body.get("messages") or []:
        role = message.get("role")
        item = dict(message)
        output_config = item.pop("output_config", None)
        if output_config is not None:
            message_params.append(output_config)
        if role in _SYSTEM_ROLES:
            if item.get("content"):
                (dynamic if dialogue or static_count is not None else static).append(item)
            continue
        if role in ("tool", "function"):
            tool_results.append(item)
            continue
        tool_only = False
        for attr in ("tool_calls", "function_call"):
            if attr in item:
                tool_results.append({attr: item.pop(attr)})
                tool_only = not item.get("content")
        content = item.get("content")
        if isinstance(content, list):
            tool_parts = [part for part in content if isinstance(part, dict) and part.get("type") in
                          {"tool_use", "tool_result", "server_tool_use", "web_search_tool_result"}]
            if tool_parts:
                tool_results.extend(tool_parts)
                item["content"] = [part for part in content if part not in tool_parts]
                tool_only = not item["content"]
        if tool_only:
            continue
        if role == "user":
            current = len(dialogue)
        dialogue.append(item)

    if message_params:
        params["message_output_config"] = message_params
    history = dialogue if current is None else dialogue[:current]
    if current is not None:
        dynamic.extend(dialogue[current + 1:])
    sections = dict(static=static, history=history, current=dialogue[current] if current is not None else None,
                    dynamic=dynamic, tool_results=tool_results, tool_schema=body.get("tools"), params=params)
    config = next((value for value in reversed(message_params) if isinstance(value, dict) and "effort" in value),
                  body.get("output_config"))
    reasoning = body.get("reasoning")
    thinking_options = body.get("thinking")
    thinking = thinking_options.get("type") if isinstance(thinking_options, dict) else None
    effort = config.get("effort") if isinstance(config, dict) else body.get("reasoning_effort")
    if not effort and isinstance(reasoning, dict):
        effort = reasoning.get("effort")
    if thinking == "disabled" or (isinstance(reasoning, dict) and reasoning.get("enabled") is False):
        effort = "none"
    labels = {"effort": effort if isinstance(effort, str) and effort in _EFFORTS else "provider_default"}
    if isinstance(thinking, str) and thinking in _THINKING_TYPES:
        labels["thinking"] = thinking
    return sections, labels


class RequestEvent:
    def __init__(self, context, provider, provider_index, stream, static_count) -> None:
        self.context = context
        self.state = context[-1]
        self.provider = provider
        self.provider_index = provider_index
        self.mode = "stream" if stream else "plain"
        self.static_count = static_count
        self.started = time.monotonic()
        self.sent: float | None = None
        self.first: float | None = None
        self.comparison: dict = {}
        self.labels: dict = {}

    def observe(self, raw: bytes) -> None:
        body = json.loads(raw)
        parts, self.labels = _sections(body, self.static_count)
        self.comparison = self.state.compare(raw, parts)
        self.sent = time.monotonic()

    def first_chunk(self) -> None:
        self.first = time.monotonic()

    def finish(self, outcome: str, end: float | None = None) -> None:
        try:
            from core.turn import telemetry

            end = time.monotonic() if end is None else end
            fields = self.comparison or self.state.missing()
            start = self.sent or self.started
            with telemetry.bind_context(self.context):
                telemetry.emit(
                    "chat_request", provider=self.provider, provider_index=self.provider_index,
                    mode=self.mode, outcome=outcome, duration_ms=(end - start) * 1000.0,
                    first_chunk_ms=(self.first - start) * 1000.0 if self.first is not None else None,
                    prepare_ms=(start - self.started) * 1000.0 if self.sent is not None else None,
                    request_offset_ms=(start - self.state.started) * 1000.0, **fields, **self.labels,
                )
        except Exception:  # noqa: BLE001 - telemetry cannot interrupt the gateway
            return


def start(context, provider, provider_index, stream, prepared):
    if context is None:
        return None
    static_count = None
    try:
        if provider in ("anthropic", "bedrock"):
            from core.llm.providers.anthropic_provider import _as_dict, _pieces

            static_count = 0
            for raw in prepared.get("messages") or []:
                msg = _as_dict(raw)
                if msg.get("role") not in _SYSTEM_ROLES:
                    break
                static_count += len(_pieces(msg.get("content")))
        return RequestEvent(context, provider, provider_index, stream, static_count)
    except Exception:  # noqa: BLE001 - request preparation is independent of measurement
        return None
