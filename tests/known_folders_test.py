"""D1 (canlı test 3) — gerçek bilinen klasörler + geri dönüşüm kutusuna silme.

Kök neden: Eray'ın masaüstü OneDrive'da; Lucy "masaüstü"nü eski `C:\\Users\\X\\Desktop` sanıyordu → "dosya yok".
Silme isteği de araçsız kalıp "sildim" uyduruluyordu; artık geri alınabilir, doğrulayan `delete_file` var.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"   # final wave I1: legacy (flag-off) expectations; the new path has its own tests


PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    real = Path(tempfile.mkdtemp(prefix="kf_desktop_"))
    (real / "api.txt").write_text("x", encoding="utf-8")
    (real / "apinox.txt").write_text("y", encoding="utf-8")
    from tools import known_folders as K
    from tools import local as L

    K.known_folder.cache_clear()
    with patch.dict(os.environ, {"JARVIS_KNOWN_DESKTOP": str(real)}):
        K.known_folder.cache_clear()
        check(K.known_folder("desktop") == real, "gerçek masaüstü (OneDrive yönlendirmesi taklidi)")
        check(L._resolve_path("masaüstü/api.txt") == (real / "api.txt").resolve(), "masaüstü/ad → gerçek klasör")
        check(L._resolve_path("Desktop") == real.resolve(), "Desktop → gerçek klasör")
        legacy = Path.home() / "Desktop" / "api.txt"
        if not legacy.exists():
            check(L._resolve_path(str(legacy)) == (real / "api.txt").resolve(), "eski mutlak yol gerçek klasöre eşlenir")
        check("api.txt" in L.list_dir("masaüstü"), "list_dir gerçek masaüstünü gösterir")
        check(str(real) in K.prompt_line(), "araç metnine gerçek yol girer")

        out = L.delete_file("masaüstü/ap.txt")
        check(out.startswith("BULUNAMADI") and "api.txt" in out and "sor" in out, f"bulunamazsa benzerleri + sor: {out}")

        def fake_recycle(cmd, **kw):
            Path(kw["env"]["LUCY_DEL_PATH"]).unlink()   # geri dönüşüme taşındı taklidi
            class _R:
                stdout = stderr = ""
            return _R()

        if sys.platform == "win32":
            # CT1 B8: Geri Dönüşüm Kutusu kaydı da denetlenir; gerçek kutu okunmaz (sahte: kayıt bulundu).
            with patch("subprocess.run", fake_recycle), patch.object(L, "_recycled", return_value=True):
                out = L.delete_file("masaüstü/api.txt")
            check(out.startswith("SİLİNDİ (doğrulandı") and not (real / "api.txt").exists(), out)
            with patch("subprocess.run", lambda *a, **k: type("R", (), {"stdout": "", "stderr": "erişim reddedildi"})()):
                out = L.delete_file("masaüstü/apinox.txt")
            check(out.startswith("DOĞRULANAMADI") and (real / "apinox.txt").exists(), f"silinmediyse 'sildim' yok: {out}")
    K.known_folder.cache_clear()

    from core.brain_exec import ToolExecutorMixin
    from core import tool_result, tool_policy

    check(ToolExecutorMixin()._needs_approval("delete_file", {"path": "masaüstü/a.txt"}) is False,
          "geri dönüşüme silme onaysız (R1, geri alınabilir)")
    check(ToolExecutorMixin()._needs_approval("run_powershell", {"command": "Remove-Item C:/x.txt"}) is True,
          "kalıcı silme onaylı kalır")
    check(tool_result.classify("SİLİNDİ (doğrulandı, ...): x").ok and
          tool_result.classify("DOĞRULANAMADI: x").status == "unverified" and
          tool_result.classify("BULUNAMADI: x").status == "empty", "sonuç sınıfları")
    a = tool_policy.advice("Lucy, masaüstündeki vücutgeliştirme.txt dosyasını siler misin?")
    check(a and a["rule"] == "delete_file" and "delete_file" in (a["tools"] or set()), f"silme kuralı: {a}")
    print(f"BILINEN KLASOR + SILME TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
