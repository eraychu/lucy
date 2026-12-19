"""One isolated Turkish WAV through run_voice_mode. Windows TTS, silent mixer, Deploy 1214 only.

Run in a fresh process with python -m tools.voice_thin_bench --run [--correct | --interrupt | --chat | --aside].
The second WAV arrives during planning or playback respectively. No server, desktop input,
real microphone, data seed or cloud TTS. Times include the local synthesizer's process startup.
"""
import contextlib
import json
import math
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4


def _norm(text):
    import re
    import unicodedata

    value = unicodedata.normalize("NFKC", text or "")
    value = value.replace("İ", "i").replace("I", "ı").casefold()
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^\w]+", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip()


def synth(folder, text):
    from tools.voice_harness import _TTS_PS
    key = uuid4().hex
    script = folder / (key + ".ps1")
    script.write_text(_TTS_PS, encoding="utf-8-sig")
    lines = folder / (key + ".txt")
    lines.write_text(key + "|" + " ".join(text.splitlines()), encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-File", str(script), str(lines), str(folder)],
                   check=True, timeout=20, capture_output=True)
    return folder / (key + ".wav")


def _telemetry_summary(events):
    """Compact allowlisted aggregate of an isolated run's turn telemetry (no args/previews/content)."""
    summaries = [e for e in events if e.get("stage") == "effect_summary"]

    def _total(key):
        return sum(int(e.get(key) or 0) for e in summaries)

    context_ms = sum(float(e.get("duration_ms") or 0.0)
                     for e in events if e.get("stage") == "context_build")
    mcp_ms = sum(float(e.get("duration_ms") or 0.0)
                 for e in events if e.get("stage") == "mcp_wait")
    reasons = [e.get("reason") for e in events
               if e.get("stage") == "voice_draft_decision" and e.get("reason")]
    return {
        "attempts": sum(1 for e in events if e.get("stage") == "attempt_start"),
        "context_ms": round(context_ms, 1),
        "mcp_ms": round(mcp_ms, 1),
        "draft_reason": reasons[-1] if reasons else None,
        "admitted": _total("admitted"),
        "attempted": _total("attempted"),
        "returned": _total("returned"),
        "effect_verified": _total("effect_verified"),
        "skipped": _total("skipped"),
    }


