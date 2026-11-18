"""Faz F — pencere kenarında sarkan ayak kesilmesin (canlı test 2026-11-18).

Frontend modeli tuvalde LEDGE_FOOT_LIFT kadar kaldırır; Python pencereyi aynı oranda fazladan aşağı kaydırır
(kalça kenarda kalır). İki sabit ayrışırsa Lucy ya havada oturur ya ayağı kesilir → bu test bağlar.
Ayrıca diğer oturma pozlarında alt nokta önbelleklenmiş Box3 yerine kemiklerden ölçülür.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    from body import pet_config as C

    js = (ROOT / "frontend" / "js" / "avatar.js").read_text(encoding="utf-8")
    m = re.search(r"const LEDGE_FOOT_LIFT = ([0-9.]+);", js)
    check(m is not None, "avatar.js LEDGE_FOOT_LIFT tanımlı")
    check(abs(float(m.group(1)) - C.LEDGE_FOOT_LIFT) < 1e-9, f"JS {m.group(1)} = Python {C.LEDGE_FOOT_LIFT}")
    check(abs(C.LEDGE_SIT_DROP_RATIO - (C.LEDGE_SIT_BASE_RATIO + C.LEDGE_FOOT_LIFT)) < 1e-9, "kalça telafisi")
    body = js[js.index("function applyGroundSnap"):js.index("async function setPoseBase")]
    code = re.sub(r"//.*", "", body)
    check("setFromObject" not in code, "ground snap önbellekli Box3 kullanmıyor")
    check("lowestBoneY()" in body and "LEDGE_FOOT_LIFT" in body, "kemik tabanlı ölçüm + kenar payı")
    print(f"KENAR AYAK TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
