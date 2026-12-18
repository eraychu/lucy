import json
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from memory import embeddings as _emb
from memory.embeddings import EMBED_DIM, EMBED_MODEL, embed_query, sync_missing_embeddings
from memory.knowledge import (connect, initialize_knowledge, record_kind, record_private, record_validity,
                              validity_lapsed)

# The query embedding (network) runs next to the SQLite read instead of after it.
_EMBED_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="memory_embed")


STOPWORDS = {
    "acaba", "ama", "aslında", "bana", "bazen", "bazı", "belki", "ben",
    "beni", "benim", "bir", "biz", "bize", "bizi", "bizim", "bu", "bunu",
    "bunun", "çok", "çünkü", "da", "daha", "de", "değil", "diye", "en",
    "eğer", "fakat", "gibi", "göre", "hangi", "hani", "hatta", "hem",
    "henüz", "her", "hiç", "için", "ile", "ise", "işte", "kaç", "kadar",
    "kendi", "kendim", "kim", "kime", "kimi", "kimin", "mı", "mi", "mu",
    "mü", "nasıl", "ne", "neden", "neler", "nerede", "nereye", "neyi",
    "neydi", "niye", "niçin", "o", "olan", "olarak", "oldu", "olur",
    "onu", "onun", "oysa", "peki", "sana", "sen", "seni", "senin",
    "siz", "sizin", "şey", "şeyler", "şimdi", "şu", "şunu", "tüm",
    "var", "ve", "veya", "ya", "yani", "yok", "zaten", "hakkında",
    "ilgili", "konusunda", "hatırlıyor", "musun", "misin", "biliyor",
    "söyle", "anlat", "nedir",
}

TRIVIAL_SKIP = {
    "selam", "slm", "merhaba", "mrb", "hey", "hi", "hello", "tamam",
    "tmm", "ok", "okay", "peki", "olur", "anladım", "evet", "hayır",
    "sağol", "teşekkürler", "teşekkür ederim", "eyvallah", "görüşürüz",
}

SELF_PRONOUNS = {"ben", "beni", "benim", "bana", "kendim", "profilim", "hakkımda"}
HISTORY_HINTS = {"eskiden", "önceden", "önce", "eski", "geçmiş", "geçmişte", "değişmeden", "ilk"}

TYPE_HINTS = {
    "hedef": "goal", "amaç": "goal", "plan": "goal",
    "proje": "project",
    "sağlık": "health", "spor": "health", "vücut": "health",
    "alışkanlık": "habit", "rutin": "habit",
    "tercih": "preference", "sevdiğim": "preference",
    "finans": "finance", "para": "finance", "bütçe": "finance",
    "ilişki": "relationship", "arkadaş": "relationship", "aile": "relationship",
    "yetenek": "skill", "beceri": "skill", "olay": "event",
}

SOFTENING_MAP = {"k": "ğ", "p": "b", "ç": "c", "t": "d"}
TR_ASCII_MAP = str.maketrans("çğıöşü", "cgiosu")


def normalize_tr(text):
    if not text:
        return ""
    return text.replace("İ", "i").replace("I", "ı").casefold()


def fold_ascii(text):
    return normalize_tr(text).translate(TR_ASCII_MAP)


def tokenize(text):
    return re.findall(r"[0-9a-zçğıöşü]+", normalize_tr(text))


def _parse_metadata(raw):
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


# Türkçe iyelik/hâl/çoğul ekleri (uzundan kısaya). "kedimin" → "kedi", "annemin" → "anne":
# embedding yokken (ağ/anahtar yok) leksikal eşleşme kökü yakalasın (eval: memory_recall).
_SUFFIXES = (
    "larının", "lerinin", "ımızın", "imizin", "umuzun", "ümüzün", "ların", "lerin", "ları", "leri",
    "ımın", "imin", "umun", "ümün", "ının", "inin", "unun", "ünün", "sının", "sinin",
    "ımız", "imiz", "umuz", "ümüz", "sını", "sini", "sına", "sine", "ndan", "nden",
    "lar", "ler", "dan", "den", "tan", "ten", "nın", "nin", "nun", "nün", "ını", "ini",
    "ım", "im", "um", "üm", "ın", "in", "un", "ün", "sı", "si", "su", "sü", "da", "de", "ta", "te",
    "ya", "ye", "m", "n", "ı", "i", "u", "ü",
)


