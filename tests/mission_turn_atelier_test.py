"""Çevrimdışı görev motoru ve araç entegrasyonu. Model yanıtları sentetiktir."""
import csv
import io
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIXTURE = ROOT / "tests" / "fixtures" / "atelier"
GOAL = "Mahalle atölyelerini planla. Başvuruları koru. Program, seçim gerekçeleri ve duyuru taslağı hazırla."
CORRECTION = "Ada salonu 14.00'te kapalı. O saatte yalnız Martı'yı kullan ve bütün teslimleri güncelle."
CHAT = "Bu arada bugün yağmurun sesi çok güzel."
CSV, REASONS, NOTICE = ("sonuc/program.csv", "sonuc/secim.md", "sonuc/duyuru.md")
HEADER = "saat,salon,kod,katilimci"
DAY = "9 Ocak 2027"
OLD_SLOT = "14,Ada,A14,13"
PROGRAM = ("10,Martı,A03,26", "10,Ada,A01,14", "11,Martı,A07,27", "11,Ada,A02,12",
           "14,Martı,A04,24", OLD_SLOT, "15,Martı,A06,19", "15,Ada,A12,11")


def contains(path, text):
    return {"kind": "file_contains", "params": {"path": path, "text": text}}


def make_plan(corrected):
    marker = contains(CSV, "14,Martı,A04,24" if corrected else OLD_SLOT)
    outputs = [contains(CSV, HEADER), contains(REASONS, "# Seçim gerekçeleri"), contains(NOTICE, DAY)]
    deliver = [("Programı güncelle" if corrected else "Programı yaz", marker),
               ("Seçimi gerekçelendir", outputs[1]), ("Duyuruyu hazırla", outputs[2]),
               ("Teslimleri geri oku", *outputs)]
    source = [] if corrected else [("Koşulları oku", contains("Kosullar.md", "Son güncelleme geçerli")),
                                   ("Başvuruları oku", contains("A14.txt", "Kâğıt heykel"))]
    result = {"understanding": "Atölye programı", "chosen": {"name": "Takvim"},
              "steps": [{"title": title, "intent": title, "checks": checks}
                        for title, *checks in source + deliver],
              "success_criteria": [marker, *outputs]}
    if corrected:
        result["superseded_criteria"] = [{"index": 1, "note": CORRECTION}]
    return json.dumps(result, ensure_ascii=False)


def seed(folder):
    rows = {}
    for line in (FIXTURE / "applications.txt").read_text(encoding="utf-8").splitlines():
        code, name, leader, starts, count, field = line.split("|")
        rows[code] = name
        body = f"{code} · {name}\nYürütücü {leader}\nBaşlangıç {starts}\nKatılımcı {count}\nAlan {field}\n"
        (folder / f"{code}.txt").write_text(body, encoding="utf-8")
    (folder / "Kosullar.md").write_bytes((FIXTURE / "conditions.md").read_bytes())
    return rows


def calls(name, *paths, **arguments):
    return {"tool_calls": [{"id": f"{name}:{i}", "name": name, "arguments": {"path": path, **arguments}}
                           for i, path in enumerate(paths)]}


