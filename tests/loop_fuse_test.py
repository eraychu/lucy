"""Loop fuse (step 5 T2): loop / no-progress evidence only, no counts; frozen contracts; quarantine guard stays in
brain_exec and fires with the fuse off; step-5 topics; data_paths.data_dir; .gitignore entries."""
from __future__ import annotations

import inspect
import os
import sys
import threading
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import loop_fuse as LF  # noqa: E402
from core.loop_fuse import DEVAM, DUR, YONTEM_DEGISTIR, Fuse  # noqa: E402

ROOT_DIR = Path(__file__).resolve().parents[1]
WIN = "Pencereler: Not Defteri, Gezgin"


def test_same_call_same_error_changes_method_then_stops():
    f = Fuse("tur")
    args = {"x": 10, "y": 20}
    assert f.before("screen_click", args).karar == DEVAM
    assert f.after("screen_click", args, "HATA: öğe yok").karar == DEVAM
    assert f.before("screen_click", args).karar == DEVAM
    v = f.after("screen_click", args, "HATA: öğe yok")
    assert v.karar == YONTEM_DEGISTIR and "yöntemi değiştir" in LF.message(v), v
    v3 = f.before("screen_click", args)
    assert v3.karar == DUR and f.tripped and LF.message(v3).startswith("[SİGORTA]")
    assert f.before("open_app", {"ad": "x"}).dur   # tripped: nothing else runs in this scope


def test_same_call_different_result_is_learning():
    f = Fuse("tur")
    for msg in ("HATA: dosya kilitli", "HATA: izin yok", "HATA: yol bulunamadı"):
        assert f.after("write_file", {"path": "a.txt"}, msg).karar == DEVAM


def test_masking_ignores_clock_pid_but_not_meaning():
    a = LF.outcome("list_procs", "12:01:33 pid 4120 python.exe 0x7ffde0 C:/Temp/tmpab12cd/x")
    b = LF.outcome("list_procs", "12:05:10 pid 9944 python.exe 0x1abc00 C:/Temp/tmpzz98qq/x")
    c = LF.outcome("list_procs", "12:05:10 pid 9944 node.exe 0x1abc00 C:/Temp/tmpzz98qq/x")
    assert a.iz == b.iz and a.iz != c.iz
    assert a.ok and a.status == "ok" and LF.outcome("x", "HATA: y").status == "error"


def test_effectless_success_repeat_changes_method():
    f = Fuse("tur")
    assert f.after("click", {"id": 3}, WIN).karar == DEVAM
    assert f.after("click", {"id": 3}, WIN).karar == YONTEM_DEGISTIR


def test_no_count_cap():
    f = Fuse("tur")
    for i in range(200):
        assert f.before("read_file", {"path": f"f{i}.txt"}).karar == DEVAM
        assert f.after("read_file", {"path": f"f{i}.txt"}, f"içerik {i} farklı metin {'x' * (i % 7)}").karar == DEVAM
    assert not f.tripped


def test_progress_between_resets_the_evidence():
    f = Fuse("tur")
    f.after("list_windows", {}, WIN)
    f.progress("dosya", "rapor.txt")
    assert f.after("list_windows", {}, WIN).karar == DEVAM


def test_alternating_loop_is_caught():
    f = Fuse("tur")
    verdicts = []
    for _ in range(4):
        for tool, res in (("click", "tıklandı"), ("screenshot", "aynı ekran")):
            v = f.before(tool, {})
            if v.dur:
                verdicts.append(v.karar)
                break
            verdicts.append(f.after(tool, {}, res).karar)
        if f.tripped:
            break
    assert YONTEM_DEGISTIR in verdicts and f.tripped, verdicts


def test_signature_is_canonical():
    s = LF.signature
    assert s("Read_File", {"b": 1, "a": "C:\\Users\\X\\a.txt"}) == s("read_file", {"a": "c:/users/x/a.txt", "b": 1})
    assert s("t", {"a": 1, "_gerekce": "bir"}) == s("t", {"a": 1, "_gerekce": "iki"}) == s("t", {"a": 1})
    assert s("t", {"a": 1}) != s("t", {"a": 2}) and s("t", {"a": 1}) != s("u", {"a": 1})


