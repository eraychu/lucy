"""Hızlı "bu söz Jarvis'e mi söylendi?" sezgileri.

Canlı sesli sohbette her duyulan cümle Jarvis'e bir komut değildir. Özellikle
başka bir kişiye söylenen kısa cümlelerde Jarvis'in araya girmemesi gerekir.
Bu modül LLM çağırmadan, düşük gecikmeyle bariz durumları ayırır.
"""
import re

_ALIASES = ("lucy", "jarvis", "kano", "kuzu", "kuzum", "canım", "aşkım")
_ACK_RE = re.compile(
    r"^(?:(?:tamam|peki|evet|olur|güzel|süper|anladım|aynen|iyi|ok|okey|hı hı|hmm|hım)[\s,.!?]*)+$"
)
_FILLER_RE = re.compile(r"^(?:h+m+|h[ıi]m+|ı{2,}|e{2,}|a{2,}|hı\s*hı|m+)[.!?…]*$")
_OTHER_START_RE = re.compile(
    r"^(?:anne|annem|anneciğim|baba|babam|babacığım|abi|abim|abla|ablam|"
    r"kardeş|kardeşim|arkadaş|arkadaşım|arkadaşlar|kanka|komşu|hocam|öğretmenim|"
    r"doktor|çocuklar|millet|beyler|hanımlar)\b",
    re.I,
)
_OTHER_RE = re.compile(
    r"\b(?:anne|baba|abi|abla|annem|babam|anneme|babama|kardeşim|arkadaşım|arkadaşlar|kankam)\b",
    re.I,
)
_SECOND_RE = re.compile(r"\b(?:sen|seni|sana|senin|seninle|sende|senden)\b", re.I)
_QUESTION_RE = re.compile(
    r"^(?:ne|neden|niye|niçin|nasıl|nerede|nereye|nereden|kim|kime|kimin|"
    r"hangi|kaç|ne zaman|ne kadar|neresi|naber|nasılsın)\b|\?\s*$",
    re.I,
)
_COMMAND_RE = re.compile(
    r"(?<!\w)(?:kapat|kapa|aç|çal|oynat|başlat|git|bul|ara|araştır|yaz|sil|"
    r"tıkla|göster|getir|indir|kur|çalıştır|gönder|kaydet|at|bak|söyle|anlat)"
    r"(?:ır|ir|ur|ür|ar|er|sana|sene|abilir|ebilir)?"
    r"(?:\s+(?:mısın|misin|musun|müsün))?(?!\w)",
    re.I,
)
_LEADING_NAME_RE = re.compile(r"^([a-zçğıöşü]{2,})\s*,?", re.I)
_NON_NAMES = {
    "bugün", "yarın", "dün", "bir", "bu", "şu", "o", "evet", "hayır", "tamam",
    "peki", "iyi", "güzel", "tabii", "belki", "sonra", "şimdi", "hmm", "hı",
    "anne", "annem", "baba", "babam", "abi", "abla", "kardeş", "arkadaş",
    "kanka", "hocam", "millet", "beyler", "hanımlar",
}

def _norm(text: str) -> str:
    return (text or "").replace("İ", "i").replace("I", "ı").casefold().strip()

def is_for_jarvis(text: str) -> bool:
    """Bariz şekilde Jarvis'e söylenmemiş/boş cümlelerde False döndürür.

    Amaç "her cümleyi komut sayma" değil; yalnızca boş, dolgu, onay veya açıkça
    başka bir muhataba yönelmiş sözlerde Jarvis'in cevabı bölmesini engellemek.
    Belirsiz cümlelerde Jarvis'e söylenmiş kabul edilir (canlı sohbet akışı bozulmasın).
    """
    s = _norm(text)
    if not s or len(s) < 3:
        return False
    if _FILLER_RE.match(s.strip(" .!?…,")) or _ACK_RE.match(s.strip(" .!?…,")):
        return False
    if any(alias in s for alias in _ALIASES):
        return True
    # "Anne, kapıyı kapat" gibi başka birine seslenme: cümle komut içerse bile Jarvis'e değil.
    if _OTHER_START_RE.match(s):
        return False
    # "sana söylemedim" gibi açık geri çekilme.
    if re.search(r"\bsana\s+(?:söylemedim|demiyorum|değil)\b", s):
        return False
    # "Ahmet, ne yapıyorsun?" gibi başka bir ada seslenme; soru/komuttan önce bak.
    # Yaygın zaman/bağlaç sözcüklerini ("bugün, ...", "tamam, ...") dışla.
    m = _LEADING_NAME_RE.match(s)
    if m and m.group(1) not in _NON_NAMES:
        return False
    # Başka kişiden söz eden, soru/komut/ikinci şahıs içermeyen cümle: ortam konuşması.
    if _OTHER_RE.search(s) and not (_QUESTION_RE.search(s) or _SECOND_RE.search(s) or _COMMAND_RE.search(s)):
        return False
    if _QUESTION_RE.search(s) or _SECOND_RE.search(s) or _COMMAND_RE.search(s):
        return True
    return True
