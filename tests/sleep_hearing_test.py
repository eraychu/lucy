"""Idle sleep understands a sentence without her name; asked-for sleep stays name-only; the end-of-speech wait is a setting
(2026-12-13, hearing scout). Real `run_voice_mode` with a fake listener / speaker / understanding (no network, no mic).

- `ses.uyku_anlama` ON: after IDLE sleep a nameless sentence goes to the understanding with one context fact (`dinleme`);
  for her -> she wakes and the turn runs; for someone else / not understood -> she stays asleep.
- Sleep Eray asked for (page button) and the flag OFF: the sentence is dropped as before (one countable log line, no text).
- `ses.sessizlik_sn` reaches both main `listen_once` calls (default 0.65 s).
"""
import io
import json
import os
import queue
import sys
import tempfile
import time
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="sleep_hearing_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")

import config.settings  # noqa: E402,F401 — loads .env with override; keys are cleared AFTER

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
for _k in ("JARVIS_SES_UYKU_ANLAMA", "JARVIS_SES_SESSIZLIK_SN"):
    os.environ.pop(_k, None)

from soul import mood as _mood  # noqa: E402

_mood.MOOD_PATH = TMP / "mood.json"
_mood._STATE = None
_mood._STATE_PATH = None

PASS = 0
SENT = "bu sahne çok iyiydi"
SENT2 = "yarın görüşürüz abi"
SENT3 = "şimdi ne olacak sence"
HI = "merhaba nasılsın"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def A(**over):
    from core.understanding.schema import parse

    base = {"kime": "lucy", "anlam": "Eray bir şey söylüyor", "guven": 0.9, "cevap_gerekir": True,
            "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}
    base.update(over)
    a = parse(json.dumps(base, ensure_ascii=False))
    assert a is not None, f"invalid test understanding: {over}"
    return a


class _Speaker:
    provider = "fish"

    def __init__(self, *a, **k):
        self.user_speaking_fn = None

    def is_speaking(self):
        return False

    def stop(self):
        pass

    def start_stream(self, **kw):
        return True

    def push_stream(self, s):
        pass

    def end_stream(self):
        pass

    def stream_completed(self):
        return True

    def speak(self, *a, **k):
        pass

    def get_last_interrupt(self):
        return None

    def clear_last_interrupt(self):
        pass

    def resume_interrupted(self):
        return False

    def close(self):
        pass


class _Clock:
    """`time` as the loop sees it: real, plus an offset the fake listener advances (an idle poll that took minutes)."""
    off = 0.0

    def __getattr__(self, name):
        return getattr(time, name)

    def monotonic(self):
        return time.monotonic() + self.off


def _stub_module(name, **attrs):
    import importlib

    stub = SimpleNamespace(**attrs)
    out = [patch.dict(sys.modules, {name: stub})]
    parent, _, child = name.rpartition(".")
    if parent:
        out.append(patch.object(importlib.import_module(parent), child, stub, create=True))
    return out


def _run(script, meanings, video=False, env=None):
    """Real `run_voice_mode`. `script`: items for the main listening, in order: a string (a heard sentence), ("idle", sec)
    (a quiet poll after which `sec` seconds have passed) or a callable (run, then a quiet poll). Ends with Ctrl+C.
    Returns (stdout, understood calls [(text, hints)], brain asks, listen kwargs)."""
    from core import listening
    from mind import dialog_loop as D

    listening.reset_for_tests()
    items = list(script)
    clock = _Clock()
    calls, asks, listens = [], [], []

    class _Listener:
        last_confidence = None
        last_hearing_hint = None

        def __init__(self, *a, **k):
            pass

        def calibrate(self):
            pass

        def stop(self):
            pass

        def is_user_speaking(self):
            return False

        def listen_once(self, timeout=None, abort_event=None, wake_event=None, **k):
            if abort_event is not None:
                return None
            listens.append(dict(k))
            if not items:
                raise KeyboardInterrupt
            it = items.pop(0)
            if isinstance(it, tuple):
                clock.off += float(it[1])
                return None
            if callable(it):
                it()
                return None
            return it

    def understand(text, source="voice", hints=None):
        calls.append((text, dict(hints or {})))
        m = meanings.get(text)
        return m() if callable(m) else m

    def ask(text, *a, **kw):
        asks.append(text)
        on_lane = kw.get("on_lane")
        if on_lane is not None and on_lane("chat") is False:   # the brain asks the loop's gate, as the real one does
            return ""
        return "Tamam."

    jarvis = SimpleNamespace(ask=ask, quick_status_reply=lambda said, status, anlam_box=None: "", last_reply=lambda: "",
                             summarize_for_speech=lambda answer: answer, prefetch_memory=lambda t: None)
    out = io.StringIO()
    server = SimpleNamespace(remote_queue=queue.Queue(), set_source=lambda *a: None)
    with ExitStack() as st:
        for p in [patch.dict(sys.modules, {"server": server, "jarvis_bridge": SimpleNamespace(send_action=None)}),
                  patch.dict(os.environ, env or {}),
                  *_stub_module("core.screen_watcher", start_screen_watcher=lambda **k: None),
                  *_stub_module("core.inner_monologue", start=lambda *a, **k: None),
                  *_stub_module("perception.omni_watch", start=lambda **k: True),
                  *_stub_module("soul.safety_shield", start_global_killswitch=lambda **k: None,
                                reset_kill_switch=lambda: None),
                  patch("tools.video.is_listening", return_value=video),
                  patch.object(D, "time", clock),
                  patch.object(D, "_log_tts_mode"), patch.object(D, "_audio_mode", return_value=True),
                  patch.object(D, "JarvisSpeaker", _Speaker), patch.object(D, "JarvisListener", _Listener),
                  patch.object(D, "bind_worker_speaker"), patch.object(D, "_bind_watch_reactor"),
                  patch.object(D, "_drain_bg_events"), patch.object(D, "set_state"), patch.object(D, "set_chat_hold"),
                  patch.object(D, "set_floor"), patch.object(D, "send_chat"), patch.object(D, "speak_live_event"),
                  patch.object(D, "pop_remote_command", return_value=None), patch.object(D, "_say"),
                  patch("mind.turn_control._apply_feelings"), patch("mind.turn_control._apply_will"),
                  patch("mind.turn_control._note_acquaintance"),
                  patch("mind.turn_control.speak_live_event"), patch("mind.turn_control.send_chat"),
                  patch("mind.turn_control.set_chat_hold"), patch("mind.turn_control._say"),
                  patch("core.live_voice.generate_live_reaction", return_value=""),
                  patch("core.understanding.understand", side_effect=understand),
                  patch("core.mind.initiative.register"), patch("core.agent_events.subscribe"),
                  patch("core.agent_events.emit"), patch("core.agents.observer.attach"),
                  patch("core.metrics.begin_turn"), patch("core.metrics.attach_turn"),
                  patch("core.metrics.add_stage"), patch("core.metrics.end_turn", return_value="")]:
            st.enter_context(p)
        with redirect_stdout(out):
            D.run_voice_mode(jarvis)
    return out.getvalue(), calls, asks, listens


def _fresh():
    from core.understanding import overheard

    overheard.reset_for_tests()


# ------------------------------------------------------------------ pure helper

def route_table():
    from core.understanding import sleep_hearing as S

    check(S.asleep_route(True, S.SLEEP_IDLE, True) == "wake_name", "name -> wake by name (idle sleep)")
    check(S.asleep_route(True, S.SLEEP_REQUESTED, True) == "wake_name", "name -> wake by name (asked sleep)")
    check(S.asleep_route(True, S.SLEEP_IDLE, False) == "wake_name", "name -> wake by name (flag off)")
    check(S.asleep_route(False, S.SLEEP_IDLE, True) == "understand", "no name + idle sleep + flag on -> understand")
    check(S.asleep_route(False, S.SLEEP_REQUESTED, True) == "drop", "no name + asked sleep -> dropped")
    check(S.asleep_route(False, S.SLEEP_IDLE, False) == "drop", "flag off -> the old name-only rule")


def after_understanding_rules():
    from core.understanding import sleep_hearing as S

    check(S.after_understanding(None) == ("sleep", "anlasilamadi"), "no understanding -> stays asleep")
    check(S.after_understanding(A(kime="baska")) == ("sleep", "baska"), "for someone else -> stays asleep")
    check(S.after_understanding(A(kime="kendi")) == ("sleep", "baska"), "to himself -> stays asleep")
    from unittest.mock import patch as _patch
    from core.understanding import turn as _T
    with _patch.object(_T, "company", lambda: False):   # O1: awake, a mutter alone goes to her turn; asleep it never wakes her
        check(_T.decide_turn(A(kime="kendi")) == "cevap", "awake alone: a mutter is hers to answer or not")
        check(S.after_understanding(A(kime="kendi")) == ("sleep", "baska"), "asleep alone: a mutter does not wake her")
    check(S.after_understanding(A(kime="lucy")) == ("wake", "lucy"), "for her -> wakes")
    check(S.after_understanding(A(kime="belirsiz", guven=0.4))[0] == "wake",
          "unclear (below the confidence floor) -> the normal turn, her mind decides")
    check(S.after_understanding(A(kime="baska", guven=0.3))[0] == "wake",
          "someone else but unsure -> the normal turn (decide_turn's floor, not a new number)")


def fact_wording():
    from core.understanding import sleep_hearing as S

    f = S.dinleme_fact(60.0)["dinleme"]
    check("uyku" in f and "60 sn" in f and "adı geçmeden" in f and "Lucy en son" not in f and "Video" not in f,
          f"minimal fact: {f}")
    f = S.dinleme_fact(700.0, 400.0, True)["dinleme"]
    check("12 dk" in f and "Lucy en son 7 dk önce" in f and "Video dinleme açık" in f, f"full fact: {f}")


def fact_reaches_the_context_not_the_prompt():
    """The fact is a context field (hints merge), the prompt text and an ordinary context are untouched."""
    from core import understanding as U
    from core.understanding import context as C
    from core.understanding import sleep_hearing as S

    seen = []

    def fake_create(role, messages, **kw):
        seen.append(messages)
        raise RuntimeError("stop here")

    ctx = C.build(collectors={"recent": lambda: [], "modes": lambda: {}, "screen": lambda: "", "jobs": lambda: [],
                              "overheard": lambda: []})
    check("dinleme" not in ctx, "an ordinary context has no sleep fact")
    with patch("core.llm_gateway.create", side_effect=fake_create), patch.object(U, "_log"):
        U.understand(SENT, hints=S.dinleme_fact(200.0), pending=[], context=ctx)
    body = json.loads(seen[0][1]["content"])
    check("dinleme" in body["baglam"] and body["soz"] == SENT, "the fact is in the context the model reads")
    check(seen[0][0]["content"] == U.SYSTEM, "the system prompt is the unchanged constant")


# ------------------------------------------------------------------ loop

def idle_sleep_sentence_for_her_wakes():
    _fresh()
    out, calls, asks, _ = _run(
        [HI, ("idle", 700), SENT, SENT2],
        {HI: A(), SENT: A(), SENT2: A()}, video=True)
    check(asks == [HI, SENT, SENT2], f"the nameless sentence for her became a normal turn: {asks}")
    hint = dict(calls)[SENT].get("dinleme", "")
    check(hint and "uyku" in hint and "Lucy en son" in hint and "Video dinleme açık" in hint, f"the fact reached her: {hint}")
    check("dinleme" not in dict(calls)[HI] and "dinleme" not in dict(calls)[SENT2],
          "an awake sentence (before sleep, after waking) carries no sleep fact")
    check("[Uyku modu" in out and "[UYKU] adsız söz anlamaya gitti: boşta uyku, 4 kelime" in out
          and "[UYKU] adsız söz anlamayla uyandırdı" in out, f"countable lines: {out[-900:]}")
    check(SENT not in out.split("[UYKU] adsız söz anlamaya gitti")[1].split("\n")[0], "the sleep log line quotes no words")


def idle_sleep_sentence_for_someone_else_stays_asleep():
    _fresh()
    out, calls, asks, _ = _run(
        [("idle", 200), SENT, SENT2, "Lucy, saat kaç"],
        {SENT: A(kime="baska"), SENT2: A(kime="kendi"), "saat kaç": A()})
    check(asks == ["saat kaç"], f"no turn for words said to someone else; her name still wakes her: {asks}")
    check([c[0] for c in calls] == [SENT, SENT2, "saat kaç"], f"each sentence was understood: {calls}")
    check("dinleme" in calls[0][1] and "dinleme" in calls[1][1], "both nameless sentences carried the fact")
    check("3 dk" in calls[0][1]["dinleme"] and "3 dk" in calls[1][1]["dinleme"],
          "the quiet time is not reset by words that were not for her")
    check("dinleme" not in calls[2][1], "the name path is unchanged (no hint)")
    check(out.count("[UYKU] adsız söz Lucy'ye söylenmedi, uykuda kaldı") == 2 and out.count("[ANLAMA] Lucy'ye söylenmedi") == 2,
          f"two countable stay-asleep lines: {out}")
    check("[Uyandı] ERAY (SES) > Lucy, saat kaç" in out, "the name woke her")
    from core.understanding import overheard
    check(len(overheard.recent()) == 2, "the words are in overheard (she knows they were said)")


def not_understood_stays_asleep():
    _fresh()
    out, calls, asks, _ = _run([("idle", 200), SENT], {SENT: None})
    check(asks == [] and "[UYKU] adsız söz anlaşılamadı, uykuda kaldı" in out, f"no action on words nobody understood: {out}")


def filler_does_not_wake():
    _fresh()
    out, calls, asks, _ = _run([("idle", 200), "hmm", SENT], {SENT: A()})
    check(asks == [SENT] and out.count("anlamaya gitti") == 2, f"the filler went through the probe, did not wake: {asks} {out}")
    check([c[0] for c in calls] == [SENT], "the filler was never understood as a request")


def asked_sleep_is_name_only():
    from core import listening

    _fresh()
    out, calls, asks, _ = _run(
        [lambda: listening.request(True), SENT, "Lucy, saat kaç"], {"saat kaç": A()})
    check(asks == ["saat kaç"] and [c[0] for c in calls] == ["saat kaç"], f"nameless sentence never understood: {calls} {asks}")
    check("[UYKU] adsız söz atlandı: neden=istek, 4 kelime" in out and SENT not in out, f"countable, no words: {out}")


def flag_off_restores_the_name_rule():
    _fresh()
    out, calls, asks, _ = _run([("idle", 200), SENT, "Lucy, saat kaç"], {SENT: A(), "saat kaç": A()},
                               env={"JARVIS_SES_UYKU_ANLAMA": "0"})
    check(asks == ["saat kaç"] and [c[0] for c in calls] == ["saat kaç"], f"flag off: old behaviour: {calls} {asks}")
    check("[UYKU] adsız söz atlandı: neden=bayrak_kapali" in out and "anlamaya gitti" not in out, out)


def requested_sleep_by_understanding_is_name_only():
    """He said "uyu" (understood): the next nameless sentence is NOT understood, even after an earlier idle sleep."""
    _fresh()
    out, calls, asks, _ = _run(
        [HI, "uyu şimdi", SENT, "Lucy, saat kaç"],
        {HI: A(), "uyu şimdi": A(durum_degisikligi=[{"tur": "uyu"}]), "saat kaç": A()})
    check(SENT not in [c[0] for c in calls], f"a sleep he asked for never understands a nameless sentence: {calls}")
    check("[UYKU] adsız söz atlandı: neden=istek, 4 kelime" in out, out)
    check(asks[-1] == "saat kaç", f"her name still wakes her: {asks}")


# ------------------------------------------------------------------ the end-of-speech wait

def silence_setting():
    _fresh()
    _o, _c, _a, listens = _run([("idle", 200), SENT], {SENT: A(kime="baska")})
    sil = [k.get("silence_duration") for k in listens]
    check(len(sil) >= 3 and set(sil) == {0.65}, f"default 0.65 s on the awake and the asleep listen: {sil}")
    _o, _c, _a, listens = _run([("idle", 200), SENT], {SENT: A(kime="baska")}, env={"JARVIS_SES_SESSIZLIK_SN": "0.7"})
    check({k.get("silence_duration") for k in listens} == {0.7}, f"the setting is used: {listens}")
    _o, _c, _a, listens = _run([HI], {HI: A()}, env={"JARVIS_SES_SESSIZLIK_SN": "0"})
    check({k.get("silence_duration") for k in listens} == {0.3}, "a bad value cannot cut every word (floor 0.3 s)")


def main():
    route_table()
    after_understanding_rules()
    fact_wording()
    fact_reaches_the_context_not_the_prompt()
    idle_sleep_sentence_for_her_wakes()
    idle_sleep_sentence_for_someone_else_stays_asleep()
    not_understood_stays_asleep()
    filler_does_not_wake()
    asked_sleep_is_name_only()
    flag_off_restores_the_name_rule()
    requested_sleep_by_understanding_is_name_only()
    silence_setting()
    print(f"UYKU DUYMA TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
