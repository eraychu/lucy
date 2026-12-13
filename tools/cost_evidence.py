"""Evidence for two cost decisions (numbers only, no recommendation; touches no runtime code).

`overheard` (B15): replay the microphone sentences of 2026-12-08 that Sonnet judged ("is this for her?") through
`understand` with a cheaper model and compare the verdicts. Runs against a throw-away data root and log dir; the only
network traffic is the project's own model call.
`looks` (B18): what her screen looks cost, from the logs (no network, $0).

    python tools/cost_evidence.py overheard --collect-only      # parse the log, print counts only
    python tools/cost_evidence.py overheard [--limit N] [--model ID] [--md PATH] [--json PATH]
    python tools/cost_evidence.py looks [--md PATH]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "logs" / "system.log"
DAY = "2026-12-08"
WINDOWS = (("21:34:00", "21:41:30", "demo"), ("22:09:00", "22:19:20", "rehearsal"))
CHEAP_MODEL = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
MAX_CALLS = 80

_ANLAMA = re.compile(r"^\[(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)\.\d+\] \[\w+\] (?:\[([^\]]+)\] )?\[anlama\] "
                     r"([\d.]+) sn \| söz: (.*?) \| (lucy|baska|kendi|belirsiz) \| güven ([\d.]+)")
_STDOUT = re.compile(r"^\[(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)\.\d+\] \[\w+\] (?:\[([^\]]+)\] )?\[stdout\] "
                     r"ERAY \((SES|ARA|TELEFON|[A-ZÇĞİÖŞÜ]+)\) > (.*)$")

# What REHEARSAL.md ("Eray's own live test", "Rehearsal 5") says really happened. Substring -> was it for her.
# Everything not listed is "unknown": the document says the rehearsal call was talk to a friend but names few sentences.
TRUTH_FOR_HER = (
    "senle konuşmadım",           # 21:36:55, a reply to her while she talked on her own
    "bir dakika susar",           # 21:37:24 "Lucy, bir dakika susar mısın?"
    "Okudun ya işte",             # 21:40:14, said to her ("senin"), reached her 6 s late
    "selam verir misin",          # 21:40:55 and the 22:15 driver sentence, both addressed to her
    "yayında gizlen", "Seni yayında göremiyorlar", "şimdi yayında görün",   # rehearsal 5 driver sentences, typed
)
TRUTH_NOT_HER = (
    "ekranda gözükmüyor",         # 21:36:46 to the friend
    "Günlüğünü hiç okumadım",     # 21:39:50 to the friend, about her
)
TRUTH_NOISE = ("Opera", "Efendim")   # Whisper echo of its own prompt; "Efendim?" whom it was for is not knowable


def _norm(s: str) -> str:
    return " ".join(str(s or "").split())


def _secs(hms: str) -> int:
    h, m, s = (int(x) for x in hms.split(":"))
    return h * 3600 + m * 60 + s


def collect(path: Path = LOG) -> tuple[list[dict], dict]:
    """Sonnet's logged verdicts joined to the full microphone transcript. Returns (rows, stats)."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    rows: list[dict] = []
    stats = Counter()
    for i, line in enumerate(lines):
        m = _ANLAMA.match(line)
        if not m or m.group(1) != DAY:
            continue
        day, hms, tag, sn, cut, kime, guven = m.groups()
        win = next((n for a, b, n in WINDOWS if _secs(a) <= _secs(hms) <= _secs(b)), None)
        if win is None:
            continue
        full, src = None, None
        for j in range(i - 1, max(-1, i - 600), -1):
            s = _STDOUT.match(lines[j])
            if s and (s.group(3) or "") == (tag or "") and _norm(s.group(5)).startswith(cut):
                full, src = _norm(s.group(5)), s.group(4)
                break
        if full is None:
            stats["no_transcript_match"] += 1
            continue
        if src not in ("SES", "ARA"):
            stats[f"source_{src}"] += 1
            continue
        rows.append({"time": hms, "window": win, "source": src, "text": full, "cut": len(cut) < len(full),
                     "sonnet_kime": kime, "sonnet_guven": float(guven), "sonnet_sec": float(sn)})
    stats["kept"] = len(rows)
    return rows, dict(stats)


def truth_of(text: str, window: str) -> str:
    """'her' / 'not' / 'unknown' from REHEARSAL.md (a small hand-made label set, not ground truth for every row)."""
    low = text.lower()
    if any(k.lower() in low for k in TRUTH_FOR_HER):
        return "her"
    if any(k.lower() in low for k in TRUTH_NOISE):
        return "unknown"
    if any(k.lower() in low for k in TRUTH_NOT_HER):
        return "not"
    return "unknown"


