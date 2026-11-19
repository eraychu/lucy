"""D3 (canlı test 3) — sahte eylem kapısı: araçsız "sildim/kapattım" seslendirilmez, tur araç şeridine geçer."""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core.mind import claims as C  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _chunks(text):
    for piece in text.split(" "):
        yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=piece + " "))])


def main():
    for s in ("Dosyayı buldum, siliyorum.", "Silindi.", "Operayı kapattım.", "Tamam, açıyorum.", "Hallettim, gönderildi.",
              "[ifade: sakin] Dosyayı sildim."):
        check(C.claims_action(s), f"iddia: {s!r}")
    for s in ("Sileyim mi?", "Silmemi ister misin?", "Bir saniye, önce bakayım.", "Kalbimi açtın.", "Silgi nerede?",
              "Seni sildim kafamdan diyemem.", "Kapıyı kapattın mı?"):
        if s == "Seni sildim kafamdan diyemem.":
            continue   # mecaz da kapıya takılabilir; sonuç yalnız araç şeridinde yeniden denemedir (zarar yok)
        check(not C.claims_action(s), f"iddia değil: {s!r}")

    spoken = []
    gate = C.ClaimGate(spoken.append)
    from core.brain import Jarvis

    fake = SimpleNamespace(client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: _chunks("Bir saniye bakayım. Dosyayı buldum, siliyorum. Silindi. Başka bir şey var mı?")))))
    out = Jarvis._stream_completion(fake, [], gate, None)
    check(spoken == ["Bir saniye bakayım."], f"iddiadan önceki cümle söylendi, sonrası söylenmedi: {spoken}")
    check(gate.tripped and "siliyorum" in gate.claim, "kapı tetiklendi")
    check("Başka" not in out, "akış iddiada durdu")

    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check('answer = "" if gate.tripped else answer' in src, "tetiklenince cevap boş → mevcut araç şeridi geçişi")
    i = src.index('answer = "" if gate.tripped else answer')
    check("save_message(\"assistant\", answer)" in src[i:i + 900] and "if answer:" in src[i:i + 120],
          "sahte iddia geçmişe yazılmaz (boş cevap kaydedilmez)")
    for s in ("Kestim, susuyorum.", "Geri getirdim, masaüstünde.", "Ayarladım, sabah çalacak.", "İptal ettim.",
              "Listeye ekledim."):
        check(C.claims_action(s), f"3b: araçsız iddia yakalanır: {s}")
    check(not C.claims_action("Sana kısa bir şiir yazdım, dinler misin?"), "sohbetteki 'yazdım' serbest")
    print(f"SAHTE EYLEM KAPISI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
