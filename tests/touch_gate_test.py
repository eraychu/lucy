"""Faz A — kanıtlı algı kapısı (ADR-033) + prompt hijyeni.

Canlı test 2026-11-18: her tutuş / düşüş / oturma "sert sallama" sayılıyordu; bırakma hayalet dürtme
üretiyordu; prompta `{'kind': 'poke', 'region': 'chest'}` ve ömür boyu sayaçlar sızıyordu.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from perception import touch_gate as G  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def test_gate():
    G._reset_for_tests()
    check(G.check("shake", at=100.0)[0], "kabuk yokken (tarayıcı modu) eski davranış")
    G.shell_attached()
    ok, why = G.check("shake", at=100.0)
    check(not ok and "tutmuyor" in why, f"tutulmuyorken sallama reddedilir: {why}")
    G.note_grab_start(at=100.0)
    check(not G.check("shake", at=100.2)[0], "tutma başlangıcı sıçraması reddedilir")
    check(G.check("shake", at=101.0)[0], "gerçekten tutulurken sallama kabul")
    check(not G.check("poke", at=101.0)[0], "tutulurken dürtme hayalet")
    G.note_grab_end(at=102.0)
    check(not G.check("poke", at=102.1)[0], "bırakma sonrası hayalet tıklama reddedilir")
    check(G.check("poke", at=103.0)[0], "sonra gerçek dürtme kabul")
    check(not G.check("shake", at=103.0)[0], "düşerken/bırakılmışken sallama reddedilir")
    G.note_grab_start(at=110.0)
    G.note_settle(at=111.0)
    check(not G.check("harsh_shake", at=111.3)[0], "oturma/iniş anı sallama değil")
    check(G.check("headpat", at=111.3)[0], "okşama etkilenmez")
    check(len(G.rejected(20)) >= 5, "redler teşhis için tutulur")
    with patch.object(G, "_enabled", lambda: False):
        check(G.check("shake", at=200.0)[0], "bayrak kapalı → eski yol")
    G._reset_for_tests()


def test_server_rejects_before_mood():
    from fastapi.testclient import TestClient

    import server

    G._reset_for_tests()
    G.shell_attached()
    calls = []
    with patch.object(server, "_apply_touch_async", lambda k, *a: calls.append(k)), \
            patch.object(server, "_emit_interaction", lambda *a, **k: calls.append("emit")):
        r = TestClient(server.app).post("/api/character-state",
                                        json={"physical": {"kind": "shake", "region": "body", "intensity": 0.9}})
    check(r.json().get("status") == "rejected", f"sunucu reddeder: {r.json()}")
    check(calls == [], f"reddedilen sallama duyguya / iç sese gitmez: {calls}")
    G._reset_for_tests()


def test_prompt_hygiene():
    from core import self_state
    from core.nervous_system import consciousness as C

    now = self_state._now_ms()
    fake = {"last_contacts": [{"kind": "poke", "region": "chest", "ts_ms": now - 40_000},
                              {"kind": "harsh_shake", "region": "body", "ts_ms": now - 3_600_000}],
            "physical": {"headpats": 9, "pokes": 9, "shakes": 9, "last": {"kind": "poke", "region": "chest"}},
            "ledge": {"title": "Claude", "top": 10}}
    with patch.object(self_state, "get", lambda: fake), \
            patch.object(self_state, "_posture_now", lambda _d: "standing"):
        txt = self_state.recent_contacts_tr()
        check("dürtme → göğüs" in txt and "sn önce" in txt, f"Türkçe ve yaşlı: {txt}")
        check("sars" not in txt, "1 saat önceki sallama bayat → yazılmaz")
        snip = self_state.snippet()
        check("{'kind'" not in snip and "headpat=" not in snip and "chest" not in snip, snip[:400])
        check("Claude" not in snip, "ayaktayken eski pencere kenarı yazılmaz")
        snap = C.ConsciousnessSnapshot(pose="ledge_sitting", emotion_label="neutral", affection=0.5,
                                       annoyance=0.0, raw=fake)
        block = snap.prompt_block()
        check("shake=" not in block and "headpat=" not in block, "bilinç bloğunda ömür boyu sayaç yok")
        check("Claude" in block, "otururken pencere kenarı yazılır")
        _sys, user = snap.inner_voice_context("poke", "chest", 0.6)
        check("göğüs" in user and "chest" not in user and "{'kind'" not in user, user[:300])
        _sys, user = snap.inner_voice_context("sit", "ledge", 0.5)
        check("kimse seni sallamıyor" in user, "oturma anı sallama sanılmaz")


def test_frontend_sources():
    ic = (ROOT / "frontend" / "js" / "vrm" / "interactionController.js").read_text(encoding="utf-8")
    check("getGrabbed" in ic and "_flips.length >= 3" in ic, "sallama: gerçekten tutulurken + 3 yön değişimi")
    av = (ROOT / "frontend" / "js" / "avatar.js").read_text(encoding="utf-8")
    check("clickDown" in av and "screenX" in av, "sürükleme sonrası click bastırılır")
    check("rel < 0.80" not in av, "kafa bölgesi artık tüm model kutusuna göre değil")
    vt = (ROOT / "tests" / "pet_visual_test.py").read_text(encoding="utf-8")
    check("--live" in vt, "görsel test canlıya yalnız --live ile")


def main():
    for fn in (test_gate, test_server_rejects_before_mood, test_prompt_hygiene, test_frontend_sources):
        fn()
    print(f"DOKUNMA KAPISI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
