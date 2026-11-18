"""D5 (canlı test 3) — dürüst görme, sürekli anlatım, "GTA videosu oyun değil".

Lucy GTA6 videosunda yalnız başlığı biliyordu; "ne oluyor" sorusuna "araba çalıyorlar" diye uydurdu.
"devamlı anlat" kalıcı talimat sayılmadı. Başlıkta "GTA" geçtiği için Eray oyunda sanıldı.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="honest_watch_"))
os.environ["JARVIS_ACTIVITY_FILE"] = str(TMP / "activity.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    from core import activity
    from core.activity.feeders import media as M
    from core.mind import initiative as I
    from core.turn import plan_turn

    t = "GTA 6 Trailer 3 - YouTube - Opera"
    check(I.classify(t, 0.0, 0.05, False, 1e9) == "izliyor", "YouTube'daki GTA videosu izliyor (oyun değil)")
    check(I.classify("Grand Theft Auto V", 0.0, 0.05, True, 1e9) == "oyun", "gerçek oyun yine oyun")

    activity.reset_for_tests(str(TMP / "activity.json"))
    M.reset_for_tests()
    no_router = lambda m, h: (_ for _ in ()).throw(AssertionError("router yok"))  # noqa: E731
    p = plan_turn("Ne oluyor videoda?", route_fn=no_router)
    check(p.is_chat or p.lane != "tool" or "izlerken" not in " ".join(p.notes), "izleme yokken özel yol yok")
    check(M.knowledge_line() == "", "izleme yokken bilgi satırı yok")

    check(M.observe(0.05, t, now=10.0) == "started", "izleme başladı")
    with patch("tools.video.is_listening", lambda: False):
        line = M.knowledge_line()
    check("YALNIZ başlık" in line and "UYDURMA" in line and "GTA 6" in line, f"dürüst bilgi satırı: {line}")
    p = plan_turn("Ne oluyor videoda?", route_info={"intent": None, "needs_tools": False, "query": ""},
                  route_fn=no_router)
    check(p.lane == "tool" and any("ekrana bak" in n for n in p.notes), f"izlerken içerik sorusu → bak: {p.notes}")
    p = plan_turn("Tamam anlat o zaman, adamların ne yaptığını devamlı anlat", route_fn=no_router)
    check(p.lane == "tool" and any("sürekli anlatım" in n for n in p.notes), f"devamlı anlat → anlatım: {p.notes}")

    from core import tool_policy as TP

    a = TP.advice("adamların ne yaptığını devamlı anlat")
    check(a and a["rule"] == "narrate" and "start_video_commentary" in (a["tools"] or set()), f"anlatım kuralı: {a}")
    from tools import video as V

    with patch.object(V, "start_listening", lambda *a, **k: "ok"):
        pay = V.build_commentary_payload("", narrate=True)
    check("SÜREKLİ ANLAT" in pay and "uydurma YOK" in pay, "anlatım istemi kanıta bağlı")
    src = (ROOT / "core" / "brain_exec.py").read_text(encoding="utf-8")
    # Canlı test 3b: anlatım ~40 sn → ~20 sn (varsayılan 0.35 dk, alt sınır 0.3 dk), 3 sn içinde başlar.
    check("delay = 3.0 if narrate else 60.0" in src and "0.3 if narrate else 1.0" in src and "0.35 if narrate" in src,
          "anlatım hemen ve sık")
    cons = (ROOT / "core" / "nervous_system" / "consciousness.py").read_text(encoding="utf-8")
    check("_media.knowledge_line()" in cons, "bilinç bloğunda içerik bilgisi")
    print(f"DURUST GORME TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
