"""core/play session (PLAY_LOOP_DESIGN steps 5 + 6): one pass = one decide call = one hand; coordinates are converted before the
gate sees them; her intent rides as `_gerekce`; the history trims to its budget; the prompt keeps its cache-block layout; the
cost fuse and the loop fuse end the session (and she gets a closing call); his deliberate input means nothing is sent until his
hands are quiet, wobble does not; `birak` / stop release held keys and drop HAND; a judge refusal comes back as a fact; the
anti-cheat start refusal and mid-session end; `bekle` wakes early on screen change; `bak` shows a crop; her notes hold only her
text; the log carries his hands as counts; the tool is hidden while `play.enabled` is off; the consciousness line.

Fakes only: fake gateway (scripted tool calls), fake brain executor, fake clock, real HandSense on a fake clock, fake frame
capture. No real input, no real model call, no real screen. Her notes go to a temp folder.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time
import traceback
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP = tempfile.mkdtemp(prefix="play_session_test_")
os.environ["JARVIS_DB_PATH"] = str(Path(_TMP) / "t.db")

from core import config, play  # noqa: E402
from core.play import frame as fr  # noqa: E402
from core.play import notes  # noqa: E402
from core.play import session as ps  # noqa: E402
from perception import hand_sense  # noqa: E402

FRAME = fr.Frame(jpeg=b"\xff\xd8x\xff\xd9", width=1024, height=576, left=100, top=50, crop_w=1600, crop_h=900, monitor=1)
CROP = fr.Frame(jpeg=b"\xff\xd8c\xff\xd9", width=400, height=300, left=300, top=200, crop_w=400, crop_h=300, monitor=1)
USAGE = {"prompt_tokens": 6000, "completion_tokens": 400, "prompt_cache_hit_tokens": 4000,
         "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 0}
PRICE = (2.0, 10.0, 0.10)
CALL_USD = (2000 * 2.0 + 4000 * 0.10 + 400 * 10.0) / 1_000_000   # of USAGE at PRICE
HAND_OK = "GİRDİ GÖNDERİLDİ: d basıldı | girdi şu pencereye gitti: «Oyun» | Girdiden sonra ekranda değişen alan: %12."
GAME_KEY = notes.game_key("oyun.exe", "Lucy Oyun Deneme — Sıra")   # her page is the game's: exe + title stem


def resp(name, args=None, usage=None, content=""):
    calls = [SimpleNamespace(function=SimpleNamespace(name=name, arguments=json.dumps(args or {})))] if name else []
    msg = SimpleNamespace(content=content, tool_calls=calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=usage or dict(USAGE), model="claude-sonnet-5-5")


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


class Rig:
    """A session over fakes. `script`: scripted responses (or callables(kw) -> response); `execute`: name,args -> result."""

    def __init__(self, script, execute=None, cfg=None, frame=FRAME, thumbs=None, snaps=None, words=None, game="", decide_sec=0.0, **over):
        self.clock = Clock()
        self.decide_sec = decide_sec
        self.script = list(script)
        self.calls: list[dict] = []
        self.exec_calls: list[tuple] = []
        self.holds: list[str] = []
        self.released = 0
        self.dropped: list[str] = []
        self.said: list[str] = []
        self.news: list[str] = []
        self.hold_ok = True
        self.game = game
        self.frame = frame
        self.alive = True
        self.judge = 0.0
        self.words = list(words or [])
        self.thumbs = thumbs
        self.snaps = list(snaps) if snaps is not None else []
        self.execute_fn = execute or (lambda name, args: HAND_OK)
        self.cfg_over = dict(cfg or {})
        self.sense = hand_sense.HandSense(clock=self.clock)
        self.sense._attach_for_tests()
        self.logdir = Path(tempfile.mkdtemp(prefix="log_", dir=_TMP))
        self.cancel = threading.Event()
        self.cap_calls = 0
        d = ps.Deps(
            clock=self.clock, wall=lambda: 1_700_000_000.0 + self.clock.t, sleep=self._sleep, capture=self._capture,
            crop=lambda f, b: CROP, thumb=self._thumb, snap=self._snap, create=self._create, execute=self._execute,
            hold=self._hold, drop_hand=self.dropped.append, release_all=self._release, sense=self.sense,
            protected=lambda fresh=True: self.game, killed=lambda: False, esc_pressed=lambda: False,
            window_alive=lambda h: self.alive, foreground=lambda: 4242, away=lambda: False, say=self._say,
            words_since=self._words, latest_id=lambda: 5, last_user_text=lambda: "sen oyna, ben geliyorum",
            identity=lambda: "Ben Lucy.", judge_usd=lambda: self.judge, price=lambda m: PRICE, news=self.news.append,
            scope=lambda: _null(), cfg=lambda k: self.cfg_over[k] if k in self.cfg_over else config.get(k),
            log_dir=self.logdir)
        for k, v in over.items():
            setattr(d, k, v)
        self.deps = d
        self.s = ps.PlaySession(sid="t1", hwnd=4242, title="Lucy Oyun Deneme — Sıra", exe="oyun.exe", monitor=1,
                                niyet="onun oyununu oynayacağım", deps=d, cancel=self.cancel)

    # ---- fakes
    def _sleep(self, s):
        self.clock.advance(s)
        return self.cancel.is_set()

    def _capture(self, hwnd):
        self.cap_calls += 1
        return self.frame

    def _thumb(self, frame):
        if self.thumbs is None:
            return bytes([100] * 64)
        return self.thumbs(self.cap_calls)

    def _snap(self, monitor):
        return self.snaps.pop(0) if self.snaps else bytes([100] * 64)

    def _create(self, **kw):
        self.calls.append(kw)
        self.clock.advance(self.decide_sec)
        item = self.script.pop(0)
        return item(kw) if callable(item) else item

    def _execute(self, name, args, question):
        self.exec_calls.append((name, dict(args), question))
        return self.execute_fn(name, args)

    @contextmanager
    def _hold(self, mid):
        self.holds.append(mid)
        yield SimpleNamespace(ok=self.hold_ok, note="" if self.hold_ok else "ekran ve klavye şu an başka bir işte")

    def _release(self):
        self.released += 1
        return []

    def _say(self, text):
        self.said.append(text)
        return True, ""

    def _words(self, last):
        out, self.words = self.words, []
        return out, last + len(out)

    # ---- helpers
    def user_text(self, i=-1) -> str:
        return "\n".join(p.get("text", "") for p in self.calls[i]["messages"][1]["content"] if p.get("type") == "text")

    def system_parts(self, i=-1) -> list:
        return self.calls[i]["messages"][0]["content"]

    def log_rows(self) -> list[dict]:
        f = self.logdir / "t1.jsonl"
        return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


@contextmanager
def _null():
    yield


class NotesSpace:
    """Point notes._base at a temp games folder."""

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(dir=_TMP)
        self.d = Path(self.tmp.name) / "Lucy Notları" / notes.FOLDER

        def base(create=False):
            if create:
                self.d.mkdir(parents=True, exist_ok=True)
            return self.d

        self.p = patch.object(notes, "_base", base)
        self.p.start()
        return self

    def __exit__(self, *a):
        self.p.stop()
        self.tmp.cleanup()


# =========================================================================================== tests
def test_one_pass_one_call_one_hand():
    with NotesSpace():
        rig = Rig([resp("press_keys", {"keys": "d", "_gerekce": "sağa gidiyorum"}),
                   resp("input_sequence", {"steps": [{"key": "space"}], "para_yuzeyi": False})])
        assert rig.s._pass() is None
        assert len(rig.calls) == 1 and len(rig.exec_calls) == 1 and rig.holds == ["oyun:t1"]
        name, args, question = rig.exec_calls[0]
        assert name == "press_keys" and args["keys"] == "d"
        assert args["window"] == "0x1092", args           # the session names the window; 4242 == 0x1092
        assert args["_gerekce"] == "sağa gidiyorum"       # her intent rides to the gate (judge reason, not authority)
        assert question == "onun oyununu oynayacağım"
        assert rig.s.history == [{"n": 1, "intent": "sağa gidiyorum", "hand": "press_keys", "args": {"keys": "d"},
                                  "result": HAND_OK}]
        assert "_gerekce" not in rig.s.history[0]["args"]
        assert rig.s._pass() is None and len(rig.calls) == 2 and len(rig.exec_calls) == 2


def test_extra_tool_calls_run_only_the_first():
    two = resp("press_keys", {"keys": "a"})
    two.choices[0].message.tool_calls.append(SimpleNamespace(function=SimpleNamespace(name="press_keys", arguments="{}")))
    rig = Rig([two])
    rig.s._pass()
    assert len(rig.exec_calls) == 1
    assert "yalnız ilki" in rig.s.history[0]["result"]


def test_no_hand_and_bad_calls_send_nothing():
    rig = Rig([resp("", content="hmm"), resp("uçur", {}), SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[SimpleNamespace(
            function=SimpleNamespace(name="press_keys", arguments="{bozuk"))]))], usage=dict(USAGE), model="m")])
    for _ in range(3):
        assert rig.s._pass() is None
    assert rig.exec_calls == []
    assert "yalnız metin" in rig.s.history[0]["result"] and "Bilinmeyen el" in rig.s.history[1]["result"]
    assert "okunamadı" in rig.s.history[2]["result"]


def test_coordinates_become_desktop_pixels_before_the_gate():
    rig = Rig([resp("mouse", {"action": "click", "x": 64, "y": 32, "para_yuzeyi": False}),
               resp("input_sequence", {"steps": [{"to": [128, 64]}, {"click": "left"}, {"key": "e"}], "para_yuzeyi": False})])
    rig.s._pass()
    rig.s._pass()
    _n, a, _q = rig.exec_calls[0]
    assert (a["x"], a["y"]) == (200, 100), a                  # 100 + 64 / 0.64, 50 + 32 / 0.64
    assert rig.exec_calls[1][1]["steps"][0]["to"] == [300, 150]
    assert rig.s.history[0]["args"]["x"] == 64               # the history keeps HER coordinates


def test_frame_coordinates_without_a_frame_are_not_sent():
    rig = Rig([resp("mouse", {"action": "click", "x": 10, "y": 10, "para_yuzeyi": False}), resp("press_keys", {"keys": "d"})],
              frame=fr.FACT_BLACK)
    rig.s._pass()
    rig.s._pass()
    assert [c[0] for c in rig.exec_calls] == ["press_keys"]
    assert "kare yok" in rig.s.history[0]["result"].lower()
    assert fr.FACT_BLACK in rig.user_text(0)                  # the black frame is a fact in the prompt, no picture
    assert not any(p.get("type") == "image_url" for p in rig.calls[0]["messages"][1]["content"])


def test_history_trims_to_its_budget():
    big = "x" * 400
    rig = Rig([resp("press_keys", {"keys": "d"}) for _ in range(30)], execute=lambda n, a: big, cfg={"play.history_tokens": 300})
    for _ in range(30):
        rig.s._pass()
    text = rig.user_text(-1)
    assert "Adım 29" in text and "Adım 1:" not in text and "geçmişten düştü" in text
    kept = [e for e in rig.s.history if f"Adım {e['n']}:" in text]
    assert kept and sum(ps.play_prompt.est_tokens(ps.play_prompt.history_line(e)) + 1 for e in kept) <= 300 + 80


def test_prompt_layout_cache_blocks_tools_and_effort():
    with NotesSpace():
        notes.write(GAME_KEY, "Sıra oyunu", "Esc menü açıyor.", "yaz")
        rig = Rig([resp("press_keys", {"keys": "d", "derinlik": "derin"}), resp("press_keys", {"keys": "d"}),
                   resp("press_keys", {"keys": "d", "derinlik": "az"}), resp("press_keys", {"keys": "d"})])
        rig.s._pass()
        kw = rig.calls[0]
        msgs = kw["messages"]
        assert msgs[0]["role"] == "system" and msgs[1]["role"] == "user"
        parts = rig.system_parts(0)
        assert [p.get("_lucy_cache") for p in parts] == ["1h", "5m"]
        assert parts[0]["text"].startswith("Ben Lucy.") and "Esc menü açıyor." in parts[1]["text"]
        assert msgs[1]["content"][-1]["type"] == "image_url"
        names = [t["function"]["name"] for t in kw["tools"]]
        assert names == list(ps.play_tools.NAMES)
        assert kw["tool_choice"] == "required" and kw["parallel_tool_calls"] is False
        assert msgs[-1].get("_lucy_effort") == "medium"            # play.effort default (quality first)
        assert msgs[1].get("_lucy_nocache") is True                # the fresh user message is never written to the cache
        rig.s._pass()                                              # her `derinlik: derin` of step 1 -> deeper from the next call
        assert rig.calls[1]["messages"][-1].get("_lucy_effort") == "high"
        rig.s._pass()                                              # she did not repeat it: it HOLDS (her lasting choice)
        assert rig.calls[2]["messages"][-1].get("_lucy_effort") == "high"
        rig.s._pass()                                              # she chose `az` on step 3: low from the next call
        assert rig.calls[3]["messages"][-1].get("_lucy_effort") == "low"


def test_cost_fuse_ends_the_session_and_she_gets_a_closing_call():
    with NotesSpace():
        rig = Rig([resp("press_keys", {"keys": "d"}),
                   resp("oyun_notu", {"eylem": "ekle", "metin": "bütçe doldu, 1 adım oynadım"})],
                  cfg={"play.session_usd_fuse": CALL_USD / 2})
        assert rig.s._pass() is None and abs(rig.s.cost - CALL_USD) < 1e-9
        why = rig.s._pass()
        assert why is not None and why.code == "cost"
        assert len(rig.calls) == 2                                  # step 1 + the closing call; no step-2 frame decision
        last = rig.calls[1]
        assert [t["function"]["name"] for t in last["tools"]] == list(ps.LAST_CALL_HANDS)
        assert "son çağrın" in rig.user_text(1)
        assert [c[0] for c in rig.exec_calls] == ["press_keys"]    # the closing call sent no input
        assert "bütçe doldu" in (notes.read_full(GAME_KEY) or "")


def test_closing_call_cannot_send_input():
    rig = Rig([resp("press_keys", {"keys": "d"}), resp("press_keys", {"keys": "q"})], game="")
    rig.s._pass()
    rig.game = "VALORANT"
    why = rig.s._pass()
    assert why is not None and why.code == "anticheat"
    assert [c[0] for c in rig.exec_calls] == ["press_keys"]
    assert "son çağrıydı" in rig.s.history[-1]["result"]


def test_loop_fuse_ends_a_static_repeat_but_not_a_moving_one():
    rig = Rig([resp("press_keys", {"keys": "d"}) for _ in range(6)] + [resp("birak", {"neden": "tamam"})])
    ends = [rig.s._pass() for _ in range(5)]
    assert any(e is not None and e.code in ("fuse", "birak") for e in ends)
    assert any(e is not None and e.code == "fuse" for e in ends), [e and e.code for e in ends]
    moving = Rig([resp("press_keys", {"keys": "d"}) for _ in range(8)], thumbs=lambda n: bytes([60 if n % 2 else 220] * 64))
    for _ in range(8):
        assert moving.s._pass() is None
    assert len(moving.exec_calls) == 8


def test_his_deliberate_input_blocks_until_quiet_and_is_told():
    rig = Rig([resp("press_keys", {"keys": "d"})])
    rig.sense._feed("key", t=rig.clock.t)
    rig.sense._feed("key", t=rig.clock.t)
    rig.sense._feed("button", t=rig.clock.t)
    t0 = rig.clock.t
    assert rig.s._pass() is None
    assert rig.clock.t - t0 >= 0.6 - 1e-9                          # waited out play.collision_quiet_sec
    assert rig.released >= 1 and rig.s.collisions == 1
    text = rig.user_text(0)
    assert "2 tuş" in text and "1 fare tuşu" in text and "bilinçli girdi" in text
    assert "d" not in [c for c in re.findall(r"tuş[^.]*", text) if len(c) == 1]
    assert len(rig.calls) == 1 and len(rig.exec_calls) == 1       # exactly one call, after the quiet


def test_nothing_is_sent_while_his_hands_are_busy():
    rig = Rig([resp("press_keys", {"keys": "d"})])
    seen = {"calls_during_wait": None}
    orig = rig._sleep

    def busy_sleep(s):
        if rig.clock.t < 1001.0:
            rig.sense._feed("key", t=rig.clock.t)
            seen["calls_during_wait"] = (len(rig.calls), len(rig.exec_calls))
        return orig(s)

    rig.deps.sleep = busy_sleep
    rig.sense._feed("key", t=rig.clock.t)
    rig.s._pass()
    assert seen["calls_during_wait"] == (0, 0)
    assert rig.clock.t >= 1001.0 + 0.6 - 0.2


def test_mouse_wobble_below_the_floor_does_not_block():
    rig = Rig([resp("press_keys", {"keys": "d"})])
    rig.sense._feed("move", travel=10, t=rig.clock.t)              # hands.drift_counts is 40
    t0 = rig.clock.t
    assert rig.s._pass() is None
    assert rig.clock.t == t0 and rig.released == 0 and rig.s.collisions == 0
    assert "dokunuş sayılmadı" in rig.user_text(0)                 # told as a fact, not as input


def test_birak_ends_and_releases_held_keys():
    rig = Rig([resp("press_keys", {"keys": "w", "action": "down"}), resp("birak", {"neden": "Eray geldi"})])
    rig.s._pass()
    why = rig.s._pass()
    assert why is not None and why.code == "birak" and "Eray geldi" in why.text
    rig.s._finish(why)
    assert rig.released >= 1 and rig.dropped == ["oyun:t1"] and rig.s.ended is why
    assert rig.news and "Oyun oturumu bitti" in rig.news[0]


def test_stop_request_ends_it_and_releases():
    rig = Rig([resp("press_keys", {"keys": "d"})])
    rig.s.request_stop("Eray geldi", "stop")
    assert rig.released == 1 and rig.cancel.is_set()
    why = rig.s._pass()
    assert why is not None and why.code == "stop" and why.text == "Eray geldi"
    assert rig.calls == [] and rig.exec_calls == []                # a stop she asked for gets no closing call
    rig.s._finish(why)
    assert rig.news == []                                          # her own stop is told in its own result


def test_run_thread_body_finishes_with_log_and_record():
    got = []
    rig = Rig([resp("press_keys", {"keys": "d"}), resp("birak", {"neden": "bitti"})])
    rig.s.on_end = got.append
    rig.s.run()
    assert got and got[0]["code"] == "birak" and got[0]["steps"] == 2
    kinds = [r["kind"] for r in rig.log_rows()]
    assert kinds == ["step", "step", "end"], kinds


def test_judge_refusal_comes_back_as_a_fact():
    refusal = "YAPILMADI — bu işlem bir satın alma yüzeyine basıyor; yargıç izin vermedi."
    rig = Rig([resp("mouse", {"action": "click", "x": 10, "y": 10, "para_yuzeyi": False}), resp("press_keys", {"keys": "d"})],
              execute=lambda n, a: refusal)
    rig.s._pass()
    assert rig.s.history[0]["result"].startswith("YAPILMADI")
    rig.s._pass()
    assert refusal in rig.user_text(1)                              # the next decide call sees it
    assert rig.s.ended is None                                      # a refusal is a fact, not an end


def test_hold_refused_is_a_fact_and_sends_nothing():
    rig = Rig([resp("press_keys", {"keys": "d"})])
    rig.hold_ok = False
    rig.s._pass()
    assert rig.exec_calls == [] and "YAPILMADI" in rig.s.history[0]["result"]


def test_anticheat_ends_a_running_session_and_sends_nothing():
    rig = Rig([resp("press_keys", {"keys": "d"}), resp("soyle", {"metin": "oyun kapanıyor"})], game="")
    rig.s._pass()
    rig.game = "VALORANT"
    why = rig.s._pass()
    assert why.code == "anticheat" and "VALORANT" in why.text
    assert [c[0] for c in rig.exec_calls] == ["press_keys"]


def test_window_gone_ends_the_session():
    rig = Rig([resp("press_keys", {"keys": "d"}), resp("birak", {"neden": "pencere yok"})])
    rig.alive = False
    why = rig.s._pass()
    assert why.code == "window" and rig.exec_calls == []


def test_start_refusals_are_facts_and_start_nothing():
    os.environ["JARVIS_PLAY_ENABLED"] = "1"
    try:
        play._reset_for_tests()
        line = "YAPILMADI — çekirdek hile korumalı bir oyun açık (vgc / VALORANT); fare ve klavye girdisi gönderilmez."
        with patch("core.llm_gateway.brain", return_value="deepseek"), patch("perception.anticheat.refusal", return_value=""):
            assert "yalnız Claude'la verilir" in play.start("Oyun", "oyna", SimpleNamespace(_execute_tool=lambda *a, **k: ""))
        with patch("core.llm_gateway.brain", return_value="claude"), patch("core.llm_gateway.has_keys", return_value=True), \
                patch("perception.anticheat.refusal", return_value=line):
            out = play.start("Oyun", "oyna", SimpleNamespace(_execute_tool=lambda *a, **k: ""))
        assert out.startswith("YAPILMADI") and "başlatılmadı" in out and play.current() is None
        with patch("core.llm_gateway.brain", return_value="claude"), patch("core.llm_gateway.has_keys", return_value=True), \
                patch("perception.anticheat.refusal", return_value=""):
            assert "pencere belirtilmedi" in play.start("", "oyna", SimpleNamespace(_execute_tool=lambda *a, **k: ""))
            miss = SimpleNamespace(win=None, ambiguous=False)
            with patch("tools.hands.resolve_window", return_value=miss):
                assert "pencere bulunamadı" in play.start("yok", "oyna", SimpleNamespace(_execute_tool=lambda *a, **k: ""))
    finally:
        os.environ.pop("JARVIS_PLAY_ENABLED", None)
    off = play.start("Oyun", "oyna", None)
    assert off.startswith("YAPILMADI — oyun oturumu kapalı")


def test_start_status_stop_through_the_authority():
    from tools import hands

    win = hands.Win(4242, "Lucy Oyun Deneme — Sıra", 77, "oyun.exe", (100, 50, 1700, 950), 1)
    made = {}

    def fake_real_deps(brain, rec, cancel, sid, hwnd=0, exe=""):
        rig = Rig([lambda kw: resp("bekle", {"sn": 30})] * 50)
        rig.cancel = cancel
        d = rig.deps
        d.sleep = lambda s: bool(cancel.wait(s))
        d.clock = time.monotonic
        d.snap = lambda m: None
        d.wall = time.time
        made["rig"] = rig
        return d

    os.environ["JARVIS_PLAY_ENABLED"] = "1"
    try:
        play._reset_for_tests()
        with patch("perception.anticheat.refusal", return_value=""), patch("core.llm_gateway.brain", return_value="claude"), \
                patch("core.llm_gateway.has_keys", return_value=True), \
                patch("tools.hands.resolve_window", return_value=SimpleNamespace(win=win, ambiguous=False)), \
                patch.object(fr, "capture", return_value=FRAME), \
                patch.object(fr, "_default_monitors_of", return_value=[{"index": 1, "left": 0, "top": 0, "right": 1920,
                                                                       "bottom": 1080}]), \
                patch.object(ps, "real_deps", fake_real_deps), NotesSpace():
            out = play.start("Lucy Oyun", "onun oyununu oynayacağım", SimpleNamespace(_execute_tool=lambda *a, **k: ""))
            assert "Pencere: «Lucy Oyun Deneme" in out and "Kare alındı: 1024x576" in out and "pencereli" in out
            assert "Bu oyun için notun yok" in out and "Oyun oturumu başladı" in out
            time.sleep(0.2)
            st = play.status()
            assert st["running"] and st["session"]["title"].startswith("Lucy Oyun")
            assert "Oyun oturumu sürüyor" in play.status_text() and "Oyun oturumu sürüyor" in play.prompt_line()
            assert "Zaten bir oyun oturumu sürüyor" in play.start("Lucy Oyun", "x", SimpleNamespace(_execute_tool=lambda *a, **k: ""))
            res = play.stop("Eray geldi")
            assert "Oyun oturumu bitti" in res and "Eray geldi" in res, res
            assert play.current() is None and not play.status()["running"]
            assert made["rig"].released >= 1 and made["rig"].dropped == [f"oyun:{play._S['last']['id']}"]
            assert "Oyun oturumu bitti" in play.prompt_line()          # the ended session stays a fact for a while
            assert "Çalışan oyun oturumu yok" in play.stop()
    finally:
        os.environ.pop("JARVIS_PLAY_ENABLED", None)
        play._reset_for_tests()


def test_bekle_wakes_early_caps_and_respects_motion():
    still, moved = bytes([100] * 64), bytes([220] * 64)
    rig = Rig([resp("bekle", {"sn": 10})], snaps=[still, still, still, moved])
    rig.s._pass()
    r = rig.s.history[0]["result"]
    assert "ekran değişti" in r and "erken bitti" in r and rig.clock.t - 1000.0 < 4.0, r
    rig = Rig([resp("bekle", {"sn": 3})], snaps=[still] * 20)
    rig.s._pass()
    r = rig.s.history[0]["result"]
    assert "belirgin değişim olmadı" in r and 2.9 <= rig.clock.t - 1000.0 <= 3.6, r
    rig = Rig([resp("bekle", {"sn": 3})], snaps=[still, moved, still, moved, still, moved, still, moved, still, moved])
    rig.s._pass()
    assert "zaten hareketliydi" in rig.s.history[0]["result"]
    rig = Rig([resp("bekle", {"sn": 500})], snaps=[still] * 300, cfg={"play.max_wait_sec": 2.0})
    rig.s._pass()
    r = rig.s.history[0]["result"]
    assert "üst sınır 2 sn" in r and rig.clock.t - 1000.0 < 3.0, r
    assert rig.exec_calls == []                                    # waiting sends no input


def test_bak_shows_the_region_on_the_next_frame():
    rig = Rig([resp("bak", {"bolge": [100, 100, 400, 300]}), resp("press_keys", {"keys": "d"})])
    rig.s._pass()
    assert "gösterilecek" in rig.s.history[0]["result"]
    rig.s._pass()
    assert "bölgesinin kendi çözünürlüğündeki" in rig.user_text(1) and "400x300" in rig.user_text(1)
    rig2 = Rig([resp("bak", {}), resp("press_keys", {"keys": "d"})])
    rig2.s._pass()
    rig2.s._pass()
    assert "kendi çözünürlüğündeki" not in rig2.user_text(1)


def test_notes_hold_only_her_text():
    with NotesSpace() as sp:
        rig = Rig([resp("oyun_notu", {"eylem": "yaz", "baslik": "Sıra oyunu", "metin": "Ok tuşları yürütür."}),
                   resp("oyun_notu", {"eylem": "ekle", "metin": "Kırmızı kare kovalıyor."}),
                   resp("oyun_notu", {"eylem": "oku"}), resp("press_keys", {"keys": "d"})], decide_sec=2.0)
        for _ in range(4):
            rig.s._pass()
        page = (sp.d / "Sıra oyunu.md").read_text(encoding="utf-8")
        assert page.startswith("Ok tuşları yürütür.") and "Kırmızı kare kovalıyor." in page
        assert page.count("\n") == 2                                 # her two writes and nothing the code added
        assert "Okuduğun not sayfası" in rig.user_text(3) and "Ok tuşları yürütür." in rig.user_text(3)
        assert "Sıra oyunu" in json.dumps(json.loads((sp.d / notes.INDEX).read_text(encoding="utf-8")), ensure_ascii=False)
        assert notes.step_len(GAME_KEY) is not None              # the engineering record: step lengths only


def test_soyle_goes_through_the_voice_gate():
    rig = Rig([resp("soyle", {"metin": "Yarı yoldayım."})])
    rig.s._pass()
    assert rig.said == ["Yarı yoldayım."] and rig.s.history[0]["result"] == "Söylendi."
    rig2 = Rig([resp("soyle", {"metin": "hey"})])
    rig2.deps.say = lambda t: (False, "meşgul (ses)")
    rig2.s._pass()
    assert rig2.s.history[0]["result"] == "Söylenmedi: meşgul (ses)."


def test_his_words_and_request_are_facts_not_parsed():
    rig = Rig([resp("press_keys", {"keys": "d"}), resp("press_keys", {"keys": "d"})], words=["dur biraz, geliyorum"])
    rig.s.run = None
    rig.s._words_id = 5
    rig.s._request = "sen oyna, ben geliyorum"
    rig.s._pass()
    t = rig.user_text(0)
    assert "«dur biraz, geliyorum»" in t and "«sen oyna, ben geliyorum»" in t
    rig.s._pass()
    assert "dur biraz" not in rig.user_text(1)                      # said once, shown once
    assert rig.s.ended is None                                      # code never turns his words into a stop


def test_log_has_costs_timing_and_only_counts_of_his_hands():
    rig = Rig([resp("press_keys", {"keys": "d", "_gerekce": "sağa"})])
    rig.sense._feed("key", t=rig.clock.t - 5)
    rig.judge = 0.0
    rig.s._judge_prev = 0.0
    rig.s._pass()
    rows = rig.log_rows()
    row = rows[0]
    assert row["kind"] == "step" and row["hand"] == "press_keys" and row["intent"] == "sağa"
    assert row["tokens"] == {"in": 6000, "out": 400, "cache_read": 4000, "cache_write": 0}
    assert abs(row["decide_usd"] - CALL_USD) < 1e-5 and abs(row["session_usd"] - CALL_USD) < 1e-3
    for k in ("capture_s", "decide_s", "act_s", "step_s", "judge_usd", "frame", "his_hands"):
        assert k in row
    assert set(row["his_hands"]) == {"keys", "buttons", "wheel", "travel"} and row["his_hands"]["keys"] == 1
    assert "key" not in json.dumps(row["his_hands"]).replace("keys", "")


def test_judge_cost_is_added_from_the_ledger():
    rig = Rig([resp("press_keys", {"keys": "d"}), resp("press_keys", {"keys": "d"})])
    rig.s._pass()
    rig.judge = 0.03
    rig.s._pass()
    assert abs(rig.s.judge_usd_total - 0.03) < 1e-9 and rig.s.cost > 0.03


def test_decide_failure_retries_then_ends():
    def boom(kw):
        raise ConnectionError("ağ yok")

    rig = Rig([boom, boom, boom])
    why = rig.s._pass()
    assert why.code == "error" and "karar çağrısı başarısız" in why.text and len(rig.calls) == 3
    rig = Rig([boom, resp("press_keys", {"keys": "d"})])
    assert rig.s._pass() is None and len(rig.exec_calls) == 1


def test_no_order_text_in_what_the_session_writes():
    rig = Rig([resp("", content="x"), resp("bak", {"bolge": [1, 2, 3, 4]}), resp("bak", {}), resp("bekle", {"sn": 0.2}),
               resp("soyle", {"metin": ""}), resp("oyun_notu", {"eylem": "oku"}), resp("uçur", {})])
    with NotesSpace():
        for _ in range(7):
            rig.s._pass()
    imperative = re.compile(r"\b(yapmalısın|etmelisin|mutlaka|sakın|yapma|etme|bak|dene|git|kullan)\b[.!]*$", re.I)
    for e in rig.s.history:
        for sentence in re.split(r"[.;]\s*", e["result"]):
            assert not imperative.search(sentence.strip()), (e["result"], sentence)
    for i in range(len(rig.calls)):
        for line in rig.user_text(i).splitlines():
            if line.startswith("- "):
                assert not imperative.search(line.rstrip(". ")), line


def test_tool_hidden_while_disabled_and_present_when_enabled():
    from core.arac import kayit, oyun

    assert config.get("play.enabled") is False and oyun.KOSUL() is False
    with kayit.deneme(gercek=True):
        assert "play_session" not in kayit.adlar("beyin") and kayit.get("play_session") is not None
        assert kayit.etki_of("play_session") == "gorev"
    out = oyun._yurut({"action": "start", "window": "x"}, SimpleNamespace(beyin=None))
    assert out.startswith("YAPILMADI — oyun oturumu kapalı")
    os.environ["JARVIS_PLAY_ENABLED"] = "1"
    try:
        assert oyun.KOSUL() is True
        with kayit.deneme(gercek=True):
            assert "play_session" in kayit.adlar("beyin")
            d = [t for t in kayit.tanimlar("beyin") if t["function"]["name"] == "play_session"][0]
            assert d["function"]["parameters"]["properties"]["action"]["enum"] == ["start", "stop", "status"]
        assert "Çalışan oyun oturumu yok" in oyun._yurut({"action": "status"}, SimpleNamespace(beyin=None))
        assert oyun._yurut({"action": "uç"}, SimpleNamespace(beyin=None)).startswith("YAPILMADI")
    finally:
        os.environ.pop("JARVIS_PLAY_ENABLED", None)
        play._reset_for_tests()


def test_consciousness_block_carries_the_play_line():
    from core.nervous_system import consciousness

    play._reset_for_tests()
    base = consciousness.prompt_block()
    assert "Oyun oturumu" not in base
    play._S["last"] = {"text": "Oyun oturumu bitti: kendisi bıraktı; 4.0 dk, 31 adım, harcama ≈ $0.31 (karar $0.20, yargıç $0.11).",
                       "ended_wall": time.time() - 120}
    try:
        block = consciousness.prompt_block()
        assert "Oyun oturumu bitti: kendisi bıraktı" in block and "2 dk önce" in block
        assert len(block) <= consciousness.BLOCK_MAX
        play._S["last"]["ended_wall"] = time.time() - play.ENDED_LINE_SEC - 5
        assert "Oyun oturumu" not in consciousness.prompt_block()
        fake = SimpleNamespace(is_alive=lambda: True, request_stop=lambda *a: None, join=lambda timeout=None: None,
                               snapshot=lambda: {
            "title": "Lucy Oyun Deneme", "minutes": 7.0, "steps": 42, "cost_usd": 0.41, "state": "karar veriyor",
            "intent": "yeşile gidiyorum"})
        play._S["session"] = fake
        block = consciousness.prompt_block()
        assert "Oyun oturumu sürüyor: «Lucy Oyun Deneme», 7.0 dk, 42 adım" in block and "yeşile gidiyorum" in block
        assert len(block) <= consciousness.BLOCK_MAX
    finally:
        play._reset_for_tests()


def test_usage_cost_matches_the_gateway_arithmetic():
    u = {"prompt_tokens": 10000, "completion_tokens": 500, "prompt_cache_hit_tokens": 6000,
         "cache_write_5m_tokens": 1000, "cache_write_1h_tokens": 500}
    want = ((10000 - 6000) * 2.0 + 6000 * 0.10 + 500 * 10.0) / 1e6 + (1000 * 0.25 + 500 * 1.0) * 2.0 / 1e6
    assert abs(ps.usage_cost(u, PRICE) - want) < 1e-12
    assert ps.usage_cost(None, PRICE) == 0.0 and ps.usage_cost(u, None) == 0.0


def test_save_frames_keeps_the_newest_only():
    with tempfile.TemporaryDirectory(dir=_TMP) as td:
        rig = Rig([resp("press_keys", {"keys": "d"})], frames_dir=Path(td))
        rig.s._pass()
        assert [p.name for p in Path(td).glob("*.jpg")] == ["t1_0001.jpg"]
        for i in range(2, ps.FRAMES_KEEP + 6):
            rig.s._save_frame(FRAME, i)
        assert len(list(Path(td).glob("*.jpg"))) == ps.FRAMES_KEEP


def test_a_failed_grab_is_a_fact_not_an_end():
    rig = Rig([resp("press_keys", {"keys": "d"})])

    def boom(h):
        raise OSError("ekran yok")

    rig.deps.capture = boom
    assert rig.s._pass() is None
    assert "Kare alınamadı (OSError)" in rig.user_text(0) and len(rig.exec_calls) == 1


def test_real_deps_wiring_runs_the_brains_gated_executor_with_no_approval_channel():
    seen = {}

    class Brain:
        def _execute_tool(self, name, args, question="", on_approval=None):
            seen.update(name=name, args=args, q=question, ap=on_approval)
            return "tamam"

    with patch("perception.hand_sense.ensure", return_value=False):
        d = ps.real_deps(Brain(), None, threading.Event(), "w1")
    assert d.sense is None
    assert d.execute("press_keys", {"keys": "d"}, "niyet") == "tamam" and seen["name"] == "press_keys" and seen["q"] == "niyet"
    answer = seen["ap"]("press_keys", None)               # a red line asks nobody in a play session: refused, with the reason
    assert not answer and "onay soracak kanal yoktu" in str(getattr(answer, "note", ""))
    ident = d.identity()
    assert 200 < len(ident) < 2500 and "###" not in ident     # her intro only (~400 tokens), not the whole persona
    assert d.price("claude-sonnet-5-5") == (2.0, 10.0, 0.1)
    with d.scope():
        pass


def test_real_deps_names_the_play_lane_window_only_for_a_game_process():
    """The lane (no per-call judge, the input pin instead) is the session's own window; a browser / store client is not it."""
    seen: list = []

    class Brain:
        def _execute_tool(self, name, args, question="", on_approval=None, **kw):
            seen.append(dict(kw))
            return "tamam"

    assert ps.play_lane(4242, "oyun.exe") == 4242 and ps.play_lane(4242, "") == 4242
    for exe in ("chrome.exe", "MSEDGE.EXE", "firefox.exe", "steam.exe", "steamwebhelper.exe", "EpicGamesLauncher.exe",
                "battle.net.exe", "eadesktop.exe", "xboxpcapp.exe", "upc.exe", "galaxyclient.exe"):
        assert ps.play_lane(4242, exe) == 0, exe
    assert ps.play_lane(0, "oyun.exe") == 0
    with patch("perception.hand_sense.ensure", return_value=False):
        game = ps.real_deps(Brain(), None, threading.Event(), "w2", 4242, "oyun.exe")
        shop = ps.real_deps(Brain(), None, threading.Event(), "w3", 4242, "chrome.exe")
        bare = ps.real_deps(Brain(), None, threading.Event(), "w4")
    game.execute("press_keys", {"keys": "d"}, "n")
    shop.execute("press_keys", {"keys": "d"}, "n")
    bare.execute("press_keys", {"keys": "d"}, "n")
    assert seen == [{"oyun_penceresi": 4242}, {}, {}]


