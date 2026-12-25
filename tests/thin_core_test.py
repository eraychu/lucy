"""Real-behaviour tests for the thin-core direct turn, post-turn deferral and first local tool route."""
import inspect
import json
import os
import queue
import shutil
import sys
import tempfile
import threading
import uuid
from contextlib import ExitStack, contextmanager
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

_TMP = os.path.join(tempfile.gettempdir(), f"jarvis_thin_core_test_{os.getpid()}_{uuid.uuid4().hex[:8]}")
os.mkdir(_TMP, 0o777)
_DATA_DIR = os.path.join(_TMP, "data")
_LOG_DIR = os.path.join(_TMP, "logs")
os.makedirs(_DATA_DIR, exist_ok=True)
os.makedirs(_LOG_DIR, exist_ok=True)
os.environ["JARVIS_DATA_ROOT"] = _DATA_DIR
os.environ["JARVIS_LOG_DIR"] = _LOG_DIR
os.environ["JARVIS_DB_PATH"] = os.path.join(_DATA_DIR, "jarvis.db")
os.environ["JARVIS_API_TOKEN_FILE"] = os.path.join(_DATA_DIR, "api_token.txt")
os.environ["LUCY_DEV_PAID"] = "0"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"
os.environ.pop("JARVIS_THIN_CORE_ENABLED", None)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import brain as B, brain_agent as BA, brain_context as BC, config, thin_core, understanding  # noqa: E402
from core.mind import commitments as mind_commitments  # noqa: E402
from core.turn import lean_context, speech  # noqa: E402
from mind import turn_control as tc  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    if not cond:
        raise AssertionError(msg)
    PASS += 1


def A(**over):
    from core.understanding.schema import parse

    base = {
        "kime": "lucy",
        "anlam": "Eray bir şey istiyor",
        "guven": 0.9,
        "cevap_gerekir": True,
        "bekleyen_sorular": [],
        "durum_degisikligi": [],
        "hedefler": [],
        "hizli_eylem": [],
    }
    base.update(over)
    a = parse(json.dumps(base, ensure_ascii=False))
    assert a is not None
    return a


def H(yetenek, eylem="yap", nesne="", guncel=False, kisitlar=()):
    return {
        "eylem": eylem,
        "nesne": nesne,
        "yetenek": yetenek,
        "guncel": guncel,
        "kisitlar": list(kisitlar),
    }


@contextmanager
def eligible_env(*, returns=None, side_effects=None):
    defaults = {
        "core.config.get": True,
        "perception.remote_input.channel_of": "qt",
        "core.understanding.enabled": True,
        "core.claudetest.active": False,
        "core.listening.state": {"uyuyor": False},
        "core.understanding.overheard.overhearing": False,
        "core.mind.pending.get_open": None,
        "core.mind.commitments.open_jobs": [],
        "core.mind.commitments.running_id": None,
        "core.mind.commitments.mission_items": [],
        "core.mind.gesture.begin_exchange": None,
    }
    ret = {**defaults, **(returns or {})}
    se = dict(side_effects or {})
    with ExitStack() as stack:
        mocks = {}
        for target, val in ret.items():
            if target in se:
                continue
            mocks[target] = stack.enter_context(patch(target, return_value=val))
        for target, effect in se.items():
            mocks[target] = stack.enter_context(patch(target, side_effect=effect))
        yield mocks


class _Msg:
    def __init__(self, content):
        self.content = content
        self.tool_calls = None


def _fake_jarvis(stream_fn, calls):
    j = object.__new__(B.Jarvis)
    j._closed = False
    j._agent_local = threading.local()
    j._session_min_id = 0
    j._learn_queue = queue.Queue()
    j._learn_client = object()
    j.available_tools = []
    j.mcp_tool_names = set()
    from core.brain_tools import BUILTIN_TOOL_DEFINITIONS, EXTRA_AUTONOMOUS_DEFS

    j.tool_definitions = list(BUILTIN_TOOL_DEFINITIONS) + list(EXTRA_AUTONOMOUS_DEFS)
    j.scheduler = SimpleNamespace(list_jobs=lambda limit=6: [])
    j.tasks = SimpleNamespace(list_tasks=lambda: [])
    j._wants_job_management = lambda message: (_ for _ in ()).throw(AssertionError("kelime yönetim kapısı"))
    j._stream_completion = stream_fn

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=_Msg("Hangi videoyu istiyorsun?"))])

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._execute_tool = lambda name, args, question="": (
        calls.append({"prefetch": name, "args": args}) or "1. Elraenn — GTA VI BÖLÜM 2 (bugün)"
    )
    return j


def _patched(fn):
    with patch.object(B, "route_request", side_effect=AssertionError("router çağrılmamalı")), \
         patch("core.fast_lane.classify", side_effect=AssertionError("fast_lane çağrılmamalı")), \
         patch("core.tool_policy.advice", side_effect=AssertionError("kelime araç kuralı çağrılmamalı")), \
         patch.object(B, "get_history", return_value=[]), \
         patch.object(B, "save_message") as save, \
         patch.object(BA, "save_message", save), \
         patch.object(B, "format_memory_context", return_value=""), \
         patch.object(BC, "format_self_awareness_context", return_value=""), \
         patch.object(BC, "get_runtime_summary", return_value=""), \
         patch.object(B._mood, "tick_turn"), \
         patch.object(B._mood, "on_user_message", return_value={}), \
         patch.object(B._mood, "emotion_axes", return_value={}), \
         patch.object(B._mood, "on_lucy_reply"), \
         patch("core.emotion_sync.push"), \
         patch("core.agents.critic.evaluate"), \
         patch("core.agents.observer.attach"), \
         patch("core.agent_events.emit"), \
         patch("core.hands.computer_tool.brain_model", return_value=""), \
         patch("core.hands.computer_tool.enabled", return_value=False):
        out = fn()
        return out, save


