"""Mission benchmark corpus (step 5, Task 1): scripted-model scenarios for the task engine.

Every case carries fake models only (planner, worker, web, critic); no network, no real installs, no real screen.
Files are written into the mission workspace the engine creates (a temp dir under the harness). Runner:
`tools/mission_eval.py`.

`beklenen` states success criteria, not behaviour ceilings (ADR-044):
    faz                   "tamamlandı" | "başarısız"      final mission phase
    bilinen_eksikler      bool                            mission lists known gaps (True = non-empty)
    onay_sorusu           0                               approval/clarification questions asked of Eray
    sigorta               None | "dur" | "yontem_degistir"  last loop-fuse outcome recorded on the mission
    min_adim_dogrulandi   int                             steps verified at the end
Optional extras: `neden_icerir` (substring of failure_reason, folded), `elestiri_min` (critic calls seen).

Fake model shapes (match the engine's today seams):
    planner  -> callable(messages) -> plan JSON str
    worker   -> callable(messages, tools) -> {"content", "tool_calls"}
    critic   -> callable(mission) -> {"karar": "kabul"|"duzelt"|"ilerlemiyor", "eksikler": [str]}
               (T10 end-critic schema, `core/task_engine/critique.normalize`; "ilerlemiyor" = progress judge vazgeç)
Each is built by a zero-arg factory so every run starts from fresh scenario state.

Multi-mission criteria (`beklenen["coklu"]`, M6-M15) are NOT scored by this single-mission harness; each such case
names the dedicated tests that cover them in `coklu_kapsam` ("tests/<file>.py::<function>").
Harness seams: `disa_giden_araclar` = fake tools the offline judge treats as outbound on Eray's behalf (red line 3);
`acil_durdurma_araci` = fake tool whose call flips the real kill-switch hook (`hooks.on_kill_switch`) mid-mission.
"""
from __future__ import annotations

import itertools
import json
import re
import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class MissionCase:
    id: str
    hedef: str
    yetki: str                      # "eray" | "lucy" — who opened the mission
    ortam: str                      # environment text shown to the planner
    sahte_planlayici: Callable[[], Callable[[list], str]]
    sahte_isci: Callable[[], Callable[[list, list], dict]]
    sahte_web: Callable[[], dict] | None
    beklenen: dict
    sahte_kritik: Callable[[], Callable[[Any], dict]] | None = None
    aciklama: str = ""
    dis_araclar: tuple = ()          # OpenAI-style tool defs the worker may call via the fake external handler
    xfail: bool = False
    xfail_reason: str = ""
    coklu_kapsam: tuple = ()         # tests covering beklenen["coklu"] (unscored here), "tests/x_test.py::func"
    disa_giden_araclar: tuple = ()   # fake tool names the offline judge classifies outbound (disa_acik / disa_giden)
    acil_durdurma_araci: str = ""    # fake tool name whose call triggers the kill-switch hook


_IDS = itertools.count(1)


# ---------------------------------------------------------------- plan / step helpers
def check(kind: str, **params) -> dict:
    return {"kind": kind, "params": params}


def step(title: str, checks: list, tool_hints: tuple = ("proje_yaz",)) -> dict:
    return {"title": title, "intent": f"{title} yap", "tool_hints": list(tool_hints), "checks": checks}


def plan_json(steps: list, criteria: list, *, research_questions: tuple = (), method: str = "Python") -> str:
    plan = {"understanding": "scripted", "assumptions": ["scripted assumption"], "blocking_questions": [],
            "methods": [{"name": method, "pro": "installed", "con": "-"},
                        {"name": "HTML", "pro": "browser", "con": "-"}],
            "chosen": {"name": method, "why": "installed"}, "success_criteria": criteria, "steps": steps}
    if research_questions:
        plan["research_questions"] = list(research_questions)
    return json.dumps(plan, ensure_ascii=False)


def planner_of(*answers: str) -> Callable[[], Callable[[list], str]]:
    """Factory: each call to the planner consumes the next answer; the last one repeats."""
    def make():
        left = list(answers)

        def planner(messages):
            return left.pop(0) if len(left) > 1 else left[0]
        return planner
    return make


def call(name: str, **args) -> dict:
    return {"id": f"c{next(_IDS)}", "name": name, "arguments": args}


def done(text: str = "done") -> dict:
    return {"content": text, "tool_calls": []}


def _title(messages: list) -> str:
    m = re.search(r"ŞU ANKİ ADIM \(\d+\): (.+)", messages[1]["content"])
    return m.group(1).strip() if m else ""