def test_checkpoint():
    f = Fuse("gorev:M1")
    assert f.checkpoint("s1", "m1").karar == DEVAM
    assert f.checkpoint("s1", "m1").karar == YONTEM_DEGISTIR
    f.progress("adim", "2")
    assert f.checkpoint("s1", "m1").karar == DEVAM
    assert f.checkpoint("s1", "m2").karar == YONTEM_DEGISTIR
    assert f.checkpoint("s1", "m3").karar == YONTEM_DEGISTIR
    assert f.checkpoint("s1", "m2").karar == DUR and f.tripped


def test_progress_kind_is_closed():
    try:
        Fuse("x").progress("baska", "k")
    except ValueError:
        return
    raise AssertionError("unknown progress kind accepted")


def test_state_restore_round_trip():
    f = Fuse("gorev:M2")
    f.progress("bilgi", "u")
    f.checkpoint("s", "m")
    f.after("a", {"q": 1}, "r")
    f.after("a", {"q": 1}, "r")
    g = Fuse.restore(f.state())
    assert g.state() == f.state() and g.scope == "gorev:M2"
    assert g.checkpoint("s", "m").karar == DEVAM   # progress happened after "s" was seen
    g = Fuse.restore(f.state())
    assert g.before("a", {"q": 1}).dur   # the loop evidence survives a restart
    t = Fuse.restore(g.state())
    assert t.tripped
    fresh = Fuse.restore({"v": 999, "calls": "bozuk"}, scope="gorev:M3")
    assert fresh.scope == "gorev:M3" and not fresh.tripped and Fuse.restore(None).check().devam


def test_parent_mirror_and_trip_scope():
    root = Fuse("kok")
    a = Fuse("gorev:A", parent=root)
    b = Fuse("gorev:B", parent=root)
    a.after("read_file", {"path": "x"}, "aynı")
    assert b.after("read_file", {"path": "x"}, "aynı").karar == YONTEM_DEGISTIR   # ROOT sees the cross-mission repeat
    assert b.before("read_file", {"path": "x"}).dur
    assert b.tripped and not root.tripped and not a.tripped   # dur stops the actor, not the parent or siblings
    b.progress("dosya", "y")
    assert "dosya|y" in root.state()["seen"]
    step = Fuse("adim:A1", parent=a)
    step.after("ls", {"d": "."}, "boş")
    assert len(root.state()["calls"]) == 2   # the grandparent records the step call too
    root.trip("acil")
    assert a.check().dur and "acil" in a.check().neden and a.before("z", {}).dur


