"""Deliberate memory hands (Step 5 T6, spec S5.4; AI_HANDOFF §3A, vision §8C.5).

- `remember_fact(metin, etiket="")` ("aklında tut"): writes one entry into Lucy's knowledge store (entities, type
  `note`, with a `remember_fact` source row), reads it back and returns the record id as evidence. No "tuttum" without
  this write (ADR: a command is not proof of success).
- `memory_lookup(sorgu, kaynak="hepsi")`: read-only search over the work records — conversation messages, session
  summaries and memory facts — so Lucy can honestly look up a detail that faded from her emotional memory ("dilimin
  ucunda"). Ranking is token overlap after Turkish folding, joined by the facts nearest by meaning
  (`entity_embeddings`, the recall store) for a fact worded unlike the question (search work, not a decision, ADR-043).

- `recall_period(baslangic, bitis, konu, turler)` (`hatirla` tool): a past day / period from her own records (messages,
  summaries, diary, life-loop journal, missions) as a dated digest with provenance tags and a coverage line per day.

All run only as brain tools (`core/arac/bellek.py`, channel "beyin"): sub-agents never write Lucy's state (Eray 2.15).
Storage is the existing memory DB (`memory/db.py` path rule: tests get a temp DB).
"""
from __future__ import annotations

import hashlib
import sqlite3

from core.jarvis_log import swallowed as _swallowed

KAYNAKLAR = ("hepsi", "konusmalar", "ozetler", "bilgiler")
MAX_METIN = 2000          # engineering: one remembered entry (a fact, not a document; files are for documents)
MAX_AD = 80               # engineering: entity name length when no label is given
SCAN_ROWS = 20000         # engineering: most recent rows scanned per source (search cost bound)
MAX_SONUC = 12            # engineering: results returned to the model (output size)
SNIPPET = 220             # engineering: characters shown around the first hit
NOTE_TYPE = "note"


def _fold(text: str) -> str:
    from memory.retrieval import fold_ascii

    return fold_ascii(str(text or ""))


def _tokens(text: str) -> list[str]:
    """Folded query tokens plus their Turkish stems (formatting only)."""
    from memory.retrieval import stem_tr, tokenize

    out: list[str] = []
    for t in tokenize(text):
        f = _fold(t)
        if len(f) < 2:
            continue
        stem = _fold(stem_tr(t))
        key = stem if len(stem) >= 3 else f
        if key not in out:
            out.append(key)
    return out


def _embed_sync() -> None:
    """Embedding refresh so semantic recall finds the new entry (background; failure is harmless)."""
    try:
        from memory.retrieval import schedule_embedding_sync

        schedule_embedding_sync()
    except Exception:  # noqa: BLE001 — the write is already verified; embeddings are an optimisation
        _swallowed()


def remember_fact(metin: str, etiket: str = "") -> str:
    text = " ".join(str(metin or "").split())
    label = " ".join(str(etiket or "").split())
    if not text:
        return "HATA: Aklımda tutulacak bir şey verilmedi (metin boş)."
    if len(text) > MAX_METIN:
        return (f"HATA: Metin çok uzun ({len(text)} karakter); bellek kısa bilgiler içindir. Uzun içerik için dosyaya "
                f"yaz (write_file).")
    name = label or (text if len(text) <= MAX_AD else text[:MAX_AD].rsplit(" ", 1)[0] + "…")
    from memory import knowledge

    try:
        knowledge.initialize_knowledge()
        eid = knowledge.upsert_entity(name, NOTE_TYPE, text)
        sid = knowledge.add_source("remember_fact", text[:120], hashlib.sha256(text.encode("utf-8")).hexdigest())
        knowledge.link_entity_source(eid, sid, excerpt=text[:500])
        with knowledge.connect() as db:
            row = db.execute("SELECT id, name, description FROM entities WHERE id = ?", (eid,)).fetchone()
    except Exception as exc:  # noqa: BLE001 — DB failure must be reported honestly, never as "kept"
        _swallowed()
        return f"BELLEK YAZMA HATASI: {type(exc).__name__}: {str(exc)[:160]}"
    if row is None or str(row["description"] or "") != text:
        return "DOĞRULANAMADI: kayıt geri okunamadı ya da içerik eşleşmedi. 'Aklımda tuttum' deme."
    _embed_sync()
    return f"BELLEĞE KAYDEDİLDİ (doğrulandı): kayıt #{row['id']} «{row['name']}» — {text[:160]}"


# ---------------------------------------------------------------- lookup
def _score(tokens: list[str], text: str) -> int:
    f = _fold(text)
    return sum(1 for t in tokens if t in f)


