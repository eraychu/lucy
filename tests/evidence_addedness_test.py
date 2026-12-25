"""Focused tests for evidence addedness telemetry (tool results and model responses)."""
from __future__ import annotations

import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import brain as B  # noqa: E402
from core.brain_exec import ToolExecutorMixin  # noqa: E402
from core.turn import telemetry  # noqa: E402


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def probes(rows):
    return [row for row in rows if row.get("stage") == "evidence_probe"]


class FakeTools:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def _execute_tool_inner(self, name, arguments, question="", on_approval=None, *, oyun_penceresi=0):
        self.calls.append((name, arguments, question))
        return self.result


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="jarvis_evidence_addedness_"))
    log_path = tmp / "turn_telemetry.jsonl"
    orig_path = telemetry._path
    orig_observer = None
    observer_mod = None
    orig_brain = {}
    telemetry._path = lambda: log_path
    try:
        # No bound root: probing is ignored and never raises.
        check(telemetry.current_root() is None, "test must start without a telemetry root")
        check(telemetry.record_evidence_probe("tool_result", "orphan", source="see_screen") is False,
              "probe without a root must be ignored")

        # Direct evidence relation: added -> repeated -> changed.
        marker = "SECRET-EVIDENCE-MARKER-42"
        root_unit = "evidence-unit-root"
        with telemetry.bind_root(root_unit):
            check(telemetry.record_evidence_probe("tool_result", marker, source="see_screen") is True,
                  "first evidence probe must be emitted")
            check(telemetry.record_evidence_probe("tool_result", marker, source="see_screen") is True,
                  "repeated evidence probe must still be emitted")
            # Whitespace/formatting-only change is the same evidence.
            check(telemetry.record_evidence_probe(
                "tool_result", "  SECRET-EVIDENCE-MARKER-42\r\n", source="inspect_ui_tree") is True,
                "same evidence probe must be emitted")
            check(telemetry.record_evidence_probe("tool_result", marker + "-changed", source="see_screen") is True,
                  "changed evidence probe must be emitted")
        rows = probes(telemetry.read_events(log_path, root_unit))
        check(len(rows) == 4, f"expected 4 probes, got {len(rows)}")
        first, repeated, formatted, changed = rows
        check(first["kind"] == "tool_result" and first["source"] == "see_screen", first)
        check(first["added"] is True and first["repeated"] is False, first)
        check(len(first["evidence_hash"]) == 16 and all(c in "0123456789abcdef" for c in first["evidence_hash"]),
              first["evidence_hash"])
        check(repeated["added"] is False and repeated["repeated"] is True, repeated)
        check(repeated["evidence_hash"] == first["evidence_hash"], "identical evidence must share a hash")
        check(formatted["added"] is False and formatted["repeated"] is True, formatted)
        check(formatted["evidence_hash"] == first["evidence_hash"], "formatting-only change must repeat")
        check(changed["added"] is True and changed["repeated"] is False, changed)
        check(changed["evidence_hash"] != first["evidence_hash"], "changed evidence must get a new hash")
        raw_log = log_path.read_text(encoding="utf-8")
        check(marker not in raw_log, "raw evidence must never be written to telemetry")

        # Per-root isolation; a fresh bind of the same root id starts a new root turn.
        marker_root = "SECRET-ROOT-ISOLATION-7"
        root_a, root_b, root_c = "evidence-root-a", "evidence-root-b", "evidence-root-c"
        with telemetry.bind_root(root_a):
            check(telemetry.record_evidence_probe("tool_result", marker_root), "root A first")
        with telemetry.bind_root(root_b):
            check(telemetry.record_evidence_probe("tool_result", marker_root), "root B first")
        with telemetry.bind_root(root_a):
            check(telemetry.record_evidence_probe("tool_result", marker_root), "fresh root A first")
        check(probes(telemetry.read_events(log_path, root_b))[0]["added"] is True,
              "another root must not inherit seen evidence")
        check(probes(telemetry.read_events(log_path, root_a))[0]["added"] is True,
              "fresh bind_root must reset seen evidence for that root")

        # bind_context and nested attempts keep the same root-turn evidence set.
        with telemetry.bind_root(root_c):
            check(telemetry.record_evidence_probe("tool_result", marker_root), "root C first")
            ctx = telemetry.capture_context()
            with telemetry.bind_context(ctx):
                check(telemetry.record_evidence_probe("tool_result", marker_root), "context repeat")
            with telemetry.attempt_scope():
                check(telemetry.record_evidence_probe("tool_result", marker_root), "attempt repeat")
        c_probes = probes(telemetry.read_events(log_path, root_c))
        check([p["added"] for p in c_probes] == [True, False, False],
              f"context/attempt must not reset evidence: {c_probes}")

        # Model evidence shapes normalize to the same fingerprint and never leak raw content.
        model_secret = "SECRET-MODEL-CONTENT-99"
        root_model = "evidence-model-root"
        with telemetry.bind_root(root_model):
            check(B._note_model_evidence(model_secret, "chat_nonstream") is True, "first model probe")
            attr_resp = types.SimpleNamespace(choices=[types.SimpleNamespace(
                message=types.SimpleNamespace(content=f"  {model_secret}\r\n", tool_calls=None,
                                              reasoning_content=None))])
            check(B._note_model_evidence(attr_resp, "chat_stream") is True, "repeated model probe")
            dict_resp = {"choices": [{"message": {"role": "assistant", "content": model_secret}}]}
            check(B._note_model_evidence(dict_resp, "chat_nonstream") is True, "third model probe")
            call_a = types.SimpleNamespace(function=types.SimpleNamespace(
                name="inspect_ui_tree", arguments='{"x": 1, "y": "SECRET-ARG"}'))
            call_b = {"function": {"name": "inspect_ui_tree",
                                   "arguments": '{"y": "SECRET-ARG", "x": 1}'}}
            check(B._note_model_evidence({"content": model_secret, "tool_calls": [call_a]},
                                         "chat_tool_lane") is True, "first tool-call model probe")
            check(B._note_model_evidence({"content": model_secret, "tool_calls": [call_b]},
                                         "chat_tool_lane") is True, "repeated tool-call model probe")
            check(B._note_model_evidence({"content": model_secret + " changed",
                                          "tool_calls": [call_b]}, "chat_tool_lane") is True,
                  "changed tool-call model probe")
        m_rows = probes(telemetry.read_events(log_path, root_model))
        check([p["kind"] for p in m_rows] == ["model_response"] * 6, m_rows)
        check([p["added"] for p in m_rows] == [True, False, False, True, False, True],
              f"unexpected model addedness: {[p['added'] for p in m_rows]}")
        check(m_rows[1]["source"] == "chat_stream" and m_rows[3]["source"] == "chat_tool_lane", m_rows)
        raw_log = log_path.read_text(encoding="utf-8")
        check(model_secret not in raw_log and "SECRET-ARG" not in raw_log,
              "raw model content and tool arguments must never be logged")

        # Common tool completion boundary: only see_screen / inspect_ui_tree are measured,
        # raw inner results drive the hash even if observer decoration changes later.
        from core.agents import observer as observer_mod
        orig_observer = observer_mod.take_notes
        note_calls = []

        def fake_take_notes(task_id):
            note_calls.append(task_id)
            return f"observer-note-{len(note_calls)}"

        observer_mod.take_notes = fake_take_notes
        fake = FakeTools("TOOL-SECRET-SCREEN-1")
        root_tools = "evidence-tool-boundary"
        with telemetry.bind_root(root_tools), telemetry.attempt_scope():
            out1 = ToolExecutorMixin._execute_tool(fake, "see_screen", {"screen": 1}, question="q")
            out2 = ToolExecutorMixin._execute_tool(fake, "see_screen", {"screen": 1}, question="q")
            fake.result = "TOOL-SECRET-TREE-1"
            out3 = ToolExecutorMixin._execute_tool(fake, "inspect_ui_tree", {"depth": 2}, question="q")
            fake.result = "TOOL-SECRET-SCREEN-2"
            out4 = ToolExecutorMixin._execute_tool(fake, "see_screen", {"screen": 1}, question="q")
            ToolExecutorMixin._execute_tool(fake, "read_file", {"path": "x"}, question="q")
            check(out1 == "TOOL-SECRET-SCREEN-1\nobserver-note-1", out1)
            check(out2 == "TOOL-SECRET-SCREEN-1\nobserver-note-2", out2)
            check(out3 == "TOOL-SECRET-TREE-1\nobserver-note-3", out3)
            check(out4 == "TOOL-SECRET-SCREEN-2\nobserver-note-4", out4)
        t_rows = probes(telemetry.read_events(log_path, root_tools))
        check(len(t_rows) == 4, f"unrelated tool must not emit a probe: {t_rows}")
        check([p["source"] for p in t_rows] == ["see_screen", "see_screen", "inspect_ui_tree", "see_screen"],
              t_rows)
        check([p["added"] for p in t_rows] == [True, False, True, True],
              f"tool addedness must ignore decoration: {[p['added'] for p in t_rows]}")
        check(t_rows[0]["evidence_hash"] == t_rows[1]["evidence_hash"], "same screen must repeat")
        check(t_rows[0]["evidence_hash"] != t_rows[3]["evidence_hash"], "changed screen must add")
        check("TOOL-SECRET-SCREEN" not in log_path.read_text(encoding="utf-8"),
              "raw tool result must never be logged")

        # Streamed model completion boundary: final streamed text is measured once.
        orig_brain["_lat_mark"] = B._lat_mark
        orig_brain["_chat_escape"] = B._chat_escape
        B._lat_mark = lambda *a, **k: None
        B._chat_escape = types.SimpleNamespace(
            request_kwargs=lambda **k: {}, has_call=lambda delta: False, mark=lambda *a, **k: None)

        class FakeStream:
            def __init__(self, text):
                self.chunks = [types.SimpleNamespace(
                    choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content=text))])]

            def __iter__(self):
                return iter(self.chunks)

        class FakeClient:
            def __init__(self, text):
                self.text = text

            def create(self, **kwargs):
                return FakeStream(self.text)

            class _Completions:
                pass

        class FakeChat:
            def __init__(self, text):
                self.completions = FakeClient(text)

        class FakeBrain:
            def __init__(self, text):
                self.client = types.SimpleNamespace(chat=FakeChat(text))

        root_stream = "evidence-stream-root"
        with telemetry.bind_root(root_stream):
            spoken1, spoken2 = [], []
            out_s1 = B.Jarvis._stream_completion(FakeBrain("STREAM-SECRET-A"), [], spoken1.append)
            out_s2 = B.Jarvis._stream_completion(FakeBrain("STREAM-SECRET-A"), [], spoken2.append)
            out_s3 = B.Jarvis._stream_completion(FakeBrain("STREAM-SECRET-B"), [], [].append)
            check(out_s1 == "STREAM-SECRET-A" and out_s2 == "STREAM-SECRET-A" and out_s3 == "STREAM-SECRET-B",
                  "stream result must stay unchanged")
            check(spoken1 == ["STREAM-SECRET-A"] and spoken2 == ["STREAM-SECRET-A"], (spoken1, spoken2))
        s_rows = probes(telemetry.read_events(log_path, root_stream))
        check(len(s_rows) == 3, s_rows)
        check([p["source"] for p in s_rows] == ["chat_stream"] * 3, s_rows)
        check([p["added"] for p in s_rows] == [True, False, True], s_rows)
        check("STREAM-SECRET" not in log_path.read_text(encoding="utf-8"),
              "raw streamed model text must never be logged")

        # Fail-open: telemetry errors never break a tool call or model stream.
        def broken_probe(*args, **kwargs):
            raise RuntimeError("telemetry unavailable")

        orig_probe = telemetry.record_evidence_probe
        telemetry.record_evidence_probe = broken_probe
        try:
            fake.result = "TOOL-SURVIVES-TELEMETRY-FAILURE"
            root_fail = "evidence-fail-open"
            with telemetry.bind_root(root_fail):
                out_fail = ToolExecutorMixin._execute_tool(fake, "see_screen", {}, question="q")
                check(out_fail.startswith("TOOL-SURVIVES-TELEMETRY-FAILURE"), out_fail)
                check(B._note_model_evidence(model_secret, "chat_nonstream") is False,
                      "model probe must fail open to False")
                out_stream = B.Jarvis._stream_completion(FakeBrain("STREAM-FAIL-OPEN"), [], [].append)
                check(out_stream == "STREAM-FAIL-OPEN", out_stream)
            check(probes(telemetry.read_events(log_path, root_fail)) == [],
                  "broken telemetry must not emit partial probes")
        finally:
            telemetry.record_evidence_probe = orig_probe

        print("PASS evidence_addedness_test")
    finally:
        telemetry._path = orig_path
        if observer_mod is not None and orig_observer is not None:
            observer_mod.take_notes = orig_observer
        for attr, value in orig_brain.items():
            setattr(B, attr, value)


if __name__ == "__main__":
    main()
