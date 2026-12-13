"""Sense of space (§8C.7): where she places herself because of what Eray does.

- `body/destinations.resolve` for `kenara_cekil` / `ortaya_gel` / `yaklas` / `imlece_git` on synthetic geometries
  (single monitor; two monitors with a portrait one at negative x/y; his window at an edge; the cursor in a corner):
  the body box never leaves a monitor's work area, never covers his active window when any spot avoids it, withdraw
  goes farther from his window than approach, the middle is nearer the middle than withdraw, fullscreen has no spot.
- Her words: the spot she ended up at ("sağ monitörün sağ alt köşesine"), where she stands now, where his window and
  cursor are, the chase state and why it ended.
- Her mind offers the verbs (GIT_YERLERI / the stable prompt), the life loop's `git` reaches `body_fiils.uzay_yap`
  once, the verbs run through the single walking authority (`initiative.walk_to`: the shell's reported outcome is the
  evidence), `[yuru: kenara_cekil]` binds, Eray's direct-request schema is untouched.
- The chase is a game with no timer: it follows the cursor leg by leg and ends by evidence (the cursor holds still,
  Eray is focused / in a call / away / talking to her, fatigue, a refused or replaced leg) — never by a duration.
No Qt, no real cursor, no network: fake shell, fake cursor.

Run: python tests/space_sense_test.py
"""
from __future__ import annotations

import os
import random
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

TMP = Path(tempfile.mkdtemp(prefix="space_sense_"))
for _k, _n in (("JARVIS_LOG_DIR", "logs"), ("JARVIS_LIFE_FILE", "life.json"), ("JARVIS_WILL_FILE", "will.json"),
               ("JARVIS_RAPPORT_FILE", "rapport.json"), ("JARVIS_COMMITMENTS_FILE", "commitments.json"),
               ("JARVIS_ABSENCE_FILE", "absence.json"), ("JARVIS_ACTIVITY_FILE", "activity.json"),
               ("JARVIS_LUCY_STATE_FILE", "lucy_state.json")):
    os.environ[_k] = str(TMP / _n)

from body import destinations as D  # noqa: E402
from core import posture, state_manager  # noqa: E402
from core.mind import body_fiils as B, initiative as I, motion, self_act, self_loop as SL  # noqa: E402

PASS = 0
PW, PH = 300, 450
HALF = PW // 2


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# ---------------------------------------------------------------- geometries (Qt logical px)
MAIN = {"ad": "ana monitör", "geom": (0, 0, 1920, 1040), "bos": False}                    # floor y = 1040
PORTRAIT = {"ad": "monitör 2", "geom": (-1080, -700, 1080, 1860), "bos": False}           # negative x/y, floor y = 1160
ONE = [MAIN]
TWO = [PORTRAIT, MAIN]


def win(l, t, r, b, active=True):
    return {"left": l, "top": t, "right": r, "bottom": b, "active": active}


def pet(x=900):
    return {"x": x, "w": PW, "h": PH}


def spot(niyet, monitors, windows, cursor=None, x=900, seed=1):
    return D.resolve(niyet, pet(x), monitors, windows, random.Random(seed), imlec=cursor)


def inside(s, monitors) -> bool:
    m = next(k for k in monitors if k["ad"] == s["monitor"])
    mx, _my, mw, _mh = m["geom"]
    return s["x"] - HALF >= mx and s["x"] + HALF <= mx + mw


def clear_of(s, w, monitors) -> bool:
    """Her body box (floor of her monitor, her height) does not overlap the window box."""
    m = next(k for k in monitors if k["ad"] == s["monitor"])
    floor = m["geom"][1] + m["geom"][3]
    b = (s["x"] - HALF, floor - PH, s["x"] + HALF, floor)
    return D._inter(b, (w["left"], w["top"], w["right"], w["bottom"])) <= 0.0