def test_para_yuzeyi_missing_or_true_sends_no_click_text_sequence_or_confirm_key():
    confirming = [("mouse", {"action": "click", "x": 10, "y": 10}), ("mouse", {"action": "double", "x": 10, "y": 10}),
                  ("mouse", {"action": "down"}), ("mouse", {"x": 1, "y": 2}), ("type_text", {"text": "a"}),
                  ("input_sequence", {"steps": [{"key": "w"}]}), ("press_keys", {"keys": "enter"}),
                  ("press_keys", {"keys": "space"}), ("press_keys", {"keys": "ctrl+Return"}),
                  ("press_keys", {"keys": "w enter", "action": "down"}), ("press_keys", {"keys": " "})]
    free = [("press_keys", {"keys": "escape"}), ("press_keys", {"keys": "up down left"}), ("press_keys", {"keys": "w", "hold_sec": 1}),
            ("press_keys", {"keys": "enter", "action": "up"}), ("mouse", {"action": "move", "dx": 5, "dy": 5}),
            ("mouse", {"action": "scroll", "amount": 3}), ("mouse", {"action": "up"})]
    for extra in ({}, {"para_yuzeyi": True}):
        for name, args in confirming:
            rig = Rig([resp(name, dict(args, **extra))])
            assert rig.s._pass() is None
            assert rig.exec_calls == [], (name, args, extra)
            res = rig.s.history[-1]["result"]
            assert res.startswith("YAPILMADI — para_yuzeyi") and ("true verdin" if extra else "vermedin") in res, res
        for name, args in free:
            rig = Rig([resp(name, dict(args, **extra))])
            assert rig.s._pass() is None and len(rig.exec_calls) == 1, (name, args, extra)
            assert "para_yuzeyi" not in rig.exec_calls[0][1]                   # her report never reaches the hand
    for name, args in confirming:                                              # false: everything goes
        rig = Rig([resp(name, dict(args, para_yuzeyi=False))])
        assert rig.s._pass() is None and len(rig.exec_calls) == 1 and "para_yuzeyi" not in rig.exec_calls[0][1], (name, args)
    for bad in ("false", 0, None, "hayır"):                                    # only a real `false` counts: anything else = true
        rig = Rig([resp("mouse", {"action": "click", "x": 10, "y": 10, "para_yuzeyi": bad})])
        assert rig.s._pass() is None and rig.exec_calls == [], bad


