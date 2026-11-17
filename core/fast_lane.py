"""Hızlı şerit sınıflandırıcı — LLM'siz, disk yazmayan ön kapı.

Amaç: normal sohbeti ve fiziksel etkileşimleri ağır ajan katmanlarından
(router LLM, critic, recovery, repair_loop, veto check) tamamen ayırmak.

`classify()` yalnız regex/mevcut sınıflandırıcıları kullanır; hiçbir durum
mutasyonu yapmaz, veto hakkı tüketmez.
"""
from __future__ import annotations

import re

from core.router import (
    ACTION_HINT_RE,
    FAST_CHAT,
    MEMORY_COMMAND_RE,
    SCHEDULE_RE,
    IntentType,
)

_FOLD = str.maketrans("çğıöşü", "cgiosu")

# Kısa sohbet cümlelerinde geçen komut fiilleri. Bu fiiller varsa router'a
# bırakılır; böylece "video aç" gibi istekler sohbet sanılmaz.
_CMD_WORD_RE = re.compile(
    r"\b(?:a[cç]|kapa|kapat|[cç]al|oynat|ba[sş]lat|[cç]al[ıi][sş]t[ıi]r|"
    r"indir|kur|yaz|t[ıi]kla|g[öo]ster|getir|bul|ara|[cç]o[kğ]alt|"
    r"kopyala|yap[ıi][sş]t[ıi]r|d[üu]zenle|listele|olu[sş]tur|"
    r"de[gğ]i[sş]tir|g[üu]ncelle|kaydet|g[öo]nder|hat[ıi]rlat|zamanla|"
    r"d[üu]zelt|onar|tamir|incele|analiz|kontrol|[cç]evir|hesapla|temizle|sil)\b",
    re.IGNORECASE,
)


_LIVE_DATA_RE = re.compile(
    r"\b(?:hava|dolar|euro|altin|bitcoin|haber|skor)\b.*\b(?:nasil|kac|ne|durum|son|bugun)\b"
    r"|saat\s*kac",
    re.IGNORECASE,
)


def _fold_tr(text: str) -> str:
    return (text or "").replace("İ", "i").replace("I", "ı").casefold().translate(_FOLD)


def classify(text: str) -> str:
    """'chat' | 'command' | 'unknown' döndürür.

    - chat: router/critic/recovery/repair/veto çalışmayacak.
    - command: araç/komut şeridi; güvenlik kapıları korunur.
    - unknown: router'a bırakılır (yanlış sınıflandırma riski yok).
    """
    clean = str(text or "").strip()
    if not clean:
        return "chat"
    folded = _fold_tr(clean)

    if FAST_CHAT.search(clean) or FAST_CHAT.search(folded):
        return "chat"
    if MEMORY_COMMAND_RE.search(clean) and not ACTION_HINT_RE.search(clean):
        return "chat"

    # Veto kapısının saf regex sınıflandırması: check() DEĞİL, yan etkisiz.
    try:
        from core import veto_gate

        if veto_gate.classify(clean) == "command":
            return "command"
    except Exception:
        pass

    if ACTION_HINT_RE.search(clean) or SCHEDULE_RE.search(clean) or SCHEDULE_RE.search(folded):
        return "command"
    if _LIVE_DATA_RE.search(folded):
        return "command"
    if _CMD_WORD_RE.search(folded):
        return "command"

    # Kısa, komut fiili içermeyen, soru/sohbet tonlu mesajlar hızlı şeride girer.
    if len(clean) <= 72 and not _CMD_WORD_RE.search(folded):
        return "chat"

    return "unknown"


def chat_route() -> dict:
    """Router LLM'e hiç gitmeden kullanılacak sohbet rotası."""
    return {"intent": IntentType.CHAT, "needs_tools": False, "query": ""}


def is_chat(text: str) -> bool:
    return classify(text) == "chat"


def is_command(text: str) -> bool:
    return classify(text) == "command"


def is_physical(kind: str) -> bool:
    """Fiziksel etkileşim olayı mı? (Sohbet/araç şeridine düşmemeli.)"""
    k = str(kind or "").strip().lower()
    if k.endswith("_ack"):
        k = k[:-4]
    return k in {
        "headpat", "poke", "grab", "drop", "shake", "harsh_shake",
        "hug", "pat", "sit", "action", "spontaneous", "touch",
    }
