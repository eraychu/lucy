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

    # CT1 B6: soru Lucy'nin kendi sözü (modelden); işin insan dilindeki hali (olay + yedek) `describe`'da.
    rm = A.describe("run_powershell", {"command": 'Remove-Item "C:\\Users\\E\\OneDrive\\Desktop\\Yeni Metin Belgesi (2).txt" '
                                                  '-Force; Test-Path "C:\\Users\\E\\OneDrive\\Desktop\\Yeni Metin Belgesi (2).txt"'})
    check("Yeni Metin Belgesi (2).txt" in rm and "KALICI" in rm and "geri alınamaz" in rm, f"kalıcı silme sorusu: {rm}")
    check(not any(x in rm for x in ("Remove-Item", "Test-Path", "C:\\", "OneDrive", "-Force", "run_powershell")),
          "ham komut/tam yol sesli okunmaz")
    com = A.describe("run_powershell", {"command": "$shell = New-Object -ComObject Shell.Application; $rb = $shell."
                                                   "Namespace(10); $rb.Items() | Select-Object -First 15"})
    check("Geri Dönüşüm Kutusu" in com and "$" not in com and "ComObject" not in com, f"COM komutu okunmaz: {com}")
    check("bir PowerShell komutu" in A.describe("run_powershell", {"command": "Get-Date"}), "bilinmeyen komut: genel etki")
    from tools.known_folders import known_folder   # Görev 7 (CT1 (j)): masaüstü YOL EŞİTLİĞİYLE (adı yetmez)
    wf = A.describe("write_file", {"path": str(known_folder("desktop") / "a.py")})
    # CT1 B6: dosya yolu yerine bilinen klasörün adı + tür (dosya adı harf harf okunmaz).
    check("masaüstüne bir kod dosyası" in wf and "C:\\" not in wf and "a.py" not in wf, f"dosya yolu yerine yer + tür: {wf}")


def no_premature_done():
    from core import live_voice as L

    # review A13 (2026-12-08): no word list judges her line any more; the call states the true situation instead.
    check(not hasattr(L, "claims_done"), "'bitti' kelime listesi kalktı (ADR-043)")
    seen = []

    def _fake(ctx):
        seen.append(ctx)
        return "Tamam, onaylıyor musun?"

    with patch.object(L, "_call_single", side_effect=_fake):
        out = L.generate_live_reaction("onay verdi", fallback="Tamam, yapıyorum.", forbid_done=True)
    check(out == "Tamam, onaylıyor musun?" and "henüz yapılmadı" in seen[0] and "onay verdi" in seen[0],
          f"onay öncesi olay: iş henüz yapılmadı olgusu çağrıda taşınır: {seen}")
    seen.clear()
    with patch.object(L, "_call_single", side_effect=_fake):
        L.generate_live_reaction("Eray bir şey söyledi")
    check("henüz yapılmadı" not in seen[0], "forbid_done yoksa olgu eklenmez")
    with patch.object(L, "_call_single", return_value="[SESSIZ]"):
        check(L.generate_live_reaction("onay verdi", fallback="Tamam, yapıyorum.", forbid_done=True) == "",
              "model susarsa söz yok, hazır cümle de yok")
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    # CT1 B1: onay sonrası "başlıyorum" dolgu sözü tamamen kalktı (uydurma "bitti" de doğamaz; ana cevap gelir).
    check("İşi ŞİMDİ başlatıyorsun" not in src and "devam ediyorsun.\", \"Tamam, yapıyorum.\"" not in src,
          "sesli onay yolunda dolgu/uydurma söz yok")