def test_para_gate_runs_before_the_hand_and_the_input_hands_ask_for_it():
    rig = Rig([resp("mouse", {"action": "click", "x": 10, "y": 10})])
    rig.s._pass()
    assert rig.holds == [] and rig.exec_calls == []                            # not even HAND is taken
    tools = {t["function"]["name"]: t["function"]["parameters"] for t in rig.calls[0]["tools"]}
    for n in ("press_keys", "type_text", "mouse", "input_sequence"):
        assert "para_yuzeyi" in tools[n]["required"] and tools[n]["properties"]["para_yuzeyi"]["type"] == "boolean"
    for n in ("bak", "bekle", "oyun_notu", "soyle", "birak"):
        assert "para_yuzeyi" not in tools[n]["properties"]


def test_depth_is_her_lasting_choice_with_a_quality_default():
    assert config.get("play.effort") == "medium"
    rig = Rig([resp("press_keys", {"keys": "d"}), resp("press_keys", {"keys": "d", "derinlik": "derin"}),
               resp("press_keys", {"keys": "d", "derinlik": "bilinmeyen"}), resp("press_keys", {"keys": "d"})],
              thumbs=lambda n: bytes([60 if n % 2 else 220] * 64))   # a moving screen: the loop fuse stays out of it
    rig.s._pass()
    assert "Düşünme derinliğin: orta (varsayılan" in rig.user_text(0)
    rig.s._pass()
    assert "derinlik" in rig.user_text(1) and rig.s.depth == "derin" and rig.s.depth_step == 2
    rig.s._pass()                                                  # an unknown word is not a choice: hers stays
    assert "Düşünme derinliğin: derin (adım 2'te sen seçtin" in rig.user_text(2) and rig.s.depth == "derin"
    rig.s._pass()
    assert [c["messages"][-1].get("_lucy_effort") for c in rig.calls] == ["medium", "medium", "high", "high"]
    rows = [r for r in rig.log_rows() if r["kind"] == "step"]
    assert [r["effort"] for r in rows] == ["medium", "medium", "high", "high"]
    assert [r["depth_set"] for r in rows] == ["", "derin", "", ""] and rows[2]["depth"] == "derin"
    # the code holds no move and no rule for when to think: with her `az` a real-time game gets low effort
    rig2 = Rig([resp("press_keys", {"keys": "d", "derinlik": "az"}), resp("press_keys", {"keys": "d"})])
    rig2.s._pass()
    rig2.s._pass()
    assert rig2.calls[1]["messages"][-1].get("_lucy_effort") == "low"
    assert "derinlik" in {p for t in ps.play_tools.tool_defs() for p in t["function"]["parameters"]["properties"]}
    assert "acele_yok" not in json.dumps(ps.play_tools.tool_defs())