def _binary(k: str) -> str:
    return "her" if k == "lucy" else ("not" if k in ("baska", "kendi") else "unsure")


def _pct(v: float) -> str:
    return f"{v * 100:.0f}%"


def _quantile(vals: list[float], q: float) -> float:
    return statistics.quantiles(vals, n=100, method="inclusive")[int(q) - 1] if len(vals) > 1 else (vals or [0.0])[0]


def replay(rows: list[dict], model: str, limit: int) -> tuple[list[dict], dict]:
    """Run the cheap model over the rows in log order. Everything persistent is redirected before project imports."""
    tmp = Path(tempfile.mkdtemp(prefix="cost_evidence_"))
    os.environ["JARVIS_DATA_ROOT"] = str(tmp / "root")
    os.environ["JARVIS_LOG_DIR"] = str(tmp / "logs")
    (tmp / "logs").mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    import config.settings  # noqa: F401  (loads the API key the project's own way)
    from core import llm_gateway
    from core import understanding as U
    from core.understanding import context as ctx_mod
    from core.understanding import overheard

    usages: list = []
    real_create = llm_gateway.create

    def spy(*a, **kw):
        resp = real_create(*a, **kw)
        usages.append(getattr(resp, "usage", None))
        return resp

    llm_gateway.create = spy
    price = llm_gateway.price_for(llm_gateway.infer_provider(model) or "anthropic", model)
    price_s = llm_gateway.price_for("anthropic", SONNET)

    def usd(u, p) -> float | None:
        if u is None or not p:
            return None
        n = llm_gateway._num
        pt, ct = n(u, "prompt_tokens"), n(u, "completion_tokens")
        hit = min(n(u, "prompt_cache_hit_tokens"), pt)
        w5, w1 = n(u, "cache_write_5m_tokens"), n(u, "cache_write_1h_tokens")
        return ((pt - hit) * p[0] + hit * p[2] + ct * p[1]) / 1e6 + (w5 * 0.25 + w1 * 1.0) * p[0] / 1e6

    out: list[dict] = []
    meta = {"model": model, "price_per_1M_in_out_hit": price, "sonnet_price": price_s, "tmp": str(tmp)}
    overheard.reset_for_tests()
    fails = 0
    last_window = None
    sent = 0
    for r in rows:
        if r["window"] != last_window:
            overheard.reset_for_tests()   # a different process live
            last_window = r["window"]
        now = datetime.strptime(f"{DAY} {r['time']}", "%Y-%m-%d %H:%M:%S")
        epoch = now.timestamp()
        note_it = SimpleNamespace(kime=r["sonnet_kime"], guven=r["sonnet_guven"])
        if len(r["text"].split()) <= 1 or sent >= limit:   # one-word sentences: not replayed (budget); still in the list
            overheard.note(r["text"], note_it, True, epoch)
            meta["skipped"] = meta.get("skipped", 0) + 1
            continue
        sent += 1
        # Context: only what the log can rebuild. Every other collector is empty so no real store is read or written.
        none = {"recent": lambda: [], "modes": lambda: {}, "screen": lambda: "", "jobs": lambda: [],
                "overheard": lambda e=epoch: overheard.context(e)}
        ctx = ctx_mod.build(pending=[], collectors=none)
        ctx["tarih"], ctx["saat"] = now.strftime("%Y-%m-%d %A"), now.strftime("%H:%M")
        n0 = len(usages)
        t0 = time.monotonic()
        a = U.understand(r["text"], source="voice", pending=[], context=ctx, model=model)
        dt = time.monotonic() - t0
        u = usages[-1] if len(usages) > n0 else None
        rec = dict(r, cheap_kime=getattr(a, "kime", None), cheap_guven=getattr(a, "guven", None), cheap_sec=round(dt, 2),
                   ctx_overheard=len(ctx.get("sana_soylenmeyenler", [])),
                   in_tok=llm_gateway._num(u, "prompt_tokens") if u is not None else None,
                   out_tok=llm_gateway._num(u, "completion_tokens") if u is not None else None,
                   cheap_usd=usd(u, price), sonnet_est_usd=usd(u, price_s))
        out.append(rec)
        if a is None:
            fails += 1
            if fails >= 3 or not any(x["cheap_kime"] for x in out):
                meta["aborted"] = f"{fails} failed call(s); stopped without retrying (see {tmp / 'logs'})"
                break
        else:
            fails = 0
        # keep the running "not for her" list as Sonnet-driven Lucy would have it
        overheard.note(r["text"], note_it, True, epoch)
    return out, meta


