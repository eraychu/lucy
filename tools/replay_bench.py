"""Replay bench: Lucy's real past turns, re-answered for free, compared blind by Eray (2026-12-14).

Why: our paid evals drained the API credit and measured our own cases, not Eray. This bench takes HIS real turns from
`memory/jarvis.db`, rebuilds the exact chat request today's code would send at that moment (no network call), and asks
Sonnet through Eray's Claude subscription (`claude -p`, no API credit) under several prompt variants. A blind sheet lets
him pick the answer he likes; `reveal` decodes the picks.

    python tools/replay_bench.py sessions [--since 2026-12-01]           # his sessions with message ids
    python tools/replay_bench.py run --turns 2563,2627 [--variants full,persona,bare] \
        [--env-variant lean:JARVIS_X=1] [--out DIR] [-j 4]
    python tools/replay_bench.py run --turns ... --runner deploy --max-usd 0.25 --out DIR   # Lucy's real brain
    python tools/replay_bench.py sheet DIR [--turns ...] [--seed N] [--also DIR2:VARIANT]  # blind sheet (+ key file)
    python tools/replay_bench.py reveal DIR "1E 2B 3A"                   # what he picked

Variants made from the captured request: `full` (as sent), `persona` (static system prompt only, no per-turn block),
`no_memory` (per-turn block without [HAFIZA] / previous-session summary), `bare` (a five-line persona). `--env-variant
name:K=V[,K=V]` captures a second request with those environment switches set (e.g. a lean-context flag) and runs it
as sent. Every capture also yields `prompt_chars` (system + per-turn block + history) for the report.

Fidelity limits (stated in every report): the clock is today's; the data copy is rewound only for messages, session
summaries, memory entities / relations / episodes created after the turn (her json state files are today's); the
conversation is flattened into one user message for `claude -p`; subscription Sonnet's sampling differs from the API.
Use it to compare variants with each other, not to predict absolute quality.

`--runner deploy` (2026-12-15) answers the same captured requests on the brain Lucy really runs (DeepSeek V4.1 Flash on
Deploy) through her own gateway, as real chat messages (system + history + the turn, not flattened), Deploy only: a
request that cannot be served by Deploy fails instead of falling to another model. It costs real money, so every answer's
usage is priced (`core.model_policy.price_for`) and the run stops at `--max-usd`. Tools are not sent (text answers only).

`--runner bedrock [--model ID]` (2026-12-15) is the same run forced to Claude on Amazon Bedrock (default model
`eu.anthropic.claude-sonnet-4-6`, SigV4 keys from `.env`): no fall-through, priced, capped by `--max-usd`.
"""
from __future__ import annotations

import argparse
import calendar
import concurrent.futures as cf
import json
import os
import random
import re
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REAL_DB = REPO / "memory" / "jarvis.db"
DEFAULT_OUT = REPO.parent / "Jarvis-wt" / "bench"
SESSION_GAP_SEC = 45 * 60   # engineering: a pause this long in the message log starts a new session

BARE = ("Sen Lucy'sin: Eray'ın Windows masaüstünde 3B bir bedenle yaşayan dijital arkadaşı; hem ona yardım eden hem de "
        "ona yakın, flörtöz bir kız. Biraz Natsuki gibisin: sivri dilli, inatçı, iltifatı inkâr edersin ama Eray'ı "
        "gerçekten önemsersin. Eray'la sesli konuşuyorsun: onun sözü konuşma tanımayla yazıya çevrilir, yanlış duyulmuş "
        "kelimeler olabilir; senin cevabın sesli okunur. Bu yüzden kısa ve doğal konuş, liste ya da markdown kullanma. "
        "Bilmediğin şeyi uydurma. Türkçe konuş.")
ASK = ("Aşağıda Eray ile Lucy arasındaki sesli konuşmanın son kısmı var. Lucy olarak Eray'ın son sözüne vereceğin "
       "cevabı yaz; yalnızca Lucy'nin söyleyeceği sözler.\n\n<konusma>\n{conv}\n</konusma>")
