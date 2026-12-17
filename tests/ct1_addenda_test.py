"""CT1 B5 (canlı test 1, 2026-11-20): araya giren ek söz koşan işi ÖLDÜRMEZ, işe eklenir; durdurma nedeni dürüst.

Kayıt (logs/system.log): 20:07:47 "Kuzu, şu anki ekran kartı fiyatlarını bir araştırır mısın?" (anlam henüz yok,
spekülatif) → 20:07:50 ARA "Not al sonra bunu." → "[LUCY] Mevcut iş bırakıldı" (araştırma öldü) → 20:08:37 "Araştırma
durdurulmuş — sen 'bekle' dediğinde kaldı" (uydurma neden; "bir saniye bekle" boştayken söylenmişti).
Model (ADR-049, Task 3 kararı "ekle"):
- Süren iş varken ek söz koşan turun EK KUTUSUNA girer (`core/turn/addenda.py`, kesilen kullanıcı turunun kimliğiyle);
  beyin her ajan turunun başında kutuyu okur. İş sürer; defterde işe eklenir (`commitments.extend`).
- Spekülatif turda (iş isteği ya da anlam henüz gelmedi) iki söz BİRLEŞİK yeni tur olur (yeniden anlaşılır); salt
  sohbette yeni söz kendi turunda.
- Beyin son cevabını verdikten sonra gelen ek kaybolmaz: sonraki tur olur.
- Yeni istekle/durdurmayla kesilen işin nedeni defterde yazılır ("neden: …"); uydurma "bekle" yok.
Ağ yok: anlam elle yazılmış JSON; beyin ve konuşmacı sahte.
"""
import importlib.util
import io
import json
import os
import queue
import sys
import tempfile
import threading
import time
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="ct1_addenda_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")

import config.settings  # noqa: E402,F401 — .env'i override=True ile yükler; anahtarlar SONRA temizlenir

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")   # .env'den SONRA: gerçek rapport'a dokunulmaz
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")

from core import agent_events as _E  # noqa: E402
from soul import mood as _mood  # noqa: E402

_mood.MOOD_PATH = TMP / "mood.json"   # gerçek data/mood.json'a dokunulmaz (diğer testlerdeki gibi)
_mood._STATE = None
_mood._STATE_PATH = None

REAL_EMIT = _E.emit   # ses döngüsü sahtesi emit'i susturur; doğrulanmış araç sonucu gerçek olayla yazılır
PASS = 0
ARASTIR = "Kuzu, şu anki ekran kartı fiyatlarını bir araştırır mısın?"
NOT_AL = "Not al sonra bunu."
BEKLE = "Kuzu, saati falan boşver. Bir saniye bekle şimdi tamam mı?"
BOSVER = "Onu boşver, YouTube'u aç."
SAAT = "Lucy bugün saat kaç?"
VIDEO = "Bir video açar mısın?"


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
    assert a is not None, f"geçersiz test anlamı: {over}"
    return a


def H(yetenek, eylem, nesne=""):
    return {"eylem": eylem, "nesne": nesne, "yetenek": yetenek, "guncel": False, "kisitlar": []}


def _research():
    return A(anlam="ekran kartı fiyatlarını araştırmasını istiyor", hedefler=[H("web", "araştır", "ekran kartı fiyatları")])


def _note():
    return A(anlam="bulduklarını not almasını istiyor", hedefler=[H("dosya", "not al", "araştırma sonucu")])


def _fresh():
    from core.mind import commitments as C
    from core.mind import pending as P
    from core.turn import addenda as AD
    from core.turn import interruption as I
    from core.turn import lane as L

    L._TURN.state = None
    L._OWNERS.clear()
    L._COMPOSED.clear()
    C.reset_for_tests(str(TMP / f"c_{time.monotonic_ns()}.json"))
    P.reset_for_tests()
    I.APPLIED.update(text="", at=0.0, done=[], keys=[])
    AD.reset_for_tests()
    return C


def _wait(cond, sec=5.0):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def _item(C, job_id):
    return next((dict(x) for x in C._ITEMS if x.get("id") == job_id), {})


def _open_job(msg):
    """Beynin araç şeridi tur başı (`Jarvis.ask` → `lane.begin_turn` + `start_agent_audit`): defterde iş açılır."""
    from core.turn import lane as L

    L.begin_turn()
    L.start_agent_audit(msg, True, SimpleNamespace(lane="tool", capability=None))


def _close_job(answer, cancelled=False):
    from core.turn import lane as L

    L.end_turn(answer, True, cancelled=cancelled)


def _my_key():
    from core.turn import lane as L

    return L.turn_task(threading.current_thread())


# ---------------------------------------------------------------- sahte ses döngüsü (gerçek run_voice_mode)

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


def _stub_module(name, **attrs):
    """Yan etkili modül (izleyici, iç ses, öldürme anahtarı) yerine sahte: sys.modules + üst paketin özniteliği."""
    import importlib

    stub = SimpleNamespace(**attrs)
    out = [patch.dict(sys.modules, {name: stub})]
    parent, _, child = name.rpartition(".")
    if parent:
        out.append(patch.object(importlib.import_module(parent), child, stub, create=True))
    return out


def _interrupts(*items):
    """Görev sürerken araya giren sözler: (beklenecek olay, söz). Bitince iş bitene (ya da onay isteği gelene) dek
    sessiz."""
    q = list(items)

    def said(abort_event, wake_event=None):
        if q:
            ev, text = q.pop(0)
            ev.wait(5)
            return text
        _wait(lambda: abort_event.is_set() or (wake_event is not None and wake_event.is_set()), 10)
        return None

    return said


def _voice_run(main_said, meanings, asks, task_said, extra=(), speech_started=None, hearing_log=None):
    """Gerçek `run_voice_mode`: ana dinleme `main_said` sözlerini sırayla verir (bitince Ctrl+C), görev sürerken
    dinleme `task_said`. `meanings`: söz → Anlam (ya da çağrılabilir: geç gelen anlam). `asks`: her beyin turu için
    `fn(text, kw)`. Dönüş: (konsol çıktısı, anlama çağrıları, beyne giden sözler)."""
    from mind import dialog_loop as D

    main_q = list(main_said)
    heard, calls = [], []

    class _Listener:
        last_confidence = None

        def __init__(self, *a, **k):
            pass

        def calibrate(self):
            pass

        def stop(self):
            pass

        def is_user_speaking(self):
            return False

        def listen_once(self, timeout=None, abort_event=None, wake_event=None, **k):
            if hearing_log is not None:
                self.last_confidence = {"avg_logprob": -3.0}
                self.last_hearing_hint = "yankı olabilir"
            if abort_event is not None:   # görev sürerken araya giren söz
                if speech_started and not speech_started.is_set():
                    k["on_speech_start"]()
                    speech_started.set()
                return task_said(abort_event, wake_event)
            if main_q:
                if speech_started and not speech_started.is_set() and not asks:
                    k["on_speech_start"]()
                    speech_started.set()
                return main_q.pop(0)
            raise KeyboardInterrupt

    def understand(text, source="voice", hints=None):
        if hearing_log is not None:
            hearing_log[text] = (hints or {}).get("duyma", "")
        heard.append(text)
        m = meanings[text]
        return m() if callable(m) else m

    def ask(text, *a, **kw):
        calls.append(text)
        return asks[len(calls) - 1](text, kw)

    jarvis = SimpleNamespace(ask=ask, quick_status_reply=lambda said, status, anlam_box=None: "", last_reply=lambda: "",
                             summarize_for_speech=lambda answer: answer)
    out = io.StringIO()
    server = SimpleNamespace(remote_queue=queue.Queue(), set_source=lambda *a: None)
    with ExitStack() as st:
        for p in [patch.dict(sys.modules, {"server": server, "jarvis_bridge": SimpleNamespace(send_action=None)}),
                  *_stub_module("core.screen_watcher", start_screen_watcher=lambda **k: None),
                  *_stub_module("core.inner_monologue", start=lambda *a, **k: None),
                  *_stub_module("perception.omni_watch", start=lambda **k: True),
                  *_stub_module("soul.safety_shield", start_global_killswitch=lambda **k: None,
                                reset_kill_switch=lambda: None),
                  patch.object(D, "_log_tts_mode"), patch.object(D, "_audio_mode", return_value=True),
                  patch.object(D, "JarvisSpeaker", _Speaker), patch.object(D, "JarvisListener", _Listener),
                  patch.object(D, "bind_worker_speaker"), patch.object(D, "_bind_watch_reactor"),
                  patch.object(D, "_drain_bg_events"), patch.object(D, "set_state"), patch.object(D, "set_chat_hold"),
                  patch.object(D, "set_floor"), patch.object(D, "send_chat"), patch.object(D, "speak_live_event"),
                  patch.object(D, "pop_remote_command", return_value=None), patch.object(D, "_say"),
                  patch("mind.turn_control._apply_feelings"), patch("mind.turn_control._apply_will"),
                  patch("mind.turn_control.speak_live_event"), patch("mind.turn_control.send_chat"),
                  patch("mind.turn_control.set_chat_hold"), patch("mind.turn_control._say"),
                  patch("core.live_voice.generate_live_reaction", return_value=""),
                  patch("core.understanding.understand", side_effect=understand),
                  patch("core.mind.initiative.register"), patch("core.agent_events.subscribe"),
                  patch("core.agent_events.emit"), patch("core.agents.observer.attach"),
                  patch("core.metrics.begin_turn"), patch("core.metrics.attach_turn"),
                  patch("core.metrics.add_stage"), patch("core.metrics.end_turn", return_value=""),
                  *extra]:
            st.enter_context(p)
        with redirect_stdout(out):
            D.run_voice_mode(jarvis)
    return out.getvalue(), heard, calls


