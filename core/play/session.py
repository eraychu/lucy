"""The play session (design: .superpowers/sdd/2026-12-11-limit-run/PLAY_LOOP_DESIGN.md, s.2 / s.4 / s.5).

One thread, one loop: look -> decide -> act -> look. Each pass takes ONE frame of the game window, makes ONE decide call
(purpose `play`: her identity core, her own notes for this exe, a short history, step facts, the frame) and runs exactly
ONE hand she named. No timer decides her behaviour; the numbers here are engineering (frame size, wait tick, cost fuse).

What the code is (ADR-073): a sense (frame, his hands as kinds and counts, his words, the cost), a hand (the input hands
go through the brain's normal gated executor: red-line gate, K17, kill switch, loop fuse; `bak` / `bekle` / `oyun_notu` /
`soyle` / `birak`), engineering (HAND hold per step, cost fuse, log) and hard limits (anti-cheat, kill switch, Esc).
It never picks her move and writes nothing into her notes.

Hard stops, checked before every pass: stop requested (her `play_session stop` / `birak`), kill switch, Eray's physical
Esc, a kernel-anti-cheat-protected game running (AM-1: the session ends and no input is sent to ANY window), the game
window gone, the loop fuse, the cost fuse. His deliberate physical input is a collision, not a stop: held keys are released,
nothing is sent until his hands have been quiet `play.collision_quiet_sec`, then she is told what his hands did and decides.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from core.jarvis_log import swallowed as _swallowed
from core.play import frame as fr
from core.play import notes as play_notes
from core.play import prompt as play_prompt
from core.play import tools as play_tools

LAST_CALL_HANDS = ("oyun_notu", "soyle", "birak")   # the closing call can write, speak or end; it cannot send input
LAST_CALL_CODES = frozenset({"cost", "fuse", "anticheat", "window"})   # ends the code knows about in advance
WAIT_TICK_SEC = 0.5          # engineering: how often `bekle` looks at the screen
QUIET_TICK_SEC = 0.1         # engineering: poll step while his hands are on the keyboard
DECIDE_TIMEOUT_SEC = 30.0    # engineering: one decide call
DECIDE_RETRIES = 3           # engineering: consecutive failed decide calls before the session ends
MAX_TOKENS = 1500            # engineering: answer room of one decide call (thinking counts)
INTENT_MAX = 300             # characters of her intent line kept in the history / log
RESULT_LOG_MAX = 700         # characters of a hand result kept in the log
FRAMES_KEEP = 200            # `play.save_frames`: newest frames kept (rehearsal only)
JUDGE_PURPOSE = "kirmizi_cizgi"
STORE_CLIENTS = frozenset({"steamwebhelper.exe", "steam.exe", "epicgameslauncher.exe", "eadesktop.exe", "battle.net.exe",
                           "upc.exe", "galaxyclient.exe", "xboxpcapp.exe"})   # store / launcher processes: a checkout opens there


@dataclass
class Why:
    """Why a session ends. `code`: cancel | stop | birak | kill | esc | anticheat | window | fuse | cost | error."""
    code: str
    text: str


@dataclass
class Decision:
    name: str = ""
    args: dict = field(default_factory=dict)
    intent: str = ""
    depth: str = ""          # her depth choice named on this call (`derinlik`), "" = none named
    para: bool | None = None   # her `para_yuzeyi` report on this call; None = missing (counts as true: fail closed)
    text: str = ""
    extra_calls: int = 0
    bad_args: bool = False
    usage: Any = None
    model: str = ""


@dataclass
class Deps:
    """Everything the session touches in the world. `real_deps` fills it with the real ones; tests pass fakes."""
    clock: Callable[[], float]
    wall: Callable[[], float]
    sleep: Callable[[float], bool]                       # (sec) -> True when the session was cancelled meanwhile
    capture: Callable[[int], Any]                        # (hwnd) -> Frame | fact str
    crop: Callable[[Any, Any], Any]                      # (frame, box) -> Frame | fact str
    thumb: Callable[[Any], bytes | None]                 # frame -> small greyscale bytes (None = unreadable)
    snap: Callable[[int], bytes | None]                  # monitor -> small greyscale bytes
    create: Callable[..., Any]                           # decide call (OpenAI-shaped response)
    execute: Callable[[str, dict, str], str]             # the brain's gated executor: (name, args, question) -> result
    hold: Callable[[str], Any]                           # (mid) -> context manager yielding a Grant (.ok .note)
    drop_hand: Callable[[str], None]
    release_all: Callable[[], list]
    sense: Any                                           # perception.hand_sense.HandSense or None
    protected: Callable[[bool], str]                     # (fresh) -> kernel anti-cheat fact: "" or the name
    killed: Callable[[], bool]
    esc_pressed: Callable[[], bool]
    window_alive: Callable[[int], bool]
    foreground: Callable[[], int]
    away: Callable[[], bool]
    say: Callable[[str], tuple]                          # (text) -> (spoken, reason)
    words_since: Callable[[int], tuple]                  # (last id) -> ([his words], new last id)
    latest_id: Callable[[], int]                         # newest id in the dialog record
    last_user_text: Callable[[], str]
    identity: Callable[[], str]
    judge_usd: Callable[[], float]
    price: Callable[[str], tuple | None]
    news: Callable[[str], None]
    scope: Callable[[], Any]                             # context manager: the thread's provenance box
    cfg: Callable[[str], Any]
    log_dir: Path
    frames_dir: Path | None = None


def play_lane(hwnd: int, exe: str) -> int:
    """The window the play lane (no per-call judge, the input pin instead; PLAY_NO_JUDGE_DESIGN, Eray 2026-12-13) applies to:
    the session's own window, or 0 when the session's process is a browser or a store client (a checkout there is any site /
    a saved card: those stay on the judged path). Structural process facts, not word reading."""
    from tools.browser_tabs import BROWSER_PROCS

    name = str(exe or "").strip().lower()
    if int(hwnd or 0) <= 0 or name in BROWSER_PROCS or name in STORE_CLIENTS:
        return 0
    return int(hwnd)


def real_deps(brain: Any, provenance_rec: dict | None, cancel: threading.Event, sid: str, hwnd: int = 0,
              exe: str = "") -> Deps:
    """The real world. Imports are lazy so `import core.play.session` stays light. `hwnd` / `exe`: the session's window and its
    process (the play lane's window, `play_lane`)."""
    from core import config

    def _sleep(sec: float) -> bool:
        return bool(cancel.wait(max(0.0, sec)))

    def _thumb(frame) -> bytes | None:
        img = getattr(frame, "image", None)
        if img is None:
            return None
        from PIL import Image

        tw = max(2, int(config.get("hands.screen_thumb_w")))
        th = max(2, round(tw * img.height / max(1, img.width)))
        return img.convert("L").resize((tw, th), Image.Resampling.BOX).tobytes()

    def _snap(monitor: int) -> bytes | None:
        from perception import screen_delta

        f = screen_delta.snap(None, int(monitor or 0))
        return f.whole if f is not None else None

    def _create(**kw):
        from core import llm_gateway

        return llm_gateway.create("play", timeout=DECIDE_TIMEOUT_SEC, **kw)

    from core.turn import tool_guard

    chan = tool_guard.approval_channel(None, cancel)   # no channel in a play session: a red line is refused, unasked

    lane = play_lane(hwnd, exe)

    def _execute(name: str, args: dict, question: str) -> str:
        if lane:   # the ONLY call site that names the keyword: the brain skips the judge for this window and pins the input to it
            return brain._execute_tool(name, args, question=question, on_approval=chan, oyun_penceresi=lane)
        return brain._execute_tool(name, args, question=question, on_approval=chan)

    def _hold(mid: str):
        from core.task_engine import resources

        return resources.coordinator().hold(mid, resources.P1, resources.Need(hand=True), cancel, handed=True)

    def _drop(mid: str) -> None:
        from core.task_engine import resources

        resources.coordinator().drop(mid)

    def _release() -> list:
        from tools import input_hands

        return input_hands.release_all_held()

    def _sense():
        try:
            from perception import hand_sense

            return hand_sense.SENSE if hand_sense.ensure() else None
        except Exception:  # noqa: BLE001 — no sense = no collision reading from here (the hands' own guard stays)
            _swallowed()
            return None

    def _protected(fresh: bool = True) -> str:
        from perception import anticheat

        return anticheat.protected_game(fresh)

    def _killed() -> bool:
        from soul import safety_shield

        return bool(safety_shield.is_killed())

    def _esc() -> bool:
        from core.brain_util import _is_esc_pressed

        return bool(_is_esc_pressed())

    def _alive(hwnd: int) -> bool:
        from tools import hands

        return hands.win_of(hwnd) is not None

    def _fg() -> int:
        from tools import hands

        w = hands.foreground_win()
        return int(w.hwnd) if w is not None else 0

    def _away() -> bool:
        from core import presence

        return bool(presence.is_away())

    def _say(text: str) -> tuple:
        from core import inner_monologue

        r = inner_monologue.say_own(text, intent="oyun")
        return bool(getattr(r, "spoken", False)), str(getattr(r, "reason", "") or "")

    def _words(last_id: int) -> tuple:
        from memory import database

        rows = database.get_history_rows(limit=12, min_id=int(last_id))
        newest = max([int(r["id"]) for r in rows] + [int(last_id)])
        return [str(r["content"]) for r in rows if r.get("role") == "user"], newest

    def _latest() -> int:
        from memory import database

        return int(database.get_latest_message_id())

    def _last_user() -> str:
        from soul import conversation

        return conversation.last_user_text()

    def _identity() -> str:
        from soul import persona

        # the intro before the first section: who she is, in about 400 tokens (the whole persona is ~5k)
        return " ".join(str(persona.identity(marks=False)).split("###", 1)[0].split())

    def _judge_usd() -> float:
        from core import metrics

        for row in metrics.purpose_report().get("amaclar", []):
            if row.get("amac") == JUDGE_PURPOSE:
                return float(row.get("usd") or 0.0)
        return 0.0

    def _price(model: str):
        from core import model_policy

        return model_policy.price_for("anthropic", model) or model_policy.price_for("anthropic", model_policy.CLAUDE_SONNET)

    def _news(text: str) -> None:
        from mind import bg_news

        bg_news.note(f"oyun_{sid}", "Oyun oturumu", text, "done")

    def _scope():
        from core.turn import provenance

        inherited = provenance.restore(provenance_rec) if provenance_rec is not None else None
        return provenance.task_scope(None, inherited=inherited)

    from core import data_paths

    frames_dir = None
    if config.get("play.save_frames"):
        frames_dir = data_paths.data_dir("JARVIS_PLAY_FRAMES_DIR", "play_frames")
    return Deps(
        clock=time.monotonic, wall=time.time, sleep=_sleep, capture=fr.capture, crop=fr.crop, thumb=_thumb, snap=_snap,
        create=_create, execute=_execute, hold=_hold, drop_hand=_drop, release_all=_release, sense=_sense(),
        protected=_protected, killed=_killed, esc_pressed=_esc, window_alive=_alive, foreground=_fg, away=_away,
        say=_say, words_since=_words, latest_id=_latest, last_user_text=_last_user, identity=_identity, judge_usd=_judge_usd, price=_price,
        news=_news, scope=_scope, cfg=config.get, log_dir=data_paths.log_dir() / "play", frames_dir=frames_dir)


# ------------------------------------------------------------------ pure helpers
def _num(obj: Any, name: str) -> int:
    if obj is None:
        return 0
    try:
        v = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, 0)
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def usage_cost(usage: Any, price: tuple | None) -> float:
    """USD of one call from its usage (same arithmetic as `llm_gateway._record_cost`; 0 when no price is known)."""
    if usage is None or not price:
        return 0.0
    p_in, p_out, p_hit = price
    pt, ct = _num(usage, "prompt_tokens"), _num(usage, "completion_tokens")
    hit = min(_num(usage, "prompt_cache_hit_tokens"), pt)
    usd = ((pt - hit) * p_in + hit * p_hit + ct * p_out) / 1_000_000
    usd += (_num(usage, "cache_write_5m_tokens") * 0.25 + _num(usage, "cache_write_1h_tokens") * 1.0) * p_in / 1_000_000
    return float(usd)