BUILTIN = ("full", "persona", "no_memory", "bare")
MEMORY_HEADS = ("[HAFIZA", "[ÖNCEKİ KONUŞMALARIN")
DEPLOY_PROVIDER = "deploy"
DEPLOY_MODEL = "deepseek-ai/deepseek-v4.1-flash-1214"   # the backup brain's model (core/brain_fallback)
BEDROCK_PROVIDER = "bedrock"
BEDROCK_MODEL = "eu.anthropic.claude-sonnet-4-6"
BEDROCK_EXPECTED_OUT = 4096   # cap guard's output estimate for a Claude that thinks (the real usage is booked after the answer)
DEPLOY_TEMPERATURE = 0.75   # what brain.py sends for a chat turn
DEPLOY_MAX_TOKENS = 2048    # Lucy sets none; a bound here keeps a runaway answer inside the cost cap
FIDELITY_DEPLOY = ("clock = today; data rewound for messages, session summaries, memory entities/relations/episodes only; "
                   "answered by Deploy DeepSeek V4.1 Flash as chat messages without tools; the prompt is the captured "
                   "Anthropic-path request, not byte-for-byte what the DeepSeek path would send")
FIDELITY_BEDROCK = ("clock = today; data rewound for messages, session summaries, memory entities/relations/episodes only; "
                    "answered by Claude on Amazon Bedrock as chat messages without tools; the prompt is the captured "
                    "Anthropic-path request")
FIDELITY = ("clock = today; data rewound for messages, session summaries, memory entities/relations/episodes only; "
            "conversation flattened into one message; subscription Sonnet sampling differs from the API")


# ------------------------------------------------------------------------------------------------- pure helpers
def utc_epoch(created: str) -> int:
    return calendar.timegm(time.strptime(created[:19], "%Y-%m-%d %H:%M:%S"))


def split_sessions(rows: list[tuple[int, str, str]], gap: int = SESSION_GAP_SEC) -> list[list[tuple[int, str, str]]]:
    """rows = [(id, role, created_at)] in id order -> sessions (a gap longer than `gap` seconds starts a new one)."""
    out: list[list] = []
    prev = None
    for r in rows:
        t = utc_epoch(r[2])
        if prev is None or t - prev > gap:
            out.append([])
        out[-1].append(r)
        prev = t
    return out


def session_start(db: Path, msg_id: int) -> int:
    with sqlite3.connect(db) as c:
        rows = c.execute("select id, role, created_at from messages where id <= ? order by id", (msg_id,)).fetchall()
    return split_sessions(rows)[-1][0][0]


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def drop_blocks(dyn: str, heads: tuple) -> str:
    """Remove the blank-line separated blocks of the per-turn context that start with one of `heads`."""
    return "\n\n".join(p for p in re.split(r"\n\s*\n", dyn) if not p.lstrip().startswith(heads))


def split_request(req: dict) -> dict:
    """The captured chat request -> static system text, per-turn block, flattened conversation lines."""
    system = "\n\n".join(b.get("text", "") for b in req.get("system") or [] if isinstance(b, dict))
    msgs = req.get("messages") or []
    dyn = "\n\n".join(text_of(m.get("content")) for m in msgs if m.get("role") == "system")
    conv = []
    for m in msgs:
        if m.get("role") not in ("user", "assistant"):
            continue
        t = text_of(m.get("content")).strip()
        if not t or t == "(devam)":
            continue
        conv.append(("Eray: " if m["role"] == "user" else "Lucy: ") + t)
    return {"system": system, "dynamic": dyn, "conv": "\n".join(conv)}


def variant_prompt(name: str, parts: dict) -> str:
    if name == "full":
        return parts["system"] + "\n\n" + parts["dynamic"]
    if name == "persona":
        return parts["system"]
    if name == "no_memory":
        return parts["system"] + "\n\n" + drop_blocks(parts["dynamic"], MEMORY_HEADS)
    if name == "bare":
        return BARE
    raise ValueError(f"unknown variant {name}")


def strip_tags(s: str) -> str:
    return re.sub(r"\s{2,}", " ", re.sub(r"\[[^\]\n]{1,80}\]", "", s or "")).strip()


