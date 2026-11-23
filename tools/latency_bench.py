"""Offline latency harness for the NON-brain voice-turn chain (perf slice, Track C).

Measures, per stage, how long Lucy's own code takes between "Eray stopped speaking" and "first audio started",
with every network / hardware boundary replaced by a FIXED delay so that only our own code is measured:

    REAL   core.brain.Jarvis.ask -> _ask_impl (plan_turn, memory retrieval on a real SQLite DB, context build,
           get_history / _sanitize_history / save_message on a real SQLite DB, mood / repeat-guard / lane gate,
           _stream_completion sentence splitting), core.latency, voice.speaker.JarvisSpeaker (push_stream, synth
           worker, play worker, clean_text_for_speech, WAV decode, RMS envelope, emotion inference, set_state,
           posture overlay) with the pygame mixer on the SDL "dummy" driver (nothing audible).
    STUBBED STT / VAD (0 ms: the clock starts at "VAD end" and stt_done is marked at once), the understanding
           model (anlam box released after --anlam-ms), the brain (a stub OpenAI-style stream: --first-token-ms,
           then --token-ms per word), the embedding HTTP call (--embed-ms), the TTS provider (--tts-ms, a synthetic
           WAV), the audio device (dummy driver), the avatar renderer socket (jarvis_bridge has no event loop).

No API key is ever used (every *_API_KEY(S) env var is dropped after config load), no real data is touched
(temp DB / temp log dir / per-process temp data dir).

    python tools/latency_bench.py                 # 40 voice turns + plan bench, prints p50 / p95 per stage
    python tools/latency_bench.py --json out.json # also save the numbers
"""
from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import queue
import statistics
import sys
import tempfile
import threading
import time
import wave
import io
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="lucy_latbench_"))
os.environ["JARVIS_DB_PATH"] = str(TMP / "jarvis.db")
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SDL_VIDEODRIVER"] = "dummy"

import config.settings  # noqa: E402,F401 — loads the env file; keys are dropped right below
for _k in [k for k in os.environ if k.endswith("_API_KEY") or k.endswith("_API_KEYS")]:
    os.environ.pop(_k, None)

import numpy as np  # noqa: E402

REPLY = ("Tamam, şimdi bakıyorum. Bence bu gayet güzel bir fikir ve yarın için de uygun görünüyor. "
         "İstersen detayları sonra konuşuruz.")
PROMPTS = [
    "Bugün hava nasıl olacak sence", "Dün akşam izlediğimiz filmi hatırlıyor musun", "Bana bir şarkı öner",
    "Yarın sabah erken kalkmam lazım", "Kedim hakkında ne biliyorsun", "Projede en son ne yapmıştık",
    "Toplantı ne zaman başlıyordu", "Bugün biraz yorgunum açıkçası", "Müzik açar mısın biraz",
    "Geçen hafta konuştuğumuz fikir neydi", "Akşam yemeği için ne yesem", "Bilgisayar çok yavaşladı galiba",
]


# ------------------------------------------------------------------ stubs
def _wav(sec: float = 0.25, rate: int = 44100) -> bytes:
    n = int(sec * rate)
    t = np.arange(n) / rate
    pcm = (np.sin(2 * math.pi * 220 * t) * 9000).astype(np.int16).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


class _Chunk:
    def __init__(self, text):
        self.choices = [SimpleNamespace(delta=SimpleNamespace(content=text))]


def _stub_client(first_token_ms: float, token_ms: float):
    def create(**_kw):
        from core import latency
        latency.mark_once("llm_call")   # brain call starts (the core also marks it once the hook is in)

        def gen():
            time.sleep(first_token_ms / 1000)
            for i, w in enumerate(REPLY.split(" ")):
                if i:
                    time.sleep(token_ms / 1000)
                yield _Chunk(w + " ")
        return gen()
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