def stem_tr(token, min_root=4):
    """En fazla iki ek soyar; kök `min_root`'tan kısa kalacaksa durur (aşırı genelleme yok)."""
    root = token
    for _ in range(2):
        for suf in _SUFFIXES:
            if root.endswith(suf) and len(root) - len(suf) >= min_root:
                root = root[: -len(suf)]
                break
        else:
            break
    return root


def build_variants(token):
    variants = [token]
    stem = stem_tr(token)
    if stem != token:
        variants.append(stem)
    if len(token) >= 4 and token[-1] in SOFTENING_MAP:
        variants.append(token[:-1] + SOFTENING_MAP[token[-1]])
    if len(token) >= 6:
        variants.append(token[:-1])
        variants.append(token[:-2])
    if len(token) >= 7:
        variants.append(token[:5])

    seen = set()
    unique = []
    for item in variants:
        if len(item) >= 3 and item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


# ---- Eksik embedding senkronu: ARKA PLANDA (sohbet turunu asla bloklamaz) ----
# Eskiden yeni kayıt eklenince sonraki turda toplu embedding ağ çağrısı (15 sn'ye kadar)
# sohbetin içinde yapılıyordu; başarısızsa her turda tekrar deneniyordu.
_SYNC = {"running": False, "next_ok": 0.0, "fails": 0, "last": ""}
_SYNC_LOCK = threading.Lock()


def schedule_embedding_sync(sync_fn=None) -> bool:
    """Eksik embedding'leri arka planda tamamla. Aynı anda tek iş; başarısızlıkta geri çekilme."""
    now = time.monotonic()
    with _SYNC_LOCK:
        if _SYNC["running"] or now < _SYNC["next_ok"]:
            return False
        _SYNC["running"] = True
    fn = sync_fn or sync_missing_embeddings

    def _run():
        saved = 0
        try:
            saved = int(fn() or 0)
            _SYNC["last"] = f"{saved} kayıt"
        except Exception as exc:
            _SYNC["last"] = f"hata {type(exc).__name__}"
        finally:
            with _SYNC_LOCK:
                _SYNC["running"] = False
                if saved > 0:
                    _SYNC["fails"] = 0
                    _SYNC["next_ok"] = 0.0
                else:  # ağ yok / anahtar yok / API reddi: her turda tekrar deneme
                    _SYNC["fails"] += 1
                    _SYNC["next_ok"] = time.monotonic() + min(1800.0, 30.0 * (2 ** min(6, _SYNC["fails"])))

    threading.Thread(target=_run, name="memory-embed-sync", daemon=True).start()
    return True


def sync_status() -> dict:
    with _SYNC_LOCK:
        return {**_SYNC, "next_in_sec": round(max(0.0, _SYNC["next_ok"] - time.monotonic()), 1)}


# ---- In-process caches (results identical to a fresh read; they only skip repeated work) ----
# Embedding matrix: rebuilt when the vector set changes. Key = DB path + COUNT/MAX(updated_at)/MAX+SUM(entity_id) over
# the valid vectors of live entities + this process's vector-write generation (same-second rewrites by the embedding
# sync land in this process). Reading the key builds no Python blobs and no matrix.
_MAT_LOCK = threading.Lock()
_MAT = {"key": None, "ids": (), "mat": None}
# Per-entity normalized text, memoized by content (name, description, metadata_json), so it can never go stale; the
# map is rebuilt from the current rows on every call, so deleted entities drop out.
_TEXT_LOCK = threading.Lock()
_TEXT: dict = {}


def invalidate_caches() -> None:
    """Drop the embedding matrix and the per-entity text memo (Eray removed or corrected a memory: the next recall
    rebuilds both from the rows as they are now). Both caches already validate themselves against the rows; this makes
    the removal take effect on the very next read no matter what the validation key happens to collide on."""
    with _MAT_LOCK:
        _MAT.update(key=None, ids=(), mat=None)
    with _TEXT_LOCK:
        _TEXT.clear()