def draws(niyet, monitors, windows, cursor=None, x=900, n=60):
    return [s for s in (spot(niyet, monitors, windows, cursor, x, seed=i) for i in range(n)) if s]


# ---------------------------------------------------------------- resolvers
def resolvers_single_monitor():
    left = win(100, 100, 900, 1040)      # he works in the left part, down to the work-area floor
    cur = (500, 500)
    out = draws("kenara_cekil", ONE, [left], cur)
    check(len(out) == 60 and all(inside(s, ONE) for s in out), "withdraw: every spot inside the work area")
    check(all(clear_of(s, left, ONE) for s in out), "withdraw: never covers his active window when a spot avoids it")
    right_half = sum(1 for s in out if s["x"] > 960)
    check(right_half >= 45, f"withdraw goes to the far side from his window: {right_half}/60")
    check(sum(1 for s in out if "sağ alt köşesi" in s["yer"]) >= 30, "most withdrawals end in the far corner")

    # the cursor in the right corner pushes the corner choice to the left end (no window)
    out = draws("kenara_cekil", ONE, [], (1900, 1000), x=900)
    check(all(inside(s, ONE) for s in out) and sum(1 for s in out if s["x"] < 960) >= 48,
          "the cursor in a corner: she withdraws to the other end")
    # nothing to avoid: she tucks into the nearest end (travel effort), never a random far one
    out = draws("kenara_cekil", ONE, [], None, x=1500)
    check(sum(1 for s in out if s["x"] > 960) >= 40, "no window, no cursor: the nearest corner")

    # his window flush to the right edge: the far side is the left end
    edge = win(1500, 50, 1920, 1040)
    out = draws("kenara_cekil", ONE, [edge], (1700, 300))
    check(all(inside(s, ONE) and clear_of(s, edge, ONE) for s in out) and sum(1 for s in out if s["x"] < 960) >= 48,
          "his window at the right edge: she goes left, clear of it")

    # a maximized window leaves no free floor: she still withdraws (the corner), never outside the monitor
    maxi = win(0, 0, 1920, 1040)
    out = draws("kenara_cekil", ONE, [maxi], (900, 500), n=20)
    check(len(out) == 20 and all(inside(s, ONE) for s in out), "a window covering the whole floor: still a valid corner")

    # approach: beside the window, never on it; nearer to it than the withdrawal
    win2 = win(800, 200, 1400, 1040)
    near = draws("yaklas", ONE, [win2])
    check(len(near) == 60 and all(inside(s, ONE) and clear_of(s, win2, ONE) for s in near),
          "approach: beside his window, clear of its content")
    far = draws("kenara_cekil", ONE, [win2], (1100, 600))
    wc = 1100
    check(sum(abs(s["x"] - wc) for s in near) / 60 < sum(abs(s["x"] - wc) for s in far) / len(far) - 200,
          "approach ends nearer his window than withdrawal does (the direction of each verb)")
    check(spot("yaklas", ONE, []) is None, "approach with no window he looks at: no place")
    check(spot("yaklas", ONE, [win(0, 0, 1920, 1040)]) is None, "approach beside a fullscreen window: no place")
    check(spot("yaklas", ONE, [win(200, 200, 1720, 1040)]) is None or
          all(clear_of(s, win(200, 200, 1720, 1040), ONE) for s in draws("yaklas", ONE, [win(200, 200, 1720, 1040)])),
          "approach never lands on a window that nearly fills the screen")

    # the middle
    left_win = win(100, 100, 700, 1040)
    mid = draws("ortaya_gel", ONE, [left_win])
    check(all(inside(s, ONE) and clear_of(s, left_win, ONE) for s in mid), "middle: clear of his window, inside")
    check(sum(abs(s["x"] - 960) for s in mid) / 60 < 160, "middle: near the centre of the monitor")
    check(sum(abs(s["x"] - 960) for s in mid) / 60 < sum(abs(s["x"] - 960) for s in out) / len(out),
          "the middle is nearer the centre than a withdrawal")
    covering = win(400, 100, 1700, 1040)       # covers the centre: she takes the free end instead
    m2 = draws("ortaya_gel", ONE, [covering])
    check(m2 and all(clear_of(s, covering, ONE) for s in m2), "middle: his window over the centre -> a free spot, not on it")
    check(spot("ortaya_gel", ONE, [win(0, 0, 1920, 1040)]) is None, "middle in front of a fullscreen window: no place")
    check(len(draws("ortaya_gel", ONE, [], None)) == 60, "middle with nothing to avoid: fine")

    # the cursor
    c = spot("imlece_git", ONE, [], (1500, 600))
    check(c is not None and c["x"] == 1500 and inside(c, ONE), f"cursor leg: her centre under the cursor: {c}")
    cover_win = win(1000, 100, 1700, 1040)
    c = spot("imlece_git", ONE, [cover_win], (1500, 600))
    check(c is not None and clear_of(c, cover_win, ONE) and c["x"] <= 1000 - HALF,
          f"cursor over his window: she stops beside it, never over it: {c}")
    c = spot("imlece_git", ONE, [], (1915, 600))
    check(c["x"] == 1920 - HALF, "cursor at the very edge: her centre stays inside the work area")
    check(spot("imlece_git", ONE, [], None) is None, "no cursor reading: no place")
    check(spot("imlece_git", ONE, [], (5000, 600)) is None, "cursor outside every monitor: no place")
    check(spot("imlece_git", ONE, [win(0, 0, 1920, 1040)], (900, 500)) is None, "chase in front of a fullscreen window: none")
    check(spot("imlece_git", ONE, [win(0, 0, 1900, 1040)], (900, 500)) is None, "no free floor beside his window: none")


