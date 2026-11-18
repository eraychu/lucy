"""D4 (canlı test 3) — görev ve söz defteri: Lucy sorduğu işi unutmaz, netleştirme cevabı işin devamıdır."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="commit_"))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))

from core.mind import commitments as C  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    C.reset_for_tests(str(TMP / "commitments.json"))
    t0 = 1000.0
    goal = "Lucy, masaüstündeki T-dosis'i siler misin?"
    it = C.on_turn_done(goal, "Masaüstünde T-dosis yok; vücut geliştirme.txt mi demek istedin?", ["empty"],
                        lane="tool", now=t0)
    check(it and it["status"] == "netleştirme bekliyor", f"soru sordu → netleştirme bekliyor: {it}")
    check(C.is_followup("vücut geliştirme txt dosyası, masaüstünde", now=t0 + 20), "kısa cevap işin devamı")
    check(not C.is_followup("boşver gerek yok", now=t0 + 20), "vazgeçme devam sayılmaz")
    check(not C.is_followup("x", now=t0 + C.FOLLOWUP_SEC + 5), "süre dolunca devam sayılmaz")

    from core.turn import plan_turn

    C.reset_for_tests(str(TMP / "c2.json"))
    import time as _t
    now = _t.time()
    C.on_turn_done(goal, "Hangisi, vücutgeliştirme.txt mi?", ["empty"], lane="tool", now=now)
    p = plan_turn("evet o, masaüstünde", route_info={"intent": None, "needs_tools": False, "query": ""},
                  route_fn=lambda m, h: (_ for _ in ()).throw(AssertionError("router yok")))
    check(p.lane == "tool" and any("açık işin devamı" in n for n in p.notes), f"verilen sohbet rotası bile ezilir: {p}")
    check("siler misin" in p.route_info["query"] and "masaüstünde" in p.route_info["query"], "hedef korunur")

    done = C.on_turn_done("x", "Sildim, geri dönüşüm kutusunda.", ["ok"], lane="tool", continuing=True, now=now + 30)
    check(done["status"] == "yapıldı" and done["goal"] == goal[:160], "devam turunda AYNI iş güncellenir ve kapanır")
    check(C.pending(now + 31) is None, "açık iş kalmadı")
    line = C.prompt_line(now + 40)
    check("yapıldı" in line and "doğrulandı" in line, f"bilinç satırı: {line}")

    C.on_turn_done("Operayı kapat", "Opera kapanmadı, hâlâ açık.", ["unverified"], lane="tool", now=now + 50)
    check(C.pending(now + 51)["status"] == "başarısız", "başarısız iş unutulmaz")
    C.note_user("boşver kalsın", now=now + 60)
    check(C.pending(now + 61) is None, "Eray vazgeçti → kapandı")
    check(C.on_turn_done("selam", "Selam!", [], lane="chat", now=now) is None, "sohbet turu iş açmaz")

    C.reset_for_tests(str(TMP / "c3.json"))
    C.on_turn_done("rapor", "Bakıyorum, bulunca söylerim.", [], lane="tool", now=now)
    check(C.pending(now + 1)["status"] == "açık", "verilen söz açık iş olur")
    C2 = (ROOT / "core" / "nervous_system" / "consciousness.py").read_text(encoding="utf-8")
    check("commitments.prompt_line()" in C2, "açık işler bilinç bloğunda")
    print(f"GOREV DEFTERI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