def _db_key() -> str:
    from memory import db as _db, knowledge as _k

    return str(_k.DB_PATH or _db.default_path())


def _embedding_matrix(db):
    """(entity ids, matrix) of the valid vectors of existing entities; cached until they change."""
    sig = db.execute("""
        SELECT COUNT(*), MAX(ee.updated_at), MAX(ee.entity_id), TOTAL(ee.entity_id)
        FROM entity_embeddings ee JOIN entities e ON e.id = ee.entity_id
        WHERE ee.dim = ? AND ee.model = ?
    """, (EMBED_DIM, EMBED_MODEL)).fetchone()
    key = (_db_key(), tuple(sig), _emb.vector_generation())
    with _MAT_LOCK:
        if _MAT["key"] == key:
            return _MAT["ids"], _MAT["mat"]
    rows = db.execute("""
        SELECT ee.entity_id, ee.vector
        FROM entity_embeddings ee JOIN entities e ON e.id = ee.entity_id
        WHERE ee.dim = ? AND ee.model = ?
    """, (EMBED_DIM, EMBED_MODEL)).fetchall()
    ids, vecs = [], []
    for eid, blob in rows:
        if blob:
            arr = np.frombuffer(blob, dtype=np.float32)
            if arr.shape[0] == EMBED_DIM:
                ids.append(eid)
                vecs.append(arr)
    mat = np.vstack(vecs) if vecs else None
    with _MAT_LOCK:
        _MAT.update(key=key, ids=tuple(ids), mat=mat)
    return tuple(ids), mat


def _entity_text(name, description, metadata_json, memo):
    key = (name, description, metadata_json)
    hit = memo.get(key)
    if hit is None:
        name_norm = normalize_tr(name)
        desc_norm = normalize_tr(description)
        hit = (name_norm, desc_norm, fold_ascii(name_norm), fold_ascii(desc_norm),
               frozenset(tokenize(name_norm)), frozenset(tokenize(desc_norm)), _parse_metadata(metadata_json))
    return key, hit


