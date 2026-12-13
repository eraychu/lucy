"""CT1 B6 metin + ek (canlı test 1, 2026-11-20): onay sorusu Lucy'nin kendi kısa sözü; onay cevabındaki ek hedef işlenir.

Kayıt (logs/system.log): `[SESLİ ONAY] Araç: write_file | {'path': 'C:\\Users\\Eraychu\\OneDrive\\Desktop\\protein-…',
'content': '# Kas Gelişimi …'}` — konsola ham argüman (dosya içeriği dahil) döküldü, soru "Onay lazım: bir dosyaya
yazacağım: '…md'. Onaylıyor musun?" kalıbıyla okundu. 20:16:08 "Onaylıyorum. Bir de opera penceresini kapatır mısın?"
→ Anlama hedefi `uygulama:kapat Opera penceresi` yakaladı ama hedef düştü (Opera kapanmadı).
Model:
- `describe`: insan dilinde etki + bilinen klasör adı + dosyanın türü; tam yol, dosya adı ve içerik YOK.
- `question`: Lucy'nin kendi kısa sorusu (`live_voice.generate_live_reaction`); model boşsa tek yedek "…, olur mu?".
- `ApprovalResult.extra`: Anlama `hedefler` doluysa Eray'ın tüm cevabı (kelimeyle ayrıştırma yok); durdurmada boş.
- Döngü `extra`yı koşan turun ek kutusuna koyar (`kaynak="onay"`) ve defterde işe yazar; beyin sonraki ajan turunda okur.
Ağ yok: anlam elle yazılmış JSON; model, beyin ve konuşmacı sahte.
"""
import importlib.util
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DESKTOP = r"C:\Users\Eraychu\OneDrive\Desktop"
os.environ["JARVIS_KNOWN_DESKTOP"] = DESKTOP   # bilinen klasör (OneDrive yönlendirmesi) testte sabit

