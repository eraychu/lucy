"""PostureMachine davranış testleri (Faz 1) + gölge mod sapma tespiti."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.posture import machine as M  # noqa: E402
from core.posture import shadow  # noqa: E402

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


def test_shadow_divergence() -> None:
    M.reset_machine()
    shadow.reset()
    # Faz 0 kenar senaryosunun gerçek frontend izi:
    shadow.observe("test", "standing", "ledge_sitting")
    shadow.observe("ws:lucy_state", "ledge_sitting", "standing", ignored=True)
    e1 = shadow.observe("ws:lucy_state", "ledge_sitting", "sitting")
    e2 = shadow.observe("ws:pose", "sitting", "standing")
    st = shadow.stats()
    check("gölge: kenar düşürmesi sapma", e1["divergent"] and e1["machine"] == "ret")
    check("gölge: korumasız pose sapma", e2["divergent"] and e2["machine"] == "ret")
    check("gölge: korunan yol sapma değil", st["divergent"] == 2 and st["observed"] == 4, str(st))
    check("gölge: makine gerçeğe hizalı", st["machine"]["base"] == "standing")
    check("kaynak: kenara oturma fizik", shadow.map_source("shell:_sit_on_ledge") == "physical")
    check("kaynak: cmd:user kullanıcı", shadow.map_source("shell:cmd:user") == "user")


def main() -> int:
    for fn in (test_ledge_holds, test_speech_never_moves_base, test_physical_flow,
               test_lock_and_seated, test_shadow_divergence):
        fn()
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nPOSTURE MACHINE TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
