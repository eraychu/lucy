"""Jest seçimi — Lucy'nin hareketi o an ne HİSSETTİĞİNDEN gelir (C5 G1: understanding + the `jest` urge).

LLM'in `[anim: …]` etiketi yalnız bir ÖNERİDİR ("şu an hareket etmek uygun"); öneri `jest` dürtüsünü besler.
Hangi hareketin oynayacağına burada, ne sıklıkla oynayacağına `initiative.allows_gesture` karar verir:

  * Eray'ın açıkça istediği hareket (Anlama: `hizli_eylem` beden, `durum_degisikligi` otur/uzan →
    `requested_from(anlam)`) süzgeçsiz oynar; hızlı yol zaten yaptıysa cevaptaki aynı etiket yinelenmez
    (`note_fast_body`). Kelime eşleşmesi yoktur (ADR-043).
  * Her own gesture outside a reply is her life loop's decision by meaning (catalogue id; `initiative.play_gesture`
    -> `performed`). Inside a reply the named move plays EXACTLY as named or NOT AT ALL (stock and own moves alike; no
    substitute clip, ever): the urge decides whether the body follows, a dramatic one also needs her energy, a move she
    just did pulls less. A move that does not play leaves a true reason in the action ledger (a fact for her next turn).
    A posture tag (sit / stand / lie) is her own hand (2026-12-12): her decision about her own state, requested from `core/posture`
    as source "self" with no urge dice (`own_posture`); travel (walk / run / window seat) is not a reply-tag move. A clip tag is her
    hand too (same day, `_own_clip`): the urge / energy dice above are the rollback's (`beden.anlama_oynatir`) and the spontaneous
    gestures' with NO tag from her (`pick_for_urge` of her life loop, `react` for a feeling event, the `jest` urge's wake-up in
    `initiative.tick`); her urge and energy reach her mind as facts (`urge_line`, the `Beden` line, `recent_body_line`).

C3 §5: tavır ve küslük bedende. `affect.changed` (küstü / küslük geçti / öfkeyle ret / kıskançlık) ve `will.stance`
(müzakerede seçilen tavır) olaylarına yalnız HAFİF bir jestle karşılık verilir (`react`; tablo aşağıda) ve yüz
`emotion_sync.push(force=True)` ile güncellenir. Duruş, poz ya da kenar olayı yoktur; olay kararı tablodan gelir.
"""
from __future__ import annotations

import math
import random
import threading
import time
from typing import Any

from core.jarvis_log import swallowed as _swallowed
from core.mind import gesture_catalog as _cat

LIGHT = {"wave", "nod", "bashful", "look_away", "greet", "celebrate", "relieved_sigh", "angry_gesture"}
DRAMATIC = {"bow", "flip_forward", "flip_back", "cartwheel", "dance", "turn_around", "jump"}
BODY = {"sit_on_window", "sit", "lie_down", "walk", "run", "run_away", "come_back", "stand_to_sit", "sit_to_stand", "sulk"}

# choose() bu nedeni döndürdüyse jest kullanıcının açık isteğidir (duruş otoritesine "user" gider).
WHY_REQUESTED = "kullanıcı istedi"
# choose() returned this: a posture tag (sit / stand / lie) of her own reply = her own decision about her own state
# (posture source "self", no urge dice; the posture authority and the body keep every hard refusal).
WHY_OWN_POSTURE = "duruş etiketi kendi kararın"
# choose() returned this: a clip tag of her own reply (`beden.anlama_oynatir` off, the default) plays when the body can: her hand,
# no urge dice; only hard limits refuse it (`_clip_limit`, body / catalogue facts from `send_action`).
WHY_OWN_CLIP = "hareket etiketi kendi kararın"

# Which gesture suits which feeling is NOT a name table any more: `core/mind/gesture_catalog` holds what each clip
# really shows (rendered and described by the vision model when the catalogue was built), with a suitability per
# emotion label. A clip with no current catalogue entry is never picked on her own (it still plays when Eray asks).
# Understanding change types that name a body action Eray asked for (interface mapping, not meaning).
_DURUM_BEDEN = {"otur": ("sit",), "uzan": ("lie_down",), "kalk": ("stand", "sit_to_stand")}   # kalk: either stand tag of her reply
# Dramatic gestures that cost physical effort (core/mind/motion `jump` unit); a bow or a turn does not.
_EFORLU = frozenset({"flip_forward", "flip_back", "cartwheel", "dance", "jump"})
# Dramatic gestures that need playfulness to fit (a bow is humble, a turn is plain).
_OYUNBAZ = frozenset({"flip_forward", "flip_back", "cartwheel", "dance", "jump"})

# C3 §5 — tavır ve duygu olayı → the feeling the event carries (interface mapping, not personality). The body then
# picks a clip of that feeling from the catalogue; there is no clip name here.
STANCE_FEELING = {"yag_cekme": "shy", "tartisma": "smug", "diretme": "angry", "gecistirme": "relaxed"}
AFFECT_FEELING = {"sulk_start": "sad", "sulk_end": "relaxed", "refusal": "angry", "rival": "sad"}

_LOCK = threading.Lock()
_state: dict[str, Any] = {"last": "", "fast": set(), "trace": {}, "trace_t": None, "log": [], "turn": set(),
                         "act": {}, "first": {}, "wait": [], "fresh": False, "ex": 0, "asked": [], "acts": []}