def make_sheet(rows: list[dict], seed: int) -> tuple[str, dict]:
    """rows = [{turn, text, prev, answers: {variant: text}}] -> (markdown, key {n: {letter: variant}})."""
    rng = random.Random(seed)
    lines, key = [], {}
    for n, r in enumerate(rows, 1):
        opts = [(k, v) for k, v in r["answers"].items() if v]
        rng.shuffle(opts)
        key[str(n)] = {chr(65 + i): k for i, (k, _) in enumerate(opts)}
        head = f"**{n}.**" + (f" (Lucy az önce: «{strip_tags(r['prev'])[:160]}»)" if r.get("prev") else "")
        lines += [head, f"Eray: «{r['text']}»"]
        lines += [f"- {chr(65 + i)}) {strip_tags(v).replace(chr(10), ' ')}" for i, (_, v) in enumerate(opts)]
        lines.append("")
    return "\n".join(lines), key


def decode(picks: str, key: dict) -> dict:
    """"1E 2B 3A ve C" -> {"1": ["bare"], ...}: single-letter tokens after each number; words ("hepsi", "ve") are
    ignored; unknown letters are reported as '?X'."""
    out = {}
    word = "A-Za-zçğıöşüÇĞİÖŞÜ"
    for n, rest in re.findall(r"(\d+)\s*([^\d]*)", picks):
        letters = re.findall(rf"(?<![{word}])([A-Za-z])(?![{word}])", rest)
        if letters:
            out[n] = [key.get(n, {}).get(L.upper(), f"?{L.upper()}") for L in letters]
    return out


# ------------------------------------------------------------------------------------------------- deploy runner
class CostCapReached(RuntimeError):
    pass


def deploy_messages(req: dict, variant: str = "full") -> list[dict]:
    """The captured request as real chat messages: system prompt, the history in order, the per-turn system block."""
    parts = split_request(req)
    if variant == "bare":
        sysmsg = BARE
    else:
        sysmsg = parts["system"]
    out = [{"role": "system", "content": sysmsg}]
    for m in req.get("messages") or []:
        role, txt = m.get("role"), text_of(m.get("content"))
        if role == "system":
            if variant in ("persona", "bare"):
                continue
            if variant == "no_memory":
                txt = drop_blocks(txt, MEMORY_HEADS)
            if not txt.strip():
                continue
        elif role not in ("user", "assistant"):
            continue
        out.append({"role": role, "content": txt})
    return out


def usage_cost(usage, model: str = DEPLOY_MODEL, provider: str = DEPLOY_PROVIDER) -> dict:
    """Priced usage of one answer: input / cached input / output tokens and dollars (cache reads at the hit price; a
    Claude cache write costs 1.25x (5 m) / 2x (1 h) of the input price, the 1x part is already in the input tokens)."""
    from core import metrics, model_policy
    def n(name):
        v = usage.get(name) if isinstance(usage, dict) else getattr(usage, name, 0)
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0
    pt, ct = n("prompt_tokens"), n("completion_tokens")
    hit = min(metrics.cached_input(usage), pt)
    price = model_policy.price_for(provider, model)
    usd = ((pt - hit) * price[0] + hit * price[2] + ct * price[1]) / 1_000_000 if price else 0.0
    if price:
        usd += (n("cache_write_5m_tokens") * 0.25 + n("cache_write_1h_tokens") * 1.0) * price[0] / 1_000_000
    return {"input": pt, "cached_input": hit, "output": ct, "usd": round(usd, 6)}


