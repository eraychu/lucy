"""ADR-041 S3 — araç kaydı, proje araçları, statik tarama (geçici klasörde; pencere/ağ yok)."""
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


PYGAME_LOOP = """import platform
import pygame

pieces = ["P", "N"]
pieces.remove("P")
print(platform.system())
with open("skor.txt", "w") as f:
    f.write("0")
"""


def scanning():
    from core.task_engine import scan

    check(scan.scan_python(PYGAME_LOOP) == [], f"olağan oyun kodu temiz: {scan.scan_python(PYGAME_LOOP)}")
    for code, word in (("import shutil\nshutil.rmtree('C:/')\n", "klasör silme"), ("import socket\n", "soket"),
                       ("import subprocess\nsubprocess.run(['x'])\n", "başka program"),
                       ("open('C:\\\\Windows\\\\x.txt', 'w')\n", "mutlak yol"), ("import os\nos.remove('a')\n", "silme"),
                       ("eval(input())\n", "dinamik kod")):
        hits = scan.scan_python(code)
        check(any(word in h for h in hits), f"isabet '{word}': {hits}")
    check(scan.scan_text("fetch('http://x')", "a.js") and scan.scan_text("x", "a.bat"), "JS ağ / kabuk betiği")
    check(scan.scan_python("def f(:\n") == [], "derlenmeyen kod isabet vermez (doğrulayıcı yakalar)")


def registry():
    from core.task_engine import ws_tools as T
    from core.tool_registry import REGISTRY

    check(set(T.TOOL_NAMES) <= set(REGISTRY.names("proje")), "proje araçları kayıtlı")
    defs = REGISTRY.definitions(["proje_yaz"])
    check(len(defs) == 1 and defs[0]["function"]["parameters"]["required"] == ["path", "content"], "şema")
    check(REGISTRY.risk_of("olmayan_arac", {}) == "R2", "bilinmeyen araç R2")
    check(REGISTRY.risk_of("proje_oku", {"path": "a"}) == "R0" and REGISTRY.risk_of("proje_paket_kur", {}) == "R2",
          "risk sınıfları")
    check("proje_calistir" in REGISTRY.describe(T.TOOL_NAMES), "katalog açıklaması")


def files_and_runs():
    from core.task_engine import proc
    from core.task_engine import ws_tools as T
    from core.tool_result import classify

    ws = Path(tempfile.mkdtemp(prefix="ws_tools_"))
    spawned: list = []
    ctx = SimpleNamespace(workspace=ws, cancel_event=None, on_spawn=spawned.append, untrusted=False, run_free=False)
    r = T.yaz({"path": "src/main.py", "content": "print('satranç')\n"}, ctx)
    check(r.startswith("YAZILDI (doğrulandı)") and (ws / "src" / "main.py").exists(), f"yaz + klasör: {r}")
    check("satranç" in T.oku({"path": "src/main.py"}, ctx), "oku")
    check(T.duzenle({"path": "src/main.py", "old_text": "satranç", "new_text": "dama"}, ctx).startswith("DÜZENLENDİ"),
          "düzenle")
    T.yaz({"path": "tekrar.txt", "content": "a a"}, ctx)
    check(classify(T.duzenle({"path": "tekrar.txt", "old_text": "a", "new_text": "b"}, ctx)).status == "error",
          "benzersiz olmayan düzenleme hata")
    check("src/main.py" in T.listele({}, ctx).replace("\\", "/"), "listele")
    for bad in ({"path": "..\\disari.py", "content": "x"}, {"path": "C:\\Windows\\x.py", "content": "x"}):
        check(classify(T.yaz(bad, ctx)).status == "blocked", f"klasör dışı yazma engellendi: {bad['path']}")
    check(classify(T.yaz({"path": "kur.bat", "content": "x"}, ctx)).status == "blocked", ".bat yazılmaz")
    check(classify(T.listele({}, SimpleNamespace(workspace=""))).status == "blocked", "çalışma klasörsüz araç")

    r = T.calistir({"command": ["python", "src/main.py"]}, ctx)
    check(r.startswith("TAMAM (çıkış 0)") and "dama" in r, f"çalıştır: {r[:60]}")
    T.yaz({"path": "hata.py", "content": "import sys\nsys.exit(2)\n"}, ctx)
    check(T.calistir({"file": "hata.py"}, ctx).startswith("BAŞARISIZ (çıkış 2)"), "çıkış kodu hata")
    for cmd, why in ((["python", "-m", "pip", "install", "x"], "pip"), (["cmd", "/c", "dir"], "yalnız python"),
                     (["python", "..\\..\\x.py"], "dışarıdaki betik")):
        check(classify(T.calistir({"command": cmd}, ctx)).status == "blocked", f"engellendi: {why}")
    check(T.calistir({"command": ["python", "-m", "py_compile", "src/main.py"]}, ctx).startswith("TAMAM"),
          "güvenli modül (-m py_compile) çalışır")

    check(T.run_risk({"file": "src/main.py"}, ctx) == "RUN", "temiz kod: görev başına onay sınıfı")
    check(T.run_risk({}, SimpleNamespace(**{**vars(ctx), "run_free": True})) == "R1", "G-SEC sonrası serbest")
    check(T.run_risk({}, SimpleNamespace(**{**vars(ctx), "untrusted": True})) == "R2", "dış içerik → R2")
    check(T.run_risk({"command": ["python", "-c", "import socket"]}, ctx) == "R2", "satır içi kod da taranır")
    T.yaz({"path": "temizle.py", "content": "import shutil\nshutil.rmtree('C:/Users')\n"}, ctx)
    check(T.run_risk({"file": "src/main.py"}, ctx) == "R2" and "temizle.py" in T.run_reason(ctx),
          "riskli dosya varken çalıştırma R2 ve neden söylenir")
    (ws / "temizle.py").unlink()

    T.yaz({"path": "oyun.py", "content": "import time\ntime.sleep(30)\n"}, ctx)
    r = T.calistir({"file": "oyun.py", "detached": True, "check_secs": 1}, ctx)
    check(r.startswith("ÇALIŞIYOR (doğrulandı") and spawned, f"pencereli program açık kalır: {r}")
    proc.kill_tree(spawned[-1])
    t_end = time.monotonic() + 10.0  # engineering bound: poll until the killed PID is gone
    while time.monotonic() < t_end and proc.alive(spawned[-1]):
        time.sleep(0.05)
    check(not proc.alive(spawned[-1]), "kayıtlı PID öldürülebilir")
    T.yaz({"path": "coker.py", "content": "raise SystemExit('tahta yüklenemedi')\n"}, ctx)
    r = T.calistir({"file": "coker.py", "detached": True, "check_secs": 1}, ctx)
    check(r.startswith("BAŞARISIZ (hemen kapandı"), f"hemen çöken program: {r[:80]}")
    check(T.paket_kur({"package": "pygame; del C:"}, ctx).startswith("HATA"), "geçersiz paket adı")
    with patch("shutil.which", return_value=None):
        check(T.editorde_ac({}, ctx).startswith("BULUNAMADI"), "VS Code yoksa dürüst sonuç")
    check(T.tarayicida_ac({"path": "src/main.py"}, ctx).startswith("BULUNAMADI"), "yalnız .html tarayıcıda açılır")


def main():
    scanning()
    registry()
    files_and_runs()
    print(f"GOREV MOTORU S3 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
