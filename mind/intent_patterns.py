"""Niyet sınıflandırma regex'leri — onaylama/reddetme/doldurma/komut/soru."""

import re
from core import config as _config

_ACK_RE = re.compile(
    r"^(?:(?:tamam|peki|evet|olur|güzel|süper|anladım|aynen|iyi|ok|okey|hı hı|hmm|hım)[\s,.!?]*)+$"
)
_FILLER_RE = re.compile(r"^(?:h+m+|h[ıi]m+|ı{2,}|e{2,}|a{2,}|hı\s*hı|m+)[.!?…]*$")
_QUESTION_START_RE = re.compile(
    r"^(?:ne|neden|niye|niçin|nasıl|nerede|nereye|nereden|kim|kime|kimin|hangi|kaç|ne zaman|ne kadar|neresi)(?!\w)"
)
_COMMAND_RE = re.compile(
    r"(?<!\w)(?:kapat|kapa|aç|çal|oynat|başlat|git|bul|ara|araştır|yaz|sil|tıkla|göster|getir|indir|kur|"
    r"çalıştır|gönder|kaydet)"
    r"(?:ır|ir|ur|ür|ar|er|sana|sene|abilir|ebilir)?"
    r"(?:\s+(?:mısın|misin|musun|müsün))?(?!\w)"
)

STT_CONFIRM_LOGPROB = _config.get("stt.confirm_logprob")
_YES_WORDS = ("evet", "aynen", "doğru", "dogru", "tamam", "olur", "yap", "he")
_NO_WORDS = ("hayır", "hayir", "yok", "değil", "degil", "yanlış", "yanlis", "boşver", "bosver", "iptal", "vazgeç", "vazgec")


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


def is_ack(norm_text):
    return bool(_ACK_RE.match(norm_text.strip()))


def is_filler(text: str) -> bool:
    return bool(_FILLER_RE.match(_norm(text)))


def is_question(text: str) -> bool:
    return bool(_QUESTION_START_RE.match(text.strip()) or re.search(r"(?<!\w)(?:mı|mi|mu|mü)[\s?.!]*$", text))


def is_command(text: str) -> bool:
    t = _norm(text).strip()
    if _QUESTION_START_RE.match(t) or re.search(r"(?<!\w)(?:mı|mi|mu|mü)[\s?.!]*$", t):
        return False
    return bool(_COMMAND_RE.search(t))


def stt_needs_confirm(text, conf):
    if not conf:
        return False
    lp = conf.get("avg_logprob")
    if lp is None:
        return False
    nsp = conf.get("no_speech", 0.0) or 0.0
    low = lp < STT_CONFIRM_LOGPROB or (nsp > 0.35 and lp < STT_CONFIRM_LOGPROB + 0.25)
    return bool(low and is_command(text))
