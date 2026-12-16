"""G-SEC ölçüt (d) — yapısal araç sonucu sınıflandırıcı (ADR-013, ADR-018 dilimi)."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core import tool_result as T  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


CASES = [
    ("DOSYA YAZMA HATASI: izin yok", "error"), ("KOMUT HATASI: x", "error"), ("AÇMA HATASI: y", "error"),
    ("TARAYICI AÇMA HATASI: z", "error"), ("EKRAN ANALİZ HATASI: G", "error"), ("HATA: genel", "error"),
    ("PANO OKUMA HATASI: q", "error"), ("Araç hatası: boom", "error"), ("Araç çağrısı işlenemedi: j", "error"),
    ("Kullanıcı onay vermedi. İşlem gerçekleştirilmedi.", "denied"),
    ("KUM HAVUZU ENGELİ: Sistem dizini", "blocked"), ("ACİL KILL-SWITCH AKTİF", "blocked"),
    ("ACİL DURDURMA (ESC): iptal", "blocked"), ("repeat_loop: 'click' aynı argümanla 2 kez", "blocked"),
    ("Onaysız kod üretip çalıştırma güvenlik nedeniyle kapalı (G-SEC).", "blocked"),
    ("TARAYICI ZAMAN AŞIMI: sayfa", "timeout"), ("ZAMAN AŞIMI: 20 sn", "timeout"),
    ("SONUÇ YOK: 'kedi'", "empty"), ("BULUNAMADI: dosya", "empty"), ("", "empty"),
    ("BİLGİ: Doğrudan açılacak güvenli liste veya belge eşleşmedi", "empty"),
    ("DOĞRULANAMADI: 0/1 pencere kapandı", "unverified"), ("KAPANDI (doğrulandı): 1 pencere", "ok"),
    # "sent, not read back" is not success: the hands' own formats (core/tool_result.py, one rule)
    ("GÖNDERİLDİ (okunamaz): Medya komutu gönderildi: mute; etkisini okuyamadım.", "unverified"),
    ("UYGULANDI (okunamaz): Medya komutu uygulandı: next; etkisini okuyamadım.", "unverified"),
    ("PLANLANDI (kabul edildi, sonucu okunamaz): kapatma 30 sn sonra başlayacak.", "unverified"),
    ("GÖNDERİLDİ (kabul edildi, sonucu okunamaz): oturum kapatma istendi.", "unverified"),
    ("DOĞRULANAMADI: Medya komutu gönderildi: volume_up; okunan durum değişmedi: ses %50 → %50.", "unverified"),
    ("Medya komutu gönderildi: volume_up. Okunan durum: ses %50 → %52; sessiz hayır → hayır.", "ok"),
    ("GÖNDERİLDİ (doğrulandı, Telegram numarası alındı): mesaj #12.", "ok"),
    ("Dosya açıldı: C:/x.txt", "ok"), ("HATALI satırlar düzeltildi", "ok"), ("Hava 12 derece", "ok"),
]


def test_classify():
    for text, want in CASES:
        got = T.classify(text).status
        check(got == want, f"{text!r}: {got} (beklenen {want})")
    check(T.classify("KOMUT HATASI: x").ok is False and T.is_ok("Tamam") is True, "ok özelliği")
    check(T.classify("KISMEN: 2 öğe", "copy_path").status == "unverified", "partially copied is unverified")
    check(T.classify("YAZILMADI: hedef var", "write_document").status == "blocked", "refused output is blocked")
    check(T.classify("OKUNAMADI: bozuk", "read_document").status == "error", "failed office read is an error")
    check(T.is_ok("KISMEN: hikâye", "read_file"), "a report prefix in the contents of a regular file is ordinary data")


def test_consumers():
    # Hızlı yol (eskiden ölü core/fast_reflex; şimdi Anlama → core/understanding/turn.run_quick): açma hatası başarı
    # sayılmaz.
    from core.understanding import schema as S, turn as U

    with patch("tools.local.open_target", lambda alias: "AÇMA HATASI: yok"):
        r = U.run_quick(S.Anlam(kime="lucy", anlam="not defterini aç", guven=0.9,
                                hizli_eylem=(S.HizliEylem(ad="uygulama_ac", nesne="not defteri"),)))
    check(r and r[0]["ok"] is False, f"açma hatası 'açtım' sayılmaz: {r}")
    from core import task_planner as P

    calls = []

    def _exec(prompt):
        calls.append(prompt)
        return "Kullanıcı onay vermedi. İşlem gerçekleştirilmedi."

    ok, out, used_fb = P.execute_with_fallback("dosyayı sil", "başka yol dene", "", _exec)
    check(not ok and not used_fb and len(calls) == 1, "ret edilen adım B planıyla etrafından dolaşılmaz")
    ok, out, used_fb = P.execute_with_fallback("x", "y", "", lambda p: "KOMUT HATASI: z" if "Görev adımı" in p else "tamamlandı")
    check(ok and used_fb, "gerçek hatada B planı çalışır")
    events = []
    with patch("core.agent_events.emit", lambda kind, **kw: events.append((kind, kw))):
        T.note_finished("bg-1", "write_file", "DOSYA YAZMA HATASI: x")
    check(events and events[0][0] == "tool_finished" and events[0][1]["ok"] is False
          and events[0][1]["status"] == "error", f"arka plan olayı: {events}")
    src = "".join((ROOT / "core" / f).read_text(encoding="utf-8")   # Task 0: arka plan ajanı brain_agent'ta
                  for f in ("brain.py", "brain_agent.py", "brain_context.py"))
    check('txt.startswith("HATA")' not in src and "_tool_result.note_finished" in src, "beyin tek sınıflandırıcıyı kullanır")


def main():
    for fn in (test_classify, test_consumers):
        fn()
    print(f"ARAC SONUCU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