def _block_thumb(changed_cells=(), n=160 * 90, w=160):
    """A flat 160x90 greyscale thumbnail with 16x16-pixel blocks (cell col,row) turned bright."""
    b = bytearray([100] * n)
    for cx, cy in changed_cells:
        for y in range(cy * 16, cy * 16 + 16):
            for x in range(cx * 16, cx * 16 + 16):
                b[y * w + x] = 220
    return bytes(b)


def test_window_change_is_a_fact_with_where_and_rides_on_the_previous_history_entry():
    seq = {1: _block_thumb(), 2: _block_thumb([(0, 0)]), 3: _block_thumb([(0, 0)]), 4: _block_thumb([(9, 4), (0, 1)])}
    rig = Rig([resp("press_keys", {"keys": "d"}) for _ in range(4)], thumbs=lambda n: seq[n])
    rig.s._pass()
    assert "pencerede" not in rig.user_text(0)                      # nothing to compare on the first look
    rig.s._pass()
    t = rig.user_text(1)
    assert "Önceki kareden bu yana pencerede değişen alan: %2" in t, t   # one 16x16 block of 14400 px = 1.8 %
    assert "[0,0,102,102]" in t.replace(" ", ""), t                  # frame 1024x576: thumb x6.4, y6.4
    assert rig.s.history[0]["win"].endswith("değişti")
    rig.s._pass()                                                   # identical to the previous look
    assert "pencerede hiçbir şey değişmedi" in rig.user_text(2)
    assert "sonra pencere: %2 değişti" in rig.user_text(2), rig.user_text(2)
    assert rig.s.history[1]["win"] == "değişmedi" and rig.s.history[0]["win"] == "%2 değişti"
    rig.s._pass()                                                   # two separate regions changed
    assert "sonra pencere: değişmedi" in rig.user_text(3)
    assert "Değişen bölgeler" in rig.user_text(3) and rig.user_text(3).count("[") >= 3, rig.user_text(3)
    rows = [r for r in rig.log_rows() if r["kind"] == "step"]
    assert rows[0]["win_delta"] is None and rows[0]["boxes"] is None
    assert rows[1]["win_delta"] > 0.005 and rows[1]["boxes"] == [[0, 0, 102, 102]]
    assert rows[2]["win_delta"] == 0.0 and rows[2]["boxes"] == []
    assert len(rows[3]["boxes"]) == 2