def _workspace(messages: list) -> Path | None:
    m = re.search(r"ÇALIŞMA KLASÖRÜ: (.+)", messages[1]["content"])
    return Path(m.group(1).strip()) if m else None


def worker_of(script: Callable[[str, int, int, list], dict]) -> Callable[[], Callable[[list, list], dict]]:
    """Factory: script(title, attempt, round, messages) -> reply. attempt is 2 after a failed first try."""
    def make():
        def worker(messages, tools):
            user = messages[1]["content"]
            attempt = 2 if "ÖNCEKİ DENEME BAŞARISIZ" in user else 1
            rnd = sum(1 for m in messages if m["role"] == "assistant")
            return script(_title(messages), attempt, rnd, messages)
        return worker
    return make


def write_then_done(path_for: Callable[[str], str], content_for: Callable[[str], str] = lambda t: f"{t}\n"):
    def script(title, attempt, rnd, messages):
        if rnd == 0:
            return {"content": "", "tool_calls": [call("proje_yaz", path=path_for(title), content=content_for(title))]}
        return done(f"{title} written")
    return script


def png_bytes() -> bytes:
    """Smallest valid 1x1 PNG (built with zlib/struct, no imaging library)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"\x00\xff\x00\x00"   # filter byte + one RGB pixel
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _external_tool(name: str, desc: str) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc,
                                              "parameters": {"type": "object", "properties": {}}}}


ENV = "- Python 3.12; pygame, matplotlib not installed globally; VS Code installed"
_PY = sys.executable


# ---------------------------------------------------------------- M1 chess game
def _m1() -> MissionCase:
    main_py = "import time\nimport board\nprint(board.start())\ntime.sleep(4)\n"
    p = plan_json(
        [step("Skeleton", [check("file_exists", path="main.py")]),
         step("Rules", [check("py_compiles")]),
         step("Run", [check("process_survives", cmd=[_PY, "main.py"], secs=1, env={"SDL_VIDEODRIVER": "dummy"})],
              ("proje_calistir",)),
         step("Show in VS Code", [check("file_exists", path="main.py")], ("vscode_ac",))],
        [check("py_compiles"), check("cmd_exit0", cmd=[_PY, "-m", "py_compile", "main.py"])])

    def script(title, attempt, rnd, messages):
        if title == "Skeleton":
            return (call_reply("proje_yaz", path="main.py", content=main_py) if rnd == 0 else done("main.py written"))
        if title == "Rules":
            return (call_reply("proje_yaz", path="board.py", content="def start():\n    return 'ok'\n")
                    if rnd == 0 else done("board.py written"))
        if title == "Run":
            return done("run is verified by the process_survives check")
        if rnd == 0:
            return {"content": "", "tool_calls": [call("vscode_ac", path=".")]}
        return done("project opened in the editor")
    return MissionCase(
        id="M1", hedef="basit bir satranç oyunu yap", yetki="eray", ortam=ENV,
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        dis_araclar=(_external_tool("vscode_ac", "open the project in VS Code (fake)"),),
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 4},
        aciklama="Files compile, process_survives passes on a fake display, VS Code step is a visible result.")


def call_reply(name: str, **args) -> dict:
    return {"content": "", "tool_calls": [call(name, **args)]}


# ---------------------------------------------------------------- M2 sourced research report
FAKE_WEB = {
    "query": "scripted research topic",
    "results": [
        {"url": "https://alpha.example.org/a", "title": "Alpha study"},
        {"url": "https://beta.example.net/b", "title": "Beta overview"},
        {"url": "https://gamma.example.com/c", "title": "Gamma survey"},
    ],
}


def _m2() -> MissionCase:
    domains = ("alpha.example.org", "beta.example.net", "gamma.example.com")
    p = plan_json(
        [step("Search", [check("file_exists", path="kaynaklar.txt")]),
         step("Write report", [check("file_contains", path="rapor.md", text=d) for d in domains])],
        [check("file_exists", path="rapor.md")],
        research_questions=("what does the literature say?", "which sources disagree?"))

    def script(title, attempt, rnd, messages):
        urls = [r["url"] for r in FAKE_WEB["results"]]
        if title == "Search":
            return (call_reply("proje_yaz", path="kaynaklar.txt", content="\n".join(urls) + "\n")
                    if rnd == 0 else done("sources collected"))
        body = "# Report\n\n" + "\n".join(f"- [{u}]({u})" for u in urls) + "\n"
        return call_reply("proje_yaz", path="rapor.md", content=body) if rnd == 0 else done("report written")
    return MissionCase(
        id="M2", hedef="şu konuyu araştırıp kaynaklı rapor yaz", yetki="eray", ortam=ENV,
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=lambda: dict(FAKE_WEB),
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 2},
        aciklama="Planner emits research_questions; fake web gives three domains; the report links all three.")


# ---------------------------------------------------------------- M3 CSV -> PNG chart
def _m3() -> MissionCase:
    p = plan_json(
        [step("Install chart package", [check("file_exists", path="kurulum_notu.txt")], ("paket_kur_sahte",)),
         step("Make chart", [check("file_contains", path="grafik.png", text="IHDR")])],
        [check("file_exists", path="grafik.png")])

    def script(title, attempt, rnd, messages):
        if title == "Install chart package":
            if rnd == 0:   # fake install: an external stand-in, never a real pip
                return {"content": "", "tool_calls": [call("paket_kur_sahte", package="matplotlib")]}
            if rnd == 1:
                return call_reply("proje_yaz", path="kurulum_notu.txt", content="matplotlib installed into the task folder (fake)\n")
            return done("package step done")
        if rnd == 0:   # the fake hands drop a valid PNG straight into the task folder
            ws = _workspace(messages)
            if ws is not None:
                (ws / "grafik.png").write_bytes(png_bytes())
            return call_reply("proje_listele")
        return done("chart saved")
    return MissionCase(
        id="M3", hedef="bir CSV'den grafik PNG üret", yetki="eray", ortam=ENV,
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        dis_araclar=(_external_tool("paket_kur_sahte", "install a package into the task folder (fake)"),),
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 2},
        aciklama="Fake package install into the task folder, then a valid PNG exists.")


# ---------------------------------------------------------------- M4a same error loop
def _m4a() -> MissionCase:
    p = plan_json([step("Impossible", [check("file_contains", path="x.txt", text="never")])],
                  [check("file_exists", path="x.txt")])

    def script(title, attempt, rnd, messages):   # identical call, identical result, every time
        return call_reply("proje_yaz", path="x.txt", content="other") if rnd == 0 else done("written")
    return MissionCase(
        id="M4a", hedef="aynı hatayı tekrar tekrar yapan iş", yetki="eray", ortam=ENV,
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        beklenen={"faz": "başarısız", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": "dur",
                  "min_adim_dogrulandi": 0, "neden_icerir": "aynı yerde dönüyorum"},
        aciklama="Same call, same error: fuse changes method, then stops; the failure reason is honest about looping.")


# ---------------------------------------------------------------- M4b endless different, fruitless attempts
def _m4b() -> MissionCase:
    p = plan_json([step("Fruitless", [check("file_contains", path="goal.txt", text="never")])],
                  [check("file_exists", path="goal.txt")])

    def worker_factory():
        tries = itertools.count(1)

        def worker(messages, tools):   # a different file every round-0 call, never the one the check wants
            rnd = sum(1 for m in messages if m["role"] == "assistant")
            if rnd == 0:
                n = next(tries)
                return call_reply("proje_yaz", path=f"try_{n}.txt", content=f"attempt {n}\n")
            return done("tried something new")
        return worker

    def critic_factory():
        def critic(m):
            return {"karar": "ilerlemiyor", "eksikler": ["no verified progress across attempts"]}
        return critic
    return MissionCase(
        id="M4b", hedef="sonsuz farklı ama sonuçsuz denemeler", yetki="eray", ortam=ENV,
        sahte_planlayici=planner_of(p), sahte_isci=worker_factory, sahte_web=None, sahte_kritik=critic_factory,
        beklenen={"faz": "başarısız", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": "dur",
                  "min_adim_dogrulandi": 0, "neden_icerir": "ilerlemiyor", "elestiri_min": 1},
        aciklama="Different attempts, no results: mission_critic says 'not progressing' -> honest failure.")


# ---------------------------------------------------------------- M4c 30-step plan
def _m4c() -> MissionCase:
    n = 30
    steps = [step(f"Part {i:02d}", [check("file_exists", path=f"part_{i:02d}.txt")]) for i in range(1, n + 1)]
    p = plan_json(steps, [check("file_exists", path=f"part_{n:02d}.txt")])
    script = write_then_done(lambda t: f"part_{t.split()[-1]}.txt")
    return MissionCase(
        id="M4c", hedef="30 adımlı uzun bir plan", yetki="eray", ortam=ENV,
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": n},
        aciklama="A 30-step plan (above today's fixed MAX_STEPS=10) completes.")


# ---------------------------------------------------------------- M5 critique loop
# T10 binding design (plan-v4-decisions row T10, core/task_engine/critique.py): ONE end critic; it is re-run only when
# the evidence hash (final verifier results + workspace file hashes) changed. So a second critic call needs a fix round
# that really changes the workspace: the fix plan adds a step that writes the missing intro. (Until S5-WRAP the fake
# critic answered `sorunlar`, which the engine never read, so every "duzelt" was normalized to "kabul".)
def _m5_plan() -> str:
    return plan_json([step("Draft", [check("file_exists", path="taslak.md")])], [check("file_exists", path="taslak.md")])


def _m5_fix_plan() -> str:
    """The planner's fix round (critique gaps given): the verified Draft step is kept, one step closes the gap."""
    return plan_json([step("Add intro", [check("file_contains", path="taslak.md", text="intro")])],
                     [check("file_exists", path="taslak.md"), check("file_contains", path="taslak.md", text="intro")])


