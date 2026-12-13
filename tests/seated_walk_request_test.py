"""A walk asked of a seated Lucy stands her up first, on the posture authority's evidence (2026-12-12 live bug).

Live: Eray said "biraz kenara çekil" while she sat; the walk was refused ("ayakta değildin") yet she SAID she would get up
and never did. Now `initiative._yuru` (the one path of `move_on_request`, `walk_to`, `bind_own_words`) asks the posture
authority for `standing`, waits for `posture.current() == "standing"` (an engineering bound, no fixed sleep decides),
and only then hands the walk to the shell. Whatever happens, the result she is told is what happened:
  - stood up and walking / arrived  -> "ayağa kalktın, ..."
  - could not stand (refused, locked, asleep, held, body silent, no body) -> "kalkamadın: <neden>; ... yürümedin", and
    NO roam command goes to the shell.
Eray's request stands her up from any seat (his `user` source); her own `[yuru:]` word is hers (`self`; E1 relaxed 2026-12-12: from a
seat of any source, ADR-072).
No Qt, no network: a fake shell applies pose commands on its own thread (as the GUI thread does) and answers roam.

Run: python tests/seated_walk_request_test.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

TMP = Path(tempfile.mkdtemp(prefix="seated_walk_"))
for _k, _n in (("JARVIS_LOG_DIR", "logs"), ("JARVIS_LIFE_FILE", "life.json"), ("JARVIS_WILL_FILE", "will.json"),
               ("JARVIS_RAPPORT_FILE", "rapport.json"), ("JARVIS_COMMITMENTS_FILE", "commitments.json"),
               ("JARVIS_ABSENCE_FILE", "absence.json"), ("JARVIS_ACTIVITY_FILE", "activity.json"),
               ("JARVIS_LUCY_STATE_FILE", "lucy_state.json")):
    os.environ[_k] = str(TMP / _n)

from core import posture, state_manager  # noqa: E402
from core.mind import initiative as I  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class Body:
    """Fake shell: `applier` is the pose queue (applies on another thread after `lag`, through the real gate like the
    GUI thread; `lag=None` = the body never answers); `roam` is the walking performer (records the posture it saw)."""

    def __init__(self, lag=0.05, outcome="yola_cikti", roam_refusals=0):
        self.lag, self.outcome, self.refusals = lag, outcome, roam_refusals
        self.pose_cmds: list[dict] = []
        self.roam_calls: list[dict] = []
        self.roam_saw: list[str] = []

    def applier(self, cmd):
        self.pose_cmds.append(dict(cmd))
        if self.lag is None:
            return True

        def run():
            time.sleep(self.lag)
            posture.gate(cmd["pose"], cmd["source"], cmd.get("reason", ""))
        threading.Thread(target=run, daemon=True).start()
        return True

    def roam(self, yer):
        self.roam_saw.append(posture.current())
        if self.refusals > 0:
            self.refusals -= 1
            return None
        self.roam_calls.append(dict(yer))
        return {"durum": self.outcome, "neden": ""}


def fresh(seat="sitting", by="self", body=None, register_roam=True):
    I.reset_for_tests()
    from core.mind import gesture

    gesture.reset_for_tests()   # her posture act of the exchange belongs to one case
    posture.register_applier(None)
    posture.reset_machine()
    if seat != "standing":
        posture.request(seat, by, "test seat")   # no applier yet: decided right here
    body = body or Body()
    posture.register_applier(body.applier)
    if register_roam:
        I.register(roam=body.roam)
    return body


class World:
    """Eray's 'stay put' rule off, no inner refusal, the stand bound short for the silent-body case."""

    def __init__(self, bound=0.5):
        self._p = [patch.object(state_manager, "can", lambda action, now=None: True),
                   patch.object(state_manager, "reason", lambda action, now=None: "allowed"),
                   patch.object(I, "_ret_istegi", lambda: (0.0, "")),
                   patch.object(I, "_yasam_acik", lambda: True),
                   patch.object(I, "KALKMA_BEKLE_SN", bound)]

    def __enter__(self):
        for p in self._p:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._p):
            p.stop()
        posture.register_applier(None)


