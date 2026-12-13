"""Lucy davranış koordinatörü.

- Eray's spoken body requests come from Understanding (`hizli_eylem` beden; C5 G1 removed the old regex table).
- Duygu boru hattı: cümle duygusu + kalıcı ruh hali → tek duygu (avatar + ses).
- Proaktif konuşma kapısı artık core.mind (VoiceGate + RepeatGuard).

Aksiyonlar frontend'deki behavior.js tarafından oynatılır; bu modül Lucy'nin kendi `[anim: …]` etiketini aksiyon
kimliğine çevirir (biçim işi).
"""
import re


# Proaktif konuşma kapısı ve tekrar yasağı: core.mind (VoiceGate + RepeatGuard).


# ---------- LLM direktifleri: [anim: el_salla, ifade: mutlu] ----------
_ANIM_MAP = {
    "el_salla": "wave", "el_salla_ver": "wave", "selam": "greet", "selam_ver": "greet", "wave": "wave",
    "zıpla": "jump", "zipla": "jump", "jump": "jump", "hopla": "jump",
    "takla": "flip_forward", "takla_at": "flip_forward", "flip_forward": "flip_forward", "one_takla": "flip_forward",
    "ters_takla": "flip_back", "geri_takla": "flip_back", "backflip": "flip_back",
    "yan_takla": "cartwheel", "cartwheel": "cartwheel", "perende": "cartwheel",
    "dans": "dance", "dans_et": "dance", "dance": "dance", "oyna": "dance",
    "otur": "sit", "sit": "sit",
    "pencereye_otur": "sit_on_window", "pencere_kenarına_otur": "sit_on_window", "sit_on_window": "sit_on_window",
    "eğil": "bow", "egil": "bow", "baş_eğ": "bow", "reverans": "bow", "bow": "bow",
    "kutla": "celebrate", "celebrate": "celebrate", "kutlama": "celebrate",
    "dön": "turn_around", "don": "turn_around", "turn_around": "turn_around",
    "yürü": "walk", "yuru": "walk", "walk": "walk",
    "koş": "run", "kos": "run", "run": "run",
    "utan": "bashful", "utangaç": "bashful", "utangac": "bashful", "bashful": "bashful",
    "başını_salla": "nod", "basini_salla": "nod", "kafa_salla": "nod", "onayla": "nod", "nod": "nod",
    "bakışını_kaçır": "look_away", "bakisini_kacir": "look_away", "bakma": "look_away", "look_away": "look_away",
    "iç_çek": "relieved_sigh", "ic_cek": "relieved_sigh", "of": "relieved_sigh",
    "sinirlen": "angry_gesture", "kızgın_jest": "angry_gesture", "angry_gesture": "angry_gesture",
    "yere_kapan": "bow", "secde": "bow",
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


def _catalog_id(val: str):
    """An action id the body-knowledge catalogue offers her (`[anim: <id>]` lists them as "id = what it does")."""
    try:
        from core.mind import gesture_catalog

        return val if val in gesture_catalog.current() else None
    except Exception:  # noqa: BLE001 — unreadable catalogue: only the fixed aliases resolve
        return None


def _hand_id(val: str):
    """An action id of the body's hand vocabulary (`schema.BEDEN_EYLEMLERI`: the moves Eray can ask for), whether or not the
    described-clip catalogue offers it: ONE table, so a move the understanding can read as his request is a move her tag can name."""
    try:
        from core.understanding.schema import BEDEN_EYLEMLERI

        return val if val in BEDEN_EYLEMLERI else None
    except Exception:  # noqa: BLE001 — unreadable table: only the aliases and the catalogue resolve
        return None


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
                a = _ANIM_MAP.get(val) or _ANIM_MAP.get(val.replace("_", " ")) or _catalog_id(val) or _hand_id(val)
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
    # İrade etiketleri (Adım 3 / C3: [tavir: …], [teklif: …], [istek: …], [ret: …]; kapanmamış olanlar dahil) sesli
    # okunmaz — tek liste core/mind/will.IRADE_ETIKETLERI.
    from core.mind.will import TAG_RE as _will_tag_re
    clean = _will_tag_re.sub("", clean)
    clean = re.sub(r"\s{2,}", " ", clean).strip()
    return clean, action, emotion