"""Hızlı "bu söz Jarvis'e mi söylendi?" sezgileri.

Canlı sesli sohbette her duyulan cümle Jarvis'e bir komut değildir. Özellikle
başka bir kişiye söylenen kısa cümlelerde Jarvis'in araya girmemesi gerekir.
Bu modül LLM çağırmadan, düşük gecikmeyle bariz durumları ayırır.
"""
import re

_ALIASES = ("lucy", "jarvis", "kano")
_ACK_RE = re.compile(
    r"^(?:(?:tamam|peki|evet|olur|güzel|süper|anladım|aynen|iyi|ok|okey|hı hı|hmm|hım)[\s,.!?]*)+$"
)
_FILLER_RE = re.compile(r"^(?:h+m+|h[ıi]m+|ı{2,}|e{2,}|a{2,}|hı\s*hı|m+)[.!?…]*$")
_OTHER_START_RE = re.compile(
    r"^(?:anne|annem|anneciğim|baba|babam|babacığım|abi|abim|abla|ablam|"
    r"kardeş|kardeşim|arkadaş|arkadaşım|arkadaşlar|kanka|komşu|hocam|öğretmenim|"
    r"doktor|çocuklar|millet|beyler|hanımlar)\b",
    re.I,
)
_OTHER_RE = re.compile(
    r"\b(?:annem|babam|anneme|babama|kardeşim|arkadaşım|arkadaşlar|kankam)\b",
    re.I,
)
_SECOND_RE = re.compile(r"\b(?:sen|seni|sana|senin|seninle|sende|senden)\b", re.I)
_QUESTION_RE = re.compile(
    r"^(?:ne|neden|niye|niçin|nasıl|nerede|nereye|nereden|kim|kime|kimin|"
    r"hangi|kaç|ne zaman|ne kadar|neresi|naber|nasılsın)\b|\?\s*$",
    re.I,
)
_COMMAND_RE = re.compile(
    r"(?<!\w)(?:kapat|kapa|aç|çal|oynat|başlat|git|bul|ara|araştır|yaz|sil|"
    r"tıkla|göster|getir|indir|kur|çalıştır|gönder|kaydet|at|bak|söyle|anlat)"
    r"(?:ır|ir|ur|ür|ar|er|sana|sene|abilir|ebilir)?"
    r"(?:\s+(?:mısın|misin|musun|müsün))?(?!\w)",
    re.I,
)
_LEADING_NAME_RE = re.compile(r"^([a-zçğıöşü]{2,})\s*,", re.I)
_NON_NAMES = {
    "bugün", "yarın", "dün", "bir", "bu", "şu", "o", "evet", "hayır", "tamam",
    "peki", "iyi", "güzel", "tabii", "belki", "sonra", "şimdi", "hmm", "hı",
    "anne", "annem", "baba", "babam", "abi", "abla", "kardeş", "arkadaş",
    "kanka", "hocam", "millet", "beyler", "hanımlar",
}


def _norm(text: str) -> str:
    return (text or "").replace("İ", "i").replace("I", "ı").casefold().strip()


def is_for_jarvis(text: str) -> bool:
    """Bariz şekilde Jarvis'e söylenmemiş/boş cümlelerde False döndürür.

    Amaç "her cümleyi komut sayma" değil; yalnızca boş, dolgu, onay veya açıkça
    başka bir muhataba yönelmiş sözlerde Jarvis'in cevabı bölmesini engellemek.
    Belirsiz cümlelerde Jarvis'e söylenmiş kabul edilir (canlı sohbet akışı bozulmasın).
    """
    s = _norm(text)
    if not s or len(s) < 3:
        return False
    if _FILLER_RE.match(s.strip(" .!?…,")) or _ACK_RE.match(s.strip(" .!?…,")):
        return False
    if any(alias in s for alias in _ALIASES):
        return True
    # "Anne, kapıyı kapat" gibi başka birine seslenme: cümle komut içerse bile Jarvis'e değil.
    if _OTHER_START_RE.match(s):
        return False
    # "sana söylemedim" gibi açık geri çekilme.
    if re.search(r"\bsana\s+(?:söylemedim|demiyorum|değil)\b", s):
        return False
    # "Ahmet, ne yapıyorsun?" gibi başka bir ada seslenme; soru/komuttan önce bak.
    # Yaygın zaman/bağlaç sözcüklerini ("bugün, ...", "tamam, ...") dışla.
    m = _LEADING_NAME_RE.match(s)
    if m and m.group(1) not in _NON_NAMES:
        return False
    # Başka kişiden söz eden, soru/komut/ikinci şahıs içermeyen cümle: ortam konuşması.
    if _OTHER_RE.search(s) and not (_QUESTION_RE.search(s) or _SECOND_RE.search(s) or _COMMAND_RE.search(s)):
        return False
    if _QUESTION_RE.search(s) or _SECOND_RE.search(s) or _COMMAND_RE.search(s):
        return True
    return True
