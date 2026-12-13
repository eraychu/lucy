from collections import OrderedDict
import hashlib
import threading
import time

import httpx
import numpy as np

from config.settings import GEMINI_API_KEY
from memory.knowledge import connect, initialize_knowledge

EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768
# Voice turns are usually >5 s apart: httpx's default 5 s keep-alive closed the connection between turns, so every
# query embed paid a fresh TCP+TLS handshake (measured 0.41 s vs 0.29 s on a reused connection, 2026-11-29). A
# connection the server closed meanwhile is retried once on a fresh one (`_post_embed`), never counted as a failure.
_HTTP = httpx.Client(timeout=3.5, limits=httpx.Limits(keepalive_expiry=120.0))
_STALE_CONN = (httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError, httpx.ConnectError)
_QUERY_CACHE: "OrderedDict[str, np.ndarray]" = OrderedDict()
_MAX_CACHE = 64
_CACHE_LOCK = threading.Lock()   # the cache is shared by the turn thread, prefetch and the embed pool

# Failure backoff (engineering): after a timeout/network error/429/5xx/auth error the next query embeds are skipped
# for a short, doubling window, so a dead or slow endpoint does not cost every voice turn the full HTTP timeout.
# Any success resets it; retrieval stays lexical while it is active. A 4xx for one query does not back off.
BACKOFF_BASE_SEC = 15.0
BACKOFF_MAX_SEC = 300.0
_BACKOFF = {"fails": 0, "until": 0.0, "last": ""}
_BACKOFF_LOCK = threading.Lock()

# Bumped after this process writes entity vectors; memory.retrieval keys its matrix cache on it.
_VECTOR_GEN = [0]


def vector_generation() -> int:
    return _VECTOR_GEN[0]


def embed_status() -> dict:
    with _BACKOFF_LOCK:
        return {"fails": _BACKOFF["fails"], "last": _BACKOFF["last"],
                "backoff_sec": round(max(0.0, _BACKOFF["until"] - time.monotonic()), 1)}


def reset_backoff() -> None:
    with _BACKOFF_LOCK:
        _BACKOFF.update(fails=0, until=0.0, last="")


def _note_failure(reason: str) -> None:
    with _BACKOFF_LOCK:
        _BACKOFF["fails"] += 1
        _BACKOFF["last"] = reason
        _BACKOFF["until"] = time.monotonic() + min(BACKOFF_MAX_SEC, BACKOFF_BASE_SEC * 2 ** (_BACKOFF["fails"] - 1))


def _note_success() -> None:
    with _BACKOFF_LOCK:
        _BACKOFF.update(fails=0, until=0.0, last="")


def _backing_off() -> bool:
    with _BACKOFF_LOCK:
        return time.monotonic() < _BACKOFF["until"]


def entity_text(name: str, entity_type: str, description: str) -> str:
    return f"{(name or '').strip()} ({(entity_type or 'other').strip()}): {(description or '').strip()}"