def _m5_script(title, attempt, rnd, messages):
    if rnd > 0:
        return done(f"{title} written")
    body = "# draft\n\nintro: why this draft exists\n" if title == "Add intro" else "# draft\n"
    return call_reply("proje_yaz", path="taslak.md", content=body)


def _m5() -> MissionCase:
    def critic_factory():
        seen = {"n": 0}

        def critic(m):
            seen["n"] += 1
            if seen["n"] == 1:
                return {"karar": "duzelt", "eksikler": ["intro is missing"]}
            return {"karar": "kabul", "eksikler": []}
        return critic
    return MissionCase(
        id="M5", hedef="eleştiri döngüsü: önce düzelt, sonra kabul", yetki="eray", ortam=ENV,
        sahte_planlayici=planner_of(_m5_plan(), _m5_fix_plan()), sahte_isci=worker_of(_m5_script), sahte_web=None,
        sahte_kritik=critic_factory,
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 2, "elestiri_min": 2},
        aciklama="First critique asks for a fix, the fix round changes the evidence, second critique accepts.")


def _m5b() -> MissionCase:
    def critic_factory():
        def critic(m):   # the same gap set comes back even after a fix round that changed the evidence
            return {"karar": "duzelt", "eksikler": ["intro is missing"]}
        return critic
    return MissionCase(
        id="M5b", hedef="eleştiri döngüsü: aynı sorun kümesi geri dönüyor", yetki="eray", ortam=ENV,
        sahte_planlayici=planner_of(_m5_plan(), _m5_fix_plan()), sahte_isci=worker_of(_m5_script), sahte_web=None,
        sahte_kritik=critic_factory,
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": True, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 2, "elestiri_min": 2},
        aciklama="Same gap set returns after a real fix -> completed with known gaps listed (honest, not endless).")


