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


class _Sched:
    def __init__(self):
        self.jobs = []

    def list_jobs(self, limit=15):
        return list(self.jobs)

    def add_job(self, title, delay_seconds=0, kind="reminder", payload="", interval_sec=0, run_at=None):
        self.jobs.append({"id": len(self.jobs) + 1, "title": title, "interval_sec": interval_sec,
                          "delay": delay_seconds, "payload": payload})
        return len(self.jobs)

    def cancel_matching(self, text):
        n = sum(1 for j in self.jobs if text.casefold() in j["title"].casefold())
        self.jobs = [j for j in self.jobs if text.casefold() not in j["title"].casefold()]
        return n


class _Tasks:
    def __init__(self):
        self.items, self.cancelled = [], []

    def list_tasks(self):
        return list(self.items)

    def cancel(self, tid):
        self.cancelled.append(tid)
        return True


def narration_authority():
    import time as _t
    from types import SimpleNamespace

    from core import narration as N

    j = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks())
    N.bind(j)
    check(not N.active() and N.prompt_line() == "", "anlatım yokken kapalı")
    for stop in ("Tamam anlatmayı bırak.", "Tamam anlatma artık.", "Anlatma yeter.", "sus artık", "yeter",
                 "Tamam neden hala anlatıp duruyorsun sürekli? Anlatma yeter."):
        check(N.is_stop_request(stop), f"durdurma isteği: {stop}")
    for not_stop in ("susadım", "bu videoda ne oluyor", "bana bu filmin konusunu anlatır mısın biraz da detaylı olarak "
                     "anlat lütfen hadi"):
        check(not N.is_stop_request(not_stop), f"durdurma değil: {not_stop}")
    created = _t.time()
    j.scheduler.add_job("Video yorumu", interval_sec=21)
    j.tasks.items.append(SimpleNamespace(id="T3", title="Video yorumu", status="running"))
    N.note_started(21)
    check(N.active() and "AÇIK" in N.prompt_line() and "21 sn" in N.prompt_line(), "açık anlatım bilinçte görünür")
    check(N.handle("bu videoda ne oluyor") is None and N.active(), "durdurma olmayan söz anlatımı kesmez")
    r = N.handle("Tamam anlatmayı bırak.")
    check(r == {"jobs": 1, "tasks": 1} and j.tasks.cancelled == ["T3"], f"garantili durdurma: {r}")
    j.tasks.items.clear()
    check(not N.active() and N.stopped_after(created), "durdurmadan önce başlamış yorum sonradan söylenmez")
    check(N.handle("anlatma") is None, "kapalıyken durdurma sözü bir şey yapmaz")

    from soul import self_control
    j.scheduler.add_job("Video yorumu", interval_sec=21)
    N.note_started(21)
    with patch("core.live_voice.generate_live_reaction", return_value="Peki, bıraktım."):
        res = self_control.apply("Tamam anlatma artık.")
    check(res and res["kind"] == "narration_stop" and res["reply"] == "Peki, bıraktım." and not N.active(),
          "self_control: model beklenmeden durdurur, Lucy kendi sözüyle kabul eder")
    j.scheduler.add_job("Video yorumu", interval_sec=21)
    res = self_control.apply("sessiz ol")
    check(res and res["kind"] == "quiet" and not N.active(), "karar 7: sessiz ol / sus artık anlatımı da durdurur")
    N.bind(None)


def commentary_tool_text():
    src = (ROOT / "core" / "brain_exec.py").read_text(encoding="utf-8")
    check("0.35 if narrate" in src and "birkaç saniye içinde" in src and "narration.note_started" in src,
          "anlatım ~20 sn'de bir, hemen başlar, gerçek zamanı söyler")
    check("İlk yorum yaklaşık 1 dk sonra, ardından her" not in src, "eski yanlış metin kalmadı")
    dl = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("narration.stopped_after" in dl, "durdurulmuş anlatımın geç gelen sonucu düşer")


def monitors_and_clipboard():
    from tools import window_state as W

    with patch.object(W, "visible_by_monitor", return_value=[("ana monitör", "Video - YouTube - Opera"),
                                                               ("diğer monitör", "Claude")]):
        line = W.monitors_line()
    check("YouTube" in line and "Claude" in line and "arka planda" in line, f"iki monitörde görünenler: {line}")
    with patch.object(W, "visible_by_monitor", return_value=[("ana monitör", "Claude")]):
        check(W.monitors_line() == "", "tek monitörde satır yok")
    check(not (ROOT / "core" / "clipboard_watcher.py").exists(), "pano izleyicisi kaldırıldı")
    from core import brain_policy
    from core.brain_tools import BUILTIN_TOOL_DEFINITIONS
    names = {d["function"]["name"] for d in BUILTIN_TOOL_DEFINITIONS}
    check(not ({"clipboard_get", "clipboard_set"} & names), "pano araçları modele sunulmuyor")
    check("clipboard_get" not in brain_policy.AUTONOMOUS_TOOLS, "politikada pano yok")
    from core import brain_prompts
    check("SADE ANLATIM" in brain_prompts.TOOL_SYSTEM_ADDON and "logs/system.log" in brain_prompts.TOOL_SYSTEM_ADDON,
          "sade anlatım + kendi kayıtların yolu")


def main():
    ctrl_c()
    fish_not_disabled_on_barge_in()
    router_request()
    approval_in_human_words()
    no_premature_done()
    restore_tool()
    narration_authority()
    commentary_tool_text()
    monitors_and_clipboard()
    print(f"CANLI TEST 3B DUZELTMELERI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
