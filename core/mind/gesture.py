"""Jest seçimi — Lucy'nin hareketi o an ne HİSSETTİĞİNDEN gelir (C5 G1: understanding + the `jest` urge).

LLM'in `[anim: …]` etiketi yalnız bir ÖNERİDİR ("şu an hareket etmek uygun"); öneri `jest` dürtüsünü besler.
Hangi hareketin oynayacağına burada, ne sıklıkla oynayacağına `initiative.allows_gesture` karar verir:

  * Eray'ın açıkça istediği hareket (Anlama: `hizli_eylem` beden, `durum_degisikligi` otur/uzan →
    `requested_from(anlam)`) süzgeçsiz oynar; hızlı yol zaten yaptıysa cevaptaki aynı etiket yinelenmez
    (`note_fast_body`). Kelime eşleşmesi yoktur (ADR-043).
  * Kendi jesti: dürtü ateşlenirse (heyecanlıyken art arda, sakinken seyrek; aralık/kota yok, ADR-044) duyguya uygun
    hafif jest; abartılı hareket (takla, dans, zıplama) canlılık (oyunbazlık × dinçlik) yettiği ölçüde olasıdır,
    yorgunken hafif jest seçilir. Duruş/yer değiştiren öneriler (otur, yat, yürü) istenmedikçe hafif jeste döner:
    duruş kararı `core/posture`'ındır.
  * Aynı jest art arda gelmez; aile içinden çeşitlenir.

C3 §5: tavır ve küslük bedende. `affect.changed` (küstü / küslük geçti / öfkeyle ret / kıskançlık) ve `will.stance`
(müzakerede seçilen tavır) olaylarına yalnız HAFİF bir jestle karşılık verilir (`react`; tablo aşağıda) ve yüz
`emotion_sync.push(force=True)` ile güncellenir. Duruş, poz ya da kenar olayı yoktur; olay kararı tablodan gelir.
"""
from __future__ import annotations

import random
import threading
from typing import Any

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
# Understanding change types that name a body action Eray asked for (interface mapping, not meaning).
_DURUM_BEDEN = {"otur": "sit", "uzan": "lie_down"}
# Dramatic gestures that cost physical effort (core/mind/motion `jump` unit); a bow or a turn does not.
_EFORLU = frozenset({"flip_forward", "flip_back", "cartwheel", "dance", "jump"})
# Dramatic gestures that need playfulness to fit (a bow is humble, a turn is plain).
_OYUNBAZ = frozenset({"flip_forward", "flip_back", "cartwheel", "dance", "jump"})

# C3 §5 — tavır ve duygu olayı → hafif jest. Mühendislik (arayüz eşlemesi; kişilik değil). Hepsi LIGHT içinden.
STANCE_GESTURES = {"yag_cekme": "bashful", "tartisma": "nod", "diretme": "angry_gesture", "gecistirme": "relieved_sigh"}
AFFECT_GESTURES = {"sulk_start": "look_away", "sulk_end": "relieved_sigh", "refusal": "angry_gesture",
                   "rival": "look_away"}

_LOCK = threading.Lock()
_state: dict[str, Any] = {"last": "", "fast": set()}
_RNG = random.Random()


def _mood_emotion() -> str:
    try:
        from soul import mood

        return str(mood.avatar_emotion() or "neutral")
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        return "neutral"


def _playful() -> float:
    try:
        from soul import mood

        return float((mood.emotion_axes() or {}).get("playful", 0.0))
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        return 0.0


def _fatigue() -> float:
    try:
        from core.mind import motion

        return float(motion.level())
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()
        return 0.0


def _uyum() -> float:
    try:
        from core.mind import urges

        return max(1e-3, float(urges.params()["jest"]["dramatik_uyum"]))
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        return 0.6


def _effort(g: str) -> None:
    """A dramatic gesture the body really performs costs effort (single fatigue writer: core/mind/motion)."""
    if g not in _EFORLU:
        return
    try:
        from core.mind import motion

        motion.note_effort("jump", 1.0)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _pick_light(emotion: str, exclude: str = "", rng: random.Random | None = None) -> str | None:
    """A light gesture of this emotion's family, never `exclude`; varied within the family."""
    fam = [g for g in EMOTION_GESTURES.get(emotion, EMOTION_GESTURES["neutral"]) if g != exclude]
    if not fam:
        fam = [g for g in EMOTION_GESTURES["neutral"] + ("look_away", "relieved_sigh") if g != exclude]
    return (rng or _RNG).choice(fam) if fam else None


def _dramatic_fits(g: str, rng: random.Random) -> tuple[bool, str]:
    """Does a dramatic gesture fit her body and mood now? Probabilistic: (vigour / dramatik_uyum)^2, vigour =
    playfulness × (1 − fatigue) for the playful ones, (1 − fatigue) for a bow / turn. No time gap."""
    rest = 1.0 - max(0.0, min(1.0, _fatigue()))
    vigour = (max(0.0, _playful()) * rest) if g in _OYUNBAZ else rest
    p = min(1.0, vigour / _uyum()) ** 2
    return rng.random() < p, f"canlılık {vigour:.2f}"