_RNG = random.Random()

# Motor memory: what her body did recently. Each performed gesture leaves a trace that fades exponentially (engineering
# time constant, the natural flow of the body, like `motion` fatigue; not a gate). A clip just performed has little
# pull (a person does not shrug twice in a row), and a body that has been gesturing a lot wants to gesture less
# (`appetite` scales the emotion feed of the `jest` urge): fidgeting settles instead of looping.
_TRACE_TAU_SN = 240.0


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _decay_traces(now: float) -> dict[str, float]:
    """Decay the stored traces to `now` (caller holds the lock). Time never runs backwards (tests drive a clock)."""
    t0 = _state["trace_t"]
    if t0 is not None and now > t0:
        f = math.exp(-(now - t0) / _TRACE_TAU_SN)
        _state["trace"] = {g: v * f for g, v in _state["trace"].items() if v * f > 1e-3}
    if t0 is None or now > t0:
        _state["trace_t"] = now
    return _state["trace"]


def _remember(g: str, now: float | None = None, weight: float = 1.0) -> None:
    if not g:
        return
    with _LOCK:
        t = _now(now)
        tr = _decay_traces(t)
        tr[g] = tr.get(g, 0.0) + float(weight)
        _state["log"] = (_state["log"] + [(g, t)])[-8:]


def recent_motion(now: float | None = None) -> float:
    """How much her body has just been gesturing (sum of faded traces; 0 = rested)."""
    with _LOCK:
        return sum(_decay_traces(_now(now)).values())


def appetite(now: float | None = None) -> float:
    """Share of her emotion that still turns into gesture urge: 1 when still, falling as she has just moved a lot."""
    return 1.0 / (1.0 + recent_motion(now))


def _pull(g: str, traces: dict[str, float]) -> float:
    """How strongly a clip draws now: 1 when it has not been performed lately, fading toward 0 right after it."""
    return 1.0 / (1.0 + 2.0 * traces.get(g, 0.0))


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


def _pick_light(emotion: str, exclude: str = "", rng: random.Random | None = None,
                now: float | None = None) -> str | None:
    """A gesture that suits this feeling according to the catalogue (what the clip really shows), never `exclude`;
    the clips she has not just performed pull more. No catalogue entry for anything -> None (no gesture)."""
    cands = [(g, w) for g, w in _cat.candidates(emotion) if g != exclude]
    if not cands:
        return None
    with _LOCK:
        tr = dict(_decay_traces(_now(now)))
    return (rng or _RNG).choices([g for g, _w in cands], weights=[w * _pull(g, tr) for g, w in cands])[0]


def _is_body(g: str) -> bool:
    return g in BODY or (_cat.known(g) and _cat.kind(g) == "durus")


def _is_dramatic(g: str) -> bool:
    return g in DRAMATIC or (_cat.known(g) and _cat.kind(g) == "abartili")


def _dramatic_fits(g: str, rng: random.Random) -> tuple[bool, str]:
    """Does a dramatic gesture fit her body and mood now? Probabilistic: (vigour / dramatik_uyum)^2, vigour =
    playfulness × (1 − fatigue) for the playful ones, (1 − fatigue) for a bow / turn. No time gap."""
    rest = 1.0 - max(0.0, min(1.0, _fatigue()))
    vigour = (max(0.0, _playful()) * rest) if g in _OYUNBAZ else rest
    p = min(1.0, vigour / _uyum()) ** 2
    return rng.random() < p, f"canlılık {vigour:.2f}"


def requested_from(anlam: object) -> frozenset[str]:
    """Body actions Eray asked Lucy for in this utterance, from Understanding only (ADR-043): `hizli_eylem` beden
    objects and `durum_degisikligi` otur/uzan/kalk. Not addressed to Lucy / no understanding -> empty."""
    if anlam is None or getattr(anlam, "kime", "") != "lucy":
        return frozenset()
    out: set[str] = set()
    for h in getattr(anlam, "hizli_eylem", ()) or ():
        if getattr(h, "ad", "") == "beden" and getattr(h, "nesne", ""):
            out.add(str(h.nesne))
    for d in getattr(anlam, "durum_degisikligi", ()) or ():
        out.update(_DURUM_BEDEN.get(str(getattr(d, "tur", "")), ()))
    return frozenset(out)


def asks_posture(anlam: Any) -> bool:
    """Did Eray ask (words for her, confident: `Anlam.changes()`) for a posture her own tag now carries out (`otur` /
    `uzan` / `kalk`) while her posture hand is on? Understanding fields only; the turn then goes to her full reply, the only
    place her hand (the reply tag) exists. Off with the rollback switch (the old routing)."""
    if anlam is None or not hand_on():
        return False
    try:
        return any(str(getattr(d, "tur", "")) in _DURUM_BEDEN for d in anlam.changes())
    except (AttributeError, TypeError):
        _swallowed()
        return False


# ---- body requests folded into her own hand (`beden.anlama_oynatir` off) ----
# The quick lane no longer moves her for Eray's `beden` clips and `git` walks: the turn goes to her full reply and her tags do the
# act (`[anim: <id>]`, `[yuru: <place>]`). The request stays a FACT for her ("Eray şunu istedi: «…»; bedenin: …"), made of the
# understanding's own fields and the body's true outcomes. Reflexes (stop, sleep, quit, media, volume, repeat, app open) stay code.
FOLDED_QUICK = ("beden", "git")
_NOT_YET_ACT = "henüz bir şey yapmadın"
_NOT_DONE_ACT = "bir şey yapmadın"