def retrieve_memory(query, max_entities=6, max_neighbors=8, context="", timing=None):
    """`context`: önceki kullanıcı mesajı — yalnız anlamsal sorguya eklenir (\"peki o ne zamandı?\"
    gibi kısa devam sorularında konu kaybolmasın); leksikal eşleşme güncel mesaja bakar.
    `timing`: optional dict; receives `memory_db` / `memory_embed` seconds (turn_plan sub-stages)."""
    """
    Hibrit Geri Çağırma:
    1) Gemini Embedding (anlamsal kosinüs benzerliği)
    2) Türkçe Leksikal / Morfolojik / Bigram skorlama
    3) Geçmiş/Güncel zaman ağırlığı ve sıralı 1-hop grafik komşuları
    """
    cleaned_q = normalize_tr((query or "").strip(".,!?… "))
    if not cleaned_q or cleaned_q in TRIVIAL_SKIP:
        return {"entities": [], "relations": []}

    raw_tokens = tokenize(query)
    if not raw_tokens:
        return {"entities": [], "relations": []}

    has_self_ref = any(t in SELF_PRONOUNS for t in raw_tokens)
    wants_history = any(t in HISTORY_HINTS for t in raw_tokens)
    keywords = [t for t in raw_tokens if t not in STOPWORDS and len(t) >= 3]

    if not keywords and not has_self_ref and len(cleaned_q) < 8:
        return {"entities": [], "relations": []}

    keyword_variants = [(kw, build_variants(kw)) for kw in keywords]
    bigrams = [f"{keywords[i]} {keywords[i+1]}" for i in range(len(keywords) - 1)]

    hint_types = set()
    for _, variants in keyword_variants:
        for variant in variants:
            if variant in TYPE_HINTS:
                hint_types.add(TYPE_HINTS[variant])

    sem_query = query
    ctx = (context or "").strip()
    if ctx and len(raw_tokens) <= 6 and normalize_tr(ctx) != cleaned_q:
        sem_query = f"{ctx[-200:]} / {query}"

    def _timed_embed():
        t = time.perf_counter()
        try:
            return embed_query(sem_query)
        finally:
            if timing is not None:
                timing["memory_embed"] = time.perf_counter() - t

    fut_vec = _EMBED_POOL.submit(_timed_embed)   # the network call overlaps the SQLite read below

    t_db = time.perf_counter()
    try:
        initialize_knowledge()
        with connect() as db:
            rows = db.execute("""
                SELECT e.id, e.name, e.entity_type, e.description, e.metadata_json, e.updated_at,
                       EXISTS(SELECT 1 FROM entity_embeddings ee WHERE ee.entity_id = e.id) AS has_emb
                FROM entities e
            """).fetchall()
            vec_ids, mat = _embedding_matrix(db) if rows else ((), None)
    except sqlite3.Error:
        return {"entities": [], "relations": []}
    finally:
        if timing is not None:
            timing["memory_db"] = time.perf_counter() - t_db

    if not rows:
        return {"entities": [], "relations": []}

    all_entities = [dict(r) for r in rows]

    # Eksik embedding: bu tur leksikal skorla idare et, tamamlama arka planda.
    if any(not e.pop("has_emb") for e in all_entities):
        schedule_embedding_sync()

    try:
        q_vec = fut_vec.result()   # bounded by the embed HTTP timeout; no extra cap (memory is never dropped)
    except Exception:  # noqa: BLE001 - a failed embed only means lexical-only scoring this turn
        q_vec = None
    sim_by_id = {}
    if q_vec is not None and mat is not None:
        sims = mat @ q_vec
        for eid, sim in zip(vec_ids, sims):
            sim_by_id[eid] = float(sim)

    # Loop-invariant folds, computed once per query instead of once per entity.
    bigram_forms = [(bg, fold_ascii(bg)) for bg in bigrams]
    keyword_forms = [(kw, [(v, fold_ascii(v)) for v in variants]) for kw, variants in keyword_variants]

    with _TEXT_LOCK:
        memo = dict(_TEXT)
    fresh = {}
    scored = []
    for entity in all_entities:
        tkey, norm = _entity_text(entity["name"], entity["description"], entity.get("metadata_json"), memo)
        fresh[tkey] = norm
        name_norm, desc_norm, name_fold, desc_fold, name_words, desc_words, meta = norm
        meta = dict(meta)
        status = meta.get("status", "active")
        entity["_meta"] = meta
        entity["status"] = status

        lex_score = 0.0
        for bg, bg_fold in bigram_forms:
            if bg in name_norm or bg_fold in name_fold:
                lex_score += 4.5
            elif bg in desc_norm or bg_fold in desc_fold:
                lex_score += 2.5

        for kw, forms in keyword_forms:
            name_hit = 0.0
            desc_hit = 0.0
            if kw in name_words:
                name_hit = 4.0
            else:
                for variant, v_fold in forms:
                    if variant in name_norm or v_fold in name_fold:
                        name_hit = 2.5
                        break
            if kw in desc_words:
                desc_hit = 2.5
            else:
                for variant, v_fold in forms:
                    if variant in desc_norm or v_fold in desc_fold:
                        desc_hit = 1.5
                        break
            lex_score += name_hit + desc_hit

        if entity["entity_type"] in hint_types:
            lex_score += 2.0

        if has_self_ref and name_norm == "eray":
            lex_score += 3.0 if not keywords else 1.2

        if has_self_ref and status == "active" and entity["entity_type"] in ("goal", "project", "health", "preference"):
            lex_score += 0.6

        sem_sim = sim_by_id.get(entity["id"], 0.0)
        sem_score = max(0.0, (sem_sim - 0.50) * 22.0) if sem_sim >= 0.50 else 0.0

        total_score = lex_score + sem_score
        if lex_score > 0 and sem_score > 0:
            total_score += 1.5  # Hibrit sinerji bonusu

        if total_score > 0:
            if status == "historical" and not wants_history:
                total_score *= 0.60
            elif status == "historical" and wants_history:
                total_score *= 1.15
            entity["score"] = round(total_score, 3)
            entity["sem_sim"] = round(sem_sim, 3)
            scored.append(entity)

    with _TEXT_LOCK:
        _TEXT.clear()
        _TEXT.update(fresh)

    if not scored:
        return {"entities": [], "relations": []}

    scored.sort(
        key=lambda item: (
            True if wants_history else (item.get("status") != "historical"),
            item["score"],
            item["updated_at"] or "",
        ),
        reverse=True,
    )
    top_entities = scored[:max_entities]
    selected_ids = {item["id"] for item in top_entities}

    relations = []
    neighbor_scores = {}

    try:
        with connect() as db:
            placeholders = ",".join("?" for _ in selected_ids)
            rows = db.execute(f"""
                SELECT r.source_entity_id, r.target_entity_id, r.relation_type, r.weight,
                       s.name AS source_name, t.name AS target_name
                FROM relations r
                JOIN entities s ON s.id = r.source_entity_id
                JOIN entities t ON t.id = r.target_entity_id
                WHERE r.source_entity_id IN ({placeholders})
                   OR r.target_entity_id IN ({placeholders})
                ORDER BY r.weight DESC, r.id ASC
            """, (*selected_ids, *selected_ids)).fetchall()

            for row in rows:
                rel = dict(row)
                relations.append(rel)
                for nid in (rel["source_entity_id"], rel["target_entity_id"]):
                    if nid not in selected_ids:
                        ns = float(rel["weight"] or 1.0) + sim_by_id.get(nid, 0.0) * 2.0
                        if nid not in neighbor_scores or ns > neighbor_scores[nid]:
                            neighbor_scores[nid] = ns

            neighbors = []
            if neighbor_scores:
                ordered_nids = sorted(neighbor_scores.keys(), key=lambda x: neighbor_scores[x], reverse=True)[:max_neighbors]
                n_placeholders = ",".join("?" for _ in ordered_nids)
                n_rows = db.execute(f"""
                    SELECT id, name, entity_type, description, metadata_json, updated_at
                    FROM entities
                    WHERE id IN ({n_placeholders})
                """, ordered_nids).fetchall()
                row_map = {r["id"]: r for r in n_rows}
                for nid in ordered_nids:
                    row = row_map.get(nid)
                    if not row:
                        continue
                    item = dict(row)
                    meta = _parse_metadata(item.get("metadata_json"))
                    item["_meta"] = meta
                    item["status"] = meta.get("status", "active")
                    item["is_neighbor"] = True
                    neighbors.append(item)
    except sqlite3.Error:
        neighbors = []

    return {"entities": top_entities + neighbors, "relations": relations}