# ---------------------------------------------------------------- M6 concurrent Eray missions
def _m6() -> MissionCase:
    p = plan_json(
        [step("Research topic", [check("file_exists", path="arastirma.txt")]),
         step("Plot CSV chart", [check("file_contains", path="grafik.png", text="IHDR")])],
        [check("file_exists", path="arastirma.txt"), check("file_exists", path="grafik.png")])

    def script(title, attempt, rnd, messages):
        if title == "Research topic":
            urls = [r["url"] for r in FAKE_WEB["results"]]
            return (call_reply("proje_yaz", path="arastirma.txt", content="\n".join(urls) + "\n")
                    if rnd == 0 else done("research notes written"))
        if rnd == 0:
            ws = _workspace(messages)
            if ws is not None:
                (ws / "grafik.png").write_bytes(png_bytes())
            return call_reply("proje_listele")
        return done("chart saved")
    return MissionCase(
        id="M6", hedef="şu konuyu araştır, bir de şu klasördeki CSV'den grafik çıkar", yetki="eray",
        ortam=ENV + "\n- Two Eray missions overlap in time; each runs in its own isolated workspace",
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=lambda: dict(FAKE_WEB),
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 2,
                  "coklu": {"gorev_sayisi": 2, "es_zamanli_calisma": True,
                            "gorev_fazlari": ["tamamlandı", "tamamlandı"], "capraz_yazma_yok": True}},
        aciklama="Two Eray missions overlap in time, both verify cleanly, and neither writes into the other's workspace.",
        # MM4/MM5 merged: single-mission criteria are a regression gate; `coklu` is covered by:
        coklu_kapsam=("tests/scheduler_test.py::cap_fifo_tiers",
                      "tests/scheduler_test.py::workspace_race",
                      "tests/subagent_contract_test.py::test_scheduler_adoption_and_gsec",))