def _snippet(tokens: list[str], text: str) -> str:
    t = " ".join(str(text or "").split())
    f = _fold(t)   # fold keeps length for Turkish letters (1:1 map), so indexes line up
    pos = min((f.find(k) for k in tokens if f.find(k) >= 0), default=0)
    start = max(0, pos - SNIPPET // 3)
    cut = t[start:start + SNIPPET]
    return ("…" if start else "") + cut + ("…" if start + SNIPPET < len(t) else "")


def _dialogue_context(hits):
    """Include nearby replies and corrections even when they never repeat the search term."""
    from core.understanding.overheard import split_unsure_row
    from memory import database
    from memory.dialogue import excerpt, spoken_content
    from memory.recall import SESSION_GAP_S

    labels = {int(label.split("#")[1].split(",")[0]): label for _, _, label, _ in hits
              if label.startswith("konuşma #")}
    if not labels:
        return {}
    seen = set(labels)
    lines: dict[int, str] = {}
    with database.connect() as db:
        for mid in labels:
            rows = db.execute(
                "SELECT m.id, m.role, m.content FROM messages m JOIN messages a ON a.id = ? "
                "WHERE m.id BETWEEN a.id - 2 AND a.id + 2 "
                "AND abs(strftime('%s', m.created_at) - strftime('%s', a.created_at)) <= ? ORDER BY m.id",
                (mid, SESSION_GAP_S)).fetchall()
            for rid, role, content in rows:
                content = spoken_content(role, content)
                if rid in seen or not content or split_unsure_row(content)[0]:
                    continue
                seen.add(rid)
                who = "Eray" if role == "user" else "Lucy"
                lines[rid] = f"  [komşu #{rid}, {who}] {excerpt(' '.join(content.split()), 160)}"
                if len(seen) - len(labels) == 12:
                    return lines
    return lines


def _konusmalar(tokens, query=""):
    from memory import database

    with database.connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, "
                   "content TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        rows = db.execute("SELECT id, role, content, created_at FROM messages ORDER BY id DESC LIMIT ?",
                          (SCAN_ROWS,)).fetchall()
    from core.understanding.overheard import split_unsure_row

    from memory import local_dialogue
    from memory.dialogue import spoken_content

    kim = {"user": "Eray", "assistant": "Lucy"}
    eligible = [(rid, role, content, ts) for rid, role, raw, ts in rows
                if (content := spoken_content(role, raw)) and not split_unsure_row(content)[0]]
    nearby = local_dialogue.nearest(query, [(rid, text) for rid, _, text, _ in eligible]) if query else {}
    for rid, role, content, ts in eligible:
        score = _score(tokens, content)
        if score or rid in nearby:
            hint = ", anlamca yakın, eşleşme kesin değil" if not score else ""
            rank = score + nearby.get(rid, 0) if score else 1 + nearby[rid]
            yield rank, str(ts or ""), f"konuşma #{rid}, {str(ts or '')[:16]}, {kim[role]}{hint}", content


def _ozetler(tokens):
    from memory import sessions
    from memory.knowledge import connect

    sessions.initialize_sessions()
    with connect() as db:
        rows = db.execute("SELECT id, summary, created_at FROM session_summaries ORDER BY id DESC LIMIT ?",
                          (SCAN_ROWS,)).fetchall()
    for r in rows:
        s = _score(tokens, r["summary"])
        if s:
            yield s, str(r["created_at"] or ""), f"oturum özeti #{r['id']}, {str(r['created_at'] or '')[:16]}", \
                r["summary"]


def _bilgiler(tokens):
    from memory import knowledge

    knowledge.initialize_knowledge()
    with knowledge.connect() as db:
        rows = db.execute("SELECT id, name, entity_type, description, metadata_json, updated_at FROM entities "
                          "ORDER BY updated_at DESC LIMIT ?", (SCAN_ROWS,)).fetchall()
    for r in rows:
        text = f"{r['name']}: {r['description'] or ''}"
        s = _score(tokens, text)
        if s:
            arsiv = " (arşivde)" if '"archived"' in str(r["metadata_json"] or "") else ""
            yield s, str(r["updated_at"] or ""), f"bilgi #{r['id']} [{r['entity_type']}]{arsiv}", text


_KAYNAK_FN = {"konusmalar": _konusmalar, "ozetler": _ozetler, "bilgiler": _bilgiler}

SEM_MAX = 5          # engineering: facts the meaning search adds
SEM_FLOOR = 0.55     # engineering: below this cosine a fact is not near the question at all (gemini-embedding-001)
SEM_BAND = 0.06      # engineering: facts within this of the nearest one (its similarities are compressed, ~0.5-0.75)


