"""live-2 A7: "az önce ne açıldı?" araç şeridine gider (süreç halkası `recent_processes`; ADR-043, anlama kataloğu).

Ağ yok: anlama çıktısı elle kaydedilmiş JSON.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    from core.understanding import capabilities as C
    from core.understanding.schema import parse

    check("az önce ne açıldı" in C.prompt_lines(), "katalog istemi süreç geçmişi sorusunu aile tanımında taşır")
    rec = {"kime": "lucy", "anlam": "Eray bilgisayarda az önce ne açıldığını soruyor", "guven": 0.9,
           "cevap_gerekir": True, "bekleyen_sorular": [], "durum_degisikligi": [],
           "hedefler": [{"eylem": "bilgisayarda az önce ne açıldığına bak", "nesne": "süreç geçmişi",
                         "yetenek": "sistem", "guncel": True, "kisitlar": []}], "hizli_eylem": []}
    a = parse(json.dumps(rec, ensure_ascii=False))
    check(a is not None, "kayıtlı anlama çıktısı geçerli")
    plan = C.plan_for(a)
    check(plan is not None and plan.lane == "tool", f"sohbet değil araç şeridi: {plan}")
    check(plan.tools is None or "recent_processes" in plan.tools, "recent_processes erişilebilir")
    check("recent_processes" in plan.hint, f"ipucu aracı söyler: {plan.hint!r}")
    print(f"understanding_process_ring_test: {PASS} checks OK")


if __name__ == "__main__":
    main()