def test_config_switch():
    try:
        os.environ.pop("JARVIS_THIN_CORE_ENABLED", None)
        check(config.get("thin_core.enabled") is True, "env yokken thin_core.enabled True olmalı")
        check(config.source("thin_core.enabled") == "default", "env yokken kaynak default olmalı")
        os.environ["JARVIS_THIN_CORE_ENABLED"] = "0"
        check(config.get("thin_core.enabled") is False, "env=0 thin_core.enabled False olmalı")
        check(config.source("thin_core.enabled") == "env", "env=0 kaynak env olmalı")
        check(thin_core.start_direct_turn("merhaba") is None, "anahtar kapalıyken doğrudan tur yok")
        os.environ["JARVIS_THIN_CORE_ENABLED"] = "1"
        check(config.get("thin_core.enabled") is True, "env=1 thin_core.enabled True olmalı")
        check(config.source("thin_core.enabled") == "env", "env=1 kaynak env olmalı")
        os.environ.pop("JARVIS_THIN_CORE_ENABLED", None)
        check(config.get("thin_core.enabled") is True, "env silinince varsayılan True olmalı")
        check(config.source("thin_core.enabled") == "default", "env silinince kaynak default olmalı")
    finally:
        os.environ.pop("JARVIS_THIN_CORE_ENABLED", None)


def test_eligible_direct_turn():
    with eligible_env() as m:
        b = thin_core.start_direct_turn("merhaba")
        check(b is not None, "uygun typed metin doğrudan kutu döndürmeli")
        check(b["ev"].is_set() is True, "doğrudan kutunun ev'i hazır set olmalı")
        check(b["anlam"] is None, "doğrudan kutuda anlam henüz yok")
        check(b["applied"] == [], "doğrudan kutuda applied boş")
        check(b["gorev_cevabi"] == [], "doğrudan kutuda görev cevabı boş")
        check(callable(b["direct"]), "doğrudan kutuda direct çağrılabilir olmalı")
        check(m["core.mind.gesture.begin_exchange"].call_count == 1, "uygun turda begin_exchange bir kez")
        check(m["perception.remote_input.channel_of"].call_args.args == ("merhaba",),
              "kanal metinle sorulmalı")

    with eligible_env(returns={"perception.remote_input.channel_of": "http"}) as m:
        b = thin_core.start_direct_turn("merhaba")
        check(b is not None and callable(b["direct"]), "http kanalı da doğrudan tura uygun")
        check(m["core.mind.gesture.begin_exchange"].call_count == 1, "http turunda begin_exchange bir kez")

    def assert_fallback(label, text="merhaba", hints=None, returns=None, side_effects=None,
                        active_calls=None):
        with eligible_env(returns=returns, side_effects=side_effects) as m:
            got = thin_core.start_direct_turn(text, hints=hints)
            gesture_calls = m["core.mind.gesture.begin_exchange"].call_count
            actual_active = m["core.claudetest.active"].call_count
        check(got is None, f"{label}: doğrudan tur None dönmeli")
        check(gesture_calls == 0, f"{label}: begin_exchange çağrılmamalı")
        if active_calls is not None:
            check(actual_active == active_calls,
                  f"{label}: claudetest.active {active_calls} kez çağrılmalı, {actual_active} oldu")

    open_status = next(iter(mind_commitments.OPEN_STATES))
    assert_fallback("hints", hints=["x"])
    assert_fallback("boş metin", text="   ")
    assert_fallback("voice kanalı", returns={"perception.remote_input.channel_of": "voice"})
    assert_fallback("başka kanal", returns={"perception.remote_input.channel_of": "other"})
    assert_fallback("boş kanal", returns={"perception.remote_input.channel_of": ""})
    assert_fallback("anlam kapalı", returns={"core.understanding.enabled": False})
    assert_fallback("config kapalı", returns={"core.config.get": False})
    assert_fallback("claudetest.active()", side_effects={"core.claudetest.active": [True]},
                    active_calls=1)
    assert_fallback("claudetest.active(text)", side_effects={"core.claudetest.active": [False, True]},
                    active_calls=2)
    assert_fallback("uyuyor", returns={"core.listening.state": {"uyuyor": True}})
    assert_fallback("dinliyor", returns={"core.understanding.overheard.overhearing": True})
    assert_fallback("bekleyen soru", returns={"core.mind.pending.get_open": [{"id": 1}]})
    assert_fallback("açık iş", returns={"core.mind.commitments.open_jobs": [{"id": 1}]})
    assert_fallback("çalışan iş", returns={"core.mind.commitments.running_id": "job-1"})
    assert_fallback("açık görev",
                    returns={"core.mind.commitments.mission_items": [
                        {"kind": "gorev", "status": open_status}]})

    with eligible_env(returns={"core.mind.commitments.mission_items": [
            {"kind": "gorev", "status": "kapali"},
            {"kind": "baska", "status": open_status}]}) as m:
        b = thin_core.start_direct_turn("merhaba")
        check(b is not None and callable(b["direct"]),
              "kapalı görev ve başka açık madde doğrudan turu engellememeli")
        check(m["core.mind.gesture.begin_exchange"].call_count == 1,
              "engellemeyen maddelerde begin_exchange bir kez")


