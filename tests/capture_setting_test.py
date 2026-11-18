"""`omni.hide_self_from_capture`: Eray ekran görüntüsü alabilsin diye Lucy'nin pencere gizlemesi kapatılabilir."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))


def main():
    from body import pet_windows as pw
    from core import config

    calls = []
    with patch.object(pw, "exclude_from_capture", lambda h: calls.append(h) or True):
        pw._AFFINITY_DONE.clear()
        with patch.object(config, "get", lambda k: False if k == "omni.hide_self_from_capture" else None):
            pw.set_own_hwnds({101, 102})
        assert calls == [], f"kapalıyken gizlenmemeli: {calls}"
        assert pw.get_own_hwnds() == {101, 102}, "kendi pencereleri yine bilinir (Omni maskesi için)"
        with patch.object(config, "get", lambda k: True if k == "omni.hide_self_from_capture" else None):
            pw.set_own_hwnds({101})
        assert calls == [101], f"açıkken gizlenmeli: {calls}"
    assert config.SETTINGS["omni.hide_self_from_capture"].default is True, "varsayılan davranış değişmedi"
    pw.set_own_hwnds(set())
    print("CAPTURE AYARI TESTI GECTI (4 kontrol)")


if __name__ == "__main__":
    main()