def folded_item(h: Any) -> bool:
    """Is this quick item of the understanding her own hand now (a `beden` clip or a `git` place)? Off with the rollback."""
    return getattr(h, "ad", "") in FOLDED_QUICK and hand_on()


def asked_body(anlam: Any) -> list[tuple[str, str]]:
    """The body acts Eray asked for as quick items (`("clip", id)` / `("git", place)`), from the understanding's fields only
    (kime == lucy). [] with the rollback switch on (the quick lane does them) or when the words were not for her."""
    if anlam is None or not hand_on() or getattr(anlam, "kime", "") != "lucy":
        return []
    out: list[tuple[str, str]] = []
    for h in getattr(anlam, "hizli_eylem", ()) or ():
        ad, nesne = getattr(h, "ad", None), getattr(h, "nesne", None)
        if ad in FOLDED_QUICK and nesne:
            out.append(("clip" if ad == "beden" else "git", str(nesne)))
    return out


def asks_body(anlam: Any) -> bool:
    """Did Eray ask for a body act her own tag carries out: a posture (`asks_posture`) or a `beden` / `git` quick item? The turn
    then goes to her full reply, the only place her tags exist (never the quick lane, a status line or "feedback")."""
    return asks_posture(anlam) or bool(asked_body(anlam))


def note_body_request(anlam: Any, words: str) -> None:
    """The understanding landed with a body request folded into her hand: keep it as a fact with his words (`body_request_line`)
    until her tags answer it. Posture requests have their own hold (`soul/self_control`)."""
    items = asked_body(anlam)
    if not items:
        return
    said = " ".join(str(words or "").split())[:100]
    with _LOCK:
        for kind, nesne in items:
            _state["asked"].append({"kind": kind, "nesne": nesne, "soz": said, "at": _now(None), "ex": _state["ex"]})
        del _state["asked"][:-6]


def note_body_act(kind: str, g: str, ok: bool, did: str) -> None:
    """The body's true outcome of one of her own tags (a clip she wrote, a walk she named): `kind` "clip" | "git"."""
    with _LOCK:
        _state["acts"].append({"kind": kind, "id": str(g), "ok": bool(ok), "did": " ".join(str(did or "").split())[:160],
                               "at": _now(None), "ex": _state["ex"]})
        del _state["acts"][:-8]


def note_clip_act(g: str, ok: bool, reason: str = "") -> None:
    """A clip tag of hers was played, or not (`ok`; the reason the body or the choice gave)."""
    phrase = _cat.did_phrase(str(g)) or f"{g} oynattın"
    why = " ".join(str(reason or "").split())
    if why.startswith(f"{g} oynamadı"):   # the choice's own reason already names the move ("wave oynamadı: ..."): say it once
        why = why[len(f"{g} oynamadı"):].lstrip(": ")
    note_body_act("clip", g, ok, phrase if ok else f"{g} oynamadı ({why[:80] or 'beden kabul etmedi'})")


def clips_sent_this_exchange() -> list[tuple[str, float]]:
    """The clips she wrote in THIS exchange that the body took (`id`, when sent): what a walk tag written after them must not
    cut (`initiative.bind_own_words` lets them end first; their end is the body's own `action_done`, not a timer of ours)."""
    with _LOCK:
        ex = _state["ex"]
        return [(str(x["id"]), float(x["at"])) for x in _state["acts"] if x["kind"] == "clip" and x["ok"] and x["ex"] == ex]


def git_asked() -> bool:
    """Did Eray ask for a walk (a `git` quick item) in THIS exchange that no walk of hers answered yet? A fact for the walk her
    tag starts: it answers his request (source `istek`: his quiet-hours exemption), it is still her decision to write it."""
    with _LOCK:
        ex = _state["ex"]
        asked = any(a["kind"] == "git" and a["ex"] == ex for a in _state["asked"])
        done = any(x["kind"] == "git" and x["ex"] == ex for x in _state["acts"])
    return asked and not done


def act_own_posture(action: str) -> tuple[bool, str]:
    """Her own posture tag applied OUTSIDE the reply stream (one she wrote after her walk tag, done when the walk ended): the
    same hand as in the stream (`choose` -> `send_action` source "self" -> `note_posture_act`, the body's true outcome)."""
    if not own_posture(str(action)):
        return False, "duruş etiketi kendi elinde değil"
    chosen, why = choose(str(action))
    if not chosen:
        return False, why
    sent: Any
    try:
        import jarvis_bridge

        sent = jarvis_bridge.send_action(chosen, {}, source="self")
    except Exception:  # noqa: BLE001 — the body could not be asked: told as a refusal, nothing is assumed
        _swallowed()
        sent = False
    if not sent:
        not_played(chosen)
    note_posture_act(chosen, bool(sent), str(getattr(sent, "reason", "") or ""))
    return bool(sent), str(getattr(sent, "reason", "") or "")


def _ask_outcome(a: dict, acts: list[dict], cur_ex: int) -> str:
    for act in acts:
        if act["kind"] != a["kind"]:
            continue
        same = act["ex"] == a["ex"]
        if not (same or act["at"] >= a["at"]):
            continue
        if a["kind"] == "clip" and act["id"] != a["nesne"] and not (same and act["ok"]):
            continue   # a clip of another id answers this request only if it really played in the same exchange
        return act["did"]
    return _NOT_YET_ACT if a["ex"] == cur_ex else _NOT_DONE_ACT