def seated_request_stands_then_walks():
    # Her own seat, Eray asks: stand requested (user source), the walk starts only AFTER the machine says standing.
    b = fresh("sitting", "self", Body(lag=0.15, outcome="yola_cikti"))
    with World():
        t0 = time.monotonic()
        ok, res = I.move_on_request("kenara_cekil")
        dt = time.monotonic() - t0
    check(ok, f"seated + request -> done: {res}")
    check(len(b.pose_cmds) == 1 and b.pose_cmds[0]["pose"] == "standing" and b.pose_cmds[0]["source"] == "user",
          f"one stand request, Eray's source: {b.pose_cmds}")
    check(b.roam_saw == ["standing"] and len(b.roam_calls) == 1 and b.roam_calls[0]["niyet"] == "kenara_cekil",
          f"the roam came after standing was verified, once: {b.roam_saw} {b.roam_calls}")
    check(dt >= 0.12, f"it waited for the body's report, not a guess: {dt:.2f}s")
    check(res.startswith("ayağa kalktın, ") and "doğru yürümeye başladın" in res and "vardın" not in res.replace("varmadın", ""),
          f"truthful mid-walk text: {res}")
    check(I.son_yuruyus().get("durum") == "yola_cikti" and I.son_yuruyus().get("kaynak") == "istek", "the walk record")

    # Arrived (the shell's own report): the text says stood up AND arrived.
    b = fresh("sitting", "self", Body(lag=0.02, outcome="vardi"))
    with World():
        ok, res = I.move_on_request("ortaya_gel")
    check(ok and res == "ayağa kalktın, ekranın ortasına vardın", f"arrived text: {res}")

    # Eray's own seat ("otur" said by him): his later request still stands her up (his source outranks).
    b = fresh("sitting", "user", Body(lag=0.02))
    with World():
        ok, res = I.move_on_request("yaklas")
    check(ok and b.roam_saw == ["standing"] and res.startswith("ayağa kalktın, "), f"Eray's seat, Eray's request: {res}")

    # A ledge seat too (the shell leaves the ledge in the same handler)
    b = fresh("ledge_sitting", "self", Body(lag=0.02))
    with World():
        ok, res = I.move_on_request("bos_yer")
    check(ok and b.roam_saw == ["standing"], f"ledge seat: {res}")


def shell_still_finishing_the_stand():
    # The machine says standing, but the shell refuses the first roam asks (still leaving the ledge): asked again
    # until it accepts, and the walk really starts.
    b = fresh("ledge_sitting", "self", Body(lag=0.02, roam_refusals=3))
    with World(bound=2.0):
        ok, res = I.move_on_request("sag_ekran")
    check(ok and len(b.roam_calls) == 1 and len(b.roam_saw) == 4, f"retried until accepted: {res} {b.roam_saw}")

    # It never accepts: the stand is told as done, the walk as not done (no promise).
    b = fresh("sitting", "self", Body(lag=0.02, roam_refusals=10 ** 6))
    with World(bound=0.3):
        ok, res = I.move_on_request("sag_ekran")
    check(not ok and res.startswith("ayağa kalktın ama ") and "yürüyemedin" in res and not b.roam_calls,
          f"stood but the body would not walk: {res}")
    check(I.son_yuruyus().get("durum") == "engellendi", "recorded as blocked")


