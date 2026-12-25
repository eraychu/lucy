"""Aşama 2a — etkinlik otoritesi (core/activity) testleri.

Kurallar: kanıtsız etkinlik yok; kayıt ≠ gerçeklik (bayat kanıt kaynağına sorulur); eşzamanlılık
(odak / duraklatılan / arka plan); olay sözleşmesi v1; yeniden başlatmada sürdürmeme; besleyiciler.
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="jarvis_activity_test_"))
os.environ["JARVIS_ACTIVITY_FILE"] = str(TMP / "activity.json")

from core import activity, bus  # noqa: E402
from core.activity.machine import ActivityMachine  # noqa: E402
from core.activity.registry import KindSpec, register_kind  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def machine() -> tuple[ActivityMachine, Clock]:
    c = Clock()
    return ActivityMachine(clock=c), c


def test_rules() -> None:
    m, _ = machine()
    d, ev = m.start("dans_etmek", evidence_source="x")
    check("bilinmeyen tür reddedilir", not d.accepted and not ev, d.reason)
    d, _ = m.start("resting", evidence_source="x")
    check("dinlenme başlatılamaz (varsayılan durum)", not d.accepted, d.reason)
    d, _ = m.start("watching", evidence_source="  ")
    check("kanıtsız etkinlik reddedilir", not d.accepted, d.reason)
    d, _ = m.start("watching", evidence_source="x", origin="tanrı")
    check("geçersiz köken reddedilir", not d.accepted, d.reason)
    check("reddedilenler kayıt bırakmaz", m.snapshot()["count"] == 0)

    register_kind(KindSpec("deneme_turu", "Deneme yapıyorum.", priority=60, implemented=True))
    d, ev = m.start("deneme_turu", evidence_source="test")
    check("genişletilebilir: yeni tür kayıtla katılır", d.accepted and ev[0]["change"] == "started")


def test_concurrency() -> None:
    m, _ = machine()
    _, ev = m.start("watching", key="video", origin="self", evidence_source="tools.video", goal="video")
    check("izleme odak olur", m.snapshot()["focus"]["kind"] == "watching" and ev[0]["activity"]["state"] == "focus")
    _, ev = m.start("working", key="task:T1", origin="user", evidence_source="core.tasks")
    snap = m.snapshot()
    check("görev arka planda, odağı değiştirmez",
          snap["focus"]["kind"] == "watching" and [x["kind"] for x in snap["background"]] == ["working"])
    check("arka plan başlangıcı odak olayı üretmez", [e["change"] for e in ev] == ["started"])

    _, ev = m.start("conversing", key="chat", origin="user", evidence_source="user.activity")
    changes = sorted(e["change"] for e in ev)
    check("sohbet videoyu duraklatır", changes == ["paused", "started"], str(changes))
    snap = m.snapshot()
    check("odak sohbet, video duraklatılmış",
          snap["focus"]["kind"] == "conversing" and [x["kind"] for x in snap["paused"]] == ["watching"])
    started = next(e for e in ev if e["change"] == "started")
    check("olayda önceki odak", started["prev_focus"] == "watching" and started["focus"]["kind"] == "conversing")

    ev = m.end("chat", "sohbet bitti")
    changes = sorted(e["change"] for e in ev)
    check("sohbet bitince video kendiliğinden devam eder", changes == ["ended", "resumed"], str(changes))
    check("odak yeniden izleme", m.snapshot()["focus"]["kind"] == "watching")

    d, ev = m.start("watching", key="video", origin="self", evidence_source="tools.video")
    check("aynı anahtar: yalnız kanıt tazelenir, olay yok", d.accepted and not ev, d.reason)

    m2, _ = machine()
    m2.start("watching", key="a", origin="self", evidence_source="x")
    m2.start("watching", key="b", origin="user", evidence_source="x")
    check("eşit öncelikte kullanıcı kökeni odak olur", m2.snapshot()["focus"]["key"] == "b")


def test_event_contract() -> None:
    m, _ = machine()
    _, ev = m.start("watching", key="video", origin="self", evidence_source="tools.video",
                    evidence_detail="ses", goal="g", why="w", resources={"hwnd": 1})
    e = ev[0]
    keys = {"v", "change", "activity", "focus", "prev_focus", "outcome", "ts"}
    check("olay sözleşmesi alanları", set(e) == keys, str(sorted(e)))
    check("olay sözleşmesi sürümü 1", e["v"] == 1)
    a = e["activity"]
    akeys = {"id", "key", "kind", "label", "origin", "goal", "why", "priority", "layer", "state",
             "started_at", "evidence", "resources"}
    check("etkinlik alanları", set(a) == akeys, str(sorted(a)))
    check("kanıt kaynağı olayda", a["evidence"]["source"] == "tools.video" and a["resources"] == {"hwnd": 1})
    ev = m.end("video", "dinleme durdu")
    check("bitiş nedeni olayda", ev[0]["change"] == "ended" and ev[0]["outcome"] == "dinleme durdu"
          and ev[0]["focus"] is None)
    check("geçmiş tutulur", [h["change"] for h in m.recent(5)] == ["started", "ended"])


def test_verification() -> None:
    m, c = machine()
    alive = {"ok": True}
    m.start("watching", key="video", origin="self", evidence_source="tools.video", probe=lambda: alive["ok"])
    c.t += 5
    check("kanıt tazeyken kaynağa sorulmaz", m.verify() == [] and m.snapshot()["count"] == 1)
    c.t += 30
    check("bayat kanıt kaynakta doğrulanırsa sürer", m.verify() == [] and m.snapshot()["count"] == 1)
    alive["ok"] = False
    c.t += 30
    ev = m.verify()
    check("kaynak doğrulamazsa etkinlik biter", len(ev) == 1 and ev[0]["outcome"] == "kanıt kayboldu",
          str([e["outcome"] for e in ev]))

    m.start("conversing", key="chat", origin="user", evidence_source="user.activity")
    c.t += 100
    m.touch("chat")
    c.t += 100
    check("tazelenen sohbet sürer", m.verify() == [])
    c.t += 200
    ev = m.verify()
    check("probesuz kanıt süresi dolunca biter", ev and ev[0]["outcome"] == "kanıt süresi doldu")

    def boom() -> bool:
        raise RuntimeError("kaynak yok")

    m.start("watching", key="v2", origin="self", evidence_source="x", probe=boom)
    c.t += 60
    ev = m.verify()
    check("doğrulama hatası = kanıt yok", ev and "doğrulanamadı" in ev[0]["outcome"], ev[0]["outcome"] if ev else "")


def test_gateway_and_persistence() -> None:
    bus.reset()
    activity.reset_for_tests(str(TMP / "g1.json"))
    seen: list[dict] = []
    bus.subscribe(bus.ACTIVITY_CHANGED, lambda **e: seen.append(e), module="test")
    check("boşken prompt satırı: Dinleniyorum", "Şu an yaptığın (kanıtlı): Dinleniyorum." in activity.prompt_line())

    bus.publish(bus.USER_ACTIVITY, text="selam Lucy")
    snap = activity.snapshot()
    check("user.activity → sohbet etkinliği", (snap["focus"] or {}).get("kind") == "conversing")
    check("activity.changed yayınlandı", seen and seen[0]["change"] == "started" and seen[0]["v"] == 1)
    check("sohbet satırı", "Eray ile konuşuyorum." in activity.prompt_line())
    check("Lucy konuşması sohbeti tazeler", bus.publish(bus.LUCY_SPOKE, text="x", source="t") >= 1)

    activity.start("watching", key="video", origin="self", evidence_source="tools.video",
                   label="YouTube videosu izliyorum.", probe=lambda: True)
    activity.start("working", key="task:T9", origin="user", evidence_source="core.tasks", probe=lambda: True)
    line = activity.prompt_line()
    check("satır: odak + arada bırakılan + arka plan",
          "Eray ile konuşuyorum." in line and "Arada bıraktığın: YouTube videosu izliyorum." in line
          and "Arka planda: Bir görev üzerinde çalışıyorum." in line, line)

    activity.flush()
    check("kayıt dosyası yazıldı", (TMP / "g1.json").exists())
    activity.reset_for_tests(str(TMP / "g1.json"))
    check("yeniden başlatmada eski etkinlik sürdürülmez", activity.snapshot()["count"] == 0)
    d = activity.describe()
    check("önceki oturum bilgi olarak saklanır", len(d["last_session"]) == 3 and d["recent"],
          str(len(d["last_session"])))
    check("yeniden başlatma sonrası satır: Dinleniyorum", "Dinleniyorum." in activity.prompt_line())


def test_task_feeder() -> None:
    bus.reset()
    activity.reset_for_tests(str(TMP / "g2.json"))
    from core.tasks import BackgroundTaskManager

    gate = threading.Event()

    def runner(prompt, cancel_event=None, on_status_update=None, on_approval=None):
        gate.wait(5)
        return "tamam"

    mgr = BackgroundTaskManager(runner)
    rec = mgr.submit("raporu hazırla", title="rapor")
    bg = activity.snapshot()["background"]
    check("görev çalışırken 'working' kaydı var", [x["key"] for x in bg] == [f"task:{rec.id}"])
    gate.set()
    for _ in range(50):
        if rec.finished_at:
            break
        time.sleep(0.05)
    time.sleep(0.05)
    check("görev bitince kayıt biter", activity.snapshot()["background"] == [])
    last = activity.get_machine().recent(1)[0]
    check("bitiş nedeni görev durumu", last["change"] == "ended" and last["outcome"] == "completed", str(last))

    from core.tasks import BackgroundTaskFailure
    from unittest.mock import patch

    with patch("core.activity.start"), patch("core.activity.end"):
        incomplete = BackgroundTaskManager(lambda *args, **kwargs: BackgroundTaskFailure("Sonuç doğrulanamadı."))
        rec = incomplete.submit("raporun sonucunu doğrula", title="doğrulama")
        deadline = time.monotonic() + 3.0
        while rec.finished_at is None and time.monotonic() < deadline:
            time.sleep(0.01)
        notes = incomplete.pop_notifications()
    check("doğrulanmayan iş tamamlandı olmaz", rec.status == "failed", rec.status)
    check("doğrulanmayan iş hata ayrıntısını bildirime taşır",
          len(notes) == 1 and notes[0]["status"] == "failed" and notes[0]["error"] == "Sonuç doğrulanamadı.",
          str(notes))


def test_video_feeder() -> None:
    bus.reset()
    activity.reset_for_tests(str(TMP / "g3.json"))
    from tools import video, window_state

    class Rec:
        level = 0.0

    orig_title = window_state.foreground_title
    try:
        window_state.foreground_title = lambda: "Komik kedi - YouTube - Opera"  # type: ignore[assignment]
        video._state["origin"] = "self"
        video._note_audio(Rec())
        check("ses yokken izleme başlamaz", activity.snapshot()["count"] == 0)
        Rec.level = 0.01
        video._note_audio(Rec())
        f = activity.snapshot()["focus"] or {}
        check("ses gerçekten çalınca izleme başlar", f.get("kind") == "watching" and f.get("origin") == "self")
        check("YouTube yalnız başlıkta görülünce söylenir", f.get("label") == "YouTube videosu izliyorum.")
        m = activity.get_machine()
        m.clock = lambda: time.monotonic() + 60  # kanıt bayatladı; dinleme iş parçacığı yok → is_playing False
        activity.tick()
        check("dinleme yoksa izleme kaydı düşer", activity.snapshot()["count"] == 0)
        last = m.recent(1)[0]
        check("düşme nedeni kanıt kaybı", last["outcome"] == "kanıt kayboldu", last["outcome"])

        activity.reset_for_tests(str(TMP / "g4.json"))
        window_state.foreground_title = lambda: "Netflix"  # type: ignore[assignment]
        video._note_audio(Rec())
        check("YouTube görünmüyorsa genel etiket", (activity.snapshot()["focus"] or {}).get("label") == "Bir video izliyorum.")
    finally:
        window_state.foreground_title = orig_title  # type: ignore[assignment]


def test_consciousness() -> None:
    bus.reset()
    activity.reset_for_tests(str(TMP / "g5.json"))
    from core.nervous_system import consciousness

    snap = consciousness.snapshot()
    check("snapshot'ta lucy_activity", "focus" in snap.lucy_activity)
    block = snap.prompt_block()
    check("bilinç bloğunda kanıtlı etkinlik satırı", "Şu an yaptığın (kanıtlı): Dinleniyorum." in block)
    check("bilinç bloğu sınırı korunur", len(block) <= 3000, str(len(block)))


def main() -> int:
    for fn in (test_rules, test_concurrency, test_event_contract, test_verification,
               test_gateway_and_persistence, test_task_feeder, test_video_feeder, test_consciousness):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 — test çerçevesi: hatayı FAIL olarak raporla
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nETKİNLİK TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