def body_request_line(now: float | None = None, window: float = 90.0) -> str:
    """Eray's recent body requests (clip / walk) with what her body really did about them, for her next prompt:
    "Eray şunu istedi: «el salla»; bedenin: henüz bir şey yapmadın." Nothing is written here and nothing forces her: a
    request her reply did not answer with a tag shows as "bir şey yapmadın" (or the body's own refusal reason)."""
    t = _now(now)
    with _LOCK:
        asked = [dict(a) for a in _state["asked"] if t - a["at"] <= window][-3:]
        acts = [dict(x) for x in _state["acts"]]
        cur = _state["ex"]
    if not asked:
        return ""
    groups: dict[tuple, list] = {}
    for a in asked:
        g = groups.setdefault((a["ex"], a["soz"]), [[], []])
        g[0].append(a["nesne"])
        g[1].append(_ask_outcome(a, acts, cur))
    out = []
    for (_ex, soz), (ids, outs) in groups.items():
        # (the understanding's own reading names the move / place: the id her tag takes)
        out.append(f"Eray şunu istedi: «{soz}» (anlama: {', '.join(dict.fromkeys(ids))}); bedenin: {'; '.join(dict.fromkeys(outs))}.")
    return " ".join(out)


def note_fast_body(action_id: str) -> None:
    """The fast path (Understanding `hizli_eylem` beden) already sent this action: the same `[anim]` in a reply to
    the same exchange does not repeat it."""
    if not action_id:
        return
    with _LOCK:
        _state["fast"].add(str(action_id))
        _state["last"] = str(action_id)
    _remember(str(action_id))
    _effort(str(action_id))
    if _posture_target(str(action_id)):
        note_posture_act(str(action_id), True, by="quick")   # the quick lane sat / stood her: that is what happened this exchange


def _new_exchange() -> None:
    """A new exchange: her posture act, the first act and the holds waiting for it are history; a stand-up request still
    waiting for its act ends with "nothing yet" (settled once, `initiative.settle_stand_request`)."""
    with _LOCK:
        _state["act"] = {}
        _state["first"] = {}
        _state["wait"] = []
        _state["ex"] += 1
    try:
        from core.mind import initiative

        initiative.drop_walk_sit()   # the sit she wrote after a walk belongs to the exchange it was written in
        initiative.settle_stand_request(None)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()


def begin_exchange() -> None:
    """The exchange of a user utterance begins where the UNDERSTANDING begins (`mind/turn_control._start_understanding`),
    not where the reply turn does: on the typed / barge-halted / carried-interjection paths the understanding lands (and
    writes its hold) before `ask` starts, so a record reset at `ask` would hand a hold the previous exchange's act or wipe
    the one it waits for (review W2A M2). The `ask` that follows keeps this record (`fast_done`)."""
    _new_exchange()
    with _LOCK:
        _state["fresh"] = True


def fast_done(action_id: str | None = None) -> None:
    """Forget a fast-path action (None: all of them; a new reply turn starts). The posture-act record is wiped here only
    when no utterance began its own exchange since the last call (`begin_exchange`): a reply with no understanding behind
    it (life loop) starts a clean record, a reply to his words keeps the record its understanding already wrote to."""
    with _LOCK:
        if action_id is not None:
            _state["fast"].discard(str(action_id))
            return
        _state["fast"].clear()
        _state["turn"].clear()
        fresh, _state["fresh"] = _state["fresh"], False
    if not fresh:
        _new_exchange()


def note_played(g: str, now: float | None = None) -> None:
    """A gesture was played (the last one is not repeated back to back; the body remembers it for a while)."""
    with _LOCK:
        _state["last"] = str(g or "")
        if g:
            _state["turn"].add(str(g))
    _remember(str(g or ""), now)


def played_this_turn(g: str) -> bool:
    """Has her body played this gesture since the current exchange began (`fast_done()` starts a new one)? A late quick
    action of the same exchange (`core/understanding/turn.run_quick_late`) does not play it a second time."""
    with _LOCK:
        return str(g or "") in _state["turn"]


# ---- her posture hand: a sit / stand / lie tag of her own reply is HER decision about her own state ----
# What a posture act reads like in her facts (format work: the posture authority's own names -> her words).
_POSE_DID_TR = {"sitting": "yere oturdun", "lying_side": "yan yattın", "standing": "ayağa kalktın"}
_POSE_TRY_TR = {"sitting": "oturmak", "lying_side": "yan yatmak", "standing": "kalkmak"}
_POSE_ALREADY_TR = {"sitting": "zaten oturuyordun", "lying_side": "zaten yan yatıyordun", "standing": "zaten ayaktaydın"}


def hand_on() -> bool:
    """Is a posture tag of hers her own hand? Off only while the rollback switch `beden.anlama_oynatir` is on (the
    understanding moves her body in code, one release): then a posture tag plays only when Eray asked for it."""
    try:
        from core import config

        return not bool(config.get("beden.anlama_oynatir"))
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        return True


def _posture_target(g: str) -> str | None:
    """The posture an action id names (`sit` -> sitting), whatever the hand setting is; sulking is the mood's, not hers
    to tag."""
    try:
        from core import posture

        t = posture.posture_for_action(str(g or ""))
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return None
    return t if t and t != "sulking" else None