def resolvers_two_monitors():
    # the owner's layout: a portrait monitor at negative x / y on the left, the main one on the right
    he = win(100, 100, 1100, 1040)                 # on the main monitor
    cur = (400, 300)
    for niyet in ("kenara_cekil", "ortaya_gel", "yaklas"):
        out = draws(niyet, TWO, [he], cur, x=-500)
        check(len(out) == 60 and all(inside(s, TWO) for s in out), f"{niyet}: inside a work area on the 2-monitor layout")
        check(all(s["monitor"] in ("ana monitör", "monitör 2") for s in out), f"{niyet}: names a real monitor")
        xs = [s for s in out if s["monitor"] == "ana monitör"]
        check(all(clear_of(s, he, TWO) for s in xs), f"{niyet}: clear of his window on its monitor")
    c = spot("imlece_git", TWO, [he], (-500, 400), x=900)
    check(c is not None and c["monitor"] == "monitör 2" and -1080 + HALF <= c["x"] <= -HALF and c["x"] == -500,
          f"cursor on the portrait monitor (negative coordinates): she goes there: {c}")
    c = spot("imlece_git", TWO, [he], (-1075, 0), x=900)
    check(c["x"] == -1080 + HALF and inside(c, TWO), "cursor at the portrait monitor's left edge: clamped inside")
    # withdraw with everything on the main monitor: the other monitor's far end is a legal, quiet place too
    out = draws("kenara_cekil", TWO, [he], cur, x=900)
    check({s["monitor"] for s in out} <= {"ana monitör", "monitör 2"}, "withdraw: only real places")
    # a monitor narrower than her offers nothing
    thin = {"ad": "dar", "geom": (2000, 0, 200, 800), "bos": False}
    check(all(s["monitor"] != "dar" for s in draws("kenara_cekil", ONE + [thin], [], None)), "a too-narrow monitor is skipped")
    # the corner words
    r = D.konum_tarifi(1920 - HALF, MAIN, TWO, PW)
    check(r == {"yer": "sağ monitörün sağ alt köşesi", "yone": "sağ monitörün sağ alt köşesine",
                "konum": "sağ monitörün sağ alt köşesinde"}, f"right corner words: {r}")
    p = D.konum_tarifi(-1080 + HALF, PORTRAIT, TWO, PW)
    check(p["yer"] == "sol monitörün sol alt köşesi", f"portrait monitor is the left one: {p}")
    m = D.konum_tarifi(960, MAIN, TWO, PW)
    check(m["yone"] == "sağ monitörün alt kenarının ortasına" and m["konum"].endswith("ortasında"), f"middle words: {m}")
    one = D.konum_tarifi(HALF, MAIN, ONE, PW)
    check(one["yone"] == "ekranın sol alt köşesine", f"single monitor words: {one}")


