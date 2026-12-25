"""Steering during a long foreground task on the real `run_text_mode` path.

Two offline scenarios with the same synthetic Turkish transcript / mocked model and OS boundary:
- unrelated chat while call #1 is in flight -> task stays alive, both read_file calls dispatch once, ordered;
- addressed cancel while call #1 is in flight -> call #1 completes once, call #2 is suppressed before dispatch.

An independent test-owned JSONL ledger records every mocked OS-boundary entry/return. The observer on the real
`effect_verify.note_skipped` records the cancellation-to-future-dispatch suppression point; no timing threshold is
asserted, only monotonic ordering, and observed milliseconds are reported.

Both scenarios also inspect the worker's real `anlam_box["voice_hold"]` (the `SpeechHold` kept in the box passed to
`Jarvis.ask`): inside `_understand_interruption`, before the act is classified, a separate waiter thread blocks on
`SpeechHold.wait` while `_clear` is unset, and after the interruption is handled the hold is released (the waiter
returns, before the live chat reply in the chat scenario).
"""
import builtins
import importlib.util
import json
import os
import queue
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="task_steering_ledger_"))
for _k, _n in (("JARVIS_LOG_DIR", "logs"), ("JARVIS_COMMITMENTS_FILE", "commitments.json"),
               ("JARVIS_RAPPORT_FILE", "rapport.json"), ("JARVIS_MOVED_PATHS_FILE", "moved_paths.json"),
               ("JARVIS_LUCY_STATE_FILE", "lucy_state.json"), ("JARVIS_WILL_FILE", "will.json")):
    os.environ.setdefault(_k, str(TMP / _n))

import config.settings  # noqa: E402,F401 — loads .env; credentials are stripped below
for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:
    os.environ.pop(_k, None)
for _k, _n in (("JARVIS_LOG_DIR", "logs"), ("JARVIS_COMMITMENTS_FILE", "commitments.json"),
               ("JARVIS_RAPPORT_FILE", "rapport.json"), ("JARVIS_MOVED_PATHS_FILE", "moved_paths.json"),
               ("JARVIS_LUCY_STATE_FILE", "lucy_state.json"), ("JARVIS_WILL_FILE", "will.json")):
    os.environ[_k] = str(TMP / _n)   # pinned after .env: never touch real data/

from core import agent_events as _E  # noqa: E402
from soul import mood as _mood  # noqa: E402

_mood.MOOD_PATH = TMP / "mood.json"
_mood._STATE = None
_mood._STATE_PATH = None
REAL_EMIT = _E.emit
PASS = 0

