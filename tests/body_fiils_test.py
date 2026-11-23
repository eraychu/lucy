"""C5 V1 watching-together body verbs (`core/mind/body_fiils`) and their shell glue (`body/watch_seat`, fake pet).

Backend: options only while a watch target lives (C4 `izle` or the dev target); gaze target `izle` on the picture
while it lives, cleared after; `yanina_git`/`otur` send the K8 seat request with liking + fatigue; Eray-seated ->
zero self stand (no `kalk` option, executor refuses, the posture machine refuses); `kus` raises the `uzaklas` share;
the "stay put" rule closes the walking verbs; shell evidence (note_yer + POSTURE_CHANGED) is the only arrival proof.
Shell (fake pet, no Qt window): a ledge seat goes through S1's route to the chosen hwnd and sits (source self); a
floor `otur` walks and sits; fullscreen never puts her on the picture's top edge.

Run: python tests/body_fiils_test.py
"""
from __future__ import annotations

import os
import random
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
import config.settings  # noqa: E402,F401  (.env loads with override=True: env below is written AFTER it)

TMP = Path(tempfile.mkdtemp(prefix="body_fiils_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
for _k, _n in (("JARVIS_LIFE_FILE", "life.json"), ("JARVIS_WILL_FILE", "will.json"),
               ("JARVIS_RAPPORT_FILE", "rapport.json"), ("JARVIS_COMMITMENTS_FILE", "commitments.json"),
               ("JARVIS_ABSENCE_FILE", "absence.json"), ("JARVIS_ACTIVITY_FILE", "activity.json"),
               ("JARVIS_LUCY_STATE_FILE", "lucy_state.json")):
    os.environ[_k] = str(TMP / _n)

from body import gaze  # noqa: E402
from core import posture, state_manager  # noqa: E402
from core.mind import advertisers as AD  # noqa: E402
from core.mind import arbiter as A  # noqa: E402
from core.mind import body_fiils as B  # noqa: E402
from core.mind import initiative as I  # noqa: E402
from core.mind import life, motion, rapport, urges as U, will  # noqa: E402
from perception import watch_activity as W  # noqa: E402
from soul import mood  # noqa: E402

PASS = 0
RECT = (900, 700, 1600, 1000)


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _under(p) -> bool:
    return TMP.resolve() in Path(p).resolve().parents


def fresh(seed="v1"):
    I.reset_for_tests()
    U.reset_for_tests()
    U.set_seed_for_tests(seed)
    A.reset_for_tests()
    A._RNG.seed(f"a:{seed}")
    AD.reset_for_tests()
    W.reset_for_tests()
    B.reset_for_tests()
    gaze._reset_for_tests()
    posture.reset_machine()
    motion.reset()
    life.reset_for_tests(str(TMP / f"life_{seed}.json"))
    will.reset_for_tests(str(TMP / f"will_{seed}.json"))
    rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
    mood.flush()
    mood.MOOD_PATH = TMP / f"mood_{seed}.json"
    mood.reset()
    for name, p in (("life", life.STORE), ("will", will.STORE), ("rapport", rapport.STORE), ("mood", mood.MOOD_PATH)):
        if not _under(p):
            raise SystemExit(f"ABORT: {name} store not under temp dir: {p}")
    I._hakem_hazir()
    for ad in list(A.reklamcilar()):
        if ad not in (B.AD, "hic"):
            A.unregister(ad)


def _ctx(activity="izliyor"):
    return I.Context(activity=activity, title="x", idle_sec=0.0, since_chat=1e9)


class World:
    """Eray here and audible; Lucy silent; the shell queue records commands."""

    def __init__(self, kus=(0.0, "")):
        self.cmds: list[dict] = []
        self._p = [patch("core.presence.audible_ok", return_value=(True, "")),
                   patch("core.presence.is_away", return_value=False),
                   patch.object(I, "_lucy_audible", lambda: False),
                   patch.object(state_manager, "can", lambda action, now=None: True),
                   patch.object(B, "kus_ofke", lambda: kus),
                   patch.object(B, "_komut", self._komut)]

    def _komut(self, cmd):
        self.cmds.append(dict(cmd))
        return True

    def __enter__(self):
        for p in self._p:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._p):
            p.stop()


def _names(d=None, kaynak="tick"):
    d = d or A.durum_al((), (B.OLAY,), kaynak, _ctx())
    return {s.ad: s for s in B._secenekler(d)}


def test_options_follow_target() -> None:
    fresh("hedef")
    with World():
        check(not _names(), "no watch target -> no body options")
        B.dev_hedef(RECT, fullscreen=False, ttl=60)
        n = _names()
        check({"beden:yanina_git", "beden:otur"} <= set(n), f"dev target + standing -> yanina_git, otur ({set(n)})")
        check(B.OLAY in n["beden:yanina_git"].tetik and n["beden:yanina_git"].tur == "beden",
              "yanina_git is a beden option triggered by the watch-place event")
        check(not _names(kaynak="davet:hareket"), "Eray's roam invitation is not a watch decision")
        a = gaze.active()
        check(a is not None and a["why"] == "izle" and a["rect_phys"] == RECT, f"gaze on the picture ({a})")
        B.dev_hedef(None)
        check(gaze.active() is None, "target gone -> gaze slot cleared")
        # the C4 watch is a target too (its place from watch_activity)
        with patch.object(W, "aktif", lambda: {"etkinlik": "erayla_izlemek", "izlenen": {"rect": RECT, "monitor": "m"}}):
            check(B.hedef()["kaynak"] == "izle" and "beden:otur" in _names(), "C4 izle place -> options")
            B.sync()
            check((gaze.active() or {}).get("why") == "izle", "C4 watch -> gaze on")
        B.sync()
        check(gaze.active() is None, "the watch ended -> gaze cleared at the next sync")


def test_yap_sends_seat_request() -> None:
    fresh("yap")
    with World() as w:
        B.dev_hedef(RECT, fullscreen=True, ttl=60)
        ok, why = B.yap(B.YANINA)
        c = w.cmds[-1]
        check(ok and c["op"] == "izle_yer" and c["kip"] == "yanina" and c["rect"] == list(RECT)
              and c["fullscreen"] is True and 0.0 <= c["sevgi"] <= 1.0 and "yorgunluk" in c and c["source"] == "self",
              f"yanina_git -> izle_yer request ({c})")
        B.note_yer(c["istek"], "yola_cikti", {"tur": "zemin", "x": 2200, "otur": False, "ortme": 0.0, "skor": 0.9})
        check(not B.yaninda(), "on the way is not next to it (no assumed arrival)")
        B.note_yer(c["istek"], "vardi")
        check(B.yaninda() and "beden:yanina_git" not in _names(), "arrived -> next to it, no second yanina_git")
        B.on_posture(old="standing", new="walking", source="auto")
        check(not B.yaninda(), "moved away after the arrival -> not next to it any more")
        B.note_yer("baska", "vardi")
        check(not B.yaninda(), "another request's report is ignored")
    fresh("yap2")
    B.dev_hedef(RECT, ttl=60)
    with patch.object(state_manager, "can", lambda action, now=None: True):
        ok, _ = B.yap(B.OTUR)
    check(not ok and B.snapshot()["yer"]["durum"] == "engellendi", "no shell -> blocked (no fake start)")
    with World(), patch.object(state_manager, "can", lambda action, now=None: False):
        names = _names()
        ok, why = B.yap(B.YANINA)
    check(not ok and not ({"beden:yanina_git", "beden:otur", "beden:uzaklas"} & set(names)),
          f"'stay put' rule -> no walking verb ({why})")


def test_eray_seated_no_self_stand() -> None:
    fresh("e1")
    with World(kus=(0.9, "Eray'a küstün")) as w:
        B.dev_hedef(RECT, ttl=120)
        check(posture.gate("sitting", "user", "test").accepted, "Eray sits her down")
        n = _names()
        check("beden:kalk" not in n and "beden:uzaklas" not in n, f"Eray-seated -> no kalk / uzaklas ({set(n)})")
        ok, why = B.yap(B.KALK)
        check(not ok and "Eray" in why, f"kalk executor refuses Eray's seat ({why})")
        ok, _ = B.yap(B.UZAKLAS)
        check(not ok, "uzaklas does not stand her up from Eray's seat")
        picks = []
        for i in range(120):
            sec = A.karar((), (B.OLAY, "duygu", "etkinlik_bitti"), "tick", _ctx(), rng=random.Random(i))
            if sec is not None:
                picks.append(sec.secenek.ad)
                A.yurut(sec)
        stands = [c for c in w.cmds if c.get("op") == "pose" and c.get("pose") == "standing"]
        check(not stands and "beden:kalk" not in picks, f"0 self stands from Eray's seat ({len(stands)})")
        check(not posture.gate("standing", "self", "test").accepted and posture.current() == "sitting",
              "the posture machine refuses a self stand from Eray's seat too")
    fresh("self")
    with World() as w:
        B.dev_hedef(RECT, ttl=120)
        posture.gate("sitting", "self", "test")
        n = _names()
        check("beden:kalk" in n and n["beden:kalk"].tur == "beden" and n["beden:kalk"].kalkis,
              "self seat -> kalk is offered (a body act through the rise gate)")
        ok, _ = B.yap(B.KALK)
        check(ok and w.cmds[-1] == {"op": "pose", "pose": "standing", "source": "self", "reason": "izle: kalk"},
              "kalk -> a self-sourced stand command")
        B.dev_hedef(None)
        check("beden:kalk" not in _names(), "watch over and not a seat she was taken to -> no kalk")


def _share(kus) -> float:
    fresh("kus")
    n, uz = 0, 0
    with World(kus=kus):
        B.dev_hedef(RECT, ttl=120)
        for i in range(200):
            sec = A.karar((), (B.OLAY, "duygu"), "tick", _ctx(), rng=random.Random(i))
            if sec is None:
                continue
            n += 1
            uz += sec.secenek.ad == "beden:uzaklas"
    return uz / max(1, n)


def test_kus_raises_uzaklas() -> None:
    calm, sulky = _share((0.0, "")), _share((0.8, "Eray'a küstün"))
    check(calm == 0.0 and sulky > 0.2, f"kus raises the uzaklas share ({calm:.2f} -> {sulky:.2f})")
    fresh("kus2")
    with World(kus=(0.8, "Eray'a küstün")) as w:
        B.dev_hedef(RECT, ttl=120)
        posture.gate("sitting", "self", "test")
        ok, _ = B.yap(B.UZAKLAS)
        ops = [(c["op"], c.get("pose") or c.get("kip")) for c in w.cmds]
        check(ok and ops == [("pose", "standing"), ("izle_yer", "uzak")],
              f"sulking from her own seat: stand, then walk away ({ops})")
        n = _names()
        y = n.get("beden:yanina_git")
        check(y is None or y.bilesenler[0].x < 0.25, "sulking dampens the pull to go next to it")


def test_rise_gate_and_gaze() -> None:
    """Getting up is a body act gated by `rise_receptivity` (not by Eray watching); the gaze slot is not re-bumped
    over a newer writer; a failed S1 ledge route reports `yarida`."""
    import dataclasses

    fresh("rise")
    with World(kus=(0.8, "Eray'a küstün")):
        B.dev_hedef(RECT, ttl=120)
        check(I.rise_receptivity(_ctx()) == 0.0, "standing -> nothing to rise from")
        posture.gate("sitting", "self", "test")
        check(I.rise_receptivity(_ctx()) == 1.0 and I.rise_receptivity(_ctx("görüşme")) == 0.0,
              "own seat -> open to rising; Eray in a call -> closed")
        d = A.durum_al((), (B.OLAY,), "tick", _ctx())
        n = {s.ad: s for s in B._secenekler(d)}
        kalk, uz = n.get("beden:kalk"), n.get("beden:uzaklas")
        check(kalk is not None and uz is not None and uz.kalkis and uz.tur == "beden",
              "seated + sulking -> uzaklas begins by rising (beden, kalkis)")
        away = dataclasses.replace(d, varlik="away")
        check(A._kapi(kalk, away) and A._kapi(uz, away), "she may get up while Eray is away (no audience gate)")
        check(not A._kapi(kalk, dataclasses.replace(d, kalkis_alicilik=0.0)), "rise gate closed -> no kalk")
        check(d.beden_alicilik == 0.0, "the standing body's gate stays closed while seated")
    fresh("seated_watch")
    with World() as w:
        posture.gate("sitting", "self", "test")
        B.dev_hedef((0, 0, 1920, 1032), fullscreen=True, ttl=120)
        otur = {s.ad: s for s in B._secenekler(A.durum_al((), (B.OLAY,), "tick", _ctx()))}.get("beden:otur")
        check(otur is not None and otur.kalkis, "seated in her own seat when the picture appears -> otur (rise gate)")
        ok, why = B.yap(B.YANINA)
        check(ok and w.cmds[-1]["op"] == "izle_yer" and w.cmds[-1]["fullscreen"] is True,
              f"watch_start while in her own seat -> the shell judges stay / move (L-V1 bug 2) ({why})")
    fresh("rise_e1")
    with World():
        posture.gate("sitting", "user", "test")
        check(I.rise_receptivity(_ctx()) == 0.0, "Eray's seat -> closed (E1)")
        B.dev_hedef(RECT, ttl=120)
        ok, why = B.yap(B.OTUR)
        check(not ok and "Eray" in why, f"Eray's seat -> refused with the reason ({why})")
    fresh("gaze")
    B.dev_hedef(RECT, ttl=120)
    gaze.set_gaze_target("dev", point_logical=(10, 20), ttl=30)
    B.sync()
    check((gaze.active() or {}).get("why") == "dev", "an unchanged watch does not steal the gaze from a newer writer")
    B.dev_hedef(RECT, ttl=120)
    check((gaze.active() or {}).get("why") == "izle", "a new dev target sets the gaze again")
    fresh("kenar")
    with B._LOCK:
        B._S["yer"] = {"istek": "k1", "kip": "otur", "rect": RECT, "durum": "yola_cikti", "kaydi": False,
                       "koltuk": {"tur": "kenar", "hwnd": 42, "otur": True}}
    B.note_kenar(7, False, "başka pencere")
    check(B.snapshot()["yer"]["durum"] == "yola_cikti", "another window's seat outcome is ignored")
    B.note_kenar(42, False, "yolda kesildi")
    check(B.snapshot()["yer"]["durum"] == "yarida", "a failed S1 ledge route -> yarida (no assumed arrival)")


# ---------------------------------------------------------------- shell glue (fake pet)
def _shell():
    import sit_window_test as sw
    from body import pet_windows

    class WatchPet(sw.SitPet):
        def _roam_windows(self):
            return sw.ledge_mod.pet_windows.list_windows(set())

    return sw, pet_windows, WatchPet


def _pet(sw, WatchPet, cx=300, seed=0):
    sw.rt.setup()
    random.seed(seed)
    sw.ledger.reset()
    posture.register_applier(None)
    sw.ledge_mod.pet_windows = sw.FakeWindows(sw.TOP)
    return WatchPet(cx=cx)


def _send(pet, kip, rect, fullscreen=None):
    istek = f"t{random.random():.6f}"
    with B._LOCK:
        B._S["yer"] = {"istek": istek, "kip": kip, "rect": tuple(rect), "durum": "istendi", "koltuk": None,
                       "kaydi": False}
    pet._handle_cmd({"op": "izle_yer", "kip": kip, "istek": istek, "rect": list(rect), "fullscreen": fullscreen,
                     "sevgi": 0.7, "yorgunluk": 0.0, "source": "self"})
    return istek


def test_shell_seats() -> None:
    """Fake pet on the route harness's fake clock (the same set-up as `sit_window_test.main`)."""
    sw, pet_windows, WatchPet = _shell()
    import body.bridge as bridge
    from body import watch_seat
    from core import self_state

    loco, ledge = sw.loco, sw.ledge_mod
    saved = (loco.time, bridge.time, loco.body_state, loco._walk_log, bridge._walk_log, bridge._ledge_log,
             ledge._ledge_log, self_state.record_ledge, self_state.record_contact, ledge.pet_windows,
             watch_seat._walk_log)
    loco.time = bridge.time = sw.CLOCK
    watch_seat._walk_log = lambda msg, level="info": sw.rt.LOGS.append(str(msg))
    loco.body_state = lambda: dict(sw.rt.STATE)
    loco._walk_log = bridge._walk_log = lambda msg, level="info": sw.rt.LOGS.append(str(msg))
    ledge._ledge_log = bridge._ledge_log = lambda *a, **k: None
    self_state.record_ledge = self_state.record_contact = lambda *a, **k: None
    try:
        _shell_seats(sw, WatchPet)
    finally:
        (loco.time, bridge.time, loco.body_state, loco._walk_log, bridge._walk_log, bridge._ledge_log,
         ledge._ledge_log, self_state.record_ledge, self_state.record_contact, ledge.pet_windows,
         watch_seat._walk_log) = saved


def _shell_seats(sw, WatchPet) -> None:
    B.reset_for_tests()
    B.install()
    win = (900, sw.TOP, 1600, sw.TOP + 300)
    kinds = set()
    for seed in range(12):
        B.reset_for_tests()
        pet = _pet(sw, WatchPet, cx=300, seed=seed)
        _send(pet, "otur", win)
        y = B.snapshot()["yer"]
        kol = y.get("koltuk") or {}
        check(y["durum"] in ("yola_cikti", "vardi") and kol.get("ortme") == 0.0, f"seed {seed}: a clear seat ({y})")
        if kol.get("tur") == "kenar":
            check(pet._route is not None and pet._route["ledge"]["hwnd"] == 42
                  and pet._route["then"] == "sit_ledge:42", "ledge seat -> S1's route to the chosen window")
            sw.jump_run(pet)
            check(posture.current() == "ledge_sitting" and B.snapshot()["yer"]["durum"] == "vardi"
                  and posture.get_machine().snapshot()["entered_source"] == "self",
                  "S1 seat on the watched window's top, source self; POSTURE_CHANGED proves the arrival")
        else:
            sw.rt.run(pet, 30, until=lambda p: sw.rt.done(p))
            check(posture.current() == "sitting" and B.snapshot()["yer"]["durum"] == "vardi",
                  f"floor otur: walked there and sat (source self) ({posture.current()}, {B.snapshot()['yer']})")
            cx = pet.x() + pet.width() / 2
            check(cx + pet.width() / 2 <= win[0] or cx - pet.width() / 2 >= win[2] or pet.y() + pet.height() <= win[1],
                  "the floor seat does not cover the picture")
        kinds.add(kol.get("tur"))
    check(kinds == {"kenar", "zemin"}, f"seats are drawn by score, not by rule ({kinds})")
    logs = " | ".join(sw.rt.LOGS)
    check("[izle] kip=otur" in logs and "adaylar=" in logs and "[izle] seçilen" in logs,
          "the L-V1 log lines: candidates and the chosen seat")
    # fullscreen: never the picture's top edge
    for seed in range(8):
        B.reset_for_tests()
        pet = _pet(sw, WatchPet, cx=300, seed=seed)
        _send(pet, "otur", win, fullscreen=True)
        kol = B.snapshot()["yer"].get("koltuk") or {}
        check(not kol.get("kendi") and (pet._route is None or not pet._route.get("ledge")),
              f"fullscreen -> no seat on the picture's top edge ({kol})")
    # L-V1 bug 2: already in her own floor seat. Still a good spot -> she stays; a fullscreen picture over it -> she
    # gets up (self stand, the kalk path) and walks to a clear spot; Eray's seat -> refused with the reason.
    stays = 0
    for seed in range(10):
        B.reset_for_tests()
        pet = _pet(sw, WatchPet, cx=750, seed=seed)
        check(posture.gate("sitting", "self", "test").accepted, "she sat down herself")
        _send(pet, "otur", win)
        y = B.snapshot()["yer"]
        check(y["durum"] in ("vardi", "yola_cikti") and "ayakta" not in str(y.get("neden")),
              f"seed {seed}: seated in her own seat is no refusal ({y})")
        if y["durum"] == "vardi":
            stays += 1
            check(posture.current() == "sitting" and getattr(pet, "_route", None) is None, "stays seated, no walk")
        else:
            check(posture.current() != "sitting", "a better spot -> she got up first")
    check(stays >= 5, f"her own good seat mostly wins (stayed {stays}/10)")
    B.reset_for_tests()
    pet = _pet(sw, WatchPet, cx=300, seed=1)
    posture.gate("sitting", "self", "test")
    _send(pet, "otur", (0, 0, 1920, 1032), fullscreen=True)
    y = B.snapshot()["yer"]
    kol = y.get("koltuk") or {}
    check(y["durum"] == "yola_cikti" and kol.get("ortme") == 0.0 and kol.get("monitor") == "monitör 1"
          and posture.current() == "standing" and getattr(pet, "_route", None) is not None,
          f"fullscreen over her floor seat -> gets up, walks to the other monitor's clear floor ({y})")
    B.reset_for_tests()
    pet = _pet(sw, WatchPet, cx=300, seed=2)
    posture.gate("sitting", "user", "test")
    _send(pet, "otur", (0, 0, 1920, 1032), fullscreen=True)
    y = B.snapshot()["yer"]
    check(y["durum"] == "engellendi" and "Eray" in y.get("neden", "") and posture.current() == "sitting",
          f"Eray's seat -> refused with the reason, still seated (E1) ({y})")
    # R1b: after an arrival any walk leaves the spot (the shell never sets a `walking` posture): yaninda goes false
    for seed in range(6):
        B.reset_for_tests()
        pet = _pet(sw, WatchPet, cx=300, seed=seed)
        _send(pet, "yanina", win)
        if B.snapshot()["yer"].get("koltuk", {}).get("tur") != "zemin":
            continue
        sw.rt.run(pet, 30, until=lambda p: sw.rt.done(p))
        h = {"rect": win}
        check(B.snapshot()["yer"]["durum"] == "vardi" and B.yaninda(h), "floor yanina arrived")
        pet._handle_cmd({"op": "walk_to", "x": 1700, "source": "auto"})
        check(not B.yaninda(h) and B.snapshot()["yer"]["kaydi"], "a walk away after the arrival -> no longer next to it")
        break
    else:
        check(False, "no floor yanina seat drawn in 6 seeds")
    B.reset_for_tests()
    with B._LOCK:
        B._S["yer"] = {"istek": "k2", "kip": "otur", "rect": win, "durum": "yola_cikti", "kaydi": False,
                       "koltuk": {"tur": "zemin"}}
    B.note_moved()
    check(not B.snapshot()["yer"]["kaydi"], "a request still on its way is not marked by its own walk")
    # standing on a window top (stood up from a ledge): she drops first, no walk from up there
    B.reset_for_tests()
    pet = _pet(sw, WatchPet, cx=1200)
    pet.move(pet.x(), sw.TOP - pet.height())
    _send(pet, "uzak", win)
    check(B.snapshot()["yer"]["durum"] == "engellendi", "on a window top -> blocked (she drops first)")


def main() -> int:
    for t in (test_options_follow_target, test_yap_sends_seat_request, test_eray_seated_no_self_stand,
              test_kus_raises_uzaklas, test_rise_gate_and_gaze, test_shell_seats):
        t()
        print(f"OK {t.__name__}")
    print(f"body_fiils_test: {PASS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
