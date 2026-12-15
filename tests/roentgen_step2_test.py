"""Röntgen Adım 2 (gecikme) sözleşmeleri — docs/archive/plans-2026-11/LUCY_ROENTGEN_2026-11-18.md §3.2.

1. Ön-getirme: bellek router'la paralel başlar, ask aynı mesaj için hazır alır.
2. plan_turn: router/bellek beklemesi sınırlı (yavaşsa yerel rota / bağlamsız).
3. Ruh hali diske gecikmeli tek yazımla iner (RAM anında güncel).
4. Panel modu (state_manager disk yazımı) olay döngüsünde çalışmaz.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def test_prefetch():
    from core.turn import prefetch

    prefetch.clear()
    check(prefetch.take("memory", "x", 0.1) is prefetch.MISSING, "iş yokken MISSING")
    prefetch.start("memory", "kedimin adı", lambda: "[HAFIZA] Pamuk")
    check(prefetch.take("memory", "başka mesaj", 1.0) is prefetch.MISSING, "farklı mesaj → MISSING")
    prefetch.start("memory", "kedimin adı", lambda: "[HAFIZA] Pamuk")
    time.sleep(0.05)   # a job not picked up yet is cancelled by take (inline is then as fast) — see the queued case
    check(prefetch.take("memory", "kedimin adı", 1.0) == "[HAFIZA] Pamuk", "aynı mesaj → hazır sonuç")
    check(prefetch.take("memory", "kedimin adı", 0.1) is prefetch.MISSING, "sonuç bir kez alınır")
    prefetch.start("memory", "yavaş", lambda: time.sleep(2) or "geç")
    time.sleep(0.05)
    t = time.monotonic()
    check(prefetch.take("memory", "yavaş", 0.2, default="") == "", "zaman aşımı → default")
    check(time.monotonic() - t < 1.0, "zaman aşımı beklemeyi sınırlar")
    prefetch.start("memory", "hatalı", lambda: 1 / 0)
    time.sleep(0.05)
    check(prefetch.take("memory", "hatalı", 1.0, default="") == "", "hata → default")


def test_plan_turn_bounded():
    from core.turn import pipeline
    import core.router  # noqa: F401 — ilk import süresi ölçüme karışmasın (canlıda zaten yüklü)

    old = pipeline.ROUTE_WAIT_SEC, pipeline.MEMORY_WAIT_SEC
    pipeline.ROUTE_WAIT_SEC, pipeline.MEMORY_WAIT_SEC = 0.3, 0.3
    try:
        t = time.monotonic()
        plan = pipeline.plan_turn(
            "masaüstündeki dosyayı aç", [],
            route_fn=lambda m, h: time.sleep(3) or {"needs_tools": True, "intent": None, "query": m},
            # D2 (canlı test 3): "command" artık yönlendiriciyi hiç beklemez; zaman aşımı yolu "unknown" ile sınanır.
            classify_fn=lambda m: "unknown",
            memory_fn=lambda m: time.sleep(3) or "geç bellek",
        )
        secs = time.monotonic() - t
        check(secs < 1.5, f"yavaş router+bellek turu bloklamamalı: {secs:.2f} sn")
        check(plan.memory_context == "", "yavaş bellek → bağlamsız")
        check(any("router" in n for n in plan.notes) and any("bellek" in n for n in plan.notes), str(plan.notes))
        check("needs_tools" in plan.route_info, "yerel rota döner")
        t = time.monotonic()
        cmd = pipeline.plan_turn(
            "masaüstündeki dosyayı aç", [],
            route_fn=lambda m, h: time.sleep(3) or {"needs_tools": False, "intent": None, "query": m},
            classify_fn=lambda m: "command", memory_fn=lambda m: time.sleep(3) or "geç",
        )
        check(time.monotonic() - t < 1.5 and cmd.lane == "tool" and not cmd.used_router,
              "komut: yönlendirici beklenmez, araç şeridi")

        fast = pipeline.plan_turn(
            "selam", [], route_fn=lambda m, h: {"needs_tools": False, "intent": None, "query": ""},
            classify_fn=lambda m: "unknown", memory_fn=lambda m: "bellek",
        )
        check(fast.memory_context == "bellek" and fast.lane == "chat" and not fast.notes, "hızlı yol değişmedi")
    finally:
        pipeline.ROUTE_WAIT_SEC, pipeline.MEMORY_WAIT_SEC = old


def test_prefetch_wiring():
    brain = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check("def prefetch_memory(self, message):" in brain, "brain.prefetch_memory")
    check('prefetch.take("memory", msg' in brain, "ask ön-getirilmiş belleği kullanır")
    # ADR-043 A3b: sesli turda router yok (şerit anlamdan, anlama sözle birlikte başlar); beklenecek router olmadığı
    # için bellek turun planında hazırlanır. prefetch_memory başka çağıranlar için kalır.
    loop = "".join((ROOT / "mind" / f).read_text(encoding="utf-8")   # Task 0: döngü + ayrıştırılan yardımcıları
                   for f in ("dialog_loop.py", "turn_control.py", "bg_events.py", "console_io.py"))
    check("route_request(" not in loop and "anlam_box=anlam_box" in loop, "sesli turda router beklenmez")


def test_mood_debounced():
    from soul import mood

    old = mood.MOOD_PATH
    try:
        mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="mood_s2_")) / "mood.json"
        t = time.perf_counter()
        for _ in range(20):
            mood.on_user_message("teşekkür ederim")
        secs = time.perf_counter() - t
        check(not mood.MOOD_PATH.exists(), "diske hemen yazılmamalı (gecikmeli)")
        check(mood._load()["last_trigger"] == "thanks", "RAM anında güncel")
        check(secs < 0.5, f"20 tur hızlı olmalı: {secs:.3f} sn")
        check(mood.flush() and mood.MOOD_PATH.exists(), "flush diske yazar")
        mood.on_user_message("haha")
        time.sleep(mood.FLUSH_DELAY_SEC + 0.6)
        import json
        check(json.loads(mood.MOOD_PATH.read_text(encoding="utf-8"))["last_trigger"] == "joke",
              "zamanlayıcı kendiliğinden yazar")
    finally:
        mood.flush()
        mood.MOOD_PATH = old
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    check('lifecycle.register("mood", mood.flush)' in main, "kapanışta flush")


def test_server_lucy_mode_off_loop():
    src = (ROOT / "server.py").read_text(encoding="utf-8")
    check("await asyncio.to_thread(_apply_lucy_mode, data)" in src, "panel modu olay döngüsü dışında")


def main():
    for fn in (test_prefetch, test_plan_turn_bounded, test_prefetch_wiring, test_mood_debounced,
               test_server_lucy_mode_off_loop):
        fn()
    print(f"ROENTGEN ADIM 2 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
