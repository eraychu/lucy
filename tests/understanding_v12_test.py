"""Y2 T2 - understanding schema v12 (ADR-043): tutum `kurcalama` + optional `Tutum.konu`.
No network; offline."""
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
BASE = {"kime": "lucy", "anlam": "Eray bir şey söylüyor", "guven": 0.9, "cevap_gerekir": True,
        "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def P(tutum):
    from core.understanding.schema import parse

    return parse(json.dumps({**BASE, "tutum": tutum}, ensure_ascii=False), is_ids=set())


def main():
    from core.understanding import schema as S

    check(S.SCHEMA_VERSION >= 12, f"schema version >= 12: {S.SCHEMA_VERSION}")
    check("kurcalama" in S.TUTUM_TURLERI, "tutum type kurcalama")
    a = P([{"tur": "kurcalama", "siddet": 0.8, "konu": "gunluk"}])
    check(a and a.surum >= 12 and a.tutum[0].konu == "gunluk" and a.tutum[0].tur == "kurcalama", "parsed with konu")
    check("kurcalama/gunluk" in a.summary(), "summary shows konu")
    check(P([{"tur": "kurcalama", "konu": "eser"}]).tutum[0].konu == "eser", "konu eser")
    check(P([{"tur": "kurcalama"}]).tutum[0].konu == "diger", "missing konu -> diger")
    check(P([{"tur": "kurcalama", "konu": "uydurma"}]).tutum[0].konu == "diger", "unknown konu -> diger")
    check(P([{"tur": "sevgi", "konu": "gunluk"}]).tutum[0].konu == "", "konu only for kurcalama")
    check(P([{"tur": "bilinmeyen"}]) is None, "unknown tutum type still rejected")
    check(P([]).tutum == (), "empty tutum ok")
    src = (ROOT / "core" / "understanding" / "__init__.py").read_text(encoding="utf-8")
    check("kurcalama=" in src and "günlüğünü okudum" in src, "prompt describes kurcalama with examples")
    from tools.understand_cases import CASES

    soz = {c["soz"]: c for c in CASES if "soz" in c}
    check("kurcalama" in soz["günlüğünü okudum"]["tutum_var"], "case: confession positive")
    check("kurcalama" in soz["klasörüne bakayım mı?"]["tutum_yok"], "case: asking is negative")
    print(f"ANLAMA V12 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