def test_take_understanding():
    sentinel = {"ev": threading.Event()}
    with eligible_env(), \
         patch.object(thin_core, "start_direct_turn", side_effect=AssertionError("typed doğrudan çağrılmamalı")), \
         patch.object(tc, "_start_understanding", return_value=sentinel) as start:
        out = tc._take_understanding({}, "merhaba", hints={"x": 1}, typed=True)
        check(out is sentinel, "typed turda standart anlama kutusu dönmeli")
        check(start.call_count == 1 and start.call_args.args == ("merhaba",)
              and start.call_args.kwargs == {"hints": {"x": 1}, "typed": True},
              "typed tur standart anlamaya hints ile gitmeli")

    with eligible_env(), \
         patch.object(thin_core, "start_direct_turn", side_effect=AssertionError("typed doğrudan çağrılmamalı")), \
         patch.object(lean_context, "enabled", return_value=True), \
         patch.object(tc, "_start_understanding", return_value=sentinel) as start:
        out = tc._take_understanding({}, "merhaba", typed=True)
        check(out is sentinel and start.call_count == 1, "lean açıkken de typed standart anlama yolundan dönmeli")

    carried = {"text": "merhaba", "box": sentinel}
    got = tc._take_understanding(carried, "merhaba", typed=True)
    check(got is sentinel, "eşleşen carried kutusu aynen dönmeli")
    check(carried == {}, "carried sözlüğü temizlenmeli")

    with eligible_env(returns={"core.listening.state": {"uyuyor": True}}), \
         patch.object(tc, "_start_understanding", return_value=sentinel) as start:
        carried = {"text": "başka", "box": {"ev": threading.Event()}}
        got = tc._take_understanding(carried, "merhaba", typed=True)
        check(got is sentinel, "uygunsuz typed turda anlam yolu dönmeli")
        check(carried == {}, "uygunsuz carried da temizlenmeli")
        check(start.call_count == 1, "fallback _start_understanding bir kez çağrılmalı")
        check(start.call_args.args == ("merhaba",), "fallback metinle çağrılmalı")

    with eligible_env(returns={"core.listening.state": {"uyuyor": True}}), \
         patch.object(tc, "_start_understanding", return_value=sentinel) as start:
        got = tc._take_understanding({}, "merhaba", typed=True)
        check(got is sentinel and start.call_count == 1, "uygunsuz typed tur fallback'e düşmeli")

    with patch.object(thin_core, "start_direct_turn", side_effect=AssertionError("doğrudan çağrılmamalı")), \
         patch.object(tc, "_start_understanding", return_value=sentinel) as start:
        got = tc._take_understanding({}, "merhaba", hints={"x": 1}, typed=False)
        check(got is sentinel, "typed=False anlam yolundan dönmeli")
        check(start.call_count == 1 and start.call_args.kwargs == {"hints": {"x": 1}, "typed": False},
              "typed=False hints anlam yoluna geçmeli")

    with patch.object(thin_core, "start_direct_turn", side_effect=AssertionError("typed doğrudan çağrılmamalı")), \
         patch.object(tc, "_start_understanding", side_effect=RuntimeError("boom")), \
         patch.object(tc, "_swallowed") as swallowed:
        try:
            tc._take_understanding({}, "merhaba", typed=True)
            raised = False
        except RuntimeError:
            raised = True
        check(raised and swallowed.call_count == 0,
              "typed anlama hatası yutulmadan çıkmalı; doğrudan thin-core çağrılmamalı")

    meaning = A()
    done = threading.Event()
    events = []

    def note_acquaintance(*args, **kwargs):
        events.append(("acq", args))

    def note_company(*args, **kwargs):
        events.append(("comp", args))
        done.set()

    with patch.object(lean_context, "enabled", return_value=False), \
         patch.object(understanding, "understand", return_value=meaning) as understand_spy, \
         patch("core.claudetest.active", return_value=False) as active_spy, \
         patch("core.understanding.turn_facts._spoken", return_value=False) as spoken_spy, \
         patch("core.understanding.turn_facts.note") as facts_note, \
         patch("core.understanding.overheard.note", return_value="not") as overheard_note, \
         patch("core.understanding.overheard.remember") as overheard_remember, \
         patch("core.mind.gesture.begin_exchange") as begin_exchange, \
         patch("core.mind.gesture.note_body_request") as body_request, \
         patch.object(tc, "_apply_changes", return_value=["uyu"]) as apply_changes, \
         patch.object(tc, "_answer_missions", return_value=["cevap"]) as answer_missions, \
         patch.object(tc, "_apply_feelings") as apply_feelings, \
         patch.object(tc, "_apply_will") as apply_will, \
         patch.object(tc, "_lat_mark") as lat_mark, \
         patch.object(tc, "_note_acquaintance", side_effect=note_acquaintance) as acquaintance_spy, \
         patch.object(tc, "_note_company", side_effect=note_company) as company_spy:
        result = tc._start_understanding("merhaba", hints={"x": 1})
        check(result["ev"].wait(2), "anlam kutusunun ev'i set olmalı")
        check(done.wait(2), "anlam sonrası şirket adımı çalışmalı")
        check(result["anlam"] is meaning, "anlam kutusuna anlam yazılmalı")
        check(result["applied"] == ["uyu"], "uygulanan değişiklikler kutuda")
        check(result["gorev_cevabi"] == ["cevap"], "görev cevabı kutuda")
        check(understand_spy.call_count == 1, "understand bir kez çağrılmalı")
        ucall = understand_spy.call_args
        check(ucall.args == ("merhaba",) and ucall.kwargs.get("source") == "yazi",
              "typed anlam kaynağı yazi olmalı")
        check(ucall.kwargs.get("hints") == {"x": 1}, "hints anlama geçmeli")
        check(active_spy.call_count == 2 and spoken_spy.call_count == 1,
              "claudetest iki kez, _spoken bir kez çağrılmalı")
        check(begin_exchange.call_count == 1, "begin_exchange bir kez çağrılmalı")
        check(facts_note.call_args.args == ("merhaba", meaning), "turn_facts notu yazılmalı")
        check(overheard_note.call_args.args == ("merhaba", meaning)
              and overheard_note.call_args.kwargs.get("spoken") is False,
              "overheard notu yazılı kaynakla işlenmeli")
        check(overheard_remember.call_args.args == ("not", meaning), "overheard hatırlanmalı")
        check(apply_changes.call_args.args == (meaning, "merhaba")
              and apply_changes.call_args.kwargs == {"running": None},
              "_apply_changes anlamla çağrılmalı")
        check(body_request.call_args.args == (meaning, "merhaba"), "gövde isteği not edilmeli")
        check(answer_missions.call_args.args == (meaning,), "görev cevabı işlenmeli")
        check(apply_feelings.call_args.args == (meaning, "merhaba"), "duygular uygulanmalı")
        check(apply_will.call_count == 1 and apply_will.call_args.args[:2] == (meaning, "merhaba")
              and isinstance(apply_will.call_args.args[2], float), "irade zamanla uygulanmalı")
        heard_at = apply_will.call_args.args[2]
        check(acquaintance_spy.call_args.args == (meaning, "merhaba", ["uyu"], heard_at),
              "tanışıklık uygulanan ve zamanla not edilmeli")
        check(company_spy.call_args.args == (meaning, "merhaba"), "şirket notu anlamla yazılmalı")
        lat_names = [c.args[0] for c in lat_mark.call_args_list]
        check("anlam_model_done" in lat_names and "anlam_done" in lat_names,
              "anlam gecikme işaretleri bırakılmalı")

    done_none = threading.Event()

    def company_none(*args, **kwargs):
        done_none.set()

    with patch.object(lean_context, "enabled", return_value=False), \
         patch.object(understanding, "understand", return_value=None) as understand_none, \
         patch("core.claudetest.active", return_value=False), \
         patch("core.understanding.turn_facts._spoken", return_value=False), \
         patch("core.understanding.turn_facts.note") as facts_none, \
         patch("core.understanding.overheard.note") as overheard_none, \
         patch("core.understanding.overheard.remember") as remember_none, \
         patch("core.mind.gesture.begin_exchange") as begin_none, \
         patch("core.mind.gesture.note_body_request") as body_none, \
         patch.object(tc, "_apply_changes") as changes_none, \
         patch.object(tc, "_answer_missions") as missions_none, \
         patch.object(tc, "_apply_feelings") as feelings_none, \
         patch.object(tc, "_apply_will") as will_none, \
         patch.object(tc, "_lat_mark"), \
         patch.object(tc, "_note_acquaintance") as acquaintance_none, \
         patch.object(tc, "_note_company", side_effect=company_none) as company_none_spy:
        result = tc._start_understanding("boş")
        check(result["ev"].wait(2) and done_none.wait(2), "anlamsız turda da kutu ve son adım tamam")
        check(result["anlam"] is None and result["applied"] == [] and result["gorev_cevabi"] == [],
              "anlam yoksa uygulananlar boş kalır")
        check(understand_none.call_args.kwargs.get("source") == "yazi",
              "anlamsız turda da kaynak yazi")
        check(begin_none.call_count == 1 and acquaintance_none.call_count == 1
              and company_none_spy.call_count == 1, "kutu ve son notlar yine çalışmalı")
        check(facts_none.call_count == 0 and overheard_none.call_count == 0
              and remember_none.call_count == 0 and body_none.call_count == 0
              and changes_none.call_count == 0 and missions_none.call_count == 0
              and feelings_none.call_count == 0 and will_none.call_count == 0,
              "anlam yoksa anlam sonrası işler çalışmamalı")