def test_threads_consistent():
    f = Fuse("tur")
    errs = []

    def work(k):
        try:
            for i in range(100):
                f.after("t", {"k": k, "i": i}, f"r{k}-{i}")
        except Exception as e:  # noqa: BLE001
            errs.append(e)
    ths = [threading.Thread(target=work, args=(k,)) for k in range(8)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    st = f.state()
    assert not errs and st["mark"] == 800 and sum(len(v) for v in st["calls"].values()) == 800 and not f.tripped


def test_sigorta_event_published():
    from core.nervous_system import event_bus as bus

    got = []

    def h(**kw):
        got.append(kw)
    bus.subscribe(bus.SIGORTA, h, module="loop_fuse_test")
    try:
        f = Fuse("tur")
        f.after("a", {}, "r")
        f.after("a", {}, "r")
    finally:
        bus.unsubscribe(bus.SIGORTA, h)
    assert got and got[0]["karar"] == YONTEM_DEGISTIR and got[0]["kapsam"] == "tur" and got[0]["v"] == 1


def test_step5_topics():
    from core.nervous_system import event_bus as bus
    from core.task_engine.contracts import EVENTS

    for name in EVENTS:
        assert getattr(bus, name) in bus.TOPICS, name
    assert not hasattr(bus, "BECERI")


def test_source_has_no_behaviour_caps_and_no_quarantine():
    src = Path(LF.__file__).read_text(encoding="utf-8")
    for banned in ("MAX_", "max_rounds", "per_hour", "timeout", "time.time", "monotonic"):
        assert banned not in src, banned
    code = "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("#"))
    body = code.split('"""', 2)[2]   # skip the module docstring
    assert "karantina" not in body.casefold() and "KARANTINA" not in body


def test_frozen_contracts_match_code():
    from core.task_engine import contracts as C

    for meth, params in C.FUSE_API.items():
        sig = inspect.signature(getattr(Fuse, meth))
        names = tuple(p for p in sig.parameters if p not in ("self", "cls"))
        assert names == params, (meth, names)
    for fn, params in C.FUSE_FUNCS.items():
        assert tuple(inspect.signature(getattr(LF, fn)).parameters) == params, fn
    assert tuple(LF.Verdict.__dataclass_fields__) == C.VERDICT_FIELDS
    assert tuple(LF.Outcome.__dataclass_fields__) == C.OUTCOME_FIELDS
    assert set(LF.KARARLAR) == {"devam", "yontem_degistir", "dur"}
    from tools import research

    rp = inspect.signature(research.arastir).parameters
    assert "fuse" in rp and "root_mid" not in rp and not hasattr(research, "LocalFuse")
    from core.task_engine.engine import Engine

    have = set(inspect.signature(Engine.__init__).parameters)
    for name, (owner, _doc) in C.ENGINE_KWARGS.items():
        assert owner in ("MM2", "MM4", "T4b", "T9", "LJ"), name   # LJ: 12-16 long jobs (GUI hands)
        if name in have:
            assert inspect.signature(Engine.__init__).parameters[name].kind is inspect.Parameter.KEYWORD_ONLY, name


def test_hooks_kontrol_stub():
    from core import tool_result
    from core.task_engine import hooks
    from core.task_engine.contracts import KONTROL_EYLEMLERI

    assert tuple(inspect.signature(hooks.kontrol).parameters) == ("is_id", "eylem")
    for e in KONTROL_EYLEMLERI:
        r = hooks.kontrol("is-1", e)
        assert isinstance(r, str) and tool_result.classify(r).status == "blocked", r
    assert tool_result.classify(hooks.kontrol("", "beklet")).status == "empty"
    try:
        hooks.kontrol("is-1", "sil")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown eylem accepted")


def test_gsec_flags_stay_off_in_code():
    from core import config

    assert config.SETTINGS["task_engine.enabled"].default is False
    assert config.SETTINGS["ozerklik.enabled"].default is False


def test_quarantine_guard_fires_with_fuse_off():
    """Red line 3 backstop stays in `_execute_tool_inner`: the fuse is a no-op here and the guard still blocks."""
    from core import brain_exec as B
    from core.brain_exec import ToolExecutorMixin
    from core.turn import provenance as P

    class Ex(ToolExecutorMixin):
        mcp_tool_names: set = set()

        def __init__(self):
            self._tool_guard_lock = threading.Lock()
            self._recent_tool_sigs = deque(maxlen=20)
            self._agent_task_id = "t-fuse"
            self.ran: list = []

        def _dispatch_tool(self, name, arguments, question=""):
            self.ran.append(name)
            return "SAHTE"

    off = LF.Verdict(DEVAM)
    saved = {m: getattr(Fuse, m) for m in ("before", "after", "checkpoint", "check")}
    Fuse.before = lambda self, *a, **k: off
    Fuse.after = lambda self, *a, **k: off
    Fuse.checkpoint = lambda self, *a, **k: off
    Fuse.check = lambda self, *a, **k: off
    try:
        ex = Ex()
        args = {"path": "C:/Users/x/Belgeler/teklif.docx"}
        with P.task_scope(None):
            memo = P.scope_memo(B._KARANTINA_IMZALARI, list)
            for _ in range(2):
                ex._karantina_kaydet("delete_file", args)
            assert len(memo) == 2
            r = ex._execute_tool_inner("delete_file", dict(args))
    finally:
        for m, fn in saved.items():
            setattr(Fuse, m, fn)
    assert str(r).startswith("repeat_loop") and "karantina" in str(r) and ex.ran == [], (r, ex.ran)


def test_data_dir():
    from core import data_paths as dp

    os.environ.pop("JARVIS_T2_DIR", None)
    d = dp.data_dir("JARVIS_T2_DIR", "proc_logs")
    assert d.is_dir() and d.name == "proc_logs" and "lucy_test_data" in str(d)
    os.environ["JARVIS_T2_DIR"] = str(d / "alt")
    try:
        assert dp.data_dir("JARVIS_T2_DIR", "proc_logs").is_dir()
    finally:
        os.environ.pop("JARVIS_T2_DIR", None)


def test_gitignore_runtime_paths():
    lines = {ln.strip() for ln in (ROOT_DIR / ".gitignore").read_text(encoding="utf-8").splitlines()}
    assert {"data/proc_logs/", "data/process_baseline.json", "data/missions/", "data/evidence/"} <= lines


if __name__ == "__main__":
    fails = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_") and callable(f):
            try:
                f()
                print("ok  ", n)
            except Exception as e:  # noqa: BLE001
                fails += 1
                print("FAIL", n, repr(e))
    sys.exit(1 if fails else 0)