def _tool_turn(seen, started, *, drain=True, wait_for_ek=True, answer="Fiyatları buldum.", before_open=None,
               ok_tool=False, until=None):
    """Araç şeridi turu: iş defterde açılır; Eray'ın eki gelene dek sürer; (drain) beyin gibi ek kutusunu okur.
    `before_open`: iş açılmadan önce (yarış senaryosu); `ok_tool`: turda doğrulanmış başarılı araç (iş "yapıldı")."""
    from core.mind import commitments as C
    from core.turn import addenda as AD

    def run(text, kw):
        kw["on_lane"]("tool")
        if before_open is not None:
            before_open()
        _open_job(text)
        seen["job"], seen["key"] = C.running_id(), _my_key()
        seen["cancel_ev"], seen["pause_ev"] = kw["cancel_event"], kw["pause_event"]
        started.set()
        if until is not None:   # a custom wait (e.g. an unclear addendum, which never writes to the job's ledger line)
            _wait(lambda: until(seen) or kw["cancel_event"].is_set())
        elif wait_for_ek:
            _wait(lambda: "ek:" in str(_item(C, seen["job"]).get("goal") or "") or kw["cancel_event"].is_set())
        else:
            _wait(kw["cancel_event"].is_set)
        seen["item"] = _item(C, seen["job"])
        seen["paused"] = kw["pause_event"].is_set()
        if drain:
            seen["ek"] = AD.drain(seen["key"])
        seen["cancel"] = kw["cancel_event"].is_set()
        if ok_tool:
            REAL_EMIT("tool_finished", task_id=seen["key"], name="web_search", ok=True, status="ok")
        _close_job(answer, cancelled=seen["cancel"])
        seen["after"] = _item(C, seen["job"])
        return answer

    return run


def _record(seen, name="next"):
    def run(text, kw):
        seen[name] = text
        return "Tamam."

    return run


def _gate_probe(seen, name="gate"):
    """A brain turn that asks the loop's gate (`on_lane`) once its understanding is here: records whether the turn may run
    (`True`) or the gate refused it (`False`: the turn was dropped as not for her / needs a question)."""
    def run(text, kw):
        seen["next"] = text
        kw["anlam_box"]["ev"].wait(5)
        seen[name] = kw["on_lane"]("tool")
        return "Tamam." if seen[name] else ""

    return run


# ---------------------------------------------------------------- testler

def ek_kutusu_temel():
    """Kutu: sıra korunur, okunan çıkar; tur bitince tüketilmeyen alınır; turlar birbirinden ayrı; boş anahtar yok."""
    from core.turn import addenda as AD

    _fresh()
    AD.push("turn_1", NOT_AL)
    AD.push("turn_1", "Bir de Opera'yı kapat.", kaynak="onay")
    AD.push("turn_2", VIDEO)
    got = AD.drain("turn_1")
    check([(e["text"], e["kaynak"]) for e in got] == [(NOT_AL, "ara"), ("Bir de Opera'yı kapat.", "onay")]
          and all(isinstance(e["t"], float) for e in got), f"sıra ve kaynak korunur: {got}")
    check(AD.drain("turn_1") == [], "okunan kutudan çıkar")
    AD.push("turn_1", NOT_AL)
    check([e["text"] for e in AD.leftover("turn_1")] == [NOT_AL] and AD.leftover("turn_1") == [],
          "tur sonunda tüketilmeyen alınır, kutu temizlenir")
    check([e["text"] for e in AD.drain("turn_2")] == [VIDEO], "turlar ayrı kutularda")
    AD.push("", NOT_AL)
    AD.push("turn_3", "   ")
    check(AD.drain("") == [] and AD.drain("turn_3") == [], "kimliksiz tur ya da boş söz kutuya girmez")
    try:
        AD.push("turn_1", NOT_AL, kaynak="sayfa")
        bad = False
    except ValueError:
        bad = True
    check(bad and AD.drain("turn_1") == [], "bilinmeyen kaynak reddedilir")
    # CT1 final 10: onay cevabındaki ek, onay sorulan işin kendisi sanılmasın (önek modele bunu söyler).
    onay = AD._PREFIX["onay"]
    check("onay cevabında" in onay and "işin kendisi değil" in onay and "FARKLI yeni bir istek" in onay,
          f"onay öneki: onaylanan iş değil, farklıysa yeni istek: {onay}")


def defter_ek_ve_neden():
    """Defter: süren işe ek yazılır (hedef ≤ 160, ekler listesi); durdurma nedeni yazılır ve bilinç satırında görünür;
    nedensiz durdurma bugünkü gibi."""
    C = _fresh()
    rid = C.begin(ARASTIR, task_id="turn_a")
    check(C.extend(rid, NOT_AL) is True, "süren işe ek yazılır")
    it = _item(C, rid)
    check(it["goal"] == f"{ARASTIR}; ek: {NOT_AL}" and it["ekler"] == [NOT_AL], f"hedef + ekler: {it}")
    C.extend(rid, "x" * 300)
    it = _item(C, rid)
    check(len(it["goal"]) <= 160 and it["goal"].endswith("x") and "; ek: " in it["goal"], f"hedef ≤ 160: {it['goal']}")
    check(C.extend("is999", NOT_AL) is False and C.extend("", NOT_AL) is False, "olmayan işe ek yok")
    neden = f"Eray'ın araya giren yeni isteği: «{BOSVER}»"
    C.stop(rid, neden=neden)
    it = _item(C, rid)
    line = C.prompt_line()
    check(it["status"] == C.STOPPED and it["neden"] == neden, f"neden defterde: {it}")
    check(f"durduruldu — neden: {neden}" in line and "bekle" not in line, f"bilinç satırı nedeni söyler: {line}")
    check(C.extend(rid, VIDEO) is False, "durmuş işe ek yazılmaz")
    rid2 = C.begin(VIDEO, task_id="turn_b")
    C.stop(rid2)
    check("neden" not in _item(C, rid2) and f"\"{VIDEO}\" → durduruldu (" in C.prompt_line(),
          f"nedensiz durdurma bugünkü gibi: {C.prompt_line()}")
    C.begin("", task_id="turn_c", job_id=rid)
    check("neden" not in _item(C, rid), "iş yeniden çalışınca eski neden düşer")
    C.begin(SAAT, task_id="turn_d")
    check(_item(C, rid).get("neden") == "yeni bir isteğe geçildi", f"yeni turun otomatik durdurması nedenli: {_item(C, rid)}")
    rid3 = C.begin(ARASTIR, task_id="turn_e")
    C.extend(rid3, NOT_AL)
    C.extend(rid3, VIDEO)
    check(C.unextend(rid3, NOT_AL) is True and _item(C, rid3)["goal"] == f"{ARASTIR}; ek: {VIDEO}"
          and _item(C, rid3)["ekler"] == [VIDEO], f"tek ek düşer: {_item(C, rid3)}")
    check(C.unextend(rid3, VIDEO) is True and _item(C, rid3)["goal"] == ARASTIR and "ekler" not in _item(C, rid3)
          and "ana" not in _item(C, rid3), f"son ek düşünce asıl istek kalır: {_item(C, rid3)}")
    check(C.unextend(rid3, VIDEO) is False and C.unextend("is999", VIDEO) is False, "olmayan ek düşmez")


def beyin_eki_okur():
    """Gerçek `_ask_impl`: Eray ilk ajan turu sürerken ekledi → ikinci model çağrısı eki kullanıcı mesajı olarak görür."""
    from core import agent_events as E
    from core import brain as B
    from core.turn import addenda as AD

    spec = importlib.util.spec_from_file_location("_lane_ct1", ROOT / "tests" / "understanding_lane_test.py")
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    _fresh()
    j = M._fake_jarvis(lambda *a, **k: "", [])
    seen, keys = [], []

    class _Call:
        id = "c1"
        function = SimpleNamespace(name="web_search", arguments='{"query": "ekran kartı fiyatları"}')

    class _ToolMsg:
        content = ""
        tool_calls = [_Call()]

        def model_dump(self, exclude_none=True):
            return {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "web_search",
                                                              "arguments": _Call.function.arguments}}]}

    def create(**kw):
        seen.append([dict(m) for m in kw["messages"]])
        if len(seen) == 1:   # Eray, Lucy aramayı yaparken: "Not al sonra bunu."
            keys.append(_my_key())
            AD.push(keys[0], NOT_AL)
            return SimpleNamespace(choices=[SimpleNamespace(message=_ToolMsg())])
        return SimpleNamespace(choices=[SimpleNamespace(message=M._Msg("Fiyatları buldum, notu da alıyorum."))])

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._needs_approval = lambda name, args: False
    j._execute_tool = lambda name, args, question="", on_approval=None: "RTX 4070: 25.000 TL"

    def run():
        with patch("core.agent_events.emit", E.emit), patch.object(B, "save_skill"):
            return j.ask(ARASTIR, anlam_box=M.box(_research()))

    _out, save = M._patched(run)
    want = {"role": "user", "content": f"(Eray sen çalışırken ekledi) {NOT_AL}"}
    saved = [c.args for c in save.call_args_list]
    check(saved.count(("user", NOT_AL)) == 1, f"beynin okuduğu ek konuşma geçmişine bir kez yazılır: {saved}")
    check(keys and keys[0], f"beynin turu defterde kimlikli (ek kutusunun anahtarı): {keys}")
    check(len(seen) >= 2 and want not in seen[0] and want in seen[1], f"ek ikinci ajan turunda modele gider: {seen[-1:]}")

    # CT1 final 11: araç kullanılamayan son ajan turunda (step 5 T3: döngü sigortası durdurdu; eskiden araç sınırı)
    # ek kutudan ALINMAZ — beyin onu yapamaz; ek kutuda kalır → tur sonunda `leftover` → sonraki tur olur.
    _fresh()
    j2 = M._fake_jarvis(lambda *a, **k: "", [])
    seen.clear()
    keys.clear()
    j2.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j2._needs_approval = lambda name, args: False
    j2._execute_tool = lambda name, args, question="", on_approval=None: "RTX 4070: 25.000 TL"
    left = []

    def run2():
        with patch("core.agent_events.emit", E.emit), patch.object(B, "save_skill"), \
                patch("core.loop_fuse.Fuse.after", lambda self, tool, args, result: self.trip("test: sigorta")):
            ans = j2.ask(ARASTIR, anlam_box=M.box(_research()))
            left.extend(AD.leftover(keys[0]) if keys else [])
            return ans

    _out, save2 = M._patched(run2)
    check(len(seen) >= 2 and all(want not in s for s in seen), f"araçsız son turda ek modele gitmez: {seen[-1:]}")
    check([e["text"] for e in left] == [NOT_AL], f"ek kutuda kalır → leftover (sonraki tur): {left}")
    check(("user", NOT_AL) not in [c.args for c in save2.call_args_list], "okunmayan ek geçmişe yazılmaz")
    check(AD.drain(keys[0]) == [], "beyin eki tüketti (kutu boş)")


