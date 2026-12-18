#!/usr/bin/env python3
"""Private local voice timeline CLI over Jarvis log files (stdlib only).

Outputs only fixed event names, timestamps, line numbers, numeric metrics, and
allowlisted enums. Raw messages, transcripts, paths and OS errors are never emitted.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

MAX_LINE = 16384
DEFAULT_START = "2026-12-18 02:24"
DEFAULT_END = "2026-12-18 02:48"
SOURCES = ("events", "jarvis", "system")

_TS_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})"
    r"(?::(\d{2})(?:\.(\d{1,6}))?)?$"
)
_SYS_RE = re.compile(
    r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?\]\s+"
    r"\[[A-Za-z]+\]\s+(.*)$"
)
_SYS_BODY_RE = re.compile(r"^(?:\[auto:[^\]]*\]\s+)?\[([^\]]{1,80})\]\s?(.*)$")
_JARVIS_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s*\|\s*[A-Z]+\s*\|\s*"
    r"(?:auto:[^|]*?\s*\|\s*)?(.*?)\s*\|\s?(.*)$"
)

NOTES = frozenset({
    "sessiz tur", "ses kesildi", "ses üretilemedi", "ses gelmedi",
    "cevap sesi gelmedi", "yerini yeni tur aldı",
})
SRCS = frozenset({"voice", "ask", "phone", "status", "test"})
STT_MARKS = (
    "stt_done_at_ms", "stt_endpoint_ms", "stt_transcribe_ms",
    "stt_preview_ms", "stt_preview_start_ms", "stt_start_ms", "stt_end_ms",
)
FIRST_AUDIO = ("first_audio_at_ms", "answer_audio_at_ms")
OTHER_MARKS = (
    "anlam_wait_ms", "anlam_model_done_at_ms", "anlam_done_at_ms",
    "llm_first_chunk_at_ms", "llm_first_token_at_ms", "llm_first_done_at_ms",
    "first_sentence_at_ms", "answer_done_at_ms", "tts_synth_ms", "play_prep_ms",
    "context_build_ms", "turn_plan_ms", "verified_outcome_at_ms",
)
ALLOWED_MARKS = frozenset(STT_MARKS + FIRST_AUDIO + OTHER_MARKS)
SIZES = frozenset({"tiny", "base", "small", "medium", "large", "large-v1",
                   "large-v2", "large-v3", "distil-large-v3"})


def parse_ts(text: str) -> datetime:
    m = _TS_RE.fullmatch(text.strip())
    if not m:
        raise ValueError("bad timestamp")
    y, mo, d, hh, mm, ss, frac = m.groups()
    return datetime(
        int(y), int(mo), int(d), int(hh), int(mm), int(ss or 0),
        int(frac.ljust(6, "0")) if frac else 0,
    )


def parse_bound(text: str, end: bool) -> datetime:
    m = _TS_RE.fullmatch(text.strip())
    if not m:
        raise ValueError("bad bound")
    y, mo, d, hh, mm, ss, frac = m.groups()
    if frac is not None:
        sec, micro = int(ss or 0), int(frac.ljust(6, "0"))
    elif ss is not None:
        sec, micro = int(ss), (999999 if end else 0)
    else:
        sec, micro = (59 if end else 0), (999999 if end else 0)
    return datetime(int(y), int(mo), int(d), int(hh), int(mm), sec, micro)


def fmt_ts(dt: datetime) -> str:
    base = dt.strftime("%Y-%m-%d %H:%M:%S")
    if dt.microsecond:
        if dt.microsecond % 1000 == 0:
            return f"{base}.{dt.microsecond // 1000:03d}"
        return f"{base}.{dt.microsecond:06d}"
    return base


def num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if abs(value) > 1e12:
        return None
    return int(value) if isinstance(value, float) and value.is_integer() else value


def num_text(text: str):
    if len(text) > 20:
        return None
    try:
        return num(float(text) if "." in text else int(text))
    except ValueError:
        return None


def stats(values: list) -> dict:
    s = sorted(values)
    def pct(p):
        return s[min(len(s) - 1, int(round(p * (len(s) - 1))))]
    return {"n": len(s), "min": s[0], "p50": pct(0.5), "p95": pct(0.95), "max": s[-1]}


def new_diag() -> dict:
    return {"status": "present", "lines": 0, "in_window": 0, "out_of_window": 0,
            "malformed": 0, "continuations": 0, "unclassified": 0, "oversized": 0,
            "unknown_fields": 0, "events": 0}


def in_window(dt: datetime, start: datetime, end: datetime) -> bool:
    return start <= dt <= end


def parse_latency(msg: str, diag: dict):
    m = re.match(r"^\[([A-Za-z0-9_-]{1,32})\]\s*(.*)$", msg)
    if not m:
        return None
    src = m.group(1) if m.group(1) in SRCS else "other"
    rest = m.group(2)
    note = None
    pos = rest.rfind(" note=")
    if pos >= 0:
        raw_note = rest[pos + 6:].strip()
        rest = rest[:pos]
        if raw_note not in NOTES:
            diag["unknown_fields"] += 1
        note = raw_note if raw_note in NOTES else "other"
    marks = {}
    for tok in rest.split():
        if "=" not in tok:
            continue
        key, val = tok.split("=", 1)
        if key in ALLOWED_MARKS:
            n = num_text(val)
            if n is not None:
                marks[key] = n
        elif key.endswith("_ms"):
            diag["unknown_fields"] += 1
    if not marks and note is None:
        return None
    data = {"src": src, "marks": marks}
    if note is not None:
        data["note"] = note
    return ("latency_turn", data)


def classify_events(obj: dict, diag: dict):
    kind = obj.get("kind")
    if kind != "stt":
        return None
    known = {"ts", "kind", "auto", "selfcheck", "text", "dropped",
             "avg_logprob", "no_speech", "stt_sec", "audio_sec"}
    diag["unknown_fields"] += len([k for k in obj if k not in known])
    data = {}
    if isinstance(obj.get("dropped"), bool):
        data["dropped"] = obj["dropped"]
    for key in ("stt_sec", "audio_sec"):
        n = num(obj.get(key))
        if n is not None:
            data[key] = n
    return ("stt_event", data)


_TRANSCRIPT_PREFIXES = (
    "[Uyandı] ERAY (SES) >", "ERAY (SESLİ MÜDAHALE) >", "ERAY (TELEFON) >",
    "ERAY (ONAY) >", "ERAY (SES) >", "ERAY (ARA) >", "ERAY >",
    "LUCY (CANLI DURUM) >", "LUCY (CANLI) >", "LUCY (DEVAM) >",
    "LUCY (TEKRAR) >", "LUCY (AKIŞ) >", "LUCY (DURUM) >", "LUCY >",
    "[LUCY]", "[DENETİM]", "[GÖZLEMCİ]", "[ANLAMA]", "[SES]", "[UYKU]",
    "[Mikrofon", "HATA >",
)


def classify_raw(text: str, diag: dict):
    msg = text.strip()
    if msg.startswith("[BARGE-IN]"):
        m = re.fullmatch(r"\[BARGE-IN\] ses kesildi Δ=(\d+(?:\.\d+)?) ms", msg)
        if m:
            n = num_text(m.group(1))
            return ("barge_cut", {"ms": n} if n is not None else {})
        if msg == "[BARGE-IN] kısık söz çalan cümlenin yankısı (ardışık ≥3 kelime); atıldı":
            return ("barge_echo_dropped", {})
        if msg == "[BARGE-IN] kısık söz tetiksiz bitti; Anlama'ya gidiyor":
            return ("barge_hint_ended", {})
        return None
    if msg.startswith("SES UYARISI (Groq) >"):
        m = re.search(r"\bGroq HTTP (\d{3})\b", msg)
        data = {"status": int(m.group(1))} if m else {}
        return ("stt_groq_fallback", data)
    if msg.startswith("SES UYARISI (on_voice_hint) >"):
        return ("voice_hint_hook_error", {})
    if msg.startswith("SES UYARISI (on_speech_start) >"):
        return ("speech_start_hook_error", {})
    if msg.startswith("Ses tanıma hazır (Groq "):
        return ("stt_ready_groq", {})
    m = re.fullmatch(r"Yerel ses tanıma modeli yükleniyor \(([^)]*)\)\.\.\.", msg)
    if m:
        size = m.group(1) if m.group(1) in SIZES else "other"
        return ("stt_local_loading", {"size": size})
    if msg == "Yerel ses tanıma hazır.":
        return ("stt_local_ready", {})
    if msg.startswith("mikrofon cihazı ses vermiyor ("):
        return ("mic_deaf_warning", {})
    if msg == "mikrofon yeniden ses veriyor":
        return ("mic_recovered", {})
    for prefix, event in (
        ("ELEVENLABS SES HATASI (", "tts_elevenlabs_error"),
        ("CARTESIA SES HATASI (", "tts_cartesia_http_error"),
    ):
        if msg.startswith(prefix):
            m = re.match(re.escape(prefix) + r"(\d{3})\) >", msg)
            return (event, {"status": int(m.group(1))} if m else {})
    if msg.startswith("SES HATASI >") or msg.startswith("FISH SES HATASI >") or \
            msg.startswith("SES SENTEZ HATASI >") or msg.startswith("SES ÇÖZME HATASI >"):
        return ("tts_error", {})
    if msg.startswith("SES BILGISI > Cartesia WebSocket kapalı"):
        return ("tts_ws_closed", {})
    m = re.match(r"^\S+#\S+ .*?\(HTTP (\d{3})\)", msg)
    if m:
        return ("llm_http_error", {"status": int(m.group(1))})
    if re.match(r"^[^\s:]+: akış yarıda kesildi \(", msg):
        return ("llm_stream_interrupted", {})
    if re.match(r"^[^\s:]+: .+ akışı başlamadı, sıradaki denenecek$", msg):
        return ("llm_stream_not_started", {})
    if msg.startswith("kaçak döngü sigortası: "):
        return ("llm_fuse_tripped", {})
    if msg.startswith("SERVED MODEL DIFFERS: "):
        return ("llm_model_mismatch", {})
    if msg.startswith(("ERAY", "LUCY", "[LUCY]", "[DENETİM]", "[GÖZLEMCİ]",
                       "[ANLAMA]", "[SES]", "[UYKU]", "[Mikrofon", "HATA >")):
        if any(msg.startswith(p) for p in _TRANSCRIPT_PREFIXES):
            return ("transcript_marker", {})
    return None


def classify_message(module: str, msg: str, diag: dict):
    if module == "latency":
        return parse_latency(msg, diag)
    if module == "listener":
        if msg.startswith("mikrofon cihazı ses vermiyor ("):
            return ("mic_deaf_warning", {})
        if msg == "mikrofon yeniden ses veriyor":
            return ("mic_recovered", {})
        return None
    if module in ("stdout", "stderr", "llm"):
        return classify_raw(msg, diag)
    if module == "REDLINE" or msg.startswith("DELETION executed: "):
        return ("deletion_audited", {})
    if module == "speaker" and msg.startswith("ses çıkışı yeniden açılıyor:"):
        return ("mixer_reopened", {})
    if module == "canli_soz":
        return ("tts_live_excerpt", {})
    if module == "system" and msg.startswith("system.log etkin -> "):
        return ("system_log_enabled", {})
    return None


def parse_system_line(line: str, start: datetime, end: datetime, diag: dict):
    if not line.startswith("["):
        return ("continuation", None, None, None)
    m = _SYS_RE.fullmatch(line)
    if not m:
        return ("malformed", None, None, None)
    try:
        dt = parse_ts(m.group(1))
        if m.group(2):
            dt = dt.replace(microsecond=int(m.group(2).ljust(6, "0")))
    except ValueError:
        return ("malformed", None, None, None)
    if not in_window(dt, start, end):
        return ("out", dt, None, None)
    body = _SYS_BODY_RE.fullmatch(m.group(3))
    if not body:
        return ("malformed", None, None, None)
    ev = classify_message(body.group(1), body.group(2), diag)
    if not ev:
        return ("unclassified", dt, None, None)
    return ("ok", dt, ev[0], ev[1])


def parse_jarvis_line(line: str, start: datetime, end: datetime, diag: dict):
    if not re.match(r"^\d{4}-\d{2}-\d{2}", line):
        return ("continuation", None, None, None)
    m = _JARVIS_RE.fullmatch(line)
    if not m:
        return ("malformed", None, None, None)
    try:
        dt = parse_ts(m.group(1))
    except ValueError:
        return ("malformed", None, None, None)
    if not in_window(dt, start, end):
        return ("out", dt, None, None)
    ev = classify_raw(m.group(3), diag)
    if not ev:
        return ("unclassified", dt, None, None)
    return ("ok", dt, ev[0], ev[1])


def parse_events_line(line: str, start: datetime, end: datetime, diag: dict):
    try:
        obj = json.loads(line)
    except (ValueError, RecursionError):
        return ("malformed", None, None, None)
    if not isinstance(obj, dict):
        return ("malformed", None, None, None)
    ts = obj.get("ts")
    if not isinstance(ts, str):
        return ("malformed", None, None, None)
    try:
        dt = parse_ts(ts)
    except ValueError:
        return ("malformed", None, None, None)
    if not in_window(dt, start, end):
        return ("out", dt, None, None)
    ev = classify_events(obj, diag)
    if not ev:
        return ("unclassified", dt, None, None)
    return ("ok", dt, ev[0], ev[1])


def category(event: str) -> str:
    if event.startswith("stt_") or event.startswith("mic_"):
        return "stt"
    if event.startswith("tts_"):
        return "tts"
    if event.startswith("barge_") or event.endswith("_hook_error"):
        return "barge"
    if event == "latency_turn":
        return "latency"
    if event.startswith("llm_"):
        return "llm"
    if event == "transcript_marker":
        return "transcript"
    if event == "deletion_audited":
        return "deletion"
    return "other"


def scan(source: str, path: Path, start: datetime, end: datetime):
    diag = new_diag()
    events = []
    parser = {"events": parse_events_line, "jarvis": parse_jarvis_line,
              "system": parse_system_line}[source]
    try:
        if not path.exists():
            diag["status"] = "missing"
            return events, diag
    except OSError:
        diag["status"] = "unreadable"
        return events, diag
    try:
        handle = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        diag["status"] = "unreadable"
        return events, diag
    try:
        with handle:
            for lineno, raw in enumerate(handle, 1):
                diag["lines"] += 1
                line = raw.rstrip("\r\n")
                if not line:
                    continue
                if len(line) > MAX_LINE:
                    diag["oversized"] += 1
                    line = line[:MAX_LINE]
                status, dt, event, data = parser(line, start, end, diag)
                if status == "ok":
                    diag["in_window"] += 1
                    events.append({"ts": fmt_ts(dt), "source": source,
                                   "line": lineno, "event": event,
                                   "category": category(event), "data": data,
                                   "_dt": dt})
                elif status == "out":
                    diag["out_of_window"] += 1
                elif status == "malformed":
                    diag["malformed"] += 1
                elif status == "unclassified":
                    diag["unclassified"] += 1
                elif status == "continuation":
                    diag["continuations"] += 1
    except OSError:
        diag["status"] = "unreadable"
    diag["events"] = len(events)
    return events, diag


def key_of(ev: dict) -> str:
    return ev["event"] + "\0" + json.dumps(
        ev["data"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def dedupe(all_events: list, diags: dict):
    system = [e for e in all_events if e["source"] == "system"]
    jarvis = [e for e in all_events if e["source"] == "jarvis"]
    for event in ("llm_model_mismatch", "llm_fuse_tripped"):
        kept = []
        same_dropped = 0
        for s in (e for e in system if e["event"] == event):
            prev = kept[-1] if kept else None
            if prev and prev["data"] == s["data"] and \
                    abs((s["_dt"] - prev["_dt"]).total_seconds()) <= 1.0:
                s["_drop"] = True
                same_dropped += 1
            else:
                kept.append(s)
        diags["system"]["same_source_duplicates"] = \
            diags["system"].get("same_source_duplicates", 0) + same_dropped
    by_key = defaultdict(list)
    for s in system:
        if s.get("_drop"):
            continue
        by_key[key_of(s)].append(s)
    used = set()
    mirror_dropped = 0
    for j in jarvis:
        best = None
        for s in by_key.get(key_of(j), ()):
            if id(s) in used:
                continue
            delta = abs((s["_dt"] - j["_dt"]).total_seconds())
            if delta <= 1.0 and (best is None or delta < best[0]):
                best = (delta, s)
        if best is not None:
            used.add(id(best[1]))
            j["_drop"] = True
            mirror_dropped += 1
    diags["jarvis"]["mirror_duplicates"] = mirror_dropped
    kept_events = [e for e in all_events if not e.get("_drop")]
    order = {"events": 0, "jarvis": 1, "system": 2}
    kept_events.sort(key=lambda e: (e["_dt"], order[e["source"]], e["line"]))
    return kept_events


def build_report(start, end, events, diags, files_status):
    lat_by_mark = defaultdict(list)
    lat_by_src = defaultdict(list)
    notes = Counter()
    src_counts = Counter()
    minutes = defaultdict(lambda: {"total": 0, "by_category": Counter()})
    by_event = Counter(e["event"] for e in events)
    by_category = Counter(e["category"] for e in events)
    for e in events:
        minute = e["_dt"].strftime("%Y-%m-%d %H:%M")
        minutes[minute]["total"] += 1
        minutes[minute]["by_category"][e["category"]] += 1
        if e["event"] == "latency_turn":
            src = e["data"].get("src", "other")
            src_counts[src] += 1
            if "note" in e["data"]:
                notes[e["data"]["note"]] += 1
            for k, v in e["data"].get("marks", {}).items():
                lat_by_mark[k].append(v)
                lat_by_src[src].append((k, v))
    def marks_stats(names):
        return {k: stats(lat_by_mark[k]) for k in names if lat_by_mark.get(k)}
    stt = {
        "events": by_event.get("stt_event", 0),
        "dropped_true": sum(1 for e in events if e["event"] == "stt_event"
                            and e["data"].get("dropped") is True),
        "dropped_false": sum(1 for e in events if e["event"] == "stt_event"
                             and e["data"].get("dropped") is False),
        "dropped_missing": sum(1 for e in events if e["event"] == "stt_event"
                               and "dropped" not in e["data"]),
        "groq_fallback": by_event.get("stt_groq_fallback", 0),
        "ready_groq": by_event.get("stt_ready_groq", 0),
        "local_loading": by_event.get("stt_local_loading", 0),
        "local_sizes": dict(sorted(Counter(
            e["data"].get("size", "other") for e in events
            if e["event"] == "stt_local_loading").items())),
        "local_ready": by_event.get("stt_local_ready", 0),
        "mic_deaf_warning": by_event.get("mic_deaf_warning", 0),
        "mic_recovered": by_event.get("mic_recovered", 0),
    }
    def status_429(event_name):
        return sum(1 for e in events if e["event"] == event_name
                   and e["data"].get("status") == 429)
    rate_429 = {
        "stt_groq": status_429("stt_groq_fallback"),
        "tts_elevenlabs": status_429("tts_elevenlabs_error"),
        "tts_cartesia": status_429("tts_cartesia_http_error"),
        "llm": status_429("llm_http_error"),
    }
    rate_429["total"] = sum(rate_429.values())
    interruptions = {
        "barge_cut": by_event.get("barge_cut", 0),
        "barge_echo_dropped": by_event.get("barge_echo_dropped", 0),
        "barge_hint_ended": by_event.get("barge_hint_ended", 0),
        "voice_hint_hook_error": by_event.get("voice_hint_hook_error", 0),
        "speech_start_hook_error": by_event.get("speech_start_hook_error", 0),
        "llm_stream_interrupted": by_event.get("llm_stream_interrupted", 0),
        "notes": dict(sorted(notes.items())),
    }
    report = {
        "window": {"start": fmt_ts(start), "end": fmt_ts(end),
                   "timezone": "local wall clock (naive)"},
        "files": files_status,
        "events": [{k: v for k, v in e.items() if not k.startswith("_")}
                   for e in events],
        "minutes": {m: {"total": v["total"],
                        "by_category": dict(sorted(v["by_category"].items()))}
                    for m, v in sorted(minutes.items())},
        "latency": {
            "turns": by_event.get("latency_turn", 0),
            "sources": dict(sorted(src_counts.items())),
            "stt_marks": marks_stats(STT_MARKS),
            "first_audio_marks": marks_stats(FIRST_AUDIO),
            "all_marks": marks_stats(ALLOWED_MARKS),
            "notes": dict(sorted(notes.items())),
        },
        "summary": {
            "total": len(events),
            "by_event": dict(sorted(by_event.items())),
            "by_category": dict(sorted(by_category.items())),
            "stt": stt,
            "http_429": rate_429,
            "interruptions": interruptions,
        },
        "diagnostics": {
            "files": diags,
            "notes": [
                "Only current log files are read (rotated backups are excluded).",
                "Local wall-clock timestamps; line numbers are 1-based.",
                "Nearest-index percentiles (p*(n-1), rounded).",
                "Mirrored jarvis/system duplicates within 1s are collapsed to system.",
            ],
        },
    }
    return report


def render_human(report: dict) -> str:
    out = [
        f"Window: {report['window']['start']} .. {report['window']['end']} (local wall clock)",
        "Files: " + ", ".join(f"{k}={v}" for k, v in report["files"].items()),
        "",
        "Timeline:",
    ]
    for e in report["events"]:
        data = json.dumps(e["data"], ensure_ascii=False, sort_keys=True)
        out.append(f"  {e['ts']} | {e['source']}:{e['line']} | {e['event']} | {data}")
    s = report["summary"]
    out.extend([
        "",
        f"Total events: {s['total']}",
        "By category: " + (", ".join(f"{k}={v}" for k, v in s["by_category"].items()) or "none"),
        "By event: " + (", ".join(f"{k}={v}" for k, v in s["by_event"].items()) or "none"),
        "",
        "STT: " + ", ".join(f"{k}={v}" for k, v in s["stt"].items()),
        "HTTP 429: " + ", ".join(f"{k}={v}" for k, v in s["http_429"].items()),
        "Interruptions: " + ", ".join(
            f"{k}={v}" for k, v in s["interruptions"].items() if k != "notes"),
        "Latency notes: " + (", ".join(
            f"{k}={v}" for k, v in s["interruptions"]["notes"].items()) or "none"),
        "",
        "Latency (nearest-index percentiles):",
    ])
    lat = report["latency"]
    out.append(f"  turns={lat['turns']} sources={lat['sources']}")
    for section in ("stt_marks", "first_audio_marks"):
        for key, st in lat[section].items():
            out.append(
                f"  {key}: n={st['n']} min={st['min']} p50={st['p50']} "
                f"p95={st['p95']} max={st['max']}")
    out.extend(["", "Diagnostics:"])
    for source in SOURCES:
        d = report["diagnostics"]["files"][source]
        counters = ", ".join(f"{k}={v}" for k, v in d.items() if k != "status")
        out.append(f"  {source}: {d['status']} ({counters})")
    for note in report["diagnostics"]["notes"]:
        out.append(f"  note: {note}")
    return "\n".join(out)


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("invalid arguments")


def main(argv=None) -> int:
    parser = SafeParser(
        prog="voice_timeline.py",
        description="Privacy-preserving STT/TTS timeline over local Jarvis logs (stdlib only).",
    )
    parser.add_argument("--logs-dir", default=None,
                        help="Directory containing events.jsonl, jarvis.log, system.log.")
    parser.add_argument("--events", default=None, help="Override events.jsonl path.")
    parser.add_argument("--jarvis", default=None, help="Override jarvis.log path.")
    parser.add_argument("--system", default=None, help="Override system.log path.")
    parser.add_argument("--start", default=DEFAULT_START,
                        help=f"Inclusive local start (default: {DEFAULT_START}).")
    parser.add_argument("--end", default=DEFAULT_END,
                        help=f"Inclusive local end (default: {DEFAULT_END}).")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    try:
        args = parser.parse_args(argv)
        start = parse_bound(args.start, False)
        end = parse_bound(args.end, True)
        if start > end:
            raise ValueError("bad window")
    except (ValueError, SystemExit) as exc:
        if isinstance(exc, SystemExit):
            return int(exc.code or 0)
        print("error: invalid arguments", file=sys.stderr)
        return 2
    base = Path(args.logs_dir) if args.logs_dir else Path(__file__).resolve().parents[1] / "logs"
    paths = {
        "events": Path(args.events) if args.events else base / "events.jsonl",
        "jarvis": Path(args.jarvis) if args.jarvis else base / "jarvis.log",
        "system": Path(args.system) if args.system else base / "system.log",
    }
    diags = {}
    all_events = []
    for source in SOURCES:
        events, diag = scan(source, paths[source], start, end)
        all_events.extend(events)
        diags[source] = diag
    kept = dedupe(all_events, diags)
    status = {source: diags[source]["status"] for source in SOURCES}
    report = build_report(start, end, kept, diags, status)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_human(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
