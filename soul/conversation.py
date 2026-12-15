"""Konuşma durumu: çeşitlilik + zaman/bağ gerçekleri (docs/archive/plans-2026-11/LUCY_KARAKTER_PLANI.md §2.1–2.2).

İLKE: Bu modül Lucy'ye CÜMLE yazmaz. Yalnız gerçek durumu bildirir:
  * Lucy'nin kendi son cümlelerinden çıkan konuşma alışkanlıkları ("son 10 cümlenin 6'sı soruyla bitti", tekrar eden
    kalıplar; kalıcı kayıttan, `memory_gist.own_lines_prompt` içinden her konuşma yoluna girer).
  * Düz gerçekler: saat ve Eray'la bağ. Takılma izni / dert ölçümü YOK (eskiden regex ile "kapalı/ölçülü/açık" ve "gece
    2-6 serbest" derdi; ADR-043/044): Eray'ın hâlini anlama katmanının tonu taşır, ne yapılacağına Lucy karar verir.
Ne söyleneceğine LLM karar verir; kod yalnız gerçeği söyler.
"""
from __future__ import annotations

import math
import re
import time
from collections import Counter

_WORD_RE = re.compile(r"[0-9a-zçğıöşüâîû']+")
_TAG_RE = re.compile(r"\[[^\[\]\n]{1,80}\]")

def _clean(text: str) -> str:
    return " ".join(_TAG_RE.sub(" ", str(text or "")).split())


# Lines she said again on request or to finish an interrupted sentence (and live watch commentary) are not her habit:
# the source labels them (`tur`: devam / tekrar / canlı / watch ...); an unknown or missing label is a normal line.
_NOT_HABIT = frozenset({"devam", "tekrar", "canli", "watch"})


def counts_as_habit(label) -> bool:
    """Does a line with this source label show how she speaks? False for a repeat-on-request / resumed-sentence /
    live-watch label (format work: tokens of the label, case and Turkish letters folded; no meaning is read)."""
    toks = _WORD_RE.findall(str(label or "").replace("İ", "i").replace("I", "ı").casefold())
    return not any(t.translate(_ASCII) in _NOT_HABIT for t in toks)


_ASCII = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})


def _first_word(text: str) -> str:
    ws = _WORD_RE.findall(_clean(text).casefold())
    return ws[0] if ws else ""


def _toks(text: str) -> list[str]:
    return _WORD_RE.findall(_clean(text).replace("İ", "i").replace("I", "ı").casefold())


def _stem(w: str) -> str:
    """Turkish endings differ ("oturuyorum" / "oturuyordum"): five letters is enough to see the same word again."""
    return w[:5] if len(w) > 5 else w


def _chunks(lines: list, need: int, offset: int = 0) -> dict:
    """Two- and three-word chunks (by stem) that occur in at least `need` different lines:
    {stems: {"lines": {indexes}, "surface": last spelling, "at": time of the last line}}."""
    found: dict = {}
    for idx, (text, at) in enumerate(lines, start=offset):
        toks = _toks(text)
        seen = set()
        for n in (3, 2):
            for i in range(len(toks) - n + 1):
                span = toks[i:i + n]
                if sum(len(w) for w in span) < 8:   # "bir şey", "ben de": too common to be a habit of hers
                    continue
                key = tuple(_stem(w) for w in span)
                if key in seen:
                    continue
                seen.add(key)
                e = found.setdefault(key, {"lines": set(), "surface": "", "at": None})
                e["lines"].add(idx)
                e["surface"], e["at"] = " ".join(span), at
    return {k: v for k, v in found.items() if len(v["lines"]) >= need}


def _pick_chunks(found: dict, limit: int = 3) -> list:
    """Longest first; a shorter chunk that only lives inside already-picked lines is dropped."""
    picked: list = []
    for key, e in sorted(found.items(), key=lambda kv: (-len(kv[1]["lines"]), -len(kv[0]))):
        if any(e["lines"] <= p["lines"] and (len(key) <= len(p["key"]) or e["lines"] == p["lines"]) for p in picked):
            continue
        picked.append({"key": key, **e})
        if len(picked) >= limit:
            break
    return picked


_LEAN_MIN_LINES = 12   # engineering: below this many lines a word count over them says nothing


def _leaned_words(items: list, shown: set) -> list:
    """Single words she leans on across all the lines handed in (the day's), by the number of lines carrying them. A
    discourse word («zaten», «neyse») comes once or twice in ten lines, so the ten-line view never shows it, yet over an
    evening it becomes a tic (chat eval 2026-12-14: 8 -> 14 in 86 replies after the persona's sharper tone). A fact
    with its count; nothing is banned, nothing is a word list. The floor is the noticing threshold of this sense."""
    if len(items) < _LEAN_MIN_LINES:
        return []
    day: dict = {}
    for text, _at in items:
        for w in {w for w in _toks(text) if len(w) >= 5}:
            e = day.setdefault(_stem(w), [0, w])
            e[0] += 1
            e[1] = w
    floor = max(4, math.ceil(len(items) * 0.1))
    return [f"«{w}» ({n} cümlede)" for n, w in sorted(day.values(), key=lambda e: -e[0])
            if n >= floor and _stem(w) not in shown][:3]