def cannot_stand_is_told_truthfully():
    # The body never reports standing: bounded, truthful, no walk.
    b = fresh("sitting", "self", Body(lag=None))
    with World(bound=0.3):
        t0 = time.monotonic()
        ok, res = I.move_on_request("kenara_cekil")
        dt = time.monotonic() - t0
    check(not ok and res.startswith("kalkamadın: beden ayağa kalktığını bildirmedi") and "yürümedin" in res, f"silent body: {res}")
    check(not b.roam_calls and 0.25 <= dt < 2.0, f"bounded ({dt:.2f}s) and no walk was asked: {b.roam_calls}")
    y = I.son_yuruyus()
    check(y.get("durum") == "engellendi" and "kalkamadın" in y.get("neden", ""), f"the record says she did not go: {y}")
    line = I.yuruyus_satiri()
    check("gidemedin" in line and "gideceğini söyleme" in line, f"her consciousness line is truthful: {line}")
    check(posture.current() == "sitting", "still sitting (nothing pretended)")

    # The machine refuses (shell logs it in its decision history): reported at once with its own reason, not after the bound.
    b = fresh("sitting", "user", Body(lag=0.02))
    with World(bound=2.0):
        ok, res = I.bind_own_words("Tamam, çekiliyorum. [yuru: kenara_cekil]")   # her own word: `self` source, Eray's seat
    check(ok and b.roam_calls and res.startswith("ayağa kalktın"), f"her word stands her up from Eray's seat (E1 relaxed): {res}")
    check(I.son_yuruyus().get("kaynak") == "kendi_sozu", "recorded as her own word")

    # No shell for pose (decided right here): the machine's own reason
    I.reset_for_tests()
    posture.register_applier(None)
    posture.reset_machine()
    posture.request("sitting", "user", "test seat")
    I.register(roam=Body().roam)
    with World():
        ok, res = I.bind_own_words("[yuru: ortaya_gel]")
    check(ok and posture.current() == "standing", f"no applier: her word stands her up from Eray's seat: {res}")

    # Locked pose (hers or a UI setting; his words no longer lock it), asleep, held, no body, hidden body, 'stay put'
    b = fresh("sitting", "self", Body())
    posture.set_locked(True)
    with World():
        ok, res = I.move_on_request("yaklas")
    posture.set_locked(False)
    check(not ok and "kalkamadın: duruşun kilitli (kendi koyduğun ya da ayarlardan gelen bir kilit)" in res and not b.pose_cmds and not b.roam_calls, f"locked: {res}")
    for seat, by, word in (("grabbed", "physical", "tutuluyorsun"),):
        b = fresh(seat, by, Body())
        with World():
            ok, res = I.move_on_request("yaklas")
        check(not ok and f"kalkamadın: {word}" in res and not b.pose_cmds and not b.roam_calls, f"{seat}: {res}")
    # asleep: the posture authority lets her own stand leave it (machine SELF_LEAVABLE), so no code line refuses it first
    b = fresh("sleeping", "auto", Body())
    with World():
        ok, res = I.move_on_request("yaklas")
    check("uyuyorsun" not in res, f"sleeping is not refused by a code line any more: {res}")
    b = fresh("sitting", "self", Body(), register_roam=False)
    with World():
        ok, res = I.move_on_request("yaklas")
    check(not ok and "kalkamadın: beden şu an yürüyemiyor" in res and not b.pose_cmds, f"no walking body: {res}")
    b = fresh("sitting", "self", Body())
    with World(), patch.object(state_manager, "reason", lambda action, now=None: "mode_off:autonomous_movement"):
        ok, res = I.move_on_request("yaklas")
    check(not ok and "dolaşma modun kapalı" in res and "Eray'ın bir sözü bunu kapatmaz" in res and not b.pose_cmds and not b.roam_calls, f"stay put: {res}")
    # Quiet hours hold back only walks she starts herself: Eray's own request still stands her up and walks (live
    # 2026-12-12 02:53: refused at night with "yerinde dur demiştin", which he never said), and her own walk is told the
    # real reason, never his name.
    b = fresh("sitting", "self", Body())
    with World(), patch.object(state_manager, "reason", lambda action, now=None: "quiet_hours"):
        ok, res = I.move_on_request("yaklas")
        mine = I._roam_engeli("self")
    check(ok and "dolaşma modun kapalı" not in res and b.pose_cmds, f"his request at night walks: {res}")
    check("sessiz saat" in mine and "Eray" not in mine, f"her own walk at night is told the real reason: {mine}")
    b = fresh("sitting", "self", Body())
    with World(), patch("core.body_views.desktop_hidden", lambda: True):
        ok, res = I.move_on_request("yaklas")
    check(not ok and "web sayfasında" in res and not b.pose_cmds, f"body is on a web page: {res}")


