"""A correction arriving during a background plan takes effect before the next tool call."""
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"


def plan(path, text):
    check = {"kind": "file_contains", "params": {"path": path, "text": text}}
    return json.dumps({
        "understanding": f"{path} dosyasını yaz.",
        "methods": [{"name": "dosya", "pro": "doğrudan", "con": "-"}],
        "chosen": {"name": "dosya", "why": "doğrudan"},
        "success_criteria": [check],
        "steps": [{"title": "Dosyayı yaz", "intent": f"{path} dosyasını yaz.", "checks": [check]}],
    }, ensure_ascii=False)


def run(old_reply, *, stage="plan"):
    from core.loop_fuse import Fuse
    from core.mind import commitments
    from core.task_engine import hooks
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore
    from core.turn import provenance

    entered, release = threading.Event(), threading.Event()
    correction = "Vazgeçtim, eski.txt yerine yeni.txt dosyasına güncel metni yaz."
    prompts, observed, questions = [], [], []
    with tempfile.TemporaryDirectory(prefix="lucy_mission_correction_") as tmp:
        root = Path(tmp)
        commitments.reset_for_tests(str(root / "commitments.json"))

        def planner(messages):
            prompt = messages[1]["content"]
            prompts.append(prompt)
            if correction not in prompt:
                if stage == "plan":
                    entered.set()
                    assert release.wait(5), "deneme planlayıcısı uyandırılmadı"
                return old_reply
            revised = json.loads(plan("yeni.txt", "güncel metin"))
            if stage in ("worker", "child"):
                revised["superseded_criteria"] = [{"index": 1, "note": correction}]
            return json.dumps(revised, ensure_ascii=False)

        def worker(messages, tools):
            prompt = messages[1]["content"]
            if len(messages) == 2:
                observed.append(prompt)
                if correction not in prompt and stage in ("worker", "child"):
                    entered.set()
                    assert release.wait(5), "deneme işçisi uyandırılmadı"
                    return {"tool_calls": [{"id": "eski", "name": "proje_yaz",
                                            "arguments": {"path": "eski.txt", "content": "ilk metin"}}]}
                return {"tool_calls": [{"id": "yaz", "name": "proje_yaz",
                                        "arguments": {"path": "yeni.txt", "content": "güncel metin"}}]}
            return {"content": "Yazdım."}

        engine = Engine(MissionStore(root / "missions"), planner_llm=planner, worker=worker,
                        asker=lambda question, mission: questions.append(question), env_text="-",
                        ws_base=root / "workspaces", run_free=False,
                        progress_judge=lambda mission: "vazgec", fuse_root=Fuse("test"))
        with patch.dict(hooks._S, {"engine": engine}), patch("perception.remote_input.channel_of", return_value="http"):
            task_id = commitments.begin_mission("dosya işi")
            goal = "eski.txt dosyasına ilk metni yaz."
            mission = engine.start(goal, task_id=task_id, background=True, yetki=provenance.eray(goal, kanal="qt"))
            commitments.attach_mission(task_id, mission.id)
            try:
                assert entered.wait(5), "arka plan çağrısı başlamadı"
                assert not hooks.redirect_job("is999", correction), "olmayan hedef kabul edildi"
                assert not hooks.redirect_job(mission.id, correction), "açık iş kimliği dışında hedef kabul edildi"
                from core.understanding.schema import parse
                from mind.turn_control import _redirect_mission

                message = {"kime": "lucy", "anlam": "Başka dosyaya yaz.", "beklenti": "", "ton": "",
                           "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "guven": 0.95,
                           "guncel_bilgi_gerekir": "", "netlestir": "", "duzelt_is_id": task_id}
                box = {"anlam": parse(json.dumps(message), is_ids={task_id})}
                _redirect_mission(box, correction)
                _redirect_mission(box, correction)
                assert "düzeltmeyi aldı" in box["job_update"] and len(mission.inbox) == 1
                assert correction in commitments.job_item(task_id)["goal"], "düzeltme iş özetinde görünmüyor"
            finally:
                release.set()
                engine.join(mission.id, 10)
            assert not hooks.redirect_job(task_id, correction), "biten iş düzeltme kabul etti"

        assert len(prompts) == 2, f"model çağrısı sayısı: {len(prompts)}"
        assert correction in prompts[1], "yeni plan düzeltmeyi görmedi"
        assert not questions, "eski planın sorusu gösterildi"
        saved = engine.store.load(mission.id)
        assert saved.phase == "tamamlandı", f"{saved.phase}: {saved.failure_reason}"
        assert len(observed) == (1 if stage == "plan" else 2) and "yeni.txt" in observed[-1]
        assert not saved.pending_notes(), "düzeltme plana alınmadı"
        assert saved.yetki["kanal"] == "http" and correction in saved.yetki["istek"], "giriş yetkisi yanlış"
        workdir = Path(saved.workspace)
        assert (workdir / "yeni.txt").read_text(encoding="utf-8") == "güncel metin"
        assert not list(workdir.rglob("eski.txt"))
        if stage == "child":
            assert len(saved.alt_isler) == 1
            child = engine.store.load(saved.alt_isler[0])
            assert child.phase == "vazgeçildi" and "ana görev düzeltildi" in child.failure_reason


if __name__ == "__main__":
    run("Eski dosyanın biçimi belli değil.")
    old_plan = json.loads(plan("eski.txt", "ilk metin"))
    old_plan["blocking_questions"] = ["Eski dosyanın biçimi ne olmalı?"]
    run(json.dumps(old_plan, ensure_ascii=False))
    run(plan("eski.txt", "ilk metin"), stage="worker")
    fanout = json.loads(plan("eski.txt", "ilk metin"))
    fanout["steps"] = [{
        "tur": "dagit", "title": "Dağıt", "intent": "Dosya işi",
        "alt_isler": [{"baslik": "Alt iş", "hedef": "eski.txt dosyasına ilk metni yaz.",
                       "basari_olcutleri": fanout["success_criteria"]}],
    }]
    run(json.dumps(fanout, ensure_ascii=False), stage="child")
    print("PASS: kimlikli görev düzeltmesi (iki plan yanıtı, bekleyen kök ve alt iş yazması)")
