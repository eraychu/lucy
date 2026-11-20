"""Canlı oturum (2026-11-17) düzeltmeleri: inisiyatif, dokunma, jest, pencereye oturma, zamanlayıcılar."""
from __future__ import annotations

import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _ctx(activity: str):
    from core.mind.initiative import Context

    return Context(activity=activity, title="x", idle_sec=0, audio=0, fullscreen=False, since_chat=1e9)


def test_activity_classify() -> None:
    from core.mind.initiative import classify

    check("etkinlik: YouTube = izliyor", classify("Kedi videosu - YouTube - Chrome", 5, 0.01, False, 1e9) == "izliyor")
    check("etkinlik: Zoom = görüşme", classify("Zoom Meeting", 0, 0.01, False, 1e9) == "görüşme")
    check("etkinlik: tam ekran sessiz = oyun", classify("Valorant", 0, 0.0, True, 1e9) == "oyun")
    check("etkinlik: uzun süre girdi yok = boşta", classify("Masaüstü", 400, 0.0, False, 1e9) == "boşta")
    check("etkinlik: VS Code = odaklı iş", classify("main.py - Visual Studio Code", 3, 0, False, 1e9) == "odaklı_iş")
    # Faz D (2026-11-18): video SESLİ oynarken sohbet "izliyor"u ezmez (Lucy "sana bakıyorum" diyordu);
    # medya sessizse sohbet önde.
    check("etkinlik: sohbet + sesli video = izliyor", classify("YouTube", 0, 0.01, False, 20) == "izliyor")
    check("etkinlik: az önce sohbet = lucy_ile", classify("YouTube", 0, 0.0, False, 20) == "lucy_ile")


def test_initiative_rules() -> None:
    # Eski puan yolu (canlilik.v1 kapalı). Bayrak açık yol: tests/initiative_urges_test.py.
    import os

    with patch.dict(os.environ, {"JARVIS_CANLILIK_V1": "0"}):
        _initiative_rules_legacy()


def _initiative_rules_legacy() -> None:
    from core.mind import initiative as I

    I.reset_for_tests()
    with patch.object(I, "boredom", lambda now=None: 0.9), patch.object(I, "_persist_restraint", lambda: None), \
         patch.object(I, "sense", lambda: _ctx("izliyor")):
        I.restrain(0.9, "test")
        ok, why = I.allows_speech("inner_monologue", _ctx("izliyor"))
        check("izlerken + rica: iç ses yok", not ok, why)
        ok, why = I.allows_speech("callout", _ctx("izliyor"))
        check("izlerken + rica: laf atma yok", not ok, why)
        ok, why = I.allows_motion("fidget", _ctx("izliyor"))
        check("izlerken + rica: yerinde kıpırdanma olabilir", ok, why)
        ok, why = I.allows_motion("roam", _ctx("izliyor"))
        check("izlerken: ekranda gezinme yok", not ok, why)
        before = I.restraint_level("izliyor")
        check("rica (ADR-044): Eray uzaklaşınca sürer, başka işe geçince biter (sönme süresi yok)",
              before > 0.5 and I.restraint_level("boşta") == before and I.restraint_level("odaklı_iş") == 0.0)
        I.release("test")
        check("konuşsana: rica anında kalkar", I.restraint_level("izliyor") == 0.0)
        ok, why = I.allows_speech("callout", _ctx("boşta"))
        check("boşta + çok sıkılmış: laf atabilir", ok, why)
        ok, why = I.allows_speech("inner_monologue", _ctx("görüşme"))
        check("görüşmede: hiç konuşmaz", not ok, why)
        ok, why = I.allows_motion("roam", _ctx("boşta"))
        check("boşta + sıkılmış: gezinebilir", ok, why)
    with patch.object(I, "boredom", lambda now=None: 0.1):
        ok, why = I.allows_speech("callout", _ctx("boşta"))
        check("sıkılmamışken laf atmaz", not ok, why)


def test_initiative_trigger_driven() -> None:
    from core.mind import initiative as I

    I.reset_for_tests()
    calls: list[str] = []
    I.register(speak=lambda intent, extra: calls.append(intent) or True,
               roam=lambda: calls.append("roam") or True, fidget=lambda: calls.append("fidget") or True)
    ctxs = iter([_ctx("geziniyor"), _ctx("geziniyor"), _ctx("boşta")])
    with patch.object(I, "sense", lambda: next(ctxs)), patch.object(I, "boredom", lambda now=None: 0.3):
        I.tick()
        second = I.tick()   # tetik yok → hiçbir şey
        third = I.tick()    # etkinlik değişti → karar
    check("tetik yokken davranış yok (zamanlayıcı yok)", second == "", str(calls))
    check("etkinlik değişince bir davranış seçildi", third != "", f"{third} {calls}")
    srcs = {p: (ROOT / p).read_text(encoding="utf-8") for p in
            ("core/inner_monologue.py", "run_jarvis3d.py", "soul/jealousy_guard.py")}
    srcs["run_jarvis3d.py"] += "".join(q.read_text(encoding="utf-8") for q in sorted((ROOT / "body").glob("*.py")))
    check("rastgele iç ses aralığı kalmadı", "random.uniform" not in srcs["core/inner_monologue.py"])
    check("rastgele gezinme zamanlayıcısı kalmadı", "_roam_next" not in srcs["run_jarvis3d.py"]
          and "ROAM_MIN" not in srcs["run_jarvis3d.py"])
    check("sabit 20 dk ilgisizlik sitemi kalmadı", "NEGLECT_SEC" not in srcs["soul/jealousy_guard.py"])