def _restore_fake_bin(L):
    """restore_file on a fake `$Recycle.Bin` ($I/$R pairs, format v2): finds by name, asks on several, verifies."""
    import struct
    import tempfile

    def rec(sid, ident, orig, ext, body="x"):
        raw = (orig + "\x00").encode("utf-16-le")
        (sid / f"$I{ident}{ext}").write_bytes(struct.pack("<qqq", 2, len(body), 0) + struct.pack("<i", len(orig) + 1) + raw)
        (sid / f"$R{ident}{ext}").write_text(body)

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        sid = td / "bin" / "S-1-5-21-test"
        sid.mkdir(parents=True)
        home = td / "home"
        home.mkdir()
        rec(sid, "AAA", str(home / "api.txt"), ".txt", "one")
        rec(sid, "BBB", str(home / "notlar.md"), ".md")
        rec(sid, "CCC", str(home / "gone" / "x.txt"), ".txt")
        rec(sid, "DDD", str(home / "api.txt.bak"), ".bak")
        roots = [td / "bin"]
        r = L.restore_file("api.txt", _roots=roots)
        check(r.startswith("GERİ GETİRİLDİ (doğrulandı)") and (home / "api.txt").read_text() == "one"
              and not (sid / "$IAAA.txt").exists() and not (sid / "$RAAA.txt").exists(), f"kutudan geri geldi: {r}")
        rec(sid, "FFF", str(home / "api.txt"), ".txt", "two")
        r = L.restore_file("api.txt", _roots=roots)
        check(r.startswith("DOĞRULANAMADI") and (home / "api.txt").read_text() == "one" and (sid / "$RFFF.txt").exists(), f"yerinde başka öğe varken ezmez: {r}")
        r = L.restore_file("nope.md", _roots=roots)
        check(r.startswith("BULUNAMADI") and "notlar.md" in r and "Eray'a sor" in r, f"yok: {r}")
        r = L.restore_file("x.txt", _roots=roots)
        check(r.startswith("HATA") and "özgün klasörü artık yok" in r, f"klasör yoksa sorar: {r}")
        rec(sid, "EEE", str(home / "notlar.md"), ".md")
        r = L.restore_file("notlar", _roots=roots)
        check(r.startswith("DOĞRULANAMADI") and "birden fazla" in r, f"iki sürümde tahmin yok: {r}")
        r = L.restore_file("api.txt.bak", _roots=roots)
        check(r.startswith("GERİ GETİRİLDİ (doğrulandı)"), f"uzantısız-uzantı ayrımı: {r}")
        check(L._bin_find("zzz", [td / "missing"]) is None, "okunamayan kutu: eski COM yoluna düşülür")


def restore_tool():
    from core import brain_policy, tool_policy
    from core.brain_tools import BUILTIN_TOOL_DEFINITIONS as TOOL_DEFINITIONS
    from tools import local as L

    def fake(stdout):
        return type("R", (), {"stdout": stdout, "stderr": ""})()

    # Shell COM fallback (used only when no $Recycle.Bin folder is readable): the old protocol, mocked.
    nobin = patch.object(L, "_bin_find", return_value=None)
    nobin.start()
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
    nobin.stop()
    _restore_fake_bin(L)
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
    # ADR-043: durdurma isteğini Anlama çekirdeği anlar (kelime kalıbı yok); burada yalnız KESİN uygulama sınanır.
    check(not hasattr(N, "is_stop_request") and not hasattr(N, "handle"), "anlatımda kelime kalıbı kalmadı")
    created = _t.time()
    j.scheduler.add_job("Video yorumu", interval_sec=21)
    j.tasks.items.append(SimpleNamespace(id="T3", title="Video yorumu", status="running"))
    check(N.active() and "AÇIK" in N.prompt_line(), "açık anlatım bilinçte görünür")
    from core.understanding.schema import DurumDegisikligi as DD
    from soul import self_control
    self_control.apply_change(DD("anlatim_kapat"), "Tamam anlatmayı bırak.")
    check(j.tasks.cancelled == ["T3"] and not j.scheduler.jobs, "anlaşılmış durdurma garantili uygulanır")
    j.tasks.items.clear()
    check(not N.active() and N.stopped_after(created), "durdurmadan önce başlamış yorum sonradan söylenmez")
    j.scheduler.add_job("Video yorumu", interval_sec=21)
    self_control.apply_change(DD("sessizlik", kapsam="hepsi", siddet=0.9), "sessiz ol")
    check(not N.active(), "karar 7: sessiz ol / sus artık anlatımı da durdurur")
    N.bind(None)


def commentary_tool_text():
    src = (ROOT / "core" / "brain_exec.py").read_text(encoding="utf-8")
    check("narration.start(" in src, "anlatım aracı narration.start ile kipi açar (zamanlayıcı işi yok)")
    check("İlk yorum yaklaşık 1 dk sonra, ardından her" not in src, "eski yanlış metin kalmadı")
    dl = (ROOT / "mind" / "bg_events.py").read_text(encoding="utf-8")   # Task 0: arka plan bildirimleri burada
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