def test_an_unreadable_or_black_look_says_nothing_about_the_window():
    rig = Rig([resp("press_keys", {"keys": "d"}), resp("press_keys", {"keys": "d"})], thumbs=lambda n: bytes(160 * 90) if n > 1 else _block_thumb())
    rig.s._pass()
    rig.s._pass()
    assert "pencerede" not in rig.user_text(1) and "win" not in rig.s.history[0]


def test_history_drops_the_constant_window_clause_but_keeps_another_target_and_the_log_is_full():
    own = "GİRDİ GÖNDERİLDİ: d basıldı | girdi şu pencereye gitti: «Lucy Oyun Deneme — Sıra» (python.exe, 0x1092, monitör 0) | Girdiden sonra ekran değişmedi."
    other = "GİRDİ GÖNDERİLDİ: d basıldı | girdi şu pencereye gitti: «Not Defteri» (notepad.exe, 0xA0C7A, monitör 0) | DİKKAT: çağrı bitince önde: «X»"
    results = iter([own, other])
    rig = Rig([resp("press_keys", {"keys": "d"}), resp("press_keys", {"keys": "d"})], execute=lambda n, a: next(results))
    rig.s._pass()
    rig.s._pass()
    assert rig.s.history[0]["result"] == "GİRDİ GÖNDERİLDİ: d basıldı | Girdiden sonra ekran değişmedi."
    assert "girdi şu pencereye gitti: «Not Defteri»" in rig.s.history[1]["result"] and "DİKKAT" in rig.s.history[1]["result"]
    assert "girdi şu pencereye gitti" in [r for r in rig.log_rows() if r["kind"] == "step"][0]["result"]   # the log is unchanged