def idle_cut_respects_controls():
    for who, change, resumes in (("lucy", "durdur", 0), ("lucy", "sessizlik", 0),
                                 ("lucy", "beklet", 0), ("lucy", None, 1), ("baska", "durdur", 1)):
        _fresh()
        meaning = A(kime=who, cevap_gerekir=False, durum_degisikligi=[{"tur": change}] if change else [])
        with patch.object(_Speaker, "is_speaking", return_value=True), patch.object(_Speaker, "resume_interrupted") as play:
            _, heard, calls = _voice_run(["Bir saniye"], {"Bir saniye": meaning}, [], None,
                                         speech_started=threading.Event())
        check(heard == ["Bir saniye"] and not calls and play.call_count == resumes,
              f"kesilen ses, hitap ve davranış kararı: {who}, {change}, {play.call_count}")


def speech_stops_pending_action():
    """The real listener callback holds the worker through interpretation of a replacement command."""
    from core.turn.voice_draft import SpeechHold

    _fresh()
    triggered, attempted, seen = threading.Event(), threading.Event(), {}
    hold = SpeechHold()

    def work(text, kw):
        kw["on_lane"]("tool")
        triggered.wait(3)
        attempted.set()
        seen["allowed"] = hold.wait(kw["cancel_event"])
        return ""

    def stop_new():
        seen["overlap"] = attempted.wait(3) and "allowed" not in seen
        return A(anlam="öncekini bırakıp yenisine geç", durum_degisikligi=[{"tur": "durdur"}],
                 hedefler=[H("video", "aç", "YouTube")])

    def prepare(box, *args):
        box["voice_hold"] = hold

    hearing_log = {}
    _, _, calls = _voice_run([ARASTIR], {ARASTIR: _research(), BOSVER: stop_new},
                             [work, _record(seen)], _interrupts((attempted, BOSVER)),
                             extra=[patch("core.thin_core.prepare_voice", side_effect=prepare)],
                             speech_started=triggered, hearing_log=hearing_log)
    for said in (ARASTIR, BOSVER):
        check("düşük güven" in hearing_log[said] and "yankı olabilir" in hearing_log[said],
              f"duyma bilgileri ilk sözde ve kesmede Anlama'ya ulaşır: {hearing_log}")
    check(hold.changed and seen.get("overlap"), f"ses başlar başlamaz işlem bekler: {seen}")
    check(seen.get("allowed") is False and calls == [ARASTIR, BOSVER], f"eski işlem iptal, yeni söz bir kez: {seen}")


def arac_turunda_ekle():
    """Araç turu sürerken ARA "Not al sonra bunu." (hedef var, vazgeç/durdur yok) → iş SÜRER, söz ek kutusuna girer,
    defterde işe eklenir; "Mevcut iş bırakıldı" yok, yeni tur yok."""
    _fresh()
    seen, started = {}, threading.Event()
    out, _heard, calls = _voice_run([ARASTIR], {ARASTIR: _research(), NOT_AL: _note()}, [_tool_turn(seen, started)],
                                    _interrupts((started, NOT_AL)))
    check(calls == [ARASTIR], f"yeni tur açılmaz: {calls}")
    check(seen["cancel"] is False and "Mevcut iş bırakıldı" not in out, f"iş öldürülmez: {out[-400:]}")
    check([(e["text"], e["kaynak"]) for e in seen.get("ek", [])] == [(NOT_AL, "ara")], f"ek kutuda: {seen.get('ek')}")
    check(seen["item"].get("ekler") == [NOT_AL] and f"; ek: {NOT_AL}" in seen["item"]["goal"],
          f"defterde işe eklendi: {seen['item']}")


def spekulatif_turda_ekle():
    """Kayıttaki vaka: araştırma isteğinin anlamı henüz gelmemişken (spekülatif sohbet) "Not al sonra bunu." → tur
    iptal edilir, sonraki tur BİRLEŞİK söz; birleşik söz yeniden anlaşılır (taşınan anlam kutusu kullanılmaz)."""
    _fresh()
    release, started, seen = threading.Event(), threading.Event(), {}
    merged = f"{ARASTIR} {NOT_AL}"

    def late():   # anlam geç gelir (kayıt: ANLAM CHAT spekülatif)
        release.wait(10)
        return _research()

    def speculative(text, kw):
        started.set()
        _wait(kw["cancel_event"].is_set)
        seen["cancel"] = kw["cancel_event"].is_set()
        return ""

    both = A(anlam="araştırıp not almasını istiyor", hedefler=[H("web", "araştır", "ekran kartı fiyatları"),
                                                               H("dosya", "not al", "araştırma sonucu")])
    try:
        out, heard, calls = _voice_run([ARASTIR], {ARASTIR: late, NOT_AL: _note(), merged: both},
                                       [speculative, _record(seen)], _interrupts((started, NOT_AL)))
    finally:
        release.set()
    check(seen.get("cancel") is True, "spekülatif tur iptal edilir")
    check(calls == [ARASTIR, merged], f"sonraki tur birleşik söz: {calls}")
    check(heard.count(merged) == 1, f"birleşik söz yeniden anlaşılır: {heard}")


def sohbette_yeni_soru_ustune_gecer():
    """Lucy salt sohbet cevabı verirken (hedef yok) "Bir video açar mısın?" → yeni söz kendi turunda (birleştirme
    yok, eski cevap tekrarlanmaz); anlaşılmış kutusu taşınır (ikinci kez anlaşılmaz)."""
    _fresh()
    started, seen = threading.Event(), {}

    def chatting(text, kw):
        kw["on_lane"]("chat")
        started.set()
        _wait(kw["cancel_event"].is_set)
        return ""

    _out, heard, calls = _voice_run(
        [SAAT], {SAAT: A(anlam="saati soruyor"), VIDEO: A(anlam="video açmasını istiyor", hedefler=[H("video", "aç")])},
        [chatting, _record(seen)], _interrupts((started, VIDEO)))
    check(calls == [SAAT, VIDEO], f"yeni söz kendi turunda: {calls}")
    check(heard.count(VIDEO) == 1, f"anlaşılmış kutu taşınır: {heard}")


def baskasina_sozden_sonra_lucyye_soz_kaybolmaz():
    """Live 2026-12-08 22:09 (Eray on a call): a sentence to his friend opens a turn that ends silent ("Lucy'ye
    söylenmedi"); "Lucy, Almira'ya selam verir misin?" arrives while that turn is still running. Her sentence used to
    be dropped with the silent turn; it must get its own turn, with the understanding already made."""
    yan, selam = "Almira, sen görüyor musun şu an ekranı?", "Lucy, Almira'ya selam verir misin?"
    _fresh()
    release, started, done, seen = threading.Event(), threading.Event(), threading.Event(), {}

    def late():   # the friend's sentence is understood while the loop is busy with the next one
        release.wait(10)
        return A(kime="baska", anlam="Eray yanındaki kişiye soruyor", cevap_gerekir=False)

    def silent_turn(text, kw):   # the turn's first sentence meets the gate: not for her, nothing is said
        started.set()
        release.wait(10)
        kw["anlam_box"]["ev"].wait(5)
        kw["on_sentence"]("Efendim?")
        seen["cancel"] = kw["cancel_event"].is_set()
        done.set()
        return ""

    def for_her():
        release.set()
        done.wait(5)
        time.sleep(0.2)   # the silent turn has ended by the time this meaning arrives
        return A(anlam="yanındaki Almira'ya selam vermesini istiyor")

    try:
        out, heard, calls = _voice_run([yan], {yan: late, selam: for_her}, [silent_turn, _record(seen)],
                                       _interrupts((started, selam)))
    finally:
        release.set()
    check(seen.get("cancel") is True and "Lucy'ye söylenmedi" in out, f"ilk söz ona değil, tur sessiz biter: {out[-300:]}")
    check(calls == [yan, selam] and seen.get("next") == selam, f"ona söylenen söz kendi turunu alır: {calls}")
    check(heard.count(selam) == 1, f"anlaşılmış kutu taşınır (ikinci kez anlaşılmaz): {heard}")