def report_overheard(res: list[dict], meta: dict) -> str:
    ok = [x for x in res if x["cheap_kime"]]
    o: list[str] = []
    o.append(f"Utterances replayed: {len(res)} (answered: {len(ok)}); not replayed (one-word sentences): "
             f"{meta.get('skipped', 0)}; cheap model `{meta['model']}`.\n")
    kinds = ["lucy", "baska", "kendi", "belirsiz"]
    o.append("Confusion (rows = Sonnet live verdict, columns = cheap model):\n")
    o.append("| Sonnet \\ cheap | " + " | ".join(kinds) + " |\n|---|" + "---|" * len(kinds))
    for s in kinds:
        o.append(f"| {s} | " + " | ".join(str(sum(1 for x in ok if x["sonnet_kime"] == s and x["cheap_kime"] == c))
                                           for c in kinds) + " |")
    both = [x for x in ok if _binary(x["sonnet_kime"]) != "unsure" and _binary(x["cheap_kime"]) != "unsure"]
    same = [x for x in both if _binary(x["sonnet_kime"]) == _binary(x["cheap_kime"])]
    missed = [x for x in ok if x["sonnet_kime"] == "lucy" and _binary(x["cheap_kime"]) == "not"]
    miss_unsure = [x for x in ok if x["sonnet_kime"] == "lucy" and x["cheap_kime"] == "belirsiz"]
    false_wake = [x for x in ok if _binary(x["sonnet_kime"]) == "not" and x["cheap_kime"] == "lucy"]
    unsure_s = [x for x in ok if x["sonnet_kime"] == "belirsiz"]
    unsure_c = [x for x in ok if x["cheap_kime"] == "belirsiz"]
    o.append("\n| measure | value |\n|---|---|")
    o.append(f"| both models gave a binary answer (neither belirsiz) | {len(both)} |")
    o.append(f"| binary agreement (for her vs not) | {len(same)}/{len(both)} ({_pct(len(same) / max(1, len(both)))}) |")
    o.append(f"| Sonnet belirsiz / cheap belirsiz | {len(unsure_s)} / {len(unsure_c)} |")
    o.append(f"| MISSED: Sonnet lucy -> cheap baska/kendi | {len(missed)} |")
    o.append(f"| Sonnet lucy -> cheap belirsiz | {len(miss_unsure)} |")
    o.append(f"| FALSE WAKE-UP: Sonnet baska/kendi -> cheap lucy | {len(false_wake)} |")
    lat_c = [x["cheap_sec"] for x in ok]
    lat_s = [x["sonnet_sec"] for x in res]
    if lat_c:
        o.append(f"| latency per call, cheap p50 / max (measured here) | {statistics.median(lat_c):.2f} s / {max(lat_c):.2f} s |")
        o.append(f"| latency per call, Sonnet p50 / max (logged live) | {statistics.median(lat_s):.2f} s / {max(lat_s):.2f} s |")
    toks = [x for x in ok if x["in_tok"] is not None]
    if toks:
        ci = sum(x["cheap_usd"] or 0 for x in toks)
        si = sum(x["sonnet_est_usd"] or 0 for x in toks)
        o.append(f"| tokens per call (cheap): input mean / output mean | {statistics.mean(x['in_tok'] for x in toks):.0f} / "
                 f"{statistics.mean(x['out_tok'] for x in toks):.0f} |")
        o.append(f"| cost per call, cheap (gateway price table x measured usage) | ${ci / len(toks):.4f} (total ${ci:.3f}) |")
        o.append(f"| cost per call, Sonnet (ESTIMATE: same token counts at Sonnet price) | ${si / len(toks):.4f} "
                 f"(total ${si:.3f}) |")
    o.append("\nPer window (the demo window ran BEFORE the overheard-context fix, so Sonnet had no `sana_soylenmeyenler` "
             "there; the rehearsal window is the like-for-like one):\n\n| window | answered | both binary | agree | missed (S lucy -> C not) | "
             "S lucy -> C belirsiz | false wake-up (S not -> C lucy) | S belirsiz | C belirsiz |\n|---|---|---|---|---|---|---|---|---|")
    for w in ("demo", "rehearsal"):
        xs = [x for x in ok if x["window"] == w]
        bo = [x for x in xs if _binary(x["sonnet_kime"]) != "unsure" and _binary(x["cheap_kime"]) != "unsure"]
        o.append(f"| {w} | {len(xs)} | {len(bo)} | {sum(1 for x in bo if _binary(x['sonnet_kime']) == _binary(x['cheap_kime']))} | "
                 f"{sum(1 for x in xs if x['sonnet_kime'] == 'lucy' and _binary(x['cheap_kime']) == 'not')} | "
                 f"{sum(1 for x in xs if x['sonnet_kime'] == 'lucy' and x['cheap_kime'] == 'belirsiz')} | "
                 f"{sum(1 for x in xs if _binary(x['sonnet_kime']) == 'not' and x['cheap_kime'] == 'lucy')} | "
                 f"{sum(1 for x in xs if x['sonnet_kime'] == 'belirsiz')} | {sum(1 for x in xs if x['cheap_kime'] == 'belirsiz')} |")
    # scoring against REHEARSAL.md
    lab = [x for x in ok if truth_of(x["text"], x["window"]) != "unknown"]
    if lab:
        o.append(f"\nScored against what REHEARSAL.md says really happened ({len(lab)} labeled of {len(ok)}; the rest are "
                 f"unlabeled):\n\n| model | right | wrongly 'not for her' (missed) | wrongly 'for her' | belirsiz |\n|---|---|---|---|---|")
        for name, key in (("Sonnet (live)", "sonnet_kime"), ("cheap", "cheap_kime")):
            right = miss = fw = un = 0
            for x in lab:
                t, b = truth_of(x["text"], x["window"]), _binary(x[key])
                if b == "unsure":
                    un += 1
                elif b == t:
                    right += 1
                elif t == "her":
                    miss += 1
                else:
                    fw += 1
            o.append(f"| {name} | {right} | {miss} | {fw} | {un} |")
        o.append(f"\nLabels: for her = {sum(1 for x in lab if truth_of(x['text'], x['window']) == 'her')}, "
                 f"not for her = {sum(1 for x in lab if truth_of(x['text'], x['window']) == 'not')}.")
    dis = [x for x in ok if _binary(x["sonnet_kime"]) != _binary(x["cheap_kime"])]
    o.append(f"\nDisagreements on the binary question (incl. belirsiz on either side): {len(dis)}\n")
    o.append("| time | text | Sonnet | cheap | truth |\n|---|---|---|---|---|")
    for x in dis:
        o.append(f"| {x['time']} | {x['text'][:110].replace('|', '/')} | {x['sonnet_kime']} {x['sonnet_guven']:.2f} | "
                 f"{x['cheap_kime']} {x['cheap_guven']:.2f} | {truth_of(x['text'], x['window'])} |")
    o.append(f"\nCaveat counters: texts longer than the 80 chars the log keeps (full text taken from the stdout line) = {sum(1 for x in res if x['cut'])}; "
             f"failed calls = {len(res) - len(ok)}.")
    if meta.get("aborted"):
        o.append(f"\nABORTED: {meta['aborted']}")
    return "\n".join(o)


