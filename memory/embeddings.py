from collections import OrderedDict
import hashlib
import httpx
import numpy as np

from config.settings import GEMINI_API_KEY
from memory.knowledge import connect, initialize_knowledge

EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768
_HTTP = httpx.Client(timeout=3.5)
_QUERY_CACHE: "OrderedDict[str, np.ndarray]" = OrderedDict()
_MAX_CACHE = 64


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


def embed_query(query: str) -> np.ndarray | None:
    q = (query or "").strip()
    if not q or not GEMINI_API_KEY:
        return None
    if q in _QUERY_CACHE:
        _QUERY_CACHE.move_to_end(q)
        return _QUERY_CACHE[q]

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{EMBED_MODEL}:embedContent"
    payload = {
        "model": f"models/{EMBED_MODEL}",
        "content": {"parts": [{"text": q}]},
        "taskType": "RETRIEVAL_QUERY",
        "outputDimensionality": EMBED_DIM,
    }
    try:
        resp = _HTTP.post(url, headers={"x-goog-api-key": GEMINI_API_KEY}, json=payload)
        if resp.status_code != 200:
            return None
        vec = _normalize_vec((resp.json().get("embedding") or {}).get("values"))
        if vec is not None:
            _QUERY_CACHE[q] = vec
            if len(_QUERY_CACHE) > _MAX_CACHE:
                _QUERY_CACHE.popitem(last=False)
        return vec
    except Exception:
        return None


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
    return saved