def test_reflect_and_run():
    meaning = A()
    order = []

    def record(name):
        def inner(*args, **kwargs):
            order.append((name, args, kwargs))
        return inner

    with patch.object(understanding, "understand", return_value=meaning) as understand_spy, \
         patch.object(tc, "_apply_feelings", side_effect=record("feelings")) as feelings_spy, \
         patch.object(tc, "_apply_will", side_effect=record("will")) as will_spy, \
         patch.object(tc, "_note_acquaintance", side_effect=record("acq")) as acq_spy, \
         patch.object(tc, "_apply_changes") as changes_spy, \
         patch.object(thin_core, "_swallowed") as swallowed:
        thin_core._reflect("merhaba", 1234.5)
        check(understand_spy.call_count == 1, "_reflect anlamı bir kez okumalı")
        ucall = understand_spy.call_args
        check(ucall.args == ("merhaba",) and ucall.kwargs.get("source") == "yazi"
              and ucall.kwargs.get("hints") is None, "yansıtma anlamı yazi/None hints ile okumalı")
        check(feelings_spy.call_count == 1 and will_spy.call_count == 1
              and acq_spy.call_count == 1, "yansıtma üç kontrol adımını çağırmalı")
        check([name for name, _a, _k in order] == ["feelings", "will", "acq"],
              "kontrol adımları sırayla çalışmalı")
        check(order[0][1] == (meaning, "merhaba"), "duygu argümanları")
        check(order[1][1] == (meaning, "merhaba", 1234.5), "irade argümanları")
        check(order[2][1] == (meaning, "merhaba", [], 1234.5), "tanışıklık argümanları")
        check(changes_spy.call_count == 0, "yansıtma _apply_changes çağırmamalı")
        check(swallowed.call_count == 0, "yansıtma hatasız yutma üretmemeli")

    with patch.object(understanding, "understand", return_value=None), \
         patch.object(tc, "_apply_feelings") as feelings_spy, \
         patch.object(tc, "_apply_will") as will_spy, \
         patch.object(tc, "_note_acquaintance") as acq_spy, \
         patch.object(thin_core, "_swallowed") as swallowed:
        thin_core._reflect("merhaba", 1.0)
        check(feelings_spy.call_count == 0 and will_spy.call_count == 0
              and acq_spy.call_count == 0, "anlam yoksa yansıtma kontrolleri çalışmamalı")
        check(swallowed.call_count == 0, "anlam yokluğu hata yutmamalı")

    ran = []

    def first():
        raise RuntimeError("first patladı")

    def second():
        ran.append("second")

    with patch.object(thin_core, "_swallowed") as swallowed:
        thin_core._run([first, second])
        check(ran == ["second"], "_run ilk hatadan sonra ikinciyi çalıştırmalı")
        check(swallowed.call_count == 1, "_run ilk hatayı bir kez yutmalı")