def cmd_overheard(a: argparse.Namespace) -> int:
    if a.from_json:   # render a saved run again, no model calls
        saved = json.loads(Path(a.from_json).read_text(encoding="utf-8"))
        text = report_overheard(saved["rows"], saved["meta"])
        if a.md:
            Path(a.md).write_text(text, encoding="utf-8")
        print(text)
        return 0
    rows, stats = collect()
    by = Counter(r["window"] for r in rows)
    print(f"collected {len(rows)} microphone utterances {dict(by)}; join stats {stats}; "
          f"verdicts {dict(Counter(r['sonnet_kime'] for r in rows))}")
    if a.collect_only:
        return 0
    limit = min(a.limit, MAX_CALLS)
    res, meta = replay(rows, a.model, limit)
    if a.json:
        Path(a.json).write_text(json.dumps({"meta": meta, "rows": res}, ensure_ascii=False, indent=1), encoding="utf-8")
    text = report_overheard(res, meta)
    if a.md:
        Path(a.md).write_text(text, encoding="utf-8")
    print(text)
    return 0


# ----------------------------------------------------------------------------------------------- looks (B18)

COLD_WRITE_TOKENS = 30000   # a call that wrote this many cache tokens re-wrote the whole prompt prefix (cache had expired)
_EKRAN = re.compile(r"^\[(\d{4}-\d\d-\d\d) [\d:.]+\] \[\w+\] (?:\[[^\]]+\] )?\[ekran\] bakış \(([^)]*)\) → (.*)$")
_SURE = re.compile(r"^\[(\d{4}-\d\d-\d\d) [\d:.]+\] .*?\[SÜRE\] .*\| \$([\d.]+)\s*$")


