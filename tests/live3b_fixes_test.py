"""Canlı test 3b (2026-11-19) düzeltmeleri — kök nedenler loglardan bulundu.

E1 Ctrl+C: terminalden kopyalarken Lucy kapanıyordu (iki kez) → tek basış kapatmaz.
E7 Ses: söz kesme Fish'i 60 sn kapatıyordu → sonraki cevap anahtarsız yedeğe düşüp sessiz kalıyordu.
E9 Router: Groq gpt-oss 80 belirteçte JSON'u yarım bırakıyordu (400) → düşünme düşük, sınır 400.
Diğer düzeltmeler (onay sorusu, anlatım otoritesi, geri getirme, çoklu monitör, pano) bu dosyaya eklendikçe büyür.
"""
import os
import sys
import tempfile
import threading
from pathlib import Path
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


def ctrl_c():
    from core import lifecycle

    quits = []
    with patch.object(lifecycle, "request_quit", lambda reason="": quits.append(reason)):
        lifecycle._LAST_INTERRUPT[0] = 0.0
        check(lifecycle.on_interrupt(now=1000.0) is False and not quits, "tek Ctrl+C kapatmaz (kopyalama)")
        check(lifecycle.on_interrupt(now=1010.0) is False and not quits, "10 sn sonra ikinci basış yine ilk sayılır")
        check(lifecycle.on_interrupt(now=1011.5) is True and quits, "3 sn içinde ikinci basış kapatır")
    src = (ROOT / "run_jarvis3d.py").read_text(encoding="utf-8")
    check("on_interrupt" in src and 'request_quit("Ctrl+C")' not in src, "masaüstü uygulaması yeni işleyiciyi kullanır")


def fish_not_disabled_on_barge_in():
    from voice import speaker as S

    cls =next(c for c in vars(S).values() if isinstance(c, type) and hasattr(c, "_try_fish"))
    sp = cls.__new__(cls)
    sp._fish_block_until = 0.0
    stop = threading.Event()
    stop.set()
    with patch("tools.fish_voice.available", return_value=True), \
         patch("tools.fish_voice.synthesize", return_value=None):
        check(sp._try_fish("merhaba", stop) is None, "kesilen sentez None")
    check(sp._fish_block_until == 0.0, "söz kesme Fish'i devre dışı BIRAKMAZ")
    with patch("tools.fish_voice.available", return_value=True), \
         patch("tools.fish_voice.synthesize", return_value=None):
        sp._try_fish("merhaba", threading.Event())
    check(sp._fish_block_until > 0, "gerçek Fish arızası yine kısa süre devre dışı bırakır")


def router_request():
    src = (ROOT / "core" / "router.py").read_text(encoding="utf-8")
    check('"reasoning_effort": "low"' in src and "max_tokens=400" in src, "Groq yönlendirici düşünmeyi kısar, JSON yarım kalmaz")


def approval_in_human_words():
    from mind import approval as A

    rm = A.question("run_powershell", {"command": 'Remove-Item "C:\\Users\\E\\OneDrive\\Desktop\\Yeni Metin Belgesi (2).txt" '
                                                  '-Force; Test-Path "C:\\Users\\E\\OneDrive\\Desktop\\Yeni Metin Belgesi (2).txt"'})
    check("Yeni Metin Belgesi (2).txt" in rm and "KALICI" in rm and "geri alınamaz" in rm, f"kalıcı silme sorusu: {rm}")
    check(not any(x in rm for x in ("Remove-Item", "Test-Path", "C:\\", "OneDrive", "-Force", "run_powershell")),
          "ham komut/tam yol sesli okunmaz")
    com = A.question("run_powershell", {"command": "$shell = New-Object -ComObject Shell.Application; $rb = $shell."
                                                   "Namespace(10); $rb.Items() | Select-Object -First 15"})
    check("Geri Dönüşüm Kutusu" in com and "$" not in com and "ComObject" not in com, f"COM komutu okunmaz: {com}")
    check("bir PowerShell komutu" in A.question("run_powershell", {"command": "Get-Date"}), "bilinmeyen komut: genel etki")
    check("'a.py'" in A.question("write_file", {"path": "C:\\Users\\X\\Desktop\\a.py"}), "dosya yolu yerine yalnız ad")


def no_premature_done():
    from core import live_voice as L

    for bad in ("İşlem tamam... sorunsuz ilerliyor, merak etme.", "Hallettim bile.", "Sildim, gitti."):
        check(L.claims_done(bad), f"erken 'bitti' yakalanır: {bad}")
    check(not L.claims_done("Tamam, başlıyorum."), "başlama sözü serbest")
    with patch.object(L, "_call_single", return_value="İşlem tamam... sorunsuz ilerliyor, merak etme."):
        check(L.generate_live_reaction("onay verdi", fallback="Tamam, yapıyorum.", forbid_done=True) == "",
              "onaydan sonra uydurma söylenmez; hazır cümle de yok (sus)")
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("forbid_done=True" in src and "devam ediyorsun.\", \"Tamam, yapıyorum.\"" not in src,
          "sesli onay yolu yeni bağlamı kullanır")


def restore_tool():
    from core import brain_policy, tool_policy
    from core.brain_tools import BUILTIN_TOOL_DEFINITIONS as TOOL_DEFINITIONS
    from tools import local as L

    def fake(stdout):
        return type("R", (), {"stdout": stdout, "stderr": ""})()

    with patch.object(L.subprocess, "run", return_value=fake("YOK::selam.txt | not.md")):
        r = L.restore_file("api.txt")
        check(r.startswith("BULUNAMADI") and "selam.txt" in r and "Eray'a sor" in r, f"yok: {r}")
    with patch.object(L.subprocess, "run", return_value=fake("COK::api.txt (C:\\A) | api.txt (C:\\B)")):
        check(L.restore_file("api").startswith("DOĞRULANAMADI") , "birden fazla eşleşmede tahmin yok")
    with patch.object(L.subprocess, "run", return_value=fake("TAMAM::C:\\Users\\E\\Desktop\\api.txt::True")) as run:
        r = L.restore_file("C:\\Users\\E\\Desktop\\api.txt")
        check(r.startswith("GERİ GETİRİLDİ (doğrulandı)"), f"geri getirildi: {r}")
        check(run.call_args.kwargs["env"]["LUCY_RESTORE_NAME"] == "api.txt", "yalnız ad; ad komuta gömülmez")
    with patch.object(L.subprocess, "run", return_value=fake("TAMAM::C:\\x\\api.txt::False")):
        check(L.restore_file("api.txt").startswith("DOĞRULANAMADI"), "dönmediyse 'getirdim' denmez")
    check(any(d["function"]["name"] == "restore_file" for d in TOOL_DEFINITIONS), "şema kayıtlı")
    check("restore_file" in brain_policy.AUTONOMOUS_TOOLS, "geri getirme onaysız (R1)")
    a = tool_policy.advice("geri getirir misin onu?")
    check(a and a["rule"] == "restore_file" and "restore_file" in a["tools"], f"geri getir kuralı: {a and a['rule']}")
    check(tool_policy.advice("masaüstündeki api.txt'yi siler misin")["rule"] == "delete_file", "silme kuralı bozulmadı")


def main():
    ctrl_c()
    fish_not_disabled_on_barge_in()
    router_request()
    approval_in_human_words()
    no_premature_done()
    restore_tool()
    print(f"CANLI TEST 3B DUZELTMELERI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
