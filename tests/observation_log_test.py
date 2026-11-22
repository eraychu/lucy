"""C6 T0: core.observation_log + the VoiceGate `_log` hook (offline, temp dirs only)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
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


def _fresh_dir() -> Path:
    from core import data_paths

    base = data_paths._pid_dir()   # removed at exit by data_paths
    base.mkdir(parents=True, exist_ok=True)
    d = Path(tempfile.mkdtemp(prefix="obslog_", dir=base))
    os.environ["JARVIS_LOG_DIR"] = str(d)
    return d


def test_ekleme_ve_okuma() -> None:
    from core import observation_log as ol

    d = _fresh_dir()
    now = time.time()
    ol.note_say("watch", True, "", 1, now=now)
    ol.note_say("interaction:poke", False, "sessiz/boş", 2, now=now + 1)
    rows = ol.read("say")
    day = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
    check("ekleme: iki satır", len(rows) == 2, str(rows))
    check("ekleme: gün dosyası adı", (d / f"canlilik_{day}.jsonl").exists())
    r0, r1 = rows[0], rows[1]
    check("ekleme: alanlar", r0["intent"] == "watch" and r0["spoken"] is True and r0["attempts"] == 1
          and r0["kind"] == "say" and abs(r0["t"] - now) < 0.01 and r0["reactive"] is False)
    check("ekleme: interaction:* reactive", r1["reactive"] is True and r1["reason"] == "sessiz/boş")
    check("okuma: since filtresi", ol.read("say", since="2999-01-01") == [])
    check("okuma: base", len(ol.read("", base=d)) == 2)


def test_yazilamazsa_sessiz() -> None:
    from core import observation_log as ol

    d = _fresh_dir()
    blocker = d / "file_not_dir"
    blocker.write_text("x", encoding="utf-8")
    os.environ["JARVIS_LOG_DIR"] = str(blocker / "sub")   # mkdir under a file fails
    ol.note_say("watch", True, "", 1)   # an escaping error fails this test via main()
    ol.note_evaluation({"n": 1})
    check("yazılamazsa sessiz: istisna yok", True)


def test_gizlilik() -> None:
    from core import observation_log as ol

    _fresh_dir()
    ol.note_evaluation({"eval_id": "e1", "metin": "ham söz", "soz": "x", "uygulanan": 2,
                        "ogeler": [{"id": "i1", "text": "y", "Metin": "z"}], "uzun": "a" * 500})
    rows = ol.read("degerlendirme")
    blob = json.dumps(rows, ensure_ascii=False)
    check("gizlilik: tek satır", len(rows) == 1)
    check("gizlilik: metin/soz anahtarı yok", "metin" not in blob.lower() and '"soz"' not in blob
          and '"text"' not in blob, blob)
    check("gizlilik: sayı/kimlik kaldı", rows[0].get("eval_id") == "e1" and rows[0].get("uygulanan") == 2
          and rows[0]["ogeler"] == [{"id": "i1"}])
    check("gizlilik: ham dize en çok 200", len(rows[0]["uzun"]) == 200)
    # meeting → no record
    from core.mind import initiative

    with patch.object(initiative, "current_activity", lambda: "görüşme"):
        ol.note_say("watch", True, "", 1)
    check("gizlilik: görüşmede kayıt yok", ol.read("say") == [])
    from perception import omni_watch

    with patch.dict(omni_watch._state, {"paused": "uzakta"}):
        ol.note_say("watch", True, "", 1)
    check("gizlilik: Omni duraklatılmışken kayıt yok", ol.read("say") == [])
    ol.note_say("watch", False, "tekrar: aynı açılış 'Bugün hava'", 2)
    rows = ol.read("say")
    check("gizlilik: nedende söz parçası yok", len(rows) == 1 and rows[0]["reason"] == "tekrar: aynı açılış", str(rows))


def test_karar_aboneligi() -> None:
    from core import bus
    from core import observation_log as ol

    _fresh_dir()
    bus.publish(bus.YASAM_KARAR, v=1, secenek="soz:yorum", tur="soz", etkinlik="", neden="merak", kaynak="tick",
                sonuc="basladi", deneyim_id="", secim_id="abc")
    rows = ol.read("karar")
    check("karar: yasam.karar satırı", len(rows) == 1 and rows[0]["secenek"] == "soz:yorum"
          and rows[0]["sonuc"] == "basladi", str(rows))


def test_saklama() -> None:
    from core import observation_log as ol

    d = _fresh_dir()
    today = datetime.now()
    old = d / f"canlilik_{(today - timedelta(days=ol.RETENTION_DAYS + 1)).strftime('%Y-%m-%d')}.jsonl"
    keep = d / f"canlilik_{(today - timedelta(days=ol.RETENTION_DAYS - 1)).strftime('%Y-%m-%d')}.jsonl"
    other = d / "jarvis.log"
    for p in (old, keep, other):
        p.write_text("{}\n", encoding="utf-8")
    ol.note_say("watch", True, "", 1)
    check("saklama: eski gün silindi", not old.exists())
    check("saklama: yeni gün ve başka log kaldı", keep.exists() and other.exists())


def test_voice_gate_kaydi() -> None:
    from core import mind
    from core import observation_log as ol
    from core.mind import voice_gate

    _fresh_dir()
    mind.guard().clear()
    mind.remember("Kahve içmek istiyorum şimdi", "chat")
    p = [patch.object(voice_gate, "_proactive_allowed", lambda i: (True, "")),
         patch.object(voice_gate, "_claim", lambda i: "tok"),
         patch.object(voice_gate, "_floor_still_mine", lambda t: True),
         patch.object(voice_gate, "_release", lambda t, i, o: None)]
    for x in p:
        x.start()
    try:
        r_ok = voice_gate.say("watch", lambda a: "Bambaşka güzel bir cümle bu", lambda t: True)
        r_sil = voice_gate.say("watch", lambda a: "[SESSIZ]", lambda t: True)
        r_rep = voice_gate.say("watch", lambda a: "Kahve içmek istiyorum şimdi", lambda t: True)
        with patch.object(voice_gate, "_stale", lambda v: True):
            r_old = voice_gate.say("watch", lambda a: "Ekran hakkında taze bir laf", lambda t: True, screen_version=3)
        with patch.object(voice_gate, "_claim", lambda i: ""):
            r_floor = voice_gate.say("watch", lambda a: "Hiç üretilmez", lambda t: True)
    finally:
        for x in p:
            x.stop()
    check("vg: dönüş değerleri aynı",
          r_ok.spoken and r_ok.attempts == 1 and r_ok.reason == ""
          and not r_sil.spoken and r_sil.reason == "sessiz/boş" and r_sil.attempts == 1
          and not r_rep.spoken and r_rep.reason.startswith("tekrar") and r_rep.attempts == 2
          and not r_old.spoken and r_old.reason == "bayat: ekran değişti" and r_old.attempts == 1
          and not r_floor.spoken and r_floor.reason == "zemin dolu" and r_floor.attempts == 0)
    ram = voice_gate.recent_log(5)
    check("vg: RAM günlüğü aynı (metin dahil, 5 satır)", len(ram) == 5 and ram[0]["text"] == "Bambaşka güzel bir cümle bu"
          and ram[-1]["reason"] == "zemin dolu")
    rows = ol.read("say")
    check("vg: dört kalıcı satır (zemin reddi atlandı)", len(rows) == 4, str(rows))
    check("vg: nedenler VoiceGate'in", [r["reason"] for r in rows] == [r_ok.reason, r_sil.reason, r_rep.reason,
                                                                       r_old.reason])
    check("vg: attempts kalıcı", [r["attempts"] for r in rows] == [1, 1, 2, 1])
    check("vg: kalıcı satırda söz yok", all("text" not in r and "metin" not in r for r in rows)
          and "Bambaşka" not in json.dumps(rows, ensure_ascii=False))


def test_bagimsiz_calisma_gercek_logs_dokunmaz() -> None:
    env = {k: v for k, v in os.environ.items() if k not in ("JARVIS_LOG_DIR", "JARVIS_REAL_DATA")}
    code = ("import sys; sys.path.insert(0, r'%s'); from core import observation_log as ol; "
            "ol.note_say('watch', True, '', 1); print(ol.log_dir()); print(len(ol.read('say')))" % ROOT)
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60,
                         cwd=str(ROOT))
    lines = out.stdout.strip().splitlines()
    real = (ROOT / "logs").resolve()
    used = Path(lines[0]).resolve() if lines else real
    check("bağımsız: gerçek logs/ kullanılmadı", used != real and real not in used.parents, out.stdout + out.stderr)
    check("bağımsız: satır geçici dizine yazıldı", len(lines) == 2 and lines[1] == "1", out.stdout + out.stderr)


def main() -> int:
    for fn in (test_ekleme_ve_okuma, test_yazilamazsa_sessiz, test_gizlilik, test_karar_aboneligi, test_saklama,
               test_voice_gate_kaydi, test_bagimsiz_calisma_gercek_logs_dokunmaz):
        try:
            fn()
        except (AssertionError, AttributeError, ImportError, IndexError, KeyError, OSError, RuntimeError, TypeError,
                ValueError) as exc:   # report and continue with the next test
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nOBSERVATION LOG TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
