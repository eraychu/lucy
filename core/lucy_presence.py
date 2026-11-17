"""Lucy davranış koordinatörü.

- Sesli komutları aksiyona çevirir (git/dön/takla/zıpla/dans/otur/selam...).
- Duygu boru hattı: cümle duygusu + kalıcı ruh hali → tek duygu (avatar + ses).
- Tek konuşma kapısı: proaktif yorumların çift/tekrar olmasını engeller.

Aksiyonlar frontend'deki behavior.js tarafından oynatılır; bu modül yalnızca
komutu tanır, kısa bir "farkındalık" cümlesi üretir ve aksiyon kimliğini döndürür.
"""
import random
import re
import threading
import time
from collections import deque

_LOCK = threading.Lock()


def _norm(text):
    return (text or "").replace("İ", "i").replace("I", "ı").casefold().strip()


# (regex, action_id) — kabul cümlesi YOK; sesli ack LLM iç sesinden gelir.
_ACTIONS = [
    (r"\b(ters takla|geri takla|backflip)\b", "flip_back"),
    (r"\b(yan takla|cartwheel)\b", "cartwheel"),
    (r"\b(takla at|takla)\b", "flip_forward"),
    (r"\b(zıpla|hopla|zipla)\b", "jump"),
    (r"\b(dans et|oyna|dans)\b", "dance"),
    (r"\b(otur)\b", "sit"),
    (r"\b(el salla|selam ver)\b", "wave"),
    (r"\b(eğil|egil|baş eğ|reverans)\b", "bow"),
    (r"\b(kutla|sevindir|mutlu ol)\b", "celebrate"),
    (r"\b(arkana dön|arkanı dön|arkani don|arkasını dön|arkasini don)\b", "turn_around"),
    (r"\b(geri gel|dön geri|don geri)\b", "come_back"),
    (r"\b(git|uzaklaş|uzaklas|kaybol)\b", "run_away"),
    (r"\b(koş|kos)\b", "run"),
    (r"\b(yürü|yuru)\b", "walk"),
]


def dispatch_action(text):
    """Metin bir aksiyon komutuysa {id, params, ack} döndürür; değilse None."""
    t = _norm(text)
    if not t or len(t.split()) > 6:
        return None
    for pat, aid in _ACTIONS:
        if re.search(pat, t):
            return {"id": aid, "params": {}, "ack": ""}
    return None


def current_emotion(text):
    """Cümle duygusu + kalıcı ruh hali → tek duygu (avatar ve ses aynı değeri kullanır)."""
    try:
        import jarvis_bridge
        emo = jarvis_bridge.infer_emotion(text)
    except Exception:
        emo = "neutral"
    try:
        from core import mood
        emo = mood.bias_emotion(emo)
    except Exception:
        pass
    return emo


# --- Tek konuşma kapısı (proaktif yorumlar için) ---
_state = {"last": 0.0, "last_line": "", "lines": deque(maxlen=6), "class_until": {}}
_MIN_GAP = 20.0


def _words(s):
    return {w for w in re.findall(r"[0-9a-zçğıöşü]+", (s or "").lower()) if len(w) > 2}


def _similar(a, b):
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / max(1, min(len(wa), len(wb))) >= 0.6


def propose_speech(intent_class, text, min_gap=_MIN_GAP):
    """Proaktif yorumu tek kapıdan geçirir. Uygunsa True (konuşulabilir) döner.

    Aynı niyet sınıfından (ör. "soru") 60 sn içinde ikinci yorum geçmez; bu,
    arka arkaya iki "ne yapıyorsun?" sorusunu yapısal olarak engeller.
    """
    now = time.monotonic()
    with _LOCK:
        if now - _state["last"] < min_gap:
            return False
        if now < _state["class_until"].get(intent_class, 0.0):
            return False
        if _state["last_line"] and _similar(text, _state["last_line"]):
            return False
        if any(_similar(text, old) for old in _state["lines"]):
            return False
        _state["last"] = now
        _state["last_line"] = text
        _state["lines"].append(text)
        _state["class_until"][intent_class] = now + 60.0
        return True


