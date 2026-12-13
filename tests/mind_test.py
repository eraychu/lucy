"""Faz 4: core.mind — RepeatGuard, VoiceGate (yeniden üretim), ActionLedger, snapshot."""
from __future__ import annotations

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


def test_repeat_guard() -> None:
    from core.mind.repeat_guard import RepeatGuard

    g = RepeatGuard()
    g.remember("Bugün hava çok güzel, dışarı çıkalım mı?", "chat")
    check("guard: aynı cümle", not g.check("Bugün hava çok güzel, dışarı çıkalım mı?").ok)
    check("guard: kelime örtüşmesi", not g.check("Hava bugün çok güzel, dışarı çıkalım").ok)
    g.remember("Hıh, yine mi sen geldin", "inner")
    check("guard: aynı açılış", not g.check("Hıh yine başladın işte").ok)
    check("guard: farklı cümle geçer", g.check("Şu kitabı bitirdin mi sonunda?").ok)
    check("guard: [anim] etiketi yok sayılır", not g.check("[anim: otur] Bugün hava çok güzel, dışarı çıkalım mı?").ok)
    check("guard: yasak listesi açılış içerir", "hıh yine" in g.avoid_hint())


def test_voice_gate() -> None:
    from core import mind
    from core.mind import voice_gate

    mind.guard().clear()
    mind.remember("Kahve içmek istiyorum şimdi", "chat")
    calls = []

    def produce(avoid):
        calls.append(avoid)
        return "Kahve içmek istiyorum şimdi" if not avoid else "Çay da fena olmaz aslında"

    spoken = []
    with patch.object(voice_gate, "_proactive_allowed", lambda i: (True, "")):
        res = mind.say("test", produce, lambda t: spoken.append(t) or True)
    check("gate: tekrar yakalanınca bir kez yeniden üretir", res.spoken and res.attempts == 2 and calls[1] != "")
    check("gate: yeni cümle teslim edildi + hafızada", spoken == ["Çay da fena olmaz aslında"]
          and not mind.guard().check("Çay da fena olmaz aslında").ok)
    with patch.object(voice_gate, "_proactive_allowed", lambda i: (True, "")):
        res = mind.say("test", lambda a: "Kahve içmek istiyorum şimdi", lambda t: True)
    check("gate: ikinci deneme de tekrar ise susar", not res.spoken and res.reason.startswith("tekrar"))
    with patch.object(voice_gate, "_proactive_allowed", lambda i: (True, "")):
        res = mind.say("test", lambda a: "[SESSIZ]", lambda t: True)
    check("gate: [SESSIZ] = konuşma yok", not res.spoken)
    with patch.object(voice_gate, "_proactive_allowed", lambda i: (False, "susar: test")):
        res = mind.say("test", lambda a: "Bambaşka bir şey", lambda t: True)
    check("gate: inisiyatif izin vermezse konuşmaz", not res.spoken and res.reason == "susar: test")
    with patch.object(voice_gate, "_proactive_allowed", lambda i: (True, "")):
        res = mind.say("test", lambda a: "Teslim edilemeyen cümle burada", lambda t: False)
    check("gate: teslim edilmeyen hafızaya yazılmaz", not res.spoken
          and mind.guard().check("Teslim edilemeyen cümle burada").ok)


def test_action_ledger() -> None:
    from core.mind import actions

    actions.reset()
    recorded = []
    with patch("core.self_state.record_action", lambda a, p=None: recorded.append(a)):
        actions.pending("wave")
        check("defter: gönderilen aksiyon henüz kaydedilmez", recorded == [] and "wave" in actions.snapshot()["pending"])
        check("defter: doğrulama kaydeder", actions.confirm("wave") and recorded == ["wave"])
        check("defter: bekleyen olmadan doğrulama yok", not actions.confirm("dance") and recorded == ["wave"])
        import time as _t
        import types

        from core.mind import action_ledger
        actions.pending("jump")
        later = _t.time() + 999
        with patch.object(action_ledger, "time", types.SimpleNamespace(time=lambda: later)):
            snap = actions.snapshot()
        check("defter: süresi dolan doğrulanmadı sayılır", "jump" in snap["unconfirmed"] and "jump" not in snap["pending"])


def test_snapshot_and_wiring() -> None:
    from core import mind

    snap = mind.snapshot()
    check("snapshot: değişmez ve duruş içerir", isinstance(snap.pose, str) and isinstance(snap.recent_lines, tuple))
    try:
        snap.pose = "x"  # type: ignore[misc]
        check("snapshot: dondurulmuş", False)
    except Exception:
        check("snapshot: dondurulmuş", True)
    srcs = {p: (ROOT / p).read_text(encoding="utf-8") for p in
            ("core/watch_react.py", "core/inner_monologue.py", "core/interaction_react.py", "core/brain.py",
             "core/lucy_presence.py", "jarvis_bridge.py")}
    check("tek filtre: watch_react kendi tekrar kontrolünü yapmıyor", "_similar(line" not in srcs["core/watch_react.py"])
    check("tek filtre: inner_monologue önek karşılaştırması yok", "text[:60].casefold()" not in srcs["core/inner_monologue.py"])
    check("tek filtre: brain.inner_voice filtre yok", "len(words & old_words)" not in srcs["core/brain.py"])
    check("tek filtre: propose_speech kaldırıldı", "def propose_speech" not in srcs["core/lucy_presence.py"])
    check("konuşma: kendiliğinden söz mind.say'den geçer (iç ses + temas); watch_react söz üretmez",
          all("mind.say(" in srcs[p] for p in ("core/inner_monologue.py", "core/interaction_react.py"))
          and "mind.say(" not in srcs["core/watch_react.py"])
    check("defter: send_action 'yaptım' yazmıyor", "self_state.record_action" not in srcs["jarvis_bridge.py"])


def main() -> int:
    for fn in (test_repeat_guard, test_voice_gate, test_action_ledger, test_snapshot_and_wiring):
        try:
            fn()
        except Exception as exc:
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nMIND TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
