"""Öz-denetim: kuralı UYGULAMA testleri (ADR-043).

Kuralı ANLAMAK artık Anlama çekirdeğinin işi (kelime kalıbı yok; "Bu kod yazıyorum" / "yorum yapma demedim" eski
kalıplarda kural sayılıyordu). Kuralı UYGULAMAK burada kesin kalır (eski gerekçe: kural modele bırakılınca arka plan
zamanlayıcıları bozuyordu): `apply_change(DurumDegisikligi, söz)` → state_manager / initiative / narration / duruş.

Çalıştırma: python tests\\self_control_test.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from soul import self_control as sc
from core import state_manager as sm
from core.understanding.schema import DurumDegisikligi as D

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="lucy_self_control_"))
    old_path = sm.STATE_PATH
    old_state = sm._STATE
    sm.STATE_PATH = tmp / "lucy_state.json"
    sm._STATE = None
    poses: list[str] = []
    old_sync = sc._sync_pose
    sc._sync_pose = lambda pose, source="user", reason="": poses.append(str(pose)) if pose else None
    try:
        sm.reset()
        check("kelime kalıbı kalmadı", not hasattr(sc, "interpret") and not hasattr(sc, "ack_for")
              and not hasattr(sc, "_RE_SCREEN_OFF"))
        src = (ROOT / "soul" / "self_control.py").read_text(encoding="utf-8")
        check("hazır cevap cümlesi yok", "Keyfine bak" not in src and "Tamam, susuyorum" not in src)

        from core.mind import initiative, rapport
        initiative.reset_for_tests()
        rapport.reset_for_tests(str(Path(tempfile.mkdtemp()) / "rapport.json"))
        sc.apply_change(D("sessizlik", kapsam="ekran_yorumu", siddet=0.8), "film izliyorum yorum yapma")
        check("ekran yorumu sessizliği → mod değil rica (ADR-044)", rapport.tilt("yorum") <= -0.7
              and rapport.tilt("seslenme") == 0.0 and sm.get()["modes"]["screen_comments"] is True)

        sc.apply_change(D("uzan"), "yan yat ve öyle kal")
        check("uzan: poz", sm.get()["pose"] == "lying_side", sm.get()["pose"])
        check("uzan: gezinme kapalı", sm.can("roam") is False)
        check("uzan: poz otoriteye iletildi", "lying_side" in poses, str(poses))

        sc.apply_change(D("kurallari_kaldir"), "serbestsin artık")
        check("kurallar kalkar", sm.can("screen_comment") and sm.can("roam") and sm.can("proactive"))
        check("kurallar kalkınca ayakta", sm.get()["pose"] == "standing")
        check("kurallar kalkınca duruş otoritesine 'ayakta' iletilir", poses and poses[-1] == "standing", str(poses))

        sc.apply_change(D("yerinde_dur"), "yerinde dur")
        check("yerinde dur → gezinme kapalı", sm.can("roam") is False)
        sc.apply_change(D("gezinebilirsin"), "gezinebilirsin")
        check("gezinebilirsin → gezinme açık", sm.can("roam") is True)

        res = sc.set_behavior_mode(screen_comments=False)
        check("araç: ekran yorumu kapalı", sm.can("screen_comment") is False and "reply" not in res)
        sc.set_behavior_mode(screen_comments=True, quiet_mode=False)
        check("araç: ekran yorumu açık", sm.can("screen_comment") is True)

        sc.apply_change(D("sessizlik", kapsam="hepsi", siddet=0.95), "sessiz ol")
        check("sessizlik → rica (katı sessiz mod yok)",
              rapport.tilt("konusma") <= -0.85 and not sm.get()["modes"]["quiet_mode"])
        sc.apply_change(D("konusabilirsin"), "biraz konuşsana")
        check("konuşabilirsin → rica bitti", rapport.tilt("konusma") == 0.0)

        from types import SimpleNamespace
        from core import narration

        class _S:
            def __init__(self):
                self.jobs = [{"id": 1, "title": "Video yorumu"}]

            def list_jobs(self, limit=15):
                return list(self.jobs)

            def cancel_matching(self, text):
                n, self.jobs = len(self.jobs), []
                return n

        narration.bind(SimpleNamespace(scheduler=_S(), tasks=SimpleNamespace(list_tasks=lambda: [])))
        check("hazırlık: anlatım açık", narration.active())
        sc.apply_change(D("anlatim_kapat"), "anlatmanı istemiyorum")
        check("anlatımı kapat → GERÇEKTEN durur", not narration.active())
        narration.bind(SimpleNamespace(scheduler=_S(), tasks=SimpleNamespace(list_tasks=lambda: [])))
        sc.apply_change(D("sessizlik", kapsam="hepsi", siddet=0.9), "sus artık")
        check("karar 7: sessizlik anlatımı da durdurur", not narration.active())
        narration.bind(None)
        check("bilinmeyen tür uygulanmaz", sc.apply_change(D("programi_kapat"), "x") is None)
    finally:
        sc._sync_pose = old_sync
        sm.STATE_PATH = old_path
        sm._STATE = old_state

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM SELF-CONTROL TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