def own_posture(g: str) -> str | None:
    """The posture her tag `g` names when it is her own hand now (sit / stand / lie transitions), else None."""
    return _posture_target(g) if hand_on() else None


def note_posture_act(g: str, ok: bool, reason: str = "", already: bool = False, now: float | None = None,
                     by: str = "tag") -> dict:
    """The body's true outcome of a posture act this exchange (`by`: her own reply tag, or "quick": the quick lane did it):
    what she did in her words, the pose she entered (`pose` empty = she did not: the body refused, the reason is in `did`)
    and the pose the act ASKED for (`target`). The holds written for his request in the same exchange whose target pose
    equals it get the act as their `eylem` (`rapport.note_hold_act`), whichever of the two (her act, his hold) landed
    first; a hold for another pose keeps waiting (a habit stand tag does not fill an «otur» hold). -> the act record."""
    target = _posture_target(g) or ""
    if already:
        did = _POSE_ALREADY_TR.get(target, "zaten öyleydin")
    elif ok:
        did = _POSE_DID_TR.get(target, target)
    else:
        did = f"{_POSE_TRY_TR.get(target, target)} istedin, beden kabul etmedi ({' '.join(str(reason or '').split())[:80]})"
    done = bool(ok or already)
    act = {"id": str(g), "pose": target if done else "", "target": target, "did": did,
           "ok": done, "at": _now(now), "by": str(by or "tag")}
    note_body_act("clip", g, done, did)   # an asked `beden sit` / `lie_down` is answered by this act too
    with _LOCK:
        _state["act"] = act
        first = not _state["first"]
        if first:
            _state["first"] = dict(act)
        waiting = [w for w in _state["wait"] if _fits(act, w[1])]
        _state["wait"] = [w for w in _state["wait"] if not _fits(act, w[1])]
    _fill_holds([w[0] for w in waiting], act)
    if first:   # a stand-up request of this exchange waiting for her act takes the first one, once
        try:
            from core.mind import initiative

            initiative.settle_stand_request(did)
        except (ImportError, AttributeError, TypeError, ValueError):
            _swallowed()
    return dict(act)


def _fits(act: dict, target: str) -> bool:
    """Does a posture act answer a hold for `target` (the pose it asks for; "" = any)? Same target pose only."""
    return bool(act) and (not target or str(act.get("target") or "") == target)


def _fill_holds(ids: list[str], act: dict) -> None:
    if not ids:
        return
    try:
        from core.mind import rapport

        for hid in ids:
            rapport.note_hold_act(hid, str(act.get("pose") or ""), str(act.get("did") or ""), float(act.get("at") or 0.0))
    except (ImportError, OSError, ValueError, TypeError, AttributeError, RuntimeError):
        _swallowed()


def posture_act() -> dict:
    """Her own posture act of the current exchange ({} = none yet)."""
    with _LOCK:
        return dict(_state["act"])


def first_posture_act() -> dict:
    """The FIRST posture act of the current exchange ({} = none yet); a later act of the same exchange does not replace it."""
    with _LOCK:
        return dict(_state["first"])


def attach_hold(hold_id: str, target: str = "") -> dict:
    """A hold was just written for his body request (`target`: the pose it asks for): it takes the posture act of this
    exchange if she already made one for that pose (returned), else it waits for the one her tag may still make (the reply
    streams in parallel with the understanding). An act for another pose leaves it waiting."""
    with _LOCK:
        act = dict(_state["act"])
        fits = _fits(act, target)
        if not fits:
            _state["wait"].append((str(hold_id), str(target or "")))
    if fits:
        _fill_holds([str(hold_id)], act)
        return act
    return {}


def not_played(g: str) -> None:
    """The body refused a gesture that `note_played` had already remembered (`jarvis_bridge.send_action` falsy): take
    it back out of the body memory so her snapshot never says she did it (the ledger holds the refusal + reason)."""
    g = str(g or "")
    if not g:
        return
    with _LOCK:
        log = list(_state["log"])
        for i in range(len(log) - 1, -1, -1):
            if log[i][0] == g:
                del log[i]
                break
        else:
            return
        _state["log"] = log
        tr = _state["trace"]
        if g in tr:
            tr[g] = tr[g] - 1.0
            if tr[g] <= 1e-3:
                del tr[g]
        if _state["last"] == g:
            _state["last"] = log[-1][0] if log else ""


REFLEX_PREFIX = "refleks:"
REFLEX_WEIGHT = 0.6   # a flinch / glance is a small motion: it fades from her body record sooner than a clip does


def note_reflex(key: str, phrase: str, now: float | None = None) -> None:
    """A reflex (`perception/reflex`) really moved her body: it enters the same motor memory a gesture does, with its
    own past-tense phrase, so `recent_body_line` lets her say it ("that noise made me jump"). Reflexes are not catalogue
    clips: the phrase comes with the entry (Turkish, what her body did) and the entry is small (REFLEX_WEIGHT)."""
    k = REFLEX_PREFIX + str(key or "")
    ph = " ".join(str(phrase or "").split())
    if k == REFLEX_PREFIX or not ph:
        return
    with _LOCK:
        _state.setdefault("reflex_phrase", {})[k] = ph
    _remember(k, now, REFLEX_WEIGHT)