def record_and_old_intent():
    D.reset_for_tests()
    w = win(100, 100, 900, 1040)
    s = spot("kenara_cekil", ONE, [w], (500, 500))
    rec = D.yerlesim()
    check(rec["imlec"] == (500, 500) and rec["aktif"] == (100.0, 100.0, 900.0, 1040.0) and len(rec["monitors"]) == 1,
          f"the shell's layout is recorded: {rec}")
    got = D.son_yer("kenara_cekil", since=0.0)
    check(got is not None and got["x"] == s["x"] and D.son_yer("yaklas") is None, "the chosen spot is recorded by intent")
    check(D.son_yer("kenara_cekil", since=time.time() + 5) is None, "an older choice is not the new request's")
    k = D.resolve("kesif", pet(), ONE, [w], random.Random(3))
    check(k is not None and "yer" not in k and clear_of(dict(k, monitor="ana monitör"), w, ONE),
          "kesif is unchanged (no spot words, still avoids the active window)")
    check(D.resolve("bilinmeyen", pet(), ONE, [], random.Random(1)) is None, "an unknown intent has no place")


# ---------------------------------------------------------------- fake shell on the walking authority
class Shell:
    """Registered as the `roam` performer: records the intent, resolves the spot like the shell would (recording the
    layout) and answers synchronously with its outcome (`yola_cikti` / `vardi` / `yer_yok` ...)."""

    def __init__(self, monitors=ONE, windows=None, cursor=(1500, 600), outcome="vardi", neden=""):
        self.monitors, self.windows, self.cursor = monitors, windows or [], cursor
        self.outcome, self.neden = outcome, neden
        self.calls: list[dict] = []

    def __call__(self, yer):
        self.calls.append(dict(yer))
        s = D.resolve(yer["niyet"], pet(900), self.monitors, self.windows, random.Random(7), imlec=self.cursor)
        if s is None and yer["niyet"] != "kesif":
            return {"durum": "yer_yok", "neden": "gidecek boş bir yer yoktu"}
        return {"durum": self.outcome, "neden": self.neden}


def fresh(shell=None):
    I.reset_for_tests()
    B.reset_for_tests()
    D.reset_for_tests()
    posture.reset_machine()
    motion.reset()
    shell = shell or Shell()
    I.register(roam=shell)
    return shell


class World:
    """Eray here, his world calm; the 'stay put' rule off; the real cursor replaced by a script."""

    def __init__(self, activity="diğer", cursor=None):
        self.ctx = I.Context(activity=activity, title="x", idle_sec=0.0, since_chat=1e9)
        self.cur = list(cursor or [(100.0, 100.0)])
        self._p = [patch.object(state_manager, "can", lambda action, now=None: True),
                   patch("core.presence.state", return_value="present"),
                   patch.object(I, "last_context", lambda: self.ctx),
                   patch.object(B, "_imlec_fiziksel", self._read),
                   # the chase's loop thread is driven by hand here
                   patch.object(B.threading, "Thread", lambda *a, **k: SimpleNamespace(start=lambda: None))]

    def _read(self):
        return self.cur[0] if len(self.cur) == 1 else self.cur.pop(0)

    def __enter__(self):
        for p in self._p:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._p):
            p.stop()