class ScriptedWorker:
    """Hand-authored model responses passed through the real tool dispatcher."""

    def __init__(self, names):
        self.names = names
        self.waiting = threading.Event()
        self.release = threading.Event()
        self.prompts = []

    def __call__(self, messages, _tools):
        prompt = messages[1]["content"]
        self.prompts.append(prompt)
        title = re.search(r"ŞU ANKİ ADIM \(\d+\): (.+)", prompt)[1]
        results = [row["content"] for row in messages if row["role"] == "tool"]
        corrected = CORRECTION in prompt
        lines = [line for line in PROGRAM if not corrected or line != OLD_SLOT]
        if title == "Koşulları oku":
            if not results:
                return calls("proje_oku", "Kosullar.md")
            assert all(text in results[-1] for text in ("A04 yalnız", "A06", "A10 iptal edildi"))
        elif title == "Başvuruları oku":
            if not results:
                return calls("proje_listele", ".")
            if len(results) == 1:
                assert all(f"{code}.txt" in results[0] for code in self.names)
                return calls("proje_oku", *(f"{code}.txt" for code in self.names))
            assert all(name in content for name, content in zip(self.names.values(), results[1:], strict=True))
        elif title.startswith("Programı") and not results:
            return calls("proje_yaz", CSV, content="\n".join([HEADER, *lines]) + "\n")
        elif title == "Seçimi gerekçelendir":
            if not results:
                return calls("proje_oku", CSV)
            if len(results) == 1:
                assert all(line in results[0] for line in lines)
                if not corrected:
                    self.waiting.set()
                    assert self.release.wait(8), "Seçim adımı serbest bırakılmadı"
                selected = {code: f"{hour}:00 {room}, {count} katılımcı"
                            for hour, room, code, count in (line.split(",") for line in lines)}
                excluded = {"A10": "başvuru iptal edildi", "A13": "31 katılımcı iki salonun da kapasitesini aşıyor"}
                if corrected:
                    excluded["A14"] = "14:00 Ada kapandı, alternatif 10:00 oturumları dolu"
                reasons = ["# Seçim gerekçeleri"]
                for code, name in self.names.items():
                    if code in selected:
                        note = f"Seçildi — {selected[code]}"
                    else:
                        note = "Dışarıda — " + excluded.get(code, "uygun saatler başka alanlara veya oturumlara ayrıldı")
                    reasons.append(f"- {code} · {name} · {note}")
                return calls("proje_yaz", REASONS, content="\n".join(reasons) + "\n")
        elif title == "Duyuruyu hazırla":
            if not results:
                return calls("proje_oku", CSV, REASONS)
            if len(results) == 2:
                assert HEADER in results[0] and "# Seçim gerekçeleri" in results[1]
                invitation = [f"# {DAY} · Mahalle atölyelerine davet", "Aileleri ücretsiz oturumlara bekliyoruz."]
                for line in lines:
                    hour, room, code, _count = line.split(",")
                    invitation.append(f"- {hour}:00 · {room} · {self.names[code]}")
                return calls("proje_yaz", NOTICE, content="\n".join(invitation) + "\n")
        elif title == "Teslimleri geri oku":
            if not results:
                return calls("proje_oku", CSV, REASONS, NOTICE)
            assert all(marker in result for marker, result in zip(
                (HEADER, "# Seçim gerekçeleri", DAY), results, strict=True))
        return {"content": f"{title} adımının çıktısını gördüm."}


def verify_schedule(folder, *, corrected, delivered):
    """Read the original sources and produced files separately from the engine."""
    applications = {}
    for path in folder.glob("A*.txt"):
        title, owner, slots, seats, field = path.read_text(encoding="utf-8").splitlines()
        applications[path.stem] = [title.split(" · ")[1], owner.split()[-1], slots.split()[-1],
                                   int(seats.split()[-1]), field.split()[-1]]
    assert len(applications) == 14
    applications["A04"][2] = "14"
    applications["A06"][3] = 19
    capacities = {"Martı": 28, "Ada": 16}
    expected_slots = {(hour, room) for hour in ("10", "11", "14", "15") for room in capacities}
    if corrected:
        expected_slots.remove(("14", "Ada"))
    occupied, selected, leaders, fields, announcement = set(), set(), set(), set(), []
    reader = csv.DictReader(io.StringIO((folder / CSV).read_text(encoding="utf-8")))
    assert reader.fieldnames == HEADER.split(",")
    for row in reader:
        hour, room, code, seats = (row[field] for field in reader.fieldnames)
        name, leader, slots, people, field = applications[code]
        assert code != "A10" and code not in selected
        assert (hour, room) in expected_slots and (hour, room) not in occupied
        assert hour in slots.split(",") and int(seats) == people <= capacities[room]
        assert (hour, leader) not in leaders
        occupied.add((hour, room))
        selected.add(code)
        leaders.add((hour, leader))
        fields.add(field)
        announcement.append(f"{hour}:00 · {room} · {name}")
    assert occupied == expected_slots
    assert fields == {entry[-1] for entry in applications.values()}
    if delivered:
        reasons = (folder / REASONS).read_text(encoding="utf-8").splitlines()[1:]
        records = [line.removeprefix("- ").split(" · ", 2) for line in reasons]
        assert len(records) == len(applications) and {row[0] for row in records} == set(applications)
        assert all(name == applications[code][0] for code, name, _ in records)
        assert {code for code, _, why in records if why.startswith("Seçildi — ")} == selected
        assert all(why.startswith(("Seçildi — ", "Dışarıda — ")) for _, _, why in records)
        by_code = {code: why for code, _, why in records}
        assert "iptal edildi" in by_code["A10"] and "kapasitesini aşıyor" in by_code["A13"]
        if corrected:
            assert "14:00 Ada kapandı" in by_code["A14"]
        notice = (folder / NOTICE).read_text(encoding="utf-8")
        assert DAY in notice
        assert sorted(line[2:] for line in notice.splitlines() if line.startswith("- ")) == sorted(announcement)


