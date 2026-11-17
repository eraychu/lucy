import json
from core.jarvis_log import swallowed as _swallowed
import re
import sqlite3
import threading
import time
import numpy as np

from memory.embeddings import EMBED_DIM, EMBED_MODEL, embed_query, sync_missing_embeddings
from memory.knowledge import connect, initialize_knowledge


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


def retrieve_memory(query, max_entities=6, max_neighbors=8, context=""):
    """`context`: önceki kullanıcı mesajı — yalnız anlamsal sorguya eklenir (\"peki o ne zamandı?\"
    gibi kısa devam sorularında konu kaybolmasın); leksikal eşleşme güncel mesaja bakar."""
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

    try:
        initialize_knowledge()
        with connect() as db:
            rows = db.execute("""
                SELECT e.id, e.name, e.entity_type, e.description, e.metadata_json, e.updated_at,
                       ee.vector AS emb_vector, ee.dim AS emb_dim, ee.model AS emb_model
                FROM entities e
                LEFT JOIN entity_embeddings ee ON ee.entity_id = e.id
            """).fetchall()
    except sqlite3.Error:
        return {"entities": [], "relations": []}

    if not rows:
        return {"entities": [], "relations": []}

    all_entities = [dict(r) for r in rows]

    # Eksik embedding: bu tur leksikal skorla idare et, tamamlama arka planda.
    if any(e.get("emb_vector") is None for e in all_entities):
        schedule_embedding_sync()

    sem_query = query
    ctx = (context or "").strip()
    if ctx and len(raw_tokens) <= 6 and normalize_tr(ctx) != cleaned_q:
        sem_query = f"{ctx[-200:]} / {query}"
    q_vec = embed_query(sem_query)
    sim_by_id = {}
    if q_vec is not None:
        vec_ids = []
        vec_list = []
        for e in all_entities:
            blob = e.get("emb_vector")
            if blob and e.get("emb_dim") == EMBED_DIM and e.get("emb_model") == EMBED_MODEL:
                arr = np.frombuffer(blob, dtype=np.float32)
                if arr.shape[0] == EMBED_DIM:
                    vec_ids.append(e["id"])
                    vec_list.append(arr)
        if vec_list:
            mat = np.vstack(vec_list)
            sims = mat @ q_vec
            for eid, sim in zip(vec_ids, sims):
                sim_by_id[eid] = float(sim)

    scored = []
    for entity in all_entities:
        meta = _parse_metadata(entity.get("metadata_json"))
        status = meta.get("status", "active")
        entity["_meta"] = meta
        entity["status"] = status

        name_norm = normalize_tr(entity["name"])
        desc_norm = normalize_tr(entity["description"])
        name_fold = fold_ascii(name_norm)
        desc_fold = fold_ascii(desc_norm)

        name_words = set(tokenize(name_norm))
        desc_words = set(tokenize(desc_norm))

        lex_score = 0.0
        for bg in bigrams:
            bg_fold = fold_ascii(bg)
            if bg in name_norm or bg_fold in name_fold:
                lex_score += 4.5
            elif bg in desc_norm or bg_fold in desc_fold:
                lex_score += 2.5

        for kw, variants in keyword_variants:
            name_hit = 0.0
            desc_hit = 0.0
            if kw in name_words:
                name_hit = 4.0
            else:
                for variant in variants:
                    v_fold = fold_ascii(variant)
                    if variant in name_norm or v_fold in name_fold:
                        name_hit = 2.5
                        break
            if kw in desc_words:
                desc_hit = 2.5
            else:
                for variant in variants:
                    v_fold = fold_ascii(variant)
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


def format_memory_context(query, max_entities=6, max_neighbors=8, context=""):
    data = retrieve_memory(query, max_entities=max_entities, max_neighbors=max_neighbors, context=context)
    entities = data["entities"]
    relations = data["relations"]

    if not entities:
        return ""

    lines = [
        "[HAFIZA BAĞLAMI - SECOND BRAIN]",
        "Aşağıdaki kayıtlar Eray'ın kalıcı bilgi grafiğinden çekildi.",
        "ESKİ / GEÇMİŞ BİLGİ etiketli kayıtları güncel durum sanma; geçmişte öyle olduğunu bil ama güncel (active) olanı esas al.",
        "Sadece burada yazanları veya sohbet geçmişindeki doğrulanmış bilgileri kullan; eksik bilgi uydurma.",
        "",
        "İlgili Kayıtlar:",
    ]

    for entity in entities:
        tag = "ilişkili" if entity.get("is_neighbor") else "eşleşen"
        status = entity.get("status", "active")
        status_tag = "ESKİ / GEÇMİŞ BİLGİ" if status == "historical" else "güncel"
        desc = entity.get("description") or "Açıklama yok."
        updated = entity.get("updated_at") or "bilinmiyor"

        meta = entity.get("_meta") or {}
        history = meta.get("history") or []
        hist_note = ""
        if history:
            last_old = history[-1].get("description", "")
            if last_old:
                hist_note = f" | önceki kayıt: {last_old}"

        lines.append(
            f"- {entity['name']} ({entity['entity_type']}, {tag}, {status_tag}, güncelleme: {updated}): {desc}{hist_note}"
        )

    if relations:
        lines.append("")
        lines.append("Bağlantılar:")
        for rel in relations:
            lines.append(f"- {rel['source_name']} --[{rel['relation_type']}]--> {rel['target_name']}")

    return "\n".join(lines)