class _CallTrace:
    """PAIR_ID-only, allowlisted per-call trace: sizes, counts, names, times and costs; never bodies."""

    def __init__(self):
        self._lock = threading.Lock()
        self._entries = []
        self._schemas = []
        self._schema_ids = {}
        self._seq = 0
        self._saved = []
        self._tls = threading.local()
        self._num = None
        self._cached = None
        self._drafts = []

    @staticmethod
    def _jbytes(obj):
        return len(json.dumps(obj, default=str, ensure_ascii=False).encode("utf-8"))

    @staticmethod
    def _r1(value):
        try:
            value = float(value)
            return round(value, 1) if math.isfinite(value) else None
        except (TypeError, ValueError):
            return None

    def _pending(self):
        pending = getattr(self._tls, "pending", None)
        if pending is None:
            pending = []
            self._tls.pending = pending
        return pending

    def _schema_id(self, names):
        with self._lock:
            if names not in self._schema_ids:
                self._schemas.append(names)
                self._schema_ids[names] = len(self._schemas) - 1
            return self._schema_ids[names]

    @staticmethod
    def _schema_names(tools):
        names = []
        if isinstance(tools, list):
            for item in tools:
                if not isinstance(item, dict):
                    continue
                fn = item.get("function") if isinstance(item.get("function"), dict) else item
                name = fn.get("name")
                if isinstance(name, str) and name:
                    names.append(name[:64])
        return tuple(names)

    def _new_entry(self, provider, purpose, model, stream, schema_id, schema_bytes, schema_count,
                   system_bytes, memory_bytes, history_bytes, messages_count, request_bytes,
                   reasoning_effort, prepare_mono):
        return {
            "provider": str(provider or "?")[:40],
            "purpose": str(purpose or "?")[:40],
            "model": str(model or "?")[:120],
            "stream": bool(stream),
            "schema_id": schema_id,
            "schema_bytes": int(schema_bytes),
            "schema_count": int(schema_count),
            "system_bytes": int(system_bytes),
            "memory_bytes": int(memory_bytes),
            "history_bytes": int(history_bytes),
            "messages_bytes": int(system_bytes + memory_bytes + history_bytes),
            "messages_count": int(messages_count),
            "request_bytes": int(request_bytes),
            "reasoning_effort": reasoning_effort,
            "prepare_mono": prepare_mono,
            "start_mono": None,
            "end_mono": None,
            "status": "prepared",
            "error_type": None,
            "response_tools": [],
            "usage_known": False,
            "cost_known": False,
            "cost_usd": 0.0,
            "_raw": {"prompt": 0, "completion": 0, "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 0},
            "_done": False,
        }

    def _register(self, entry):
        with self._lock:
            self._seq += 1
            entry["_seq"] = self._seq
            self._entries.append(entry)
        self._pending().append(entry)

    def _prepared(self, out, provider, purpose, kw):
        if not isinstance(out, dict) or out.get("rejected"):
            return
        tools = out.get("tools")
        has_tools = "tools" in out and tools is not None
        schema_names = self._schema_names(tools)
        schema_id = self._schema_id(schema_names) if has_tools else None
        schema_bytes = self._jbytes(tools) if has_tools else 0
        messages = out.get("messages")
        system_b = memory_b = history_b = 0
        system_n = memory_n = history_n = 0
        if isinstance(messages, list):
            first_system = False
            for message in messages:
                try:
                    size = self._jbytes(message)
                except (TypeError, ValueError):
                    size = 0
                role = message.get("role") if isinstance(message, dict) else None
                if role == "system":
                    if not first_system:
                        first_system = True
                        system_b += size
                        system_n += 1
                    else:
                        memory_b += size
                        memory_n += 1
                else:
                    history_b += size
                    history_n += 1
        effort = out.get("reasoning_effort")
        if isinstance(effort, str):
            effort = effort[:24]
        elif not (isinstance(effort, (bool, int)) or (isinstance(effort, float) and math.isfinite(effort))):
            effort = None
        entry = self._new_entry(
            provider, purpose, out.get("model") or kw.get("model"), getattr(self._tls, "streaming", False),
            schema_id, schema_bytes, len(schema_names) if has_tools else 0,
            system_b, memory_b, history_b, len(messages) if isinstance(messages, list) else 0,
            self._jbytes(out), effort, time.monotonic())
        entry["system_messages"] = system_n
        entry["memory_messages"] = memory_n
        entry["history_messages"] = history_n
        entry["_schema_names"] = schema_names if has_tools else ()
        self._register(entry)

    def _active(self, purpose=None, provider=None):
        pending = self._pending()
        for entry in reversed(pending):
            if entry["_done"]:
                continue
            if purpose is not None and entry["purpose"] != str(purpose)[:40]:
                continue
            if provider and entry["provider"] not in (str(provider)[:40], ""):
                continue
            return entry
        for entry in reversed(pending):
            if not entry["_done"] and (purpose is None or entry["purpose"] == str(purpose)[:40]):
                return entry
        return None

    def _fallback(self, slot, purpose, model):
        provider = getattr(slot, "provider", None) or "?"
        entry = self._new_entry(provider, purpose, model, getattr(self._tls, "streaming", False),
                                None, 0, 0, 0, 0, 0, 0, 0, None, time.monotonic())
        entry["system_messages"] = entry["memory_messages"] = entry["history_messages"] = 0
        entry["_schema_names"] = ()
        self._register(entry)
        return entry

    @staticmethod
    def _resp_tools(resp, allowed):
        names = []
        with contextlib.suppress(AttributeError, KeyError, IndexError, TypeError, ValueError):
            choices = getattr(resp, "choices", None) or []
            choice = choices[0] if choices else None
            if choice is None:
                return names
            message = choice.get("message") if isinstance(choice, dict) else getattr(choice, "message", None)
            calls = message.get("tool_calls") if isinstance(message, dict) else getattr(message, "tool_calls", None)
            for call in calls or []:
                fn = call.get("function") if isinstance(call, dict) else getattr(call, "function", None)
                name = fn.get("name") if isinstance(fn, dict) else getattr(fn, "name", None)
                if not name:
                    continue
                name = str(name)[:64]
                names.append(name if allowed and name in allowed else "<unknown>")
                if len(names) >= 16:
                    break
        return names

    def _finish(self, entry, *, t0=None, status="ok", exc=None, response_tools=None, stream=None):
        if entry is None or entry["_done"]:
            return
        start = t0 if t0 is not None else entry["prepare_mono"]
        end = time.monotonic()
        entry["_done"] = True
        entry["start_mono"] = start
        entry["end_mono"] = max(start, end)
        entry["status"] = status
        entry["error_type"] = type(exc).__name__[:64] if exc is not None else None
        if response_tools:
            entry["response_tools"] = response_tools[:16]
        if stream is not None:
            entry["stream"] = bool(stream)
        pending = self._pending()
        if entry in pending:
            pending.remove(entry)

    def _add_usage(self, entry, usage):
        if entry is None:
            return
        num = self._num
        if not callable(num):
            return

        def _n(name):
            try:
                return max(0, int(num(usage, name) or 0))
            except (AttributeError, KeyError, IndexError, TypeError, ValueError):
                return 0

        prompt = _n("prompt_tokens")
        completion = _n("completion_tokens")
        hit = _n("prompt_cache_hit_tokens")
        w5 = _n("cache_write_5m_tokens")
        w1 = _n("cache_write_1h_tokens")
        with self._lock:
            raw = entry["_raw"]
            raw["prompt"] += prompt
            raw["completion"] += completion
            raw["cache_read"] += hit
            raw["cache_write_5m"] += w5
            raw["cache_write_1h"] += w1
            entry["usage_known"] = True

    def _add_cost(self, entry, usd):
        if entry is None:
            return
        try:
            value = float(usd)
        except (TypeError, ValueError):
            return
        if not math.isfinite(value) or value <= 0:
            return
        with self._lock:
            entry["cost_usd"] = round(entry["cost_usd"] + value, 8)
            entry["cost_known"] = True

    def install(self, gateway, metrics_mod):
        self._num = getattr(gateway, "_num", None)
        self._cached = getattr(metrics_mod, "cached_input", None)
        guarded_prepare = gateway._prepare
        orig_record = gateway._record
        orig_partial = gateway._record_partial
        orig_stream = getattr(gateway, "_stream_iter", None)
        orig_record_llm = metrics_mod.record_llm
        orig_record_cost = metrics_mod.record_cost

        def save(obj, name):
            current = getattr(obj, name)
            self._saved.append((obj, name, current))
            return current

        save(gateway, "_prepare")
        save(gateway, "_record")
        save(gateway, "_record_partial")
        if orig_stream is not None:
            save(gateway, "_stream_iter")
        save(metrics_mod, "record_llm")
        save(metrics_mod, "record_cost")

        def prepare(provider, purpose, kw):
            out = guarded_prepare(provider, purpose, kw)
            with contextlib.suppress(AttributeError, KeyError, IndexError, TypeError, ValueError):
                self._prepared(out, provider, purpose, kw)
            return out

        def record(slot, purpose, model, t0, resp, ok=True, exc=None):
            entry = self._active(purpose, getattr(slot, "provider", None))
            if entry is None:
                try:
                    entry = self._fallback(slot, purpose, model)
                except (AttributeError, KeyError, IndexError, TypeError, ValueError):
                    entry = None
            try:
                return orig_record(slot, purpose, model, t0, resp, ok=ok, exc=exc)
            finally:
                current = sys.exc_info()[1]
                with contextlib.suppress(AttributeError, KeyError, IndexError, TypeError, ValueError):
                    allowed = set(entry.get("_schema_names") or ()) if entry else set()
                    tools = self._resp_tools(resp, allowed) if resp is not None else []
                    self._finish(entry, t0=t0, status="ok" if ok and current is None else "error",
                                 exc=exc or current, response_tools=tools)

        def record_partial(slot, purpose, model, usage, stream):
            entry = self._active(purpose, getattr(slot, "provider", None))
            if entry is None:
                try:
                    entry = self._fallback(slot, purpose, model)
                except (AttributeError, KeyError, IndexError, TypeError, ValueError):
                    entry = None
            try:
                return orig_partial(slot, purpose, model, usage, stream)
            finally:
                current = sys.exc_info()[1]
                with contextlib.suppress(AttributeError, KeyError, IndexError, TypeError, ValueError):
                    self._finish(entry, status="partial", exc=current, stream=True)

        def stream_iter(*args, **kwargs):
            def generator():
                previous = getattr(self._tls, "streaming", False)
                self._tls.streaming = True
                try:
                    yield from orig_stream(*args, **kwargs)
                finally:
                    self._tls.streaming = previous
            return generator()

        def record_llm(provider, purpose, usage):
            with contextlib.suppress(AttributeError, KeyError, IndexError, TypeError, ValueError):
                self._add_usage(self._active(purpose, provider), usage)
            return orig_record_llm(provider, purpose, usage)

        def record_cost(model, usd, own_work=False, tokens=None):
            with contextlib.suppress(AttributeError, KeyError, IndexError, TypeError, ValueError):
                self._add_cost(self._active(), usd)
            return orig_record_cost(model, usd, own_work=own_work, tokens=tokens)

        gateway._prepare = prepare
        gateway._record = record
        gateway._record_partial = record_partial
        if orig_stream is not None:
            gateway._stream_iter = stream_iter
        metrics_mod.record_llm = record_llm
        metrics_mod.record_cost = record_cost

        try:
            from core.turn import voice_draft as vd
            orig_decide = vd.decide
            save(vd, "decide")

            def decide(draft, box, plan, definitions, *, can_use_tools, deep, look_job):
                start = time.monotonic()
                out = None
                err = None
                try:
                    out = orig_decide(draft, box, plan, definitions,
                                      can_use_tools=can_use_tools, deep=deep, look_job=look_job)
                    return out
                except Exception as exc:
                    err = exc
                    raise
                finally:
                    end = time.monotonic()
                    with contextlib.suppress(AttributeError, KeyError, IndexError, TypeError, ValueError):
                        reused = bool(out) if err is None else False
                        reason = "ok" if reused else "error"
                        if err is None and not reused:
                            try:
                                reason = vd.reuse_reason(draft, box, plan, definitions)
                            except (AttributeError, KeyError, IndexError, TypeError, ValueError):
                                reason = "error"
                            if reason == "ok":
                                reason = ("no_tools" if not can_use_tools
                                          else ("deep" if deep else "look_job"))
                        with self._lock:
                            self._drafts.append({
                                "start": start,
                                "end": max(start, end),
                                "reused": bool(reused),
                                "reason": str(reason)[:32],
                            })

            vd.decide = decide
        except (ImportError, AttributeError, OSError):
            return

    def restore(self):
        saved, self._saved = self._saved, []
        for obj, name, value in reversed(saved):
            with contextlib.suppress(AttributeError, TypeError):
                setattr(obj, name, value)

    def snapshot(self, *, t0, times, metrics, telemetry, action_names, outcome):
        now = time.monotonic()
        with self._lock:
            entries = sorted(self._entries, key=lambda e: (e["prepare_mono"], e.get("_seq", 0)))
            schemas = [list(names) for names in self._schemas]
            drafts = list(self._drafts)
        calls = []
        purposes, providers, statuses = {}, {}, {}
        schema_tot = system_tot = memory_tot = history_tot = messages_tot = request_tot = 0
        system_n = memory_n = history_n = 0
        usage_tot = {"prompt": 0, "completion": 0, "cache_read": 0,
                     "cache_write_5m": 0, "cache_write_1h": 0}
        usage_calls = cost_calls = 0
        cost_tot = 0.0
        raw_intervals = []
        turn_ends = []
        warm_calls = 0
        for idx, entry in enumerate(entries):
            start = entry["start_mono"] if entry["start_mono"] is not None else entry["prepare_mono"]
            end = entry["end_mono"] if entry["end_mono"] is not None else max(start, now)
            status = entry["status"] if entry["_done"] else "unfinished"
            if not entry["_done"]:
                end = max(start, now)
            raw_intervals.append((start, end))
            if start < t0:
                warm_calls += 1
            elif entry["end_mono"] is not None:
                turn_ends.append(end)
            raw = entry["_raw"]
            has_usage = bool(entry["usage_known"])
            has_cost = bool(entry["cost_known"])
            usage = None
            if has_usage:
                usage_calls += 1
                pt, ct = raw["prompt"], raw["completion"]
                hit, w5, w1 = raw["cache_read"], raw["cache_write_5m"], raw["cache_write_1h"]
                usage = {
                    "prompt": pt,
                    "completion": ct,
                    "total": pt + ct,
                    "cache_read": hit,
                    "cache_write_5m": w5,
                    "cache_write_1h": w1,
                    "uncached": max(0, pt - hit - w5 - w1),
                }
                for key in usage_tot:
                    usage_tot[key] += {"prompt": pt, "completion": ct, "cache_read": hit,
                                       "cache_write_5m": w5, "cache_write_1h": w1}[key]
            cost = None
            if has_cost:
                cost_calls += 1
                cost = round(entry["cost_usd"], 8)
                cost_tot += entry["cost_usd"]
            schema_tot += entry["schema_bytes"]
            system_tot += entry["system_bytes"]
            memory_tot += entry["memory_bytes"]
            history_tot += entry["history_bytes"]
            messages_tot += entry["messages_bytes"]
            request_tot += entry["request_bytes"]
            system_n += entry.get("system_messages", 0)
            memory_n += entry.get("memory_messages", 0)
            history_n += entry.get("history_messages", 0)
            purposes[entry["purpose"]] = purposes.get(entry["purpose"], 0) + 1
            providers[entry["provider"]] = providers.get(entry["provider"], 0) + 1
            statuses[status] = statuses.get(status, 0) + 1
            calls.append({
                "seq": idx + 1,
                "phase": "warm" if start < t0 else "turn",
                "purpose": entry["purpose"],
                "provider": entry["provider"],
                "model": entry["model"],
                "stream": bool(entry["stream"]),
                "status": status,
                "start_ms": self._r1((start - t0) * 1000),
                "end_ms": self._r1((end - t0) * 1000),
                "duration_ms": self._r1((end - start) * 1000),
                "schema": entry["schema_id"],
                "schema_bytes": entry["schema_bytes"],
                "schema_count": entry["schema_count"],
                "system_bytes": entry["system_bytes"],
                "system_messages": entry.get("system_messages", 0),
                "history_bytes": entry["history_bytes"],
                "history_messages": entry.get("history_messages", 0),
                "memory_bytes": entry["memory_bytes"],
                "memory_messages": entry.get("memory_messages", 0),
                "messages_bytes": entry["messages_bytes"],
                "request_bytes": entry["request_bytes"],
                "reasoning_effort": entry["reasoning_effort"],
                "usage": usage,
                "cost_usd": cost,
                "error_type": entry["error_type"],
                "response_tools": entry["response_tools"],
            })
        intervals = sorted([(start, 1) for start, _ in raw_intervals] +
                           [(end, -1) for _, end in raw_intervals],
                           key=lambda item: (item[0], -item[1]))
        active = peak = 0
        for _, delta in intervals:
            active += delta
            peak = max(peak, active)
        last_turn_end = max(turn_ends) if turn_ends else None
        draft_start = times.get("voice_draft_start")
        draft_events = []
        for item in sorted(drafts, key=lambda d: d["start"]):
            draft_events.append({
                "start_ms": self._r1((item["start"] - t0) * 1000),
                "end_ms": self._r1((item["end"] - t0) * 1000),
                "duration_ms": self._r1((item["end"] - item["start"]) * 1000),
                "reused": bool(item["reused"]),
                "reason": item["reason"],
            })
        draft_wait = draft_decision = None
        if draft_events:
            if draft_start is not None:
                draft_wait = self._r1((sorted(drafts, key=lambda d: d["start"])[0]["start"] - draft_start) * 1000)
            draft_decision = draft_events[0]["duration_ms"]
        else:
            mark = times.get("voice_draft_used")
            if mark is None:
                mark = times.get("voice_draft_discarded")
            if draft_start is not None and mark is not None:
                draft_wait = self._r1((mark - draft_start) * 1000)
        marks = {}
        for key, value in metrics.items():
            try:
                marks[str(key)] = self._r1(value)
            except (TypeError, ValueError):
                marks[str(key)] = None
        done = times.get("done")
        done_ms = self._r1((done - t0) * 1000) if done is not None else None
        finish_after = (self._r1((times["answer"] - last_turn_end) * 1000)
                        if "answer" in times and last_turn_end is not None else None)
        teardown = (self._r1((done - times["answer"]) * 1000)
                    if done is not None and "answer" in times else None)
        draft_reason = draft_events[0]["reason"] if draft_events else telemetry.get("draft_reason")
        draft_reused = (draft_events[0]["reused"] if draft_events
                        else ("voice_draft_used" in times and "voice_draft_discarded" not in times))
        actions = []
        for name in action_names or []:
            if isinstance(name, str) and name:
                actions.append(name[:64])
        usage_out = None
        if usage_calls:
            usage_out = {
                "prompt": usage_tot["prompt"],
                "completion": usage_tot["completion"],
                "total": usage_tot["prompt"] + usage_tot["completion"],
                "cache_read": usage_tot["cache_read"],
                "cache_write_5m": usage_tot["cache_write_5m"],
                "cache_write_1h": usage_tot["cache_write_1h"],
                "uncached": max(0, usage_tot["prompt"] - usage_tot["cache_read"]
                                - usage_tot["cache_write_5m"] - usage_tot["cache_write_1h"]),
            }
        outcome = dict(outcome or {})
        return {
            "method": "benchmark-only wrappers; allowlisted sizes/counts/names/times/costs; no bodies",
            "ingress": "typed" if outcome.get("typed") else "voice",
            "schemas": schemas,
            "calls": calls,
            "summary": {
                "calls": len(calls),
                "turn_calls": len(calls) - warm_calls,
                "warm_calls": warm_calls,
                "purposes": purposes,
                "providers": providers,
                "statuses": statuses,
                "stream_calls": sum(1 for call in calls if call["stream"]),
                "max_concurrency": peak,
                "components_bytes": {
                    "schema": schema_tot,
                    "system": system_tot,
                    "history": history_tot,
                    "memory": memory_tot,
                    "messages": messages_tot,
                    "request": request_tot,
                },
                "message_counts": {"system": system_n, "history": history_n, "memory": memory_n},
                "usage": usage_out,
                "usage_calls": usage_calls,
                "usage_missing_calls": len(calls) - usage_calls,
                "cost_usd": round(cost_tot, 8) if cost_calls else None,
                "cost_calls": cost_calls,
                "cost_missing_calls": len(calls) - cost_calls,
            },
            "timeline_ms": {
                "marks": marks,
                "stt_ms": marks.get("stt"),
                "context_build_ms": telemetry.get("context_ms"),
                "mcp_wait_ms": telemetry.get("mcp_ms"),
                "draft_start_ms": marks.get("voice_draft_start"),
                "draft_wait_ms": draft_wait,
                "draft_decision_ms": draft_decision,
                "draft_decision_mark_ms": marks.get("voice_draft_used", marks.get("voice_draft_discarded")),
                "draft_reused": bool(draft_reused),
                "draft_reason": draft_reason,
                "drafts": draft_events,
                "first_model_ms": marks.get("first_model"),
                "first_tool_ms": marks.get("first_tool"),
                "last_turn_call_end_ms": self._r1((last_turn_end - t0) * 1000) if last_turn_end is not None else None,
                "answer_ms": marks.get("answer"),
                "verified_ms": marks.get("verified"),
                "finish_after_last_call_ms": finish_after,
                "done_ms": done_ms,
                "teardown_after_answer_ms": teardown,
                "warm_overhead_ms": outcome.get("warm_overhead_ms"),
            },
            "actions": {"names": actions, "count": len(actions),
                        "unique": sorted(set(actions))},
            "independent_disk": {
                "answer_present": bool(outcome.get("answer_present")),
                "disk_match": outcome.get("disk_match"),
                "originals_unchanged": outcome.get("originals_unchanged"),
                "new_txts_count": outcome.get("new_txts_count"),
                "writes": outcome.get("writes"),
                "stale": outcome.get("stale"),
                "duplicate": outcome.get("duplicate"),
                "still_running": outcome.get("still_running"),
                "audio_starts": outcome.get("audio_starts"),
                "typed_direct": outcome.get("typed_direct"),
            },
            "outcome": outcome,
        }


def run(correct=False, interrupt=False, chat=False, aside=False):
    root = Path(tempfile.mkdtemp(prefix="lucy_voice_wav_"))
    pair_raw = os.getenv("PAIR_ID", "").strip()
    pair_id = None
    if pair_raw:
        try:
            pair_id = int(pair_raw)
        except ValueError as exc:
            raise RuntimeError("PAIR_ID must be 1..4") from exc
        if pair_id not in (1, 2, 3, 4):
            raise RuntimeError("PAIR_ID must be 1..4")
    pair_typed = pair_id is not None and os.getenv("PAIR_TYPED") == "1"
    extended = pair_id is not None and os.getenv("PAIR_EXTENDED") == "1"
    pair_off = os.getenv("PAIR_OFF") == "1"
    pair_warm = pair_id is not None and os.getenv("PAIR_WARM") == "1"
    pair_pending = os.getenv("PAIR_PENDING") == "1" and pair_typed
    pair_running = os.getenv("PAIR_RUNNING") == "1" and pair_typed
    from tools import intel_eval, latency_pair, voice_harness, work_eval
    if voice_harness.blockers():
        raise RuntimeError("game, test suite or live Lucy running")
    env = os.environ
    env.update(JARVIS_DATA_ROOT=str(root), JARVIS_LOG_DIR=str(root / "logs"),
               JARVIS_USAGE_FILE=str(root / "data" / "usage.json"),
               JARVIS_COMMITMENTS_FILE=str(root / "data" / "commitments.json"),
               JARVIS_DB_PATH=str(root / "jarvis.db"), JARVIS_API_TOKEN_FILE=str(root / "api_token.txt"),
               JARVIS_FAKE_MIC="1", JARVIS_DEV_API="1", JARVIS_SILENT_OUTPUT="1",
               JARVIS_ALLOWED_PROVIDERS="deploy", JARVIS_HANDS_PREREAD="0",
               HF_HUB_OFFLINE="1", SDL_AUDIODRIVER="dummy")
    for key in latency_pair.MODEL_ENVS:
        env[key] = latency_pair.DEPLOY_BRAIN
    home = work_eval._prepare_home(root)
    desktop = home / "Masaustu"
    from voice import fake_mic
    if not fake_mic.install():
        raise RuntimeError("fake microphone unavailable")
    from voice import listener, speaker
    if listener.sd.InputStream is not fake_mic.FakeInputStream:
        raise RuntimeError("unexpected audio input")
    listener.GROQ_API_KEY = ""
    listener.default_context_hint = lambda: ""
    speaker.TTS_PROVIDER = "fish"  # no Cartesia warm-up
    speaker.JarvisSpeaker._synthesize_bytes = lambda self, text, stop: synth(root, text).read_bytes()
    from core import brain, llm_gateway, latency, narration, understanding, inner_monologue
    from core.mind import self_loop
    from perception import omni_watch
    from soul import safety_shield
    from mind import dialog_loop as loop

    if llm_gateway.allowed_providers() != {"deploy"} or not llm_gateway.has_keys("deploy"):
        raise RuntimeError("Deploy unavailable")
    llm_gateway.build_chain = lambda purpose, model=None: [("deploy", latency_pair.DEPLOY_MODEL)]
    intel_eval._install_guards(root)

    def refuse(name, args, scratch):
        if name not in {"write_file", "read_file", "list_dir"}:
            return "isolated file trial"
        return work_eval._work_refusal(name, args, scratch)

    intel_eval._tool_refusal = refuse
    loop._audio_mode = lambda: True
    loop._start_process_ring = loop._start_task_engine = loop._bind_watch_reactor = lambda *a: None
    loop._after_greeting = self_loop.acilis = lambda: None
    loop.pop_remote_command = lambda: None
    omni_watch.start = lambda **kw: True
    inner_monologue.start = safety_shield.start_global_killswitch = lambda *a, **kw: None
    phrase = "Lusi, masaüstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz."
    if chat:
        phrase = "Lusi, nasılsın?"
    if aside:
        phrase = "Ali, sen pencereyi açar mısın? Ben birazdan geliyorum."
    pair_expected = None
    originals = {}
    if pair_id is not None:
        desktop.mkdir(parents=True, exist_ok=True)
        if pair_id == 1:
            phrase = "Lusi, masaüstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz."
            pair_expected = "mavi kalem"
        elif pair_id == 2:
            phrase = ("Lusi, masaüstünde bir metin dosyası oluştur. İçine sadece mavi ve kalem kelimelerini "
                      "ters sırayla yaz.")
            pair_expected = "kalem mavi"
        elif pair_id == 3:
            (desktop / "bir.txt").write_text("elma", encoding="utf-8")
            (desktop / "iki.txt").write_text("armut", encoding="utf-8")
            phrase = ("Lusi, masaüstündeki bir.txt ve iki.txt dosyalarını oku, içlerindeki kelimeleri ters sırayla "
                      "birleştir ve yeni bir metin dosyasına sadece o iki kelimeyi yaz.")
            pair_expected = "armut elma"
        else:
            (desktop / "kod.txt").write_text(
                "Kural: Sayıdaki her rakamı 5 artır; 10 veya daha büyükse 10 çıkar.\nSayı: 4821\n",
                encoding="utf-8")
            phrase = ("Lusi, masaüstündeki kod.txt dosyasını oku, içindeki rakam kuralını uygula ve sonucu yeni bir "
                      "metin dosyasına sadece sayı olarak yaz.")
            pair_expected = "9376"
        pair_expected = _norm(pair_expected)
        originals = {path.name: path.read_text(encoding="utf-8-sig") for path in desktop.glob("*.txt")}
    audio = None
    extra = None
    if not pair_typed:
        audio = fake_mic.load_wav(synth(root, phrase))
        if correct or interrupt:
            phrase = ("Hayır, mavi kalem yerine sadece kırmızı kalem yaz." if correct
                      else "Lusi, konuşmayı durdur. Artık konuşma.")
            extra = fake_mic.load_wav(synth(root, phrase))
    pair_model = {"attempts": 0, "first": None, "bytes": 0, "tools_bytes": 0,
                  "purposes": {}, "rejected": False}
    if pair_id is not None:
        pair_lock = threading.Lock()
        original_prepare = llm_gateway._prepare

        def prepare(provider, purpose, kw):
            with pair_lock:
                if provider != "deploy":
                    raise RuntimeError(f"PAIR_ID allows only deploy, got {provider}")
                if pair_model["attempts"] >= (10 if extended else 6):
                    pair_model["rejected"] = True
                    raise RuntimeError("PAIR_ID model request limit exceeded")
                pair_model["attempts"] += 1
                purposes = pair_model["purposes"]
                purposes[purpose] = purposes.get(purpose, 0) + 1
                if pair_model["first"] is None:
                    pair_model["first"] = time.monotonic()
                out = original_prepare(provider, purpose, kw)
                if out is False or out is None or (isinstance(out, dict) and out.get("rejected")):
                    pair_model["rejected"] = True
                    raise RuntimeError("PAIR_ID model request rejected")
                try:
                    budget = int(out.get("max_tokens"))
                except (TypeError, ValueError):
                    budget = 2048
                out["max_tokens"] = min(budget, 2048) if budget > 0 else 2048
                size = len(json.dumps(out, default=str, ensure_ascii=False).encode("utf-8"))
                # Conservative per-trial estimate at Deploy 1214 rates. With six
                # 2048-token replies this allows eight trials below USD 0.30.
                if pair_model["bytes"] + size > (640000 if extended else 320000):
                    pair_model["rejected"] = True
                    raise RuntimeError("PAIR_ID cumulative input budget exceeded")
                pair_model["bytes"] += size
                if "tools" in out:
                    pair_model["tools_bytes"] += len(
                        json.dumps(out["tools"], default=str, ensure_ascii=False).encode("utf-8"))
                return out

        llm_gateway._prepare = prepare
    if pair_off:
        from core import config as core_config

        original_config_get = core_config.get

        def config_get(key, default=None):
            if key == ("thin_core.enabled" if pair_typed else "thin_core.voice"):
                return False
            return original_config_get(key, default)

        core_config.get = config_get
    trace = None
    if pair_id is not None:
        try:
            from core import metrics as _trace_metrics
            trace = _CallTrace()
            trace.install(llm_gateway, _trace_metrics)
        except (ImportError, AttributeError, OSError, RuntimeError, TypeError, ValueError):
            if trace is not None:
                with contextlib.suppress(AttributeError, TypeError):
                    trace.restore()
            trace = None
    typed_direct = False
    still_running = None
    jarvis = brain.Jarvis()
    narration.bind(jarvis)
    understanding.bind(jarvis)
    original_ask = jarvis.ask
    original_dispatch = brain.Jarvis._dispatch_tool
    warm_overhead_ms = None
    if pair_warm:
        warm_t0 = time.monotonic()
        original_ask("Lusi, bu sentetik bir ısınma turudur. Sadece kısaca selam ver; hiçbir araç kullanma.")
        warm_overhead_ms = round((time.monotonic() - warm_t0) * 1000)
        pair_model["first"] = None
    times = {}
    clips = []
    contents = set()
    stt_texts = []
    original_audio = latency.audio_started
    original_mark = latency.mark_once
    original_listen = listener.JarvisListener.listen_once

    def mark(name, *a, **kw):
        if name.startswith("voice_draft"):
            times.setdefault(name, time.monotonic())
            if correct and name == "voice_draft_start" and "extra" not in times:
                times["extra"] = time.monotonic()
                fake_mic.FEED.push(extra, "correction", lead_sec=0.15)
        return original_mark(name, *a, **kw)

    def started(*a, **kw):
        times.setdefault("audio", time.monotonic())
        clips.append(kw.get("text", ""))
        if interrupt and len(clips) > 1:
            print("AFTER_CUT", clips[-1][:180])
        if interrupt and "extra" not in times:
            times["extra"] = time.monotonic()
            fake_mic.FEED.push(extra, "stop", lead_sec=0.35)
        return original_audio(*a, **kw)

    def ask(*a, **kw):
        result = original_ask(*a, **kw)
        times.setdefault("answer", time.monotonic())
        if aside and result:
            times.setdefault("nonempty_answer", time.monotonic())
        return result

    def dispatch(self, name, arguments, question="", *a, **kw):
        times.setdefault("first_tool", time.monotonic())
        return original_dispatch(self, name, arguments, question, *a, **kw)

    def observe():
        while "done" not in times:
            for path in desktop.glob("*.txt"):
                try:
                    raw = path.read_text(encoding="utf-8-sig").strip().casefold()
                    if raw:
                        contents.add(raw)
                    matched = (_norm(raw) == pair_expected if pair_id is not None
                               else raw == ("kırmızı kalem" if correct else "mavi kalem"))
                    if matched:
                        times.setdefault("verified", time.monotonic())
                except (OSError, UnicodeError):
                    continue
            time.sleep(0.02)

    def listen(self, *a, **kw):
        if "feed" not in times:
            times["feed"] = time.monotonic()
            fake_mic.FEED.push(audio, "write", lead_sec=0.35)
        elif aside and "stt" in times and time.monotonic() - times["stt"] > 12:
            raise KeyboardInterrupt
        elif time.monotonic() - times["feed"] > 70 or (
                "answer" in times and "audio" in times and not kw.get("abort_event")
                and not kw["is_speaking_fn"]() and (extra is None or "extra_stt" in times)):
            raise KeyboardInterrupt
        if "stt" in times and kw.get("on_speech_start"):
            cut = kw["on_speech_start"]

            def on_start():
                speaking = kw["is_speaking_fn"]()
                times.setdefault("barge", time.monotonic())
                cut()
                if speaking and not kw["is_speaking_fn"]():
                    times.setdefault("cut", time.monotonic())

            kw["on_speech_start"] = on_start
        text = original_listen(self, *a, **kw)
        if text:
            stt_texts.append(str(text))
            times.setdefault("extra_stt" if "stt" in times else "stt", time.monotonic())
        return text

    latency.audio_started, latency.mark_once = started, mark
    listener.JarvisListener.listen_once = listen
    jarvis.ask = ask
    brain.Jarvis._dispatch_tool = dispatch
    threading.Thread(target=observe, daemon=True).start()
    typed_t0 = None
    try:
        if pair_typed:
            from core.turn import provenance
            from mind.turn_control import _take_understanding
            from perception import remote_input

            if pair_pending:
                from core.mind import pending
                probe = pending.open("synthetic_pair_pending", "synthetic_pair_pending_probe",
                                     details={"synthetic": True})
                assert any(item.id == probe.id for item in pending.get_open()), \
                    "synthetic pending question not open"
            running = None
            if pair_running:
                from core.mind import commitments
                assert Path(root).resolve() in Path(commitments.STORE).resolve().parents, \
                    "commitments store outside isolated root"
                running = commitments.begin("Sentetik dizin raporunu hazırla", task_id="s2-running")
                assert running and commitments.running_id("s2-running") == running
            typed_t0 = time.monotonic()
            remote_input._note_channel(phrase, "http")
            box = _take_understanding({}, phrase, typed=True)
            typed_direct = bool(box.get("direct"))
            with provenance.staged(provenance.eray_turn(phrase)):
                jarvis.ask(phrase, anlam_box=box)
            if pair_running:
                still_running = bool(commitments.running_id("s2-running") == running)
        else:
            loop.run_voice_mode(jarvis)
    finally:
        times["done"] = time.monotonic()
        try:
            jarvis.close()
        finally:
            brain.Jarvis._dispatch_tool = original_dispatch
            if trace is not None:
                with contextlib.suppress(AttributeError, TypeError):
                    trace.restore()
    if pair_typed:
        history = []
        t0 = typed_t0
    else:
        history = fake_mic.FEED.snapshot()["history"]
        t0 = history[0]["speech_end_mono"]
        if len(history) > 1 and history[1]["speech_end_mono"] is not None:
            times["extra_end"] = history[1]["speech_end_mono"]
    if pair_id is not None and pair_model["first"] is not None:
        times["first_model"] = pair_model["first"]
    metrics = {k: round((t - t0) * 1000) for k, t in times.items() if k not in ("feed", "done")}
    writes = [item for item in intel_eval.REC.tools if item["tool"] == "write_file" and "result" in item]
    stale = correct and ("mavi kalem" in contents or any("mavi kalem" in i["args"].casefold() for i in writes))
    normalized = [" ".join(s.casefold().split()) for s in clips if s.strip()]
    duplicate = any(clip in normalized[:i] or (interrupt and any(clip in prev for prev in normalized[:i]))
                    for i, clip in enumerate(normalized))
    disk_match = originals_ok = None
    new_txts = []
    if pair_id is not None:
        current = {}
        for path in desktop.glob("*.txt"):
            try:
                current[path.name] = path.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeError):
                current[path.name] = None
        new_txts = sorted(name for name in current if name not in originals)
        originals_ok = all(name in current and current[name] == text for name, text in originals.items())
        disk_match = (originals_ok and len(new_txts) == 1 and current[new_txts[0]] is not None
                      and _norm(current[new_txts[0]]) == pair_expected)
    result = dict(ms=metrics, audio_starts=len(clips), stale=stale,
                  writes=len(writes), duplicate=duplicate, still_running=still_running)
    from core.turn import telemetry as _telemetry
    result["telemetry"] = _telemetry_summary(
        _telemetry.read_events(root / "logs" / "turn_telemetry.jsonl"))
    if pair_id is not None:
        metrics_usd = tool_s = None
        metrics_rows = 0
        metrics_path = root / "logs" / "metrics.jsonl"
        if metrics_path.exists():
            usd_sum = 0.0
            tool_sum = 0.0
            for line in metrics_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                usd_sum += float(row.get("usd") or 0.0)
                tool_sum += sum(float(v or 0.0) for v in (row.get("araçlar") or {}).values())
                metrics_rows += 1
            metrics_usd = round(usd_sum, 6)
            tool_s = round(tool_sum, 2)
        usage = {}
        usage_path = root / "data" / "usage.json"
        from core import metrics as _metrics
        _metrics._save(force=True)
        if usage_path.exists():
            days = json.loads(usage_path.read_text(encoding="utf-8"))["days"].values()
            usage = dict(calls=sum(day.get("deploy", {}).get("calls", 0) for day in days),
                         usd=sum(day.get("maliyet", {}).get("toplam_usd", 0) for day in days))
        voice_draft = any(name.startswith("voice_draft") for name in times)
        tools_bytes = pair_model["tools_bytes"]
        result.update(pair_id=pair_id, typed=pair_typed, typed_direct=typed_direct, expected=pair_expected,
                      extended=extended, usage=usage,
                      attempts=pair_model["attempts"], model_bytes=pair_model["bytes"],
                      purposes=dict(pair_model["purposes"]), rejected=pair_model["rejected"],
                      tools_bytes=tools_bytes, voice_draft=voice_draft,
                      warm_overhead_ms=warm_overhead_ms, first_model_ms=metrics.get("first_model"),
                      stt=stt_texts[-1] if stt_texts else None, disk_match=disk_match,
                      originals_unchanged=originals_ok, new_txts=new_txts,
                      metrics_rows=metrics_rows, metrics_usd=metrics_usd, tool_s=tool_s)
        try:
            if trace is None:
                result["trace"] = {"error": "trace_unavailable"}
            else:
                action_names = [item.get("tool") for item in intel_eval.REC.tools
                                if isinstance(item, dict) and "result" in item and item.get("tool")]
                result["trace"] = trace.snapshot(
                    t0=t0, times=times, metrics=metrics, telemetry=result["telemetry"],
                    action_names=action_names,
                    outcome={
                        "typed": pair_typed,
                        "typed_direct": typed_direct,
                        "answer_present": "answer" in times,
                        "audio_starts": len(clips),
                        "stale": stale,
                        "writes": len(writes),
                        "duplicate": duplicate,
                        "still_running": still_running,
                        "disk_match": disk_match,
                        "originals_unchanged": originals_ok,
                        "new_txts_count": len(new_txts),
                        "voice_draft": voice_draft,
                        "extended": extended,
                        "attempts": pair_model["attempts"],
                        "rejected": pair_model["rejected"],
                        "model_bytes": pair_model["bytes"],
                        "tools_bytes": tools_bytes,
                        "purposes": dict(pair_model["purposes"]),
                        "usage": usage,
                        "metrics_rows": metrics_rows,
                        "metrics_usd": metrics_usd,
                        "tool_s": tool_s,
                        "warm_overhead_ms": warm_overhead_ms,
                    })
        except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
            result["trace"] = {"error": type(exc).__name__}
    print("VOICE_RESULT", json.dumps(result))
    if pair_id is not None:
        ok = bool(disk_match) and not duplicate and "answer" in times
        if not pair_typed:
            ok = ok and "stt" in times and "audio" in times
        return 0 if ok else 1
    if aside:
        # ask() also completes for a silent verdict. Check its output, not just its return time.
        return 0 if ("stt" in times and not clips and not intel_eval.REC.tools
                     and "nonempty_answer" not in times and "answer" in times) else 1
    if chat:
        return 0 if {"audio", "answer", "stt"} <= times.keys() and not duplicate and not intel_eval.REC.tools else 1
    required = {"audio", "answer", "stt", "verified"}
    if extra is not None:
        required.update({"barge", "extra_stt"})
    if interrupt:
        required.add("cut")
    return 0 if required <= times.keys() and not stale and not duplicate and len(writes) == 1 else 1


if __name__ == "__main__":
    options = ([], ["--correct"], ["--interrupt"], ["--chat"], ["--aside"])
    if sys.argv[1:2] != ["--run"] or sys.argv[2:] not in options or os.getenv("LUCY_DEV_PAID") != "1":
        raise SystemExit("Requires --run and explicit Deploy opt-in")
    raise SystemExit(run("--correct" in sys.argv, "--interrupt" in sys.argv, "--chat" in sys.argv, "--aside" in sys.argv))