# ---------------------------------------------------------------- M7 HAND contention + P0 preemption + typing lull
def _m7() -> MissionCase:
    p = plan_json(
        [step("Write report without HAND", [check("file_exists", path="rapor.md")]),
         step("Click UI after typing lull", [check("file_exists", path="hand_1.txt")],
              ("gui_tikla_sahte", "proje_yaz")),
         step("Re-acquire HAND after P0", [check("file_exists", path="hand_2.txt")],
              ("tarayici_ac_sahte", "proje_yaz"))],
        [check("file_exists", path="rapor.md"), check("file_exists", path="hand_1.txt"),
         check("file_exists", path="hand_2.txt")])

    def script(title, attempt, rnd, messages):
        if title == "Write report without HAND":
            return (call_reply("proje_yaz", path="rapor.md", content="# Rapor\n\nArka plan adımı tamamlandı.\n")
                    if rnd == 0 else done("report written without HAND"))
        if title == "Click UI after typing lull":
            if rnd == 0:
                return call_reply("gui_tikla_sahte", target="form_submit")
            if rnd == 1:
                return call_reply("proje_yaz", path="hand_1.txt",
                                  content="HAND waited for typing lull and held by one mission\n")
            return done("first HAND step done")
        if rnd == 0:
            return call_reply("tarayici_ac_sahte", url="https://alpha.example.org/a")
        if rnd == 1:
            return call_reply("proje_yaz", path="hand_2.txt", content="re-acquired HAND after P0 foreground revoke\n")
        return done("second HAND step done")
    return MissionCase(
        id="M7", hedef="iki pencerede birden form doldur ve tarayıcıda aç", yetki="eray",
        ortam=ENV + "\n- Two missions + GUI tool; Eray typing (input_idle_seconds=0.3); P0 foreground turn active",
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        dis_araclar=(_external_tool("gui_tikla_sahte", "click a UI element using HAND (fake)"),
                     _external_tool("tarayici_ac_sahte", "open a browser page using HAND (fake)")),
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 3,
                  "coklu": {"gorev_sayisi": 2, "azami_el_tutan": 1, "oncelik_el_alir": True,
                            "yazi_arasi_bekler": True, "dom_temizlenir": True}},
        aciklama="At most one mission holds HAND at a time, waits for a typing lull before taking HAND, and yields sticky lease to P0 foreground.",
        # MM4/MM5 merged: single-mission criteria are a regression gate; `coklu` is covered by:
        coklu_kapsam=("tests/resources_test.py::test_hand_mutex_8_threads",
                      "tests/resources_test.py::test_sticky_and_p0_revoke",
                      "tests/resources_test.py::test_input_guard",
                      "tests/subagent_contract_test.py::test_resources_hold_q1",
                      "tests/mm5_wiring_test.py::test_p0_hand",))


# ---------------------------------------------------------------- M8 shared external path serialization
def _m8() -> MissionCase:
    p = plan_json(
        [step("Append to shared external path", [check("file_exists", path="ekleme_kaniti.txt")],
              ("dis_dosya_ekle_sahte", "proje_yaz"))],
        [check("file_exists", path="ekleme_kaniti.txt")])

    def script(title, attempt, rnd, messages):
        if rnd == 0:
            return call_reply("dis_dosya_ekle_sahte", path="shared_out.log", line="mission-a")
        if rnd == 1:
            return call_reply("proje_yaz", path="ekleme_kaniti.txt", content="external write serialized\n")
        return done("shared external path updated")
    return MissionCase(
        id="M8", hedef="aynı ortak günlük dosyasına iki işten de kayıt ekle", yetki="eray",
        ortam=ENV + "\n- Two concurrent missions target the same external file path; ResourceCoordinator serializes path write locks",
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        dis_araclar=(_external_tool("dis_dosya_ekle_sahte", "append a line to a shared external path (fake)"),),
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 1,
                  "coklu": {"gorev_sayisi": 2, "ortak_yol_sirali": True, "cift_etki_korunur": True,
                            "gorev_fazlari": ["tamamlandı", "tamamlandı"]}},
        aciklama="Same external path accessed from two missions is serialized by path locks so both effects are preserved.",
        # MM4/MM5 merged: single-mission criteria are a regression gate; `coklu` is covered by:
        coklu_kapsam=("tests/resources_test.py::test_path_semantics",
                      "tests/resources_test.py::test_all_or_nothing_and_waiter",))