# ---------- LLM direktifleri: [anim: el_salla, ifade: mutlu] ----------
_ANIM_MAP = {
    "el_salla": "wave", "el_salla_ver": "wave", "selam": "wave", "selam_ver": "wave", "wave": "wave",
    "zıpla": "jump", "zipla": "jump", "jump": "jump", "hopla": "jump",
    "takla": "flip_forward", "takla_at": "flip_forward", "flip_forward": "flip_forward", "one_takla": "flip_forward",
    "ters_takla": "flip_back", "geri_takla": "flip_back", "backflip": "flip_back",
    "yan_takla": "cartwheel", "cartwheel": "cartwheel", "perende": "cartwheel",
    "dans": "dance", "dans_et": "dance", "dance": "dance", "oyna": "dance",
    "otur": "sit", "sit": "sit",
    "eğil": "bow", "egil": "bow", "baş_eğ": "bow", "reverans": "bow", "bow": "bow",
    "kutla": "celebrate", "celebrate": "celebrate", "kutlama": "celebrate",
    "dön": "turn_around", "don": "turn_around", "turn_around": "turn_around",
    "yürü": "walk", "yuru": "walk", "walk": "walk",
    "koş": "run", "kos": "run", "run": "run",
}
_EMO_MAP = {
    "mutlu": "happy", "mutluluk": "happy", "neşeli": "happy", "neseli": "happy",
    "sevinçli": "happy", "sevincli": "happy", "happy": "happy", "gülümse": "happy", "gulumse": "happy",
    "üzgün": "sad", "uzgun": "sad", "hüzünlü": "sad", "huzunlu": "sad", "sad": "sad",
    "kızgın": "angry", "kizgin": "angry", "sinirli": "angry", "angry": "angry",
    "şaşkın": "surprised", "saskin": "surprised", "surprised": "surprised",
    "sakin": "relaxed", "rahat": "relaxed", "relaxed": "relaxed",
    "utan": "shy", "utangaç": "shy", "utangac": "shy", "shy": "shy",
    "kendinden_emin": "smug", "smug": "smug", "küstah": "smug", "kustah": "smug",
    "nötr": "neutral", "notr": "neutral", "neutral": "neutral",
}

_BRACKET_RE = re.compile(r"\[([^\]]*)\]")


def parse_directives(text):
    """LLM metninden `[anim: ...]` / `[ifade: ...]` direktiflerini çıkarır.

    Döndürür: (temiz_metin, action_id|None, emotion|None). Direktif içermeyen
    köşeli parantezler korunur; etiketler konuşma metninden temizlenir.
    """
    if not text:
        return text, None, None
    action = None
    emotion = None

    def _repl(m):
        nonlocal action, emotion
        body = m.group(1)
        recognized = False
        for part in body.split(","):
            if ":" not in part:
                continue
            key, _, val = part.partition(":")
            key = key.strip().lower()
            val = val.strip().lower().replace(" ", "_")
            if key in ("anim", "animasyon", "action"):
                recognized = True
                a = _ANIM_MAP.get(val) or _ANIM_MAP.get(val.replace("_", " "))
                if a:
                    action = a
            elif key in ("ifade", "duygu", "emotion", "expr"):
                recognized = True
                e = _EMO_MAP.get(val) or _EMO_MAP.get(val.replace("_", " "))
                if e:
                    emotion = e
        return "" if recognized else m.group(0)

    clean = _BRACKET_RE.sub(_repl, text)
    # Yarım kalmış/tanınmayan direktif artıkları TTS'e sızmasın.
    clean = re.sub(
        r"\[\s*(anim|animasyon|action|ifade|duygu|emotion|expr)\s*:[^\]]*",
        "", clean, flags=re.I,
    )
    clean = re.sub(r"\s{2,}", " ", clean).strip()
    return clean, action, emotion