class AtelierTest(unittest.TestCase):
    def exercise(self, action):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="lucy_atelier_test_")))
        self.enterContext(patch.dict(os.environ, {"JARVIS_DATA_ROOT": str(root / "data"),
                                                  "JARVIS_LOG_DIR": str(root / "logs"),
                                                  "JARVIS_KIRMIZI_CIZGI_V1": "1",
                                                  "PYTHON_DOTENV_DISABLED": "1"}))
        from core.loop_fuse import Fuse
        from core.mind import commitments
        from core.task_engine import engine, hooks, step_runner
        from core.task_engine.mission import MissionStore
        from core.turn import provenance
        from core.understanding.schema import parse
        from mind.turn_control import _redirect_mission

        folder = root / "atolye"
        folder.mkdir()
        names = seed(folder)
        sources = {path.name: path.read_bytes() for path in folder.iterdir()}
        work = ScriptedWorker(names)
        prompts, effects, notices = [], [], []

        def planner(messages):
            prompt = messages[1]["content"]
            prompts.append(prompt)
            return make_plan(CORRECTION in prompt)

        dispatch = step_runner.execute_tool

        def observe(name, args, ctx, external=None):
            if name == "proje_yaz":
                effects.append(args["path"])
            return dispatch(name, args, ctx, external)

        eng = engine.Engine(MissionStore(root / "missions"), planner_llm=planner, worker=work, env_text="yerel",
                            run_free=False, progress_judge=lambda _m: "vazgec", fuse_root=Fuse("atölye"),
                            notifier=notices.append)
        with (patch.dict(hooks._S, {"engine": eng}),
              patch.multiple(commitments, STORE=root / "commitments.json", _ITEMS=[],
                             _LOADED={"v": False, "unread": False, "readonly": False}),
              patch("perception.remote_input.channel_of", return_value="qt"),
              patch.object(step_runner, "execute_tool", side_effect=observe)):
            task_id = commitments.begin_mission(GOAL)
            mission = eng.start(GOAL, task_id=task_id, workspace=str(folder), background=True,
                                yetki=provenance.eray(GOAL, kanal="qt"))
            commitments.attach_mission(task_id, mission.id)

            def route(text, target=""):
                meaning = {"kime": "lucy", "anlam": text, "guven": 0.95, "duzelt_is_id": target}
                box = {"anlam": parse(json.dumps(meaning), is_ids={task_id})}
                _redirect_mission(box, text)
                return box.get("job_update", "")

            try:
                self.assertTrue(work.waiting.wait(8), "Seçim adımı başlamadı")
                self.assertEqual(effects, [CSV])
                self.assertEqual(route(CHAT), "")
                self.assertEqual(mission.inbox, [])
                if action == "correct":
                    self.assertIn("düzeltmeyi aldı", route(CORRECTION, task_id))
                elif action == "stop":
                    self.assertIn("durdurma verildi", hooks.kontrol(task_id, "vazgec"))
            finally:
                work.release.set()
                eng.join(mission.id, 8)
                if eng._threads[mission.id].is_alive():
                    eng.cancel(mission.id, "Test kapatıldı")
                    eng.join(mission.id, 5)
                    self.fail("Atölye görevi zamanında kapanmadı")

        saved = eng.store.load(mission.id)
        self.assertEqual({path.name: path.read_bytes() for path in folder.iterdir() if path.is_file()}, sources)
        self.assertEqual({path.name for path in folder.iterdir() if path.is_dir()}, {"sonuc"})
        self.assertTrue(eng._ctx[mission.id].tek_karar)
        self.assertTrue(all(CHAT not in prompt for prompt in (*prompts, *work.prompts)))
        outputs = {path.relative_to(folder).as_posix() for path in (folder / "sonuc").iterdir()}
        stopped = action == "stop"
        corrected = action == "correct"
        self.assertEqual(saved.phase, "vazgeçildi" if stopped else "tamamlandı", saved.failure_reason)
        self.assertEqual(outputs, {CSV} if stopped else {CSV, REASONS, NOTICE})
        verify_schedule(folder, corrected=corrected, delivered=not stopped)
        expected = [CSV] if stopped else [CSV, REASONS, NOTICE]
        if corrected:
            expected.insert(0, CSV)
            self.assertEqual([record["text"] for record in saved.inbox if record.get("applied")], [CORRECTION])
        finished = [step.title for step in saved.steps if step.status == "doğrulandı"]
        self.assertEqual(finished[:3], ["Koşulları oku", "Başvuruları oku", "Programı yaz"])
        self.assertEqual(len(finished), 3 if stopped else 7 if corrected else 6)
        self.assertEqual(effects, expected)
        self.assertEqual(len(prompts), 2 if corrected else 1)
        self.assertEqual(any(msg["kind"] == "done" for msg in notices), not stopped)

    def test_completed_with_unrelated_conversation(self):
        self.exercise("complete")

    def test_correction_replaces_in_flight_selection(self):
        self.exercise("correct")

    def test_stop_preserves_sources_and_already_written_program(self):
        self.exercise("stop")


if __name__ == "__main__":
    unittest.main()