class DeployRunner:
    """Answers chat messages on ONE provider/model (Deploy by default, Bedrock Claude for `--runner bedrock`) through
    Lucy's gateway `G`; one running dollar total with a hard cap."""

    def __init__(self, G, max_usd: float, provider: str = DEPLOY_PROVIDER, model: str = DEPLOY_MODEL):
        self.G, self.max_usd, self.total = G, max_usd, 0.0
        self.provider, self.model = provider, model
        self.label = "Deploy" if provider == DEPLOY_PROVIDER else provider.capitalize()
        self.expected_out = BEDROCK_EXPECTED_OUT if provider == BEDROCK_PROVIDER else DEPLOY_MAX_TOKENS
        self.tokens = {"input": 0, "cached_input": 0, "output": 0}
        self.lock = threading.Lock()
        self.stopped = False

    def _guard(self, messages: list[dict]) -> None:
        chars = sum(len(m["content"]) for m in messages)
        price = self.G_price()
        worst = (chars / 2 * price[0] + self.expected_out * price[1]) / 1_000_000   # engineering: 2 chars/token upper bound
        with self.lock:
            if self.total + worst > self.max_usd:
                self.stopped = True
                raise CostCapReached(f"cost cap: ${self.total:.4f} spent, the next answer could reach ${worst:.4f} "
                                     f"(limit ${self.max_usd:.2f}); stopping")

    def G_price(self):
        from core import model_policy
        price = model_policy.price_for(self.provider, self.model)
        if not price:
            raise RuntimeError(f"no price for {self.provider}/{self.model}: refusing an uncapped run")
        return price

    def _same_model(self, served: str) -> bool:
        """Bedrock answers with the short id (`claude-sonnet-4-6` for `eu.anthropic.claude-sonnet-4-6`)."""
        from core.model_policy import claude_family
        return served == self.model or (self.provider == BEDROCK_PROVIDER
                                        and claude_family(served) == claude_family(self.model))

    def answer(self, messages: list[dict]) -> tuple[str, dict]:
        if self.stopped:
            raise CostCapReached("cost cap reached earlier; stopping")
        if not self.G.has_keys(self.provider):
            raise RuntimeError(f"no {self.label} key in .env: refusing to use another provider")
        self._guard(messages)
        resp = self.G.create("chat", model=self.model, messages=messages, temperature=DEPLOY_TEMPERATURE,
                             max_tokens=DEPLOY_MAX_TOKENS)
        served = str(getattr(resp, "model", "") or "")
        if served and not self._same_model(served):
            raise RuntimeError(f"served by {served!r}, not {self.label} {self.model}: answer refused")
        text = (resp.choices[0].message.content or "").strip()
        info = usage_cost(getattr(resp, "usage", None) or {}, self.model, self.provider)
        with self.lock:
            self.total += info["usd"]
            for k in self.tokens:
                self.tokens[k] += info[k]
            print(f"  {self.provider} +${info['usd']:.5f}  total ${self.total:.4f} / ${self.max_usd:.2f}", flush=True)
            if self.total > self.max_usd:
                self.stopped = True
        return text, info


def load_gateway():
    """Lucy's gateway with her .env keys, isolated from her real data so the bench never writes her ledger."""
    from dotenv import load_dotenv
    load_dotenv(REPO / ".env")
    sys.path.insert(0, str(REPO))
    from core import llm_gateway as G
    return G


class _DeployOnly:
    """While the bench runs, the gateway's chain is ONE model (Deploy's by default): no fall-through to another provider."""

    def __init__(self, G, provider: str = DEPLOY_PROVIDER, model: str = DEPLOY_MODEL):
        self.G, self.provider, self.model = G, provider, model

    def __enter__(self):
        self.old = self.G.build_chain
        self.G.build_chain = lambda purpose, model=None: [(self.provider, self.model)]
        return self

    def __exit__(self, *exc):
        self.G.build_chain = self.old