def her_own_word_and_standing_cases():
    # Her own `[yuru:]` word from her own seat: stands (self source), then walks; the old gate still keeps the tag unTaught
    b = fresh("sitting", "self", Body(lag=0.02))
    with World():
        check(I._soz_yurur_mu() is False, "the tag is not taught while she sits")
        ok, res = I.bind_own_words("Tamam, çekiliyorum. [yuru: kenara_cekil]")
    check(ok and b.pose_cmds[0]["source"] == "self" and b.roam_saw == ["standing"] and res.startswith("ayağa kalktın, "),
          f"her word from her own seat: {res} {b.pose_cmds}")
    check(I.son_yuruyus().get("kaynak") == "kendi_sozu", "her word is her own source")

    # Asleep / held: her word does not even try
    fresh("sleeping", "auto", Body())
    with World():
        ok, res = I.bind_own_words("[yuru: bos_yer]")
    check(not ok and res == "beden şu an yürüyemez", f"asleep: {res}")

    # Already standing: unchanged (no stand request, no prefix)
    b = fresh("standing", "self", Body(outcome="yola_cikti"))
    with World():
        ok, res = I.move_on_request("ortaya_gel")
    check(ok and not b.pose_cmds and len(b.roam_calls) == 1 and not res.startswith("ayağa"), f"standing: unchanged: {res}")
    check("doğru yürümeye başladın" in res, res)
    # her own-life `git` (walk_to) keeps its own gate: she has the `kalk` act for getting up first
    b = fresh("sitting", "self", Body())
    with World():
        ok, res = I.walk_to("ortaya_gel", "kendi_karari")
    check(not ok and "ayakta değilsin" in res and not b.pose_cmds and not b.roam_calls, f"walk_to keeps can_walk: {res}")

    # Landing settles into standing by itself: the request only waits for it
    b = fresh("standing", "self", Body())
    posture.gate("landing", "physical", "test")
    with World(bound=3.0):
        ok, res = I.move_on_request("ortaya_gel")
    check(ok and not b.pose_cmds and b.roam_saw == ["standing"], f"landing: waited, no stand request: {res}")


def open_holds_are_told_not_obeyed():
    """Walking while she has open holds (his body request she accepted, her own standing choice): nothing is blocked or lifted,
    the outcome only carries the holds' ids and words so her mind can drop one (`[birak:id]`). No holds -> no line."""
    from core.mind import rapport

    rapport.reset_for_tests(str(TMP / "rapport_holds.json"))
    b = fresh("sitting", "self", Body())
    with World():
        ok, res = I.move_on_request("kenara_cekil")
    check(ok and "açık tuttukların" not in res, f"no holds -> no line: {res}")
    h = rapport.note_body_request("biraz öyle kal", "yazi")
    b = fresh("sitting", "self", Body())
    with World():
        ok, res = I.move_on_request("kenara_cekil")
    check(ok and b.roam_calls and b.pose_cmds, f"an open hold does not block or lift anything: {res}")
    check(f"açık tuttukların: {h.id} «biraz öyle kal»" in res, f"the hold's id and words are in the outcome: {res}")
    check("kural" not in res.lower() and "yerinde dur" not in res, "no rule talk, no parsing of his words")
    b = fresh("sitting", "self", Body(lag=None))
    with World():
        ok, res = I.move_on_request("kenara_cekil")
    check(not ok and "kalkamadın" in res and f"açık tuttukların: {h.id}" in res, f"a refused stand carries it too: {res}")
    from core.turn import provenance
    provenance.begin_turn(provenance.eray_turn("kenara çekil"))   # a tracked clean turn: an untracked thread quarantines (review W1 MF2)
    check(rapport.drop_hold(h.id, "yürümek istedim")[0], "she can drop it")
    b = fresh("sitting", "self", Body())
    with World():
        ok, res = I.move_on_request("kenara_cekil")
    check(ok and "açık tuttukların" not in res, f"dropped -> gone from the outcome: {res}")
    check(I.yuruyus_satiri() == I._yuruyus_ham(), "the walk line has no rule part any more")


def stale_view_tag_does_not_end_this_turns_seat():
    """Live 2026-12-12 (s4): the reply is composed in parallel with Understanding, from the body as it was when Eray spoke;
    `soul/self_control` then sat her (`self`), and the reply's `[yuru:]` (written before she sat) stood her up one second
    later while she said "oturdum". A tag from before her seat in THIS turn is not her decision about the seat: no stand-up,
    and her next snapshot says so. A later turn's tag is hers again.
    ROLLBACK PATH ONLY (`beden.anlama_oynatir` on: the understanding sits her in code). By default her own posture tag
    is the only thing that sits her (`own_posture_tag_and_walk_tag_conflict`)."""
    with patch.dict(os.environ, {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}):
        _stale_view_tag_case()


