"""Voice-turn memory latency (health slice CL1): embed backoff, embed || SQLite, matrix/text caches, prefetch.take.

Quality contract: every speed-up returns the same memory as a fresh read; nothing is bounded or dropped on success.
"""
from __future__ import annotations

import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
import numpy as np  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class _Resp:
    def __init__(self, code, values=None):
        self.status_code = code
        self._values = values

    def json(self):
        return {"embedding": {"values": self._values}}


def _vec(seed: int) -> np.ndarray:
    v = np.random.default_rng(seed).standard_normal(768).astype(np.float32)
    return v / np.linalg.norm(v)


def test_embed_backoff() -> None:
    from memory import embeddings as E

    calls = []

    def post_fail(*a, **k):
        calls.append(1)
        raise httpx.ConnectTimeout("timeout")

    E.reset_backoff()
    E._QUERY_CACHE.clear()
    with patch.object(E, "GEMINI_API_KEY", "k"), patch.object(E._HTTP, "post", post_fail):
        check("network failure -> None", E.embed_query("bir soru") is None)
        check("backoff skips the next call (no second HTTP timeout)", E.embed_query("başka soru") is None
              and len(calls) == 1, str(calls))
        st = E.embed_status()
        check("backoff is a short engineering window", 0 < st["backoff_sec"] <= E.BACKOFF_BASE_SEC, str(st))
    # a cached query still answers during backoff (memory kept where we have it)
    E._QUERY_CACHE["kedi"] = _vec(1)
    with patch.object(E, "GEMINI_API_KEY", "k"), patch.object(E._HTTP, "post", post_fail):
        check("cached vector served during backoff", E.embed_query("kedi") is not None and len(calls) == 1)
    # window over -> one retry; success resets
    E._BACKOFF["until"] = 0.0
    with patch.object(E, "GEMINI_API_KEY", "k"), \
         patch.object(E._HTTP, "post", lambda *a, **k: _Resp(200, list(_vec(2)))):
        check("success after the window embeds", E.embed_query("yeni soru") is not None)
        check("success resets the backoff", E.embed_status()["fails"] == 0)
    # doubling, capped
    for _ in range(12):
        E._note_failure("x")
    check("backoff capped", E.embed_status()["backoff_sec"] <= E.BACKOFF_MAX_SEC)
    E.reset_backoff()
    # a 400 for one query does not back off; 429/5xx do
    with patch.object(E, "GEMINI_API_KEY", "k"), patch.object(E._HTTP, "post", lambda *a, **k: _Resp(400)):
        E.embed_query("garip girdi")
        check("400 -> no backoff", E.embed_status()["fails"] == 0)
    with patch.object(E, "GEMINI_API_KEY", "k"), patch.object(E._HTTP, "post", lambda *a, **k: _Resp(503)):
        E.embed_query("sunucu çöktü")
        check("503 -> backoff", E.embed_status()["fails"] == 1)
    E.reset_backoff()
    E._QUERY_CACHE.clear()


def _fresh_db():
    from memory import db as _db, knowledge

    tmp = Path(tempfile.mkdtemp(prefix="memlat_")) / "k.db"
    _db.reset_once_for_tests()
    return tmp, knowledge


def _put_vec(knowledge, eid, vec):
    from memory import embeddings as E

    with knowledge.connect() as db:
        db.execute("INSERT OR REPLACE INTO entity_embeddings (entity_id, model, dim, text_hash, vector, updated_at) "
                   "VALUES (?, ?, 768, 'h', ?, CURRENT_TIMESTAMP)", (eid, E.EMBED_MODEL, vec.tobytes()))


def test_embed_overlaps_db() -> None:
    from memory import knowledge as K, retrieval as R

    tmp, knowledge = _fresh_db()
    real_init = K.initialize_knowledge

    def slow_init():
        real_init()
        time.sleep(0.3)   # stands in for a slow SQLite read

    def slow_embed(q):
        time.sleep(0.3)   # stands in for the Gemini round trip
        return _vec(7)

    with patch.object(knowledge, "DB_PATH", tmp), patch.object(R, "schedule_embedding_sync", lambda *a, **k: False):
        knowledge.initialize_knowledge()
        knowledge.upsert_entity("Pamuk", "pet", "Eray'ın beyaz kedisi")
        with patch.object(R, "initialize_knowledge", slow_init), patch.object(R, "embed_query", slow_embed):
            timing = {}
            t = time.perf_counter()
            res = R.retrieve_memory("kedimin adı neydi", timing=timing)
            dt = time.perf_counter() - t
    check("embed runs concurrently with the SQLite read", dt < 0.5, f"{dt:.2f} s (serial would be >= 0.6)")
    check("memory still found", [e["name"] for e in res["entities"]] == ["Pamuk"], str(res["entities"][:1]))
    check("sub-stage timings filled", timing.get("memory_db", 0) >= 0.3 and timing.get("memory_embed", 0) >= 0.3,
          str(timing))


