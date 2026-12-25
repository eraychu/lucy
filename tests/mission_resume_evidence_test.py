"""Görev motorunda diskteki etkilerden devam, tek yazım ve görev bağlamı yalıtımı."""
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _plan(*rows):
    steps = []
    for title, content in rows:
        check = {"kind": "file_contains", "params": {"path": f"{title}.txt", "text": content}}
        steps.append({"title": title, "intent": f"{title}.txt yaz", "tool_hints": ["proje_yaz"], "checks": [check]})
    return json.dumps({"understanding": "istenen metin dosyalarını yaz", "assumptions": [],
                       "blocking_questions": [], "methods": [],
                       "chosen": {"name": "Metin dosyası", "why": "uygun"},
                       "success_criteria": [step["checks"][0] for step in steps], "steps": steps})


def test_resume_uses_disk_evidence_without_repeating_effects_or_leaking_context():
    with tempfile.TemporaryDirectory(prefix="jarvis_resume_test_") as tmp:
        root = Path(tmp)
        with patch.dict(os.environ, {"JARVIS_LOG_DIR": str(root / "logs"),
                                     "JARVIS_DATA_ROOT": str(root / "data"),
                                     "JARVIS_KIRMIZI_CIZGI_V1": "0"}):
            _check_resume(root)


def _check_resume(root):
    from core.loop_fuse import Fuse
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore

    original_goal = "ESKI_HEDEF_BAGLAMI"
    note = "BEKLEYEN_NOT_BAGLAMI: sonuç dosyasına notu ekle"
    first_summary = "ONCEKI_DOGRULANMIS_OZET"
    files = {"first": "önceki sonuç", "partial": "kesinti öncesi yazım",
             "final": note, "fresh": "bağımsız sonuç"}
    planner_contexts, worker_contexts, writes = [], [], []
    mission_id = None

    def make_engine(answers, *, interrupt=False):
        answers = iter(answers)

        def planner(messages):
            planner_contexts.append("\n".join(msg["content"] for msg in messages))
            return next(answers)

        def worker(messages, _tools):
            prompt = messages[1]["content"]
            title = re.search(r"ŞU ANKİ ADIM \(\d+\): (.+)", prompt)[1].strip()
            worker_contexts.append((title, prompt))
            if not any(msg["role"] == "assistant" for msg in messages):
                writes.append(title)
                return {"content": "", "tool_calls": [{"id": title, "name": "proje_yaz",
                        "arguments": {"path": f"{title}.txt", "content": files[title]}}]}
            if interrupt and title == "partial":
                assert (workspace / "partial.txt").read_text(encoding="utf-8") == files["partial"]
                assert engine.add_note(mission_id, note)
                raise KeyboardInterrupt
            return {"content": first_summary if title == "first" else f"{title} yazıldı", "tool_calls": []}

        engine = Engine(MissionStore(root / "missions"), planner_llm=planner, worker=worker,
                        env_text="- Python 3.12", ws_base=str(root / "workspaces"),
                        run_free=False, fuse_root=Fuse("test"), progress_judge=lambda _m: "vazgec")
        return engine

    initial = make_engine([_plan(("first", files["first"]), ("partial", files["partial"]),
                                 ("final", files["final"]))], interrupt=True)
    workspace = root / "original"
    workspace.mkdir()
    mission_id = initial.start(original_goal, background=False, workspace=str(workspace)).id
    try:
        initial.run(mission_id)
    except KeyboardInterrupt:
        pass
    else:
        raise AssertionError("Kesinti gerçek yazımdan sonra tetiklenmeliydi")

    assert writes == ["first", "partial"]
    assert not (workspace / "final.txt").exists()
    resumed = make_engine([_plan(("final", files["final"])), _plan(("fresh", files["fresh"]))])
    on_disk = resumed.store.load(mission_id)
    assert on_disk.pending_notes() == [note]
    assert [step.title for step in on_disk.interrupted_steps()] == ["partial"]

    result = resumed.run(mission_id)
    assert result.phase == "tamamlandı", result.failure_reason
    assert writes == ["first", "partial", "final"]
    for title in writes:
        assert (workspace / f"{title}.txt").read_text(encoding="utf-8") == files[title]
    settled = next(step for step in result.steps if step.title == "partial")
    assert settled.status == "doğrulandı" and settled.inflight is None
    assert settled.attempts[-1]["kesildi"] and settled.attempts[-1]["ok"] is True
    assert [entry["text"] for entry in result.inbox if entry["applied"]] == [note]
    final_prompts = [prompt for title, prompt in worker_contexts if title == "final"]
    assert len(planner_contexts) == 2 and final_prompts
    for prompt in [planner_contexts[1], *final_prompts]:
        assert all(value in prompt for value in (original_goal, note, first_summary))

    fresh = resumed.start("YENI_HEDEF_BAGLAMI", background=False)
    fresh = resumed.run(fresh.id)
    assert fresh.phase == "tamamlandı", fresh.failure_reason
    assert writes == ["first", "partial", "final", "fresh"]
    fresh_workspace = Path(fresh.workspace)
    assert fresh_workspace != workspace
    assert (fresh_workspace / "fresh.txt").read_text(encoding="utf-8") == files["fresh"]
    fresh_prompts = [prompt for title, prompt in worker_contexts if title == "fresh"]
    assert len(planner_contexts) == 3 and fresh_prompts
    for prompt in [planner_contexts[2], *fresh_prompts]:
        assert "YENI_HEDEF_BAGLAMI" in prompt
        assert all(value not in prompt for value in (original_goal, note, first_summary))


if __name__ == "__main__":
    test_resume_uses_disk_evidence_without_repeating_effects_or_leaking_context()
    print("mission_resume_evidence_test: diskten devam, tek yazım ve bağlam yalıtımı geçti")