def test_begin_defer_finish():
    check(thin_core.defer(print, "x") is False, "kapsam dışında defer False")

    called = []
    owner = SimpleNamespace(_learn_queue=queue.Queue(), _closed=False)
    token = thin_core.begin({"direct": lambda: called.append("direct")})
    check(thin_core.defer(called.append, "defer") is True, "kapsam içinde defer True")
    check(owner._learn_queue.empty(), "finish öncesi kuyruk boş")
    thin_core.finish(token, owner, True)
    check(owner._learn_queue.qsize() == 1, "finish bir yığın koymalı")
    batch = owner._learn_queue.get_nowait()
    check(isinstance(batch, partial), "kuyruk öğesi partial olmalı")
    batch()
    check(called == ["direct", "defer"], "yığın direct ve defer işlerini sırayla çalıştırmalı")
    check(owner._learn_queue.empty(), "yığın çalışınca kuyruk boşalmalı")
    check(thin_core.defer(print, "x") is False, "finish sonrası kapsam kapanmalı")

    owner_false = SimpleNamespace(_learn_queue=queue.Queue(), _closed=False)
    token = thin_core.begin({"direct": lambda: called.append("unused")})
    check(thin_core.defer(called.append, "not-run") is True, "tamamlanmamış turda defer True")
    thin_core.finish(token, owner_false, False)
    check(owner_false._learn_queue.empty(), "completed=False kuyruğa iş koymamalı")
    check(thin_core.defer(print, "x") is False, "completed=False sonrası kapsam kapanmalı")

    owner_closed = SimpleNamespace(_learn_queue=queue.Queue(), _closed=True)
    token = thin_core.begin({"direct": lambda: called.append("unused")})
    check(thin_core.defer(called.append, "not-run") is True, "kapanmış sahipte kapsam defer kabul etmeli")
    thin_core.finish(token, owner_closed, True)
    check(owner_closed._learn_queue.empty(), "kapalı sahip kuyruğa iş koymamalı")
    check(thin_core.defer(print, "x") is False, "kapalı sahipten sonra kapsam kapanmalı")

    owner_plain = SimpleNamespace(_learn_queue=queue.Queue(), _closed=False)
    token = thin_core.begin({"ev": threading.Event()})
    check(thin_core.defer(called.append, "no-direct") is False, "direct'siz kutuda defer False")
    thin_core.finish(token, owner_plain, True)
    check(owner_plain._learn_queue.empty(), "direct'siz kutu kuyruğa iş koymamalı")
    token = thin_core.begin(None)
    check(thin_core.defer(called.append, "none-box") is False, "None kutuda defer False")
    thin_core.finish(token, owner_plain, True)
    check(owner_plain._learn_queue.empty(), "None kutu kuyruğa iş koymamalı")

    nested_log = []
    owner_nested = SimpleNamespace(_learn_queue=queue.Queue(), _closed=False)
    outer_token = thin_core.begin({"direct": lambda: nested_log.append("outer-direct")})
    check(thin_core.defer(nested_log.append, "outer-defer") is True, "dış kapsam defer True")
    inner_token = thin_core.begin({"direct": lambda: nested_log.append("inner-direct")})
    check(thin_core.defer(nested_log.append, "inner-defer") is True, "iç kapsam defer True")
    check(owner_nested._learn_queue.empty(), "iç finish öncesi kuyruk boş")
    thin_core.finish(inner_token, owner_nested, True)
    check(owner_nested._learn_queue.qsize() == 1, "iç finish tek yığın koymalı")
    inner_batch = owner_nested._learn_queue.get_nowait()
    inner_batch()
    check(nested_log == ["inner-direct", "inner-defer"], "iç yığın yalnız iç işleri çalıştırmalı")
    check(thin_core.defer(nested_log.append, "outer-defer-2") is True,
          "iç kapsam kapanınca dış kapsam yeniden açık")
    check(owner_nested._learn_queue.empty(), "dış finish öncesi kuyruk boş")
    thin_core.finish(outer_token, owner_nested, True)
    check(owner_nested._learn_queue.qsize() == 1, "dış finish tek yığın koymalı")
    outer_batch = owner_nested._learn_queue.get_nowait()
    outer_batch()
    check(nested_log == ["inner-direct", "inner-defer", "outer-direct", "outer-defer",
                         "outer-defer-2"], "dış yığın dış işleri sırayla çalıştırmalı")
    check(thin_core.defer(print, "x") is False, "iç içe kapsamlar kapanınca defer False")

    nested_log_2 = []
    owner_nested_2 = SimpleNamespace(_learn_queue=queue.Queue(), _closed=False)
    outer_token = thin_core.begin({"direct": lambda: nested_log_2.append("outer")})
    check(thin_core.defer(nested_log_2.append, "outer-defer") is True, "ikinci dış kapsam defer True")
    inner_token = thin_core.begin({})
    check(thin_core.defer(nested_log_2.append, "inner") is False,
          "direct'siz iç kapsam dış defer'ı engellemeli")
    thin_core.finish(inner_token, owner_nested_2, True)
    check(owner_nested_2._learn_queue.empty(), "direct'siz iç finish kuyruğa iş koymamalı")
    check(thin_core.defer(nested_log_2.append, "outer-defer-2") is True,
          "direct'siz iç kapsam kapanınca dış defer geri gelmeli")
    thin_core.finish(outer_token, owner_nested_2, True)
    outer_batch_2 = owner_nested_2._learn_queue.get_nowait()
    outer_batch_2()
    check(nested_log_2 == ["outer", "outer-defer", "outer-defer-2"],
          "dış yığın kendi işlerini çalıştırmalı")
    check(thin_core.defer(print, "x") is False, "ikinci iç içe kapsam sonrası defer False")


