"""Faz 2 çok eksenli duygu motoru testleri (LLM/mikrofon/WebSocket gerektirmez).

Kapsam: axes, bağ evrimi, özür kalitesi, headpat/kıskançlık etkisi, emotion_sync.
Çalıştırma: python tests\\emotion_engine_test.py
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import emotion_sync
from soul import mood
from core import self_state

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="lucy_emotion_"))
    old_mood_path = mood.MOOD_PATH
    old_mood_state = mood._STATE
    old_mood_state_path = mood._STATE_PATH
    old_self_state = self_state.STATE_PATH
    mood.MOOD_PATH = tmp / "mood.json"
    mood._STATE = None
    mood._STATE_PATH = None
    self_state.STATE_PATH = tmp / "character_state.json"
    emotion_sync.reset_throttle()
    try:
        # --- 1) Varsayılanlar ---
        mood.reset()
        ax = mood.emotion_axes()
        check("başlangıç nötr", mood.label() == "neutral", mood.label())
        for key, val in (("anger", 0.0), ("hurt", 0.0), ("flustered", 0.0),
                         ("playful", 0.0), ("speech_fatigue", 0.0)):
            check(f"varsayılan axes.{key}", abs(float(ax[key]) - val) < 1e-6, str(ax[key]))
        check("varsayılan enerji", abs(float(ax["energy"]) - 0.72) < 1e-6, str(ax["energy"]))
        check("varsayılan bağ yakın", mood.bond_stage() == "close", mood.bond_stage())

        # --- 2) İltifat: utanma + yakınlık ---
        mood.on_user_message("Harikasın canım, seni seviyorum")
        ax = mood.emotion_axes()
        check("iltifat utanma artırdı", float(ax["flustered"]) > 0.2, str(ax["flustered"]))
        check("iltifat yakınlık artırdı", mood.status()["affinity"] > 0.55, str(mood.status()["affinity"]))

        # --- 3) Hakaret: öfke + kırgınlık + küslük ---
        mood.on_user_message("Aptal, işe yaramazsın, sus artık")
        s = mood.status()
        ax = mood.emotion_axes()
        # C3 Task 1: bayrak açık yolda küslük tur saymaz, kırgınlıktan doğan `kus` düzeyidir (status()["kus"]).
        sulk_started = s["kus"] > 0 if mood._canlilik() else s["sulk_turns"] > 0
        check("hakaret küslük başlattı", sulk_started and s["label"] == "sulk", f"{s['sulk_turns']} / {s['kus']}")
        check("hakaret öfke ekseni", float(ax["anger"]) >= 0.4, str(ax["anger"]))
        check("hakaret kırgınlık ekseni", float(ax["hurt"]) >= 0.3, str(ax["hurt"]))
        check("kırgınken mutlu yüz olmaz", mood.bias_emotion("happy") in ("smug", "angry"),
              mood.bias_emotion("happy"))
        check("is_furious öfke eşiği", mood.is_furious() is False, str(ax["anger"]))
        mood.set_axes(anger=0.75)
        check("is_furious kritik öfke", mood.is_furious() is True)

        # --- 4) Özür kalitesi: 'tamam' özür değil ---
        check("özür kalitesi: tamam = 0", mood.apology_quality("tamam") == 0.0)
        check("özür kalitesi: sıradan pardon düşük", 0.0 < mood.apology_quality("pardon") < 0.4)
        q = mood.apology_quality("özür dilerim aşkım, haklısın")
        check("özür kalitesi: samimi yüksek", q >= 0.7, str(q))
        check("özür kalitesi: bahane düşürür",
              mood.apology_quality("pardon ama sen de haklı değilsin") < q)

        # --- 5) Kademeli onarım: tek özür öfkeyi silmez ---
        mood.reset()
        mood.set_axes(anger=0.85, hurt=0.60)
        before_apology = mood.emotion_axes()
        mood.apply_apology(0.85)
        after_apology = mood.emotion_axes()
        check("özür öfkeyi azalttı", float(after_apology["anger"]) < float(before_apology["anger"]))
        check("özür öfkeyi sıfırlamadı", float(after_apology["anger"]) > 0.25, str(after_apology["anger"]))

        from soul import repair_loop
        check("onarım aşaması soğukluk", repair_loop.stage_for(after_apology) == "cold_break",
              repair_loop.stage_for(after_apology))
        for _ in range(4):
            mood.apply_apology(0.9)
        check("tekrarlı özür barışmaya ulaşır", repair_loop.stage_for() == "peace",
              repair_loop.stage_for())
        check("onarım girişimi: tamam değil", repair_loop.is_repair_attempt("tamam") is False)
        check("onarım girişimi: özür evet", repair_loop.is_repair_attempt("özür dilerim") is True)

        # --- 6) Headpat onarım yolu ---
        mood.reset()
        mood.set_axes(anger=0.50, hurt=0.40)
        a0 = float(mood.emotion_axes()["anger"])
        f0 = float(mood.emotion_axes()["flustered"])
        mood.apply_headpat(0.9)
        ax = mood.emotion_axes()
        check("headpat öfkeyi azalttı", float(ax["anger"]) < a0, f"{a0}->{ax['anger']}")
        check("headpat utancı artırdı", float(ax["flustered"]) > f0, f"{f0}->{ax['flustered']}")

        # --- 7) Kalıcı bağ evrimi ---
        mood.reset()
        check("bağ: yakın (0.55)", mood.bond_stage() == "close")
        mood.note("bond", affinity=0.20)  # 0.75
        check("bağ: özel (0.75)", mood.bond_stage() == "partner", mood.bond_stage())
        check("bağ etiketi Türkçe", mood.bond_label() == "özel", mood.bond_label())
        trans = mood.check_bond_transition()
        check("bağ geçişi bildirildi", bool(trans) and trans.get("to") == "partner", str(trans))

        # --- 8) Kıskançlık etkisi + cooldown ---
        mood.reset()
        h0 = float(mood.emotion_axes()["hurt"])
        mood.apply_jealousy(0.8)
        check("kıskançlık kırgınlığı artırdı", float(mood.emotion_axes()["hurt"]) > h0)
        mood.set_jealousy_cooldown(300)
        check("kıskançlık cooldown", mood.jealousy_ready() is False)
        check("kıskançlık cooldown biter", mood.jealousy_ready(now=time.time() + 301) is True)

        # --- 9) emotion_sync: tek kapı, debounce, paket şeması ---
        mood.reset()
        emotion_sync.reset_throttle()
        payload = emotion_sync.push(force=True)
        need = {"anger", "hurt", "flustered", "playful", "energy", "speech_fatigue",
                "label", "bond", "bond_label", "sulking"}
        check("emotion_sync paket şeması", payload is not None and need <= set(payload),
              str(sorted(payload or {})))
        check("emotion_sync değişmeyeni tekrar yayınlamaz", emotion_sync.push() is None)
        mood.set_axes(anger=0.9)
        payload2 = emotion_sync.push(force=True)
        check("emotion_sync değişimi yayınlar", payload2 is not None and payload2["anger"] >= 0.85,
              str((payload2 or {}).get("anger")))
        snap = emotion_sync.snapshot()
        check("emotion_sync snapshot ts", "ts" in snap and "label" in snap)
    finally:
        mood.MOOD_PATH = old_mood_path
        mood._STATE = old_mood_state
        mood._STATE_PATH = old_mood_state_path
        self_state.STATE_PATH = old_self_state

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM DUYGU MOTORU TESTLERİ GEÇTİ ({len(RESULTS) - len(FAILS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

