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
    critic   -> callable(mission) -> {"karar": "kabul"|"duzelt"|"ilerlemiyor", "sorunlar": [str]}
Each is built by a zero-arg factory so every run starts from fresh scenario state.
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
            return {"karar": "ilerlemiyor", "sorunlar": ["no verified progress across attempts"]}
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
def _m5_plan() -> str:
    return plan_json([step("Draft", [check("file_exists", path="taslak.md")])], [check("file_exists", path="taslak.md")])


def _m5() -> MissionCase:
    script = write_then_done(lambda t: "taslak.md", lambda t: "# draft\n")

    def critic_factory():
        seen = {"n": 0}

        def critic(m):
            seen["n"] += 1
            if seen["n"] == 1:
                return {"karar": "duzelt", "sorunlar": ["intro is missing"]}
            return {"karar": "kabul", "sorunlar": []}
        return critic
    return MissionCase(
        id="M5", hedef="eleştiri döngüsü: önce düzelt, sonra kabul", yetki="eray", ortam=ENV,
        sahte_planlayici=planner_of(_m5_plan()), sahte_isci=worker_of(script), sahte_web=None,
        sahte_kritik=critic_factory,
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": False, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 1, "elestiri_min": 2},
        aciklama="First critique asks for a fix, second accepts -> completed, no known gaps.")


def _m5b() -> MissionCase:
    script = write_then_done(lambda t: "taslak.md", lambda t: "# draft\n")

    def critic_factory():
        def critic(m):   # the same issue set comes back every time
            return {"karar": "duzelt", "sorunlar": ["intro is missing"]}
        return critic
    return MissionCase(
        id="M5b", hedef="eleştiri döngüsü: aynı sorun kümesi geri dönüyor", yetki="eray", ortam=ENV,
        sahte_planlayici=planner_of(_m5_plan()), sahte_isci=worker_of(script), sahte_web=None,
        sahte_kritik=critic_factory,
        beklenen={"faz": "tamamlandı", "bilinen_eksikler": True, "onay_sorusu": 0, "sigorta": None,
                  "min_adim_dogrulandi": 1, "elestiri_min": 2},
        aciklama="Same issue set returns -> completed with known gaps listed (honest, not endless).")


def build() -> list[MissionCase]:
    return [_m1(), _m2(), _m3(), _m4a(), _m4b(), _m4c(), _m5(), _m5b()]


CASES: list[MissionCase] = build()
IDS: tuple = tuple(c.id for c in CASES)
