"""Hafif, model bağımsız duygu/jest eşleme motoru.

Riko'nun MiniLM tabanlı `pickers.py` yaklaşımının gömülü-sözlük sürümü:
Türkçe eşanlamlı kümeler + normalize + kelime örtüşmesi/benzerlik skoru.
Ağır bağımlılık (torch/sentence-transformers) gerektirmez.

Kullanım:
    from core import emote_engine
    emote_engine.emotion_of("çok sevindim, harika!")   # -> ("happy", 0.9)
    emote_engine.action_of("hadi dans et")            # -> ("dance", 0.9)
    emote_engine.parse("hem mutluyum hem el sallıyorum")  # -> ("happy", "wave")
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

_EMOTION_LEXICON = {
    "happy": ["mutlu", "mutluyum", "sevinç", "sevindim", "sevinçli", "neşe", "neşeli",
              "harika", "süper", "keyif", "keyifli", "güzel", "sevdim", "bayıldım",
              "hoşuma gitti", "gülümsüyorum", "harikayım", "mükemmel", "yaşasın"],
    "sad": ["üzgün", "üzüldüm", "üzülüyorum", "kötüyüm", "maalesef", "yazık", "hüzün",
            "hüzünlü", "ağlıyorum", "mutsuz", "kırgın", "moralim bozuk", "canım sıkkın"],
    "angry": ["kızgın", "kızgınım", "sinir", "sinirli", "öfke", "bıktım", "yeter",
              "küstüm", "kızdım", "deli oldum", "çıldırdım"],
    "surprised": ["şaşkın", "şaşırdım", "vay", "inanılmaz", "gerçekten mi", "yok artık",
                  "vay be", "şaşırtıcı"],
    "relaxed": ["sakin", "rahat", "huzur", "huzurlu", "dingin", "gevşe", "sorun değil", "sıkıntı yok"],
    "shy": ["utan", "utandım", "kızar", "kızardım", "çekin", "mahcup", "sıkılgan"],
    "smug": ["küstah", "kendinden emin", "ukala", "kibir", "muzip", "şımarık"],
    "neutral": ["normal", "fena değil", "idare eder", "eh işte"],
}

_ACTION_LEXICON = {
    "wave": ["el salla", "el sallıyorum", "selam ver", "selamla", "merhaba de"],
    "jump": ["zıpla", "zıplıyorum", "hopla", "havaya sıçra"],
    "dance": ["dans et", "dans ediyorum", "oyna", "dans"],
    "sit": ["otur", "oturuyorum"],
    "bow": ["eğil", "eğiliyorum", "reverans", "baş eğ"],
    "celebrate": ["kutla", "kutlama", "kutlayalım", "kutluyorum"],
    "flip_forward": ["takla at", "öne takla", "takla atıyorum"],
    "flip_back": ["ters takla", "geri takla"],
    "run": ["koş", "koşuyorum", "hızlı git"],
    "walk": ["yürü", "yürüyorum", "adım at"],
    "turn_around": ["arkana dön", "arkamı dönüyorum", "dön"],
}


def _norm(text: str) -> str:
    t = (text or "").replace("İ", "i").replace("I", "ı").casefold()
    return re.sub(r"\s+", " ", t).strip()


def _match(norm_text: str, lexicon: dict) -> tuple[str | None, float]:
    best = None
    best_score = 0.0
    for key, words in lexicon.items():
        for w in words:
            wn = _norm(w)
            if not wn:
                continue
            if wn in norm_text:
                return key, 1.0
            # Kısmi/benzer yazım (ör. çekimli hâller)
            for token in re.findall(r"[0-9a-zçğıöşü]+", norm_text):
                if len(token) >= 4 and SequenceMatcher(None, token, wn).ratio() >= 0.82:
                    score = 0.7
                    if score > best_score:
                        best, best_score = key, score
    return best, best_score


def emotion_of(text: str) -> tuple[str | None, float]:
    return _match(_norm(text), _EMOTION_LEXICON)


def action_of(text: str) -> tuple[str | None, float]:
    return _match(_norm(text), _ACTION_LEXICON)


def parse(text: str) -> tuple[str | None, str | None]:
    """(emotion, action) döndürür; eşik altındakiler None."""
    emo, es = emotion_of(text)
    act, as_ = action_of(text)
    return (emo if es >= 0.7 else None), (act if as_ >= 0.7 else None)


if __name__ == "__main__":
    samples = [
        "çok sevindim, harika bir gün!",
        "moralim bozuk, üzgünüm",
        "hadi biraz dans edelim",
        "el sallıyorum sana",
        "sakin ol, sorun değil",
        "ne alakası var",
    ]
    for s in samples:
        print(f"{s!r:45} -> emotion={emotion_of(s)} action={action_of(s)}")