TASK = "Şu iki dosyayı sırayla oku: birinci.txt ve ikinci.txt."
CHAT = "Bu arada bugün keyfin nasıl?"
CANCEL = "Dur şimdilik, yeter."


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _lane_mod():
    spec = importlib.util.spec_from_file_location("_lane_steering", ROOT / "tests" / "understanding_lane_test.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


M = _lane_mod()


class _Msg:
    def __init__(self, content="", calls=None):
        self.content, self.tool_calls = content, calls

    def model_dump(self, exclude_none=True):
        return {"role": "assistant", "content": self.content, "tool_calls": [
            {"id": c.id, "type": "function",
             "function": {"name": c.function.name, "arguments": c.function.arguments}}
            for c in self.tool_calls]}


def _call(i, path):
    return SimpleNamespace(id=f"c{i}", function=SimpleNamespace(
        name="read_file", arguments=json.dumps({"path": path})))


def _run(kind):
    from core import brain as B
    from core.mind import commitments as C, pending as P
    from core.turn import addenda as AD, effect_verify as EV, interruption as I, lane as L
    from core.turn.voice_draft import SpeechHold
    from mind import dialog_loop as D

    L._TURN.state = None
    L._OWNERS.clear()
    L._COMPOSED.clear()
    C.reset_for_tests(str(TMP / f"commitments_{kind}.json"))
    P.reset_for_tests()
    AD.reset_for_tests()
    I.APPLIED.update(text="", at=0.0, done=[], keys=[])
    j = M._fake_jarvis(lambda *a, **k: "", [])
    model_calls = []

    def create(**kw):
        model_calls.append(kw)
        if len(model_calls) == 1:
            return SimpleNamespace(choices=[SimpleNamespace(message=_Msg(
                calls=[_call(1, "birinci.txt"), _call(2, "ikinci.txt")]))])
        return SimpleNamespace(choices=[SimpleNamespace(message=_Msg("İkisi de hazır."))])

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._needs_approval = lambda name, args: True   # force the deterministic sequential chain branch
    chat_handled = threading.Event()
    live = []

    def status_reply(said, status, anlam_box=None):
        live.append(said)
        h = (cap.get("worker_anlam_box") or {}).get("voice_hold")
        cap["hold_clear_at_status_reply"] = bool(h is not None and h._clear.is_set())
        chat_handled.set()
        return "İki dosyayı da okuyorum, iş sürüyor."

    j.quick_status_reply = status_reply
    ledger_path = TMP / f"effects_{kind}.jsonl"
    effect_lock = threading.Lock()

    def record(action, path, **extra):
        rec = {"t": time.perf_counter(), "action": action, "path": path, "pid": os.getpid(), **extra}
        with effect_lock:
            with open(ledger_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    first_entered, release_first, first_done = threading.Event(), threading.Event(), threading.Event()
    second_dispatched = threading.Event()
    gate_release_at = [0.0]

    def tool(name, args, question="", on_approval=None):
        path = str((args or {}).get("path", ""))
        record("start", path, tool=name)
        if path == "birinci.txt":
            first_entered.set()
            waited = release_first.wait(15)
            record("done", path, waited=waited)
            first_done.set()
            return "birinci.txt okundu: birinci not."
        record("done", path)
        if path == "ikinci.txt":
            second_dispatched.set()
        return f"{path} okundu: ikinci not."

    j._execute_tool = tool
    cap = {}

    def ask(msg, *a, **k):
        cap.setdefault("cancel", k.get("cancel_event") or threading.Event())
        cap.setdefault("worker", threading.current_thread())
        cap.setdefault("worker_anlam_box", k.get("anlam_box"))
        try:
            return B.Jarvis.ask(j, msg, *a, **k)
        finally:
            cap["t_worker_done"] = time.perf_counter()
            cap["worker_done"].set()
            if cap.get("prompts", 0) >= 2:
                cap["ready_for_exit"].set()

    j.ask = ask
    cap["worker_done"], cap["ready_for_exit"] = threading.Event(), threading.Event()
    cap["hold_blocked_during_understanding"] = []
    cap["hold_wait_blocked_during_understanding"] = []

    def worker_hold():
        return (cap.get("worker_anlam_box") or {}).get("voice_hold")

    heard, skipped = [], []
    orig_skip = EV.note_skipped

    def skip_obs(name, args, reason):
        if reason in ("cancel", "stale"):
            skipped.append({"t": time.perf_counter(), "name": name, "args": args, "reason": reason})
        return orig_skip(name, args, reason)

    def start_und(text, hints=None, running=None, *, typed=False):
        if text == TASK:
            assert typed, "the keyboard task must reach understanding as text"
        heard.append(text)
        if text != TASK:
            # Runs inside _understand_interruption, before decide_interruption classifies the act:
            # prove the real worker box's SpeechHold blocks a speculative draft waiter right now.
            h = worker_hold()
            cap["hold_present"] = h is not None
            cap["hold_is_speech_hold"] = isinstance(h, SpeechHold) if h is not None else False
            if h is not None:
                cap["hold_blocked_during_understanding"].append(not h._clear.is_set())
                done, entered = threading.Event(), threading.Event()
                cap["hold_wait_done"], cap["hold_wait_entered"] = done, entered

                def _hold_waiter():
                    entered.set()
                    cap["hold_wait_result"] = h.wait(cap.get("cancel"))
                    done.set()

                wt = threading.Thread(target=_hold_waiter, daemon=True)
                cap["hold_waiter"] = wt
                wt.start()
                entered.wait(2)
                cap["hold_wait_blocked_during_understanding"].append(
                    not done.is_set() and not h._clear.is_set())
            else:
                cap["hold_blocked_during_understanding"].append(False)
                cap["hold_wait_blocked_during_understanding"].append(False)
        if text == TASK:
            anlam = M.A(hedefler=[M.H("dosya", "oku", "birinci.txt"), M.H("dosya", "oku", "ikinci.txt")])
        elif text == CHAT:
            anlam = M.A(anlam="sohbet etmek istiyor", cevap_gerekir=True)
        else:
            anlam = M.A(anlam="işi durdurmasını istiyor", durum_degisikligi=[{"tur": "durdur"}])
        b = {"ev": threading.Event(), "anlam": anlam, "applied": [], "gorev_cevabi": []}
        b["ev"].set()
        return b

    class FakeListener:
        def __init__(self, **k):
            pass

        def calibrate(self):
            pass

        def stop(self):
            pass

        def listen_once(self, timeout=None, abort_event=None, wake_event=None, **k):
            st = time.monotonic()
            while True:
                if (abort_event is not None and abort_event.is_set()) or \
                        (wake_event is not None and wake_event.is_set()):
                    return None
                if timeout is not None and time.monotonic() - st >= timeout:
                    return None
                time.sleep(0.02)

    class Tee:
        def __init__(self, real):
            self.real, self.text = real, []
            self.lock = threading.Lock()

        def write(self, s):
            with self.lock:
                self.text.append(s)
                if s == "ERAY > ":
                    cap["prompts"] = cap.get("prompts", 0) + 1
                    if cap["prompts"] >= 2 and cap["worker_done"].is_set():
                        cap["ready_for_exit"].set()
            return self.real.write(s)

        def flush(self):
            self.real.flush()

    stdin = queue.Queue()
    stdin.put(TASK)

    def fake_input(prompt=""):
        if prompt:
            raise EOFError   # no console approval prompt: OS boundary is mocked
        try:
            item = stdin.get(timeout=25)
        except queue.Empty:
            raise EOFError from None
        if item == "__eof__":
            raise EOFError
        return item

    def watcher():
        if kind != "cancel":
            return
        deadline, ev = time.monotonic() + 15, None
        while time.monotonic() < deadline and ev is None:
            ev = cap.get("cancel")
            if ev is None:
                time.sleep(0.01)
        got = bool(ev is not None and ev.wait(15))
        cap["cancel_seen"] = got
        if got:
            cap["t_cancel"] = time.perf_counter()
            release_first.set()
            gate_release_at[0] = time.perf_counter()

    def feeder():
        try:
            if not first_entered.wait(15):
                raise AssertionError("ilk araç çağrısı başlamadı")
            stdin.put(CHAT if kind == "chat" else CANCEL)
            if kind == "chat":
                check(chat_handled.wait(15), "sohbet sırasında canlı durum yolu çalıştı")
                check(not cap["cancel"].is_set(), "alakasız sohbet işi iptal etmedi")
                release_first.set()
                gate_release_at[0] = time.perf_counter()
            else:
                check(release_first.wait(15), "iptal sonrası ilk çağrı serbest kaldı")
            check(cap["ready_for_exit"].wait(20), "ikinci ERAY istemi görünür oldu")
            stdin.put("exit")
            stdin.put("__eof__")
        except BaseException as exc:   # noqa: BLE001
            stdin.put("exit")
            stdin.put("__eof__")
            cap["feeder_error"] = exc

    old_input, old_out = builtins.input, sys.stdout
    builtins.input = fake_input
    sys.stdout = tee = Tee(old_out)
    gate = threading.Timer(30, lambda: (release_first.set(), stdin.put("exit"), stdin.put("__eof__")))
    gate.daemon = True
    gate.start()
    feeder_thread = threading.Thread(target=feeder, daemon=True)
    watcher_thread = threading.Thread(target=watcher, daemon=True)
    try:
        with patch.dict(sys.modules, {"server": SimpleNamespace()}), \
                patch.object(D, "JarvisListener", FakeListener), \
                patch.object(D, "_ensure_background_watchers"), \
                patch.object(D, "_drain_bg_events"), \
                patch("mind.turn_control._start_understanding", side_effect=start_und), \
                patch.object(EV, "note_skipped", side_effect=skip_obs):
            watcher_thread.start()
            feeder_thread.start()

            def run():
                with patch("core.agent_events.emit", REAL_EMIT):
                    D.run_text_mode(j)

            M._patched(run)
    finally:
        gate.cancel()
        release_first.set()
        stdin.put("exit")
        stdin.put("__eof__")
        builtins.input, sys.stdout = old_input, old_out
        feeder_thread.join(5)
        watcher_thread.join(5)
        if "worker" in cap:
            cap["worker"].join(5)
        if cap.get("hold_waiter") is not None:
            cap["hold_wait_done"].wait(2)
            cap["hold_waiter"].join(2)
    check("feeder_error" not in cap, f"senaryo akışı tamamlandı: {cap.get('feeder_error')}")
    rows = [json.loads(x) for x in ledger_path.read_text(encoding="utf-8").splitlines() if x.strip()]
    h_end = (cap.get("worker_anlam_box") or {}).get("voice_hold")
    return {"cap": cap, "heard": heard, "skipped": skipped, "rows": rows, "calls": len(model_calls),
            "items": list(C._ITEMS), "out": "".join(tee.text), "live": live, "effect_file": str(ledger_path),
            "gate_release": gate_release_at[0], "first_done": first_done.is_set(),
            "second_dispatched": second_dispatched.is_set(),
            "hold_clear_at_end": bool(h_end is not None and h_end._clear.is_set()),
            "hold_waiter_done": bool(cap.get("hold_wait_done") and cap["hold_wait_done"].is_set()),
            "hold_wait_result": cap.get("hold_wait_result")}


def main():
    chat = _run("chat")
    check(chat["heard"] == [TASK, CHAT], "sohbet: istek + tek alakasız sohbet anlamlandı")
    check(chat["cap"]["worker"].is_alive() is False and not chat["cap"]["cancel"].is_set(),
          "sohbet: işçi normal kapandı, iptal bayrağı kapalı")
    check(len(chat["items"]) == 1 and chat["items"][0]["status"] == "yapıldı",
          "sohbet: görev defterde yapıldı kapandı")
    check([(r["path"], r["action"]) for r in chat["rows"]] ==
          [("birinci.txt", "start"), ("birinci.txt", "done"), ("ikinci.txt", "start"), ("ikinci.txt", "done")],
          "sohbet: iki okuma da sırayla birer kez, birinci tamamlanınca ikinci")
    check(chat["first_done"] and chat["second_dispatched"] and len(chat["live"]) == 1,
          "sohbet: ilk çağrı tamamlandı, ikinci dağıtıldı, canlı durum bir kez verildi")
    check(chat["calls"] == 2 and not chat["skipped"], "sohbet: iki model turu, iptal atlaması yok")
    check(chat["cap"].get("hold_present") and chat["cap"].get("hold_is_speech_hold")
          and chat["cap"]["hold_blocked_during_understanding"] == [True]
          and chat["cap"]["hold_wait_blocked_during_understanding"] == [True],
          "sohbet: _understand_interruption sırasında (sınıflandırmadan önce) işçinin gerçek voice_hold'u bloke")
    check(chat["cap"].get("hold_clear_at_status_reply") and chat["hold_clear_at_end"]
          and chat["hold_waiter_done"] and chat["hold_wait_result"] is True,
          "sohbet: voice_hold canlı durum cevabından önce ve sonunda serbest bırakıldı")
    check("LUCY (CANLI DURUM) > İki dosyayı da okuyorum, iş sürüyor." in chat["out"]
          and "İkisi de hazır." in chat["out"] and "Görev durduruldu" not in chat["out"],
          "sohbet: canlı durum ve nihai cevap basıldı, durdurma bildirimi yok")

    cancel = _run("cancel")
    check(cancel["heard"] == [TASK, CANCEL], "iptal: istek + tek adresli durdurma anlamlandı")
    check(cancel["cap"].get("cancel_seen") and cancel["cap"]["cancel"].is_set(),
          "iptal: gerçek iptal bayrağı gözlendi ve işçiye ulaştı")
    check(len(cancel["items"]) == 1 and cancel["items"][0]["status"] == "durduruldu"
          and cancel["items"][0].get("neden") == f"Eray durdurdu: «{CANCEL}»",
          "iptal: görev defterde dürüst nedenle durduruldu")
    check([(r["path"], r["action"]) for r in cancel["rows"]] ==
          [("birinci.txt", "start"), ("birinci.txt", "done")] and cancel["first_done"],
          "iptal: uçuştaki ilk çağrı tam bir kez başladı ve bitti; ikinci hiç başlamadı")
    check(not cancel["second_dispatched"] and cancel["calls"] == 1,
          "iptal: ikinci dağıtım ve ikinci model turu yok")
    check(len(cancel["skipped"]) == 1 and cancel["skipped"][0]["name"] == "read_file"
          and "ikinci.txt" in json.dumps(cancel["skipped"][0]["args"], ensure_ascii=False),
          "iptal: gerçek effect_verify iptal atlaması ikinci okuma için kaydedildi")
    check("Görev durduruldu." in cancel["out"] and "İkisi de hazır." not in cancel["out"],
          "iptal: durdurma bildirimi var, nihai cevap basılmadı")
    check(cancel["cap"].get("hold_present") and cancel["cap"].get("hold_is_speech_hold")
          and cancel["cap"]["hold_blocked_during_understanding"] == [True]
          and cancel["cap"]["hold_wait_blocked_during_understanding"] == [True],
          "iptal: _understand_interruption sırasında (sınıflandırmadan önce) işçinin gerçek voice_hold'u bloke")
    check(cancel["hold_clear_at_end"] and cancel["hold_waiter_done"]
          and cancel["hold_wait_result"] is False,
          "iptal: voice_hold iş durunca serbest kaldı, bekleyen taslak false döndü")
    t_sup = cancel["skipped"][0]["t"]
    t_cancel, t_gate, t_done = cancel["cap"]["t_cancel"], cancel["gate_release"], cancel["cap"]["t_worker_done"]
    check(t_cancel <= t_gate <= t_sup <= t_done, "iptal: zaman çizgisi monotonik")
    ms = lambda a, b: round((b - a) * 1000, 3)
    print(f"[ledger] {cancel['effect_file']} entries={len(cancel['rows'])} "
          f"chat_entries={len(chat['rows'])}")
    print(f"[timing] cancel->future-dispatch suppression: {ms(t_cancel, t_sup)} ms "
          f"(test cancel_event wake -> real note_skipped('{cancel['skipped'][0]['reason']}') before call #2 dispatch); "
          f"gate-release->suppression: {ms(t_gate, t_sup)} ms; "
          f"cancel->worker-done: {ms(t_cancel, t_done)} ms; gate-release->worker-done: {ms(t_gate, t_done)} ms")
    print(f"task_steering_effect_ledger_test: {PASS} checks OK")


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