def test_learning_loop():
    j = object.__new__(B.Jarvis)
    q = queue.Queue()
    j._learn_queue = q
    j._learn_client = object()
    ran = []

    def ok():
        ran.append("ok")

    def boom():
        raise RuntimeError("boom")

    q.put(ok)
    q.put(boom)
    q.put(("merhaba", []))
    q.put(None)
    with patch.object(B, "learn_from_message") as learn, \
         patch.object(B, "_swallowed") as swallowed:
        t = threading.Thread(target=j._learning_loop, daemon=True)
        t.start()
        t.join(timeout=5)
        check(not t.is_alive(), "öğrenme işçisi sentinel ile kapanmalı")
        check(ran == ["ok"], "callable işler çalışmalı")
        check(learn.call_count == 1, "tuple iş bir kez öğrenmeye gitmeli")
        call = learn.call_args
        check(call.args == ("merhaba",), "öğrenme metni geçmeli")
        check(call.kwargs.get("source_type") == "conversation", "kaynak türü conversation")
        check(call.kwargs.get("recent_history") == [], "geçmiş aktarılmalı")
        check(call.kwargs.get("client") is j._learn_client, "öğrenme istemcisi aktarılmalı")
        check(swallowed.call_count == 1, "işçi hata yutmalı")
    check(q.empty(), "kuyruk boşalmalı")
    check(q.unfinished_tasks == 0, "kuyrukta tamamlanmamış görev kalmamalı")


def _direct_box(text="Elraenn GTA 6 videosu aç", reflect_side_effect=None):
    if reflect_side_effect is None:
        with eligible_env():
            b = thin_core.start_direct_turn(text)
            check(b is not None and callable(b["direct"]), "doğrudan tur kutusu üretilemedi")
            return b, None
    with eligible_env(), patch.object(thin_core, "_reflect", side_effect=reflect_side_effect) as spy:
        b = thin_core.start_direct_turn(text)
        check(b is not None and callable(b["direct"]), "doğrudan tur kutusu üretilemedi")
        return b, spy


def test_cancel():
    def never_called(*_args, **_kwargs):
        raise AssertionError("sohbet akışı çağrılmamalı")

    b, reflect_spy = _direct_box(reflect_side_effect=AssertionError("_reflect çalışmamalı"))
    calls = []
    j = _fake_jarvis(never_called, calls)
    cancel = threading.Event()
    cancel.set()
    with patch.object(B, "_turn_mood") as mood_spy, \
         patch.object(B, "remember_reply") as remember_spy, \
         patch.object(B, "_after_lucy_reply") as after_spy:
        out, _save = _patched(lambda: j.ask(
            "Elraenn GTA 6 videosu aç", on_sentence=lambda s: None, voice_mode=True,
            anlam_box=b, on_lane=lambda lane: True, cancel_event=cancel))
    check(out == B.CANCEL_LINE, f"iptal turda CANCEL_LINE dönmeli, {out!r} oldu")
    check([c for c in calls if "messages" in c] == [], "iptal turda sağlayıcı isteği olmamalı")
    check(j._learn_queue.empty(), "iptal turda öğrenme kuyruğuna iş koyulmamalı")
    check(mood_spy.call_count == 0, "iptal turda ruh hali çalışmamalı")
    check(remember_spy.call_count == 0, "iptal turda remember_reply çalışmamalı")
    check(after_spy.call_count == 0, "iptal turda _after_lucy_reply çalışmamalı")
    check(reflect_spy.call_count == 0, "iptal turda _reflect çalışmamalı")

    b, reflect_spy = _direct_box(reflect_side_effect=AssertionError("_reflect çalışmamalı"))
    calls = []
    j = _fake_jarvis(never_called, calls)
    with patch.object(B, "_turn_mood") as mood_spy, \
         patch.object(B, "remember_reply") as remember_spy, \
         patch.object(B, "_after_lucy_reply") as after_spy:
        out, save = _patched(lambda: j.ask(
            "Elraenn GTA 6 videosu aç", on_sentence=lambda s: None, voice_mode=True,
            anlam_box=b, on_lane=lambda lane: False))
    check(out == "", f"on_lane reddinde boş dönmeli, {out!r} oldu")
    check(save.call_count == 0, "on_lane reddinde kullanıcı kaydı yazılmamalı")
    check([c for c in calls if "messages" in c] == [], "on_lane reddinde sağlayıcı isteği olmamalı")
    check(j._learn_queue.empty(), "on_lane reddinde öğrenme kuyruğu boş")
    check(mood_spy.call_count == 0 and remember_spy.call_count == 0
          and after_spy.call_count == 0 and reflect_spy.call_count == 0,
          "on_lane reddinde yan etkiler çalışmamalı")


