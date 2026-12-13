"""Lucy (Jarvis) başlatıcı: `python main.py [--text] [--doctor]`.

Sohbet döngüleri `mind/dialog_loop.py`'de (Faz 1 / B.4). Masaüstü penceresi `run_jarvis3d.py`
bu modülün `main()`'ini beyin süpervizörü altında çağırır (`core.lifecycle.supervise`).
"""
import warnings
warnings.filterwarnings("ignore")
import os
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from core.brain import Jarvis  # noqa: E402
from core.jarvis_log import swallowed as _swallowed  # noqa: E402
from mind.dialog_loop import run_text_mode, run_voice_mode  # noqa: E402
# Geriye uyumluluk: eski `main._awaiting_answer` / `main._drain_bg_events` içe aktarmaları çalışsın.
from mind.dialog_loop import _awaiting_answer  # noqa: E402,F401
from mind.bg_events import _drain_bg_events  # noqa: E402,F401


def main():
    import sys
    # --doctor: Jarvis'i başlatmadan kurulum raporu (setup_logging'den ÖNCE, çıktı konsola gitsin).
    if "--doctor" in sys.argv:
        from tools.doctor import main as _doctor_main
        raise SystemExit(_doctor_main())
    from core import data_isolation
    data_isolation.refuse_unisolated_start()   # dev API without an isolated data root -> refuse (stability #4)
    from core.jarvis_log import setup_logging
    setup_logging("main")
    print("\n================================")
    print("        LUCY ONLINE (v3.0)")
    print("================================")
    try:   # start-up stage stamps (core/self_knowledge.phase): measurement only
        from core import self_knowledge
        self_knowledge.phase("beyin")
    except Exception:  # noqa: BLE001 - a stamp never stops a start
        _swallowed()

    mode = "voice"
    if "--text" in sys.argv or "-t" in sys.argv:
        mode = "text"
    elif "--turn-voice" in sys.argv or "--tv" in sys.argv:
        print("[UYARI] Turn-based sesli mod kaldırıldı; normal sesli mod açılıyor.")

    jarvis = Jarvis()
    try:   # splits the "beyin" -> "zihin" gap so a slow Jarvis() (DB, clients, tools) is told from the module load
        from core import self_knowledge
        self_knowledge.phase("jarvis")
    except Exception:  # noqa: BLE001
        _swallowed()
    from core import narration
    narration.bind(jarvis)   # anlatım otoritesi: "anlatma/sus" modele bırakılmadan durdurur (canlı test 3b)
    narration.clear_leftovers()   # anlatım oturum ömürlü: önceki oturumdan kalan 42 sn'lik iş sürmesin (Dilim 0)
    from core import understanding
    understanding.bind(jarvis)    # Anlama çekirdeği bu oturumun konuşmasını bağlam olarak görsün (ADR-043)
    from core.presence import absence
    absence.activate()   # S4.4: yeniden başlatmadan sonra da söylenen önemli işaretlensin (test süreçleri kapalı kalır)
    from core import lifecycle, modules
    modules.load_builtin()  # olay abonelikleri (iç ses, izleme, etkileşim tepkisi)
    # Pencere kapanınca (daemon thread öldürülmeden önce) aynı temizlik çalışsın.
    lifecycle.register("modules", modules.shutdown_all)
    try:
        from core import self_knowledge
        self_knowledge.phase("zihin")   # Jarvis(), narration, understanding, absence, load_builtin are done
    except Exception:  # noqa: BLE001
        _swallowed()
    lifecycle.register("brain", jarvis.close)
    from soul import mood
    lifecycle.register("mood", mood.flush)  # gecikmeli ruh hali yazımı kapanışta diske insin
    try:
        from memory import retention
        retention.apply_in_background()  # süresi dolan sohbet/pano kayıtları (özetlenmiş olanlar)
    except Exception:
        _swallowed()

    try:
        if mode == "text":
            run_text_mode(jarvis)
        else:
            run_voice_mode(jarvis)
    finally:
        try:
            modules.shutdown_all()  # thread'li modülleri (iç ses vb.) düzgün durdur
        except Exception:
            _swallowed()
        jarvis.close()


if __name__ == "__main__":
    main()