# ------------------------------------------------------------------------------------------------- capture (child)
def _rewind(root: Path, upto: int, created: str) -> None:
    """Cut the seeded copy back to the moment before message `upto`."""
    db = root / "memory" / "jarvis.db"
    with sqlite3.connect(db) as c:
        for sql in ("delete from message_trails where message_id >= ?",):
            try:
                c.execute(sql, (upto,))
            except sqlite3.Error:
                pass
        c.execute("delete from messages where id >= ?", (upto,))
        c.execute("update sqlite_sequence set seq = ? where name = 'messages'", (upto - 1,))   # next row gets `upto`
        for table, col in (("session_summaries", "created_at"), ("entities", "created_at"),
                           ("relations", "created_at"), ("hatiralar", "created")):
            try:
                c.execute(f"delete from {table} where {col} >= ?", (created,))
            except sqlite3.Error:
                pass
        try:
            c.execute("delete from session_summaries where to_msg_id >= ?", (upto,))
        except sqlite3.Error:
            pass
    gt = root / "memory" / "gist_tail.jsonl"
    if gt.exists():
        t = utc_epoch(created)
        keep = []
        for ln in gt.read_text(encoding="utf-8").splitlines():
            try:
                if ln.strip() and json.loads(ln).get("at", 0) < t:
                    keep.append(ln)
            except ValueError:
                continue
        gt.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")


def _capture_child(upto: int, run_dir: Path, out_file: Path) -> None:
    """Runs in its own process: seed, rewind, boot headless, ask the turn, stop at the first chat request."""
    sys.path.insert(0, str(REPO))
    os.chdir(REPO)
    root = run_dir / "root"
    from core import data_isolation
    data_isolation.seed(root)
    with sqlite3.connect(root / "memory" / "jarvis.db") as c:
        text, created = c.execute("select content, created_at from messages where id = ?", (upto,)).fetchone()
        nxt = c.execute("select role, content from messages where id = ?", (upto + 1,)).fetchone()
        prev = c.execute("select role, content from messages where id = ?", (upto - 1,)).fetchone()
    sess = session_start(root / "memory" / "jarvis.db", upto)
    _rewind(root, upto, created)
    os.environ["JARVIS_DATA_ROOT"] = str(root)
    os.environ["JARVIS_LOG_DIR"] = str(root / "logs")
    os.environ["JARVIS_SILENT_OUTPUT"] = "1"
    os.environ.pop("JARVIS_DEV_API", None)
    real_out = sys.__stdout__
    sys.stdout = open(run_dir / "console.txt", "w", encoding="utf-8", buffering=1)
    if data_isolation.start_refusal() is not None:
        raise SystemExit(f"isolation refused: {data_isolation.start_refusal()}")
    from core.jarvis_log import setup_logging
    setup_logging("replay_bench")
    from core import llm_gateway as G
    from core.llm.providers import anthropic_provider as AP

    bc = G.build_chain   # anthropic only: a refused request must never fall back to a paid stand-in
    G.build_chain = lambda purpose, model=None: ([p for p in bc(purpose, model) if p[0] == "anthropic"]
                                                 or [("anthropic", "claude-sonnet-5-5")])

    class Stop(BaseException):
        pass

    cap = {"armed": False, "reqs": []}
    ob = AP._build_request

    def build(kw, stream):   # every request is refused before it is sent: no spend
        req, _jm, _ctx = ob(kw, stream)
        purpose = kw.get("_lucy_purpose") or "chat"
        if cap["armed"]:
            cap["reqs"].append({"purpose": purpose, "req": json.loads(json.dumps(req, default=str))})
            if purpose == "chat":
                raise Stop()
        raise RuntimeError(f"replay_bench: '{purpose}' request blocked (no network)")

    AP._build_request = build
    # The paid-model lock (llm_gateway.paid_allowed) would drop the anthropic chain before `build` sees a request.
    # Nothing here can spend: the chain is anthropic-only and `build` refuses every request before it is sent.
    os.environ["LUCY_DEV_PAID"] = "1"
    from core import brain as B
    from memory.db import default_path
    assert Path(default_path()).resolve() != REAL_DB.resolve(), "DB not isolated"
    j = B.Jarvis()
    from core import narration, understanding
    narration.bind(j)
    understanding.bind(j)
    time.sleep(6)   # boot work fails fast on the refused requests
    j._session_min_id = sess - 1
    j._hist_anchor = None
    cap["armed"] = True
    try:
        j.prefetch_memory(text)
    except Exception as exc:  # noqa: BLE001 - a failed prefetch is part of the record
        print("prefetch failed", exc)
    stopped = False
    try:
        j.ask(text, voice_mode=True, on_sentence=lambda s: None)
    except Stop:
        stopped = True
    except Exception as exc:  # noqa: BLE001
        print("ask raised", type(exc).__name__, exc)
    chat = [r["req"] for r in cap["reqs"] if r["purpose"] == "chat"]
    out_file.write_text(json.dumps({
        "turn": upto, "session_first": sess, "text": text, "created_utc": created, "stopped": stopped,
        "original": nxt[1] if nxt and nxt[0] == "assistant" else None,
        "prev": prev[1] if prev and prev[0] == "assistant" else None,
        "env": {k: v for k, v in os.environ.items() if k.startswith("JARVIS_") and k not in
                ("JARVIS_DATA_ROOT", "JARVIS_LOG_DIR", "JARVIS_SILENT_OUTPUT")},
        "chat_req": chat[0] if chat else None}, ensure_ascii=False, indent=1), encoding="utf-8")
    real_out.write(f"captured {upto}: stopped={stopped}\n")
    real_out.flush()
    os._exit(0)