def test_first_local_tool_route():
    def never_called(*_args, **_kwargs):
        raise AssertionError("sohbet akışı çağrılmamalı")

    meaning = A(hedefler=[H("video", "aç", "Elraenn GTA 6 oynanış", guncel=True)])
    b, _ = _direct_box("Elraenn GTA 6 videosu aç")
    calls, lanes = [], []
    j = _fake_jarvis(never_called, calls)
    with patch.object(B, "_turn_mood") as mood, \
         patch.object(speech, "_remember_personal") as remember:
        out, save = _patched(lambda: j.ask(
            "Elraenn GTA 6 videosu aç", on_sentence=lambda s: None, voice_mode=True,
            anlam_box=b, on_lane=lambda lane: lanes.append(lane) or True))
        req = [c for c in calls if "messages" in c]
        check(req, "doğrudan ilk yerel araç turu sağlayıcıya istek yapmalı")
        check(lanes == ["tool"], f"doğrudan tur araç şeridini seçmeli: {lanes}")
        check(j._turn_plan.lane == "tool", "turn_plan şeridi tool olmalı")
        check(out == "Hangi videoyu istiyorsun?", f"cevap sağlayıcıdan gelmeli: {out!r}")
        check(save.call_count == 2, "kullanıcı ve asistan satırı birer kez kaydedilmeli")
        check(len(req[0]["tools"]) == len(j.tool_definitions) + 1,
              "ilk istekte tam araç listesi olmalı")
        full_names = {t["function"]["name"] for t in j.tool_definitions}
        request_names = {t["function"]["name"] for t in req[0]["tools"]}
        check(request_names == full_names | {"lucy_kontrol"}, "araç adları katalogla aynı olmalı")
        check(j._learn_queue.qsize() == 1, "finish tek bir sonrası iş yığını bırakmalı")
        batch = j._learn_queue.get_nowait()
        check(isinstance(batch, partial), "sonrası iş yığını partial _run olmalı")
        apply_order = []
        control_events = []

        def record_control(name):
            def inner(*args, **kwargs):
                apply_order.append(name)
                control_events.append((args, kwargs))
            return inner

        with patch.object(understanding, "understand", return_value=meaning) as understand_spy, \
             patch.object(tc, "_apply_feelings", side_effect=record_control("feelings")) as feelings_spy, \
             patch.object(tc, "_apply_will", side_effect=record_control("will")) as will_spy, \
             patch.object(tc, "_note_acquaintance", side_effect=record_control("acq")) as acq_spy, \
             patch.object(thin_core, "_swallowed") as swallowed:
            mood.assert_not_called()
            remember.assert_not_called()
            with patch.object(B, "learn_from_message") as learn, patch.object(B._mood, "on_lucy_reply") as after, \
                 patch("core.emotion_sync.push"):
                batch()
            after.assert_called_once_with(out)
            remember.assert_called_once()
            check(remember.call_args.args[0] == out, "yanıt belleği kuyrukta işlenmeli")
            check(understand_spy.call_count == 1, "yansıtma anlamı okumalı")
            check(understand_spy.call_args.args == ("Elraenn GTA 6 videosu aç",)
                  and understand_spy.call_args.kwargs.get("source") == "yazi",
                  "yansıtma yazi kaynağından okumalı")
            check(apply_order == ["feelings", "will", "acq"],
                  f"yansıtma kontrolleri sırayla çalışmalı: {apply_order}")
            check(feelings_spy.call_count == 1 and will_spy.call_count == 1
                  and acq_spy.call_count == 1, "üç kontrol adımı da çağrılmalı")
            check(control_events[0][0] == (meaning, "Elraenn GTA 6 videosu aç"),
                  "duygu argümanları")
            check(control_events[1][0][:2] == (meaning, "Elraenn GTA 6 videosu aç"),
                  "irade argümanları")
            check(len(control_events[2][0]) == 4 and control_events[2][0][2] == [],
                  "tanışıklık uygulanan ve zamanla not edilmeli")
            check(swallowed.call_count == 0, "sonrası iş yığını hatasız çalışmalı")
            mood.assert_called_once_with("Elraenn GTA 6 videosu aç", True)
        check(j._learn_queue.empty(), "öğrenme işi kapanış işaretinin arkasına taşınmamalı")
        learn.assert_called_once_with("Elraenn GTA 6 videosu aç", source_type="conversation",
                                      recent_history=[], client=j._learn_client)
    check(save.call_count == 2, "kayıt sayısı turlar sonrası değişmemeli")


def test_direct_decisions():
    def run(text, reply, cancel=None):
        calls, said = [], []
        j = _fake_jarvis(None, calls)
        b, _ = _direct_box(text)

        def respond(**kw):
            calls.append(kw)
            if cancel is not None:
                cancel.set()
            return SimpleNamespace(choices=[SimpleNamespace(message=reply)])

        j.client.chat.completions.create = respond
        with patch.object(understanding, "understand") as read, patch.object(mind_commitments, "begin") as job:
            out, save = _patched(lambda: j.ask(text, anlam_box=b, voice_mode=True, on_sentence=said.append,
                                                cancel_event=cancel, on_lane=lambda lane: True))
            read.assert_not_called()
            job.assert_not_called()
        return out, save, calls, b, said, j._learn_queue

    out, save, calls, b, said, jobs = run("Selam", _Msg("Selam Eray."))
    check(out == "Selam Eray." and said == [out], "sohbet cevabı bir kere seslendirilmeli")
    check(len(calls) == 1 and save.call_count == 2 and jobs.qsize() == 1, "sohbet tek istekte bitmeli")

    out, save, calls, b, said, jobs = run("Bir video aç", _Msg("Açtım, bak bakalım."))
    check(not out and not said and jobs.empty(), "kanıtsız tamamlanma söylenmemeli")
    check(len(calls) > 1 and save.call_count == 1, "düzeltme sırasında kullanıcı tekrarlanmamalı")

    control = _Msg("")
    control.tool_calls = [SimpleNamespace(function=SimpleNamespace(name=name)) for name in
                          ("lucy_kontrol", "open_app")]
    out, save, calls, b, said, jobs = run("Uykuya geç", control)
    check(out == "" and b.get("request_control"), "kontrol isteği normal anlama yoluna aktarılmalı")
    check(not said and jobs.empty() and not save.called and len(calls) == 1,
          "kontrol devrinde yan araç, öğrenme ve çift kayıt olmamalı")
    out, save, calls, b, said, jobs = run("Uykuya geç", control, threading.Event())
    check(out == B.CANCEL_LINE and not b.get("request_control") and jobs.empty(),
          "araya girilince geç kontrol uygulanmamalı")


