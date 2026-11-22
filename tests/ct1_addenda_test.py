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

for _k in [k for k in os.environ if k.endswith("_API_KEY") or k.endswith("_API_KEYS")]:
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

    def start_stream(self):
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


def _voice_run(main_said, meanings, asks, task_said, extra=()):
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
            if abort_event is not None:   # görev sürerken araya giren söz
                return task_said(abort_event, wake_event)
            if main_q:
                return main_q.pop(0)
            raise KeyboardInterrupt

    def understand(text, source="voice", hints=None):
        heard.append(text)
        m = meanings[text]
        return m() if callable(m) else m

    def ask(text, *a, **kw):
        calls.append(text)
        return asks[len(calls) - 1](text, kw)

    jarvis = SimpleNamespace(ask=ask, quick_status_reply=lambda said, status: "", last_reply=lambda: "",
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
               ok_tool=False):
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
        if wait_for_ek:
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
            D.run_text_mode(SimpleNamespace(ask=ask, quick_status_reply=lambda said, status: ""))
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


def main():
    ek_kutusu_temel()
    defter_ek_ve_neden()
    beyin_eki_okur()
    arac_turunda_ekle()
    spekulatif_turda_ekle()
    sohbette_yeni_soru_ustune_gecer()
    ek_turdan_sonra_gelirse_kaybolmaz()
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