# Her stable picture of Eray (audit 12-13 cause 3: "Şehrini bilmiyorum" while the DB held "Hatay, İskenderun"): the facts
# about him that do not depend on what this turn asks lead the [HAFIZA] section, so a cap (it cuts the tail) never drops
# them first. Chosen by the learner's own structure, not by words: entities linked to the "Eray" entity, the people,
# habits and skills he has, and the facts linked to one of his habits (the rank of a game he plays). Engineering sizes.
PROFILE_TYPES = ("person", "habit", "skill")
PROFILE_SKIP_TYPES = ("event", "project", "system", "finance")   # transient or work items, not who he is
PROFILE_MAX_CHARS = 4000   # engineering: the compact profile lines (the retrieved records follow in full)
PROFILE_DESC = 110         # engineering: one compact profile line's description


def profile_entities(stable_only: bool = False) -> list[dict]:
    """Active stable facts about Eray, newest first (see the comment above). [] on any read error. `stable_only` (the lean
    prompt's "Eray card"): leaves out the facts linked to one of his habits (a game's rank, a count: time-bound records,
    pulled when a turn asks for them)."""
    try:
        initialize_knowledge()
        with connect() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT id, name, entity_type, description, metadata_json, updated_at FROM entities").fetchall()]
            rels = db.execute("SELECT source_entity_id, target_entity_id FROM relations").fetchall()
    except sqlite3.Error:
        return []
    by_id = {}
    for r in rows:
        r["_meta"] = _parse_metadata(r.get("metadata_json"))
        r["status"] = r["_meta"].get("status", "active")
        # what the record itself says: private ones are pulled only when a turn asks for them, a fact whose validity has
        # run out (a mood of that day, a "for now" older than its horizon) is history, not who he is
        if (r["status"] != "historical" and not record_private(r["_meta"])
                and not validity_lapsed(r["_meta"], r.get("updated_at"))):
            by_id[r["id"]] = r
    eray = {i for i, r in by_id.items() if normalize_tr(r["name"]) == "eray"}
    links = [(int(a), int(b)) for a, b in rels]
    linked = {b for a, b in links if a in eray} | {a for a, b in links if b in eray}
    keep = {i for i, r in by_id.items() if i in eray
            or (r["entity_type"] in PROFILE_TYPES)
            or (i in linked and r["entity_type"] not in PROFILE_SKIP_TYPES)}
    habits = {i for i in keep if by_id[i]["entity_type"] == "habit"}
    of_habit = {o for a, b in links for h, o in ((a, b), (b, a))
                if h in habits and o in by_id and by_id[o]["entity_type"] == "other"}
    if not stable_only:
        keep |= of_habit
    else:   # the card is who he is: a state of these weeks or a dated event is pulled when a turn asks for it
        keep = {i for i in keep if i in eray or record_kind(by_id[i]["_meta"]) not in ("durum", "olay")}

    def group(i: int) -> int:
        """Who he is (facts linked to him) -> what he does (habits, their facts) -> his people -> his preferences."""
        t = by_id[i]["entity_type"]
        if i in eray:
            return 4
        if i in linked and t not in ("habit", "person", "preference"):
            return 0
        if t == "habit" or i in of_habit:
            return 1
        if t == "person":
            return 2
        return 3

    newest = sorted(keep, key=lambda i: str(by_id[i].get("updated_at") or ""), reverse=True)
    return [by_id[i] for i in sorted(newest, key=group)]   # stable: newest first inside a group


