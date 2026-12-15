"""A1 — onay bir KONUŞMADIR (ADR-043; docs/archive/plans-2026-11/PLAN_ANLAYAN_LUCY_2026-11-19.md §6A).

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
os.environ["JARVIS_RAPPORT_FILE"] = str(Path(tempfile.mkdtemp(prefix="jarvis_test_rapport_")) / "rapport.json")

import config.settings  # noqa: E402,F401 — .env'i yükler; anahtarlar SONRA temizlenir (CT1 B6: soru modelden, ağ yok)

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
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

    def speak(self, text, block=False, interrupt=False, living=True):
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
    from core.turn import tool_guard   # R14-2: brain_exec's refusal text goes through tool_guard.refusal_text
    check("_tool_guard.refusal_text(approved)" in src
          and tool_guard.refusal_text(r).startswith("Kullanıcı onay vermedi")
          and "«önce yandakini kapat»" in tool_guard.refusal_text(r),
          "ret metni Eray'ın sözünü/anlamını modele taşır")
    dl = "".join((ROOT / "mind" / f).read_text(encoding="utf-8")   # Task 0: döngü + ayrıştırılan yardımcıları
                 for f in ("dialog_loop.py", "turn_control.py", "bg_events.py", "console_io.py"))
    check(dl.count("approval.converse(") >= 2 and "approval.parse(" not in dl,
          "sesli ve arka plan onayı aynı konuşmadan geçer; kelime ayrıştırıcısı kalmadı")
    check(not hasattr(A, "parse"), "kelime ayrıştırıcısı kaldırıldı")


def legacy_fixes_t7():
    """Görev 7 — eski yolun (karar yok) CT1 devirleri: (e) gerekçe doğru, (f) zamanlanmış işin türü + tekrarı,
    (g) .NET `.Delete()` kalıcı silme, (j) bilinen klasör yol eşitliğiyle, (h) onay denetçisi istemi."""
    from mind import approval as A
    from tools.known_folders import known_folder

    desk = str(known_folder("desktop"))
    check(A.why("write_file", {"path": desk + r"\not.md"}).startswith("az önce dış bir kaynak okudum"),
          "(e) riskli olmayan .md: tek gerçek tetik (güvenilmeyen okuma) söylenir, 'riskli dosya' denmez")
    check(A.why("write_file", {"path": desk + r"\kur.bat"}) == "bu dosya çalıştırılabilir", "(b)+(e) .bat çalıştırılabilir")
    j = A.describe("schedule_job", {"title": "eşitle", "kind": "task", "repeat_minutes": 60})
    check("görev" in j and "her saat" in j and "eşitle" in j, f"(f) görev + tekrar insan dilinde: {j}")
    r = A.describe("schedule_job", {"title": "Annemi ara", "kind": "reminder"})
    check("hatırlatma" in r and "bir kez" in r, f"(f) tekrarsız hatırlatma: {r}")
    g = A.describe("schedule_job", {"title": "su", "repeat_minutes": 2880})
    check("her 2 günde bir" in g, f"(f) gün tekrarı: {g}")
    for cmd in ("(Get-Item C:/x/a.txt).Delete()", "Get-ChildItem | Where-Object { $_.Delete() }",
                "[System.IO.DirectoryInfo]::new('C:/x').Delete($true)"):
        d = A.describe("run_powershell", {"command": cmd})
        check("KALICI" in d and "geri alınamaz" in d, f"(g) .Delete() kalıcı silme: {cmd} → {d}")
    check(A.describe("write_file", {"path": desk + r"\not.md"}).startswith("masaüstüne"), "(j) gerçek masaüstü tanınır")
    for yol in (r"D:\X\Desktop\not.md", r"C:\Users\Baskasi\Desktop\not.md", r"E:\Masaüstü\not.md"):
        check(not A.describe("write_file", {"path": yol}).startswith("masaüstüne"),
              f"(j) yalnız ADI masaüstü olan klasör masaüstü sayılmaz: {yol}")
    from core.understanding import VERIFY_SYSTEM
    check("lucy_nin_sozu" in VERIFY_SYSTEM and "BAĞLAMDIR" in VERIFY_SYSTEM and "onay değildir" in VERIFY_SYSTEM,
          "(h) Lucy'nin sorusu bağlamdır, onay değildir")


def karar_question_t7():
    """Görev 7 (`kirmizi_cizgi.v1` açık yol): kanal `OnayIstegi` alır → soru/betim/gerekçe YALNIZ `Karar.ne`/`neden`;
    kısa ve kesin (model çağrısı yok); `Karar.kanit` hiçbir yerde."""
    from unittest.mock import patch

    from core.mind import pending as P
    from core.redline import Karar
    from core.turn.tool_guard import OnayIstegi
    from mind import approval as A

    k = Karar(cizgi="yikim", eylem="onay", ne="Belgeler klasöründeki 'tez.docx' kalıcı olarak silinecek",
              neden="geri dönüşüm kutusuna gitmeden kalıcı silinir; geri alınamaz",
              kanit=("yargic_gerekce: SAHTE_KANIT_TIKLA",))
    args = OnayIstegi({"command": "del C:\\Users\\E\\OneDrive\\Belgeler\\tez.docx"}, k)
    check(dict(args) == {"command": "del C:\\Users\\E\\OneDrive\\Belgeler\\tez.docx"} and args.karar is k,
          "OnayIstegi sözlük gibi davranır ve kararı taşır")
    with patch("core.live_voice.generate_live_reaction", side_effect=AssertionError("çizgi sorusunda model yok")):
        q = A.question("run_powershell", args, request="tezi sil")
    check(q == "Belgeler klasöründeki 'tez.docx' kalıcı olarak silinecek. Onaylıyor musun?", f"kısa kesin soru: {q}")
    check(A.describe("run_powershell", args) == k.ne and A.why("run_powershell", args) == k.neden, "betim/gerekçe Karar'dan")
    d = A.console_detail("run_powershell", args)
    check(d.startswith(k.ne), f"konsol satırı da Karar'ın betimiyle başlar: {d}")
    P.reset_for_tests()
    table = {"Evet, sil.": ("Evet, sil", "", "", "izin veriyor")}
    sp, li = _Speaker(), _Listener(["Evet, sil."])
    res = A.converse(sp, li, "run_powershell", args, request="tezi sil", understand_fn=_understand_by(table),
                     verify_fn=lambda s, q: True)
    said = " ".join(sp.said)
    check(bool(res) and "kalıcı olarak silinecek" in said and "del " not in said and ":\\" not in said
          and "SAHTE_KANIT" not in said, f"konuşma Karar'ın sorusuyla, ham komut/kanıt yok: {said}")
    P.reset_for_tests()


def silme_ogrenme():
    """Judged deletion: Eray's answer to a permanent-delete question becomes an izlenim (reinforced / weakened by later
    answers); the meaning is the understanding layer's structured answer."""
    from core.mind import pending as P, rapport as R, urges as U
    from core.redline import Karar
    from core.turn.tool_guard import OnayIstegi

    U.reset_for_tests()
    U.set_seed_for_tests("silme_ogrenme")   # rapport's weaken/drop rates come from the daily drift: pin it
    from unittest.mock import patch as _patch
    _patch.object(R, "_tanima_params", return_value={}).start()   # fixed fallback rates (no daily drift at the drop edge)
    from mind import approval as A

    P.reset_for_tests()
    R.reset_for_tests(str(Path(os.environ["JARVIS_RAPPORT_FILE"]).with_name("rapport_silme.json")))
    k = Karar(cizgi="yikim", eylem="onay", ne="Temp klasöründeki öğeler kalıcı olarak silinecek", neden="geri alınamaz",
              kanit=("kalici_silme", "gecici", "silme_sahip:gecici"), silinen=((r"C:\Users\E\AppData\Local\Temp", 54466, True),))
    args = OnayIstegi({"command": "Remove-Item x"}, k)
    table = {"Evet, sil.": ("Evet, sil", "", "", "silmeye izin veriyor"),
             "Hayır, onlar lazım.": ("", "", "", "silinmesini istemiyor"),
             "Önce şunu söyle.": ("", "", "ne siliniyor?", "ne silineceğini soruyor")}
    for reply in ("Evet, sil.", "Evet, sil."):
        res = A.converse(_Speaker(), _Listener([reply]), "run_powershell", args, request="temp'i sil",
                         understand_fn=_understand_by(table), verify_fn=lambda s, q: True)
        check(bool(res), "onaylandı")
    imps = R.impressions()
    check(len(imps) == 1 and imps[0].davranis == "silme" and imps[0].yon == "azalt" and len(imps[0].kanit) == 2,
          f"iki onay → tek izlenim, iki kanıt (güçlenir): {imps}")
    check(all(e.startswith("silme:") and "silmeye izin veriyor" in e for e in imps[0].kanit),
          f"kanıt = soru kimliği + modelin özeti: {imps[0].kanit}")
    res = A.converse(_Speaker(), _Listener(["Hayır, onlar lazım."]), "run_powershell", args, request="temp'i sil",
                     understand_fn=_understand_by(table), verify_fn=lambda s, q: True)
    imps = R.impressions()
    check(not res and len(imps) == 1 and len(imps[0].karsi_kanit) == 1, f"ret → çelişen kanıt (zayıflar): {imps}")
    res = A.converse(_Speaker(), _Listener(["Önce şunu söyle."] * 4), "run_powershell", args, request="temp'i sil",
                     understand_fn=_understand_by(table), explain_fn=lambda ctx: "?", verify_fn=lambda s, q: True)
    check(not res and len(R.impressions()) == 1 and len(R.impressions()[0].karsi_kanit) == 1,
          "soru soran Eray'dan öğrenilmez")
    n = len(R.impressions())
    plain = OnayIstegi({"command": "x"}, Karar(cizgi="yikim", eylem="onay", ne="x", neden="y"))
    A.converse(_Speaker(), _Listener(["Evet, sil."]), "run_powershell", plain, understand_fn=_understand_by(table),
               verify_fn=lambda s, q: True)
    A.converse(_Speaker(), _Listener(["Evet, sil."]), "run_powershell", {"command": "x"},
               understand_fn=_understand_by(table), verify_fn=lambda s, q: True)
    check(len(R.impressions()) == n, "silme sorusu olmayan onaydan izlenim çıkmaz")
    P.reset_for_tests()


def main():
    describe_in_human_words()
    converse_flow()
    result_reaches_model()
    legacy_fixes_t7()
    karar_question_t7()
    silme_ogrenme()
    print(f"ONAY KONUSMASI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