# ---------------------------------------------------------------- the verbs through the walking authority
def verbs_use_the_walking_authority():
    for niyet in D.UZAY_NIYETLERI:
        sh = fresh(Shell(windows=[win(800, 200, 1400, 1040)], cursor=(300, 500)))
        with World():
            ok, neden = I.walk_to(niyet, "kendi_karari")
        check(ok and len(sh.calls) == 1 and sh.calls[0]["niyet"] == niyet and "ekran" not in sh.calls[0],
              f"{niyet}: one roam command with its own intent: {sh.calls} {neden}")
    sh = fresh()
    with World():
        ok, _n = I.walk_to("bos_yer", "kendi_karari")
        ok2, _n2 = I.walk_to("sol_ekran", "kendi_karari")
    check(ok and ok2 and [c["niyet"] for c in sh.calls] == ["kesif", "kesif"] and sh.calls[1]["ekran"] == "sol",
          "the old places keep the old intent and screen direction")
    with World():
        check(I.walk_to("uzay_gemisi")[0] is False, "an unknown place is refused")
        check(I.move_on_request("uzay_gemisi")[0] is False and I.move_on_request("imlece_git")[0] is False,
              "Eray's direct request refuses an unknown place and the chase (hers)")
    # 2026-12-12: his spoken "biraz kenara çekil" (understanding `hizli_eylem git`, schema.GIT_HEDEFLERI) walks the same path
    from core.understanding.schema import GIT_HEDEFLERI
    for niyet in ("kenara_cekil", "ortaya_gel", "yaklas"):
        sh = fresh(Shell(windows=[win(800, 200, 1400, 1040)], cursor=(300, 500)))
        with patch.object(I, "_ret_istegi", lambda: (0.0, "")), World():
            ok, neden = I.move_on_request(niyet)
        check(niyet in GIT_HEDEFLERI and ok and len(sh.calls) == 1 and sh.calls[0]["niyet"] == niyet,
              f"his request for {niyet} is one roam command with its own intent: {sh.calls} {neden}")
    check(I.walk_tag("Tamam, çekiliyorum. [yuru: kenara_cekil]") == "kenara_cekil", "her own `[yuru:]` word binds a space place")
    check(I.walk_tag("[yuru: bos_yer]") == "bos_yer" and I.walk_tag("[yuru: uzay_gemisi]") == "", "tag: old ok, unknown ignored")

    # the shell's honest 'no place' / refusal comes back as the verb's result
    sh = fresh(Shell(windows=[win(0, 0, 1920, 1040)]))
    with World():
        ok, neden = B.uzay_yap("yaklas")
    check(ok is False and "gidemedin" in neden, f"no place beside a fullscreen window: honest failure: {neden}")
    sh = fresh()
    with World():
        with patch.object(I, "can_walk", lambda: (False, "Eray yerinde durmanı istedi")):
            ok, neden = B.uzay_yap("ortaya_gel")
    check(ok is False and "yerinde" in neden and not sh.calls, "the stay-put rule closes every space verb")
    try:
        B.uzay_yap("dans")
        check(False, "unknown verb must raise")
    except ValueError:
        check(True, "unknown verb raises")


def arrival_words():
    fresh(Shell(windows=[win(100, 100, 900, 1040)], cursor=(500, 500)))
    with World():
        ok, neden = B.uzay_yap("kenara_cekil")
    line = I.yuruyus_satiri()
    check(ok and "vardın" in neden, f"the verb result says she arrived (the shell's evidence): {neden}")
    check("köşesine" in line and "vardın" in line and "kendi isteğinle" in line, f"her body record says where: {line}")
    fresh(Shell(outcome="yola_cikti"))
    with World():
        B.uzay_yap("ortaya_gel")
    line = I.yuruyus_satiri()
    check("henüz varmadın" in line and "alt kenarının" in line, f"under way is not arrived: {line}")