def _short(text: str, n: int) -> str:
    t = " ".join(str(text or "").split())
    if len(t) <= n:
        return t
    cut = t[:n].rsplit(" ", 1)[0]
    return (cut or t[:n]) + "…"


_VALIDITY_NOTE = {"simdilik": ", geçici bilgi", "o_gun": ", yalnız o günün bilgisi"}


def _validity_note(entity: dict) -> str:
    """What the record says about how long it holds (""  for lasting and for old rows without the field). A record whose
    own horizon has passed says so: it was true then, not now."""
    meta = entity.get("_meta") or _parse_metadata(entity.get("metadata_json"))
    if validity_lapsed(meta, entity.get("updated_at")):
        return ", süresi geçmiş, artık doğru olmayabilir"
    if meta.get("until") and record_validity(meta) == "simdilik":
        return f", {meta['until']} tarihine kadar geçerli"
    return _VALIDITY_NOTE.get(record_validity(meta), "")


def _entity_line(entity: dict, compact: bool = False) -> str:
    desc = entity.get("description") or "Açıklama yok."
    when = _record_age(entity.get("updated_at")) + _validity_note(entity)
    old = ", ESKİ BİLGİ" if entity.get("status", "active") == "historical" else ""
    if compact:
        return f"- {entity['name']} ({when}): {_short(desc, PROFILE_DESC)}"
    meta = entity.get("_meta") or {}
    history = meta.get("history") or []
    hist_note = ""
    if history:
        last_old = history[-1].get("description", "")
        if last_old:
            hist_note = f" | önceki kayıt: {last_old}"
    return f"- {entity['name']} ({when}{old}): {desc}{hist_note}"


def _asks_anything(query) -> bool:
    """The same skip rule as `retrieve_memory` (a greeting / empty text asks nothing of her memory)."""
    cleaned = normalize_tr((query or "").strip(".,!?… "))
    return bool(cleaned) and cleaned not in TRIVIAL_SKIP and bool(tokenize(query))


# ---- lean turn block (design 2026-12-14 §1 item 8) ----
LEAN_TOP = 3            # engineering: records the lean turn block carries (the rest are pulled)
LEAN_TOP_TOOL = 5       # engineering: the tool lane's block carries two more: a follow-up ("tamam, onu sil") ranks the record that
                        # names the folder 4th (4.9 against 6.8 for a record about a stray word), and a wrong path costs a round