def _stale_view_tag_case():
    b = fresh("standing", "self", Body(lag=0.02))
    posture.register_applier(None)
    I.note_user_chat()                                  # Eray's word
    time.sleep(0.03)
    posture.request("sitting", "self", "Eray: yere otur")   # self_control, decided right here
    posture.register_applier(b.applier)
    with World():
        ok, res = I.bind_own_words("Tamam, oturdum. [yuru: kenara_cekil]")
    check(not ok and "bu turda oturdun" in res and not b.pose_cmds and not b.roam_calls, f"same-turn tag: {res}")
    check(posture.current() == "sitting", "she is still sitting")
    y = I.son_yuruyus()
    check(y.get("kaynak") == "kendi_sozu" and y.get("durum") == "engellendi" and "bu turda oturdun" in y.get("neden", ""),
          f"the record says she did not go, and why: {y}")
    check("gidemedin" in I.yuruyus_satiri() and "gideceğini söyleme" in I.yuruyus_satiri(), "her snapshot line is truthful")
    # the next turn: Eray speaks again, her new reply carries the tag -> her own decision, she stands and walks
    time.sleep(0.03)   # (the wall clock ticks in ~15 ms steps on Windows)
    I.note_user_chat()
    posture.register_applier(b.applier)   # (leaving a World unregisters the shell)
    with World():
        ok, res = I.bind_own_words("Tamam, çekiliyorum. [yuru: kenara_cekil]")
    check(ok and b.pose_cmds and b.pose_cmds[0]["source"] == "self" and b.roam_calls, f"a later turn's tag is hers: {res}")
    # a seat she has had since BEFORE Eray's word is not "this turn's seat"
    b = fresh("standing", "self", Body(lag=0.02))
    posture.register_applier(None)
    posture.request("sitting", "self", "earlier")
    time.sleep(0.03)
    posture.register_applier(b.applier)
    I.note_user_chat()
    with World():
        ok, res = I.bind_own_words("[yuru: bos_yer]")
    check(ok and b.roam_calls, f"an older seat does not block her tag: {res}")


def own_posture_tag_and_walk_tag_conflict():
    """Wave 2c (2026-12-12): her posture tag and her `[yuru:]` tag in one reply both run, in the order she wrote them (no code
    arbitration): sit then walk = she stands up and walks (that is what she wrote); walk then sit = the walk, and the sit when
    the walk ends (`note_walk`). Only physics refuses (a refused pose, a walk the body will not take), each with its own true
    fact. Nothing is read from words."""
    import jarvis_bridge
    from core.turn import speech

    def stream(text):
        with patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None):
            speech._wrap_directives(lambda s: None)(text)
        time.sleep(0.12)   # the shell queue applies the pose on its own thread

    # sit tag + walk tag: written in that order -> she sits (stream), then stands up and walks (that is what she wrote)
    b = fresh("standing", "self", Body(lag=0.02))
    with World():
        stream("[anim: sit] Tamam, oturuyorum. [yuru: kenara_cekil]")
        check(posture.current() == "sitting" and b.pose_cmds and b.pose_cmds[0]["source"] == "self", f"the sit tag sat her as self: {b.pose_cmds}")
        ok, res = I.bind_own_words("[anim: sit] Tamam, oturuyorum. [yuru: kenara_cekil]")
    check(ok and res.startswith("ayağa kalktın, ") and b.roam_calls and b.roam_saw == ["standing"], f"sit then walk: she stood up and walked: {res} {b.roam_saw}")
    check([c["pose"] for c in b.pose_cmds] == ["sitting", "standing"] and all(c["source"] == "self" for c in b.pose_cmds),
          f"both poses were her own (self): {b.pose_cmds}")
    check("clash" not in res and "aynı cevapta" not in res, "no code arbitration text")
    # walk tag + sit tag: written in that order -> the stream mutes everything after a will tag, so the walk goes first and the
    # sit waits for the walk to end (the shell reports `vardi`)
    b = fresh("standing", "self", Body(lag=0.02))
    from core.mind import gesture
    with World():
        ok, res = I.bind_own_words("Bir bakayım. [yuru: kenara_cekil] [anim: sit]")
        check(ok and b.roam_calls and posture.current() == "standing", f"walk first: {res}")
        check(not [c for c in b.pose_cmds if c["pose"] == "sitting"], "the sit did not happen while she was still walking")
        check(I._S.yuruyus_sonrasi == "sit", f"the sit waits for the walk: {I._S.yuruyus_sonrasi!r}")
        I.note_walk(I.son_yuruyus()["id"], "vardi")
        for _ in range(60):
            if posture.current() == "sitting":
                break
            time.sleep(0.05)
    check(posture.current() == "sitting" and I._S.yuruyus_sonrasi == "", f"the sit was applied when the walk ended: {posture.current()}")
    check(gesture.posture_act().get("pose") == "sitting" and gesture.posture_act().get("by") == "tag", f"the body's outcome was recorded: {gesture.posture_act()}")
    # the walk never began: the sit is not done and she is told
    b = fresh("standing", "self", Body(lag=0.02, roam_refusals=5))
    with World():
        ok, res = I.bind_own_words("[yuru: bos_yer] [anim: sit]")
    check(not ok and I._S.yuruyus_sonrasi == "" and not [c for c in b.pose_cmds if c["pose"] == "sitting"], f"no walk -> no sit: {res}")
    check(gesture.posture_act().get("pose") == "" and "yürüyüş başlamadı" in gesture.posture_act().get("did", ""), f"told: {gesture.posture_act()}")
    # stand tag + walk tag: both can happen
    b = fresh("sitting", "self", Body(lag=0.02))
    with World():
        stream("[anim: sit_to_stand] Kalkıp bakıyorum. [yuru: bos_yer]")
        check(posture.current() == "standing", f"the stand tag stood her: {posture.current()}")
        ok, res = I.bind_own_words("[anim: sit_to_stand] Kalkıp bakıyorum. [yuru: bos_yer]")
    check(ok and b.roam_calls, f"stand + walk is coherent: {res}")
    # a refused posture tag leaves no conflict: the walk goes its own way (and is told its own truth)
    b = fresh("standing", "self", Body(lag=0.02))
    posture.get_machine().base = "falling"
    with World():
        stream("[anim: sit] Oturayım. [yuru: bos_yer]")
        from core.mind import gesture

        check(gesture.posture_act() and not gesture.posture_act()["pose"], f"the sit was refused: {gesture.posture_act()}")
        ok, res = I.bind_own_words("[anim: sit] Oturayım. [yuru: bos_yer]")
        check("kalkamadın" in res or not ok, f"a refused posture tag leaves the walk its own truth: {res}")
    # a walk tag alone, a new exchange, and the rollback path are unchanged
    b = fresh("standing", "self", Body(lag=0.02))
    with World():
        ok, res = I.bind_own_words("Bakıyorum. [yuru: bos_yer]")
    check(ok and b.roam_calls, f"a walk tag alone: {res}")
    b = fresh("standing", "self", Body(lag=0.02))
    with World():
        stream("[anim: sit] Tamam. [yuru: kenara_cekil]")
        from core.mind import gesture

        gesture.fast_done()   # his next words start a new exchange
        ok, res = I.bind_own_words("[yuru: kenara_cekil]")
    check(ok and b.roam_calls, f"an earlier exchange's seat is not this reply's: {res}")


