"""A1 — onay bir KONUŞMADIR (ADR-043; docs/PLAN_ANLAYAN_LUCY_2026-11-19.md §6A).

Kök neden (2026-11-19 20:42:59): Eray "Ne için lazım onay?" dedi; kelime ayrıştırıcısı bunu ONAY saydı ve fare tıklama
PowerShell'i gerçekten çalıştı. Yeni akış: sor → dinle → ANLA → iş yalnız KANITLA yapılır; soru → Lucy açıklar ve yeniden
sorar; değişiklik/koşul → iş yapılmaz, Eray'ın sözü ve anlamı araç sonucuna gider (model planı değiştirir); anlaşılmazsa
→ iş yapılmaz. Soru metni insan dilinde (ham kod, "Start-Sleep" = "program başlat" yok).
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

import config.settings  # noqa: E402,F401 — .env'i yükler; anahtarlar SONRA temizlenir (CT1 B6: soru modelden, ağ yok)

for _k in [k for k in os.environ if k.endswith("_API_KEY") or k.endswith("_API_KEYS")]:
    os.environ.pop(_k, None)

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


CLICK_CMD = ("Add-Type -MemberDefinition '[DllImport(\"user32.dll\")] public static extern bool SetCursorPos(int X, int Y); "
             "[DllImport(\"user32.dll\")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, "
             "int dwExtraInfo);' -Name U2 -Namespace W; [W.U2]::SetCursorPos(1470,21); Start-Sleep -Milliseconds 250; "
             "[W.U2]::mouse_event(0x0002,0,0,0,0); [W.U2]::mouse_event(0x0004,0,0,0,0); Start-Sleep -Milliseconds 700; 'ok'")


class _Speaker:
    def __init__(self):
        self.said = []

    def speak(self, text, block=False, interrupt=False):
        self.said.append(text)
        return True


class _Listener:
    def __init__(self, replies):
        self.replies = list(replies)

    def listen_once(self, **_kw):
        return self.replies.pop(0) if self.replies else None


def _understand_by(table):
    """Sahte anlama: söz → (izin_alintisi, istenen_degisiklik, sorusu, anlam). Kaliteyi değil akışı sınar."""
    from core.understanding import schema as S

    def _fn(text, source="voice", pending=None, context=None):
        if text not in table:
            return None
        izin, degisiklik, soru, anlam = table[text]
        qid = pending[0].id if pending else "Q?"
        return S.parse(json.dumps({"kime": "lucy", "anlam": anlam, "guven": 0.9, "bekleyen_sorular": [
            {"soru_id": qid, "ilgili": True, "eray_ne_diyor": anlam, "izin_alintisi": izin, "istenen_degisiklik": degisiklik,
             "sorusu": soru}]}, ensure_ascii=False))
    return _fn


def describe_in_human_words():
    from mind import approval as A

    # CT1 B6: soru Lucy'nin kendi sözü (modelden); işin insan dilindeki hali (modele giden olay + yedek) `describe`.
    q = A.describe("run_powershell", {"command": CLICK_CMD})
    check("tıklayacağım" in q and "fare" in q, f"fare tıklaması insan diliyle söylenir: {q}")
    check("DllImport" not in q and "user32" not in q and "başlatacağım" not in q,
          f"ham kod okunmaz, Start-Sleep 'program başlat' sayılmaz: {q}")
    q2 = A.describe("run_powershell", {"command": "Remove-Item C:/x.txt"})
    check("KALICI" in q2 and "x.txt" in q2 and "Remove-Item" not in q2, f"eski güvence korunur: {q2}")
    q3 = A.describe("run_powershell", {"command": 'Remove-Item "C:\\\\Users\\\\E\\\\Desktop\\\\Yeni Metin Belgesi (2).txt"'})
    check("Yeni Metin Belgesi (2).txt" in q3, f"parantezli gerçek dosya adı korunur: {q3}")
    check(A.why("run_powershell", {"command": CLICK_CMD}), "neden onay istendiği açıklanabilir")


def converse_flow():
    from mind import approval as A
    from core.mind import pending as P

    P.reset_for_tests()
    table = {
        "Ne için lazım onay?": ("", "", "Ne için lazım onay?", "neden onay gerektiğini soruyor"),
        "Tamam, onay veriyorum.": ("onay veriyorum", "", "", "izin veriyor"),
        "evet ama önce yandakini kapat": ("", "önce yandaki sekmeyi kapat", "", "başka sekmeyi istiyor"),
        "onay vermiyorum": ("", "", "", "izin vermiyor"),
    }
    explained = []

    def explain(ctx):
        explained.append(ctx)
        return "Sekmeyi kapatmak için ekrana tıklamam lazım, PowerShell'le yaptığım için soruyorum. Yapayım mı?"

    sp, li = _Speaker(), _Listener(["Ne için lazım onay?", "Tamam, onay veriyorum."])
    res = A.converse(sp, li, "run_powershell", {"command": CLICK_CMD}, request="ilk açılan videoyu kapat",
                     understand_fn=_understand_by(table), explain_fn=explain, verify_fn=lambda s, q: True)
    check(not explained or "Ne için lazım onay?" in json.dumps(explained, ensure_ascii=False),
          "Lucy açıklarken Eray'ın sorusunu bilir")
    check(len(explained) == 1 and any("Yapayım mı" in s for s in sp.said), "soruya açıklama + yeniden sorma")
    check(bool(res) and "onay veriyorum" in res.note, f"ancak kanıtlı izinden sonra iş yapılır: {res.note}")
    check(P.get_open() == [], "soru kapanır")

    sp, li = _Speaker(), _Listener(["Ne için lazım onay?", None])
    res = A.converse(sp, li, "run_powershell", {"command": CLICK_CMD}, understand_fn=_understand_by(table),
                     explain_fn=explain, verify_fn=lambda s, q: True)
    check(not res, "soru sorup sonra susan Eray için iş YAPILMAZ (eski hata: soru = onay)")

    sp, li = _Speaker(), _Listener(["evet ama önce yandakini kapat"])
    res = A.converse(sp, li, "run_powershell", {"command": CLICK_CMD}, understand_fn=_understand_by(table),
                     explain_fn=explain, verify_fn=lambda s, q: True)
    check(not res and "yandaki" in res.note and "evet ama önce yandakini kapat" in res.note,
          f"değişiklik isteği yapılmaz; söz ve anlam modele gider (plan değişir): {res.note}")

    sp, li = _Speaker(), _Listener(["onay vermiyorum"])
    check(not A.converse(sp, li, "run_powershell", {"command": CLICK_CMD}, understand_fn=_understand_by(table),
                         explain_fn=explain, verify_fn=lambda s, q: True), "'onay vermiyorum' → yapılmaz")

    sp, li = _Speaker(), _Listener(["hıh"])
    res = A.converse(sp, li, "run_powershell", {"command": CLICK_CMD}, understand_fn=_understand_by(table),
                     explain_fn=explain, verify_fn=lambda s, q: True)
    check(not res and "anla" in res.note, f"anlaşılamayan cevapta iş yapılmaz (kelime yedeği yok): {res.note}")

    sp, li = _Speaker(), _Listener(["Ne için lazım onay?"] * 10)
    res = A.converse(sp, li, "run_powershell", {"command": CLICK_CMD}, understand_fn=_understand_by(table),
                     explain_fn=explain, verify_fn=lambda s, q: True)
    check(not res and len(sp.said) <= 5, "sonsuz soru-cevap döngüsü olmaz (kaçak döngü sınırı)")

    # Ölçümde gerçek model bir koşuda "dur"u İZİN saydı → bağımsız onay denetçisi (vizyon §15) anlaşmazsa iş YAPILMAZ.
    table2 = dict(table, dur=("dur", "", "", "izin veriyor (yanlış anlama)"))
    explained.clear()
    sp, li = _Speaker(), _Listener(["dur", None])
    res = A.converse(sp, li, "run_powershell", {"command": CLICK_CMD}, understand_fn=_understand_by(table2),
                     explain_fn=explain, verify_fn=lambda söz, q: False)
    check(not res and explained, "anlama 'izin' dese de denetçi onaylamazsa iş yapılmaz, Lucy yeniden sorar")
    sp, li = _Speaker(), _Listener(["Tamam, onay veriyorum."])
    seen = []
    res = A.converse(sp, li, "run_powershell", {"command": CLICK_CMD}, understand_fn=_understand_by(table),
                     explain_fn=explain, verify_fn=lambda söz, q: seen.append(söz) or True)
    check(bool(res) and seen == ["Tamam, onay veriyorum."], "izin, denetçinin de onayıyla verilir")
    P.reset_for_tests()


def result_reaches_model():
    from mind import approval as A

    r = A.ApprovalResult(False, "Eray'ın sözü: «önce yandakini kapat»")
    check(not r and bool(A.ApprovalResult(True, "x")), "sonuç bool gibi davranır (eski kodla uyumlu)")
    src = (ROOT / "core" / "brain_exec.py").read_text(encoding="utf-8")
    check('getattr(approved, "note"' in src, "ret metni Eray'ın sözünü/anlamını modele taşır")
    dl = "".join((ROOT / "mind" / f).read_text(encoding="utf-8")   # Task 0: döngü + ayrıştırılan yardımcıları
                 for f in ("dialog_loop.py", "turn_control.py", "bg_events.py", "console_io.py"))
    check(dl.count("approval.converse(") >= 2 and "approval.parse(" not in dl,
          "sesli ve arka plan onayı aynı konuşmadan geçer; kelime ayrıştırıcısı kalmadı")
    check(not hasattr(A, "parse"), "kelime ayrıştırıcısı kaldırıldı")


def main():
    describe_in_human_words()
    converse_flow()
    result_reaches_model()
    print(f"ONAY KONUSMASI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