def test_matrix_cache_tracks_changes() -> None:
    from memory import retrieval as R

    tmp, knowledge = _fresh_db()
    q = _vec(11)
    builds = []
    real = R.np.vstack

    def counting_vstack(*a, **k):
        builds.append(1)
        return real(*a, **k)

    with patch.object(knowledge, "DB_PATH", tmp), patch.object(R, "schedule_embedding_sync", lambda *a, **k: False), \
         patch.object(R, "embed_query", lambda s: q), patch.object(R.np, "vstack", counting_vstack):
        knowledge.initialize_knowledge()
        a = knowledge.upsert_entity("Alfa", "other", "zzz")
        b = knowledge.upsert_entity("Beta", "other", "yyy")
        _put_vec(knowledge, a, q)                      # Alfa matches the query vector exactly
        _put_vec(knowledge, b, -q)
        top = lambda: [(e["name"], e["sem_sim"]) for e in R.retrieve_memory("anlamsal bir soru")["entities"]]  # noqa: E731
        first = top()
        top()
        check("semantic hit", first[:1] == [("Alfa", 1.0)], str(first))
        check("matrix built once while vectors are unchanged", len(builds) == 1, str(builds))
        # same-second rewrite of a vector by this process's embedding sync -> generation bump -> rebuild
        _put_vec(knowledge, a, -q)
        _put_vec(knowledge, b, q)
        from memory import embeddings as E
        E._VECTOR_GEN[0] += 1
        after = top()
        check("rewritten vectors are used", after[:1] == [("Beta", 1.0)], str(after))
        # a deleted entity drops out of the matrix
        with knowledge.connect() as db:
            db.execute("DELETE FROM entities WHERE id = ?", (b,))
        gone = top()
        check("deleted entity gone", all(n != "Beta" for n, _ in gone), str(gone))
        # a new vector (count changes) is picked up without any hook
        c = knowledge.upsert_entity("Gama", "other", "xxx")
        _put_vec(knowledge, c, q)
        check("new vector picked up", top()[:1] == [("Gama", 1.0)])


def test_text_memo_never_stale() -> None:
    from memory import retrieval as R

    tmp, knowledge = _fresh_db()
    with patch.object(knowledge, "DB_PATH", tmp), patch.object(R, "schedule_embedding_sync", lambda *a, **k: False), \
         patch.object(R, "embed_query", lambda s: None):
        knowledge.initialize_knowledge()
        knowledge.upsert_entity("Pamuk", "pet", "Eray'ın beyaz kedisi")
        check("first read", [e["name"] for e in R.retrieve_memory("kedimin adı")["entities"]] == ["Pamuk"])
        knowledge.upsert_entity("Pamuk", "pet", "Eray'ın köpeği")   # same second, same row count
        names = [e["name"] for e in R.retrieve_memory("kedimin adı")["entities"]]
        check("changed description is used at once (memo keyed by content)", names == [], str(names))
        check("memo holds only current entities", len(R._TEXT) == 1, str(len(R._TEXT)))