def _anlamsal(q: str) -> list:
    """Facts nearest the question by meaning (`entity_embeddings`, the store recall uses): for a question whose words
    are not in the record ("şehrim neresi" vs "konumu: Hatay"). [] without a query vector or embeddings."""
    from memory import knowledge, retrieval

    knowledge.initialize_knowledge()
    with knowledge.connect() as db:
        ids, mat = retrieval._embedding_matrix(db)
        if mat is None or not ids:
            return []          # no stored vectors: no network call for a query vector either
        vec = retrieval.embed_query(q)
        if vec is None:
            return []
        sims = mat @ vec
        order = sorted(range(len(ids)), key=lambda i: -float(sims[i]))[:SEM_MAX]
        best = float(sims[order[0]])
        pick = [(ids[i], float(sims[i])) for i in order if float(sims[i]) >= max(SEM_FLOOR, best - SEM_BAND)]
        if not pick:
            return []
        rows = {r["id"]: r for r in db.execute(
            f"SELECT id, name, entity_type, description, metadata_json, updated_at FROM entities WHERE id IN "
            f"({','.join('?' for _ in pick)})", [i for i, _s in pick]).fetchall()}
    out = []
    for eid, _sim in pick:
        r = rows.get(eid)
        if r is None:
            continue
        arsiv = " (arşivde)" if '"archived"' in str(r["metadata_json"] or "") else ""
        out.append((0, str(r["updated_at"] or ""), f"bilgi #{r['id']} [{r['entity_type']}]{arsiv}, anlamca yakın",
                    f"{r['name']}: {r['description'] or ''}"))
    return out


def _kimlik(etiket: str) -> str:
    """'bilgi #49 [other] (arşivde), anlamca yakın' -> 'bilgi #49 [other]' (one record listed once)."""
    return etiket.split(",")[0].split(" (")[0]


def _icerik(q: str) -> list[str]:
    """The query's content tokens (its question words dropped: they are not what a record would contain)."""
    from memory.retrieval import STOPWORDS, normalize_tr

    return _tokens(" ".join(w for w in normalize_tr(q).split() if w not in STOPWORDS))


def memory_lookup(sorgu: str, kaynak: str = "hepsi") -> str:
    q = " ".join(str(sorgu or "").split())
    k = str(kaynak or "hepsi").strip().casefold() or "hepsi"
    if not q:
        return "HATA: Ne aranacağı verilmedi (sorgu boş)."
    if k not in KAYNAKLAR:
        return f"HATA: Bilinmeyen kaynak '{kaynak}'. Geçerli: {', '.join(KAYNAKLAR)}."
    tokens = _tokens(q)
    if not tokens:
        return f"SONUÇ YOK: «{q}» aranabilir bir sözcük içermiyor."
    hits: list = []
    errors: list[str] = []
    for ad, fn in _KAYNAK_FN.items():
        if k not in ("hepsi", ad):
            continue
        try:
            hits.extend(_konusmalar(_icerik(q) or tokens, q) if ad == "konusmalar" else fn(tokens))
        except Exception as exc:  # noqa: BLE001 — one unreadable source must not hide the others; reported below
            _swallowed()
            errors.append(f"{ad} okunamadı ({type(exc).__name__})")
    hits = sorted(hits, key=lambda h: (h[0], h[1]), reverse=True)
    # Word overlap alone misses a fact worded differently ("şehrim" vs "konumu: Hatay"; "oyunlarım" vs "Valorant
    # oynamıyordu"), and a conversation that only repeats the question is not an answer. So the facts nearest by meaning
    # join: after the facts / summaries that hold every content word of the question (a strong word match), before the
    # rest; with no strong match they lead.
    if k in ("hepsi", "bilgiler"):
        try:
            sem = _anlamsal(q)
        except Exception as exc:  # noqa: BLE001 — the meaning search is a second path; the word hits still stand
            _swallowed()
            sem = []
            errors.append(f"anlam araması okunamadı ({type(exc).__name__})")
        icerik = _icerik(q) or tokens
        guclu = [h for h in hits if not h[2].startswith("konuşma") and _score(icerik, h[3]) >= len(icerik)]
        ids = {_kimlik(h[2]) for h in guclu}
        sem = [h for h in sem if _kimlik(h[2]) not in ids]
        ids |= {_kimlik(h[2]) for h in sem}
        hits = guclu + sem + [h for h in hits if _kimlik(h[2]) not in ids]
    hits = hits[:MAX_SONUC]
    tail = f" Not: {'; '.join(errors)}." if errors else ""
    if not hits:
        return (f"SONUÇ YOK: «{q}» için taranan kısımda eşleşme bulunamadı ({k}). "
                f"Bu arama tüm geçmişi kapsamaz.{tail}")
    lines = [f"[BELLEK ARAMASI] «{q}» — {len(hits)} kayıt ({k}):"]
    try:
        nearby = _dialogue_context(hits)
    except (sqlite3.Error, OSError, ValueError, TypeError):
        _swallowed()
        nearby = {}
    for _, _, label, text in hits:
        line = f"- [{label}] {_snippet(tokens, text)}"
        if label.startswith("konuşma #"):
            nearby[int(label.split("#")[1].split(",")[0])] = line
        else:
            lines.append(line)
    if nearby:
        lines.append("Konuşma alıntıları eskiden yeniye. Lucy'nin kendi cümlesi söylendiğine kanıt, "
                     "anlatılanın yaşanıp yaşanmadığına değil. Komşu söz başka bir konuya geçebilir. "
                     "Düzeltme veya erteleme yalnız ilgili seçime ait.")
        last = None
        for rid, line in sorted(nearby.items()):
            if last is not None and rid != last + 1:
                lines.append("…")
            lines.append(line)
            last = rid
    return "\n".join(lines) + (f"\n{tail.strip()}" if tail else "")


