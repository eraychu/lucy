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
    # ADR-043 A3c: Lucy'nin sorusu Bekleyen Sorular'a açılır; cevap olup olmadığını ANLAMA söyler (eskiden kısa olması
    # ve vazgeçme kelime kalıbı yeterliydi). Ayrıntılı akış: tests/understanding_a3c_test.py.
    from core.mind import pending as P
    check(it.get("soru_id") and P.get(it["soru_id"]).kind == "netlestirme", "netleştirme sorusu Bekleyen Sorular'da")

    import json as _json
    import threading as _th
    from core.turn import plan_turn
    from core.understanding.schema import parse

    C.reset_for_tests(str(TMP / "c2.json"))
    P.reset_for_tests()
    import time as _t
    now = _t.time()
    it = C.on_turn_done(goal, "Hangisi, vücutgeliştirme.txt mi?", ["empty"], lane="tool", now=now)
    a = parse(_json.dumps({"kime": "lucy", "anlam": "Eray hangi dosya olduğunu söylüyor", "guven": 0.9,
                           "bekleyen_sorular": [{"soru_id": it["soru_id"], "ilgili": True, "eray_ne_diyor": "evet o, masaüstünde"}]},
                          ensure_ascii=False))
    ev = _th.Event()
    ev.set()
    p = plan_turn("evet o, masaüstünde", anlam_box={"ev": ev, "anlam": a},
                  route_fn=lambda m, h: (_ for _ in ()).throw(AssertionError("router yok")))
    check(p.lane == "tool" and any("açık işin devamı" in n for n in p.notes), f"cevap işin devamı: {p}")
    check("siler misin" in p.route_info["query"] and "masaüstünde" in p.route_info["query"], "hedef korunur")

    # Tur 7: devam turu asıl işin kimliğini plandan taşır (tur başında `begin`), sonuç tur kimliğiyle o işe yazılır.
    check(p.capability.job_id == it["id"], f"devam planı işin kimliğini taşır: {p.capability}")
    C.begin("evet o, masaüstünde", task_id="tur-devam", job_id=p.capability.job_id, now=now + 20)
    done = C.on_turn_done("x", "Sildim, geri dönüşüm kutusunda.", ["ok"], task_id="tur-devam", now=now + 30)
    check(done["status"] == "yapıldı" and done["goal"] == goal[:160], "devam turunda AYNI iş güncellenir ve kapanır")
    check(len(C._ITEMS) == 1, "devam turu yeni iş açmaz")
    check(C.pending(now + 31) is None, "açık iş kalmadı")
    line = C.prompt_line(now + 40)
    check("yapıldı" in line and "doğrulandı" in line, f"bilinç satırı: {line}")

    C.on_turn_done("Operayı kapat", "Opera kapanmadı, hâlâ açık.", ["unverified"], lane="tool", now=now + 50)
    check(C.pending(now + 51)["status"] == "başarısız", "başarısız iş unutulmaz")
    C.cancel_latest(now=now + 60)   # Anlama `vazgec` değişikliği bunu çağırır (soul/self_control.apply_change)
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
