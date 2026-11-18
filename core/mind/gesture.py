"""Jest seçimi — Lucy'nin hareketi o an ne HİSSETTİĞİNDEN gelir.

LLM'in `[anim: …]` etiketi yalnız bir ÖNERİDİR ("şu an hareket etmek uygun").
Hangi hareketin oynayacağına burada karar verilir:

  * Hafif jestler (utanma, baş sallama, el sallama, bakışını kaçırma, iç çekme…)
    o anki duyguyla eşleşirse oynar; eşleşmezse duyguya uygun hafif jest seçilir.
  * Abartılı hareketler (yere kapanma, takla, dans, tam dönüş, zıplama) ve duruş/yer
    değiştirenler (otur, yat, yürü, koş) LLM'den yalnız YERİNDE gelir:
      - kullanıcı bunu az önce istediyse (mesajında ilgili fiil geçiyorsa), ya da
      - bağlam güçlü ve uygunsa (içten özür → eğilme; çok neşeli → dans/zıplama)
    ve 10 dakikada en fazla bir kez.
  * Genel sıklık: ~20 sn'de en fazla bir jest; aynı jest art arda gelmez.

Sesli komutlar ("zıpla", "dans et") bu süzgeçten geçmez (main → jarvis_bridge doğrudan).
"""
from __future__ import annotations

from typing import Any

import re
import threading
import time

LIGHT = {"wave", "nod", "bashful", "look_away", "greet", "celebrate", "relieved_sigh", "angry_gesture"}
DRAMATIC = {"bow", "flip_forward", "flip_back", "cartwheel", "dance", "turn_around", "jump"}
BODY = {"sit_on_window", "sit", "lie_down", "walk", "run", "run_away", "come_back", "stand_to_sit", "sit_to_stand", "sulk"}

# choose() bu nedeni döndürdüyse jest kullanıcının açık isteğidir (duruş otoritesine "user" gider).
WHY_REQUESTED = "kullanıcı istedi"

# Duygu → uygun hafif jestler (ilk tercih başta).
EMOTION_GESTURES = {
    "shy": ("bashful", "look_away"),
    "happy": ("nod", "wave", "celebrate"),
    "relaxed": ("nod",),
    "smug": ("nod",),
    "surprised": ("look_away",),
    "angry": ("angry_gesture",),
    "sad": ("relieved_sigh",),
    "neutral": ("nod",),
}
# Kullanıcının mesajında geçince ilgili abartılı/duruş hareketine izin veren fiiller.
REQUEST_WORDS = {
    "bow": r"eğil|egil|reverans|selam ver",
    "dance": r"dans|oyna",
    "jump": r"zıpla|zipla|hopla",
    "flip_forward": r"takla",
    "flip_back": r"takla",
    "cartwheel": r"takla|perende",
    "turn_around": r"dön|don|arkanı",
    "sit": r"otur",
    "sit_on_window": r"pencere|kenar|üstüne|ustune",
    "lie_down": r"yat|uzan",
    "walk": r"yürü|yuru|gez",
    "run": r"koş|kos",
    "run_away": r"git|kaç",
    "come_back": r"gel",
}
APOLOGY_RE = re.compile(r"özür|ozur|affet|kusura bakma|bağışla|pardon", re.I)

MIN_GAP_SEC = 20.0
DRAMATIC_GAP_SEC = 600.0

_LOCK = threading.Lock()
_state: dict[str, Any] = {"last_at": 0.0, "last": "", "dramatic_at": 0.0}


def _mood_emotion() -> str:
    try:
        from soul import mood

        return str(mood.avatar_emotion() or "neutral")
    except Exception:
        return "neutral"


def _playful() -> float:
    try:
        from soul import mood

        return float((mood.emotion_axes() or {}).get("playful", 0.0))
    except Exception:
        return 0.0


def _pick_light(emotion: str, exclude: str = "") -> str | None:
    for g in EMOTION_GESTURES.get(emotion, EMOTION_GESTURES["neutral"]):
        if g != exclude:
            return g
    return None


def choose(suggested: str | None, emotion: str | None = None, text: str = "", user_text: str = "",
           now: float | None = None) -> tuple[str | None, str]:
    """LLM önerisinden oynatılacak jesti seç. (jest|None, neden)."""
    if not suggested:
        return None, "öneri yok"
    now = float(now if now is not None else time.time())
    feel = (emotion or _mood_emotion() or "neutral").lower()
    with _LOCK:
        last_at, last, dram_at = _state["last_at"], _state["last"], _state["dramatic_at"]
    if now - last_at < MIN_GAP_SEC:
        return None, f"çok sık ({now - last_at:.0f} sn)"

    requested = bool(re.search(REQUEST_WORDS.get(suggested, r"(?!x)x"), _fold(user_text)))
    chosen, why = None, ""
    if suggested in DRAMATIC or suggested in BODY:
        dramatic_ok = now - dram_at >= DRAMATIC_GAP_SEC
        fits = (
            (suggested == "bow" and bool(APOLOGY_RE.search(text)))
            or (suggested in ("dance", "jump", "celebrate") and feel == "happy" and _playful() >= 0.5)
            or (suggested in ("flip_forward", "flip_back", "cartwheel", "turn_around")
                and feel == "happy" and _playful() >= 0.7)
        )
        if requested:
            chosen, why = suggested, WHY_REQUESTED
        elif fits and dramatic_ok and suggested in DRAMATIC:
            chosen, why = suggested, f"yerinde ({feel})"
        else:
            chosen = _pick_light(feel, exclude=last)
            why = f"abartılı/duruş '{suggested}' yerine duyguya uygun ({feel})"
    elif suggested in LIGHT:
        fam = EMOTION_GESTURES.get(feel, ())
        if suggested in fam or feel == "neutral" or suggested == "wave":
            chosen, why = suggested, f"duyguya uygun ({feel})"
        else:
            chosen = _pick_light(feel, exclude=last)
            why = f"'{suggested}' yerine duyguya uygun ({feel})"
    else:
        chosen = _pick_light(feel, exclude=last)
        why = f"bilinmeyen öneri '{suggested}'"

    if chosen and chosen == last and not requested:
        alt = _pick_light(feel, exclude=last)
        if not alt or alt == last:
            return None, "aynı jest art arda"
        chosen = alt
    if chosen:
        with _LOCK:
            _state["last_at"], _state["last"] = now, chosen
            if chosen in DRAMATIC:
                _state["dramatic_at"] = now
    return chosen, why


def idle_fidget(now: float | None = None) -> str | None:
    """Sıkılınca yerinde kıpırdanma (inisiyatif motoru çağırır): duyguya uygun hafif jest."""
    now = float(now if now is not None else time.time())
    with _LOCK:
        if now - _state["last_at"] < MIN_GAP_SEC:
            return None
        last = _state["last"]
    feel = _mood_emotion()
    pool = {"shy": "bashful", "sad": "relieved_sigh", "angry": "angry_gesture"}.get(feel)
    g = pool if pool and pool != last else ("look_away" if last != "look_away" else "relieved_sigh")
    with _LOCK:
        _state["last_at"], _state["last"] = now, g
    return g


def _fold(s: str) -> str:
    return str(s or "").replace("İ", "i").replace("I", "ı").casefold()


def reset_for_tests() -> None:
    with _LOCK:
        _state.update(last_at=0.0, last="", dramatic_at=0.0)