def test_per_key_window_readings_ride_in_the_step_row():
    line = "tuşlar (pencere değişimi): up %4, up %0 ×2, right %4"
    res = f"GİRDİ GÖNDERİLDİ: up; right | girdi şu pencereye gitti: «X» | Girdiden sonra pencerede değişen alan: %4 | {line} | Ellerin."
    rig = Rig([resp("input_sequence", {"steps": [{"key": "up"}], "para_yuzeyi": False}), resp("press_keys", {"keys": "d"})],
              execute=lambda n, a: res if n == "input_sequence" else "GİRDİ GÖNDERİLDİ: d")
    rig.s._pass()
    rig.s._pass()
    rows = [r for r in rig.log_rows() if r["kind"] == "step"]
    assert rows[0]["keys"] == "up %4, up %0 ×2, right %4", rows[0]["keys"]
    assert rows[1]["keys"] is None


def test_her_page_is_the_games_not_every_game_of_one_exe():
    with NotesSpace():
        a = notes.game_key("C:\\Python312\\python.exe", "Lucy Oyun Deneme — Sıra")
        b = notes.game_key("python.exe", "Yılan 12 - Puan 340")
        assert a == "python.exe|lucy oyun deneme" and a != b and b == "python.exe|yılan"
        assert notes.game_key("python.exe", "") == "python.exe" and notes.game_key("python.exe", "42") == "python.exe"
        notes.write(a, "", "ilk oyun", "yaz")
        notes.write(b, "", "ikinci oyun", "yaz")
        assert notes.read_full(a) == "ilk oyun\n" and notes.read_full(b) == "ikinci oyun\n"
        assert notes.page_for(a)["file"] != notes.page_for(b)["file"] and notes.page_for("python.exe") is None
        assert "notun yok" in notes.summary_fact("python.exe", "Başka Oyun")
        assert "notun var" in notes.summary_fact("python.exe", "Lucy Oyun Deneme — Sıra 7")   # the score / level is not the game


def main() -> int:
    fails = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print(f"[PASS] {name}")
        except Exception as exc:  # noqa: BLE001
            fails += 1
            traceback.print_exc()
            print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - fails}/{len(tests)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
