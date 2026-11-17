"""Hızlı "bu söz Lucy'ye mi söylendi?" sezgisi (LLM'siz, düşük gecikme).

Kural: belirsizse Lucy'ye söylenmiş kabul edilir. Yalnız AÇIK durumlar başkasına sayılır:
  * boş / dolgu ("hmm", "ııı") / salt onay ("tamam", "evet") cümleleri,
  * cümle BAŞINDA başka birine seslenme: "Anne, kapıyı kapat", "Abi bir bakar mısın",
    ya da ayarlardaki ev halkı isimleri (`addressee.other_names`): "Ahmet, gel buraya",
  * "sana söylemedim" gibi açık geri çekilme.

Bilinçli olarak YAPILMAYANLAR (eski hatalar):
  * Virgülden önceki her ilk kelimeyi isim saymak — "Pfff, …", "Alkış, …", "Yo, …" yutuluyordu.
  * Cümle içinde "anne/baba" geçmesini başkasına konuşma saymak — "Lucy senin annen var mı",
    "bu köpeğin annesi çok tatlıymış" Lucy'ye söylenmiştir.
Lucy'nin adı geçerse her zaman Lucy'ye.
"""
from __future__ import annotations

import re

_ALIASES = ("lucy", "jarvis", "kano")
_ACK_RE = re.compile(
    r"^(?:(?:tamam|peki|evet|olur|güzel|süper|anladım|aynen|iyi|ok|okey|hı hı|hmm|hım)[\s,.!?]*)+$"
)
_FILLER_RE = re.compile(r"^(?:h+m+|h[ıi]m+|ı{2,}|e{2,}|a{2,}|hı\s*hı|m+)[.!?…]*$")
# Cümle BAŞINDA tek başına seslenme sayılan hitaplar ("Anne kapıyı kapat", "Abi bak").
_VOCATIVES = (
    "anne", "anneciğim", "baba", "babacığım", "abi", "abla", "kanka", "hocam", "öğretmenim",
    "çocuklar", "millet", "beyler", "hanımlar",
)
# İyelikli/çoğul biçimler ancak ardından VİRGÜL gelirse seslenmedir ("Annem, bak" ama "annem gelecek" değil).
_COMMA_VOCATIVES = (
    "annem", "babam", "abim", "ablam", "kardeş", "kardeşim", "arkadaş", "arkadaşım", "arkadaşlar", "komşu",
)
_WITHDRAW_RE = re.compile(r"\bsana\s+(?:söylemedim|demiyorum|değil)\b")
_FIRST_WORD_RE = re.compile(r"^([a-zçğıöşü]+)")


def _norm(text: str) -> str:
    return (text or "").replace("İ", "i").replace("I", "ı").casefold().strip()


def _other_names() -> set[str]:
    """Ayarlardaki ev halkı/arkadaş isimleri (virgülle ayrılmış)."""
    try:
        from core import config

        raw = str(config.get("addressee.other_names") or "")
    except Exception:
        raw = ""
    return {_norm(n) for n in raw.split(",") if n.strip()}


def reason_not_for_jarvis(text: str) -> str:
    """Lucy'ye söylenmediyse kısa neden; söylendiyse "" döndürür (loglama için)."""
    s = _norm(text)
    if not s or len(s) < 3:
        return "boş/çok kısa"
    bare = s.strip(" .!?…,")
    if _FILLER_RE.match(bare):
        return "dolgu sesi"
    if _ACK_RE.match(bare):
        return "salt onay"
    if any(alias in s for alias in _ALIASES):
        return ""
    if _WITHDRAW_RE.search(s):
        return "açık geri çekilme ('sana söylemedim')"
    m = _FIRST_WORD_RE.match(s)
    first = m.group(1) if m else ""
    comma = bool(m) and s[m.end():m.end() + 2].lstrip().startswith(",")
    if first in _VOCATIVES or (first in _COMMA_VOCATIVES and comma):
        return f"başka birine seslenme ('{first}')"
    if first and first in _other_names():
        return f"bilinen kişiye seslenme ('{first}')"
    return ""


def is_for_jarvis(text: str) -> bool:
    return reason_not_for_jarvis(text) == ""