# ---------------------------------------------------------------- recall of past days
def recall_period(baslangic: str = "", bitis: str = "", konu: str = "", turler=None) -> str:
    """A past day / period ("dün ne yaptık?") from her own records (`memory/recall.py`): a dated, tagged, bounded digest
    with a per-day coverage line. Read-only, no model call."""
    from memory import recall

    try:
        return recall.recall_period(baslangic, bitis, konu, turler)
    except Exception as exc:  # noqa: BLE001 — a store failure is reported honestly, never as "no records"
        _swallowed()
        return f"HATA: geçmiş kayıtları okunamadı ({type(exc).__name__}: {str(exc)[:120]}); 'kayıt yok' demiyorum."


# ---------------------------------------------------------------- forget_memory (one item, reversible)
def _kind_tr(kind: str) -> str:
    from memory import curation

    return curation.KINDS.get(kind, kind)


def forget_memory(tur: str = "", numara: str = "", sorgu: str = "") -> str:
    """Withdraw ONE memory (reversible: it goes to Eray's memory page log and he can bring it back), or, with only a
    description, list the candidates WITHOUT deleting anything so she picks the exact one. Numbers are the ones
    `memory_lookup` prints (`bilgi #12`, `oturum özeti #3`) and the page shows."""
    from memory import curation

    kind = " ".join(str(tur or "").split()).casefold()
    ident = " ".join(str(numara or "").replace("#", " ").split())
    q = " ".join(str(sorgu or "").split())
    if kind and kind not in curation.KINDS:
        return f"HATA: Bilinmeyen tür '{tur}'. Geçerli: {', '.join(curation.KINDS)}."
    if not ident:
        if not q:
            return "HATA: Hangi kaydı unutacağımı belirtmedin (numara ya da bir tarif ver)."
        try:
            found = curation.list_items(kind, q, limit=10)
        except curation.CurationError as exc:
            return f"HATA: {exc}"
        if not found["items"]:
            return f"SONUÇ YOK: «{q}» ile eşleşen bir kayıt bulunamadı; hiçbir şey unutulmadı."
        lines = [f"[ADAYLAR — HİÇBİR ŞEY UNUTULMADI] «{q}» ile eşleşen {found['total']} kayıt (en yeni önce). "
                 "Doğru olanı `tur` + `numara` ile ver:"]
        for it in found["items"]:
            text = " ".join(it["text"].split())
            lines.append(f"- {it['kind']} #{it['id']} «{it['title'][:50]}»: {text[:140]}")
        return chr(10).join(lines)
    if not kind:
        return "HATA: Numarayla unutmak için türü de ver (bilgi, hatira, ozet, izlenim, beceri)."
    item = curation.get_item(kind, ident)
    if item is None:
        return f"SONUÇ YOK: {kind} #{ident} diye bir kayıt yok; hiçbir şey unutulmadı."
    if kind == "bilgi" and " ".join(item["title"].split()).casefold() in curation.PROTECTED:
        return "UNUTMA HATASI: bu kayıt Eray'ın ve benim ana kaydım; yalnız Eray kendi sayfasından değiştirebilir."
    try:
        res = curation.delete(kind, ident, actor="lucy")
    except curation.CurationError as exc:
        return f"UNUTMA HATASI: {exc}"
    except Exception as exc:  # noqa: BLE001 — a store failure is reported honestly, never as "forgotten"
        _swallowed()
        return f"BELLEK YAZMA HATASI: {type(exc).__name__}: {str(exc)[:160]}"
    if curation.get_item(kind, ident) is not None:
        return "DOĞRULANAMADI: kayıt hâlâ yerinde görünüyor. 'Unuttum' deme."
    return (f"UNUTULDU (doğrulandı): {_kind_tr(kind)} #{ident} «{item['title'][:50]}» belleğimden çıktı. Geri alınabilir: "
            f"Eray bellek sayfasından geri getirebilir (değişiklik {res['change']}).")