# Ses döngüsü sahtesi (gerçek run_voice_mode) ve yalıtım: CT1 B5 testinin düzeneği (anahtarlar orada temizlenir).
_spec = importlib.util.spec_from_file_location("_ct1_addenda_h", ROOT / "tests" / "ct1_addenda_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

PASS = 0
ISTEK = "Kuzu, araştırmayı yapıp masaüstüne kaydetmeni istiyorum."
YOL = DESKTOP + r"\protein-beslenme-arastirma.md"
ICERIK = "# Kas Gelişimi İçin Protein ve Beslenme\n\nGünlük protein ihtiyacı kilo başına 1,6–2,2 gram…"
ONAY_EK = "Onaylıyorum. Bir de opera penceresini kapatır mısın?"
RET_EK = "Hayır, yazma. Opera'yı kapat."
DUR = "Dur, hepsini bırak."
BOSVER_EK = "Onu boşver, Opera'yı kapat."
SAF_ONAY = "Onaylıyorum."


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _opera():
    return H.H("uygulama", "kapat", "Opera penceresi")


def _answer(q, *, izin="", ne="", hedefler=(), degisiklik=()):
    """Onay sorusuna cevabın anlamı (elle yazılmış model çıktısı)."""
    return H.A(anlam=ne, guven=0.9, hedefler=list(hedefler), durum_degisikligi=list(degisiklik),
               bekleyen_sorular=[{"soru_id": q.id, "ilgili": True, "eray_ne_diyor": ne, "izin_alintisi": izin,
                                  "istenen_degisiklik": "", "sorusu": ""}])


def _understand_by(table):
    def _fn(text, source="voice", pending=None, context=None):
        return table[text](pending[0]) if text in table else None
    return _fn


TABLE = {
    ONAY_EK: lambda q: _answer(q, izin="Onaylıyorum", ne="izin veriyor; ayrıca Opera penceresini kapatmamı istiyor",
                               hedefler=[_opera()]),
    RET_EK: lambda q: _answer(q, ne="dosyayı yazmamamı, Opera'yı kapatmamı istiyor", hedefler=[_opera()]),
    DUR: lambda q: _answer(q, ne="her şeyi durdurmamı istiyor", degisiklik=[{"tur": "durdur"}]),
    BOSVER_EK: lambda q: _answer(q, ne="dosyayı bırakmamı, Opera'yı kapatmamı istiyor", hedefler=[_opera()],
                                 degisiklik=[{"tur": "vazgec"}]),
    SAF_ONAY: lambda q: _answer(q, izin="Onaylıyorum", ne="izin veriyor"),
}


class _Sp:
    def __init__(self):
        self.said = []

    def speak(self, text, block=False, interrupt=False):
        self.said.append(text)
        return True


class _Li:
    def __init__(self, replies):
        self.replies = list(replies)

    def listen_once(self, **_kw):
        return self.replies.pop(0) if self.replies else None


def _converse(reply):
    from mind import approval
    from core.mind import pending as P

    P.reset_for_tests()
    with patch("core.live_voice.generate_live_reaction", return_value=""):
        return approval.converse(_Sp(), _Li([reply]), "write_file", {"path": YOL, "content": ICERIK}, request=ISTEK,
                                 understand_fn=_understand_by(TABLE), verify_fn=lambda s, q: True)


# ---------------------------------------------------------------- testler

def soru_kisa_ve_icsiz():
    """Onay sorusu Lucy'nin kendi sözü: modele giden olayda yol/içerik yok, bilinen klasörün adı var; model boşsa yedek."""
    from mind import approval

    ne = approval.describe("write_file", {"path": YOL, "content": ICERIK})
    check("masaüstü" in ne and "not dosyası" in ne, f"bilinen klasör + tür: {ne}")
    check(not any(x in ne for x in ("OneDrive", "C:\\", "protein", ".md", "# Kas")), f"yol/ad/içerik yok: {ne}")

    seen = []

    def model(event_context, fallback="", **_kw):
        seen.append(event_context)
        return "Masaüstüne bir not bırakayım mı?"

    with patch("core.live_voice.generate_live_reaction", side_effect=model):
        q = approval.question("write_file", {"path": YOL, "content": ICERIK}, request=ISTEK)
    check(q == "Masaüstüne bir not bırakayım mı?", f"Lucy'nin kendi sorusu söylenir: {q}")
    ev = seen[0] if seen else ""
    check("# Kas" not in ev and "OneDrive" not in ev and "Gelişimi" not in ev, f"olayda yol/içerik yok: {ev}")
    check("masaüstü" in ev and ISTEK in ev, f"olay: Eray'ın isteği + işin insan dilindeki hali: {ev}")

    with patch("core.live_voice.generate_live_reaction", return_value=""):
        q = approval.question("write_file", {"path": YOL, "content": ICERIK}, request=ISTEK)
    check(q.endswith(", olur mu?") and "masaüstü" in q.lower() and "# Kas" not in q, f"model boş → yedek: {q}")

    other = approval.describe("edit_file", {"path": r"C:\Projeler\lucy\notlar.txt", "content": "gizli"})
    check("'lucy' klasöründeki" in other and "notlar" not in other and "gizli" not in other,
          f"bilinmeyen klasör: yalnız üst klasörün adı: {other}")
    # Görev 7 (CT1 (j)): bilinen klasör YOL EŞİTLİĞİYLE (gerçek yol; OneDrive yönlendirmesi) — adı yetmez.
    from tools.known_folders import known_folder
    check("Belgeler" in approval.describe("write_file", {"path": str(known_folder("documents") / "rapor.docx")}),
          "Belgeler klasörü (gerçek yoluyla) adıyla")
    check("Belgeler" not in approval.describe("write_file", {"path": r"D:\X\Documents\rapor.docx"}),
          "başka bir 'Documents' klasörü Belgeler sayılmaz")
    rm = approval.describe("run_powershell", {"command": 'Remove-Item "C:\\Users\\E\\Desktop\\a.txt"'})
    check("KALICI" in rm and "a.txt" in rm, f"kalıcı silmede hedefin adı korunur (eski güvence): {rm}")


def konsol_ham_args_yok():
    """Döngünün onay satırı yalnız araç adı + insan dilindeki iş; dosya içeriği konsola dökülmez."""
    from mind import approval

    C = H._fresh()
    seen = {}

    def writes(text, kw):
        kw["on_lane"]("tool")
        H._open_job(text)
        seen["approved"] = kw["on_approval"]("write_file", {"path": YOL, "content": ICERIK})
        H._close_job("Yazdım.")
        return "Yazdım."

    ok = approval.ApprovalResult(True, "Eray onay verdi.", reply="Onaylıyorum.")
    out, _h, _c = H._voice_run([ISTEK], {ISTEK: H._note()}, [writes], H._interrupts(),
                               extra=[patch("mind.approval.converse", return_value=ok)])
    del C
    line = next((ln for ln in out.splitlines() if "[SESLİ ONAY]" in ln), "")
    check(bool(seen.get("approved")), "onay işçiye ulaşır")
    check(line and "write_file" in line and "masaüstüne bir not dosyası yazacağım" in line, f"onay satırı: {line}")
    check("# Kas" not in out and "Gelişimi" not in out and "OneDrive" not in out and "'content'" not in out,
          f"ham argüman (içerik/yol) konsola dökülmez: {out}")


def _voice_with_reply(reply):
    """Gerçek `converse` (sahte anlama) + gerçek ses döngüsü: işçi onay ister, onaydan sonra beyin gibi ek kutusunu okur."""
    from core.turn import addenda as AD
    from mind import approval

    C = H._fresh()
    seen = {}
    real = approval.converse

    def conv(*a, **k):
        k.setdefault("understand_fn", _understand_by(TABLE))
        k.setdefault("verify_fn", lambda s, q: True)
        return real(*a, **k)

    def writes(text, kw):
        kw["on_lane"]("tool")
        H._open_job(text)
        seen["job"], seen["key"] = C.running_id(), H._my_key()
        seen["approved"] = kw["on_approval"]("write_file", {"path": YOL, "content": ICERIK})
        seen["ek"] = AD.drain(seen["key"])   # beynin sonraki ajan turu (`drain_messages`)
        seen["item"] = H._item(C, seen["job"])
        seen["cancel"] = kw["cancel_event"].is_set()
        H._close_job("Tamam.", cancelled=seen["cancel"])
        return "Tamam."

    def nxt(text, kw):
        seen["next"] = text
        return "Tamam."

    # Ana dinleme: ilk söz isteğin kendisi; onay sorusu (görev sürerken, `abort_event`siz) sıradakini duyar.
    out, heard, calls = H._voice_run([ISTEK, reply], {ISTEK: H._note()}, [writes, nxt], H._interrupts(),
                                     extra=[patch("mind.approval.converse", side_effect=conv)])
    seen["calls"], seen["heard"] = calls, heard
    return seen, out


def onay_ve_ek_hedef():
    """"Onaylıyorum. Bir de opera penceresini kapatır mısın?" → iş yapılır VE Opera hedefi koşan turun ekidir."""
    res = _converse(ONAY_EK)
    check(bool(res) and not res.stop, f"onay verildi: {res!r}")
    check(res.extra == (ONAY_EK,), f"ek hedef cevabın tamamıyla taşınır: {res.extra}")

    seen, out = _voice_with_reply(ONAY_EK)
    check(bool(seen.get("approved")) and not seen.get("cancel"), f"dosya yazma onaylandı, iş sürer: {seen}")
    check([e["text"] for e in seen.get("ek", [])] == [ONAY_EK] and seen["ek"][0]["kaynak"] == "onay",
          f"ek koşan turun kutusunda (kaynak onay): {seen.get('ek')}")
    # Adım 4 Görev 8 (düzeltme 2, N-5): ekin anlamı döngüden geçer → aileleri turun kapsamına girer (uygulama)
    check(res.anlam is not None and seen["ek"][0].get("aileler") == ("uygulama",),
          f"ekin aileleri ek kutusunda: {seen['ek'][0].get('aileler')}")
    check(ONAY_EK in str(seen["item"].get("goal") or ""), f"defterde işe eklendi: {seen['item']}")
    check(len(seen["calls"]) == 1, f"ek beyin tarafından okundu; ayrı tur açılmadı: {seen['calls']}")
    check("# Kas" not in out, "konsolda içerik yok")


def ret_ve_ek_hedef():
    """"Hayır, yazma. Opera'yı kapat." → onay YOK ama ek hedef yine koşan turun ekidir (Review Focus 3)."""
    res = _converse(RET_EK)
    check(not res and not res.stop, f"onay yok, görev durmaz: {res!r}")
    check(res.extra == (RET_EK,), f"retteki ek hedef de taşınır: {res.extra}")

    seen, _out = _voice_with_reply(RET_EK)
    check(not seen.get("approved") and not seen.get("cancel"), f"yazma yapılmadı, tur sürer: {seen}")
    check([e["text"] for e in seen.get("ek", [])] == [RET_EK] and seen["ek"][0]["kaynak"] == "onay",
          f"ret + ek → ek kutusunda: {seen.get('ek')}")


def durdurda_ek_yok():
    """"Dur, hepsini bırak." → görev durur, ek yok."""
    res = _converse(DUR)
    check(not res and res.stop and res.extra == (), f"durdurma: ek yok: {res!r} {res.extra}")

    from core.turn import addenda as AD
    seen, _out = _voice_with_reply(DUR)
    check(seen.get("cancel") and not seen.get("ek"), f"durdurmada kutuya ek girmez: {seen}")
    check(not AD.leftover(seen["key"]), "tur sonunda da artık ek yok")


def yikici_soru_kesin():
    """Denetçi I1: geri alınamaz/yıkıcı işte soru KESİN (modele gitmez; etki + hedef olduğu gibi)."""
    from mind import approval

    def no_model(*a, **k):
        raise AssertionError("kesin soruda model çağrılmaz")

    with patch("core.live_voice.generate_live_reaction", side_effect=no_model):
        rm = approval.question("run_powershell", {"command": 'Remove-Item "C:\\Users\\E\\Desktop\\a.txt"'}, request="sil")
        fg = approval.question("forget_all_memory", {}, request="her şeyi unut")
        bt = approval.question("browser_type", {"text": "merhaba"}, request="yaz")
        kill = approval.question("run_powershell", {"command": "Stop-Process -Name opera -Force"})
        bilinmeyen = approval.question("run_powershell", {"command": "Get-Date"})
    check("KALICI" in rm and "geri alınamaz" in rm and "a.txt" in rm and rm.endswith("Onaylıyor musun?"),
          f"kalıcı silme sorusu kesin: {rm}")
    check("KALICI" in fg and "geri alınamaz" in fg and fg.endswith("Onaylıyor musun?"), f"bellek silme kesin: {fg}")
    check(bt.endswith("Onaylıyor musun?") and "zorla" in kill and kill.endswith("Onaylıyor musun?")
          and bilinmeyen.endswith("Onaylıyor musun?"), "dışa yazma, zorla kapatma, tanınmayan komut kesin")

    # Denetçi C1: bakma deseni silmeyi örtmez — komuttaki HER eşleşme bakma değilse soru kesin, en ağır etki söylenir.
    birlesik = {
        "Clear-RecycleBin": "Clear-RecycleBin -Force",
        "Namespace(10)+Remove-Item": "$s = New-Object -ComObject Shell.Application; $s.Namespace(10).Items() | "
                                     "% { Remove-Item $_.Path -Recurse -Force }",
        "tıklama+Remove-Item": "[W.U2]::SetCursorPos(1470,21); Remove-Item C:/Users/E/x -Recurse -Force",
    }
    with patch("core.live_voice.generate_live_reaction", side_effect=no_model):
        for ad, cmd in birlesik.items():
            q = approval.question("run_powershell", {"command": cmd}, request="çöpü boşalt")
            check("KALICI" in q and "geri alınamaz" in q and q.endswith("Onaylıyor musun?"), f"{ad} → kesin: {q}")
        click = approval.question("run_powershell", {"command": "[W.U2]::SetCursorPos(1470,21); [W.U2]::mouse_event(2,0,0,0,0)"})
        keys = approval.question("run_powershell", {"command": "[System.Windows.Forms.SendKeys]::SendWait('merhaba{ENTER}')"})
        bg = approval.question("start_background_task", {"title": "tara"})
        auto = approval.question("write_file", {"path": r"C:\Users\E\AppData\Roaming\Microsoft\Windows\Start Menu\Programs"
                                                         r"\Startup\a.txt", "content": "x"})
        exe = approval.question("write_file", {"path": DESKTOP + r"\temizle.ps1", "content": "Remove-Item *"})
    check(all(x.endswith("Onaylıyor musun?") for x in (click, keys, bg)), "tıklama, tuş, arka plan kodu kesin")
    check("kendiliğinden çalışan" in auto and auto.endswith("Onaylıyor musun?"), f"otomatik başlayan yer kesin: {auto}")
    check("çalıştırılabilir" in exe and "Remove-Item" not in exe, f"çalıştırılabilir dosya kesin, içerik yok: {exe}")

    seen = []

    def model(event_context, fallback="", **kw):
        seen.append((event_context, kw))
        return "Bakayım mı?"

    with patch("core.live_voice.generate_live_reaction", side_effect=model):
        q_edit = approval.question("edit_file", {"path": DESKTOP + r"\gizli-plan.txt"}, request="düzelt")
        q_job = approval.question("schedule_job", {"title": "Annemi ara"}, request="hatırlat")
    check(q_edit == q_job == "Bakayım mı?", "bilinen klasörde dosya ve tekrarsız hatırlatma Lucy'nin kendi sözüyle")
    evs = " | ".join(e for e, _kw in seen)
    check(not any(x in evs for x in ("Shell.Application", "gizli", "Annemi")),
          f"model yoluna argümandan türeyen hedef gitmez: {evs}")
    check(all(kw.get("forbid_done") is True for _e, kw in seen), "soruda 'yaptım/bitti' iddiası yasak (M4)")

    # review A13 (2026-12-08): no word list drops her question; the call states that the job is not done yet (a fact) and her
    # own question is the one that is asked
    ctxs = []

    def _ask(ctx):
        ctxs.append(ctx)
        return "Kaydedeyim mi?"
    with patch("core.live_voice._call_single", side_effect=_ask):
        q = approval.question("write_file", {"path": YOL, "content": ICERIK}, request=ISTEK)
    check(q == "Kaydedeyim mi?" and ctxs and "henüz yapılmadı" in ctxs[0],
          f"soru Lucy'nin sözü; çağrı 'iş henüz yapılmadı' olgusunu taşır: {q} / {ctxs}")
    with patch("core.live_voice._call_single", return_value=""):
        q = approval.question("write_file", {"path": YOL, "content": ICERIK}, request=ISTEK)
    check(q.endswith(", olur mu?"), f"model üretemezse yedek: {q}")


def lucy_sozu_baglamda():
    """Denetçi I1(a): Lucy'nin gerçekten sorduğu söz bekleyen soruya yazılır; anlama ve onay denetçisi onu görür."""
    from types import SimpleNamespace

    from core import understanding
    from core.mind import pending as P
    from mind import approval

    P.reset_for_tests()
    got = {}

    def und(text, source="voice", pending=None, context=None):
        got["brief"] = pending[0].brief()
        return TABLE[SAF_ONAY](pending[0])

    def verify(text, q):
        got["q"] = q
        return True

    res = approval.converse(_Sp(), _Li([SAF_ONAY]), "write_file", {"path": YOL}, request=ISTEK,
                            understand_fn=und, verify_fn=verify, question_fn=lambda *a: "Masaüstüne bırakayım mı?")
    check(bool(res) and got["brief"].get("lucy_sozu") == "Masaüstüne bırakayım mı?",
          f"anlama bağlamında Lucy'nin sözü: {got.get('brief')}")
    check(res.extra == (), f"saf onayda ek yok (M11): {res.extra}")

    sent = {}

    def create(role, messages=None, **kw):
        sent["user"] = json.loads(messages[-1]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"izin": true, "neden": "x"}'))])

    with patch.object(understanding, "enabled", return_value=True), patch("core.llm_gateway.create", side_effect=create):
        ok = understanding.verify_consent(SAF_ONAY, got["q"])
    check(ok and sent["user"].get("lucy_nin_sozu") == "Masaüstüne bırakayım mı?" and "lucy_nin_sordugu_is" in sent["user"],
          f"denetçi Lucy'nin sözünü bağlam alanı olarak görür: {sent}")
    P.reset_for_tests()


def bosver_ve_yeni_istek():
    """Denetçi I3: "Onu boşver, Opera'yı kapat." → görev durur; söz SONRAKİ TUR olur (ek değil), anlamı taşınır."""
    res = _converse(BOSVER_EK)
    check(not res and res.stop and res.extra == () and res.next_text == BOSVER_EK and res.anlam is not None,
          f"durdur + hedef → sonraki tur: {res!r} {res.next_text!r}")
    check(_converse(DUR).next_text == "", "hedefsiz durdurmada sonraki tur yok")

    seen, _out = _voice_with_reply(BOSVER_EK)
    check(seen.get("cancel") and not seen.get("ek"), f"iş durdu, ek kutusuna girmedi: {seen}")
    check(seen.get("next") == BOSVER_EK and len(seen["calls"]) == 2, f"söz kendi turunda ele alındı: {seen['calls']}")
    check(BOSVER_EK not in seen.get("heard", []), "taşınan anlam yeniden anlaşılmaz (vazgeç iki kez uygulanmaz)")


def yazili_konsol_satiri():
    """Denetçi M7: yazılı mod onay satırı önce işin hali, sonra kısaltılmış argüman; içerik yalnız uzunluğuyla."""
    import io
    import queue as _q
    from contextlib import redirect_stdout

    from mind import approval, console_io

    d = approval.console_detail("write_file", {"path": YOL, "content": ICERIK})
    check(d.startswith("masaüstüne bir not dosyası yazacağım") and f"content=<{len(ICERIK)} karakter>" in d
          and YOL in d and "# Kas" not in d, f"iş + tam yol + yalnız içerik uzunluğu: {d}")
    uzun = "Get-ChildItem C:/Users/E/Desktop | Where-Object { $_.Length -gt 1MB } | " * 4 + "Remove-Item -Force"
    c = approval.console_detail("run_powershell", {"command": uzun})
    check(uzun in c and "KALICI" in c, f"komut TAM yazılır (denetçi I-B: e/H gördüğü komuta): {c}")
    q = _q.Queue()
    q.put(("eof", ""))
    out = io.StringIO()
    with redirect_stdout(out):
        ans = console_io._console_approval(q)("write_file", {"path": YOL, "content": ICERIK})
    check(not ans and "[KRİTİK ONAY]" in out.getvalue() and "# Kas" not in out.getvalue(),
          f"konsol satırı ham içerik dökmez: {out.getvalue()}")
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("[KRİTİK ONAY] Araç: {tool_name} | {arguments}" not in src, "yazılı döngünün satırı da kısaltılmış")


def final_kesin_sinif():
    """CT1 final 1–3: yumuşak soru YALNIZ bilinen klasörde riskli olmayan dosya + tekrarsız hatırlatma; PowerShell her
    zaman kesin; tıklama/tuş betimi yorumdaki "move/copy"a yenilmez; kabuk "delete" fiili KALICI silmedir; `why` gerçek
    gerekçeyi söyler."""
    from mind import approval as A

    kesin = A._needs_exact_question
    check(not kesin("write_file", {"path": YOL}) and not kesin("edit_file", {"path": DESKTOP + r"\notlar.txt"}),
          "bilinen klasörde riskli olmayan dosya → yumuşak")
    check(kesin("write_file", {"path": r"C:\Projeler\lucy\notlar.txt"}) and kesin("edit_file", {"path": "notlar.txt"}),
          "bilinmeyen klasörde (ya da yersiz) yazma → kesin")
    check(kesin("write_file", {"path": DESKTOP + r"\temizle.ps1"}), "bilinen klasörde çalıştırılabilir dosya → kesin")
    check(not kesin("schedule_job", {"title": "Annemi ara", "kind": "reminder"})
          and not kesin("schedule_job", {"title": "Annemi ara", "repeat_minutes": 0}),
          "tekrarsız hatırlatma (tür yoksa yürütücünün varsayılanı reminder) → yumuşak")
    check(kesin("schedule_job", {"title": "günlük eşitleme", "kind": "task"}), "kind=task → kesin")
    check(kesin("schedule_job", {"title": "su iç", "kind": "reminder", "repeat_minutes": 60}), "repeat_minutes > 0 → kesin")
    check(kesin("schedule_job", {"title": "su iç", "repeat_minutes": "her saat"}), "anlaşılmayan tekrar → kesin")
    saf = "$s = New-Object -ComObject Shell.Application; $s.Namespace(10).Items() | Select-Object -First 15"
    check(kesin("run_powershell", {"command": saf}), "saf Namespace(10).Items() bakması da artık kesin")
    check("Geri Dönüşüm Kutusu'na bakacağım" in A.describe("run_powershell", {"command": saf}), "bakma betimi korunur")

    yoklama = {
        "SetCursorPos(5,5); mouse_event(...) # move cursor": "fareyle",
        'SendKeys::SendWait("^c") # copy': "klavyeden tuşlara basacağım",
    }
    for cmd, beklenen in yoklama.items():
        d = A.describe("run_powershell", {"command": cmd})
        check(beklenen in d and "taşı" not in d and "kopyala" not in d, f"tıklama/tuş önce gelir: {cmd} → {d}")
    sil = A.describe("run_powershell", {"command": '$s.Namespace(10).Items() | % { $_.InvokeVerb("delete") }'})
    check("KALICI" in sil and "geri alınamaz" in sil and "geri getir" not in sil and "'delete'" not in sil,
          f"kabuk 'delete' fiili kalıcı silme (geri getirme değil): {sil}")
    io_sil = "$s.Namespace(10).Items() | % { [IO.File]::Delete($_.Path) }"
    with patch("core.live_voice.generate_live_reaction", side_effect=AssertionError("kesin soruda model yok")):
        q = A.question("run_powershell", {"command": io_sil}, request="çöpü boşalt")
    check(q.endswith("Onaylıyor musun?") and "KALICI" in q, f"[IO.File]::Delete içeren Namespace(10) → kesin: {q}")

    check(A.why("write_file", {"path": DESKTOP + r"\temizle.ps1"}) == "bu dosya çalıştırılabilir", "risk varsa onu söyler")
    w = A.why("write_file", {"path": YOL})
    check("dış bir kaynak okudum" in w and "yazmadan önce" in w, f"risk yoksa gerçek gerekçe (güvenilmeyen okuma): {w}")
    check("değiştirmeden önce" in A.why("edit_file", {"path": YOL}), "değiştirmede kendi fiili")


def duyma_ipucu_anlamaya():
    """CT1 final 4: onay cevabının duyma ipucu (yankı olabilir) Anlama'ya ve onay denetçisine bağlam olarak gider;
    ipucu yoksa `hints` hiç geçirilmez (eski sahte imzalar bozulmaz)."""
    from core.mind import pending as P
    from mind import approval

    IPUCU = "yankı olabilir: … kelime örtüşmesi %50"

    class _LiHint(_Li):
        def listen_once(self, **_kw):
            self.last_hearing_hint = IPUCU
            return super().listen_once()

    got = {}

    def und(text, source="voice", pending=None, context=None, hints=None):
        got["und"] = hints
        return TABLE[SAF_ONAY](pending[0])

    def verify(text, q, hints=None):
        got["ver"] = hints
        return True

    P.reset_for_tests()
    res = approval.converse(_Sp(), _LiHint([SAF_ONAY]), "write_file", {"path": YOL}, request=ISTEK,
                            understand_fn=und, verify_fn=verify, question_fn=lambda *a: "Bırakayım mı?")
    check(bool(res) and got.get("und") == {"duyma": IPUCU} and got.get("ver") == {"duyma": IPUCU},
          f"ipucu Anlama'ya ve denetçiye ulaşır: {got}")

    P.reset_for_tests()
    res = approval.converse(_Sp(), _Li([SAF_ONAY]), "write_file", {"path": YOL}, request=ISTEK,
                            understand_fn=_understand_by(TABLE), verify_fn=lambda s, q: True,
                            question_fn=lambda *a: "Bırakayım mı?")
    check(bool(res), "ipucu yoksa hints geçirilmez (dar imzalı sahteler çalışır)")

    # Gerçek denetçi: ipucu yalnız bağlam alanı olarak kullanıcı iletisine girer.
    from types import SimpleNamespace

    from core import understanding

    sent = {}

    def create(role, messages=None, **kw):
        sent["user"] = json.loads(messages[-1]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"izin": true, "neden": "x"}'))])

    q = P.open("onay", "masaüstüne bir not dosyası yazacağım")
    with patch.object(understanding, "enabled", return_value=True), patch("core.llm_gateway.create", side_effect=create):
        understanding.verify_consent(SAF_ONAY, q, hints={"duyma": IPUCU})
    check(sent["user"].get("duyma") == IPUCU and sent["user"].get("eray_in_sozu") == SAF_ONAY,
          f"denetçi bağlamında duyma ipucu: {sent}")
    P.reset_for_tests()


def main():
    final_kesin_sinif()
    duyma_ipucu_anlamaya()
    soru_kisa_ve_icsiz()
    konsol_ham_args_yok()
    onay_ve_ek_hedef()
    ret_ve_ek_hedef()
    durdurda_ek_yok()
    yikici_soru_kesin()
    lucy_sozu_baglamda()
    bosver_ve_yeni_istek()
    yazili_konsol_satiri()
    print(f"CT1 ONAY METNI + EK TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