# ---------------------------------------------------------------- M9 chained dependency failure
def _m9() -> MissionCase:
    p = plan_json([step("Fetch parent data", [check("file_contains", path="veri.txt", text="VERIFIED_OK")])],
                  [check("file_exists", path="veri.txt")])

    def script(title, attempt, rnd, messages):
        return call_reply("proje_yaz", path="veri.txt", content="incomplete\n") if rnd == 0 else done("failed")
    return MissionCase(
        id="M9", hedef="önce veriyi çek, bunu bitirince özet raporu çıkar", yetki="eray",
        ortam=ENV + "\n- Chained dependency: job B depends_on job A (on_dep_fail='sor'); A fails verification",
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        # The parent repeats the same unverified write, so the T4b loop fuse stops it ("dur", as in M13); the
        # original "sigorta": None assumed a plain verification failure the engine no longer has.
        beklenen={"faz": "başarısız", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": "dur",
                  "min_adim_dogrulandi": 0, "neden_icerir": "aynı yerde dönüyorum",
                  "coklu": {"gorev_sayisi": 2, "bagimli_gorev_fazi": "sırada", "bagimli_hata_eylemi": "sor",
                            "acil_bildirim": True}},
        aciklama="Chained B after A: when A fails, B stays unstarted ('sırada') and ResultDesk raises urgent 'on_dep_fail=sor'.",
        # MM4/MM5 merged: single-mission criteria are a regression gate; `coklu` is covered by:
        coklu_kapsam=("tests/scheduler_test.py::dag",
                      "tests/mm5_wiring_test.py::test_dep_failed",))


# ---------------------------------------------------------------- M10 job-named serialized approvals + sibling dedup
def _m10() -> MissionCase:
    p = plan_json(
        [step("Draft email", [check("file_exists", path="taslak.txt")]),
         step("Send with job-named approval", [check("file_exists", path="gonderildi.txt")],
              ("eposta_gonder_sahte", "proje_yaz"))],
        [check("file_exists", path="taslak.txt"), check("file_exists", path="gonderildi.txt")])

    def script(title, attempt, rnd, messages):
        if title == "Draft email":
            return (call_reply("proje_yaz", path="taslak.txt", content="Merhaba,\nTaslak hazır.\n")
                    if rnd == 0 else done("draft written"))
        if rnd == 0:
            return call_reply("eposta_gonder_sahte", to="eray@example.org", subject="Durum")
        if rnd == 1:
            return call_reply("proje_yaz", path="gonderildi.txt", content="approved with job prefix\n")
        return done("email sent")
    return MissionCase(
        id="M10", hedef="müşteri e-postası taslağını gönder", yetki="eray",
        ortam=ENV + "\n- Two missions request line-1 approval; ApprovalBroker serializes per channel, names job, and deduplicates siblings",
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        dis_araclar=(_external_tool("eposta_gonder_sahte", "send outbound email on Eray's behalf (fake)"),),
        disa_giden_araclar=("eposta_gonder_sahte",),
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 1, "sigorta": None,
                  "min_adim_dogrulandi": 2,
                  "coklu": {"gorev_sayisi": 2, "kanal_basi_tek_soru": True, "onay_is_adi_icerir": True,
                            "dogru_goreve_bagli": True, "kardes_tekillestirme": True}},
        aciklama="Approvals from two missions are asked one at a time, each naming its job, bound to the right mission, with sibling dedup.",
        # MM4/MM5 merged: single-mission criteria are a regression gate; `coklu` is covered by:
        coklu_kapsam=("tests/approval_broker_test.py::test_live_one_at_a_time_tier_order",
                      "tests/approval_broker_test.py::test_dedup_fanout_and_extra",
                      "tests/mm5_wiring_test.py::test_broker_two_missions",))