LEAN_SCORE_FLOOR = 4.0  # starting value, tune on the bench: one exact name-word hit (4.0), or a semantic similarity of ~0.68;
                        # a stray word in a description (1.5-2.5) is not worth a place in every prompt. Measured on 16 of his
                        # kinds of sentences against the real records (lexical part only, no embeddings offline): p50 3.5, p75 6.5
LEAN_DESC = 220         # engineering: one record's description in the lean block
CARD_MAX_CHARS = 1500   # engineering: the "Eray card" (static prompt)
_LEAN_BY_QUERY: dict = {}   # query -> (chat lane text, tool lane text) of the SAME retrieval (the full text is built beside it; no second search)
_LEAN_KEEP = 8
_LEAN_LOCK = threading.Lock()


def _lean_text(entities, top: int = LEAN_TOP) -> str:
    """The lean memory section: no profile, no relations; the best `LEAN_TOP` scored records above the floor, descriptions
    cut, age kept ("" when nothing clears the floor: a turn that asks nothing of her memory carries no section)."""
    best = [e for e in entities if not e.get("is_neighbor") and float(e.get("score") or 0.0) >= LEAN_SCORE_FLOOR]
    best.sort(key=lambda e: float(e.get("score") or 0.0), reverse=True)
    if not best:
        return ""
    lines = ["[HAFIZA — bu söze en yakın kayıtlar; eksik olabilir. Her kayıt gününün bilgisidir (yaşı yanında). "
             "Bildiğin kadarı kaydın söylediğidir; yok diye hiç yaşanmadı deme; hatırlamıyorsan söyle.]"]
    for e in best[:top]:
        when = _record_age(e.get("updated_at")) + _validity_note(e)
        old = ", ESKİ BİLGİ" if e.get("status", "active") == "historical" else ""
        lines.append(f"- {e['name']} ({when}{old}): {_short(e.get('description') or 'Açıklama yok.', LEAN_DESC)}")
    return "\n".join(lines)


def _lean_on() -> bool:
    try:
        from core import config

        return bool(config.get("prompt.lean"))
    except Exception:  # noqa: BLE001 - a config read never breaks retrieval
        return False


def take_lean(query, tool: bool = False) -> str:
    """The lean text stored by the retrieval of exactly this `query` ("" = none: lean off, nothing cleared the floor, or the
    memory came from somewhere else). `tool`: the tool lane's longer one."""
    with _LEAN_LOCK:
        return (_LEAN_BY_QUERY.get(query) or ("", ""))[1 if tool else 0]


def _stash_lean(query, text: str, tool_text: str | None = None) -> None:
    with _LEAN_LOCK:
        _LEAN_BY_QUERY.pop(query, None)
        _LEAN_BY_QUERY[query] = (text, text if tool_text is None else tool_text)
        while len(_LEAN_BY_QUERY) > _LEAN_KEEP:
            _LEAN_BY_QUERY.pop(next(iter(_LEAN_BY_QUERY)))


def profile_card(max_chars: int = CARD_MAX_CHARS) -> str:
    """The lean prompt's "Eray card" (static part, so no per-turn cost): the stable facts about him, compact, with no age
    (a changing age would break the prompt cache every day). Bounded; "" when there is none."""
    entities = profile_entities(stable_only=True)
    # a habit's description is a day's note ("şu anda Marvel Rivals oynuyor", "bugün 10 maç"): only its name is stable
    names = [str(p["name"]) for p in entities if p.get("entity_type") == "habit"]
    habit_line = _short("- Alışkanlıkları (adları; ayrıntısı hafızada): " + "; ".join(names), 300) if names else ""
    lines = []
    used = len(habit_line) + 1 if habit_line else 0   # reserved: the card never loses its habit line to the cap
    for p in entities:
        if p.get("entity_type") == "habit":
            continue
        line = f"- {p['name']}: {_short(p.get('description') or 'Açıklama yok.', PROFILE_DESC)}"
        if used + len(line) + 1 > max_chars:
            break
        lines.append(line)
        used += len(line) + 1
    if habit_line:
        lines.append(habit_line)
    if not lines:
        return ""
    return "[ERAY KARTI — onu tanıdığın kalıcı bilgiler; arka plan, konuşulan şeye değmeyen söze girmez]\n" + "\n".join(lines)


