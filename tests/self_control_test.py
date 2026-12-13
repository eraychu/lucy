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
    poses: list[tuple] = []   # (pose, source) as handed to the posture authority
    old_sync = sc._sync_pose
    sc._sync_pose = lambda pose, source="user", reason="": poses.append((str(pose), source)) if pose else None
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

        # 2026-12-12 (wave 2): the understanding does NOT move her body; lying down is her own hand (a posture tag in her
        # reply). Default: only the hold with his words; `beden.anlama_oynatir` on = the old code actuation (rollback).
        r_uzan = sc.apply_change(D("uzan"), "yan yat ve öyle kal")
        st = sm.get()
        check("uzan: varsayılanda poz otoritesine hiçbir istek gitmedi", not poses, str(poses))
        check("uzan: sonuç 'uygulanmadı' (kod uygulamadı; 'sistem doğruladı' denmez)",
              r_uzan.get("ok") is False and "sonuc" not in r_uzan and r_uzan.get("tutma"), str(r_uzan))
        h0 = [h for h in rapport.open_holds() if h["tur"] == "tutma"][0]
        check("uzan: tutma 'henüz bir şey yapmadın' der, eylem boş", "henüz bir şey yapmadın" in h0["yaptigin"] and not h0["eylem"], str(h0))
        sc.apply_change(D("otur"), "otur biraz")
        sc.apply_change(D("kalk"), "kalk artık")
        check("otur / kalk: poz otoritesine hiçbir istek gitmedi; kalk için tutma yazılmaz", not poses
              and len([h for h in rapport.open_holds() if h["tur"] == "tutma"]) == 2, str(poses))
        for h in rapport.open_holds():
            if h["tur"] == "tutma":
                rapport.drop_hold(h["id"], "test", answers_him=True, tainted=False)
        import os
        os.environ["JARVIS_BEDEN_ANLAMA_OYNATIR"] = "1"
        try:
            r_uzan = sc.apply_change(D("uzan"), "yan yat ve öyle kal")
        finally:
            os.environ.pop("JARVIS_BEDEN_ANLAMA_OYNATIR", None)
        check("uzan: geri alma anahtarı açıkken poz otoriteye 'self' kaynağıyla iletildi", ("lying_side", "self") in poses, str(poses))
        check("uzan (geri alma): sonuç eskisi gibi uygulandı", r_uzan.get("ok") is not False and r_uzan.get("tutma"), str(r_uzan))
        from core.turn import interruption
        from core.understanding import schema
        for h in rapport.open_holds():
            if h["tur"] == "tutma":
                rapport.drop_hold(h["id"], "test", answers_him=True, tainted=False)
        applied = interruption.apply_changes(schema.Anlam(kime="lucy", anlam="x", guven=0.9, durum_degisikligi=(D("otur"),)),
                                             "otur şuraya")
        check("varsayılanda otur 'uygulandı' sayılmaz (tek başına bir cevap turu açılır)", applied == [], str(applied))
        poses.clear()
        for h in rapport.open_holds():
            if h["tur"] == "tutma":
                rapport.drop_hold(h["id"], "test", answers_him=True, tainted=False)
        sc.apply_change(D("uzan"), "yan yat ve öyle kal")
        check("uzan: yeniden varsayılan, poz isteği yok", not poses, str(poses))
        # 2026-12-12: his body request is a hold with his words; no mode flag, no pose lock, no rule.
        check("uzan: gezinme kapalı DEĞİL, kilit ve kural yok",
              sm.can("roam") is True and not st["pose_locked"] and not st["rule"]["text"], str(st["rule"]))
        held = [h for h in rapport.open_holds() if h["tur"] == "tutma"]
        check("uzan: Eray'ın sözüyle bir tutma yazıldı", len(held) == 1 and "yan yat ve öyle kal" in held[0]["soz"]
              and held[0]["yazan"] == "eray_sozu" and held[0]["kanal"], str(held))

        sc.apply_change(D("kurallari_kaldir"), "serbestsin artık")
        check("kurallar kalkar", sm.can("screen_comment") and sm.can("roam") and sm.can("proactive"))
        check("kurallar kalkınca ayakta", sm.get()["pose"] == "standing")
        check("kurallar kalkınca duruş otoritesine 'ayakta' iletilir", poses and poses[-1][0] == "standing", str(poses))
        check("kurallar kalkınca Eray'ın tuttukları biter", not [h for h in rapport.open_holds() if h["tur"] == "tutma"])

        sc.apply_change(D("yerinde_dur"), "yerinde dur")
        check("yerinde dur → gezinme kapanmaz (bir tutma yazılır, karar onun)", sm.can("roam") is True
              and any("yerinde dur" in h["soz"] for h in rapport.open_holds()))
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