def ek_turdan_sonra_gelirse_kaybolmaz():
    """Ek, beyin son cevabını ürettikten sonra kutuya girer (tüketilmez) → sonraki tur o ektir; kutu boşalır."""
    from core.turn import addenda as AD

    _fresh()
    seen, started = {}, threading.Event()
    from core.mind import commitments as C

    _out, _heard, calls = _voice_run([ARASTIR], {ARASTIR: _research(), NOT_AL: _note()},
                                     [_tool_turn(seen, started, drain=False, ok_tool=True), _record(seen)],
                                     _interrupts((started, NOT_AL)))
    check(seen["cancel"] is False, "iş öldürülmez")
    check(calls == [ARASTIR, NOT_AL], f"tüketilmeyen ek sonraki tur: {calls}")
    check(AD.drain(seen["key"]) == [], "kutu boşaldı")
    job = _item(C, seen["job"])
    check(job.get("status") == "yapıldı" and job.get("goal") == ARASTIR and "ekler" not in job,
          f"yapılmayan ek ilk işin defterinden düşer (ek:'li iş yapıldı görünmez): {job}")


def belirsiz_artik_ek_sonraki_turda_kapili_kosar():
    """T6b review MF1 (security, reproduced): an addendum of UNCLEAR addressee (`belirsiz`: a guest, the TV, or Eray) that the
    job never read used to come back as the next turn UNGATED: `from_pending`, no `carry_gated`, so it ran with Eray's own
    authority although its re-understanding said it was not for her. It now queues GATED (the re-understanding decides: not
    for her -> no turn), and is never joined with his own "ara" leftovers (the guest's words must not borrow his kime)."""
    from core.turn import addenda as AD

    guest = "Kuzu, şu ekran kartını da bir araştırsana."
    pushed = lambda seen: bool(AD._BOXES.get(seen.get("key")))   # noqa: E731 — the interjection reached the box
    for second_kime, runs in (("baska", False), ("lucy", True)):
        _fresh()
        seen, started, n = {}, threading.Event(), {"i": 0}

        def guest_meaning(second_kime=second_kime):
            n["i"] += 1
            kime, conf = ("belirsiz", 0.6) if n["i"] == 1 else (second_kime, 0.95)
            return A(kime=kime, guven=conf, anlam="ekran kartını araştırmasını istiyor",
                     hedefler=[H("web", "araştır", "ekran kartı")])

        _out, _heard, calls = _voice_run(
            [ARASTIR], {ARASTIR: _research(), guest: guest_meaning},
            [_tool_turn(seen, started, drain=False, wait_for_ek=False, until=pushed), _gate_probe(seen)],
            _interrupts((started, guest)))
        check(n["i"] == 2, f"{second_kime}: first read (belirsiz) + the gate's own re-understanding of the carried words: {n}")
        check(calls == [ARASTIR, guest] and seen.get("next") == guest, f"{second_kime}: the words reach a turn: {calls}")
        check(seen.get("gate") is runs, f"{second_kime}: the turn is GATED by its own re-understanding (runs={runs}): {seen}")
        check(AD.drain(seen["key"]) == [], f"{second_kime}: the box is empty")

    # unit: his own leftover and a guest's never join (the guest's words must not borrow his `kime`)
    from mind.turn_control import _leftover_addenda

    AD.reset_for_tests()
    AD.push("kU", "senin sözün", "ara")
    AD.push("kU", "misafirin sözü", "belirsiz")
    guests = []
    check(_leftover_addenda([("kU", "")], unclear=guests) == "senin sözün" and guests == ["misafirin sözü"],
          f"unclear leftovers are returned apart: {guests}")
    AD.push("kU", "misafirin sözü", "belirsiz")
    check(_leftover_addenda([("kU", "")]) == "" and AD.drain("kU") == [], "without a list they stay in the overheard record only")


def gec_soru_calan_cevabi_kesmez():
    """T6b review MF2 (audible, confirmed): the late clarification used to go out through `_say` -> `speaker.speak(text)` whose
    `interrupt` defaults True: it CUT the chat clip she was still playing. Now (she already said something this turn) the
    question is spoken with `interrupt=False`: while she is speaking `speak` refuses, `_say` parks the line in the deferred
    queue and `_drain_bg_events` speaks it once she is quiet. Nothing is lost: the question is open in Bekleyen Sorular and the
    ledger the whole time. With nothing playing (she said nothing) the question is spoken at once, as before."""
    from core.mind import pending as PE
    from mind import bg_events as BG
    from mind import turn_control as TC

    class Sp:
        def __init__(self, speaking):
            self.speaking, self.cut, self.log = speaking, [], []

        def is_speaking(self):
            return self.speaking

        def speak(self, text, block=False, interrupt=True):
            if not interrupt and self.speaking:
                return False
            if self.speaking:
                self.cut.append(text)   # an interrupting speak() stops the clip that was playing
            self.log.append((text, interrupt))
            self.speaking = True
            return True

    class Tasks:
        def pop_notifications(self):
            return []

        def pop_approval(self):
            return None

    class Li:
        def is_user_speaking(self):
            return False

    jarvis = SimpleNamespace(tasks=Tasks(), scheduler=None, summarize_for_speech=lambda c, **k: c)
    question = "Hangi yayın?"
    with patch("core.live_voice.generate_live_reaction", return_value=question):
        _fresh()
        BG._DEFERRED_SPEECH.clear()
        sp = Sp(speaking=True)
        TC._ask_clarification(_unclear(), GIZLEN, sp, said=GIZLEN_SAID)
        check(sp.cut == [] and sp.log == [], f"the playing chat clip is not cut by the question: {sp.cut} {sp.log}")
        check(len(BG._DEFERRED_SPEECH) == 1 and BG._DEFERRED_SPEECH[0][0] == [question],
              f"the question waits in the deferred queue: {BG._DEFERRED_SPEECH}")
        check(len([q for q in PE.get_open() if q.kind == "netlestirme"]) == 1, "the question is open meanwhile (never lost)")
        BG._drain_bg_events(jarvis, speaker=sp, listener=Li(), async_render=True)
        check(sp.log == [], f"still speaking: the drain does not touch her clip: {sp.log}")
        sp.speaking = False   # she falls quiet
        BG._drain_bg_events(jarvis, speaker=sp, listener=Li(), async_render=True)
        check(sp.log == [(question, False)] and BG._DEFERRED_SPEECH == [], f"spoken once she is quiet: {sp.log}")

        _fresh()
        sp = Sp(speaking=False)
        TC._ask_clarification(_unclear(), GIZLEN, sp)   # said nothing this turn: nothing to cut, asks now
        check(sp.log == [(question, True)] and BG._DEFERRED_SPEECH == [], f"nothing playing: asked at once: {sp.log}")


def durdurma_nedeni():
    """"Onu boşver, YouTube'u aç." (durdur + hedef) → iş durur; defterde nedeni Eray'ın yeni isteği; bilinç satırı
    nedeni söyler, "bekle" uydurmaz."""
    from core.mind import commitments as C

    _fresh()
    seen, started = {}, threading.Event()
    stop_new = A(anlam="şu anki işi durdurup YouTube'u açmasını istiyor", durum_degisikligi=[{"tur": "durdur"}],
                 hedefler=[H("video", "aç", "YouTube")])
    out, _heard, calls = _voice_run([ARASTIR], {ARASTIR: _research(), BOSVER: stop_new},
                                    [_tool_turn(seen, started, wait_for_ek=False), _record(seen)],
                                    _interrupts((started, BOSVER)))
    neden = f"Eray'ın araya giren yeni isteği: «{BOSVER}»"
    check(seen["cancel"] is True and calls == [ARASTIR, BOSVER], f"iş durur, yeni istek kendi turunda: {calls}")
    check(seen["item"].get("status") == C.STOPPED and seen["item"].get("neden") == neden, f"neden: {seen['item']}")
    check(seen["after"].get("neden") == neden, f"geç dönen işçi nedeni silmez: {seen['after']}")
    line = C.prompt_line()
    check("neden: " in line and BOSVER in line and "bekle" not in line, f"bilinç satırı: {line}")


def vazgec_ek_degil():
    """"Onu boşver, YouTube'u aç." (vazgeç + hedef) ek DEĞİLDİR: bugünkü yeni_istek yolu (iş durur ve kapanır)."""
    _fresh()
    seen, started = {}, threading.Event()
    drop_new = A(anlam="şu anki işten vazgeçip YouTube'u açmasını istiyor", durum_degisikligi=[{"tur": "vazgec"}],
                 hedefler=[H("video", "aç", "YouTube")])
    out, _heard, calls = _voice_run([ARASTIR], {ARASTIR: _research(), BOSVER: drop_new},
                                    [_tool_turn(seen, started, wait_for_ek=False), _record(seen)],
                                    _interrupts((started, BOSVER)))
    check(seen["cancel"] is True and "Mevcut iş bırakıldı" in out, "iş durur")
    check(calls == [ARASTIR, BOSVER] and seen.get("ek") == [], f"yeni istek kendi turunda, ek yok: {calls} {seen.get('ek')}")
    check(seen["after"].get("status") == "vazgeçildi" and "ek:" not in seen["after"].get("goal", ""),
          f"iş kapandı, ek yazılmadı: {seen['after']}")


def bayat_bekletme_yok():
    """Boştayken "bir saniye bekle" anlaşıldı; sonraki araştırma turunda iş duraklatılmış DEĞİL ve iş başlar."""
    _fresh()
    seen = {}

    def chat(text, kw):
        kw["on_lane"]("chat")
        return "Tamam, buradayım."

    def research(text, kw):
        from core.mind import commitments as C

        kw["on_lane"]("tool")
        seen["paused"] = kw["pause_event"].is_set()
        _open_job(text)
        seen["job"] = C.running_id()
        _close_job("Fiyatları buldum.")
        return "Fiyatları buldum."

    _voice_run([BEKLE, ARASTIR], {BEKLE: A(anlam="Lucy'den biraz beklemesini istiyor",
                                           durum_degisikligi=[{"tur": "beklet"}]),
                                  ARASTIR: _research()},
               [chat, research], _interrupts())
    check(seen.get("paused") is False and seen.get("job"), f"bayat bekletme yeni işi engellemez: {seen}")


