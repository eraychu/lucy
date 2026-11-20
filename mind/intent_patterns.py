"""Sözün BİÇİM işleri — anlam yorumu DEĞİL (ADR-043).

Burada yalnız biçim/sinyal kalır: dolgu sesi süzgeci ("hmm", "ııı"), geçerli konuşma uzunluğu, STT güven sinyali.
Eskiden onay, komut, soru ve evet/hayır kelime listeleri de buradaydı ("tamam" yutucu, komut kalıbıyla STT
teyidi); ne denmek istendiği artık `core/understanding`'den gelir (A3a, A3c).
"""

import re
from core import config as _config

_FILLER_RE = re.compile(r"^(?:h+m+|h[ıi]m+|ı{2,}|e{2,}|a{2,}|hı\s*hı|m+)[.!?…]*$")

STT_CONFIRM_LOGPROB = _config.get("stt.confirm_logprob")


def _norm(text):
    return (text or "").replace("İ", "i").replace("I", "ı").casefold().strip()


def _is_valid_speech(text: str) -> bool:
    if not text:
        return False
    clean = text.strip()
    if len(clean) < 3:
        return False
    if len(set(clean)) == 1 and len(clean) < 5:
        return False
    return True


def is_filler(text: str) -> bool:
    return bool(_FILLER_RE.match(_norm(text)))


def stt_low_confidence(conf) -> bool:
    """Konuşma tanıma bu sözü düşük güvenle mi duydu? Yalnız SİNYAL: anlama katmanına bağlam olarak gider; sözün iş
    isteyip istemediğine ve sorulup sorulmayacağına anlama karar verir (eskiden komut kelime kalıbıydı)."""
    if not conf:
        return False
    lp = conf.get("avg_logprob")
    if lp is None:
        return False
    nsp = conf.get("no_speech", 0.0) or 0.0
    return bool(lp < STT_CONFIRM_LOGPROB or (nsp > 0.35 and lp < STT_CONFIRM_LOGPROB + 0.25))
