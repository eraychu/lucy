"""Task-engine live hooks (step 5). T2 ships only the frozen `kontrol` contract (core/task_engine/contracts.py §2);
T9 adds build/set_engine/Q2 recovery and MM5 the scheduler/broker/desk wiring, keeping this signature."""
from __future__ import annotations

from core.task_engine.contracts import KONTROL_EYLEMLERI


def kontrol(is_id: str, eylem: str) -> str:
    """Apply Eray's understood control (`beklet`/`devam_et`/`vazgec`/`oncele`) to the open job `is_id`.

    Stub until T9/MM5 wire the registry: honest "not done" (the engine is not connected; G-SEC keeps
    `task_engine.enabled` off), never a claim of success."""
    if eylem not in KONTROL_EYLEMLERI:
        raise ValueError(f"bilinmeyen görev denetimi: {eylem!r}")
    if not str(is_id or "").strip():
        return "BULUNAMADI: hangi iş olduğu belli değil"
    return f"YAPILMADI — görev motoru bağlı değil: «{is_id}» için {eylem} uygulanmadı. Uygulandı deme."