# ------------------------------------------------------------------ data seeding
def seed_db(n_msgs: int = 60, n_entities: int = 300) -> None:
    from memory import database as D
    from memory import knowledge as K

    D.initialize()
    for i in range(n_msgs):
        D.save_message("user" if i % 2 == 0 else "assistant",
                       (f"Örnek konuşma satırı {i}. " * (3 + i % 7)).strip())
    K.initialize_knowledge()
    from memory.embeddings import EMBED_DIM, EMBED_MODEL
    rng = np.random.default_rng(7)
    words = ["kedi", "film", "müzik", "proje", "toplantı", "yemek", "hava", "bilgisayar", "şarkı", "akşam"]
    ids = []
    for i in range(n_entities):
        name = f"{words[i % len(words)]} kaydı {i}"
        ids.append(K.upsert_entity(name, "kavram", f"{words[(i * 3) % len(words)]} ile ilgili örnek bilgi {i}."))
    with K.connect() as db:
        for i, eid in enumerate(ids):
            if i % 2 == 0 and eid:
                v = rng.standard_normal(EMBED_DIM).astype(np.float32)
                v /= np.linalg.norm(v)
                db.execute("INSERT OR REPLACE INTO entity_embeddings "
                           "(entity_id, model, dim, text_hash, vector, updated_at) VALUES (?,?,?,?,?,?)",
                           (eid, EMBED_MODEL, EMBED_DIM, f"h{i}", v.tobytes(), "2026-11-23T00:00:00"))


# ------------------------------------------------------------------ stage timers (harness-side, independent of core spans)
class Timers:
    def __init__(self):
        self.cur: dict = {}
        self.rows: list[dict] = []
        self._lock = threading.Lock()

    def add(self, name: str, ms: float) -> None:
        with self._lock:
            self.cur[name] = self.cur.get(name, 0.0) + ms
            self.cur[name + "#n"] = self.cur.get(name + "#n", 0) + 1

    def wrap(self, name: str, fn):
        def inner(*a, **k):
            t = time.perf_counter()
            try:
                return fn(*a, **k)
            finally:
                self.add(name, (time.perf_counter() - t) * 1000)
        return inner

    def end_turn(self) -> dict:
        with self._lock:
            row, self.cur = self.cur, {}
        self.rows.append(row)
        return row


def pct(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(round(p * (len(s) - 1))))]


