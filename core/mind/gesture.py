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

C3 §5 (bayrak `canlilik.v1`): tavır ve küslük bedende. `affect.changed` (küstü / küslük geçti / öfkeyle ret /
kıskançlık) ve `will.stance` (müzakerede seçilen tavır) olaylarına yalnız HAFİF bir jestle karşılık verilir
(`react`; tablo aşağıda, var olan jest aralığı) ve yüz `emotion_sync.push(force=True)` ile güncellenir. Duruş, poz ya
da kenar olayı yoktur; olay kararı tablodan gelir (kelime değil).
"""
from __future__ import annotations

from typing import Any

import re
import threading
import time

from core.jarvis_log import swallowed as _swallowed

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

# C3 §5 — tavır ve duygu olayı → hafif jest. Mühendislik (arayüz eşlemesi; kişilik değil). Hepsi LIGHT içinden.
STANCE_GESTURES = {"yag_cekme": "bashful", "tartisma": "nod", "diretme": "angry_gesture", "gecistirme": "relieved_sigh"}
AFFECT_GESTURES = {"sulk_start": "look_away", "sulk_end": "relieved_sigh", "refusal": "angry_gesture",
                   "rival": "look_away"}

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


def react(kind: str, now: float | None = None) -> str | None:
    """Tavır (`STANCE_GESTURES`) ya da duygu olayı (`AFFECT_GESTURES`) için hafif jest — yalnız `LIGHT`. Var olan jest
    aralığı (`MIN_GAP_SEC`) geçerli; aralık dolmadıysa ya da olayın tabloda karşılığı yoksa None."""
    g = STANCE_GESTURES.get(str(kind or "")) or AFFECT_GESTURES.get(str(kind or ""))
    if g not in LIGHT:
        return None
    now = float(now if now is not None else time.time())
    with _LOCK:
        if now - _state["last_at"] < MIN_GAP_SEC:
            return None
        _state["last_at"], _state["last"] = now, g
    return g


def _canlilik() -> bool:
    try:
        from core import config

        return bool(config.get("canlilik.v1"))
    except (ImportError, KeyError):
        return False


def _embody(kind: str) -> None:
    """Olayı bedene taşı: hafif jest (varsa; source="auto", duruş değiştirmez) + yüz güncellemesi. Hata yutulur:
    beden ulaşılamasa da duygu ve irade sürer."""
    g = react(kind)
    if g:
        try:
            import jarvis_bridge

            jarvis_bridge.send_action(g, {}, source="auto")
        except (ImportError, OSError, RuntimeError, ValueError, TypeError, AttributeError):
            _swallowed()
    try:
        from core import emotion_sync

        emotion_sync.push(force=True)
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, AttributeError, KeyError):
        _swallowed()


def _on_affect(kind: str = "", **_payload) -> None:
    """`affect.changed`: yalnız tabloda karşılığı olan olaylar (küstü, küslük geçti, öfkeyle ret, kıskançlık)."""
    if str(kind or "") in AFFECT_GESTURES and _canlilik():
        _embody(str(kind))


def _on_stance(tavir: str = "", **_payload) -> None:
    """`will.stance`: müzakerede seçilen tavır."""
    if str(tavir or "") in STANCE_GESTURES and _canlilik():
        _embody(str(tavir))


def _fold(s: str) -> str:
    return str(s or "").replace("İ", "i").replace("I", "ı").casefold()


def reset_for_tests() -> None:
    with _LOCK:
        _state.update(last_at=0.0, last="", dramatic_at=0.0)


try:
    from core import bus as _bus

    _bus.subscribe(_bus.AFFECT_CHANGED, _on_affect, module="gesture")
    _bus.subscribe(_bus.WILL_STANCE, _on_stance, module="gesture")
except (ImportError, AttributeError, ValueError):
    _swallowed()