def test_action_before_voice(spoken=False, level=None):
    text = "Notumu kaydet"
    calls, events = [], []
    j = _fake_jarvis(None, calls)
    b, _ = _direct_box(text)
    if spoken:
        b = {"ev": threading.Event(), "anlam": None, "applied": []}
        with eligible_env(returns={"perception.remote_input.channel_of": "ses"}), \
             patch("core.understanding.turn.company", return_value=False):
            hints = {"ses_duzeyi": level} if level else None
            if level:
                b.update(hints)
                for key in ("duyma", "lucy_su_an", "unknown"):
                    blocked = {}
                    thin_core.prepare_voice(blocked, text, {**hints, key: "signal"})
                    check("voice_hold" not in blocked, f"level must not mask {key}")
                with patch("core.understanding.turn.company", return_value=True):
                    blocked = {}
                    thin_core.prepare_voice(blocked, text, hints)
                    check("voice_hold" not in blocked, "company still excludes drafts")
            thin_core.prepare_voice(b, text, hints)
            if level:
                check(hints == {"ses_duzeyi": level} and b.get("ses_duzeyi") == level, "preserve cue")
        check("voice_hold" in b, "fresh microphone turn keeps a live verdict")
        tc._attach_verdict(b)
    args = {"path": "note.txt", "content": "test"}
    fn = {"name": "write_file", "arguments": json.dumps(args)}
    call = SimpleNamespace(id="w", function=SimpleNamespace(**fn))
    request = SimpleNamespace(content="", tool_calls=[call], model_dump=lambda **kw: {
        "role": "assistant", "tool_calls": [{"type": "function", "id": "w", "function": fn}]})
    replies = iter([request, _Msg("Kaydettim.")])

    def execute(name, data, question="", on_approval=None):
        if on_approval(name, data):
            events.append("write")
        return "TAMAM"

    def verify(goal, answer, **kw):
        events.append("verify")
        kw["outcome"]["accepted"] = False
        return "Kaydı doğrulayamadım."

    def create(**kw):
        calls.append(kw)
        if spoken and len(calls) == 1:
            check(not b["ev"].is_set() and kw.get("stream"), "first proposal overlaps understanding")
            if level:
                check(level in str(kw["messages"]), "level is available to the very first proposal")
                voice_turn = BC._persona.modes().get("voice_turn")
                check(bool(voice_turn) and str(kw["messages"]).count(voice_turn) == 1,
                      "configured voice_turn appears exactly once in the first proposal")
            check(any(d.get("function", {}).get("name") == "write_file" for d in kw["tools"]), "native tool on first call")
            b["anlam"] = A(hedefler=[H("dosya", "yaz", "not")])
            b["ev"].set()
        return SimpleNamespace(choices=[SimpleNamespace(message=next(replies), finish_reason="tool_calls")])

    j.client.chat.completions.create = create
    j._execute_tool = execute
    j._verify_and_recover = verify
    with patch.object(B, "_critic_needless", return_value=False), patch.object(mind_commitments, "begin", return_value="") as job:
        out, save = _patched(lambda: j.ask(text, anlam_box=b, voice_mode=True, on_lane=lambda lane: True,
                                           on_approval=lambda *a: events.append("approve") or True,
                                           on_sentence=events.append))
    job.assert_called_once()
    check(events == ["approve", "write", "verify", "Kaydı doğrulayamadım."], f"onay ve denetim sırası: {events}")
    check(out == events[-1] and save.call_count == 2, "yalnız doğrulama sonrası cevap kaydedilmeli")
    if spoken:
        check(len(calls) == 2, "one native proposal and one final response")


def test_mixed_proposal_is_silent():
    from core.turn import voice_draft
    from unittest.mock import Mock

    gate = Mock(tripped=False, cancelled=False, hands_requested=False)
    msg = SimpleNamespace(content="Yazdım.", tool_calls=[object()])
    reply = SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    def mixed(client, request, sink, cancel, stop):
        sink(msg.content)
        return reply, [msg.content]

    with patch("core.hands.computer_tool.start_turn"), patch("core.turn.answer_stream.create", mixed):
        voice_draft.stream(Mock(), [], gate, None)
    check(gate.hands_requested and not gate.called, "araçla gelen erken sonuç seslendirilmez")


def test_no_wrappers():
    for name in ("install", "wrap_remember_reply", "_get_worker", "flush"):
        check(hasattr(thin_core, name) is False, f"thin_core'da {name} olmamalı")
    targets = [
        (B.Jarvis, "ask"),
        (B.Jarvis, "_ask_impl"),
        (B.Jarvis, "close"),
        (B.Jarvis, "_learning_loop"),
        (speech, "remember_reply"),
        (tc, "_start_understanding"),
        (understanding, "understand"),
    ]
    for owner, name in targets:
        fn = getattr(owner, name)
        label = f"{getattr(owner, '__name__', type(owner).__name__)}.{name}"
        check(getattr(fn, "__wrapped__", None) is None, f"{label} sarılmamış olmalı")
        check(inspect.unwrap(fn) is fn, f"{label} inspect.unwrap ile aynı kalmalı")
    for mod, label in ((tc, "turn_control"), (speech, "speech"), (B, "brain")):
        src = inspect.getsource(mod)
        check("thin_core.install" not in src and "wrap_remember_reply" not in src,
              f"{label} kaynağında install/wrap_remember_reply olmamalı")


def main():
    test_config_switch()
    test_eligible_direct_turn()
    test_take_understanding()
    test_reflect_and_run()
    test_begin_defer_finish()
    test_learning_loop()
    test_cancel()
    test_first_local_tool_route()
    test_direct_decisions()
    test_action_before_voice()
    test_action_before_voice(spoken=True)
    test_action_before_voice(spoken=True, level="Ses düzeyi bir önceki söze yakın.")
    test_mixed_proposal_is_silent()
    test_no_wrappers()
    print(f"OK {PASS} checks")


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