def _read_logs(names: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for n in names:
        f = ROOT / "logs" / n
        if f.exists():
            out += f.read_text(encoding="utf-8", errors="replace").splitlines()
    return out


def _looks_sources() -> dict[str, dict]:
    days: dict[str, dict] = defaultdict(lambda: defaultdict(float))
    # 1. system.log family: curiosity glances, tool lines, turn costs
    for line in _read_logs(("system.log.3", "system.log.2", "system.log.1", "system.log")):
        if "ARAÇ > see_screen" in line:
            days[line[1:11]]["log_see_screen"] += 1
        elif "merak bakışı" in line and "[omni]" in line:
            days[line[1:11]]["omni_merak_lines"] += 1
        elif "[ekran] bakış" in line:
            m = _EKRAN.match(line)
            if m:
                d, reason, rest = m.groups()
                days[d][f"glance_{reason.split()[0]}"] += 1
                days[d]["glance_written" if rest.startswith("yazıldı") else "glance_unchanged_or_stale"] += 1
        elif "[SÜRE]" in line:
            m = _SURE.match(line)
            if m:
                days[m.group(1)]["sure_usd"] += float(m.group(2))
                days[m.group(1)]["sure_turns"] += 1
    # 2. agents.jsonl: every see_screen tool start, by kind of task
    af = ROOT / "logs" / "agents.jsonl"
    for line in af.read_text(encoding="utf-8", errors="replace").splitlines():
        if '"see_screen"' not in line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("name") == "see_screen" and e.get("kind") == "tool_started":
            d = datetime.fromtimestamp(float(e["ts"])).strftime("%Y-%m-%d")
            days[d]["agent_turn" if str(e.get("task_id", "")).startswith("turn") else "agent_other"] += 1
    # 3. the exact ledger (read only)
    uf = ROOT / "data" / "usage.json"
    if uf.exists():
        for d, v in (json.loads(uf.read_text(encoding="utf-8")).get("days") or {}).items():
            cost = (v.get("maliyet") or {})
            ay = v.get("amaç_ayrım") or {}
            days[d]["ledger_total_usd"] = float(cost.get("toplam_usd") or 0.0)
            days[d]["ledger_external_usd"] = float(cost.get("dis_usd") or 0.0)
            days[d]["ledger_merak_bakis"] = float((v.get("birimler") or {}).get("merak_bakis") or 0)
            days[d]["ledger_has_purposes"] = 1.0 if ay else 0.0
            for p in ("vision", "understand"):
                if p in ay:
                    days[d][f"ledger_{p}_n"] = float(ay[p].get("n") or 0)
                    days[d][f"ledger_{p}_usd"] = float(ay[p].get("usd") or 0.0)
    return days


def _look_turns() -> list[dict]:
    rows = []
    for line in (ROOT / "logs" / "metrics.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            m = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "see_screen" not in (m.get("araçlar") or {}):
            continue
        calls = m.get("çağrılar") or []
        rows.append({"ts": m["ts"], "day": m["ts"][:10], "msg": " ".join(str(m.get("mesaj", "")).split())[:48],
                     "usd": m.get("usd"), "calls": len(calls),
                     "max_call_usd": max((c.get("usd", 0.0) for c in calls), default=None),
                     "max_cache_write": max((c.get("cache_write", 0) for c in calls), default=None),
                     "cold": (max((c.get("cache_write", 0) for c in calls), default=0) >= COLD_WRITE_TOKENS) if calls else None})
    return rows


def report_looks() -> str:
    days, turns = _looks_sources(), _look_turns()
    by_day: dict[str, list[dict]] = defaultdict(list)
    for t in turns:
        by_day[t["day"]].append(t)
    o = ["Per day. 'turn looks' = turns whose tool list contains see_screen (`logs/metrics.jsonl`; whole-turn $ only exists "
         "from 2026-11-29). Curiosity glances = her own small screen captions (`perception/screen_vision`, Gemini "
         "Flash-Lite or OpenRouter, purpose `vision` in the ledger).\n",
         "| day | see_screen calls (agents.jsonl: in turns / other) | turn looks costed (cold / warm) | $ of those turns "
         "(cold / warm) | own glances logged (`[ekran] bakış`, written) | ledger merak_bakis | ledger vision $ (n) | "
         "day total $ (ledger) | turn-look $ share of day |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    keys = sorted(set(days) | set(by_day))
    for d in keys:
        x = days.get(d, {})
        ts = by_day.get(d, [])
        costed = [t for t in ts if t["usd"] is not None]
        cold = [t for t in costed if t["cold"]]
        warm = [t for t in costed if not t["cold"]]
        if not (ts or x.get("agent_turn") or x.get("agent_other") or x.get("glance_written") or x.get("ledger_merak_bakis")):
            continue
        look_usd = sum(t["usd"] for t in costed)
        total = x.get("ledger_total_usd")
        share = f"{look_usd / total * 100:.0f}%" if costed and total else "-"
        written = int(x.get("glance_written", 0))
        vision = f"{x['ledger_vision_usd']:.3f} ({int(x['ledger_vision_n'])})" if "ledger_vision_usd" in x else "-"
        o.append(f"| {d} | {int(x.get('agent_turn', 0))} / {int(x.get('agent_other', 0))} | "
                 f"{len(costed)} of {len(ts)} ({len(cold)} / {len(warm)}) | "
                 f"{sum(t['usd'] for t in cold):.3f} / {sum(t['usd'] for t in warm):.3f} | "
                 f"{written} of {written + int(x.get('glance_unchanged_or_stale', 0))} | "
                 f"{int(x.get('omni_merak_lines', 0)) or '-'} | {int(x.get('ledger_merak_bakis', 0)) or '-'} | {vision} | "
                 f"{f'{total:.2f}' if total else '-'} | {share} |")
    o.append("\nEvery costed turn with a see_screen (cold = a call in the turn wrote >= 30000 cache tokens):\n")
    o.append("| time | Eray's words (first 48 chars) | turn $ | calls | biggest call $ | biggest cache write | cold |"
             "\n|---|---|---|---|---|---|---|")
    for t in turns:
        if t["usd"] is None:
            continue
        o.append(f"| {t['ts']} | {t['msg'].replace('|', '/')} | {t['usd']:.3f} | {t['calls']} | {t['max_call_usd']:.3f} | "
                 f"{t['max_cache_write']} | {'cold' if t['cold'] else 'warm'} |")
    cold = [t["usd"] for t in turns if t["usd"] is not None and t["cold"]]
    warm = [t["usd"] for t in turns if t["usd"] is not None and not t["cold"]]
    bigs = [t["max_call_usd"] for t in turns if t["usd"] is not None and t["cold"]]
    if cold:
        o.append(f"\nCold looks: n={len(cold)}, turn $ min/median/max = {min(cold):.3f} / {statistics.median(cold):.3f} / "
                 f"{max(cold):.3f}; the image-carrying call alone: {min(bigs):.3f} / {statistics.median(bigs):.3f} / {max(bigs):.3f}.")
    if warm:
        o.append(f"Warm looks: n={len(warm)}, turn $ min/median/max = {min(warm):.3f} / {statistics.median(warm):.3f} / "
                 f"{max(warm):.3f}.")
    o.append("\nTurn looks without a recorded $ (before 2026-11-29): " + str(sum(1 for t in turns if t["usd"] is None))
             + " (counted in the table only through agents.jsonl / this list's day).")
    sure = {d: (x.get("sure_usd", 0.0), int(x.get("sure_turns", 0))) for d, x in days.items() if x.get("sure_turns")}
    if sure:
        o.append("\n[SÜRE] turn-line totals per day in system.log (turn costs only, from 2026-11-29): "
                 + "; ".join(f"{d}: ${v[0]:.2f} over {v[1]} turns" for d, v in sorted(sure.items())))
    return "\n".join(o)


def cmd_looks(a: argparse.Namespace) -> int:
    text = report_looks()
    if a.md:
        Path(a.md).write_text(text, encoding="utf-8")
    print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("overheard", help="B15: cheap model vs Sonnet on 'is this sentence for her?'")
    o.add_argument("--collect-only", action="store_true")
    o.add_argument("--limit", type=int, default=MAX_CALLS)
    o.add_argument("--model", default=CHEAP_MODEL)
    o.add_argument("--md")
    o.add_argument("--json")
    o.add_argument("--from-json", help="render a saved --json run again (no model calls)")
    o.set_defaults(fn=cmd_overheard)
    lk = sub.add_parser("looks", help="B18: what her screen looks cost (logs only)")
    lk.add_argument("--md")
    lk.set_defaults(fn=cmd_looks)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
