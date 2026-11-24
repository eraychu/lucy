"""Faz 2: TurnPipeline, router süre bütçesi, LAN token, "evet" cevabı, kalıp cümleler."""
from __future__ import annotations

import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def test_pipeline() -> None:
    from core.router import IntentType
    from core.turn import plan_turn

    calls = {"route": 0, "classify": 0}

    def classify(msg):
        calls["classify"] += 1
        return "chat" if "selam" in msg else "unknown"

    def route(msg, hist):
        calls["route"] += 1
        return {"intent": IntentType.COMPUTER_TASK, "needs_tools": "aç" in msg, "query": msg}

    p = plan_turn("selam nasılsın", classify_fn=classify, route_fn=route, memory_fn=lambda m: "MEM")
    check("sohbet: chat şeridi", p.is_chat and not p.needs_tools and p.memory_context == "MEM")
    check("sohbet: router çağrılmadı", calls["route"] == 0 and not p.used_router)
    check("sohbet: classify tek kez", calls["classify"] == 1)

    p = plan_turn("notepad aç", classify_fn=classify, route_fn=route)
    check("komut: tool şeridi + router", p.lane == "tool" and p.used_router and calls["route"] == 1)

    p = plan_turn("şu konuyu düşün", classify_fn=classify, route_fn=route)
    check("router araçsız dedi: chat", p.is_chat)

    p = plan_turn("hatırlatmayı iptal et", classify_fn=classify, route_fn=route,
                  wants_job_management=lambda m: "iptal" in m)
    check("iş yönetimi: manage şeridi", p.lane == "manage" and p.needs_tools and p.manage_only)

    given = {"intent": IntentType.CHAT, "needs_tools": False, "query": ""}
    n = calls["classify"]
    p = plan_turn("x", route_info=given, classify_fn=classify, route_fn=route)
    check("verilen rota: sınıflandırma yok", calls["classify"] == n and p.classified == "given")


def test_anlam_memory_parallel() -> None:
    import threading

    from core.turn import pipeline, plan_turn
    import core.turn.lane  # noqa: F401  (ısınma: ilk import süreyi şişirmesin)
    import core.router  # noqa: F401
    import core.fast_lane  # noqa: F401
    import core.latency  # noqa: F401

    def mem_slow(_m):
        time.sleep(0.5)
        return "MEM"

    ev = threading.Event()
    timer = threading.Timer(0.5, ev.set)
    timer.start()
    p = plan_turn("selam", memory_fn=mem_slow, anlam_box={"ev": ev, "anlam": None}, anlam_wait=1.0)
    timer.join()
    check("anlam+bellek paralel: toplam değil max", p.secs < 0.85, f"{p.secs:.3f}s")
    check("anlam+bellek paralel: bellek metni var", p.memory_context == "MEM")

    def mem_hang(_m):
        time.sleep(0.6)
        return "GEC"

    ev2 = threading.Event()
    ev2.set()
    with patch.object(pipeline, "MEMORY_WAIT_SEC", 0.1):
        t0 = time.monotonic()
        p = plan_turn("selam", memory_fn=mem_hang, anlam_box={"ev": ev2, "anlam": None}, anlam_wait=1.0)
        dt = time.monotonic() - t0
    check("bellek bütçeyi aşınca boş + not, takılma yok",
          p.memory_context == "" and any("bellek" in n for n in p.notes) and dt < 0.5, f"{dt:.3f}s")


def test_router_budget() -> None:
    from core import router

    def slow_groq(_payload):
        time.sleep(router.ROUTER_BUDGET_SEC + 0.05)
        return None

    gem = {"n": 0}

    def gemini(_payload, timeout=2.5):
        gem["n"] += 1
        return None

    with patch.object(router, "_classify_with_groq", slow_groq), \
         patch.object(router, "_classify_with_gemini", gemini), \
         patch("core.semantic_router.route_fast", lambda _t: None):
        t0 = time.monotonic()
        res = router.route_request("bu belirsiz bir istek olabilir mi acaba bilmiyorum")
        dt = time.monotonic() - t0
    check("router: bütçe dolunca Gemini denenmez", gem["n"] == 0, f"{dt:.2f}s")
    check("router: yerel rotaya düşer", res["intent"] is not None)
    check("router: istemciler yeniden denemesiz", "max_retries=0" in (ROOT / "core/router.py").read_text(encoding="utf-8"))