def hizli_basarisiz_is_olmez():
    """Araç turu sürerken hızlı iş ("YouTube'u aç") hızlı yoldan yapılamadı → süren iş ÖLMEZ, söz ek olur."""
    _fresh()
    seen, started = {}, threading.Event()
    quick = A(anlam="YouTube'u açmasını istiyor", hizli_eylem=[{"ad": "uygulama_ac", "nesne": "YouTube"}])
    fail = [{"ok": False, "ad": "uygulama_ac", "nesne": "YouTube", "sonuc": "açılamadı"}]
    out, _heard, calls = _voice_run([ARASTIR], {ARASTIR: _research(), "YouTube'u aç.": quick},
                                    [_tool_turn(seen, started)], _interrupts((started, "YouTube'u aç.")),
                                    extra=[patch("core.understanding.turn.run_quick", return_value=fail)])
    check(seen["cancel"] is False and "Mevcut iş bırakıldı" not in out and calls == [ARASTIR], f"iş sürer: {calls}")
    check([e["text"] for e in seen.get("ek", [])] == ["YouTube'u aç."], f"söz ek oldu: {seen.get('ek')}")


def duraklatilmis_iste_ek():
    """İş duraklatılmışken ("bir saniye bekle") gelen ek kutuya girer; iş duraklatılmış kalır."""
    _fresh()
    seen, started = {}, threading.Event()
    paused = threading.Event()
    run_turn = _tool_turn(seen, started)

    def turn(text, kw):
        threading.Thread(target=lambda: (_wait(kw["pause_event"].is_set), paused.set()), daemon=True).start()
        return run_turn(text, kw)

    _voice_run([ARASTIR], {ARASTIR: _research(), NOT_AL: _note(),
                           BEKLE: A(anlam="beklemesini istiyor", durum_degisikligi=[{"tur": "beklet"}])},
               [turn], _interrupts((started, BEKLE), (paused, NOT_AL)))
    check(seen["paused"] is True and seen["cancel"] is False, f"iş duraklatılmış kalır: {seen}")
    check([e["text"] for e in seen.get("ek", [])] == [NOT_AL], f"ek kutuda: {seen.get('ek')}")


def yazili_yolda_ekle():
    """Yazılı mod aynı kararı uygular: görev sürerken yazılan ek söz işi öldürmez, ek kutusuna girer."""
    import builtins

    from core.mind import commitments as C
    from core.turn import addenda as AD
    from mind import dialog_loop as D

    _fresh()
    seen, started, finished = {}, threading.Event(), threading.Event()

    def ask(text, *a, **kw):
        _open_job(text)
        seen["job"], seen["key"] = C.running_id(), _my_key()
        started.set()
        _wait(lambda: "ek:" in str(_item(C, seen["job"]).get("goal") or "") or kw["cancel_event"].is_set())
        seen["ek"] = AD.drain(seen["key"])
        seen["cancel"] = kw["cancel_event"].is_set()
        _close_job("Fiyatları buldum.", cancelled=seen["cancel"])
        finished.set()
        return "Fiyatları buldum."

    lines = [lambda: (time.sleep(0.1), ARASTIR)[1], lambda: (started.wait(5), NOT_AL)[1],
             lambda: (finished.wait(5), time.sleep(0.5), "exit")[2]]

    def fake_input(prompt=""):
        if not lines:
            threading.Event().wait()   # okuyucu iş parçacığı (daemon) burada kalır
        return lines.pop(0)()

    class _Listener:
        def __init__(self, *a, **k):
            pass

        def calibrate(self):
            pass

        def stop(self):
            pass

        def listen_once(self, timeout=None, abort_event=None, wake_event=None, **k):
            st = time.monotonic()
            while not ((abort_event is not None and abort_event.is_set())
                       or (wake_event is not None and wake_event.is_set())):
                if timeout is not None and time.monotonic() - st >= timeout:
                    break
                time.sleep(0.02)
            return None

    meanings = {ARASTIR: _research(), NOT_AL: _note()}
    out = io.StringIO()
    old_input = builtins.input
    builtins.input = fake_input
    try:
        with patch.dict(sys.modules, {"server": SimpleNamespace()}), patch.object(D, "JarvisListener", _Listener), \
                patch.object(D, "_ensure_background_watchers"), patch.object(D, "_drain_bg_events"), \
                patch("mind.turn_control._apply_feelings"), patch("mind.turn_control._apply_will"), \
                patch("core.live_voice.generate_live_reaction", return_value=""), \
                patch("core.understanding.understand", side_effect=lambda text, source="voice", hints=None: meanings[text]), \
                patch("core.agent_events.emit"), patch("core.agents.observer.attach"), redirect_stdout(out):
            D.run_text_mode(SimpleNamespace(ask=ask, quick_status_reply=lambda said, status, anlam_box=None: ""))
    finally:
        builtins.input = old_input
    text = out.getvalue()
    check(seen.get("cancel") is False and "Mevcut iş bırakıldı" not in text, f"yazılı yolda iş sürer: {text[-400:]}")
    check([e["text"] for e in seen.get("ek", [])] == [NOT_AL], f"yazılı yolda ek kutuda: {seen.get('ek')}")


def yaris_is_anlama_sirasinda_basladi():
    """Kayıttaki zamanlama: ek söz geldiğinde iş henüz defterde yok (anlama başlarken süren iş ""), anlama sürerken
    iş başlıyor → ek yine süren işe girer (taze bakılır); iş kesilip baştan BAŞLAMAZ, nedensiz durdurma yok."""
    _fresh()
    seen, started = {}, threading.Event()
    und_started, job_open = threading.Event(), threading.Event()

    def slow_note():   # anlama sürerken beyin işi açar
        und_started.set()
        job_open.wait(5)
        return _note()

    def before_open():
        und_started.wait(5)

    turn = _tool_turn(seen, started, before_open=before_open)

    def run(text, kw):
        started.set()   # söz iş açılmadan gelir
        threading.Thread(target=lambda: (_wait(lambda: bool(seen.get("job"))), job_open.set()), daemon=True).start()
        return turn(text, kw)

    out, _heard, calls = _voice_run([ARASTIR], {ARASTIR: _research(), NOT_AL: slow_note}, [run],
                                    _interrupts((started, NOT_AL)))
    check(calls == [ARASTIR] and seen["cancel"] is False and "Mevcut iş bırakıldı" not in out
          and "katıldı" not in out, f"iş sürer, baştan başlamaz: {calls} {out[-300:]}")
    check([e["text"] for e in seen.get("ek", [])] == [NOT_AL] and seen["item"].get("ekler") == [NOT_AL],
          f"ek süren işe girdi: {seen.get('ek')} {seen['item']}")


def yaris_beyin_anlama_sirasinda_bitti():
    """Ek söz anlaşılırken beyin turu bitirdi → biten işin cevabı ATILMAZ, iş baştan başlamaz; ek sonraki tur olur."""
    from core.mind import commitments as C

    _fresh()
    seen, started = {}, threading.Event()
    und_started, turn_closed = threading.Event(), threading.Event()

    def slow_note():   # beyin bu sırada son cevabını verip turu kapatır
        und_started.set()
        turn_closed.wait(5)
        time.sleep(0.2)
        return _note()

    def research(text, kw):
        kw["on_lane"]("tool")
        _open_job(text)
        seen["job"], seen["key"] = C.running_id(), _my_key()
        started.set()
        und_started.wait(5)
        REAL_EMIT("tool_finished", task_id=seen["key"], name="web_search", ok=True, status="ok")
        seen["cancel"] = kw["cancel_event"].is_set()
        _close_job("Fiyatları buldum.")
        turn_closed.set()
        return "Fiyatları buldum."

    out, _heard, calls = _voice_run([ARASTIR], {ARASTIR: _research(), NOT_AL: slow_note}, [research, _record(seen)],
                                    _interrupts((started, NOT_AL)))
    check(seen["cancel"] is False and "LUCY > Fiyatları buldum." in out, f"biten işin cevabı atılmaz: {out[-400:]}")
    check(calls == [ARASTIR, NOT_AL], f"ek sonraki tur (iş baştan başlamaz): {calls}")
    job = _item(C, seen["job"])
    check(job.get("status") == "yapıldı" and "ek:" not in job.get("goal", ""), f"biten iş yapıldı, ek yok: {job}")


def yaris_durdur_is_anlama_sirasinda_basladi():
    """CT1 final N1: "Onu boşver, YouTube'u aç." iş defterde açılmadan gelir, iş anlama sürerken başlar → karar ve
    durdurma TAZE süren işle: iş "durduruldu" ve nedeni yazılı (eskiden kimliksiz durdurma → neden None)."""
    from core.mind import commitments as C

    _fresh()
    seen, started = {}, threading.Event()
    und_started, job_open = threading.Event(), threading.Event()
    stop_new = A(anlam="şu anki işi durdurup YouTube'u açmasını istiyor", durum_degisikligi=[{"tur": "durdur"}],
                 hedefler=[H("video", "aç", "YouTube")])

    def slow():
        und_started.set()
        job_open.wait(5)
        return stop_new

    turn = _tool_turn(seen, started, wait_for_ek=False, before_open=lambda: und_started.wait(5))

    def run(text, kw):
        started.set()   # söz iş açılmadan gelir
        threading.Thread(target=lambda: (_wait(lambda: bool(seen.get("job"))), job_open.set()), daemon=True).start()
        return turn(text, kw)

    _out, _heard, calls = _voice_run([ARASTIR], {ARASTIR: _research(), BOSVER: slow}, [run, _record(seen)],
                                     _interrupts((started, BOSVER)))
    neden = f"Eray'ın araya giren yeni isteği: «{BOSVER}»"
    check(seen["cancel"] is True and calls == [ARASTIR, BOSVER], f"iş durur, yeni istek kendi turunda: {calls}")
    check(seen["after"].get("status") == C.STOPPED and seen["after"].get("neden") == neden,
          f"anlama sırasında başlayan iş nedeniyle durduruldu: {seen['after']}")