def test_prefetch_never_adds_latency() -> None:
    from core.turn import prefetch

    prefetch.clear()
    gate = threading.Event()
    blockers = [prefetch._POOL.submit(gate.wait, 5) for _ in range(prefetch._POOL._max_workers)]
    try:
        prefetch.start("memory", "kuyrukta", lambda: "geç sonuç")
        t = time.monotonic()
        got = prefetch.take("memory", "kuyrukta", 4.0)
        check("queued job -> MISSING at once (caller goes inline)", got is prefetch.MISSING
              and time.monotonic() - t < 0.1, f"{got!r}")
    finally:
        gate.set()
        for b in blockers:
            b.result(timeout=5)
    prefetch.start("memory", "yavaş", lambda: time.sleep(1.0) or "x")
    time.sleep(0.05)
    check("fuse past -> MISSING (memory recomputed inline, not dropped)",
          prefetch.take("memory", "yavaş", 0.1) is prefetch.MISSING)
    # critic Part 3: a slow-but-succeeding running job past the fuse is waited on, never restarted
    runs = []

    def slow_ok():
        runs.append(1)
        time.sleep(0.6)
        return "aynı iş"

    prefetch.start("memory", "yavaş-başarılı", slow_ok)
    time.sleep(0.05)
    t = time.monotonic()
    got = prefetch.take("memory", "yavaş-başarılı", 0.2, grace=5.0)
    took = time.monotonic() - t
    check("slow job past the fuse -> same job's result (no restart)", got == "aynı iş" and len(runs) == 1,
          f"{got!r} runs={len(runs)}")
    check("waiting on it costs no more than the job itself", took < 0.9, f"{took:.2f}s")
    prefetch.start("memory", "asılı", lambda: time.sleep(1.0) or "z")
    time.sleep(0.05)
    t = time.monotonic()
    got = prefetch.take("memory", "asılı", 0.1, grace=0.2)
    check("hung job past fuse + grace -> MISSING (inline, memory kept)",
          got is prefetch.MISSING and time.monotonic() - t < 0.6, f"{got!r}")
    prefetch.start("memory", "bırak", lambda: "y")
    prefetch.discard("memory")
    check("discard drops the job", prefetch.take("memory", "bırak", 0.1) is prefetch.MISSING)
    # secfix6 LOW 5: a new start for the same name cancels the job it replaces when that has not started (queued)
    prefetch.clear()
    gate = threading.Event()
    blockers = [prefetch._POOL.submit(gate.wait, 5) for _ in range(prefetch._POOL._max_workers)]
    ran: list = []
    try:
        prefetch.start("memory", "eski", lambda: ran.append("eski") or "eski")
        old_fut = prefetch._JOBS["memory"][1]
        prefetch.start("memory", "yeni", lambda: ran.append("yeni") or "yeni")
        check("replaced queued job is cancelled", old_fut.cancelled(), f"{old_fut}")
    finally:
        gate.set()
        for b in blockers:
            b.result(timeout=5)
    check("the new job is the one taken", prefetch.take("memory", "yeni", 2.0) == "yeni" and ran == ["yeni"], str(ran))
    # a running job being replaced finishes; its result is dropped (the old key no longer matches)
    started, release = threading.Event(), threading.Event()

    def running():
        started.set()
        release.wait(2)
        return "çalışan"

    prefetch.start("memory", "çalışan", running)
    started.wait(2)
    prefetch.start("memory", "sonraki", lambda: "sonraki")
    release.set()
    prefetch._JOBS["memory"][1].result(timeout=5)   # `take` cancels a not-yet-started job: let it finish first
    check("replaced RUNNING job is left to finish; the old key now misses", prefetch.take("memory", "çalışan", 0.1)
          is prefetch.MISSING and prefetch.take("memory", "sonraki", 2.0) == "sonraki")


def test_wiring() -> None:
    brain = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    loop = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("ask does not drop memory on a prefetch fuse", 'timeout=MEMORY_PREFETCH_WAIT, default=""' not in brain)
    check("ask waits on a running prefetch past the fuse (grace)", "grace=MEMORY_PREFETCH_GRACE" in brain)
    check("turn_plan sub-stages", '"memory_db", "memory_embed"' in brain)
    i = loop.find("jarvis.prefetch_memory(text)")
    j = loop.find('anlam_box["ev"].wait(4.0)')
    k = loop.find("anlam_box = _take_understanding(carried, text, hints=_hints, typed=bool(remote_cmd))")
    # 2026-12-08 (slice `lat`): the memory recall starts for EVERY voice turn, as soon as the understanding has started
    # (0 of 25 chat turns were prefetched when it started only at the barge-in wait); the barge-in wait then finds it running
    check("prefetch starts right after the understanding starts, before the barge-in wait",
          0 < k < i < j and i - k < 400, f"{k} {i} {j}")
    check("one prefetch start for every voice turn", loop.count("prefetch_memory(") == 1)


def main() -> int:
    for fn in (test_embed_backoff, test_embed_overlaps_db, test_matrix_cache_tracks_changes,
               test_text_memo_never_stale, test_prefetch_never_adds_latency, test_wiring):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - report the crash as a failed check
            import traceback
            traceback.print_exc()
            check(f"{fn.__name__} crashed", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST FAILED.")
        return 1
    print(f"\nMEMORY LATENCY TESTS PASSED ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