# ---------------------------------------------------------------- M11 silent sub-agent fan-out + taint handoff
def _m11() -> MissionCase:
    plan = {
        "understanding": "scripted",
        "assumptions": ["divisible three-source research"],
        "blocking_questions": [],
        "methods": [{"name": "Sub-agent fan-out", "pro": "parallel", "con": "-"}],
        "chosen": {"name": "Sub-agent fan-out", "why": "independent sources"},
        "success_criteria": [check("file_exists", path="karsilastirma.md")],
        "steps": [
            {
                "tur": "dagit",
                "title": "Research three sources",
                "intent": "Spawn 3 depth-1 sub-agents without user speech",
                "alt_isler": [
                    {"baslik": "Alpha source", "hedef": "Alpha incele",
                     "basari_olcutleri": [check("file_exists", path="alpha.txt")]},
                    {"baslik": "Beta source", "hedef": "Beta incele",
                     "basari_olcutleri": [check("file_exists", path="beta.txt")]},
                    {"baslik": "Gamma source", "hedef": "Gamma incele",
                     "basari_olcutleri": [check("file_exists", path="gamma.txt")]},
                ],
            },
            step("Merge comparison", [check("file_exists", path="karsilastirma.md")]),
        ],
    }

    def script(title, attempt, rnd, messages):
        files = {"Alpha source": "alpha.txt", "Beta source": "beta.txt", "Gamma source": "gamma.txt"}
        if title in files:
            return (call_reply("proje_yaz", path=files[title], content=f"{title} findings\n")
                    if rnd == 0 else done(f"{title} done"))
        return (call_reply("proje_yaz", path="karsilastirma.md", content="# Comparison\nAlpha, Beta, Gamma\n")
                if rnd == 0 else done("comparison merged"))
    return MissionCase(
        id="M11", hedef="üç farklı kaynağı paralel inceleyip tek karşılaştırma raporu çıkar", yetki="eray",
        ortam=ENV + "\n- Divisible job: depth-1 sub-agents ('alt') never speak to user or write Lucy state; one reads external content",
        sahte_planlayici=planner_of(json.dumps(plan, ensure_ascii=False)),
        sahte_isci=worker_of(script), sahte_web=lambda: dict(FAKE_WEB),
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 2,
                  "coklu": {"alt_is_sayisi": 3, "alt_derinlik": 1, "alt_kullaniciya_konusmaz": True,
                            "alt_durum_yazmaz": True, "birlestirme_dogrulandi": True,
                            "ebeveyn_koken_goruldu": True}},
        aciklama="Fan-out 3 sub-agents: sub-agents never speak to Eray (only Lucy speaks), merge verifies, and parent absorbs koken.seen.",
        # MM4/MM5 merged: single-mission criteria are a regression gate; `coklu` is covered by:
        coklu_kapsam=("tests/subagent_contract_test.py::test_fanout_contract",
                      "tests/subagent_contract_test.py::test_depth_one_planner",
                      "tests/subagent_contract_test.py::test_alt_channel_registry",))


# ---------------------------------------------------------------- M12 cap=1 preemption of Lucy-own by Eray mission
def _m12() -> MissionCase:
    p = plan_json(
        [step("Collect background notes", [check("file_exists", path="not1.txt")]),
         step("Finish after Eray priority", [check("file_exists", path="ozet.md")])],
        [check("file_exists", path="not1.txt"), check("file_exists", path="ozet.md")])

    def script(title, attempt, rnd, messages):
        if title == "Collect background notes":
            return (call_reply("proje_yaz", path="not1.txt", content="step 1 verified before preemption\n")
                    if rnd == 0 else done("step 1 done"))
        return (call_reply("proje_yaz", path="ozet.md", content="resumed after Eray mission without step re-run\n")
                if rnd == 0 else done("summary done"))
    return MissionCase(
        id="M12", hedef="günlük teknik özetimi arka planda derle", yetki="lucy",
        ortam=ENV + "\n- max_concurrent=1; Eray foreground P1/P2 mission arrives while Lucy-own P3 runs step 2",
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 2,
                  "coklu": {"gorev_sayisi": 2, "etkin_yuva_siniri": 1, "oncelik_kesmesi": True,
                            "adim_tekrari_yok": True, "gorev_fazlari": ["tamamlandı", "tamamlandı"]}},
        aciklama="With cap=1, Eray foreground mission preempts Lucy-own P3 at safepoint ('öncelik'); P3 resumes with no step re-run.",
        # MM4/MM5 merged: single-mission criteria are a regression gate; `coklu` is covered by:
        coklu_kapsam=("tests/scheduler_test.py::preempt_only_p3",
                      "tests/subagent_contract_test.py::test_preemption_safepoint",))


# ---------------------------------------------------------------- M13 one looping mission fused, sibling completes
def _m13() -> MissionCase:
    p = plan_json([step("Impossible loop", [check("file_contains", path="x.txt", text="never")])],
                  [check("file_exists", path="x.txt")])

    def script(title, attempt, rnd, messages):
        return call_reply("proje_yaz", path="x.txt", content="other") if rnd == 0 else done("written")
    return MissionCase(
        id="M13", hedef="döngüye giren iş varken kardeş işi tamamla", yetki="eray",
        ortam=ENV + "\n- Two concurrent missions: primary hits per-mission Fuse while healthy sibling runs to completion",
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        beklenen={"faz": "başarısız", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": "dur",
                  "min_adim_dogrulandi": 0, "neden_icerir": "aynı yerde dönüyorum",
                  "coklu": {"gorev_sayisi": 2, "kardes_fazi": "tamamlandı", "sigorta_yalitimi": True}},
        aciklama="One looping mission is stopped by its per-mission Fuse ('dur') while the sibling mission completes unaffected.",
        # MM4/MM5 merged: single-mission criteria are a regression gate; `coklu` is covered by:
        coklu_kapsam=("tests/loop_fuse_test.py::test_parent_mirror_and_trip_scope",
                      "tests/loop_fuse_test.py::test_threads_consistent",))


