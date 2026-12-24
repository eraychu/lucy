"""Text for the chat surface and conversation history. Do not interpret or perform actions here."""
import re

TONE_ALIASES = {
    "fısıltı": "whisper", "fısılda": "whisper", "fısıldıyor": "whisper", "fısıldar": "whisper",
    "gülüyor": "laugh", "gülüş": "laugh", "kahkaha": "laugh",
    "iç çekiyor": "sigh", "iç çekme": "sigh", "of çek": "sigh",
    "kızgın": "angry", "öfkeli": "angry", "sinirli": "angry",
    "heyecanlı": "excited", "sevinçli": "excited",
    "üzgün": "sad", "hüzünlü": "sad", "mahzun": "sad",
    "şaşkın": "surprised", "şaşırdı": "surprised",
    "meraklı": "curious", "mutlu": "happy", "neşeli": "happy",
    "gergin": "nervous", "endişeli": "nervous",
    "bağırıyor": "shout", "bağır": "shout", "ağlıyor": "crying", "ağla": "crying",
    "vurgu": "emphasis", "ciddi": "serious", "alaycı": "sarcastic",
    "muzip": "playful", "şakacı": "playful", "sakin": "calm", "yumuşak": "gentle",
    "sıcak": "warm", "kırgın": "disappointed", "gıcık": "annoyed",
}
TONES = {
    "whisper", "soft tone", "laugh", "laughing", "chuckle", "giggle", "sigh", "gasp",
    "pause", "inhale", "exhale", "emphasis", "angry", "excited", "sad", "surprised",
    "curious", "happy", "nervous", "shout", "screaming", "crying", "sob", "serious",
    "sarcastic", "playful", "calm", "gentle", "warm", "disappointed", "annoyed",
}

# The avatar/voice pipeline consumes the original. A quoted example, link or code block is text.
_LITERAL = r'\x60\x60\x60[\s\S]*?(?:\x60\x60\x60|\Z)|\x60[^\x60\n]*\x60|«[^»\n]*»|“[^”\n]*”|"[^"\n]*"|\\\['
_MARK = re.compile(_LITERAL + r"|(?P<tag>\[(?P<body>[^\[\]\n]+)\])(?!\()", re.I)
_BODY = re.compile(r"^(?:anim|animasyon|action|ifade|duygu|emotion|expr)\s*:", re.I)


def visible(text: str) -> str:
    """Remove just presentation directives, retaining original line breaks, IDs and technical notation."""
    text = str(text or "").strip()
    if "[" not in text:
        return text
    from core.mind.will import TAG_OPEN_RE

    out: list[str] = []
    start = 0
    for match in _MARK.finditer(text):
        if not match["tag"]:
            continue
        body = match["body"].strip()
        tone = body.lower().replace("i\u0307", "i")
        if not (_BODY.match(body) or TAG_OPEN_RE.match(match["tag"]) or tone in TONES
                or tone in TONE_ALIASES or tone in ("sessiz", "sessız", "arka plan özeti")):
            continue
        left = text[start:match.start()]
        out.append(left)
        start = match.end()
        if (not left or left[-1].isspace()) and text[start:start + 1] == " ":
            start += 1
    out.append(text[start:])
    return "".join(out).strip()