# ---------------------------------------------------------------- her mind and the snapshot
def mind_offers_and_executes():
    for v in B.UZAY_FIILLERI:
        check(v in SL.GIT_YERLERI and len(SL.GIT_YERLERI[v]) > 40, f"{v}: offered to her with a meaning")
    prompt = SL.sabit_istem()
    check(all(f"- {v}:" in prompt for v in B.UZAY_FIILLERI), "the stable prompt lists the space places")
    k = SL.coz('{"karar":"git","nereye":"kenara_cekil","neden":"Eray dalmış, yolunda olmayayım"}')
    check(k is not None and k.nereye == "kenara_cekil" and "dalmış" in k.neden, "her decision parses with her own reason")
    check(SL.coz('{"karar":"git","nereye":"koseye"}') is None, "an unknown place id is not an action")
    an = SL.An(id="m1", t=time.time(), olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present", uzaktan=False,
               eray_etkinlik="odaklı_iş", eray_tonu="", since_chat=1e9, sikilma=0.2, enerji=0.7)
    for v in B.UZAY_FIILLERI:
        calls: list = []
        with patch("core.mind.body_fiils.uzay_yap", lambda f, calls=calls: calls.append(f) or (True, "yürüyorsun")), \
                patch.object(I, "walk_to", lambda *a, **kw: calls.append("walk_to") or (True, "x")), \
                patch.object(SL, "sayfada", lambda: ""):
            out = self_act.yurut(SL.Karar("git", nereye=v), an)
        check(calls == [v] and out["durum"] == "basladi", f"git/{v}: exactly one call to body_fiils.uzay_yap: {calls} {out}")
    # the real chain: git -> uzay_yap -> walk_to -> the shell, once
    sh = fresh()
    with World(), patch.object(SL, "sayfada", lambda: ""):
        out = self_act.yurut(SL.Karar("git", nereye="ortaya_gel"), an)
    check(out["durum"] == "basladi" and [c["niyet"] for c in sh.calls] == ["ortaya_gel"], f"one command to the shell: {out}")


def awareness_lines():
    fresh()
    D.reset_for_tests()
    spot("kenara_cekil", TWO, [win(100, 100, 1100, 1040)], (400, 300))   # the shell records the layout
    fake_state = {"window": {"w": PW}, "screen": {"x": 1920 - PW}}
    gorunum = {"monitors": [(-1080, -700, 0, 1160), (0, 0, 1920, 1040)], "pencere": (100, 100, 900, 1000),
               "imlec": (-500.0, 300.0)}
    with patch("core.self_state.get", lambda: fake_state), patch.object(B, "_fiziksel_gorunum", lambda: gorunum):
        line = B.uzay_satiri()
    check("Ekranda sağ monitörün sağ alt köşesindesin." in line, f"she knows where she stands: {line}")
    check("Eray'ın çalıştığı pencere sağ monitörde, monitörün sol yarısında." in line, f"and where his window is: {line}")
    check("İmleci sol monitörde." in line, f"and his cursor: {line}")
    fake_state = {"window": {"w": PW}, "screen": {"x": 800}}
    with patch("core.self_state.get", lambda: fake_state), patch.object(B, "_fiziksel_gorunum", lambda: None):
        line = B.uzay_satiri()
    check(line == "Ekranda sağ monitörün alt kenarının ortasındasın.", f"a mid-floor spot is told with the right suffix: {line!r}")
    with patch("core.self_state.get", lambda: fake_state), patch.object(B, "_fiziksel_gorunum", lambda: None), \
            patch("core.posture.current", lambda: "ledge_sitting"):
        check(B.uzay_satiri() == "", "seated on a window edge: no floor place is claimed")
    D.reset_for_tests()
    with patch("core.self_state.get", lambda: fake_state), patch.object(B, "_fiziksel_gorunum", lambda: None):
        check(B.uzay_satiri() == "", "no layout seen yet: nothing is guessed")
    # the 'Bedenin' section carries the line
    an = SL.An(id="m2", t=time.time(), olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present", uzaktan=False,
               eray_etkinlik="diğer", eray_tonu="", since_chat=1e9, sikilma=0.2, enerji=0.7)
    with patch.object(B, "uzay_satiri", lambda now=None: "Ekranda deneme konumundasın."):
        check("Ekranda deneme konumundasın." in SL._b_beden(an), "her Bedenin section carries the space line")