# ------------------------------------------------------------------------------------------------- run (parent)
def _capture(upto: int, out: Path, tag: str, env: dict) -> dict:
    f = out / "captures" / f"{upto}_{tag}.json"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        run_dir = out / "roots" / f"{upto}_{tag}"
        p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "_capture", str(upto), str(run_dir), str(f)],
                           env={**os.environ, **env}, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
        if not f.exists():
            raise RuntimeError(f"capture {upto}/{tag} failed: {(p.stderr or p.stdout)[-600:]}")
    return json.loads(f.read_text(encoding="utf-8"))


def ask_subscription(system: str, user: str, work: Path, name: str, model: str = "sonnet") -> str:
    """One answer from Sonnet through the Claude subscription (no API credit): no tools, hooks, memory or MCP."""
    sp = work / f"{name}.system.txt"
    sp.write_text(system, encoding="utf-8")
    empty = work / "empty_cwd"
    empty.mkdir(exist_ok=True)
    cmd = ["claude", "-p", "--model", model, "--system-prompt-file", str(sp), "--tools", "",
           "--no-session-persistence", "--disable-slash-commands", "--strict-mcp-config",
           "--settings", '{"disableAllHooks": true, "autoMemoryEnabled": false}']
    p = subprocess.run(cmd, input=user, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=300, cwd=str(empty), env={**os.environ, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"})
    if p.returncode:
        raise RuntimeError(f"claude -p failed ({p.returncode}): {(p.stderr or '')[-400:]}")
    return (p.stdout or "").strip()


_DEPLOY_FACTS: dict = {}


def _run_deploy(a, out: Path, jobs: list, results: dict) -> None:
    """Sequential on purpose: the running dollar total is checked before every answer."""
    root = out / "deploy_root"   # the gateway's own ledger/log writes land here, not in Lucy's real data
    (root / "logs").mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("JARVIS_DATA_ROOT", str(root))
    os.environ.setdefault("JARVIS_LOG_DIR", str(root / "logs"))
    G = getattr(a, "gateway", None) or load_gateway()   # tests inject a fake gateway
    provider, model = ((BEDROCK_PROVIDER, getattr(a, "model", None) or BEDROCK_MODEL) if a.runner == "bedrock"
                       else (DEPLOY_PROVIDER, DEPLOY_MODEL))
    runner = DeployRunner(G, a.max_usd, provider, model)
    with _DeployOnly(G, provider, model):
        for t, v, _system, _user, msgs in jobs:
            chars = sum(len(m["content"]) for m in msgs)
            try:
                ans, info = runner.answer(msgs)
                results.setdefault(t, {})[v] = {"answer": ans, "prompt_chars": chars, "ok": True, "usage": info}
                print(f"{t} {v} {len(ans)} chars", flush=True)
            except CostCapReached as exc:
                print(exc, flush=True)
                results.setdefault(t, {})[v] = {"answer": f"(hata: {exc})", "prompt_chars": chars, "ok": False}
                break
            except Exception as exc:  # noqa: BLE001 - a failed call is a result
                results.setdefault(t, {})[v] = {"answer": f"(hata: {exc})", "prompt_chars": chars, "ok": False}
                print(f"{t} {v} FAILED {exc}", flush=True)
    _DEPLOY_FACTS.update({"model": model, "provider": provider, "max_usd": a.max_usd,
                          "total_usd": round(runner.total, 6), "tokens": runner.tokens,
                          "stopped_by_cap": runner.stopped,
                          "answers_ok": sum(1 for r in results.values() for x in r.values() if x.get("ok")),
                          "answers_failed": sum(1 for r in results.values() for x in r.values() if not x.get("ok"))})
    print(f"{provider} total ${runner.total:.4f}  tokens {runner.tokens}  "
          f"ok {_DEPLOY_FACTS['answers_ok']} failed {_DEPLOY_FACTS['answers_failed']}", flush=True)


def cmd_run(a) -> Path:
    # absolute: `claude -p` runs in an empty cwd, a relative --out made every system-prompt path unreadable there
    out = (Path(a.out) if a.out else DEFAULT_OUT / time.strftime("%Y%m%d_%H%M%S")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    turns = [int(x) for x in a.turns.split(",") if x.strip()]
    builtins = [v for v in a.variants.split(",") if v]
    envs = {}
    for spec in a.env_variant or []:
        name, _, kvs = spec.partition(":")
        envs[name] = dict(kv.split("=", 1) for kv in kvs.split(",") if "=" in kv)
    caps = {}
    for t in turns:   # captures run one at a time (each boots a full headless brain)
        caps[(t, "base")] = _capture(t, out, "base", {})
        for name, env in envs.items():
            caps[(t, name)] = _capture(t, out, name, env)
        print(f"captured turn {t}", flush=True)
    jobs = []
    work = out / "prompts"
    work.mkdir(exist_ok=True)
    deploy = a.runner in ("deploy", "bedrock")   # both answer the captured messages through the gateway, one model, capped
    for t in turns:
        base = caps[(t, "base")]
        if not base.get("chat_req"):
            print(f"turn {t}: no chat request captured, skipped")
            continue
        parts = split_request(base["chat_req"])
        user = ASK.format(conv=parts["conv"])
        for v in builtins:
            jobs.append((t, v, variant_prompt(v, parts), user, deploy_messages(base["chat_req"], v) if deploy else None))
        for name in envs:
            c = caps[(t, name)]
            if c.get("chat_req"):
                pp = split_request(c["chat_req"])
                jobs.append((t, name, variant_prompt("full", pp), ASK.format(conv=pp["conv"]),
                             deploy_messages(c["chat_req"], "full") if deploy else None))
    results: dict = {}

    if deploy:
        _run_deploy(a, out, jobs, results)
    else:
        def one(job):
            t, v, system, user, _msgs = job
            try:
                return t, v, ask_subscription(system, user, work, f"{t}_{v}"), len(system) + len(user)
            except Exception as exc:  # noqa: BLE001 - a failed call is a result
                return t, v, f"(hata: {exc})", len(system) + len(user)

        with cf.ThreadPoolExecutor(a.j) as ex:
            for t, v, ans, chars in ex.map(one, jobs):
                results.setdefault(t, {})[v] = {"answer": ans, "prompt_chars": chars}
                print(f"{t} {v} {len(ans)} chars", flush=True)
    rows = []
    for t in turns:
        base = caps[(t, "base")]
        rows.append({"turn": t, "text": base["text"], "prev": base.get("prev"), "created_utc": base["created_utc"],
                     "original": base.get("original"), "variants": results.get(t, {})})
    doc = {"fidelity": FIDELITY, "rows": rows}
    if deploy:
        doc = {"fidelity": FIDELITY_BEDROCK if a.runner == "bedrock" else FIDELITY_DEPLOY, "runner": a.runner,
               **_DEPLOY_FACTS, "rows": rows}
    (out / "results.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"results -> {out / 'results.json'}")
    return out


def _load_also(specs: list[str]) -> dict:
    """`DIR2:VARIANT` -> {"VARIANT@DIR2name": {turn: answer}}: another run's answers as one more blind option."""
    out = {}
    for spec in specs:
        d, _, variant = spec.rpartition(":")
        if not d or len(d) == 1:   # "C:/x" has no variant
            raise SystemExit(f"--also needs DIR:VARIANT, got {spec!r}")
        data = json.loads((Path(d) / "results.json").read_text(encoding="utf-8"))
        label = f"{variant}@{Path(d).name}"
        out[label] = {r["turn"]: r["variants"][variant]["answer"] for r in data["rows"]
                      if variant in r["variants"] and not str(r["variants"][variant]["answer"]).startswith("(hata")}
    return out


def cmd_sheet(a) -> None:
    out = Path(a.dir)
    data = json.loads((out / "results.json").read_text(encoding="utf-8"))
    want = {int(x) for x in a.turns.split(",")} if a.turns else None
    extra = _load_also(a.also or [])
    rows = []
    for r in data["rows"]:
        if want and r["turn"] not in want:
            continue
        answers = {k: v["answer"] for k, v in r["variants"].items() if not str(v["answer"]).startswith("(hata")}
        for label, other in extra.items():
            if r["turn"] in other:
                answers[label] = other[r["turn"]]
        if r.get("original") and not a.no_original:
            answers["original"] = r["original"]
        rows.append({"turn": r["turn"], "text": r["text"], "prev": r.get("prev"), "answers": answers})
    md, key = make_sheet(rows, a.seed)
    (out / "sheet.md").write_text(md, encoding="utf-8")
    (out / "sheet_key.json").write_text(json.dumps({"turns": [r["turn"] for r in rows], "key": key}), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(md)


def cmd_reveal(a) -> None:
    out = Path(a.dir)
    k = json.loads((out / "sheet_key.json").read_text(encoding="utf-8"))
    sys.stdout.reconfigure(encoding="utf-8")
    picks = decode(a.picks, k["key"])
    for n, names in sorted(picks.items(), key=lambda x: int(x[0])):
        print(f"{n} (turn {k['turns'][int(n) - 1]}): {', '.join(names)}")
    (out / "picks.json").write_text(json.dumps({"raw": a.picks, "decoded": picks}, ensure_ascii=False), encoding="utf-8")


def cmd_sessions(a) -> None:
    with sqlite3.connect(REAL_DB) as c:
        rows = c.execute("select id, role, created_at from messages where created_at >= ? order by id",
                         (a.since,)).fetchall()
    for s in split_sessions(rows):
        users = [r for r in s if r[1] == "user"]
        print(f"{s[0][2][:16]} UTC  ids {s[0][0]}-{s[-1][0]}  {len(users)} user turns")


def main(argv=None) -> int:
    if argv is None and len(sys.argv) > 1 and sys.argv[1] == "_capture":
        _capture_child(int(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
        return 0
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sessions")
    s.add_argument("--since", default="2026-11-28")
    r = sub.add_parser("run")
    r.add_argument("--turns", required=True)
    r.add_argument("--variants", default="full,persona,bare")
    r.add_argument("--env-variant", action="append")
    r.add_argument("--out")
    r.add_argument("-j", type=int, default=4)
    r.add_argument("--runner", choices=("claude", "deploy", "bedrock"), default="claude")
    r.add_argument("--model", default=None, help=f"--runner bedrock: the Bedrock model id (default {BEDROCK_MODEL})")
    r.add_argument("--max-usd", type=float, default=0.25)
    sh = sub.add_parser("sheet")
    sh.add_argument("dir")
    sh.add_argument("--turns")
    sh.add_argument("--seed", type=int, default=int(time.strftime("%m%d")))
    sh.add_argument("--no-original", action="store_true")
    sh.add_argument("--also", action="append", help="DIR2:VARIANT, another run's answers as one more blind option")
    rv = sub.add_parser("reveal")
    rv.add_argument("dir")
    rv.add_argument("picks")
    a = ap.parse_args(argv)
    {"sessions": cmd_sessions, "run": cmd_run, "sheet": cmd_sheet, "reveal": cmd_reveal}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
