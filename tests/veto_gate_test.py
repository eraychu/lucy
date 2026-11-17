"""Faz 2 veto kapısı + söylenerek yapma (grudging) testleri.

Çalıştırma: python tests\\veto_gate_test.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import mood
from core import state_manager as sm
from core import veto_gate

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="lucy_veto_"))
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

        # --- 1) Sakin halde: normal ---
        gate = veto_gate.check("spotify aç")
        check("sakin: izin", gate["allowed"] is True and gate["mode"] == "normal", str(gate))
        check("sakin: veto tüketilmedi", sm.get()["veto"]["used"] is False)

        # --- 2) Sınıflandırma ---
        check("komut: spotify aç", veto_gate.classify("spotify aç") == "command")
        check("komut: sesi kıs", veto_gate.classify("sesi biraz kıs") == "command")
        check("sohbet: nasılsın", veto_gate.classify("nasılsın") == "chat")
        check("sohbet: hava nasıl", veto_gate.classify("hava nasıl") == "chat")
        check("kritik: bilgisayarı kapat", veto_gate.is_critical("bilgisayarı kapat") is True)
        check("kritik: dosyayı sil", veto_gate.is_critical("bu dosyayı sil") is True)
        check("kritik değil: spotify aç", veto_gate.is_critical("spotify aç") is False)

        # --- 3) Kritik öfke: komut → 1 kerelik veto ---
        mood.set_axes(anger=0.80)
        check("öfke kritik", mood.is_furious() is True)
        gate = veto_gate.check("spotify aç")
        check("kritik öfke: komut veto", gate["allowed"] is False and gate["mode"] == "veto", str(gate))
        check("veto tüketildi", sm.get()["veto"]["used"] is True)
        gate2 = veto_gate.check("spotify aç")
        check("ikinci istek: söylenerek yapılır",
              gate2["allowed"] is True and gate2["mode"] == "grudging", str(gate2))
        check("ikinci istek: kritik değil", gate2["critical"] is False)

        # --- 4) Sohbet: veto yok, soğuk cevap ---
        gate3 = veto_gate.check("nasılsın")
        check("öfkeliyken sohbet: soğuk mod",
              gate3["allowed"] is True and gate3["mode"] == "cold", str(gate3))

        # --- 5) Kritik işlem asla veto edilmez ---
        sm.reset_veto()
        gate4 = veto_gate.check("bilgisayarı kapat")
        check("kritik: izinli", gate4["allowed"] is True and gate4["critical"] is True, str(gate4))
        check("kritik: veto tüketilmedi", sm.get()["veto"]["used"] is False)
        gate5 = veto_gate.check("bu dosyayı sil")
        check("kritik silme: izinli", gate5["allowed"] is True and gate5["critical"] is True, str(gate5))

        # --- 6) tone_mode saf: veto tüketmez ---
        sm.reset_veto()
        mode = veto_gate.tone_mode("müziği aç")
        check("tone_mode: grudging", mode == "grudging", mode)
        check("tone_mode veto tüketmez", sm.get()["veto"]["used"] is False)
        check("tone_mode sohbet: cold", veto_gate.tone_mode("naber") == "cold")

        # --- 7) Grudging biçimlendirme ---
        out = veto_gate.grudging_line("Açtım.")
        check("grudging: özgün cevap korunur", "Açtım" in out, out)
        check("grudging: ton eklendi", len(out) > len("Açtım."), out)
        lines = [veto_gate.veto_line() for _ in range(6)]
        check("veto repliği: dolu", all(len(x) > 10 for x in lines), str(lines[:1]))
        check("veto repliği: Eray'a hitap", all("Eray" in x for x in lines), str(lines))

        # --- 8) Tripli (öfkeli değil) hal: komut grudging, sohbet cold ---
        mood.reset()
        mood.set_axes(hurt=0.60, anger=0.30)
        check("tripli", mood.is_sulking() is True and mood.is_furious() is False)
        g = veto_gate.check("not defterini aç")
        check("trip: komut yapılır ama söylenerek",
              g["allowed"] is True and g["mode"] == "grudging", str(g))
        g2 = veto_gate.check("naber")
        check("trip: sohbet soğuk", g2["allowed"] is True and g2["mode"] == "cold", str(g2))
    finally:
        mood.MOOD_PATH, mood._STATE, mood._STATE_PATH = old_mood_path, old_mood_state, old_mood_sp
        sm.STATE_PATH, sm._STATE = old_sm_path, old_sm_state

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM VETO TESTLERİ GEÇTİ ({len(RESULTS) - len(FAILS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