# ---------------------------------------------------------------- the chase
def chase_follows_and_ends_by_evidence():
    sh = fresh(Shell(cursor=(500, 500)))
    with World(cursor=[(100.0, 100.0), (400.0, 300.0), (800.0, 300.0), (805.0, 302.0)]):
        ok, neden = B.imleci_basla()
        check(ok and B.takip_aktif() and len(sh.calls) == 1 and sh.calls[0]["niyet"] == "imlece_git",
              f"the chase starts with one leg toward the cursor: {neden} {sh.calls}")
        with patch.object(B, "_fiziksel_gorunum", lambda: None):
            check("peşindesin" in B.uzay_satiri(), "she knows she is chasing")
        go = [B.takip_adimi() for _ in range(2)]
        check(go == [True, True] and len(sh.calls) == 3, f"the cursor moved on after each arrival: a new leg each time {go}")
        go = B.takip_adimi()           # cursor 800 -> 805 (jitter): she caught it
        check(go is False and not B.takip_aktif() and len(sh.calls) == 3, "the cursor holds still: caught, no new leg")
        with patch.object(B, "_fiziksel_gorunum", lambda: None):
            line = B.uzay_satiri()
        check("yakaladın" in line and "peşinden koşmuştun" in line, f"she can say how it ended: {line}")
        check(B.takip_adimi() is False, "nothing to do once it is over")

    # no timer: hours later, a cursor that keeps moving keeps the game going (only her state ends it)
    sh = fresh(Shell(cursor=(500, 500)))
    path = [(100.0 + 90.0 * i, 200.0) for i in range(80)]
    with World(cursor=path):
        ok, _n = B.imleci_basla(now=1000.0)
        goes = [B.takip_adimi(now=1000.0 + 3600.0 * 5) for _ in range(30)]
        check(ok and all(goes) and B.takip_aktif() and len(sh.calls) == 31,
              "30 legs, hours later: the chase is not cut by a duration")
        B.takip_bitir("test")