def _past_phrase(g: str) -> str:
    """How her body's past move reads: a reflex carries its own phrase; a clip comes from the catalogue."""
    if g.startswith(REFLEX_PREFIX):
        with _LOCK:
            return str((_state.get("reflex_phrase") or {}).get(g, ""))
    return _cat.did_phrase(g)


def performed(g: str, now: float | None = None) -> None:
    """Her own decided gesture was played (`initiative.play_gesture`): remembered, and a dramatic one costs effort."""
    note_played(g, now)
    _effort(str(g or ""))


OWN_PREFIX = "own_"   # ids of her own kept moves (`core/mind/own_moves`); the catalogue offers them like pack clips


def _declined(s: str, reason: str, now: float | None, spent: bool = False) -> tuple[None, str]:
    """The move she named did not play: that is a FACT for her next turn (action ledger -> her snapshot's "yaptım DEME"
    line, "<id> → <reason>"), because her sentence may already say she did it. `spent`: the urge had fired, so part of
    it is used up (nothing fitted)."""
    try:
        from core.mind import action_ledger

        action_ledger.refused(s, reason)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()
    if spent:
        from core.mind import initiative

        initiative.note_gestured("skipped", now=now)
    return None, f"{s} oynamadı: {reason}"


def _already_in_posture(g: str) -> str:
    """For a posture action (`sit`, `lie_down`, ...): her words when the posture authority says she is ALREADY in that
    posture (the same turn's `self_control` put her there), else "". A repeat would only re-mark the seat as Eray's and
    play a second animation; the outcome fact tells her she is already there."""
    try:
        from core import posture

        target = posture.posture_for_action(g)
        cur = posture.current()
        # a window-ledge seat is a seat: for a sit tag she is already seated (the machine would refuse it as "kenarda zaten
        # oturuyor", which is no failure to put in her ledger)
        if target and (cur == target or (target == "sitting" and cur == "ledge_sitting")):
            tail = "" if hand_on() else "; bu isteği az önce yerine getirdin"   # the rollback: code sat her for his request
            where = " (pencere kenarında)" if cur == "ledge_sitting" else ""
            return f"{g} gerekmedi: zaten {_POSTURE_TR.get(target, target)}{where}{tail}"
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
    return ""


_POSTURE_TR = {"sitting": "oturuyorsun", "lying_side": "yan yatıyorsun", "standing": "ayaktasın",
               "sulking": "küs duruştasın"}
_PHYSICAL_TR = {"grabbed": "tutuluyorsun", "falling": "düşüyorsun", "landing": "yere iniyorsun"}   # the physics has her


def _clip_limit() -> str:
    """The hard limits of a clip tag she wrote (ADR-073), as the one true reason: Eray is in a call (the call rule: a gesture
    is meant to be seen by him, not in a call), she is asleep, or the physics has her (grabbed / falling / landing). "" = none.
    Body off / clip off / no connection are the body's own refusals (`send_action`), not decided here."""
    try:
        from core.mind import initiative

        if initiative.last_context().activity == "görüşme":
            return "Eray şu an bir görüşmede"
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()
    try:
        from core import posture

        cur = posture.current()
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
        return ""
    if cur == "sleeping":
        return "uyuyorsun"
    return _PHYSICAL_TR.get(cur, "")


def _base_mismatch(s: str) -> str:
    """A move of hers written for a posture (`base` sit / lie, A3) does not play in another one: the true reason as a fact ("bu hareket
    oturur hâl için yazıldı; şu an ayaktasın"), "" when it can play. A standing-base upper move plays over any posture, as before."""
    if not str(s).startswith(OWN_PREFIX):
        return ""
    try:
        from core import posture
        from core.mind import move_clip, own_moves

        clip = own_moves.get(str(s))
        return move_clip.base_mismatch(clip, posture.current()) if clip else ""
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
        return ""


def _hand_vocabulary(s: str) -> bool:
    """Is `s` an id of the body's hand vocabulary (`schema.BEDEN_EYLEMLERI`: the moves Eray can ask for; the catalogue may not
    describe all of them)? One table with her tag parser (`lucy_presence._hand_id`)."""
    try:
        from core.understanding.schema import BEDEN_EYLEMLERI

        return s in BEDEN_EYLEMLERI
    except (ImportError, AttributeError, TypeError):
        _swallowed()
        return False


def _asked_clip_running(s: str, requested: frozenset[str]) -> str:
    """The clip Eray asked for in this exchange that her body has already played (kept running, not interrupted by another
    one that nobody asked for), or "". Asked = the understanding's `beden` items (`note_body_request`) or the verdict's
    `requested`; played = the body's true outcome (`note_body_act`). Another asked clip is never held back by it."""
    with _LOCK:
        ex = _state["ex"]
        asked = {a["nesne"] for a in _state["asked"] if a["kind"] == "clip" and a["ex"] == ex} | set(requested)
        played = [x["id"] for x in _state["acts"] if x["kind"] == "clip" and x["ok"] and x["ex"] == ex]
    if s in asked:
        return ""
    return next((a for a in played if a in asked and a != s), "")


