"""Fast-lane sınıflandırıcı ve ajan bypass sözleşmesi testleri."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import fast_lane

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    check("selam -> chat", fast_lane.classify("selam") == "chat")
    check("naber -> chat", fast_lane.classify("naber canım") == "chat")
    check("şaka -> chat", fast_lane.classify("bana bir şaka yap") == "chat")
    check("ekran -> command", fast_lane.classify("ekran görüntüsü al") == "command")
    check("video aç -> command", fast_lane.classify("YouTube'da video aç") == "command")
    check("bilinmeyen -> unknown", fast_lane.classify(
        "gelecekteki protokol hakkinda uzun bir degerlendirme yazisi hazirliyorum ve bunu daha sonra ele alacagiz"
    ) == "unknown")
    check("hava nasıl -> command", fast_lane.classify("hava nasıl") == "command")
    check("hava güzel -> chat", fast_lane.classify("bugün hava çok güzel") == "chat")
    check("kodu düzelt -> command", fast_lane.classify("kodu düzelt") == "command")
    check("chat route araçsız", fast_lane.chat_route()["needs_tools"] is False)

    brain = (ROOT / "core/brain.py").read_text(encoding="utf-8")
    check("brain: şerit TurnPipeline'dan (tek plan)", "plan_turn(" in brain and "fast_lane = plan.is_chat" in brain)
    check("brain: classify turda tekrar çağrılmaz", all("_fl.classify(" not in (ROOT / p).read_text(encoding="utf-8")
          for p in ("core/brain.py", "core/brain_context.py", "core/brain_agent.py")))
    check("brain: critic sohbet şeridinde kapalı", "not fast_lane and needs_tools" in brain and "_critic_gate(" in brain)

    main = "".join((ROOT / p).read_text(encoding="utf-8") for p in (   # Task 0: döngü + ayrıştırılan yardımcıları
        "main.py", "mind/dialog_loop.py", "mind/turn_control.py", "mind/bg_events.py", "mind/console_io.py"))
    # ADR-043 A3b: döngüler şeridi kelime sınıflandırıcısından değil ANLAMDAN alır (fast_lane modülü dosya olarak kalır;
    # Lucy'nin kendi metinleri için TurnPipeline'ın eski yolunda kullanılır). Veto kelime kapısı da döngüden kalktı.
    check("main: döngüde kelime şeridi yok", "fast_lane.classify(" not in main and "_veto_check(" not in main)
    # Tur 7: yazılı döngü şeridi `turn_plan(anlam, peek=True)` ile alır (plan_for + açık işin devamı, yan etkisiz).
    check("main: şerit anlamdan", "turn_plan(anlam_box" in main and "on_lane=on_lane" in main)

    # kw sweep 2026-12-08: the only production turn without an understanding box was the critic's correction turn
    # (`brain_agent._verify_and_recover`: Lucy's own retry text). It got its lane from `fast_lane.classify` / the LLM
    # router; now it is the outer tool turn's continuation (a given tool route), so no word path runs in production.
    check("brain: düzeltme turu rotası verilir (kelime sınıflandırıcı yok)",
          "elif skip_critic and route_info is None and anlam_box is None:" in brain)
    try:
        import importlib.util
        from unittest.mock import patch

        spec = importlib.util.spec_from_file_location("_kw_hints", ROOT / "tests" / "tool_hints_test.py")
        H = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(H)
        j, _reqs, ran = H.fake_jarvis(lambda kw, n: H.Msg("Düzelttim.") if n > 1 else
                                      H.Msg("", [H.Call("c1", "read_file", {"path": "C:/x/a.txt"})]))
        with patch("core.fast_lane.classify", side_effect=AssertionError("kelime sınıflandırıcı çağrılmamalı")):
            out, _skill = H.patched(lambda: j._ask_impl("Önceki denemeyi düzelt: a.txt dosyasını oku",
                                                        skip_critic=True))
        check("düzeltme turu: araç şeridi, sınıflandırıcıya sorulmadan", out == "Düzelttim." and len(ran) == 1,
              f"out={out!r} ran={ran}")
    except Exception as err:  # noqa: BLE001 — a harness failure is a failed check, not a crash
        check("düzeltme turu: araç şeridi, sınıflandırıcıya sorulmadan", False, repr(err))

    ir = (ROOT / "core/interaction_react.py").read_text(encoding="utf-8")
    check("interaction_react: statik liste yok",
          "_POKE" not in ir and "_HEADPAT" not in ir and "_SLEEPY" not in ir)

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nFAST-LANE TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