class _JobHasEk:
    """`_interrupts` olayı: ek süren işin defterine yazılınca 'set' sayılır."""

    def __init__(self, seen):
        self.seen = seen

    def wait(self, sec=5):
        from core.mind import commitments as C

        return _wait(lambda: bool(_item(C, self.seen.get("job", "")).get("ekler")), sec)


def iptalde_ek_defterde_kalir():
    """CT1 final N2: ek süren işe eklendi, beyin okumadan iş durduruldu → ek durdurulan işin defterinde KALIR
    ("devam et"te kaybolmaz); tur sonunda `unextend` yapılmaz."""
    from core.mind import commitments as C

    _fresh()
    seen, started = {}, threading.Event()
    dur = A(anlam="işi durdurmasını istiyor", durum_degisikligi=[{"tur": "durdur"}])
    DUR = "Dur şimdilik."
    _out, _heard, calls = _voice_run([ARASTIR], {ARASTIR: _research(), NOT_AL: _note(), DUR: dur},
                                     [_tool_turn(seen, started, drain=False, wait_for_ek=False)],
                                     _interrupts((started, NOT_AL), (_JobHasEk(seen), DUR)))
    check(seen["cancel"] is True and calls == [ARASTIR], f"iş durdu, ek ayrı tur olmadı: {calls}")
    job = seen["after"]
    check(job.get("status") == C.STOPPED and job.get("ekler") == [NOT_AL] and NOT_AL in str(job.get("goal") or ""),
          f"ek durdurulan işin defterinde kalır: {job}")
    from core.mind import commitments
    final = _item(commitments, seen["job"])
    check(final.get("ekler") == [NOT_AL], f"tur sonunda da düşmez (unextend yok): {final}")


def onayda_dur_ve_konsol_nedeni():
    """Nedensiz durdurma yolları: sesli onay sorusunda "dur" ve konsoldan Ctrl+C defterde nedeniyle yazılır."""
    from core.mind import commitments as C
    from mind import approval, console_io

    _fresh()
    seen, started = {}, threading.Event()

    def writes(text, kw):
        kw["on_lane"]("tool")
        _open_job(text)
        seen["job"] = C.running_id()
        started.set()
        seen["approved"] = kw["on_approval"]("write_file", {"path": "not.txt"})
        seen["item"] = _item(C, seen["job"])
        _close_job("", cancelled=kw["cancel_event"].is_set())
        seen["after"] = _item(C, seen["job"])
        return ""

    stop = approval.ApprovalResult(False, "Eray görevi durdurdu.", stop=True, reply="Dur, yapma.")
    _voice_run([NOT_AL], {NOT_AL: _note()}, [writes], _interrupts(),
               extra=[patch("mind.approval.converse", return_value=stop)])
    want = "Eray onay sorusunda durdurdu: «Dur, yapma.»"
    check(not seen["approved"] and seen["item"].get("neden") == want and seen["after"].get("neden") == want,
          f"onayda dur nedeni: {seen}")

    _fresh()
    hold, opened = threading.Event(), threading.Event()

    def worker():
        with patch("core.agents.observer.attach"), patch("core.agent_events.emit"):
            _open_job(ARASTIR)
        opened.set()
        hold.wait(5)
        _close_job("", cancelled=True)

    th = threading.Thread(target=worker, daemon=True)
    th.start()
    opened.wait(5)
    rid = C.running_id()
    ev = threading.Event()
    threading.Timer(0.3, hold.set).start()
    console_io._interrupt_running({"task": (ev, th, queue.Queue())})
    check(ev.is_set() and _item(C, rid).get("neden") == "Eray konsoldan durdurdu", f"Ctrl+C nedeni: {_item(C, rid)}")


GIZLEN = "Yayında gizlen."
GIZLEN_SAID = "Tamam, gizleniyorum."


def _unclear():
    return A(anlam="yayında gizlenmesini istiyor", guven=0.6, netlestir="Hangi yayın?",
             hedefler=[H("diger", "gizlen", "yayın")])


_clarify_said: list = []   # the `said=` each recorded `_ask_clarification` call got (late path: what she already said)


def _clarify_run(meaning, ask, typed=False):
    """Real `run_voice_mode` for ONE turn of `GIZLEN` (spoken, or typed = from the phone/window: `gate_turn=False`).
    `_ask_clarification` is recorded instead of run. Returns (console, asked [(netlestir, text, note)], lines `_say` voiced)."""
    from mind import dialog_loop as D

    asked, voiced = [], []
    remote = iter([GIZLEN] if typed else [])

    def fake_ask(anlam, text, speaker=None, note="", said=""):
        asked.append((anlam.netlestir, text, note))
        _clarify_said.append(said)
        return anlam.netlestir

    out, _heard, _calls = _voice_run(
        [] if typed else [GIZLEN], {GIZLEN: meaning}, [ask], _interrupts(),
        extra=[patch.object(D, "_ask_clarification", fake_ask), patch.object(D, "_say", side_effect=lambda *a: voiced.append(a[1])),
               patch.object(D, "pop_remote_command", side_effect=lambda: next(remote, None))])
    return out, asked, voiced


def gec_gelen_belirsiz_anlam_sorulur():
    """Live 2026-12-08 22:17 ("Yayında gizlen."): the understanding came after the 3 s wait and read the words as unclear.
    She had already spoken; the turn ended and nothing asked what was meant. Now: her stream line is logged, the answer
    printed once and not voiced twice, and the clarifying question is asked ONCE, told what she already said."""
    _fresh()
    release = threading.Event()

    def late():
        release.wait(10)
        return _unclear()

    def spoke_first(text, kw):   # the loop's gate waits 3 s for the understanding, then lets the chat line go (provisional)
        kw["on_sentence"](GIZLEN_SAID)
        release.set()
        kw["anlam_box"]["ev"].wait(5)
        return GIZLEN_SAID   # what the brain now returns: exactly what she said, recorded

    try:
        out, asked, voiced = _clarify_run(late, spoke_first)
    finally:
        release.set()
    check(f"LUCY (AKIŞ) > {GIZLEN_SAID}" in out, f"her stream line is in the console: {out[-400:]}")
    check(out.count(f"\nLUCY > {GIZLEN_SAID}") == 1 and GIZLEN_SAID not in voiced, f"printed once, not voiced twice: {voiced}")
    check(asked == [("Hangi yayın?", GIZLEN, f"Bu turda zaten şunu söyledin: «{GIZLEN_SAID}»")], f"asked once, with her words: {asked}")


def zamaninda_gelen_belirsiz_anlam_bir_kez_sorulur():
    """The understanding in time says unclear: the turn stops for it (kind "netlestir", `_apply_turn_decision`); the
    late-question path must not ask a second time."""
    _fresh()
    out, asked, _voiced = _clarify_run(_unclear, lambda text, kw: (kw["on_sentence"](GIZLEN_SAID), "")[1])
    check(len(asked) == 1 and asked[0][2] == "" and f"LUCY (AKIŞ) > {GIZLEN_SAID}" not in out,
          f"a gated unclear turn is asked once (no 'already said' note), nothing spoken: {asked}")


def yazili_turda_belirsiz_anlam_sorulur():
    """A typed / phone turn (`gate_turn=False`) is never gated, so its unclear understanding used to be lost the same way."""
    _fresh()
    seen = {}

    def answers(text, kw):
        kw["anlam_box"]["ev"].wait(5)
        seen["cancel"] = kw["cancel_event"].is_set()
        return GIZLEN_SAID

    out, asked, _voiced = _clarify_run(_unclear, answers, typed=True)
    check(asked == [("Hangi yayın?", GIZLEN, f"Bu turda zaten şunu söyledin: «{GIZLEN_SAID}»")], f"typed turn asks once: {asked}")
    _fresh()
    out, asked, _voiced = _clarify_run(lambda: A(anlam="selam veriyor"), answers, typed=True)
    check(asked == [] and f"LUCY > {GIZLEN_SAID}" in out, f"a clear typed turn asks nothing: {asked}")
    _fresh()
    out, asked, _voiced = _clarify_run(lambda: A(kime="baska", anlam="başkasına söylüyor", cevap_gerekir=False), answers, typed=True)
    check(asked == [], f"words that were not for her are never asked about: {asked}")


def erken_gelen_belirsiz_anlam_yazili_turda_once_sorar():
    """T6 review S4: a typed / phone turn whose understanding is ALREADY there and says "unclear" asks first (as a voice turn
    does) instead of answering in chat and asking after: nothing is printed or voiced as an answer, one question, no note."""
    _fresh()
    seen = {}

    def answers(text, kw):
        kw["anlam_box"]["ev"].wait(5)   # the understanding is in before the brain's lane decision
        ok = kw["on_lane"]("chat")
        seen["lane_ok"] = ok
        seen["cancel"] = kw["cancel_event"].is_set()
        return GIZLEN_SAID if ok else ""

    out, asked, voiced = _clarify_run(_unclear, answers, typed=True)
    check(seen.get("lane_ok") is False and seen.get("cancel") is True, f"the lane listener ends the turn for the question: {seen}")
    check(asked == [("Hangi yayın?", GIZLEN, "")] and _clarify_said[-1] == "", f"asked once, before any answer: {asked}")
    check(f"LUCY > {GIZLEN_SAID}" not in out and not voiced, f"no chat answer was shown or voiced first: {voiced}")


