"""Canlı test düzeltmesi C: pencere kenarına oturma aralığı (2026-11-18).

Eskiden ayak tabanı üst kenara ±70 px yakın olmalıydı ("yalnız ayak bilekleri kenardayken oturuyor").
Artık bırakırken ayak üst kenarın 70 px üstünden pencere boyunun %45'i altına kadar kabul edilir.
"""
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
    from body import pet_windows as pw
    from body.pet_config import LEDGE_DROP_BELOW_RATIO, LEDGE_TOL

    win = pw.WindowRect(hwnd=11, title="Opera", left=200, top=400, right=1200, bottom=900)
    pet_left, pet_right, pet_h = 500, 800, 450
    below = int(pet_h * LEDGE_DROP_BELOW_RATIO)

    def pick(feet_y, **kw):
        return pw.pick_ledge([win], pet_left, pet_right, feet_y, tol=LEDGE_TOL, min_overlap=0.35, **kw)

    wide = {"tol_above": LEDGE_TOL, "tol_below": below}
    check(pick(400 + 150, **wide) is win, "ayak 150 px aşağıda (bacaklar pencere önünde) → oturur")
    check(pick(400 + below, **wide) is win, f"sınır ({below} px) → oturur")
    check(pick(400 + below + 30, **wide) is None, "kalçanın çok altı → oturmaz")
    check(pick(400 - 60, **wide) is win, "ayak 60 px yukarıda → oturur")
    check(pick(400 - 90, **wide) is None, "ayak 90 px yukarıda → oturmaz")

    # Geriye uyum: parametresiz çağrı eski simetrik ±tol davranışında kalır.
    check(pick(400 + 60) is win and pick(400 + 150) is None, "varsayılan ±70 px değişmedi")

    loc = (ROOT / "body" / "locomotion.py").read_text(encoding="utf-8")
    check("tol_below=int(self.height() * LEDGE_DROP_BELOW_RATIO)" in loc, "bırakma geniş aralığı kullanır")
    check(0.3 <= LEDGE_DROP_BELOW_RATIO <= 0.6, "oran makul")
    print(f"FIX C TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
