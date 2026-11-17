"""PostureMachine davranış testleri (Faz 1) + gölge mod sapma tespiti."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.posture import machine as M  # noqa: E402
from core import posture  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def fresh(base: str = "standing", locked: bool = False) -> M.PostureMachine:
    m = M.PostureMachine()
    m.base = base
    m.locked = locked
    return m


def test_ledge_holds() -> None:
    m = fresh("ledge_sitting")
    for src in ("speech", "auto", "rule"):
        for pose in ("standing", "walking", "sitting"):
            d = m.request(pose, src)
            check(f"kenar: {src} {pose} reddedilir", not d.accepted and m.base == "ledge_sitting", d.reason)
    check("kenar: kullanıcı kaldırır", m.request("standing", "user").accepted and m.base == "standing")
    m = fresh("ledge_sitting")
    check("kenar: tutulma (fizik) geçer", m.request("grabbed", "physical").accepted and m.base == "grabbed")


def test_speech_never_moves_base() -> None:
    for base in ("standing", "sitting", "ledge_sitting", "sleeping"):
        m = fresh(base)
        d = m.request("standing" if base != "standing" else "sitting", "speech")
        m.set_overlay("speaking")
        check(f"konuşma: {base} korunur", not d.accepted and m.base == base and m.overlay == "speaking")


def test_physical_flow() -> None:
    m = fresh("standing")
    for pose in ("grabbed", "falling", "landing", "standing"):
        check(f"fizik akış -> {pose}", m.request(pose, "physical").accepted and m.base == pose)
    m = fresh("falling")
    check("havadayken otomatik istek reddedilir", not m.request("sitting", "auto").accepted)
    check("havadayken kural reddedilir", not m.request("standing", "rule").accepted)


def test_lock_and_seated() -> None:
    m = fresh("lying_side", locked=True)
    check("kilit: otomatik standing reddedilir", not m.request("standing", "auto").accepted)
    check("kilit: kural değiştirebilir", m.request("sitting", "rule").accepted)
    m = fresh("sitting")
    check("oturuyor: otomatik standing reddedilir", not m.request("standing", "auto").accepted)
    check("oturuyor: kural standing kabul", m.request("standing", "rule").accepted)
    m = fresh("standing")
    check("geçersiz poz reddedilir", not m.request("dance", "user").accepted)
    check("aynı poz no-op kabul", m.request("standing", "auto").accepted and m.base == "standing")


def test_authority_api() -> None:
    posture.reset_machine()
    sent: list = []
    posture.register_applier(None)
    posture.register_broadcaster(sent.append)
    d = posture.request("ledge_sitting", "physical", "test")
    check("api: kabuk yokken karar + yayın", d.accepted and sent[-1] == {"type": "posture", "base": "ledge_sitting", "source": "physical"})
    n = len(sent)
    d = posture.request("sitting", "rule")
    check("api: kenarda kural sitting reddedilir, yayın yok", not d.accepted and len(sent) == n and posture.current() == "ledge_sitting")
    d = posture.request("sitting", "user")
    check("api: kullanıcı 'otur' kenarda no-op (zaten oturuyor)", not d.accepted and posture.current() == "ledge_sitting")
    queued: list = []
    posture.register_applier(queued.append)
    check("api: kabuk varken istek kuyruğa", posture.request("standing", "user", "panel") is None
          and queued[-1]["op"] == "pose" and queued[-1]["source"] == "user")
    posture.register_applier(None)
    posture.register_broadcaster(None)
    check("etiket: kenara oturma fizik", posture.source_from_tag("_sit_on_ledge") == "physical")
    check("etiket: cmd:user kullanıcı", posture.source_from_tag("cmd:user") == "user")
    check("etiket: cmd:grab fizik", posture.source_from_tag("cmd:grab") == "physical")
    check("etiket: bilinmeyen cmd otomatik", posture.source_from_tag("cmd:xyz") == "auto")


def test_landing_settles() -> None:
    now = [100.0]
    m = M.PostureMachine(clock=lambda: now[0])
    m.request("landing", "physical")
    check("iniş: hemen otomatik istek reddedilir", not m.decide("sitting", "auto").accepted)
    now[0] += M.LANDING_SEC + 0.01
    check("iniş: süre dolunca standing", m.current() == "standing")
    check("iniş sonrası otomatik oturma kabul", m.request("sitting", "auto").accepted)


def test_actions_and_overlay() -> None:
    import jarvis_bridge  # sunucuyu yükler; sunucu kendi yayıncısını kaydeder → önce import

    posture.reset_machine()
    sent: list = []
    posture.register_applier(None)
    posture.register_broadcaster(sent.append)
    check("aksiyon: sit duruş isteğidir", posture.posture_for_action("sit") == "sitting")
    check("aksiyon: sit_to_stand duruş isteğidir", posture.posture_for_action("sit_to_stand") == "standing")
    check("aksiyon: wave duruş değil", posture.posture_for_action("wave") is None)
    jarvis_bridge.send_action("sit", {}, source="user")
    check("bridge: 'otur' aksiyonu makinede oturttu", posture.current() == "sitting"
          and sent and sent[-1]["base"] == "sitting")
    posture.get_machine().base = "ledge_sitting"
    jarvis_bridge.send_action("sit_to_stand", {}, source="rule")
    check("bridge: kenarda LLM sit_to_stand kaldıramaz", posture.current() == "ledge_sitting")
    jarvis_bridge.set_state("speaking")
    snap = posture.snapshot()
    check("overlay: konuşma üst vücut, alt vücut aynı", snap["overlay"] == "speaking" and snap["base"] == "ledge_sitting")
    posture.register_broadcaster(None)
    posture.reset_machine()


def main() -> int:
    for fn in (test_ledge_holds, test_speech_never_moves_base, test_physical_flow,
               test_lock_and_seated, test_authority_api, test_landing_settles,
               test_actions_and_overlay):
        fn()
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nPOSTURE MACHINE TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