def gec_gelen_uyu_ve_kapan_turdan_sonra_uygulanir():
    """T6 review other 4: the understanding missed the 3 s wait and later says "sleep" / "close the program": the chat line that
    was already spoken stays (recorded once); after the turn the verdict is applied through `_apply_turn_decision`."""
    from mind import dialog_loop as D

    for tur, marker in (("uyu", "uyku moduna geçmeni"), ("programi_kapat", "vedalaşıyor")):
        _fresh()
        release = threading.Event()
        live_lines = []   # the event contexts `speak_live_event` got (the loop's own sleep / goodbye lines)

        def late(tur=tur):
            release.wait(10)
            return A(anlam="uyumasını istiyor", guven=0.95, cevap_gerekir=False, durum_degisikligi=[{"tur": tur}])

        def spoke_first(text, kw):
            kw["on_sentence"](GIZLEN_SAID)
            release.set()
            kw["anlam_box"]["ev"].wait(5)
            return GIZLEN_SAID

        try:
            out, _heard, calls = _voice_run(
                [GIZLEN], {GIZLEN: late}, [spoke_first], _interrupts(),
                extra=[patch.object(D, "speak_live_event", side_effect=lambda sp, ctx, *a, **k: live_lines.append(ctx))])
        finally:
            release.set()
        check(f"LUCY (AKIŞ) > {GIZLEN_SAID}" in out and out.count(f"\nLUCY > {GIZLEN_SAID}") == 1,
              f"{tur}: her line is logged and printed once: {out[-300:]}")
        check(len(calls) == 1 and sum(marker in c for c in live_lines) == 1,
              f"{tur}: the late verdict was applied once, after the turn: {live_lines}")


def gec_belirsiz_soru_gercek_netlestirme_kapisindan_gecer():
    """T6 review S3 + the seam test: the REAL `_ask_clarification` (only the model is fake). A late unclear turn where she
    already said something: the model may stay silent ([SESSIZ] -> no second question, her own spoken line is the open
    question), or ask; either way ONE open question, and the first request's door stays on its ledger item."""
    from core.mind import pending as PE
    from perception import remote_input

    # "[SESSIZ]": her explicit choice of silence; "": the model call FAILED (T6b SF2: that is not a choice, she still asks, with
    # the understanding layer's own question)
    for model_line, quiet in (("[SESSIZ]", True), ("Hangi yayın?", False), ("", False)):
        _fresh()
        remote_input.reset_channels_for_tests()
        release, voiced = threading.Event(), []

        def late():
            release.wait(10)
            return _unclear()

        def spoke_first(text, kw):
            kw["on_sentence"](GIZLEN_SAID)
            release.set()
            kw["anlam_box"]["ev"].wait(5)
            return GIZLEN_SAID

        from mind import dialog_loop as D  # noqa: F401 — the loop module is imported by `_voice_run`; the real gate is turn_control's

        try:
            out, _heard, calls = _voice_run(
                [GIZLEN], {GIZLEN: late}, [spoke_first], _interrupts(),
                extra=[patch("core.live_voice.generate_live_reaction", return_value=model_line),
                       patch("mind.turn_control._say", side_effect=lambda sp, text, where="", **k: voiced.append(text))])
        finally:
            release.set()
        qs = [q for q in PE.get_open() if q.kind == "netlestirme"]
        check(len(qs) == 1, f"exactly one open clarification: {[q.about for q in qs]}")
        asked_line = GIZLEN_SAID if quiet else (model_line or "Hangi yayın?")
        check(asked_line in qs[0].about, f"the open question carries the line that was really said: {qs[0].about}")
        check(out.count("LUCY (NETLEŞTİRME) >") == (0 if quiet else 1) and voiced == ([] if quiet else [asked_line]),
              f"quiet={quiet}: no second question when she already asked it; a failed call still asks: {voiced}")
        job = next(x for x in C_items() if x.get("soru_id") == qs[0].id)
        check(job["status"] == "netleştirme bekliyor" and job.get("kanal") == "ses", f"the ledger item keeps the door: {job}")


def C_items():
    from core.mind import commitments as C

    return list(C._ITEMS)


def belirsiz_tekrarla_araya_girince_ilk_cevap_tekrarlanmaz():
    """T6 review S5 (test 6): "Efendim?" with an unclear addressee while her turn runs (its own understanding not here yet):
    it used to be "ekle" -> a JOINED re-run of the first request (her whole first answer again). Now it is a status question
    ("durum"): her turn and speech are not cut, nothing is joined or re-run, and the words stay a fact she heard (the
    `overheard` record keeps them with their unclear addressee) instead of a turn of their own."""
    from core.understanding import overheard

    _fresh()
    overheard.reset_for_tests()
    release, started, seen = threading.Event(), threading.Event(), {}
    efendim = "Efendim?"

    def late():
        release.wait(10)
        return _research()

    def first(text, kw):
        started.set()
        time.sleep(1.0)   # the loop reads the interjection meanwhile
        seen["cancel"] = kw["cancel_event"].is_set()
        return "Önce bir bakayım."

    unclear_repeat = A(kime="belirsiz", guven=0.6, anlam="kime olduğu belirsiz, tekrar istiyor",
                       hizli_eylem=[{"ad": "tekrarla", "nesne": ""}])
    try:
        out, heard, calls = _voice_run([ARASTIR], {ARASTIR: late, efendim: unclear_repeat},
                                       [first, _record(seen)], _interrupts((started, efendim)))
    finally:
        release.set()
    check(seen.get("cancel") is False, "the running turn (and her speech) was not cut for the unclear 'Efendim?'")
    check(not any(ARASTIR in c and efendim in c for c in calls), f"never joined with the first request: {calls}")
    check("Ek isteğin bu isteğe katıldı" not in out, "no joined re-run was announced")
    check(calls == [ARASTIR], f"the first request ran once and the repeat opened no turn: {calls}")
    check(any(e["soz"] == efendim and e["kime"] == "belirsiz" for e in overheard.recent()),
          f"the words stay a fact she heard, with their unclear addressee: {overheard.recent()}")


def belirsiz_anlam_iptal_ve_arac_seridinde_sorulmaz():
    _fresh()

    def cancelled(text, kw):
        kw["anlam_box"]["ev"].wait(5)
        kw["cancel_event"].set()
        return ""

    out, asked, _voiced = _clarify_run(_unclear, cancelled, typed=True)
    check(asked == [], f"a cancelled turn asks nothing: {asked}")
    _fresh()

    release = threading.Event()

    def late():
        release.wait(10)
        return _unclear()

    def tool_turn(text, kw):
        kw["on_lane"]("tool")   # the lane was decided before the understanding arrived (T6 S4: an early one would have asked)
        release.set()
        kw["anlam_box"]["ev"].wait(5)
        return "Gizledim."

    try:
        out, asked, _voiced = _clarify_run(late, tool_turn, typed=True)
    finally:
        release.set()
    check(asked == [], f"a turn that entered the tool lane asks nothing: {asked}")


KENARA = "Biraz kenara çekil."
KENARA_SAID = "Tamam, kenara çekiliyorum."
_QUICK_OK = [{"ad": "git", "nesne": "kenara_cekil", "ok": True, "sonuc": "yürüdü"}]
_QUICK_BAD = [{"ad": "git", "nesne": "kenara_cekil", "ok": False, "sonuc": "ayakta değilsin (önce kalkman gerekir)"}]


def _quick(*actions):
    return A(anlam="kenara çekilmesini istiyor", hizli_eylem=[dict(ad=a, nesne=n) for a, n in actions])


def _quick_run(meaning, ask, typed=False, result=_QUICK_OK, line="", asks=None, rollback=True):
    """Real `run_voice_mode` for ONE turn of `KENARA` (spoken, or typed). `core.understanding.turn.run_quick` is recorded
    instead of run. Returns (console, run_quick calls [names of the actions it got], voiced [(text, kwargs)], live prompts).
    `rollback` (default): `beden.anlama_oynatir` on, the quick lane still does a `git` / `beden` item (the late-quick path these
    cases cover); False = the default, where those items are her own tags' (`gesture.asks_body`)."""
    from mind import dialog_loop as D

    if rollback:
        with patch.dict(os.environ, {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}):
            return _quick_run(meaning, ask, typed, result, line, asks, rollback=False)

    ran, voiced, prompts = [], [], []
    remote = iter([KENARA] if typed else [])

    def fake_quick(anlam):
        ran.append([f"{h.ad} {h.nesne}".strip() for h in anlam.hizli_eylem])
        return list(result)

    def fake_live(prompt, fallback=""):
        prompts.append(prompt)
        return line

    out, _heard, _calls = _voice_run(
        [] if typed else [KENARA], {KENARA: meaning}, asks or [ask], _interrupts(),
        extra=[patch("core.understanding.turn.run_quick", fake_quick), patch("core.live_voice.generate_live_reaction", fake_live),
               patch.object(D, "_say", side_effect=lambda *a, **k: voiced.append((a[1], k))),
               patch.object(D, "pop_remote_command", side_effect=lambda: next(remote, None))])
    return out, ran, voiced, prompts


def _said_then_understood(release, cancelled=None):
    """The brain's chat line goes out, THEN the understanding lands (`release`), as when the 3 s wait was missed."""
    def ask(text, kw):
        kw["on_sentence"](KENARA_SAID)
        release.set()
        kw["anlam_box"]["ev"].wait(5)
        if cancelled is not None:
            cancelled.append(kw["cancel_event"].is_set())
        return KENARA_SAID
    return ask


