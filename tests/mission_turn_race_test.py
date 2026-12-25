"""Görev sürerken gelen kullanıcı düzeltmesinin ve iptalin sınırları."""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loop_fuse import Fuse
from core.task_engine import engine, model_wait, verify
from core.task_engine.mission import MissionStore

OLD = {"kind": "file_contains", "params": {"path": "result.txt", "text": "önceki"}}
NEW = {"kind": "file_contains", "params": {"path": "result.txt", "text": "güncel"}}
GATE = {"kind": "test_barrier", "params": {}}
NOTE = "İçerik önceki yerine güncel olsun"


def plan(step_check, final_check, *, correction=False, title="Yaz"):
    intent = "İçerik güncel olsun" if title == "Düzelt" else "Sonuç belgesini yaz"
    data = {"understanding": "Sonuç belgesi", "chosen": {"name": "Metin"},
            "steps": [{"title": title, "intent": intent, "checks": [step_check]}],
            "success_criteria": [final_check]}
    if correction:
        data["superseded_criteria"] = [{"index": 1, "note": NOTE}]
    return json.dumps(data, ensure_ascii=False)


def worker(messages, _tools):
    if any(row["role"] == "assistant" for row in messages):
        return {"content": "Dosya yazıldı"}
    text = "güncel" if "İçerik güncel olsun" in messages[1]["content"] else "önceki"
    return {"tool_calls": [{"id": "yaz", "name": "proje_yaz",
                           "arguments": {"path": "result.txt", "content": text}}]}


class MissionTurnRaceTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"JARVIS_LOG_DIR": str(root / "logs"),
                                                 "JARVIS_DATA_ROOT": str(root / "data")}))
        self.enterContext(patch.object(engine, "tek_karar", return_value=False))
        self.store = MissionStore(root / "missions")
        self.ws = root / "work"
        self.ws.mkdir()
        self.notes = []
        self.plans = []
        self.started = threading.Event()
        self.released = threading.Event()

    def barrier(self):
        self.started.set()
        if not self.released.wait(5):
            raise AssertionError("Denetimden devam sinyali gelmedi")

    def conduct(self, plans, *, cancel=False, judge=None, critic=None, work=worker):
        answers = iter(plans)

        def planner(messages):
            self.plans.append(messages)
            answer = next(answers)
            return answer() if callable(answer) else answer

        eng = engine.Engine(self.store, planner_llm=planner, env_text="test", worker=work,
                            run_free=False, fuse_root=Fuse("test"), progress_judge=judge or (lambda _m: "vazgec"),
                            mission_critic=critic, notifier=self.notes.append)
        mission = eng.start("Sonuç belgesini yaz", background=True, workspace=str(self.ws))
        try:
            self.assertTrue(self.started.wait(5), "Yürütme beklenen kesinti noktasına ulaşmadı")
            if cancel:
                self.assertTrue(eng.cancel(mission.id, "Eray durdurdu"))
            else:
                self.assertTrue(eng.add_note(mission.id, NOTE, user_channel="yazı"))
        finally:
            self.released.set()
            eng.join(mission.id, 5)
            if eng._threads[mission.id].is_alive():
                eng.cancel(mission.id, "Test bekleyişi kapatıldı")
                eng.join(mission.id, 5)
                self.fail("Düzeltme veya iptal işçiye zamanında ulaşmadı")
        return self.store.load(mission.id)

    def assert_corrected(self, mission):
        self.assertEqual(mission.phase, "tamamlandı", mission.failure_reason)
        self.assertEqual((self.ws / "result.txt").read_text(encoding="utf-8"), "güncel")
        self.assertEqual(mission.success_criteria[0].params, NEW["params"])
        self.assertEqual(mission.pending_notes(), [])

    def test_step_verifier_does_not_adopt_result_after_correction(self):
        def barrier_check(_ws, _ctx):
            self.barrier()
            return True, "eski adımın doğrulayıcı cevabı"

        verifier = verify.Verifier("test_barrier", barrier_check, "", "")
        with patch.dict(verify.VERIFIERS, {"test_barrier": verifier}):
            mission = self.conduct([plan(GATE, OLD), plan(NEW, NEW, correction=True, title="Düzelt")])
        self.assert_corrected(mission)
        self.assertFalse(any(e["detail"] == "eski adımın doğrulayıcı cevabı" for e in mission.evidence))
        self.assertEqual([s.title for s in mission.steps], ["Düzelt"])

    def test_final_verifier_does_not_adopt_result_after_cancel(self):
        def barrier_check(_ws, _ctx):
            self.barrier()
            return True, "iptalden dönen cevap"

        verifier = verify.Verifier("test_barrier", barrier_check, "", "")
        with patch.dict(verify.VERIFIERS, {"test_barrier": verifier}):
            mission = self.conduct([plan(OLD, GATE)], cancel=True)
        self.assertEqual(mission.phase, "vazgeçildi")
        self.assertEqual(mission.failure_reason, "Eray durdurdu")
        self.assertFalse(any(e["detail"] == "iptalden dönen cevap" for e in mission.evidence))

    def test_progress_verdict_does_not_stop_corrected_goal(self):
        def judge(_mission):
            self.barrier()
            return "vazgec"

        mission = self.conduct([plan(OLD, NEW), plan(OLD, NEW),
                                plan(NEW, NEW, correction=True, title="Düzelt")], judge=judge)
        self.assert_corrected(mission)
        self.assertFalse(any(row["karar"] == "vazgec" for row in mission.elestiri))

    def test_progress_verdict_does_not_override_cancel(self):
        def judge(_mission):
            self.barrier()
            return "vazgec"

        mission = self.conduct([plan(OLD, NEW), plan(OLD, NEW)], cancel=True, judge=judge)
        self.assertEqual(mission.phase, "vazgeçildi")
        self.assertEqual(mission.failure_reason, "Eray durdurdu")
        self.assertFalse(any(row["karar"] == "vazgec" for row in mission.elestiri))

    def test_old_planner_error_does_not_stop_corrected_goal(self):
        def broken_plan():
            self.barrier()
            raise ValueError("eski istek için sağlayıcı yanıtı")

        mission = self.conduct([broken_plan, plan(NEW, NEW, correction=True, title="Düzelt")])
        self.assert_corrected(mission)
        self.assertNotIn(NOTE, self.plans[0][-1]["content"])
        self.assertIn(NOTE, self.plans[1][-1]["content"])

    def test_critic_verdict_does_not_replan_superseded_goal(self):
        def critic(mission):
            if not mission.inbox:
                self.barrier()
                return {"karar": "duzelt", "eksikler": ["Eski hedefin eleştirisi"]}
            return {"karar": "kabul"}

        mission = self.conduct([plan(OLD, OLD), plan(NEW, NEW, correction=True, title="Düzelt")], critic=critic)
        self.assert_corrected(mission)
        self.assertEqual([row["karar"] for row in mission.elestiri], ["kabul"])
        self.assertNotIn("Eski hedefin eleştirisi", str(self.plans[1]))

    def test_correction_wakes_old_worker_model_backoff(self):
        def work(messages, tools):
            if "İçerik güncel olsun" not in messages[1]["content"]:
                raise ConnectionError("sentetik kesinti")
            return worker(messages, tools)

        with (patch.object(engine.Engine, "_model_yok", side_effect=lambda *_: self.started.set()),
              patch.object(model_wait, "BACKOFF_SN", (30.0,))):
            mission = self.conduct([plan(OLD, OLD), plan(NEW, NEW, correction=True, title="Düzelt")], work=work)
        self.assert_corrected(mission)

    def test_parent_control_wakes_child_waiting_for_provider(self):
        for stop in (False, True):
            eng = engine.Engine(self.store, env_text="test", run_free=False)
            root = self.store.create("Ana iş", phase="sırada")
            child = self.store.create("Alt iş", kind="alt", parent_id=root.id, phase="sırada")
            for m in (root, child):
                eng._live[m.id] = m
                eng._ctx[m.id] = engine.MissionContext(eng, m)
            ctx = eng._ctx[child.id]
            waiting, woke = threading.Event(), []

            def backoff():
                with ctx.control_changed:
                    waiting.set()
                    woke.append(ctx.wait_model_interrupt(3))

            thread = threading.Thread(target=backoff)
            thread.start()
            self.assertTrue(waiting.wait(2))
            self.assertTrue(eng.cancel(root.id) if stop else eng.add_note(root.id, NOTE))
            thread.join(1)
            self.assertEqual(woke, [True])

    def test_same_child_title_requires_matching_goal_and_criteria(self):
        def fanout(target, checks, *, barrier=False):
            return json.dumps({"understanding": "Sonuç belgesi", "chosen": {"name": "Dağıt"},
                               "steps": [{"title": "Dağıt", "intent": "Belgeyi alt işte yaz", "tur": "dagit",
                                          "checks": [GATE] if barrier else [],
                                          "alt_isler": [{"baslik": "Ana belge", "hedef": target,
                                                         "basari_olcutleri": [checks]}]}],
                               "success_criteria": [{"kind": "file_exists", "params": {"path": "root.txt"}}]},
                              ensure_ascii=False)

        def barrier_check(_ws, _ctx):
            self.barrier()
            return True, "önceki dağıtımın kontrolü"

        (self.ws / "root.txt").write_text("ana görev", encoding="utf-8")
        verifier = verify.Verifier("test_barrier", barrier_check, "", "")
        with (patch.object(engine, "tek_karar", return_value=True),
              patch.object(engine.Engine, "_tek_kapi", return_value=True),
              patch.dict(verify.VERIFIERS, {"test_barrier": verifier})):
            mission = self.conduct([fanout("İçerik önceki olsun", OLD, barrier=True),
                                    fanout("İçerik güncel olsun", NEW)])
        self.assertEqual(mission.phase, "tamamlandı", mission.failure_reason)
        self.assertEqual(len(mission.alt_isler), 2)
        old, new = [self.store.load(mid) for mid in mission.alt_isler]
        self.assertEqual((Path(old.workspace) / "result.txt").read_text(encoding="utf-8"), "önceki")
        self.assertEqual((Path(new.workspace) / "result.txt").read_text(encoding="utf-8"), "güncel")
        self.assertEqual(mission.steps[0].alt_isler[0]["mid"], new.id)


if __name__ == "__main__":
    unittest.main()