def test_api_auth() -> None:
    import os

    os.environ["JARVIS_API_TOKEN"] = "test-token-123"
    from core import api_auth

    api_auth._TOKEN = None
    check("auth: localhost serbest", api_auth.allowed("127.0.0.1"))
    check("auth: LAN token'sız red", not api_auth.allowed("192.168.1.20"))
    check("auth: LAN yanlış token red", not api_auth.allowed("192.168.1.20", "yanlis"))
    check("auth: LAN header token kabul", api_auth.allowed("192.168.1.20", "test-token-123"))
    check("auth: LAN query token kabul", api_auth.allowed("192.168.1.20", None, "test-token-123"))
    check("auth: telefon linki token içerir", api_auth.phone_url("1.2.3.4", 8765).endswith("token=test-token-123"))
    from fastapi.testclient import TestClient

    import server

    c = TestClient(server.app, client=("192.168.1.20", 5000))
    check("http: LAN /api/command token'sız 401", c.post("/api/command", json={"text": "x"}).status_code == 401)
    check("http: LAN /api/chat token'sız 401", c.get("/api/chat").status_code == 401)
    with patch.object(server, "_accept_command", lambda *a, **k: True):
        r = c.post("/api/command", json={"text": "x"}, headers={"X-Jarvis-Token": "test-token-123"})
    check("http: LAN token ile kabul", r.status_code == 200)
    check("http: korumasız uç açık", c.get("/api/status").status_code == 200)
    os.environ.pop("JARVIS_API_TOKEN", None)
    api_auth._TOKEN = None


def test_awaiting_answer() -> None:
    import main

    now = time.time()
    with patch("memory.database.get_last_message",
               lambda _m=0: {"role": "assistant", "content": "Çay ister misin?", "ts": now - 10}):
        check("ack: Lucy soru sorduysa 'evet' cevaptır", main._awaiting_answer(0, now))
    with patch("memory.database.get_last_message",
               lambda _m=0: {"role": "assistant", "content": "Çay ister misin?", "ts": now - 999}):
        check("ack: eski soru beklemez", not main._awaiting_answer(0, now))
    with patch("memory.database.get_last_message",
               lambda _m=0: {"role": "assistant", "content": "Tamam, açtım.", "ts": now}):
        check("ack: soru değilse onaydır", not main._awaiting_answer(0, now))
    with patch("memory.database.get_last_message",
               lambda _m=0: {"role": "user", "content": "naber?", "ts": now}):
        check("ack: son söz kullanıcınınsa beklemez", not main._awaiting_answer(0, now))


def test_no_literal_templates() -> None:
    brain = "".join((ROOT / p).read_text(encoding="utf-8")   # Task 0: istem metni brain_context'te
                    for p in ("core/brain.py", "core/brain_context.py", "core/brain_agent.py"))
    persona = (ROOT / "config/persona.yaml").read_text(encoding="utf-8")
    sc = (ROOT / "soul/self_control.py").read_text(encoding="utf-8")
    mood = (ROOT / "soul/mood.py").read_text(encoding="utf-8")
    check("kalıp: istemde 'canım/yakışıklı/kuzum' örneği yok", '"yakışıklı"' not in brain and '"yakışıklı"' not in persona)
    check("kalıp: 'Hıh, sanki' örneği yok", "Hıh, sanki" not in brain and "Hıh, sanki" not in persona)
    check("kalıp: 'paşam' örneği yok", "paşam" not in mood)
    check("kalıp: onaya sabit önek yok", '"Hıh. "' not in sc and '"Peki canım, "' not in sc)
    check("turn-based mod kaldırıldı", "def run_turn_based_voice_mode" not in ((ROOT / "main.py").read_text(encoding="utf-8") + (ROOT / "mind/dialog_loop.py").read_text(encoding="utf-8")))


def main() -> int:
    for fn in (test_pipeline, test_anlam_memory_parallel, test_router_budget, test_api_auth, test_awaiting_answer, test_no_literal_templates):
        try:
            fn()
        except Exception as exc:  # bir bölüm çökerse diğerleri çalışsın
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nFAZ 2 TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
