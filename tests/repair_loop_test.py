"""Faz 2 kademeli gönül alma (repair) döngüsü testleri.

Çalıştırma: python tests\\repair_loop_test.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from soul import mood
from soul import repair_loop
from core import state_manager as sm

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="lucy_repair_"))
    old_mood_path, old_mood_state, old_mood_sp = mood.MOOD_PATH, mood._STATE, mood._STATE_PATH
    old_sm_path, old_sm_state = sm.STATE_PATH, sm._STATE
    mood.MOOD_PATH = tmp / "mood.json"
    mood._STATE = None
    mood._STATE_PATH = None
    sm.STATE_PATH = tmp / "lucy_state.json"
    sm._STATE = None
    try:
        mood.reset()
        sm.reset()

        # --- 1) Sıradan sözler onarım sayılmaz ---
        for word in ("tamam", "ok", "hmm", "peki", "merhaba"):
            check(f"onarım değil: {word}", repair_loop.is_repair_attempt(word) is False)
        check("onarım: özür evet", repair_loop.is_repair_attempt("özür dilerim") is True)
        check("onarım: iltifat evet", repair_loop.is_repair_attempt("harikasın canım") is True)
        check("onarım yoksa olay yok", repair_loop.after_user_message("tamam") is None)

        # --- 2) Aşama eşikleri ---
        check("aşama: barışık", repair_loop.stage_for({"anger": 0.05, "hurt": 0.05, "sulking": False}) == "peace")
        check("aşama: yumuşama", repair_loop.stage_for({"anger": 0.40, "hurt": 0.20, "sulking": False}) == "softening")
        check("aşama: soğukluk", repair_loop.stage_for({"anger": 0.80, "hurt": 0.60, "sulking": True}) == "cold_break")

        # --- 3) Tek özür: soğukluk kırılır, barışma YOK ---
        mood.set_axes(anger=0.85, hurt=0.60)
        mood.note("test", sulk_turns=2)
        before = mood.emotion_axes()
        mood.apply_apology(0.85)  # kullanıcı mesajı mood'a işlenmiş gibi
        event = repair_loop.after_user_message("özür dilerim aşkım, haklısın", before=before)
        check("onarım olayı üretildi", isinstance(event, dict) and event.get("kind") == "repair", str(event))
        check("ilk özür: soğukluk aşaması", event and event.get("stage") == "cold_break", str(event))
        check("onarım repliği LLM'e bırakıldı", bool(event) and event.get("text") == "")
        check("ilk özür: barışmadı", sm.get()["veto"]["used"] is False and repair_loop.stage_for() != "peace",
              repair_loop.stage_for())

        # --- 4) Barışma: veto iade edilir ---
        sm.mark_veto("test", 0.9)
        check("veto kirli", sm.get()["veto"]["used"] is True)
        mood.reset()  # küslük sayacı + eksenler temiz, bağ korunur
        mood.set_axes(anger=0.05, hurt=0.05)
        event2 = repair_loop.after_user_message("özür dilerim aşkım, haklısın", before=before)
        check("barışma aşaması", event2 and event2.get("stage") == "peace", str(event2))
        # C3 (R3): "1 kerelik veto hakkı" ve barışmada iadesi yalnız bayrak kapalı yolda; açıkken ret Lucy'nin
        # öfkeyle verdiği karardır, iade edilecek bir sayaç yoktur.
        if mood._canlilik():
            check("barışma: bayrak açık — veto sayacı iade edilmez", sm.get()["veto"]["used"] is True)
        old_flag = os.environ.get("JARVIS_CANLILIK_V1")
        os.environ["JARVIS_CANLILIK_V1"] = "0"
        try:
            sm.mark_veto("test", 0.9)
            repair_loop.after_user_message("özür dilerim aşkım, haklısın", before=before)
            check("barışma: veto iade (bayrak kapalı)", sm.get()["veto"]["used"] is False)
        finally:
            if old_flag is None:
                os.environ.pop("JARVIS_CANLILIK_V1", None)
            else:
                os.environ["JARVIS_CANLILIK_V1"] = old_flag

        # --- 5) Onarılacak bir şey yoksa olay üretilmez ---
        mood.reset()
        sm.reset()
        event3 = repair_loop.after_user_message("harikasın canım")
        check("sorun yoksa onarım olayı yok", event3 is None, str(event3))
    finally:
        mood.MOOD_PATH, mood._STATE, mood._STATE_PATH = old_mood_path, old_mood_state, old_mood_sp
        sm.STATE_PATH, sm._STATE = old_sm_path, old_sm_state

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM ONARIM TESTLERİ GEÇTİ ({len(RESULTS) - len(FAILS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
