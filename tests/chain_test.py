"""Chained calls in one tool round (work eval 2026-12-15: rounds dominate a tool turn).

She may write several calls in one round. Pure look-ups run together; when one of them changes something the round runs in
the order she wrote it (`brain_exec._paralel_serbest`). The hard limit this adds (`core/turn/chain.py`): a CHANGING call after a
call of the same round that did not complete does not run (it comes back as a plain "YAPILMADI" fact); look-ups still run.
Fakes only: no network, no real tool.
"""
import importlib.util
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="chain_logs_"))

_spec = importlib.util.spec_from_file_location("_chain_hints", ROOT / "tests" / "tool_hints_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
Call, Msg, fake_jarvis, patched, tool_route = H.Call, H.Msg, H.fake_jarvis, H.patched, H.tool_route

from core.turn import chain  # noqa: E402

ASK = "Arsiv klasörü aç, not1'i oraya taşı, sonra zipole"


def _run(results: dict, calls: list, *, require_approval=True):
    """Return the tools that ran and their model-visible messages from one scripted turn."""
    def script(kw, n):
        return Msg("", [Call(f"c{i}", name, args) for i, (name, args) in enumerate(calls)]) if n == 1 else Msg("Tamam.")

    j, reqs, ran = fake_jarvis(script, tool_fn=lambda name, args: results.get(name, f"TAMAM: {name}"))
    j._needs_approval = lambda name, args: require_approval and name != "list_dir"
    patched(lambda: j._ask_impl(ASK, route_info=tool_route(ASK), skip_critic=True),
            extra=(patch("core.brain_exec._redline_on", return_value=True),))
    tool_msgs = [m for m in reqs[1]["messages"] if m.get("role") == "tool"]
    return [n for n, _a in ran], tool_msgs


def test_a_failed_step_holds_back_the_changes_after_it():
    ran, msgs = _run({"make_dir": "HATA: Klasör açılamadı"},
                     [("make_dir", {"path": "A"}), ("move_path", {"src": "n1", "dst": "A"}), ("zip_paths", {"paths": ["A"]})])
    assert ran == ["make_dir"], ran
    assert len(msgs) == 3, msgs
    assert all("YAPILMADI" in str(m["content"]) and "make_dir" in str(m["content"]) for m in msgs[1:]), msgs
    assert "YAPILMADI" not in str(msgs[0]["content"])


def test_a_failed_step_holds_back_changes_that_need_no_approval():
    ran, msgs = _run({"make_dir": "HATA: Klasör açılamadı"},
                     [("make_dir", {"path": "A"}), ("zip_paths", {"paths": ["A"]})],
                     require_approval=False)
    assert ran == ["make_dir"], ran
    assert "YAPILMADI" in str(msgs[1]["content"]), msgs


def test_a_look_up_after_a_failed_step_still_runs():
    ran, msgs = _run({"make_dir": "HATA: Klasör açılamadı"},
                     [("make_dir", {"path": "A"}), ("list_dir", {"path": "."}), ("move_path", {"src": "n1", "dst": "A"})])
    assert ran == ["make_dir", "list_dir"], ran
    assert "YAPILMADI" in str(msgs[2]["content"]) and "YAPILMADI" not in str(msgs[1]["content"])


def test_a_clean_chain_runs_in_the_order_written():
    ran, msgs = _run({}, [("make_dir", {"path": "A"}), ("move_path", {"src": "n1", "dst": "A"}), ("zip_paths", {"paths": ["A"]})])
    assert ran == ["make_dir", "move_path", "zip_paths"], ran
    assert not any("YAPILMADI" in str(m["content"]) for m in msgs)


def test_skip_text_unit():
    assert chain.skip_text([], "move_path", {}) is None
    assert chain.skip_text([("make_dir", "Klasör açıldı")], "move_path", {}) is None
    bad = [("make_dir", "HATA: yok")]
    assert chain.skip_text(bad, "list_dir", {"path": "."}) is None          # a look-up is never held back
    assert chain.skip_text(bad, "web_search", {"query": "x"}) is None
    assert "YAPILMADI" in chain.skip_text(bad, "move_path", {"src": "a", "dst": "b"})
    assert "YAPILMADI" in chain.skip_text(bad, "some_unregistered_tool", {})   # not known as a look-up: held back
    assert chain.failed_before([("web_search", "")]) is None                  # an empty look-up is not a broken chain
    assert chain.failed_before([("delete_file", "Kullanıcı onay vermedi.")])   # a refused step breaks it too


def test_reads_overlap_only_between_changes_and_keep_model_order():
    import threading

    from core.turn import provenance

    calls = [("list_dir", {}), ("read_file", {}), ("make_dir", {}), ("browser_open", {}), ("read_document", {}),
             ("web_search", {}), ("zip_paths", {})]
    rendezvous = threading.Barrier(2, timeout=3)
    phases, completed = [], set()
    owner = threading.get_ident()

    def execute(name, args):
        if name in ("make_dir", "browser_open", "zip_paths"):
            phases.append((name, completed.copy(), threading.get_ident(), provenance.sources()))
            completed.clear()
        else:
            rendezvous.wait()
            provenance.note_content(name, "fixture")
            completed.add(name)
        return name

    def script(kw, n):
        return Msg("", [Call(f"c{i}", name, args) for i, (name, args) in enumerate(calls)]) if n == 1 else Msg("Tamam.")

    j, reqs, _ = fake_jarvis(script, tool_fn=execute)
    patched(lambda: j._ask_impl(ASK, route_info=tool_route(ASK), skip_critic=True),
            extra=(patch("core.brain_exec._redline_on", return_value=True),))
    assert [p[:3] for p in phases] == [("make_dir", {"list_dir", "read_file"}, owner),
                                      ("browser_open", set(), owner),
                                      ("zip_paths", {"read_document", "web_search"}, owner)], phases
    assert "read_file" in phases[0][3] and "read_document" in phases[2][3], phases
    tools = [m["tool_call_id"] for m in reqs[1]["messages"] if m.get("role") == "tool"]
    assert tools == [f"c{i}" for i in range(len(calls))], tools


def test_incomplete_file_and_document_work_is_not_success():
    from core import tool_result
    from core.agents import critic

    for tool, outcome in (("copy_path", "KISMEN: 2 öğe"), ("unzip", "ATLANDI: hiçbir dosya açılmadı"),
                          ("edit_document", "YAZILMADI: hedef var"), ("read_document", "OKUNAMADI: bozuk"),
                          ("write_file", "YAPILMADI — ertelendi"), ("ekranda_yap", "[ekranda_yap] Çizim tuvalde ama eksik")):
        assert chain.skip_text([(tool, outcome)], "zip_paths", {})
        assert not chain.skip_text([(tool, outcome)], "list_dir", {})
    assert tool_result.is_ok("KISMEN: hikâye", "read_file")
    assert not critic.call_verified("write_document", "HATA: YAZILDI (doğrulandı): x")
    assert not critic.call_verified("write_document", "YAZILDI (doğrulandı): PDF (içerik sözcük sözcük karşılaştırılmadı)")
    assert not critic.call_verified("copy_path", "KOPYALANDI (doğrulandı): x (1 korumalı dosya kopyalanmadı)")


def test_a_held_back_step_is_not_a_failed_approach_for_the_effort_ladder():
    from core.turn import effort

    held = chain.NOT_RUN.format(prev="make_dir", status="error")
    assert effort.round_outcomes([("move_path", {"src": "a"}, held), ("zip_paths", {"paths": ["a"]}, held)]) == []
    real = effort.round_outcomes([("make_dir", {"path": "A"}, "HATA: açılamadı"), ("move_path", {"src": "a"}, held)])
    assert [o.name for o in real] == ["make_dir"] and real[0].failed          # the step that really failed still counts


if __name__ == "__main__":
    fails = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_") and callable(f):
            try:
                f()
                print("ok  ", n)
            except Exception as e:  # noqa: BLE001
                import traceback

                traceback.print_exc()
                fails += 1
                print("FAIL", n, repr(e))
    sys.exit(1 if fails else 0)