def _own_clip(s: str, requested: frozenset[str], now: float | None) -> tuple[str | None, str]:
    """A clip tag she wrote is HER hand, like a posture tag (ADR-073, 2026-12-12): it plays when the body can, whether or not the
    understanding labelled his words, with no urge dice, no energy veto and no "just did it" pull (a decision of hers, not a
    spontaneous gesture). Only hard limits refuse it, each with its own true reason as a fact in the action ledger: a travel / ledge /
    sulk id (those have their own hand), an id the body does not have, a call, sleep, the physics, a clip Eray asked for that is
    still playing. The body's own refusals (clip off in `body_off.json`, no connection) come back from `send_action`. Her `jest`
    urge is still fed by the tag and spent when it plays (inner state), it does not decide."""
    from core.mind import initiative

    if s not in requested:   # his own request neither feeds nor rolls the urge
        initiative.feed_event("jest", "jest_oneri", 1.0, f"öneri {s}", now=now)
    if _is_body(s) and s not in requested:
        return _declined(s, "bu hareket bir cevap etiketiyle oynamaz (yürümek için [yuru: yer] etiketi var; küslük duruşu başka yoldan)", now)
    if s not in requested and not (_cat.known(s) or _hand_vocabulary(s)):   # (a clip he asked for by name plays: the body decides)
        return _declined(s, "bilinmeyen hareket (bedeninde bu adla bir hareket yok)", now)
    limit = _clip_limit()
    if limit:
        return _declined(s, limit, now)
    posture_fact = _base_mismatch(s)
    if posture_fact:
        return _declined(s, posture_fact, now)
    running = _asked_clip_running(s, requested)
    if running:
        return _declined(s, f"Eray'ın istediği {running} hareketi sürüyor; {s} onu bölerdi, oynatılmadı", now)
    note_played(s, now)
    _effort(s)
    if s in requested:
        return s, WHY_REQUESTED
    initiative.note_gestured("gestured", now=now)
    return s, WHY_OWN_CLIP


def choose(suggested: str | None, emotion: str | None = None, text: str = "",
           requested: frozenset[str] = frozenset(), now: float | None = None,
           rng: random.Random | None = None) -> tuple[str | None, str]:
    """The move named in a reply tag -> (id | None, why). ONE rule for stock and own moves: the body plays EXACTLY the
    move she named, or NOTHING; it is never swapped for another clip. When nothing plays, the true reason is written to
    the action ledger (`_declined`). Eray asked for it (`requested`, `requested_from(anlam)`) -> plays, no filter. Else the
    tag is her wish and her inner state decides whether the body follows (the `jest` urge as firing probability, C5):
    the body's own hard no (receptivity 0), a clip her body does not have, a posture / travel move (posture authority),
    a dramatic move her energy cannot carry, and the pull of a move she has just done (a lower chance, no substitute).
    A posture tag (`own_posture`: sit / stand / lie) is her hand: it is returned with `WHY_OWN_POSTURE` for any reason she has, no
    dice; the body's refusals come back as facts from `send_action`. Travel / other body ids still decline. A posture tag
    naming the posture she is ALREADY in is a plain no-op with its true reason (no ledger refusal, no animation,
    nothing re-marked). With the hand on (default) a CLIP tag is hers the same way (`_own_clip`: plays unless a hard limit refuses
    it, the dice described above run only under the rollback `beden.anlama_oynatir`). `text` is the clean sentence (kept for the
    caller's log context; no word matching)."""
    del text
    if not suggested:
        return None, "öneri yok"
    s = str(suggested)
    r = rng or _RNG
    with _LOCK:
        if s in _state["fast"]:
            _state["fast"].discard(s)
            return None, "hızlı yol zaten yaptı"
    seated = _already_in_posture(s)
    if seated:   # she is already there: a no-op, not a refusal in the ledger (the act is still hers: holds may cite it)
        if own_posture(s):
            note_posture_act(s, True, already=True, now=now)
        return None, seated
    if own_posture(s):
        # Her hand: the tag is a decision about her own state, not a spontaneous gesture: no urge dice, no jest feed.
        # The posture authority and the body keep every hard refusal (grabbed / falling / lock / body off); the caller
        # asks the body (`send_action`, source "self") and reports the outcome (`note_posture_act`, the ledger).
        note_played(s, now)
        return s, WHY_OWN_POSTURE
    if hand_on():
        return _own_clip(s, requested, now)
    # ---- rollback path (`beden.anlama_oynatir` on): the old actuation, exactly as before ----
    if s in requested:
        note_played(s, now)
        _effort(s)
        return s, WHY_REQUESTED
    from core.mind import initiative

    initiative.feed_event("jest", "jest_oneri", 1.0, f"öneri {s}", now=now)
    if not _cat.known(s):
        return _declined(s, "bilinmeyen hareket (bedeninde bu adla bir hareket yok)", now)
    if _is_body(s):
        return _declined(s, "bu hareket bir cevap etiketiyle oynamaz (yer değiştirme ve küslük duruşu başka yoldan)" if hand_on()
                         else "duruş ya da yer değiştirme bir cevap etiketiyle oynamaz (duruşu beden yönetir, Eray istemedi)", now)
    ok, gate = initiative.allows_gesture(now=now)
    if not ok:
        try:
            rec = float(initiative.body_receptivity("jest"))
        except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
            _swallowed()
            rec = 1.0
        if rec <= 0.0:
            return _declined(s, "beden şu an hareket etmiyor (Eray görüşmede ya da yok, uyuyorsun ya da içine çekildin)", now)
        _declined(s, "içinden gelmedi", now)
        return None, gate
    if _is_dramatic(s):
        fits, how = _dramatic_fits(s, r)
        if not fits:
            return _declined(s, f"abartılı hareket için enerjin yok ({how})", now, spent=True)
    with _LOCK:
        pull = _pull(s, _decay_traces(_now(now)))
    if r.random() >= pull:
        return _declined(s, "bunu az önce yaptın, bedenin yeniden istemedi", now, spent=True)
    note_played(s, now)
    _effort(s)
    initiative.note_gestured("gestured", now=now)
    return s, f"adıyla seçtin ({s})"