# ------------------------------------------------------------------ the voice-turn bench
def run_voice(args) -> dict:
    from unittest.mock import patch
    from core import brain as B
    from core import brain_context as BC
    from core import latency as L
    from voice.speaker import JarvisSpeaker
    import memory.retrieval as R
    import core.turn as T

    tm = Timers()
    seed_db()
    wav = _wav()

    def stub_embed(q):
        time.sleep(args.embed_ms / 1000)
        v = np.random.default_rng(abs(hash(q)) % (2 ** 32)).standard_normal(768).astype(np.float32)
        return v / np.linalg.norm(v)

    def synth(text, stop_event):
        t = time.perf_counter()
        time.sleep(args.tts_ms / 1000)
        tm.add("tts_stub_total", (time.perf_counter() - t) * 1000)
        return wav

    sp = JarvisSpeaker()
    sp._synthesize_bytes = synth

    j = object.__new__(B.Jarvis)
    j._agent_local = threading.local()
    j._session_min_id = 0
    j._learn_queue = queue.Queue()
    j.available_tools = []
    j.mcp_tool_names = set()
    j.tool_definitions = []
    j.scheduler = SimpleNamespace(list_jobs=lambda limit=6: [])
    j.tasks = SimpleNamespace(list_tasks=lambda: [])
    j._wants_job_management = lambda message: False
    j.client = _stub_client(args.first_token_ms, args.token_ms)
    j._voice_recent = __import__("collections").deque(maxlen=16)
    j._voice_lock = threading.Lock()

    from core.understanding.schema import parse
    anlam = parse(json.dumps({"kime": "lucy", "anlam": "sohbet", "guven": 0.9, "cevap_gerekir": True,
                              "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}))

    patches = [
        patch.object(B, "get_history", tm.wrap("get_history", B.get_history)),
        patch.object(B, "_sanitize_history", tm.wrap("sanitize_history", B._sanitize_history)),
        patch.object(B, "format_memory_context", tm.wrap("memory_ctx", B.format_memory_context)),
        patch.object(R, "embed_query", stub_embed),
        patch.object(BC.ContextMixin, "_build_context", tm.wrap("context_build", BC.ContextMixin._build_context)),
        patch.object(T, "plan_turn", tm.wrap("plan_turn", T.plan_turn)),
    ]
    for p in patches:
        p.start()
    try:
        latencies = []
        n_total = args.n + args.warmup
        for i in range(n_total):
            msg = f"{PROMPTS[i % len(PROMPTS)]} {i}"
            box = {"ev": threading.Event(), "anlam": anlam}
            threading.Timer(args.anlam_ms / 1000, box["ev"].set).start()
            started = {"v": False}

            def on_sentence(s, _sp=sp, _st=started):
                if not _st["v"]:
                    _st["v"] = True
                    _sp.start_stream()
                _sp.push_stream(s)

            L.turn_start(at=time.monotonic(), src="voice")   # VAD end (STT stubbed: 0 ms)
            L.mark_once("stt_done")
            t0 = time.perf_counter()
            j.ask(msg, on_sentence=on_sentence, voice_mode=True, anlam_box=box, on_lane=lambda lane: True)
            tm.add("ask_total", (time.perf_counter() - t0) * 1000)
            if started["v"]:
                sp.end_stream()
                pt = sp._play_thread
                if pt is not None:
                    pt.join(timeout=15)
            time.sleep(0.05)   # let the latency record land
            row = tm.end_turn()
            rec = dict(L._RECENT[-1]) if L._RECENT else {}
            row.update({k: v for k, v in rec.items() if k.endswith("_ms")})
            if i >= args.warmup:
                latencies.append(row)
            else:
                tm.rows.pop()
        return {"rows": latencies}
    finally:
        for p in reversed(patches):
            p.stop()
        with contextlib.suppress(Exception):
            sp.stop()


# ------------------------------------------------------------------ the text-path plan bench (serial anlam wait -> memory)
def run_plan(args) -> dict:
    from unittest.mock import patch
    import memory.retrieval as R
    from core.turn import plan_turn
    from core.understanding.schema import parse
    from memory.retrieval import format_memory_context

    def stub_embed(q):
        time.sleep(args.embed_ms / 1000)
        v = np.random.default_rng(abs(hash(q)) % (2 ** 32)).standard_normal(768).astype(np.float32)
        return v / np.linalg.norm(v)

    anlam = parse(json.dumps({"kime": "lucy", "anlam": "sohbet", "guven": 0.9, "cevap_gerekir": True,
                              "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}))
    secs = []
    with patch.object(R, "embed_query", stub_embed):
        for i in range(args.n + args.warmup):
            msg = f"{PROMPTS[i % len(PROMPTS)]} plan {i}"
            box = {"ev": threading.Event(), "anlam": anlam}
            threading.Timer(args.anlam_ms / 1000, box["ev"].set).start()
            t = time.perf_counter()
            plan = plan_turn(msg, [], memory_fn=lambda m: format_memory_context(m), anlam_box=box, anlam_wait=4.0)
            ms = (time.perf_counter() - t) * 1000
            assert not plan.speculative, "anlam must be ready within the text wait"
            if i >= args.warmup:
                secs.append(ms)
    return {"plan_text_path_ms": secs}


# ------------------------------------------------------------------ report
ROWS = [
    # (label, key in row, is an own-code stage)
    ("stt_done (stub)", "stt_done_at_ms"),
    ("plan_turn (real)", "plan_turn"),
    ("  memory format_memory_context", "memory_ctx"),
    ("context_build", "context_build"),
    ("get_history (all calls)", "get_history"),
    ("_sanitize_history (all calls)", "sanitize_history"),
    ("ask() entry -> llm call", "llm_call_at_ms"),
    ("llm_first_token_at (incl. stub FT)", "llm_first_token_at_ms"),
    ("first_sentence_at", "first_sentence_at_ms"),
    ("first_audio_at (=felt latency)", "first_audio_at_ms"),
    ("answer_done_at", "answer_done_at_ms"),
    ("ask() wall total", "ask_total"),
]


def report(rows: list[dict], plan: dict, args) -> dict:
    out: dict = {"n": len(rows)}
    print(f"\nlatency_bench  N={len(rows)} voice turns (+{args.warmup} warmup)  stubs: first_token={args.first_token_ms}ms "
          f"embed={args.embed_ms}ms tts={args.tts_ms}ms anlam={args.anlam_ms}ms")
    print(f"  {'stage':<38}{'p50':>9}{'p95':>9}{'n':>5}")
    keys = [k for k in dict.fromkeys(k for r in rows for k in r) if not k.endswith("#n")]
    show = [(lbl, k) for lbl, k in ROWS if any(k in r for r in rows)]
    extra = [(k, k) for k in keys if k.endswith("_ms") and k not in {r[1] for r in ROWS}]
    for lbl, k in show + extra:
        vals = [r[k] for r in rows if isinstance(r.get(k), (int, float))]
        if not vals:
            continue
        out[k] = {"p50": round(statistics.median(vals), 1), "p95": round(pct(vals, 0.95), 1), "n": len(vals)}
        print(f"  {lbl:<38}{out[k]['p50']:>9.1f}{out[k]['p95']:>9.1f}{len(vals):>5}")
    for k in ("get_history", "sanitize_history", "memory_ctx", "plan_turn"):
        c = [r.get(k + "#n") for r in rows if r.get(k + "#n")]
        if c:
            out[k + "_calls"] = statistics.median(c)
    print("  calls/turn:", {k: out[k] for k in out if k.endswith("_calls")})
    fa = [r["first_audio_at_ms"] for r in rows if "first_audio_at_ms" in r]
    if fa:
        floor = args.first_token_ms + args.tts_ms + args.token_ms * 2
        over = [x - floor for x in fa]
        out["own_overhead_ms"] = {"p50": round(statistics.median(over), 1), "p95": round(pct(over, 0.95), 1),
                                  "floor_stub_ms": floor}
        print(f"  {'OWN overhead = first_audio - stub floor':<38}{out['own_overhead_ms']['p50']:>9.1f}"
              f"{out['own_overhead_ms']['p95']:>9.1f}{len(over):>5}   (stub floor {floor:.0f} ms)")
    if plan:
        v = plan["plan_text_path_ms"]
        out["plan_text_path_ms"] = {"p50": round(statistics.median(v), 1), "p95": round(pct(v, 0.95), 1), "n": len(v)}
        print(f"  {'plan_turn text path (anlam||memory)':<38}{out['plan_text_path_ms']['p50']:>9.1f}"
              f"{out['plan_text_path_ms']['p95']:>9.1f}{len(v):>5}   (anlam stub {args.anlam_ms} ms, embed {args.embed_ms} ms)")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=40)
    ap.add_argument("--warmup", type=int, default=3)
    ap.add_argument("--first-token-ms", type=float, default=400.0)
    ap.add_argument("--token-ms", type=float, default=15.0)
    ap.add_argument("--embed-ms", type=float, default=90.0)
    ap.add_argument("--tts-ms", type=float, default=300.0)
    ap.add_argument("--anlam-ms", type=float, default=350.0)
    ap.add_argument("--json", default="")
    ap.add_argument("--skip-plan", action="store_true")
    args = ap.parse_args()
    voice = run_voice(args)
    plan = {} if args.skip_plan else run_plan(args)
    out = report(voice["rows"], plan, args)
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=1), encoding="utf-8")
    sys.stdout.flush()
    os._exit(0)   # daemon threads (learn queue etc.) must not hold the harness open


if __name__ == "__main__":
    raise SystemExit(main())
