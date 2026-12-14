"""Spectator in HIS game (Eray 2026-12-13: Lucy may WATCH his VALORANT matches, never touch them).

Fakes only: a fake anti-cheat world (fake SCM + process snapshot), fake frames, a fake input backend, fake DXGI / mss
grabs. No real capture, no input reaches the desktop, no model, no Lucy.

Checked:
- a kernel-anti-cheat game running (vgc + VALORANT): the fast sense's gate is OPEN (watching is allowed) while every
  input hand still refuses with the fact line and nothing reaches the backend; the sense module has no input / hook /
  process-memory API in it;
- while he plays, the sampler's top rate is `seyirci.game_sample_hz` (4), the throttle halves below it and climbs back
  only to it; out of the game the normal 8 Hz;
- moments in his game are published as facts (a flash, a death-screen desaturation);
- the look's big frame comes from DXGI; a black / missing DXGI picture or a DXGI error falls back to mss, and that error
  never shelves DXGI for the sampler;
- her moment block names his game, that it is his, the input limit, and his voice (speaking now; last words N s ago and
  whom the understanding took them for) — facts, no order.
"""
import io
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

TMP = Path(tempfile.mkdtemp(prefix="spectator_his_game_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_MISSIONS_DIR"] = str(TMP / "missions")
os.environ["JARVIS_LUCY_ALAN_DIR"] = str(TMP / "alan")
os.environ["JARVIS_LUCY_ALAN_INDEX"] = str(TMP / "idx" / "alan_index.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")

from perception import anticheat as ac  # noqa: E402
from perception import fast_sense as FS  # noqa: E402
from tests.anticheat_fact_test import VALORANT, FakeBackend, SessionEnv, World  # noqa: E402
from tests.fast_sense_test import Rig, frame_of, steady  # noqa: E402
from tools import hands  # noqa: E402
from tools import input_hands as ih  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def watching_allowed_input_not_refused():
    from core import presence
    from core.mind import initiative
    from perception import omni_watch
    import core.play as play

    with World({"vgc": ac.RUNNING}, procs=[VALORANT]):
        check(ac.protected_game(fresh=True) == VALORANT, "the fake world runs a kernel-anti-cheat game")
        with patch.object(FS, "enabled", lambda: True), \
                patch.dict(omni_watch._state, {"running": True, "paused": ""}), \
                patch.object(presence, "is_away", lambda: False), \
                patch.object(initiative, "work_activity", lambda: "oyun"), \
                patch.object(play, "current", lambda: None):
            check(FS._gate_now() == "", f"his protected game: the sense may watch ({FS._gate_now()!r})")
            check(FS._real_in_game() is True, "the sampler knows he is playing")
        check(not hasattr(hands, "_anticheat_refusal"), "hands layer: no game refusal remains")
        be = FakeBackend()
        with SessionEnv(be) as env:
            outs = [ih.press_keys("w"), ih.mouse("click", x=10, y=20), ih.mouse("move", dx=3, dy=3),
                    ih.type_text("gg"), ih.input_sequence([{"key": "w"}, {"click": "left"}])]
        check(all("çekirdek hile korumalı" not in o for o in outs), f"no input hand refuses for the game: {outs}")
        check(bool(be.ev), f"input reached the backend: {be.ev} {env.fronted}")
        ih.release_all_held()
    src = Path(FS.__file__).read_text(encoding="utf-8")
    for api in ("SendInput", "keybd_event", "mouse_event", "PostMessage", "SendMessage", "SetWindowsHookEx",
                "OpenProcess", "ReadProcessMemory", "WriteProcessMemory", "CreateRemoteThread", "pyautogui"):
        check(api not in src, f"fast_sense has no {api}: screen reading only")


def game_rate():
    rig = Rig(cfg={"seyirci.game_sample_hz": 4.0})
    rig.sense.game_fn = lambda: True
    rng = np.random.RandomState(11)
    seq, _ = steady(rng, 3)
    for f in seq:
        rig.step(f, dt=0.25)
    check(rig.sense.in_game and abs(rig.sense.period() - 0.25) < 1e-9, f"in his game: 4 Hz ({rig.sense.period()})")
    check(rig.sense.status()["in_game"] is True and rig.sense.status()["hz"] == 4.0, f"status: {rig.sense.status()}")
    rig.sense.game_fn = lambda: False
    rig.step(seq[0])
    check(not rig.sense.in_game and abs(rig.sense.period() - 0.125) < 1e-9, "out of the game: back to 8 Hz")
    # throttle in the game: slow grabs halve 4 -> 2; fast grabs climb back to 4, never to 8
    rig.sense.game_fn = lambda: True
    rig.step(seq[1], dt=0.25)
    rig.sense.method = "dxgi"
    rig.sense.grab_ms.extend([9.0] * FS.THROTTLE_WINDOW)
    rig.sense._throttle()
    check(abs(rig.sense.period() - 0.5) < 1e-9, f"slow capture in the game: 2 Hz ({rig.sense.period()})")
    for _ in range(3):
        rig.sense.grab_ms.extend([1.0] * FS.THROTTLE_WINDOW)
        rig.sense._throttle()
    check(abs(rig.sense.period() - 0.25) < 1e-9, f"fast again: back up to the game top, not 8 ({rig.sense.period()})")
    # an unreadable activity = the normal rate (the throttle still guards the cost)
    rig.sense.game_fn = lambda: (_ for _ in ()).throw(RuntimeError("x"))
    rig.step(seq[2])
    check(rig.sense.in_game is False, "unreadable activity: not treated as a game")


def moments_in_game_are_facts():
    rng = np.random.RandomState(12)
    rig = Rig(cfg={"seyirci.game_sample_hz": 4.0})
    rig.sense.game_fn = lambda: True
    seq, base = steady(rng, 20)
    out = []
    for f in seq + [frame_of(250), frame_of(250)] + steady(rng, 8, base)[0]:
        out += rig.step(f, dt=0.25)
    check(len(out) == 1 and out[0]["tur"] == "ekran" and out[0]["parlaklik"] > 0.3 and rig.published == out,
          f"a flash in his game is one published moment fact: {out}")
    keys = set(out[0])
    check({"ani_id", "guc", "fark", "parlaklik", "doygunluk", "ts", "monitor"} <= keys and "oyun" not in str(out[0]),
          "the moment is screen facts only (no game parser, no game label)")


def big_frame_from_dxgi():
    from PIL import Image

    conf = {"seyirci.grab_method": "dxgi"}
    red = np.zeros((1080, 1920, 3), dtype=np.uint8)
    red[..., 0] = 220
    mss_calls = []

    def fake_mss(mon):
        mss_calls.append(mon)
        return Image.new("RGB", (mon["width"], mon["height"]), (0, 200, 0))

    def colour(jpeg):
        img = Image.open(io.BytesIO(jpeg)).convert("RGB")
        return img.size, img.getpixel((img.width // 2, img.height // 2))

    base = dict(_cfg=lambda k: conf.get(k), _dxgi_usable=lambda: True, _big_mss=fake_mss)
    with patch.multiple(FS, **base), patch.object(FS, "grab_dxgi_full", lambda rect: red), \
            patch("tools.video._mask_own_windows", lambda img, mon: None):
        size, px = colour(FS._real_big_grab((0, 0, 1920, 1080), 1024))
    check(size == (1024, 576) and px[0] > 180 and px[1] < 60 and mss_calls == [],
          f"DXGI picture of his game, scaled to the long edge, no mss: {size} {px} {mss_calls}")
    for name, fake in (("black", lambda rect: np.zeros((1080, 1920, 3), dtype=np.uint8)),
                       ("no new frame", lambda rect: None)):
        mss_calls.clear()
        with patch.multiple(FS, **base), patch.object(FS, "grab_dxgi_full", fake), \
                patch("tools.video._mask_own_windows", lambda img, mon: None):
            _size, px = colour(FS._real_big_grab((0, 0, 1920, 1080), 1024))
        check(px[1] > 150 and len(mss_calls) == 1, f"{name} DXGI picture: mss takes the look ({px})")
    strikes = FS._DXGI["strikes"]
    mss_calls.clear()

    def boom(rect):
        raise RuntimeError("DXGI_ERROR_ACCESS_LOST")

    with patch.multiple(FS, **base), patch.object(FS, "grab_dxgi_full", boom), \
            patch("tools.video._mask_own_windows", lambda img, mon: None):
        _size, px = colour(FS._real_big_grab((0, 0, 1920, 1080), 1024))
    check(px[1] > 150 and FS._DXGI["strikes"] == strikes and FS._DXGI["retry_at"] <= time.monotonic(),
          "a DXGI error in the look: mss takes it and the sampler's DXGI is not shelved")
    mss_calls.clear()
    with patch.multiple(FS, **dict(base, _cfg=lambda k: {"seyirci.grab_method": "gdi"}.get(k))), \
            patch.object(FS, "grab_dxgi_full", lambda rect: red), patch("tools.video._mask_own_windows", lambda img, mon: None):
        FS._real_big_grab((0, 0, 1920, 1080), 1024)
    check(len(mss_calls) == 1, "sampler not on dxgi: the look uses mss as before")


def her_facts():
    from core.mind import initiative, self_loop as SL, urges
    from core.understanding import overheard

    def an(etk="oyun"):
        return SL.An(id="a", t=time.time(), olaylar=("seyir_ani",), durtuler=frozenset({"yorum"}), ayrinti=(),
                     varlik="present", uzaktan=False, eray_etkinlik=etk, eray_tonu="", since_chat=4000.0, sikilma=0.1,
                     enerji=0.7, ani=(("ani_id", "x"), ("tur", "ekran")))

    ctx = initiative.Context(activity="oyun", title="VALORANT  ", idle_sec=0, audio=0.1, fullscreen=True, since_chat=1e9)
    with patch("perception.anticheat.protected_game", lambda fresh=False: VALORANT), \
            patch.object(initiative, "last_context", lambda: ctx):
        line = SL._oyun_satiri(an())
    for want in ("Eray şu an kendi oyununu oynuyor: VALORANT", "Oyun onun", "izliyorsun", "evet dedi"):
        check(want in line, f"game fact has {want!r}: {line!r}")
    check("gönderilmez" not in line and "hile" not in line, f"no hard limit on her input is told: {line!r}")
    with patch("perception.anticheat.protected_game", lambda fresh=False: VALORANT), \
            patch.object(initiative, "last_context", lambda: initiative.Context("oyun", "", 0, 0, True, 1e9)):
        check("oynuyor: VALORANT." in SL._oyun_satiri(an()), "no game title: the guarded exe names it")
    with patch("perception.anticheat.protected_game", lambda fresh=False: ""), \
            patch.object(initiative, "last_context", lambda: initiative.Context("oyun", "Hollow Knight", 0, 0, True, 1e9)):
        own = SL._oyun_satiri(an())
        check("Hollow Knight" in own and "hile" not in own, f"an unguarded game: named, no input-limit line: {own!r}")
    with patch("perception.anticheat.protected_game", lambda fresh=False: ""):
        check(SL._oyun_satiri(an("izliyor")) == "", "not playing: no game line")

    overheard.reset_for_tests()
    urges.floor_set("bos")
    check(SL._ses_satiri() == "", "no voice: no line")
    overheard.note("B'ye dönün", SimpleNamespace(kime="baska", guven=0.9), spoken=True, now=time.time() - 6.0)
    v = SL._ses_satiri()
    check("Eray'ın son sözü 6 sn önceydi" in v and "başkasına söylenmiş" in v and "B'ye" not in v,
          f"his last words: when, whom; nothing quoted: {v!r}")
    urges.floor_set("eray")
    check(SL._ses_satiri().startswith("Eray şu an konuşuyor."), "he is speaking now (the floor is his)")
    urges.floor_set("bos")
    overheard.note("Lucy gördün mü", SimpleNamespace(kime="lucy", guven=0.9), spoken=True, now=time.time() - 3.0)
    check("sana söylenmiş" in SL._ses_satiri(), "words to her read as to her")
    overheard.note("hmm", SimpleNamespace(kime="belirsiz", guven=0.9), spoken=True, now=time.time() - 2.0)
    check("emin değildi" in SL._ses_satiri(), "unclear addressee is said as unclear")
    overheard.note("x", SimpleNamespace(kime="baska", guven=0.9), spoken=True, now=time.time() - 500.0)
    check(SL._ses_satiri() == "", "old words: no line")
    overheard.reset_for_tests()

    src = Path(SL.__file__).read_text(encoding="utf-8")
    for fn in ("_oyun_satiri", "_ses_satiri"):
        body = src.split(f"def {fn}", 1)[1].split("\ndef ", 1)[0].split('"""', 2)[2]
        check(not any(w in body.casefold() for w in ("lütfen", "yapmalı", "sus ", "konuşma", "sessiz kal")),
              f"{fn}: facts only, no order")


def main():
    for fn in (watching_allowed_input_not_refused, game_rate, moments_in_game_are_facts, big_frame_from_dxgi, her_facts):
        fn()
    print(f"SPECTATOR HIS GAME TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