def chase_ends_by_his_state_and_hers():
    cases = [("odaklı_iş", "Eray bir işe odaklandı"), ("görüşme", "Eray bir görüşmede"),
             ("lucy_ile", "Eray seninle konuşuyor"), ("oyun", "tam ekranda")]
    for act, why in cases:
        sh = fresh()
        with World(cursor=[(100.0, 100.0), (900.0, 400.0)]) as w:
            ok, _n = B.imleci_basla()
            check(ok, f"{act}: a calm start")
            w.ctx = I.Context(activity=act, title="x", idle_sec=0.0, since_chat=1e9)
            go = B.takip_adimi()
            check(go is False and not B.takip_aktif() and why in B.snapshot()["takip_son"]["neden"],
                  f"{act}: the chase ends because of his state: {B.snapshot()['takip_son']}")
        sh = fresh()
        with World(activity=act):
            ok, neden = B.imleci_basla()
        check(ok is False and why in neden and not sh.calls, f"{act}: she does not start while he is like that: {neden}")
    sh = fresh()
    with World(cursor=[(100.0, 100.0), (900.0, 400.0)]) as w:
        B.imleci_basla()
        w.ctx = I.Context(activity="diğer", title="x", idle_sec=0.0, fullscreen=True, since_chat=1e9)
        check(B.takip_adimi() is False and "tam ekranda" in B.snapshot()["takip_son"]["neden"], "fullscreen ends it")
    sh = fresh()
    with World(cursor=[(100.0, 100.0), (900.0, 400.0)]):
        B.imleci_basla()
        with patch("core.presence.state", return_value="away"):
            check(B.takip_adimi() is False and "başında değil" in B.snapshot()["takip_son"]["neden"], "his leaving ends it")
    sh = fresh()
    with World(cursor=[(100.0, 100.0), (900.0, 400.0)]):
        B.imleci_basla()
        motion.note_effort("walk", 100.0)       # a minute and a half of walking: her body is tired
        check(B.takip_adimi() is False and "yoruldun" in B.snapshot()["takip_son"]["neden"], "fatigue ends it")
        ok, neden = B.imleci_basla()
        check(ok is False and "yoruldun" in neden, "and a tired body does not start it")
    sh = fresh()
    with World(cursor=[(100.0, 100.0), (900.0, 400.0)]):
        B.imleci_basla()
        I.walk_to("bos_yer", "istek")           # Eray asked her somewhere else: the new walk replaced the leg
        check(B.takip_adimi() is False and "başka bir yere" in B.snapshot()["takip_son"]["neden"], "another walk ends it")
    sh = fresh()
    with World(cursor=[(100.0, 100.0), (900.0, 400.0)]):
        B.imleci_basla()
        with patch.object(I, "can_walk", lambda: (False, "Eray yerinde durmanı istedi")):
            check(B.takip_adimi() is False and "yerinde" in B.snapshot()["takip_son"]["neden"], "stay put ends it")
    # the shell refuses the first leg: no chase at all, honest reason
    sh = fresh(Shell(windows=[win(0, 0, 1900, 1040)], cursor=(500, 500)))
    with World(cursor=[(100.0, 100.0)]):
        ok, neden = B.imleci_basla()
    check(ok is False and not B.takip_aktif() and "gidemedin" in neden, f"no place for the first leg: {neden}")
    # the shell's later answer 'stopped on the way' ends it with that reason
    sh = fresh(Shell(outcome="yola_cikti"))
    with World(cursor=[(100.0, 100.0), (900.0, 400.0)]):
        ok, _n = B.imleci_basla()
        check(ok and B.takip_adimi() is True, "a leg still on its way: she waits, no second command")
        I.note_walk(I.son_yuruyus()["id"], "yarida", "yolda durdun, hedefe varmadın")
        check(B.takip_adimi() is False and "yolda durdun" in B.snapshot()["takip_son"]["neden"], "a leg that stopped short ends it")
        check(len(sh.calls) == 1, "and no second command was sent")
    # the cursor cannot be read (not Windows): honest refusal
    sh = fresh()
    with World(), patch.object(B, "_imlec_fiziksel", lambda: None):
        ok, neden = B.imleci_basla()
    check(ok is False and "okuyamadın" in neden and not sh.calls, "no cursor reading: she does not pretend to chase")
    # a start while chasing is not a second chase
    sh = fresh()
    with World(cursor=[(100.0, 100.0)]):
        B.imleci_basla()
        again = B.imleci_basla()
        check(again[0] is True and len(sh.calls) == 1, "starting again does not send a second leg")
        B.takip_bitir("test")


def no_clock_numbers_in_the_verbs():
    src = (ROOT / "core" / "mind" / "body_fiils.py").read_text(encoding="utf-8")
    seg = src[src.index("# ---------------------------------------------------------------- sense of space"):]
    seg = seg[:seg.index("def _bind()")]
    check("time.sleep" not in seg and "Timer" not in seg and "per_hour" not in seg and "max_per" not in seg,
          "no sleeps, timers or per-hour caps in the space verbs")
    check(seg.count("stop.wait(") == 1, "the only wait is the loop's poll granularity")


def main():
    for fn in (resolvers_single_monitor, resolvers_two_monitors, record_and_old_intent, verbs_use_the_walking_authority,
               arrival_words, mind_offers_and_executes, awareness_lines, chase_follows_and_ends_by_evidence,
               chase_ends_by_his_state_and_hers, no_clock_numbers_in_the_verbs):
        fn()
    print(f"space_sense_test: {PASS} checks passed")


if __name__ == "__main__":
    main()
