"""Ruh hali + fiziksel hafıza + /api/character-state sözleşme testi.

Gerçek `data/character_state.json` ve `data/mood.json` DOSYALARINA DOKUNMAZ:
yollar geçici dizine çevrilir.

Çalıştırma:
    python tests\\pet_state_test.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from soul import mood as mood_mod
from core import self_state
from server import app

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="lucy_state_"))
    old_state = self_state.STATE_PATH
    old_mood = mood_mod.MOOD_PATH
    old_mood_state = mood_mod._STATE
    self_state.STATE_PATH = tmp / "character_state.json"
    mood_mod.MOOD_PATH = tmp / "mood.json"
    mood_mod._STATE = None
    try:
        client = TestClient(app)

        # 1) Varsayılan GET yeni alanları içerir
        r = client.get("/api/character-state")
        check("GET 200", r.status_code == 200, f"{r.status_code}")
        d = r.json()
        for key in ("affection", "annoyance", "mood", "physical", "ledge"):
            check(f"şema: {key}", key in d, f"{list(d)[:8]}")

        # 2) Fiziksel poke + mood yazımı
        r = client.post("/api/character-state", json={
            "physical": {"kind": "poke", "region": "head", "intensity": 0.9},
            "affection": 0.42,
            "annoyance": 0.81,
            "mood": "angry",
        })
        check("POST poke 200", r.status_code == 200, f"{r.status_code}")
        d = client.get("/api/character-state").json()
        check("poke sayacı", int((d.get("physical") or {}).get("pokes", 0)) == 1, f"{d.get('physical')}")
        check("poke son temas", (d.get("last_contacts") or [])[-1].get("kind") == "poke",
              f"{(d.get('last_contacts') or [])[-1:]}")
        # ADR-031: frontend POST'u duygu YAZAMAZ; alanlar duygu otoritesinin aynası.
        from soul import mood as _mood
        st = _mood.status()
        check("affection frontend'den yazılamaz", abs(float(d.get("affection", 0)) - 0.42) > 1e-6
              and abs(float(d.get("affection", 0)) - float(st["affinity"])) < 1e-3, f"{d.get('affection')}")
        check("annoyance = otorite öfkesi", abs(float(d.get("annoyance", 0)) - float(st["axes"]["anger"])) < 0.05,
              f"{d.get('annoyance')}")
        check("mood = otorite etiketi", d.get("mood") == st["label"], f"{d.get('mood')}")

        # 3) Headpat sayacı + poem mood
        client.post("/api/character-state", json={
            "physical": {"kind": "headpat", "region": "head", "intensity": 0.7},
            "affection": 0.75,
            "annoyance": 0.1,
        })
        d = client.get("/api/character-state").json()
        check("headpat sayacı", int((d.get("physical") or {}).get("headpats", 0)) == 1, f"{d.get('physical')}")
        check("mood otoriteden", d.get("mood") == _mood.label(), f"{d.get('mood')}")

        # 4) Snippet sohbet bağlamına fiziksel hafızayı koyar
        snip = self_state.snippet()
        # Röntgen Adım 3a: ruh hali TEK kaynaktan (soul/mood, bilinç bloğu); burada yazılmaz.
        check("snippet: ruh hali yazmaz", "affection=" not in snip and "annoyance=" not in snip, snip[:80])
        # ADR-033: ömür boyu sayaç / ham dict yerine taze temas Türkçe ve yaşıyla.
        check("snippet: taze temas Türkçe", "okşama" in snip and "headpat=" not in snip and "{'kind'" not in snip,
              snip[:300])

        # 5) Ledge yazımı / temizliği
        client.post("/api/character-state", json={
            "ledge": {"title": "Visual Studio Code", "top": 220, "hwnd": 7},
        })
        d = client.get("/api/character-state").json()
        check("ledge yazıldı", (d.get("ledge") or {}).get("title") == "Visual Studio Code", f"{d.get('ledge')}")
        check("snippet: ayaktayken eski ledge yazılmaz", "Visual Studio Code" not in self_state.snippet())
        from unittest.mock import patch as _patch
        with _patch.object(self_state, "_posture_now", lambda _d: "ledge_sitting"):
            # The window edge is carried once, by the consciousness block's own line (same authority); the body record
            # does not repeat it (it was one of the lines that crowded the block past BLOCK_MAX).
            from core.nervous_system import consciousness as _cons

            check("snippet: ledge'i tekrar etmez", "Visual Studio Code" not in self_state.snippet())
            check("bilinç bloğu otururken ledge'i taşır",
                  _cons._ledge_if_sitting("ledge_sitting", {"ledge": d.get("ledge")}) == "Visual Studio Code")
        client.post("/api/character-state", json={"ledge": {"title": ""}})
        d = client.get("/api/character-state").json()
        check("ledge temizlendi", (d.get("ledge") or {}).get("title") == "", f"{d.get('ledge')}")

        # 6) Dosya atomik/geçerli JSON (disk yazımı artık debounced)
        self_state.flush_now()
        raw = (tmp / "character_state.json").read_text(encoding="utf-8")
        check("JSON geçerli", isinstance(json.loads(raw), dict))
        check("geçici dosya kullanıldı", self_state.STATE_PATH == tmp / "character_state.json")
    finally:
        self_state.STATE_PATH = old_state
        mood_mod.MOOD_PATH = old_mood
        mood_mod._STATE = old_mood_state

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM RUH HALİ/STATE TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())