def pick_for_urge(emotion: str | None = None, now: float | None = None,
                  rng: random.Random | None = None) -> str | None:
    """The gesture her `jest` urge plays when it fires outside a reply and nothing else is news (no model asked): a
    light catalogue gesture her feeling fits, never the one just played, the ones she has not just done pulling more
    (the same picker a reply's urge uses). None = nothing fits (no gesture; the urge is only partly spent)."""
    feel = (emotion or _mood_emotion() or "neutral").lower()
    with _LOCK:
        last = str(_state["last"])
    return _pick_light(feel, exclude=last, rng=rng, now=now)


def recent_body_line(now: float | None = None) -> str:
    """What her body just did, in her own words from the catalogue ("başını yana çevirip omuz silktin"), for the
    state she speaks from. Only clips the catalogue knows (unknown = not said); the memory fades like the traces."""
    t = _now(now)
    with _LOCK:
        tr = dict(_decay_traces(t))
        log = list(_state["log"])
    seen: list[str] = []
    phrases: list[str] = []
    for g, _ts in reversed(log):
        if g in seen or tr.get(g, 0.0) < 0.15:
            continue
        seen.append(g)
        ph = _past_phrase(g)
        if ph:
            phrases.append(ph)
        if len(phrases) >= 2:
            break
    if not phrases:
        return ""
    when = "az önce" if max(tr.get(g, 0.0) for g in seen) >= 0.5 else "biraz önce"
    return f"- Bedenin {when} (kendi hareketin): " + ", ardından ".join(reversed(phrases)) + "."


def urge_line() -> str:
    """How much her body wants to move now, in words (a fact for her mind: the `jest` urge decided silently for a tag she wrote
    before 2026-12-12; now it only reaches her as this line, and tiredness as `beden=yorgun` on the Beden line). Relative to the
    channel's own threshold (`zemin_esigi`), no number shown. "" when it cannot be read."""
    try:
        from core.mind import urges

        lvl = urges.level("jest")
        esik = max(1e-3, float(urges.params()["kanallar"]["jest"]["zemin_esigi"]))
    except (ImportError, OSError, ValueError, KeyError, TypeError):
        _swallowed()
        return ""
    r = lvl / esik
    return f"- Hareket etme isteğin: {'durgun' if r < 0.25 else 'hafif' if r < 0.75 else 'belirgin'}."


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
    """Tavır (`STANCE_FEELING`) ya da duygu olayı (`AFFECT_FEELING`) için hafif jest: the event's feeling picks a clip
    from the catalogue. The event itself is the reason (no time gap, C5 G1); none while nobody would see it, the event
    has no table entry or the body knows no clip for that feeling."""
    feel = STANCE_FEELING.get(str(kind or "")) or AFFECT_FEELING.get(str(kind or ""))
    if not feel or not _seen():
        return None
    g = _pick_light(feel, now=now)    # no `exclude`: the event is the reason; the motion memory weights repeats down
    if not g:
        return None
    note_played(g, now)
    return g


def _embody(kind: str) -> None:
    """Olayı bedene taşı: hafif jest (varsa; source="auto", duruş değiştirmez) + yüz güncellemesi. Hata yutulur:
    beden ulaşılamasa da duygu ve irade sürer."""
    g = react(kind)
    if g:
        try:
            import jarvis_bridge

            if not jarvis_bridge.send_action(g, {}, source="auto"):
                not_played(g)   # the body refused: she did not do it (the refusal sits in the ActionLedger)
        except (ImportError, OSError, RuntimeError, ValueError, TypeError, AttributeError):
            _swallowed()
    try:
        from core import emotion_sync

        emotion_sync.push(force=True)
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, AttributeError, KeyError):
        _swallowed()


def _on_affect(kind: str = "", **_payload) -> None:
    """`affect.changed`: yalnız tabloda karşılığı olan olaylar (küstü, küslük geçti, öfkeyle ret, kıskançlık)."""
    if str(kind or "") in AFFECT_FEELING:
        _embody(str(kind))


def _on_stance(tavir: str = "", **_payload) -> None:
    """`will.stance`: müzakerede seçilen tavır."""
    if str(tavir or "") in STANCE_FEELING:
        _embody(str(tavir))


def reset_for_tests(seed: object = "gesture-test") -> None:
    with _LOCK:
        _state["last"] = ""
        _state["fast"] = set()
        _state["turn"] = set()
        _state["trace"] = {}
        _state["trace_t"] = None
        _state["log"] = []
        _state["reflex_phrase"] = {}
        _state["act"] = {}
        _state["first"] = {}
        _state["wait"] = []
        _state["fresh"] = False
        _state["ex"] = 0
        _state["asked"] = []
        _state["acts"] = []
    _RNG.seed(str(seed))


try:
    from core import bus as _bus

    _bus.subscribe(_bus.AFFECT_CHANGED, _on_affect, module="gesture")
    _bus.subscribe(_bus.WILL_STANCE, _on_stance, module="gesture")
except (ImportError, AttributeError, ValueError):
    _swallowed()