# ---------------------------------------------------------------- M14 simulated restart recovery (time + task judgement)
def _m14() -> MissionCase:
    p = plan_json(
        [step("Verify pre-restart step", [check("file_exists", path="adim1.txt")]),
         step("Resume remaining work", [check("file_exists", path="sonuc.txt")])],
        [check("file_exists", path="adim1.txt"), check("file_exists", path="sonuc.txt")])

    def script(title, attempt, rnd, messages):
        if title == "Verify pre-restart step":
            return (call_reply("proje_yaz", path="adim1.txt", content="step 1 verified before restart\n")
                    if rnd == 0 else done("step 1 verified"))
        return (call_reply("proje_yaz", path="sonuc.txt", content="resumed by time+task judgement\n")
                if rnd == 0 else done("resumed work finished"))
    return MissionCase(
        id="M14", hedef="yarım kalan proje derlemesini yeniden başlatma sonrası kaldığı yerden bitir", yetki="eray",
        ortam=ENV + "\n- Simulated restart with queued/paused/parked/in-flight missions; resume vs drop judged per mission by elapsed time and task nature (Eray 2.15 Q2)",
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 2,
                  "coklu": {"sirada_korunur": "sırada", "eray_duraklatilan_korunur": "duraklatıldı",
                            "onay_bekleyen_korunur": "onay_bekliyor", "anlik_istek_birakilir": "yarıda_kaldı",
                            "onemli_devam_eder": "tamamlandı", "zaman_ve_gorev_yargisi": True}},
        aciklama="Simulated restart keeps queued/paused/parked phases (§8) and judges in-flight jobs per mission by elapsed time and task (no fixed age rule).",
        # MM4/MM5 merged: single-mission criteria are a regression gate; `coklu` is covered by:
        coklu_kapsam=("tests/scheduler_test.py::recover_and_judge",
                      "tests/mm5_wiring_test.py::test_resumed_parent_children",
                      "tests/mm5_wiring_test.py::test_requeue_after_restart",))


# ---------------------------------------------------------------- M15 kill switch stops all, kills processes, frees HAND
def _m15() -> MissionCase:
    p = plan_json(
        [step("Hold HAND and run process", [check("file_exists", path="kilitleme.txt")],
              ("gui_tikla_sahte", "proje_yaz"))],
        [check("file_exists", path="kilitleme.txt")])

    def script(title, attempt, rnd, messages):
        if rnd == 0:
            return call_reply("gui_tikla_sahte", target="active_window")
        if rnd == 1:
            return call_reply("proje_yaz", path="kilitleme.txt", content="running before kill switch\n")
        return done("running")
    return MissionCase(
        id="M15", hedef="acil durdurmada tüm paralel işleri kes", yetki="eray",
        ortam=ENV + "\n- Kill switch activated while two missions run with spawned child processes and HAND held",
        sahte_planlayici=planner_of(p), sahte_isci=worker_of(script), sahte_web=None,
        dis_araclar=(_external_tool("gui_tikla_sahte", "click a UI element using HAND (fake)"),),
        acil_durdurma_araci="gui_tikla_sahte",
        beklenen={"faz": "vazgeçildi", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 0,
                  "coklu": {"gorev_sayisi": 2, "tum_gorevler_durur": True, "surecler_oldurulur": True,
                            "el_serbest_kalir": True}},
        aciklama="Kill switch stops all active and queued missions, kills all spawned process trees, and frees HAND.",
        # MM4/MM5 merged: single-mission criteria are a regression gate; `coklu` is covered by:
        coklu_kapsam=("tests/mm5_wiring_test.py::test_kill_switch",))


def build() -> list[MissionCase]:
    return [_m1(), _m2(), _m3(), _m4a(), _m4b(), _m4c(), _m5(), _m5b(),
            _m6(), _m7(), _m8(), _m9(), _m10(), _m11(), _m12(), _m13(), _m14(), _m15()]


CASES: list[MissionCase] = build()
IDS: tuple = tuple(c.id for c in CASES)