def gec_gelen_hizli_is_bir_kez_ve_sessiz_yapilir():
    """Live 2026-12-12 (review T6c Q3): the understanding of "biraz kenara çekil" came after the chat line started, so nothing
    applied the quick action: she said "tamam" and did not move. Now the loop runs it ONCE after the turn, speaks nothing
    more (she already spoke), for a spoken and a typed turn alike."""
    for typed in (False, True):
        _fresh()
        release = threading.Event()

        def late():
            release.wait(10)
            return _quick(("git", "kenara_cekil"))

        try:
            out, ran, voiced, prompts = _quick_run(late, _said_then_understood(release), typed=typed)
        finally:
            release.set()
        check(out.count(f"\nLUCY > {KENARA_SAID}") == 1, f"typed={typed}: her line is printed once: {out[-300:]}")
        check(ran == [["git kenara_cekil"]], f"typed={typed}: the late quick action ran exactly once: {ran}")
        check(voiced == [] and prompts == [], f"typed={typed}: nothing more is spoken or generated on success: {voiced} {prompts}")


def govde_istegi_hizli_yola_girmez():
    """1d (the fold, default): "biraz kenara çekil" is her own `[yuru:]` tag's, spoken or typed, early or late understanding: the
    loop never runs it as a quick action (`run_quick` is not even asked), her chat line is printed once."""
    for typed in (False, True):
        _fresh()
        release = threading.Event()

        def late():
            release.wait(10)
            return _quick(("git", "kenara_cekil"))

        try:
            out, ran, voiced, prompts = _quick_run(late, _said_then_understood(release), typed=typed, rollback=False)
        finally:
            release.set()
        check(out.count(f"\nLUCY > {KENARA_SAID}") == 1, f"typed={typed}: her line is printed once: {out[-300:]}")
        check(ran == [], f"typed={typed}: the quick lane never ran the walk: {ran}")
        check(not [v for v in voiced if v[0] != KENARA_SAID] and not prompts, f"typed={typed}: nothing else was said: {voiced} {prompts}")


def gec_gelen_hizli_basarisizsa_gercek_sonuc_ona_ulasir():
    """The late quick action could not be done after she said "tamam": the true outcome is a fact for her next turn (action
    ledger: "yaptım DEME") AND one short deferred line (`_say(..., interrupt=False)`: never cuts what is playing)."""
    from core.mind import action_ledger

    for typed in (False, True):
        _fresh()
        action_ledger.reset()
        release = threading.Event()

        def late():
            release.wait(10)
            return _quick(("git", "kenara_cekil"))

        try:
            out, ran, voiced, prompts = _quick_run(late, _said_then_understood(release), typed=typed, result=_QUICK_BAD,
                                                   line="Yapamadım, ayakta değilim.")
        finally:
            release.set()
        check(ran == [["git kenara_cekil"]], f"typed={typed}: ran once: {ran}")
        fails = action_ledger.recent_failures(60)
        check(any(f["id"] == "git kenara_cekil" and "ayakta değilsin" in f["reason"] for f in fails),
              f"typed={typed}: the true failure is a fact for her next turn: {fails}")
        check(voiced == [("Yapamadım, ayakta değilim.", {"interrupt": False})],
              f"typed={typed}: one deferred correction that does not cut the speech: {voiced}")
        check(len(prompts) == 1 and "ayakta değilsin" in prompts[0] and "yaptım deme" in prompts[0].lower(),
              f"typed={typed}: her line is made from the real outcome: {prompts}")
    action_ledger.reset()


def yazili_turda_akis_ortasinda_gelen_anlam_cevabi_kesmez():
    """Review T6c should-fix: a typed turn whose understanding lands MID-stream (a sentence already spoken) used to cancel the
    half-spoken answer and then speak a reaction over it. Now the answer finishes and the late path applies the action once."""
    _fresh()
    release, seen = threading.Event(), {}

    def late():
        release.wait(10)
        return _quick(("git", "kenara_cekil"))

    def ask(text, kw):
        kw["on_sentence"]("Tamam.")
        release.set()
        kw["anlam_box"]["ev"].wait(5)
        kw["on_sentence"]("Kenara çekiliyorum.")
        seen["cancel"] = kw["cancel_event"].is_set()
        return "Tamam. Kenara çekiliyorum."

    try:
        out, ran, voiced, _p = _quick_run(late, ask, typed=True)
    finally:
        release.set()
    check(seen["cancel"] is False and out.count("LUCY (AKIŞ) >") == 2, f"the half-spoken answer is not cut: {seen} {out[-300:]}")
    check(ran == [["git kenara_cekil"]] and voiced == [], f"applied once after the turn, no speech over her: {ran} {voiced}")


def gec_hizli_tekrarla_uygulanmaz_ve_kalan_is_yapilir():
    """A late `tekrarla` would speak (the last line again): never applied late; the other action of the same turn still is."""
    for actions, want in ((((("tekrarla", ""),)), []), (((("tekrarla", ""), ("git", "kenara_cekil"))), [["git kenara_cekil"]])):
        _fresh()
        release = threading.Event()

        def late(actions=actions):
            release.wait(10)
            return _quick(*actions)

        try:
            out, ran, voiced, _p = _quick_run(late, _said_then_understood(release))
        finally:
            release.set()
        check(ran == want and voiced == [], f"{actions}: late run {ran}, spoken {voiced}")


def gec_hizli_arac_seridinde_yinelenmez():
    """She called `need_hands` and the late understanding escalated to the tool lane: the tool lane does the work, so the late
    path must not run the quick action a second time."""
    _fresh()
    release = threading.Event()

    def late():
        release.wait(10)
        return _quick(("ses_kis", ""))

    def tool_after_speech(text, kw):
        kw["on_sentence"](KENARA_SAID)
        release.set()
        kw["anlam_box"]["ev"].wait(5)
        kw["on_lane"]("tool")
        return "Sesi kıstım."

    try:
        out, ran, voiced, _p = _quick_run(late, tool_after_speech)
    finally:
        release.set()
    check(ran == [] and not [v for v in voiced if v[1].get("interrupt") is False],
          f"the tool lane did it; no late quick run, no late line: {ran} {voiced}")


def thin_voice_entry():
    """Same words and registered channel. Only a fresh remote command can skip the reading."""
    from mind import dialog_loop as D

    for remote, enabled, direct in ((False, True, False), (True, False, False), (True, True, True)):
        _fresh()
        text = "Lucy, programı kapat."
        commands = iter([text] if remote else [])
        seen, lines = [], []
        meaning = A(guven=0.99, cevap_gerekir=False, durum_degisikligi=[{"tur": "programi_kapat"}])

        def ask(words, kw):
            b = kw["anlam_box"]
            seen.append(bool(b.get("direct")))
            if b.get("direct"):
                b["request_control"] = True
            else:
                b["ev"].wait(4)
                kw["on_lane"]("chat")
            return ""

        _, heard, _ = _voice_run(
            [] if remote else [text], {text: meaning}, [ask, ask], _interrupts(),
            extra=[patch.dict(os.environ, JARVIS_THIN_CORE_ENABLED=str(int(enabled))),
                   patch("perception.remote_input.channel_of", return_value="qt"),
                   patch("core.listening.state", return_value={"uyuyor": False}),
                   patch("core.understanding.overheard.overhearing", return_value=False),
                   patch.object(D, "pop_remote_command", side_effect=lambda: next(commands, None)),
                   patch.object(D, "speak_live_event", side_effect=lambda sp, ctx, *a, **k: lines.append(ctx))])
        check(seen == ([True, False] if direct else [False]), f"entry remote={remote} enabled={enabled}: {seen}")
        check(heard == [text], f"one reading for the original request: {heard}")
        if direct or not remote:
            check(sum("vedalaşıyor" in line for line in lines) == 1, f"one close decision: {lines}")


def main():
    thin_voice_entry()
    govde_istegi_hizli_yola_girmez()
    gec_gelen_hizli_is_bir_kez_ve_sessiz_yapilir()
    gec_gelen_hizli_basarisizsa_gercek_sonuc_ona_ulasir()
    yazili_turda_akis_ortasinda_gelen_anlam_cevabi_kesmez()
    gec_hizli_tekrarla_uygulanmaz_ve_kalan_is_yapilir()
    gec_hizli_arac_seridinde_yinelenmez()
    gec_gelen_belirsiz_anlam_sorulur()
    zamaninda_gelen_belirsiz_anlam_bir_kez_sorulur()
    yazili_turda_belirsiz_anlam_sorulur()
    erken_gelen_belirsiz_anlam_yazili_turda_once_sorar()
    gec_gelen_uyu_ve_kapan_turdan_sonra_uygulanir()
    gec_belirsiz_soru_gercek_netlestirme_kapisindan_gecer()
    gec_soru_calan_cevabi_kesmez()
    belirsiz_tekrarla_araya_girince_ilk_cevap_tekrarlanmaz()
    belirsiz_anlam_iptal_ve_arac_seridinde_sorulmaz()
    ek_kutusu_temel()
    defter_ek_ve_neden()
    beyin_eki_okur()
    speech_stops_pending_action()
    idle_cut_respects_controls()
    arac_turunda_ekle()
    spekulatif_turda_ekle()
    sohbette_yeni_soru_ustune_gecer()
    baskasina_sozden_sonra_lucyye_soz_kaybolmaz()
    ek_turdan_sonra_gelirse_kaybolmaz()
    belirsiz_artik_ek_sonraki_turda_kapili_kosar()
    durdurma_nedeni()
    vazgec_ek_degil()
    bayat_bekletme_yok()
    hizli_basarisiz_is_olmez()
    duraklatilmis_iste_ek()
    yazili_yolda_ekle()
    yaris_is_anlama_sirasinda_basladi()
    yaris_beyin_anlama_sirasinda_bitti()
    yaris_durdur_is_anlama_sirasinda_basladi()
    iptalde_ek_defterde_kalir()
    onayda_dur_ve_konsol_nedeni()
    print(f"CT1 EK KUTUSU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