def requested_from(anlam: object) -> frozenset[str]:
    """Body actions Eray asked Lucy for in this utterance, from Understanding only (ADR-043): `hizli_eylem` beden
    objects and `durum_degisikligi` otur/uzan. Not addressed to Lucy / no understanding -> empty."""
    if anlam is None or getattr(anlam, "kime", "") != "lucy":
        return frozenset()
    out: set[str] = set()
    for h in getattr(anlam, "hizli_eylem", ()) or ():
        if getattr(h, "ad", "") == "beden" and getattr(h, "nesne", ""):
            out.add(str(h.nesne))
    for d in getattr(anlam, "durum_degisikligi", ()) or ():
        g = _DURUM_BEDEN.get(str(getattr(d, "tur", "")))
        if g:
            out.add(g)
    return frozenset(out)


def note_fast_body(action_id: str) -> None:
    """The fast path (Understanding `hizli_eylem` beden) already sent this action: the same `[anim]` in a reply to
    the same exchange does not repeat it."""
    if not action_id:
        return
    with _LOCK:
        _state["fast"].add(str(action_id))
        _state["last"] = str(action_id)
    _effort(str(action_id))


def fast_done(action_id: str | None = None) -> None:
    """Forget a fast-path action (None: all of them; a new user turn starts a new exchange)."""
    with _LOCK:
        if action_id is None:
            _state["fast"].clear()
        else:
            _state["fast"].discard(str(action_id))


def note_played(g: str) -> None:
    """A gesture was played (the last one is not repeated back to back)."""
    with _LOCK:
        _state["last"] = str(g or "")


def choose(suggested: str | None, emotion: str | None = None, text: str = "",
           requested: frozenset[str] = frozenset(), now: float | None = None,
           rng: random.Random | None = None) -> tuple[str | None, str]:
    """LLM önerisinden oynatılacak jesti seç. (jest|None, neden). `requested`: `requested_from(anlam)`; `text` is the
    clean sentence (kept for the caller's log context; no word matching)."""
    del text
    if not suggested:
        return None, "öneri yok"
    s = str(suggested)
    r = rng or _RNG
    with _LOCK:
        if s in _state["fast"]:
            _state["fast"].discard(s)
            return None, "hızlı yol zaten yaptı"
        last = str(_state["last"])
    if s in requested:
        note_played(s)
        _effort(s)
        return s, WHY_REQUESTED
    from core.mind import initiative

    initiative.feed_event("jest", "jest_oneri", 1.0, f"öneri {s}", now=now)
    ok, gate = initiative.allows_gesture(now=now)
    if not ok:
        return None, gate
    feel = (emotion or _mood_emotion() or "neutral").lower()
    chosen: str | None
    if s in BODY:
        chosen, why = _pick_light(feel, exclude=last, rng=r), f"duruş önerisi '{s}' yerine duyguya uygun ({feel})"
    elif s in DRAMATIC:
        fits, how = _dramatic_fits(s, r)
        if fits:
            chosen, why = s, f"yerinde ({feel}, {how})"
        else:
            chosen, why = _pick_light(feel, exclude=last, rng=r), f"abartılı '{s}' yerine hafif ({feel}, {how})"
    elif s in LIGHT:
        if s in EMOTION_GESTURES.get(feel, ()) or feel == "neutral" or s == "wave":
            chosen, why = s, f"duyguya uygun ({feel})"
        else:
            chosen, why = _pick_light(feel, exclude=last, rng=r), f"'{s}' yerine duyguya uygun ({feel})"
    else:
        chosen, why = _pick_light(feel, exclude=last, rng=r), f"bilinmeyen öneri '{s}'"
    if chosen and chosen == last:
        chosen = _pick_light(feel, exclude=last, rng=r)
    if not chosen:
        initiative.note_gestured("skipped", now=now)
        return None, "aynı jest art arda"
    note_played(chosen)
    _effort(chosen)
    initiative.note_gestured("gestured", now=now)
    return chosen, why


def spontaneous(now: float | None = None, rng: random.Random | None = None) -> str | None:
    """A gesture of her own when the `jest` urge fired outside a reply (initiative tick): a light gesture of her
    current emotion, never the last one. The caller plays it and reports the outcome."""
    del now
    with _LOCK:
        last = str(_state["last"])
    return _pick_light(_mood_emotion().lower(), exclude=last, rng=rng)


def _seen() -> bool:
    """Would a gesture be seen now? Not while Eray is away or in a call (last perception; no re-sensing)."""
    try:
        from core import presence
        from core.mind import initiative

        return not presence.is_away() and initiative.last_context().activity != "görüşme"
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()
        return True


def react(kind: str, now: float | None = None) -> str | None:
    """Tavır (`STANCE_GESTURES`) ya da duygu olayı (`AFFECT_GESTURES`) için hafif jest — yalnız `LIGHT`. The event
    itself is the reason (no time gap, C5 G1); none while nobody would see it or the event has no table entry."""
    del now
    g = STANCE_GESTURES.get(str(kind or "")) or AFFECT_GESTURES.get(str(kind or ""))
    if g not in LIGHT or not _seen():
        return None
    note_played(g)
    return g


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
    if str(kind or "") in AFFECT_GESTURES:
        _embody(str(kind))


def _on_stance(tavir: str = "", **_payload) -> None:
    """`will.stance`: müzakerede seçilen tavır."""
    if str(tavir or "") in STANCE_GESTURES:
        _embody(str(tavir))


def reset_for_tests(seed: object = "gesture-test") -> None:
    with _LOCK:
        _state["last"] = ""
        _state["fast"] = set()
    _RNG.seed(str(seed))


try:
    from core import bus as _bus

    _bus.subscribe(_bus.AFFECT_CHANGED, _on_affect, module="gesture")
    _bus.subscribe(_bus.WILL_STANCE, _on_stance, module="gesture")
except (ImportError, AttributeError, ValueError):
    _swallowed()