def format_memory_context(query, max_entities=6, max_neighbors=8, context="", timing=None, lean=False):
    data = retrieve_memory(query, max_entities=max_entities, max_neighbors=max_neighbors, context=context,
                           timing=timing)
    entities = data["entities"]
    relations = data["relations"]
    if lean:   # the lean section of this retrieval, returned directly (no profile, no relations)
        return _lean_text(entities)
    if _lean_on():   # the lean turn block reads this retrieval's lean text (`take_lean`); the text returned stays as ever
        _stash_lean(query, _lean_text(entities), _lean_text(entities, LEAN_TOP_TOOL))
    profile = profile_entities() if _asks_anything(query) else []

    if not entities and not profile:
        return ""

    # 2026-12-08 (live review): every record was labelled "güncel" with a raw UTC stamp, so "şu anki Gold 1 rank'ı"
    # written 9 days earlier reached her as the present ("Gold 1'de kafayı yeme" to a man about to play another game).
    # A memory is now given as what it is: something written on a day, with its age; its "bugün / şu an" are that day's.
    # 2026-12-14 (chat eval O2): the "inventions" were real records shown every turn (the profile) and pulled into talk
    # they had nothing to do with ("Men's Physique" on a 5 km run, then on salty pasta). What a record is, said plainly:
    # background she knows him by, its exact words the limit of what she knows.
    lines = ["[HAFIZA — Eray hakkında kayıtlı bildiklerin; kayıtların eksiktir. Her kayıt yazıldığı günün bilgisidir, "
             "içindeki «bugün», «şu an» o günü anlatır; kaydın yaşı yanında yazar. Bunlar onu tanıdığın arka plan: "
             "konuşulan şeye değmeyen bir kayıt söze girmez. Bildiğin, kaydın kendi söylediği kadardır; kaydın "
             "söylemediği bir ayrıntıyı tamamlamazsın, emin değilsen öyle söylersin. Bir şeyin kayıtlarda bulunmaması "
             "hiç söylenmediği ya da yaşanmadığı anlamına gelmez; hatırlayamadığında kendi hatırlayamadığını söyler, "
             "onun neyi söyleyip söylemediğine hüküm vermezsin.]"]

    # Stable facts first: those this turn retrieved in full, then the rest of the profile compact (bounded); then the
    # other retrieved records. Each record appears once.
    prof_ids = {p["id"] for p in profile}
    shown: set = set()
    for entity in entities:
        if entity["id"] in prof_ids and entity["id"] not in shown:
            lines.append(_entity_line(entity))
            shown.add(entity["id"])
    used = 0
    for p in profile:
        if p["id"] in shown:
            continue
        line = _entity_line(p, compact=True)
        if used + len(line) > PROFILE_MAX_CHARS:
            break
        lines.append(line)
        used += len(line) + 1
        shown.add(p["id"])
    for entity in entities:
        if entity["id"] not in shown:
            lines.append(_entity_line(entity))
            shown.add(entity["id"])

    if relations:
        lines.append("Bağlantılar: " + "; ".join(
            f"{rel['source_name']} → {rel['relation_type']} → {rel['target_name']}" for rel in relations))

    return "\n".join(lines)


def _record_age(updated_at) -> str:
    """'29.11, 9 gün önce' from the DB's UTC stamp ('kayıt tarihi bilinmiyor' when unreadable)."""
    from datetime import datetime, timezone

    try:
        t = datetime.strptime(str(updated_at)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).astimezone()
    except (TypeError, ValueError):
        return "kayıt tarihi bilinmiyor"
    days = (datetime.now(timezone.utc).astimezone().date() - t.date()).days
    ago = "bugün" if days <= 0 else ("dün" if days == 1 else f"{days} gün önce")
    return f"{t:%d.%m}, {ago}"