def automatic_paths_never_stand_her_up():
    """Review W2A H: an automatic path (the roam urge / free roam, a reflex or urge clip = source `auto` / `speech`) leaves her
    in whatever seat she is in, whoever entered it: her roam is her decision (`walk_to` / `[yuru:]` stand her up as `self`),
    the urge only wakes her mind. Initiative level (the machine level is in posture_self_test)."""
    import jarvis_bridge

    for seat in ("sitting", "lying_side", "ledge_sitting"):
        for by in ("user", "self", "auto"):
            b = fresh(seat, by, Body(lag=0.02))
            with World():
                ok, why = I.can_walk()
                check(not ok and "ayakta değilsin" in why, f"{seat}({by}): the roam is not allowed while seated: {why}")
                ok, res = I.roam()
                check(not ok and not b.roam_calls and not b.pose_cmds, f"{seat}({by}): the free roam did not run, no stand command: {res}")
                check(I.allows_motion("roam")[0] is False, f"{seat}({by}): the urge's gate says no")
                for g in ("sit_to_stand", "stand"):   # a reflex / urge clip is `auto` / `speech`: never a stand-up
                    jarvis_bridge.send_action(g, {}, source="auto")
                    jarvis_bridge.send_action(g, {}, source="speech")
                time.sleep(0.1)
                # the bridge may queue the clip; the posture authority refuses it when the shell applies it
                check(posture.current() == seat, f"{seat}({by}): automatic actions left her seated: {posture.current()}")


def main():
    seated_request_stands_then_walks()
    shell_still_finishing_the_stand()
    cannot_stand_is_told_truthfully()
    her_own_word_and_standing_cases()
    stale_view_tag_does_not_end_this_turns_seat()
    own_posture_tag_and_walk_tag_conflict()
    automatic_paths_never_stand_her_up()
    open_holds_are_told_not_obeyed()
    print(f"seated_walk_request_test: {PASS} checks passed")


if __name__ == "__main__":
    main()