def test_touch_is_reactive() -> None:
    from core import interaction_react as IR

    seen = {}

    def fake_say(intent, produce, deliver, *, reactive=False):
        seen[intent] = reactive
        from core.mind.voice_gate import SayResult
        return SayResult(False, reason="test")

    with patch("core.mind.say", fake_say):
        IR._say("poke", "head", 0.6, None)
        IR._say("jealousy", "", 0.6, None)
    check("dürtme reaktif (rica/etkinlik kısıtına takılmaz)", seen.get("interaction:poke") is True, str(seen))
    check("kıskançlık proaktif (kısıta tabi)", seen.get("jealousy") is False, str(seen))
    server = (ROOT / "server.py").read_text(encoding="utf-8")
    check("Qt dürtmesi/sallama da tepki tetikler", 'if _kind in ("headpat", "poke", "shake", "harsh_shake"):' in server)


def test_gesture_rules() -> None:
    from core.mind import gesture as G

    G.reset_for_tests()
    with patch.object(G, "_playful", lambda: 0.3):
        g, _ = G.choose("bow", "shy", "Ne demek o şimdi", "Çok komiksin", now=1000)
        check("utangaçken secde değil Bashful", g == "bashful", str(g))
        g, why = G.choose("bow", "shy", "x", "y", now=1005)
        check("20 sn'den sık jest yok", g is None, why)
        g, _ = G.choose("turn_around", "surprised", "Ne?", "Niye seyirci değilim", now=1030)
        check("şaşkınken tam dönüş değil bakış kaçırma", g == "look_away", str(g))
        g, _ = G.choose("bow", "sad", "Özür dilerim, kusura bakma", "kırıldım", now=1060)
        check("içten özürde eğilme yerinde", g == "bow", str(g))
        g, _ = G.choose("bow", "sad", "Özür dilerim yine", "x", now=1090)
        check("abartılı hareket 10 dk kotası", g != "bow", str(g))
        g, _ = G.choose("jump", "neutral", "Tamam", "zıpla bakalım", now=1120)
        check("kullanıcı istediyse abartılı hareket olur", g == "jump", str(g))


def test_window_seat() -> None:
    from body.pet_windows import WindowRect, choose_seat_window

    rects = [
        WindowRect(1, "Uzak", 2000, 500, 2600, 900),
        WindowRect(2, "Yakın", 500, 400, 1100, 900),
        WindowRect(3, "Tepeye yapışık", 0, 0, 1920, 1080),
        WindowRect(4, "Dar", 700, 600, 760, 700),
    ]
    pick = choose_seat_window(rects, pet_cx=800, pet_w=300, pet_h=450, screen_top=0)
    check("pencere seçimi: yakın + üstünde yer olan", pick is not None and pick.hwnd == 2, str(pick))
    rects[0] = WindowRect(1, "Aktif", 2000, 500, 2600, 900, active=True)
    pick = choose_seat_window(rects, pet_cx=800, pet_w=300, pet_h=450, screen_top=0)
    check("pencere seçimi: öndeki pencere tercih", pick is not None and pick.hwnd == 1, str(pick))
    check("pencere seçimi: yer yoksa None",
          choose_seat_window([WindowRect(3, "Tam", 0, 0, 1920, 1080)], 800, 300, 450, screen_top=0) is None)

    from core.mind import actions
    actions.reset()
    import jarvis_bridge
    with patch.object(jarvis_bridge, "window_command", lambda cmd: None):
        jarvis_bridge.send_action("sit_on_window", {}, source="user")
    snap = actions.snapshot()
    check("kabuk yoksa 'pencereye otur' başarısız ve nedenli", any("sit_on_window" in f for f in snap["failed"]), str(snap))
    check("başarısız eylem 'yapıldı' sayılmaz", "sit_on_window" not in snap["done"])
    from core import lucy_presence
    from soul import self_control
    check("ses: 'pencereye otur' eylemi", (lucy_presence.dispatch_action("pencereye otur") or {}).get("id") == "sit_on_window")
    # ADR-043: kural kalıbı yok; "pencereye otur"un duruş kuralı DEĞİL hedef olduğunu Anlama anlar → ölçüm derleminde.
    from tools import understand_cases as UC
    check("kural kalıbı yok; 'pencereye otur' anlama ölçümünde 'değişiklik değil' olarak sınanır",
          not hasattr(self_control, "interpret")
          and any(c["soz"] == "pencerenin üstüne otur" and c["degisiklik"] == [] for c in UC.CASES))


def test_stale_landing_timer() -> None:
    src = "".join(p.read_text(encoding="utf-8") for p in [ROOT / "run_jarvis3d.py", *sorted((ROOT / "body").glob("*.py"))])
    check("iniş zamanlayıcısı makinenin duruşunu yazar", 'QTimer.singleShot(750, lambda: self._record_pose_safe("standing"))' not in src
          and "_record_pose_if_settled" in src)


def main() -> int:
    for fn in (test_activity_classify, test_initiative_rules, test_initiative_trigger_driven,
               test_touch_is_reactive, test_gesture_rules, test_window_seat, test_stale_landing_timer):
        try:
            fn()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nCANLI OTURUM DÜZELTME TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
