"""Synthetic isolated understanding + spoken chat stream. No action dispatcher or user history."""
import argparse
import json
import logging
import os
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true", required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--usd", type=float, required=True)
    parser.add_argument("--voice", action="store_true")
    parser.add_argument("--voice-focus", action="store_true")
    parser.add_argument("--voice-style", type=Path)
    parser.add_argument("--voice-tail", type=Path)
    args = parser.parse_args()
    if args.voice_focus and not args.voice:
        parser.error("--voice-focus requires --voice")
    if args.voice_style is not None and not args.voice:
        parser.error("--voice-style requires --voice")
    if args.voice_tail is not None and not args.voice:
        parser.error("--voice-tail requires --voice")
    if args.voice_style is not None and args.voice_focus:
        parser.error("--voice-style and --voice-focus are mutually exclusive")
    if args.voice_tail is not None and args.voice_focus:
        parser.error("--voice-tail and --voice-focus are mutually exclusive")
    if not 0 < args.usd <= .15:
        parser.error("0 < usd <= 0.15")
    voice_style = None
    if args.voice_style is not None:
        voice_style = args.voice_style.read_text(encoding="utf-8-sig").strip()
        if not voice_style:
            parser.error("--voice-style must not be empty")
    voice_tail = None
    if args.voice_tail is not None:
        voice_tail = args.voice_tail.read_text(encoding="utf-8-sig").strip()
        if not voice_tail:
            parser.error("--voice-tail must not be empty")
    cases = json.loads(args.cases.read_text(encoding="utf-8-sig"))
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    args.out = args.out.resolve()
    os.chdir(root)
    with tempfile.TemporaryDirectory(prefix="lucy24-") as tmp, args.out.open("x", encoding="utf-8") as out, ExitStack() as stack:
        stack.callback(logging.shutdown)
        os.environ.update(JARVIS_ALLOWED_PROVIDERS="deploy", JARVIS_DATA_ROOT=tmp,
                          JARVIS_DB_PATH=tmp+"/probe.db", JARVIS_LOG_DIR=tmp+"/logs",
                          JARVIS_PERSONA="config/persona.yaml")
        from tools import replay_bench as bench
        gateway = bench.load_gateway()
        from core import understanding
        from core.brain import Jarvis, _sanitize_history
        from core.turn import effort, lane, lean_context, trail
        from core.understanding.turn_facts import meaning_line
        from soul import persona
        runner = bench.DeployRunner(gateway, args.usd)
        if not gateway.has_keys("deploy"):
            raise SystemExit("Deploy unavailable")
        create = gateway.create

        def bill(response):
            info = bench.usage_cost(getattr(response, "usage", None) or {})
            if not info["input"]:
                raise SystemExit("Missing usage")
            runner.total += info["usd"]

        def metered(purpose="chat", **kw):
            if runner.stopped:
                raise SystemExit("Budget exhausted")
            runner.expected_out = kw["max_tokens"]
            # Include schemas in the preflight guard. Do not let an exhausted guard turn into a retry.
            payload = json.dumps(kw, ensure_ascii=False)
            inp, output = runner.G_price()[:2]
            worst = ((len(payload.encode("utf-8")) + 512) * inp + runner.expected_out * output) / 1_000_000
            if runner.total + worst > runner.max_usd:
                raise SystemExit("Budget exhausted")
            resp = create(purpose, **kw)
            if not kw.get("stream"):
                bill(resp)
                return resp

            def chunks():
                last = None
                for chunk in resp:
                    if getattr(chunk, "usage", None):
                        last = chunk
                    yield chunk
                bill(last)
            return chunks()

        brain = Jarvis.__new__(Jarvis)
        brain.available_tools = []
        brain.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=metered)))
        system_parts = [persona.identity(marks=False)]
        if args.voice:
            voice_mode = voice_style if voice_style is not None else persona.modes().get("voice")
            if voice_mode:
                system_parts.append(str(voice_mode))
        system_parts.append(lean_context.static_text(brain))
        system = "\n".join(system_parts)
        focus_line = ("Sesli sohbet. Şu an sorulanı gündelik dille doğrudan karşıla. "
                      "Yanıt tamamsa dur. Hatanı düzeltirken eski konuşmayı baştan anlatma. "
                      "Ayrıntı istendiğinde gerekçeyi aç.")
        with bench._DeployOnly(gateway), patch.object(gateway, "create", metered):
            for case, turns in enumerate(cases, 1):
                history, rows = [], []
                for user in turns:
                    start = time.perf_counter()
                    reading = understanding.understand(user, pending=[], context={"son_konusma": rows})
                    mid = time.perf_counter()
                    visible = _sanitize_history(history, with_trail=True)
                    messages = [{"role": "system", "content": system}, *visible, {"role": "user", "content": user}]
                    line = meaning_line(reading, lean=True)
                    tail = voice_tail if voice_tail is not None else focus_line if args.voice_focus else None
                    if tail is not None:
                        line = "\n".join(part for part in (line, tail) if part)
                    level = effort.for_turn(reading, tool_lane=False)
                    messages.append(effort.marker(level, line))
                    times = []
                    gate = lane.OpenGate(lambda sentence: times.append(time.perf_counter()))
                    reply = brain._stream_completion(messages, gate)
                    end = time.perf_counter()
                    record = dict(case=case, user=user, reply=reply, spoken=gate.said, hands=gate.hands_requested,
                                  meaning=getattr(reading, "anlam", None),
                                  effort=level, sources=getattr(reading, "ham", {}).get("dayanak"),
                                  understand_s=round(mid-start, 3), first_s=round(times[0]-start, 3) if times else None,
                                  total_s=round(end-start, 3), usd=round(runner.total, 6))
                    print(json.dumps(record, ensure_ascii=False), file=out, flush=True)
                    print(case, record["total_s"], record["usd"], flush=True)
                    history.append({"role": "user", "content": user})
                    rows.append({"kim": "Eray", "soz": user})
                    if reply:
                        history.append({"role": "assistant", "content": reply,
                                        "trail": "" if gate.hands_requested else trail.NO_ACTION})
                        rows.append({"kim": "Lucy", "soz": reply})


if __name__ == "__main__":
    main()