def _span(items: list, now: float | None) -> str:
    """"son N saat içinde " over the timed lines ("" when the lines carry no time)."""
    timed = [a for _t, a in items if a]
    if not timed:
        return ""
    try:
        from core.memory_gist import duration_tr

        t = time.time() if now is None else float(now)
        return f"son {duration_tr(t - min(timed))} içinde "
    except (ImportError, ValueError, TypeError):
        return ""


def variety_line(recent_lines, window: int = 10, now: float | None = None) -> str:
    """Facts about her own speech habits, seen from her recent lines (empty when nothing stands out).

    `recent_lines`: texts, `(text, epoch)` pairs or `(text, epoch, label)` triples, oldest first. Questions, openings and recurring words are judged
    over the last `window` lines; recurring chunks over everything handed in (the day's lines when they carry times).
    Nothing here is a phrase list: whatever she keeps repeating is whatever shows up in her own lines."""
    items = []
    for x in list(recent_lines or []):
        text, at = (x[0], x[1]) if isinstance(x, (tuple, list)) else (x, None)
        if isinstance(x, (tuple, list)) and len(x) > 2 and not counts_as_habit(x[2]):
            continue   # a repeat on request / a resumed sentence: not a habit
        c = _clean(text)
        if c:
            items.append((c, float(at) if at else None))
    if len(items) < 3:
        return ""
    recent = [t for t, _a in items[-window:]]
    notes = []
    q = sum(1 for x in recent if x.rstrip().endswith("?"))
    if q >= max(2, len(recent) // 2 + 1):
        notes.append(f"son {len(recent)} cümlenin {q} tanesi soruyla bitti; bu turda soru sormak zorunda değilsin")
    need = max(2, math.ceil(len(recent) * 0.3))
    openers = Counter(w for w in (_first_word(x) for x in recent) if w)
    rep = [f"«{w}» ({n})" for w, n in openers.most_common(3) if n >= need]
    if rep:
        notes.append("aynı sözcükle başladığın cümleler: " + ", ".join(rep))
    opened = {w for w, n in openers.items() if n >= need}
    words: dict = {}
    for x in recent:
        for w in {w for w in _toks(x) if len(w) >= 5}:
            e = words.setdefault(_stem(w), [0, w])
            e[0] += 1
            e[1] = w
    often_w = [(n, w) for n, w in sorted(words.values(), key=lambda e: -e[0]) if n >= max(3, need) and w not in opened][:3]
    if often_w:
        notes.append("sık dönen sözcüklerin: " + ", ".join(f"«{w}» ({n})" for n, w in often_w))
    lean = _leaned_words(items, {_stem(w) for w in opened} | {_stem(w) for _n, w in often_w})
    if lean:
        notes.append(_span(items, now) + "en çok dönen sözcüklerin: " + ", ".join(lean))
    chunks = _pick_chunks({**_chunks(items[-5:], 2, max(0, len(items) - 5)), **_chunks(items, 3)})
    if chunks:
        timed = [a for _t, a in items if a]
        span, age_tr = "", None
        if timed:
            try:
                from core.memory_gist import age_tr, duration_tr

                t = time.time() if now is None else float(now)
                span = f"son {duration_tr(t - min(timed))} içinde "
            except (ImportError, ValueError, TypeError):
                span, age_tr = "", None
        bits = []
        for c in chunks:
            tail = f"{len(c['lines'])} cümlede"
            if c["at"] and span and age_tr:
                tail += f", en son {age_tr(c['at'], now)}"
            bits.append(f"«{c['surface']}» ({tail})")
        notes.append(span + "tekrarladığın kalıplar: " + ", ".join(bits))
    if not notes:
        return ""
    return "[KONUŞMA ÇEŞİTLİLİĞİ] " + "; ".join(notes) + ". Susmak ya da tek kelime de bir cevaptır."


def last_user_text() -> str:
    """Son kullanıcı mesajı (sohbet geçmişinden, salt okunur)."""
    try:
        from memory.database import get_history
        for m in reversed(get_history(limit=4)):
            if m.get("role") == "user":
                return str(m.get("content") or "")
    except Exception:  # noqa: BLE001 — veritabanı yoksa izin hesaplanır, metin boş sayılır
        return ""
    return ""


_BAG_TR = {"new": "yeni tanışıyorsunuz", "friend": "arkadaşsınız", "close": "yakınsınız", "partner": "çok yakınsınız"}


def prompt_lines(recent_lines=None, *, bond: str, anger: float = 0.0, user_text: str | None = None,
                 hour: int | None = None, minute: int | None = None) -> list[str]:
    """Bilinç bloğuna girecek satırlar: yalnız düz gerçekler (saat, Eray'la bağ). Eray'ın zor bir anda olup olmadığını,
    ciddi mi şakacı mı olduğunu kod ölçmez (ADR-043): bunu anlama katmanının ton etiketi (durum satırı) ve Lucy'nin
    kendi okuyuşu taşır. Konuşma çeşitliliği burada DEĞİL: her konuşma yoluna giren tek kaynak
    `memory_gist.own_lines_prompt` (kalıcı kayıt, `variety_line` ile). `recent_lines`, `anger`, `user_text` yalnız
    eski çağrılar için kalır (öfke zaten duygu bölümünde)."""
    now = time.localtime()
    h = now.tm_hour if hour is None else int(hour)
    m = now.tm_min if minute is None else int(minute)
    return [f"[ZAMAN VE BAĞ] Saat {h:02d}:{m:02d}; Eray'la bağınız: {_BAG_TR.get(str(bond), str(bond))}."]
