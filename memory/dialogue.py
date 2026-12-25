"""Local, extractive recall for the gap before the live chat window."""
import sqlite3
from collections import Counter

from core.jarvis_log import swallowed
from memory import database


def spoken_content(role: str, content: str) -> str:
    """Only dialogue can be a quotation. Clean before ranking, cropping or pairing adjacent rows."""
    text = str(content or "")
    if text.startswith("[claudetest]") or role not in ("assistant", "user"):
        return ""
    if role == "user":
        return text
    if text.startswith("[Arka Plan Özeti] "):
        return ""
    from core.turn.display import visible

    return visible(text) if "[" in text else text


def excerpt(text: str, cap: int) -> str:
    """Preserve both the premise and the final revision under the same budget."""
    if len(text) <= cap:
        return text
    tail = cap // 2
    return text[:cap - tail - 3] + " … " + text[-tail:]


def _terms(text, prefixes=None):
    from memory.retrieval import fold_ascii, stem_tr, tokenize

    return {fold_ascii(stem_tr(t, min_root=5)) for t in tokenize(text) if len(t) >= 5
            and (prefixes is None or fold_ascii(t[:5]) in prefixes)}


def select(rows, terms):
    """Rank anchors, keep the exchange around each, including an unlabelled follow-up."""
    from core.understanding.overheard import split_unsure_row

    rows = [(role, text) for role, raw in rows if (text := spoken_content(role, raw))]
    prefixes = {t[:5] for t in terms}
    matches = [terms & _terms(content, prefixes) if role in ("user", "assistant")
               and not split_unsure_row(content)[0] else set() for role, content in rows]
    counts = Counter(t for hit in matches for t in hit)
    scores = []
    for i, hit in enumerate(matches):
        rare = {t for t in hit if counts[t] <= 3}
        if len(rare) >= 2 or any(len(t) >= 7 for t in rare):
            scores.append((sum(len(t) / counts[t] for t in sorted(rare)), i))
    chosen: set[int] = set()
    # Include the most recent related exchange alongside the best match.
    order = sorted(scores, reverse=True)
    for _, i in order[:1] + scores[-1:]:
        if i in chosen:
            continue
        start = i - 1 if i and rows[i][0] == "assistant" else i
        chosen.update(range(start, min(start + 4, len(rows))))

    result = []
    for i in sorted(chosen):
        role, content = rows[i]
        if role == "user" and split_unsure_row(content)[0]:
            continue
        if content and role in ("user", "assistant"):
            result.append({"role": role, "content": excerpt(content, 180)})
    return result


def earlier(query, base, end, recent=()):
    """No cross-session search, overheard words, trails, persistent cache or extra model."""
    if base is None or end is None or end <= base:
        return []
    try:
        terms = _terms(str(query)[:1500])
        # A subject already in view needs no second copy. Ignore the just-saved question.
        for content in recent:
            if content != query and terms:
                terms.difference_update(_terms(content, {t[:5] for t in terms}))
        if not any(len(t) >= 7 for t in terms) and len(terms) < 2:
            return []
        with database.connect() as db:
            rows = db.execute("SELECT role, content FROM messages WHERE id > ? AND id <= ? "
                              "ORDER BY id DESC LIMIT 240", (base, end)).fetchall()
        return select(rows[::-1], terms)
    except (sqlite3.Error, OSError, ValueError, TypeError):
        swallowed()
        return []