def compute_text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _normalize_vec(values) -> np.ndarray | None:
    if not values:
        return None
    arr = np.asarray(values, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-8:
        return None
    return arr / norm


def cached_query_vector(query: str) -> np.ndarray | None:
    """The vector `embed_query` already computed for this exact text this process (the turn's memory recall pays for
    it), or None. Never makes a network call."""
    q = (query or "").strip()
    with _CACHE_LOCK:
        return _QUERY_CACHE.get(q)


def embed_query(query: str) -> np.ndarray | None:
    q = (query or "").strip()
    if not q or not GEMINI_API_KEY:
        return None
    with _CACHE_LOCK:
        if q in _QUERY_CACHE:
            _QUERY_CACHE.move_to_end(q)
            return _QUERY_CACHE[q]
    if _backing_off():
        return None

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{EMBED_MODEL}:embedContent"
    payload = {
        "model": f"models/{EMBED_MODEL}",
        "content": {"parts": [{"text": q}]},
        "taskType": "RETRIEVAL_QUERY",
        "outputDimensionality": EMBED_DIM,
    }
    try:
        try:
            resp = _HTTP.post(url, headers={"x-goog-api-key": GEMINI_API_KEY}, json=payload)
        except _STALE_CONN:   # a kept-alive connection the server dropped: one retry on a fresh connection
            resp = _HTTP.post(url, headers={"x-goog-api-key": GEMINI_API_KEY}, json=payload)
    except (httpx.HTTPError, OSError) as exc:   # timeout / connection refused / DNS
        _note_failure(type(exc).__name__)
        return None
    code = resp.status_code
    if code != 200:
        if code in (401, 403, 429) or code >= 500:   # every following call would fail too
            _note_failure(f"HTTP {code}")
        return None
    _note_success()
    try:
        vec = _normalize_vec((resp.json().get("embedding") or {}).get("values"))
    except (ValueError, TypeError, AttributeError):   # malformed body
        return None
    if vec is not None:
        with _CACHE_LOCK:
            _QUERY_CACHE[q] = vec
            if len(_QUERY_CACHE) > _MAX_CACHE:
                _QUERY_CACHE.popitem(last=False)
    return vec


def embed_documents_batch(texts: list[str]) -> list[np.ndarray | None]:
    if not texts or not GEMINI_API_KEY:
        return [None] * len(texts)

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{EMBED_MODEL}:batchEmbedContents"
    results: list[np.ndarray | None] = []
    chunk_size = 50
    for i in range(0, len(texts), chunk_size):
        chunk = texts[i:i + chunk_size]
        requests_payload = [
            {
                "model": f"models/{EMBED_MODEL}",
                "content": {"parts": [{"text": t}]},
                "taskType": "RETRIEVAL_DOCUMENT",
                "outputDimensionality": EMBED_DIM,
            }
            for t in chunk
        ]
        try:
            resp = _HTTP.post(
                url,
                headers={"x-goog-api-key": GEMINI_API_KEY},
                json={"requests": requests_payload},
                timeout=15.0,
            )
            if resp.status_code != 200:
                results.extend([None] * len(chunk))
                continue
            embs = resp.json().get("embeddings") or []
            for idx in range(len(chunk)):
                vals = embs[idx].get("values") if idx < len(embs) else None
                results.append(_normalize_vec(vals))
        except Exception:
            results.extend([None] * len(chunk))
    return results


def sync_missing_embeddings(limit: int = 200) -> int:
    if not GEMINI_API_KEY:
        return 0
    initialize_knowledge()
    with connect() as db:
        rows = db.execute("""
            SELECT e.id, e.name, e.entity_type, e.description,
                   ee.text_hash AS old_hash, ee.model AS old_model
            FROM entities e
            LEFT JOIN entity_embeddings ee ON ee.entity_id = e.id
            ORDER BY e.updated_at DESC, e.id DESC
            LIMIT ?
        """, (limit,)).fetchall()

    to_embed = []
    for r in rows:
        txt = entity_text(r["name"], r["entity_type"], r["description"])
        th = compute_text_hash(txt)
        if r["old_hash"] != th or r["old_model"] != EMBED_MODEL:
            to_embed.append((r["id"], txt, th))

    if not to_embed:
        return 0

    vecs = embed_documents_batch([item[1] for item in to_embed])
    saved = 0
    with connect() as db:
        for (eid, _, th), vec in zip(to_embed, vecs):
            if vec is None:
                continue
            db.execute("""
                INSERT INTO entity_embeddings (entity_id, model, dim, text_hash, vector, updated_at)
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(entity_id) DO UPDATE SET
                    model = excluded.model,
                    dim = excluded.dim,
                    text_hash = excluded.text_hash,
                    vector = excluded.vector,
                    updated_at = CURRENT_TIMESTAMP
            """, (eid, EMBED_MODEL, int(vec.shape[0]), th, vec.tobytes()))
            saved += 1
    if saved:
        _VECTOR_GEN[0] += 1
    return saved
