"""Faz 3: olay yolu (bus) + modül sözleşmesi + üç modülün olaylara taşınması."""
from __future__ import annotations

import os
import sys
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


def test_bus_core() -> None:
    from core import bus

    got = []
    off = bus.subscribe(bus.USER_ACTIVITY, lambda **p: got.append(p), module="t1")

    def boom(**_p):
        raise RuntimeError("patladı")

    bus.subscribe(bus.USER_ACTIVITY, boom, module="t2")
    n = bus.publish(bus.USER_ACTIVITY, text="selam")
    check("bus: teslim", got == [{"text": "selam"}] and n == 1)
    errs = bus.errors(5)
    check("bus: abone hatası yutulmaz, raporlanır", any(e["module"] == "t2" and "patladı" in e["error"] for e in errs))
    try:
        bus.publish("yanlis.konu")
        check("bus: bilinmeyen konu reddedilir", False)
    except ValueError:
        check("bus: bilinmeyen konu reddedilir", True)
    off()
    bus.unsubscribe(bus.USER_ACTIVITY, boom)
    bus.publish(bus.USER_ACTIVITY, text="x")
    check("bus: abonelikten çıkış", len(got) == 1)


def test_manifest_flags() -> None:
    from core import modules

    m = modules.Manifest(name="deneme", summary="x", flag="JARVIS_MODULE_DENEME", default_on=False)
    check("manifest: kapalı doğar", not m.enabled())
    os.environ["JARVIS_MODULE_DENEME"] = "1"
    check("manifest: bayrakla açılır", m.enabled())
    os.environ["JARVIS_MODULE_DENEME"] = "0"
    check("manifest: bayrakla kapanır", not m.enabled())
    os.environ.pop("JARVIS_MODULE_DENEME", None)


def test_builtin_wiring() -> None:
    from core import bus, modules

    loaded = modules.load_builtin()
    names = {m["name"] for m in modules.all_modules()}
    check("modüller: üç yerleşik modül kayıtlı", {"inner_monologue", "watch_react", "interaction_react"} <= names, str(loaded))
    from core import interaction_react, watch_react, inner_monologue

    with patch.object(interaction_react, "spawn_line") as spawn:
        bus.publish(bus.PHYSICAL_CONTACT, kind="headpat", region="head", intensity=0.7, deliver=None)
    check("olay: temas -> interaction_react", spawn.call_count == 1 and spawn.call_args[0][0] == "headpat")
    with patch.object(watch_react, "maybe_react") as mr:
        bus.publish(bus.SCENE_OBSERVED, scene="kedi videosu", prev="", diff=0.3)
    check("olay: sahne -> watch_react", mr.call_count == 1 and mr.call_args[0][0] == "kedi videosu")
    # Sabit süreli sohbet kilidi eski yoldur (canlilik.v1 kapalı); açık yolda zemin (tests/initiative_urges_test.py).
    with patch.dict(os.environ, {"JARVIS_CANLILIK_V1": "0"}):
        bus.publish(bus.CHAT_ACTIVE, hold_sec=5)
        check("olay: sohbet kilidi -> watch_react", watch_react.is_chat_active())
    with patch.object(inner_monologue, "note_user_activity") as nua:
        bus.publish(bus.USER_ACTIVITY, text="selam")
    check("olay: kullanıcı -> inner_monologue", nua.call_count == 1)
    os.environ["JARVIS_MODULE_WATCH_REACT"] = "0"
    with patch.object(watch_react, "maybe_react") as mr:
        bus.publish(bus.SCENE_OBSERVED, scene="x")
    check("bayrak: kapalı modül olaya tepki vermez", mr.call_count == 0)
    os.environ.pop("JARVIS_MODULE_WATCH_REACT", None)


def test_no_direct_calls() -> None:
    # Task 0: beyin ve döngü yardımcıları ayrıştırıldı; denetim ayrılan modülleri de kapsar.
    brain = "".join((ROOT / p).read_text(encoding="utf-8")
                    for p in ("core/brain.py", "core/brain_context.py", "core/brain_agent.py"))
    main = "".join((ROOT / p).read_text(encoding="utf-8") for p in (
        "main.py", "mind/dialog_loop.py", "mind/turn_control.py", "mind/bg_events.py", "mind/console_io.py"))
    video = (ROOT / "tools/video.py").read_text(encoding="utf-8")
    check("çağıran: brain iç sese doğrudan bağlı değil", "inner_monologue.note_user_activity()" not in brain)
    check("çağıran: main temas tepkisine doğrudan bağlı değil", "interaction_react.spawn_line(" not in main)
    check("çağıran: video izleme tepkisine doğrudan bağlı değil", "watch_react.maybe_react(" not in video)


def main() -> int:
    for fn in (test_bus_core, test_manifest_flags, test_builtin_wiring, test_no_direct_calls):
        try:
            fn()
        except Exception as exc:
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nFAZ 3 TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