def uses_frame_coords(name: str, args: dict) -> bool:
    """Does this input call carry positions read off the frame (`mouse` x,y or an `input_sequence` `to` step)?"""
    if name == "mouse":
        return args.get("x") is not None and args.get("y") is not None
    if name == "input_sequence":
        return any(isinstance(s, dict) and isinstance(s.get("to"), (list, tuple)) for s in (args.get("steps") or []))
    return False


def _pct(frac: float) -> str:
    return f"%{round(frac * 100)}"


_KEYS_RE = re.compile(r"tuşlar \((?:pencere|ekran) değişimi\): ([^|<]*)")


def keys_reading(result: Any) -> str | None:
    """The per-key window readings an `input_sequence` result carries (`tuşlar (pencere değişimi): up %4, up %0 ×2 ...`), for
    the step row; None when the result has none."""
    m = _KEYS_RE.search(str(result or ""))
    return m.group(1).strip() if m else None


def _cut(text: Any, n: int) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


# ------------------------------------------------------------------ the session
class PlaySession(threading.Thread):
    def __init__(self, *, sid: str, hwnd: int, title: str, exe: str, monitor: int, niyet: str, deps: Deps,
                 cancel: threading.Event | None = None, on_end: Callable[[dict], None] | None = None):
        super().__init__(name=f"oyun-{sid}", daemon=True)
        from core import loop_fuse

        self.sid, self.hwnd, self.title, self.exe, self.monitor = sid, int(hwnd), title, exe, int(monitor or 0)
        self.niyet = _cut(niyet, INTENT_MAX)
        self.d = deps
        self.cancel = cancel or threading.Event()
        self.on_end = on_end
        self.mid = f"oyun:{sid}"
        self.fuse = loop_fuse.Fuse("oyun")
        self.state = "başlıyor"
        self._tools: list | None = None
        self.steps = 0
        self.cost = 0.0            # decide calls + judge, estimated
        self.decide_usd = 0.0
        self.judge_usd_total = 0.0
        self.t_start = deps.clock()
        self.history: list[dict] = []
        self.last_intent = ""
        self.last_step_sec: float | None = None
        self.last_look_t: float | None = None
        self.sense_t0: float | None = None
        self.depth = ""            # her lasting choice of thinking depth ("az" | "orta" | "derin"); "" = none made (the default)
        self.depth_step = 0        # the step she made it on
        self.notes_key = play_notes.game_key(exe, title)   # her page is the game's (exe + title stem), not every game of one exe
        self._level = ""           # the effort level the last decide call used (log)
        self._depth_set = ""       # the depth she set on the step being logged ("" = unchanged)
        self._win: tuple | None = None   # (changed fraction, boxes) of the window since the previous look; None = unreadable
        self.stop_why: Why | None = None
        self.ended: Why | None = None
        self.collisions = 0
        self._bak_box: list | None = None
        self._carry: list[str] = []
        self._prev_thumb: bytes | None = None
        self._words_id = 0
        self._judge_prev: float | None = None
        self._first = True
        self._hands_counts: dict = {}
        self._started_wall = deps.wall()
        self._request = ""

    # ---------------------------------------------------------- control (any thread)
    def request_stop(self, text: str = "", code: str = "stop") -> None:
        if self.stop_why is None:
            self.stop_why = Why(code, text or "durduruldu")
        self.cancel.set()
        try:
            self.d.release_all()
        except Exception:  # noqa: BLE001
            _swallowed()

    def minutes(self) -> float:
        return max(0.0, (self.d.clock() - self.t_start) / 60.0)

    def snapshot(self) -> dict:
        return {"id": self.sid, "title": self.title, "exe": self.exe, "state": self.state, "steps": self.steps,
                "minutes": round(self.minutes(), 1), "cost_usd": round(self.cost, 3), "intent": self.last_intent,
                "collisions": self.collisions, "running": self.ended is None}

    # ---------------------------------------------------------- thread body
    def run(self) -> None:
        why = Why("error", "oturum başlamadan bitti")
        try:
            try:
                self._words_id = int(self.d.latest_id())    # nothing said before the session counts as new
            except Exception:  # noqa: BLE001 — no dialog record: his words simply do not show
                _swallowed()
            self._judge_delta()   # baseline of the judge's spend before the first step
            try:
                self._request = _cut(self.d.last_user_text(), INTENT_MAX)
            except Exception:  # noqa: BLE001
                _swallowed()
            with self.d.scope():
                while True:
                    why = self._pass()
                    if why is not None:
                        break
        except Exception as exc:  # noqa: BLE001 — the thread never dies silently
            _swallowed()
            why = Why("error", f"oturum hatayla bitti ({type(exc).__name__}: {str(exc)[:80]})")
        self._finish(why)

    # ---------------------------------------------------------- one pass
    def _pass(self) -> Why | None:
        d = self.d
        why = self._hard_stop()
        if why is not None:
            return self._closing(why)
        why = self._wait_quiet()
        if why is not None:
            return self._closing(why)
        t_pass = d.clock()
        self.state = "bakıyor"
        try:
            frame = d.capture(self.hwnd)
        except Exception as exc:  # noqa: BLE001 — a failed grab is a fact in the prompt, not the end of the session
            _swallowed()
            frame = f"Kare alınamadı ({type(exc).__name__})."
        t_cap = d.clock() - t_pass
        frame, frame_facts = self._apply_bak(frame)
        self._note_motion(frame)
        msgs, facts = self._build(frame, frame_facts, last=False)
        self.state = "karar veriyor"
        t_dec0 = d.clock()
        if self._tools is None:
            self._tools = play_tools.tool_defs()
        dec, err = self._decide(msgs, self._tools)
        t_dec = d.clock() - t_dec0
        if dec is None:
            return self._closing(err)
        self.steps += 1
        n = self.steps
        self._depth_set = ""
        if dec.depth and dec.depth != self.depth:   # her choice holds from the next call on, until she changes it
            self.depth, self.depth_step, self._depth_set = dec.depth, n, dec.depth
        self.last_look_t = t_pass
        self.last_intent = dec.intent or self.last_intent
        self.state = f"eylemde: {dec.name or '-'}"
        t_act0 = d.clock()
        result, end = self._act(dec, frame)
        t_act = d.clock() - t_act0
        judge_delta = self._judge_delta()
        total = d.clock() - t_pass
        self.last_step_sec = total
        entry = {"n": n, "intent": dec.intent, "hand": dec.name, "args": dec.args, "result": self._history_result(result)}
        self.history.append(entry)
        self._log_step(n, frame, facts, dec, result, t_cap, t_dec, t_act, total, judge_delta)
        try:
            play_notes.record_step_len(self.notes_key, total)
        except Exception:  # noqa: BLE001 — engineering record only
            _swallowed()
        return end

    # ---------------------------------------------------------- hard stops, collision
    def _hard_stop(self, fresh: bool = True) -> Why | None:
        d = self.d
        if self.cancel.is_set():
            return self.stop_why or Why("cancel", "durduruldu")
        if d.killed():
            return Why("kill", "acil durdurma basıldı")
        if d.esc_pressed():
            return Why("esc", "Eray Esc'ye bastı (acil durdurma)")
        game = d.protected(fresh)
        if game:
            return Why("anticheat", f"çekirdek hile korumalı bir oyun açık ({game})")
        if not d.window_alive(self.hwnd):
            return Why("window", "oyun penceresi kapandı")
        v = self.fuse.check()
        if v.dur:
            return Why("fuse", f"döngü sigortası: {v.neden or 'aynı yol ilerlemesiz tekrarlandı'}")
        cap = float(d.cfg("play.session_usd_fuse"))
        if cap > 0 and self.cost >= cap:
            return Why("cost", f"harcama sigortası (≈ ${self.cost:.2f} / ${cap:.2f})")
        return None

    def _wait_quiet(self) -> Why | None:
        """His deliberate input: keys she left down are released, nothing is sent (and no decide call is spent) until his
        hands have been quiet `play.collision_quiet_sec`. Wobble below the sensor floor never counts."""
        sense = self.d.sense
        if sense is None or not sense.available():
            return None
        quiet = float(self.d.cfg("play.collision_quiet_sec"))
        announced = False
        while True:
            if not sense.deliberate(sense.since(sense.now() - quiet)):
                self.state = "bakıyor" if announced else self.state
                return None
            if not announced:
                announced = True
                self.collisions += 1
                self.state = "Eray'ın eli oyunda"
                try:
                    self.d.release_all()
                except Exception:  # noqa: BLE001
                    _swallowed()
            why = self._hard_stop(False)
            if why is not None:
                return why
            if self.d.sleep(QUIET_TICK_SEC):
                return self.stop_why or Why("cancel", "durduruldu")

    # ---------------------------------------------------------- facts
    def _hands_fact(self) -> str:
        """His hands since the last look: KINDS AND COUNTS only (never which key)."""
        sense = self.d.sense
        if sense is None:
            return "El sensörü yok; Eray'ın eli hakkında bilgi yok."
        if not sense.available():
            return "El sensörü şu an çalışmıyor; Eray'ın eli hakkında bilgi yok."
        t0 = self.sense_t0 if self.sense_t0 is not None else sense.now() - 10.0
        now = sense.now()
        h = sense.since(t0)
        h10 = sense.since(now - 10.0)
        self.sense_t0 = now
        self._hands_counts = {"keys": h.keys, "buttons": h.buttons, "wheel": h.wheel, "travel": h.travel}   # kinds and counts only
        if not (h.keys or h.buttons or h.wheel or h.travel):
            return ""
        parts = []
        if h.keys:
            parts.append(f"{h.keys} tuş")
        if h.buttons:
            parts.append(f"{h.buttons} fare tuşu")
        if h.wheel:
            parts.append(f"{h.wheel} tekerlek")
        if h.travel:
            parts.append(f"fare {h.travel} birim")
        ago = f"; en son {max(0.0, now - h.last):.1f} sn önce" if h.last else ""
        kind = "bilinçli girdi" if sense.deliberate(h) else "dokunuş sayılmadı"
        recent = f"; son 10 sn'de {h10.keys} tuş, {h10.buttons} fare tuşu" if (h10.keys or h10.buttons) else ""
        return f"Eray'ın eli son kareden beri: {', '.join(parts)} ({kind}){ago}{recent}."

    def _words_fact(self) -> str:
        try:
            words, newest = self.d.words_since(self._words_id)
        except Exception:  # noqa: BLE001
            _swallowed()
            return ""
        self._words_id = max(self._words_id, newest)
        if not words:
            return ""
        return "Eray son adımdan beri dedi: " + " / ".join(f"«{_cut(w, INTENT_MAX)}»" for w in words[-3:])

    def _build(self, frame: Any, frame_facts: list, *, last: bool, why: Why | None = None) -> tuple[list, list]:
        d = self.d
        cap = float(d.cfg("play.session_usd_fuse"))
        facts: list[str] = []
        if last and why is not None:
            facts.append(f"Oturum bitiyor: {why.text}. Bu son çağrın; girdi eli kapalı, yalnız oyun_notu, soyle ve birak var.")
        facts.append(f"Oturum {self.minutes():.1f} dk, {self.steps + 1}. adım; harcama ≈ ${self.cost:.2f} (sigorta ${cap:.2f}).")
        facts.append(f"Oturumu açarken niyetin: «{self.niyet}»." if self.niyet else "Oturumun niyeti yazılmamış.")
        if self._first and self._request:
            facts.append(f"Oturumu başlatan söz: «{self._request}».")
        now = d.clock()
        if self.last_look_t is not None:
            facts.append(f"Önceki kareden bu yana {now - self.last_look_t:.1f} sn geçti.")
        if self.last_step_sec is not None:
            facts.append(f"Önceki adım {self.last_step_sec:.1f} sn sürdü.")
        try:
            if d.foreground() != self.hwnd:
                facts.append("Oyun penceresi şu an önde değil.")
        except Exception:  # noqa: BLE001
            _swallowed()
        for f in (self._hands_fact(), self._words_fact()):
            if f:
                facts.append(f)
        try:
            if d.away():
                facts.append("Eray bilgisayarın başında değil.")
        except Exception:  # noqa: BLE001
            _swallowed()
        facts.append(self._depth_fact())
        wf = self._window_fact()
        if wf:
            facts.append(wf)
        facts.extend(frame_facts)
        facts.extend(self._carry)
        self._carry = []
        try:
            text, notes_fact = play_notes.read_bounded(self.notes_key, int(d.cfg("play.notes_max_chars")))
        except Exception:  # noqa: BLE001 — her page unreadable: the call goes without it
            _swallowed()
            text, notes_fact = "", ""
        msgs = play_prompt.build(d.identity(), text, self.history, facts, frame,
                                 history_budget=int(d.cfg("play.history_tokens")), notes_fact=notes_fact)
        self._first = False
        return msgs, facts

    # ---------------------------------------------------------- frame handling
    def _apply_bak(self, frame: Any) -> tuple[Any, list]:
        """Her earlier `bak(bolge)`: this pass shows that region of the fresh frame at its own resolution."""
        box, self._bak_box = self._bak_box, None
        if box is None or not isinstance(frame, fr.Frame):
            return frame, []
        got = self.d.crop(frame, box)
        if isinstance(got, str):
            return frame, [got]
        b = [int(v) for v in box]
        return got, [f"Bu kare, önceki karenin {b} bölgesinin kendi çözünürlüğündeki görüntüsüdür; koordinatlar bu karenindir."]

    def _note_motion(self, frame: Any) -> None:
        """What this look shows against the previous one, on WINDOW-cropped frames: the changed fraction and where
        (`self._win`; a sense, no meaning), written onto the previous history entry too. A change above the sensor noise is
        also progress for the loop fuse (walking, advancing a dialogue is no loop)."""
        self._win = None
        if not isinstance(frame, fr.Frame):
            return
        try:
            from perception import screen_delta

            cur = self.d.thumb(frame)
            if cur is not None and self._prev_thumb is not None:
                dl = screen_delta.delta(self._prev_thumb, cur)
                if dl is not None:
                    still = float(self.d.cfg("hands.screen_still_frac"))
                    boxes: list = []
                    if dl >= still:
                        self.fuse.progress("adim", f"ekran:{self.steps}")
                        boxes = screen_delta.changed_boxes(self._prev_thumb, cur, int(self.d.cfg("hands.screen_thumb_w")),
                                                           (frame.width, frame.height))
                    self._win = (dl, boxes)
                    if self.history:
                        self.history[-1]["win"] = (f"{screen_delta.pct(dl)} değişti" if dl >= still else "değişmedi")
            if cur is not None:
                self._prev_thumb = cur
        except Exception:  # noqa: BLE001 — sensing never breaks the loop
            _swallowed()

    def _window_fact(self) -> str:
        """The window's own change since the previous look, and where (frame pixels). "" before the second look or when the
        frames cannot be compared (a region view, a black frame)."""
        if self._win is None:
            return ""
        from perception import screen_delta

        dl, boxes = self._win
        if dl < float(self.d.cfg("hands.screen_still_frac")):
            return "Önceki kareden bu yana pencerede hiçbir şey değişmedi."
        where = (" Değişen bölgeler (kare pikseli, [x, y, genişlik, yükseklik]): " + " ".join(str(b).replace(" ", "") for b in boxes)
                 + ".") if boxes else ""
        return f"Önceki kareden bu yana pencerede değişen alan: {screen_delta.pct(dl)}.{where}"

    def _depth_fact(self) -> str:
        """Her thinking depth as a fact: what it is and whether she chose it. It is hers to change (`derinlik`)."""
        if self.depth:
            return f"Düşünme derinliğin: {self.depth} (adım {self.depth_step}'te sen seçtin; `derinlik` alanıyla değiştirebilirsin)."
        from core.turn import effort

        name = next((k for k, v in effort.DEPTH.items() if v == str(self.d.cfg("play.effort"))), str(self.d.cfg("play.effort")))
        return f"Düşünme derinliğin: {name} (varsayılan; `derinlik` alanıyla değiştirebilirsin)."

    def _history_result(self, result: str) -> str:
        """A hand result for the history: the clause that names the session's own window is constant (about 40 % of a
        line, every step) and is dropped; a call that went to ANOTHER window keeps it. The log keeps the full text."""
        mark = f"0x{self.hwnd:X}".lower()
        parts = [p for p in str(result or "").split(" | ")
                 if not (p.startswith("girdi şu pencereye gitti:") and mark in p.lower())]
        return " | ".join(parts)

    # ---------------------------------------------------------- decide
    def _decide(self, msgs: list, tools: list) -> tuple[Decision | None, Why | None]:
        from core.turn import effort

        d = self.d
        level = effort.DEPTH.get(self.depth) or str(d.cfg("play.effort"))   # her lasting choice, else the default
        self._level = level
        req = dict(messages=msgs + [effort.marker(level)], tools=tools, tool_choice="required",
                   parallel_tool_calls=False, max_tokens=MAX_TOKENS)
        last_exc: Exception | None = None
        resp = None
        for attempt in range(DECIDE_RETRIES):
            try:
                resp = d.create(**req)
                break
            except Exception as exc:  # noqa: BLE001 — provider / network / gateway fuse
                _swallowed()
                last_exc = exc
                if type(exc).__name__ in ("RunawayLoop", "BudgetPaused"):
                    break   # the gateway's own fuse / budget said stop: not retried here
                if attempt < DECIDE_RETRIES - 1 and d.sleep(2.0):
                    return None, self.stop_why or Why("cancel", "durduruldu")
        if resp is None:
            return None, Why("error", f"karar çağrısı başarısız ({type(last_exc).__name__}: {str(last_exc)[:80]})")
        dec = self._parse(resp)
        cost = usage_cost(dec.usage, d.price(dec.model or "claude-sonnet-5-5"))
        self.decide_usd += cost
        self.cost += cost
        return dec, None

    @staticmethod
    def _parse(resp: Any) -> Decision:
        dec = Decision()
        try:
            msg = resp.choices[0].message
        except (AttributeError, IndexError, TypeError):
            return dec
        dec.usage = getattr(resp, "usage", None)
        dec.model = str(getattr(resp, "model", "") or "")
        dec.text = _cut(getattr(msg, "content", "") or "", 400)
        calls = list(getattr(msg, "tool_calls", None) or [])
        if not calls:
            return dec
        dec.extra_calls = len(calls) - 1
        fn = calls[0].function
        dec.name = str(getattr(fn, "name", "") or "")
        raw = getattr(fn, "arguments", "") or "{}"
        try:
            args = raw if isinstance(raw, dict) else json.loads(raw)
            if not isinstance(args, dict):
                raise ValueError("not an object")
        except (TypeError, ValueError):
            dec.bad_args = True
            return dec
        clean, dec.intent, dec.depth, dec.para = play_tools.split_args(args)
        dec.intent = _cut(dec.intent, INTENT_MAX)
        dec.args = clean
        return dec

    # ---------------------------------------------------------- act
    def _act(self, dec: Decision, frame: Any, *, last: bool = False) -> tuple[str, Why | None]:
        name = dec.name
        extra = f" Birden çok el çağrısı vardı; yalnız ilki ({name}) çalıştı." if dec.extra_calls else ""
        if not name:
            return self._fused_text("el_yok", {}, "El çağrılmadı: yalnız metin döndü; girdi gönderilmedi."
                                    + (f" Metin: «{dec.text}»" if dec.text else "")), None
        if dec.bad_args:
            return f"{name} çağrısının argümanları okunamadı; hiçbir şey yapılmadı.", None
        if name not in play_tools.NAMES:
            return f"Bilinmeyen el: {_cut(name, 40)}; hiçbir şey yapılmadı.", None
        if last and name not in LAST_CALL_HANDS:
            return f"Bu son çağrıydı; {name} çalıştırılmadı.", None
        if name == "birak":
            reason = _cut(dec.args.get("neden"), INTENT_MAX)
            return "Oturum bırakıldı.", Why("birak", f"kendisi bıraktı: {reason}" if reason else "kendisi bıraktı")
        if name == "bak":
            return self._hand_bak(dec.args), None
        if name == "bekle":
            return self._hand_bekle(dec.args) + extra, None
        if name == "oyun_notu":
            return self._hand_not(dec.args), None
        if name == "soyle":
            return self._hand_soyle(dec.args), None
        return self._hand_input(dec, frame) + extra, None

    def _fused_text(self, name: str, args: dict, text: str) -> str:
        from core.brain_util import fused_call

        return fused_call(self.fuse, name, args, lambda: text)

    def _hand_input(self, dec: Decision, frame: Any) -> str:
        """The four input hands: positions are converted to desktop pixels BEFORE the gate sees them; the call goes through
        the brain's gated executor (red-line gate, K17, kill switch) inside the loop fuse, holding HAND for this one step.
        Her intent line rides along as `_gerekce`: the gate hands it to the judge as HER reason, which is not authority
        (judge prompt: compared with Eray's request, same strictness); the executor strips it before the hand."""
        from core.brain_util import fused_call

        d = self.d
        game = d.protected(True)
        if game:
            from perception import anticheat

            return anticheat.refusal_line(game)
        if dec.para is not False and play_tools.confirming(dec.name, dec.args):
            return self._fused_text(dec.name, dec.args, "YAPILMADI — para_yuzeyi " + ("true verdin" if dec.para else "vermedin")
                                    + f"; {dec.name} çağrısı tık, yazı, input_sequence ya da Enter/Space içeriyor ve gönderilmedi "
                                    "(Esc, yön tuşları, fare hareketi ve kaydırma gider).")
        args = dict(dec.args)
        if uses_frame_coords(dec.name, args):
            if not isinstance(frame, fr.Frame):
                return "Bu adımda kare yok; kare koordinatlı girdi gönderilmedi."
            args = play_tools.to_desktop_args(dec.name, args, frame)
        args["window"] = f"0x{self.hwnd:X}"
        if dec.intent:
            args["_gerekce"] = dec.intent
        try:
            with d.hold(self.mid) as grant:
                if not getattr(grant, "ok", True):
                    return f"YAPILMADI — {getattr(grant, 'note', '') or 'ekran ve klavye şu an başka işte'}; girdi gönderilmedi."
                try:
                    return fused_call(self.fuse, dec.name, args, lambda: d.execute(dec.name, args, self.niyet))
                except Exception as exc:  # noqa: BLE001 — a tool failure is a fact, never a crash
                    _swallowed()
                    return f"Araç hatası ({type(exc).__name__}): {str(exc)[:160]}"
        except Exception as exc:  # noqa: BLE001
            _swallowed()
            return f"Girdi eli hazırlanamadı ({type(exc).__name__}); girdi gönderilmedi."

    def _hand_bak(self, args: dict) -> str:
        box = args.get("bolge")
        if not (isinstance(box, (list, tuple)) and len(box) == 4):
            return "Bölge verilmedi; her adımda taze kare zaten alınır."
        try:
            self._bak_box = [float(v) for v in box]
        except (TypeError, ValueError):
            return "Bölge [x, y, genişlik, yükseklik] olarak okunamadı; bir şey ayarlanmadı."
        return f"Sonraki karede {[int(v) for v in self._bak_box]} bölgesi kendi çözünürlüğünde gösterilecek."

    def _hand_bekle(self, args: dict) -> str:
        """Waits without sending input; ends early when the screen changes above its own recent motion (sensing, not a clock)."""
        d = self.d
        try:
            asked = float(args.get("sn"))
        except (TypeError, ValueError):
            return "Bekleme süresi okunamadı; beklenmedi."
        cap = float(d.cfg("play.max_wait_sec"))
        want = max(0.0, min(asked, cap))
        note = f" İstenen {asked:g} sn, üst sınır {cap:g} sn." if asked > cap else ""
        from perception import screen_delta

        still = float(d.cfg("hands.screen_still_frac"))
        t0 = d.clock()
        base = d.snap(self.monitor)
        moving, woke = False, None
        if base is not None and want > 2 * WAIT_TICK_SEC:
            if d.sleep(WAIT_TICK_SEC):
                return self._wait_fact(t0, asked, "iptal edildi", note)
            second = d.snap(self.monitor)
            pre = screen_delta.delta(base, second) if second is not None else None
            moving = pre is not None and pre >= still
        while True:
            left = want - (d.clock() - t0)
            if left <= 0:
                break
            if d.sleep(min(WAIT_TICK_SEC, left)):
                return self._wait_fact(t0, asked, "iptal edildi", note)
            why = self._hard_stop(False)
            if why is not None and why.code != "cancel":
                return self._wait_fact(t0, asked, f"bekleme bitti: {why.text}", note)
            if base is not None and not moving:
                cur = d.snap(self.monitor)
                dl = screen_delta.delta(base, cur) if cur is not None else None
                if dl is not None and dl >= still:
                    woke = dl
                    break
        if woke is not None:
            extra = f"ekran değişti ({_pct(woke)}); erken bitti"
        elif moving:
            extra = "ekran zaten hareketliydi; değişim erken bitirmedi"
        elif base is None:
            extra = "ekran okunamadı; tam süre bekledi"
        else:
            extra = "ekranda belirgin değişim olmadı"
        return self._wait_fact(t0, asked, extra, note)

    def _wait_fact(self, t0: float, asked: float, extra: str, note: str) -> str:
        return f"Bekleme: {max(0.0, self.d.clock() - t0):.1f} sn (istenen {asked:g}); {extra}.{note}"

    def _hand_not(self, args: dict) -> str:
        eylem = str(args.get("eylem") or "").strip().lower()
        if eylem == "oku":
            text = play_notes.read_full(self.notes_key)
            if text is None:
                return "Bu oyun için notun yok; okunacak sayfa yok."
            self._carry.append("Okuduğun not sayfası (tamamı):\n" + text)
            return f"Not sayfası okundu ({len(text)} karakter); sonraki adımın olgularında tamamı var."
        return play_notes.write(self.notes_key, str(args.get("baslik") or ""), str(args.get("metin") or ""), eylem)

    def _hand_soyle(self, args: dict) -> str:
        text = str(args.get("metin") or "").strip()
        if not text:
            return "Söylenecek metin boştu; bir şey söylenmedi."
        try:
            spoken, reason = self.d.say(text)
        except Exception as exc:  # noqa: BLE001
            _swallowed()
            return f"Söylenemedi ({type(exc).__name__})."
        return "Söylendi." if spoken else f"Söylenmedi: {reason or 'ses kapısından geçmedi'}."

    # ---------------------------------------------------------- end
    def _judge_delta(self) -> float:
        """What the judge's own calls cost since the last read (it is a separate purpose in the ledger)."""
        try:
            now = float(self.d.judge_usd())
        except Exception:  # noqa: BLE001 — unreadable ledger: no judge number this step
            _swallowed()
            return 0.0
        delta = max(0.0, now - self._judge_prev) if self._judge_prev is not None else 0.0   # first read = the baseline
        self._judge_prev = now
        self.judge_usd_total += delta
        self.cost += delta
        return delta

    def _closing(self, why: Why) -> Why:
        """Her last call (design s.2 "Learn"): for ends the code knows in advance she is told it is the last and may write a
        note, say something or end. One call, no input hand; kill switch / Esc / a stop she asked for get none."""
        if why.code not in LAST_CALL_CODES:
            return why
        self._win = None   # no fresh look: nothing to say about the window
        try:
            frame = "Kare alınmadı: oturum bitiyor."
            msgs, _facts = self._build(frame, [], last=True, why=why)
            defs = [t for t in play_tools.tool_defs() if t["function"]["name"] in LAST_CALL_HANDS]
            dec, _err = self._decide(msgs, defs)
            if dec is not None and dec.name:
                self.steps += 1
                result, _end = self._act(dec, frame, last=True)
                self.history.append({"n": self.steps, "intent": dec.intent, "hand": dec.name, "args": dec.args,
                                     "result": result})
                self._log_step(self.steps, frame, [], dec, result, 0.0, 0.0, 0.0, 0.0, 0.0, last=True)
        except Exception:  # noqa: BLE001 — the end happens whatever the closing call does
            _swallowed()
        return why

    def _finish(self, why: Why) -> None:
        d = self.d
        self.ended = why
        self.state = "bitti"
        try:
            d.release_all()
        except Exception:  # noqa: BLE001
            _swallowed()
        try:
            d.drop_hand(self.mid)
        except Exception:  # noqa: BLE001
            _swallowed()
        rec = {"id": self.sid, "title": self.title, "exe": self.exe, "code": why.code, "why": why.text,
               "steps": self.steps, "minutes": round(self.minutes(), 1), "cost_usd": round(self.cost, 3),
               "decide_usd": round(self.decide_usd, 4), "judge_usd": round(self.judge_usd_total, 4),
               "collisions": self.collisions, "ended_wall": d.wall()}
        self._log({"kind": "end", **rec})
        text = (f"Oyun oturumu bitti: {why.text}; {rec['minutes']} dk, {rec['steps']} adım, harcama ≈ ${rec['cost_usd']:.2f}"
                f" (karar ${rec['decide_usd']:.2f}, yargıç ${rec['judge_usd']:.2f}).")
        rec["text"] = text
        try:
            if why.code not in ("stop", "cancel"):   # a stop she asked for already told her in its own result
                d.news(text)
        except Exception:  # noqa: BLE001
            _swallowed()
        if self.on_end is not None:
            try:
                self.on_end(rec)
            except Exception:  # noqa: BLE001
                _swallowed()

    # ---------------------------------------------------------- log
    def _log(self, row: dict) -> None:
        try:
            self.d.log_dir.mkdir(parents=True, exist_ok=True)
            with open(self.d.log_dir / f"{self.sid}.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": round(self.d.wall(), 3), **row}, ensure_ascii=False, default=str) + "\n")
        except OSError:
            _swallowed()

    def _log_step(self, n: int, frame: Any, facts: list, dec: Decision, result: str, t_cap: float, t_dec: float,
                  t_act: float, total: float, judge_delta: float, last: bool = False) -> None:
        u = dec.usage
        self._log({
            "kind": "closing" if last else "step", "n": n, "capture_s": round(t_cap, 2), "decide_s": round(t_dec, 2),
            "act_s": round(t_act, 2), "step_s": round(total, 2),
            "tokens": {"in": _num(u, "prompt_tokens"), "out": _num(u, "completion_tokens"),
                       "cache_read": _num(u, "prompt_cache_hit_tokens"),
                       "cache_write": _num(u, "cache_write_5m_tokens") + _num(u, "cache_write_1h_tokens")},
            "decide_usd": round(usage_cost(u, self.d.price(dec.model or "claude-sonnet-5-5")), 5),
            "judge_usd": round(judge_delta, 5), "session_usd": round(self.cost, 4),
            "frame": f"{frame.width}x{frame.height}" if isinstance(frame, fr.Frame) else _cut(frame, 120),
            "effort": self._level, "depth": self.depth, "depth_set": self._depth_set,
            "win_delta": round(self._win[0], 4) if self._win else None, "boxes": self._win[1] if self._win else None,
            "keys": keys_reading(result),
            "intent": dec.intent, "hand": dec.name, "args": dec.args, "result": _cut(result, RESULT_LOG_MAX),
            "his_hands": dict(self._hands_counts), "state": self.state})
        self._save_frame(frame, n)

    def _save_frame(self, frame: Any, n: int) -> None:
        folder = self.d.frames_dir
        if folder is None or not isinstance(frame, fr.Frame):
            return
        try:
            folder = Path(folder)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{self.sid}_{n:04d}.jpg").write_bytes(frame.jpeg)
            old = sorted(folder.glob("*.jpg"), key=lambda p: p.stat().st_mtime)[:-FRAMES_KEEP]
            for p in old:
                p.unlink()
        except OSError:
            _swallowed()


__all__ = ["PlaySession", "Deps", "Why", "Decision", "real_deps", "usage_cost", "uses_frame_coords"]
