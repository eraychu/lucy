"""CT1 Task 9 (B8): doğrulanmış tek adımlı yerel araç turunda denetçi israftır; aramada "yeni bilgi yok" kanıtı.

Kayıt (canlı test 1):
- 20:04:11–20:04:25 Eray "Kuzum, masa üstüne bir tane dnm.txt dosyası açıp onu siler misin sonra?" → `write_file` +
  `delete_file`, toplam 16.97 sn; bunun 9.38 sn'si denetçi ("[DENETİM] Cevap onaylandı (puan 100)").
- 20:08:53–20:09:28 18 `web_search` (her turda 2 paralel), 166k token; gözlemci "araç kullanımı aşırı".
Doğrusu: araç kendi sonucunu doğrular ("(doğrulandı)" damgası, önizlemenin ilk 140 karakterinde); turdaki her yan
etkili araç doğrulanmışsa ve gözlemci anomali görmediyse denetçi çağrılmaz (kalite kısılmaz, israf kesilir — §19A).
Aynı kaynakları getiren arama "YENİ BİLGİ YOK" kanıtıyla döner (sayaç değil; plan kalitesi — ADR-044).
Gerçek masaüstü yok: geçici klasör (JARVIS_KNOWN_DESKTOP), Geri Dönüşüm Kutusu çağrısı sahte; ağ yok (arama sahte).
"""
import logging
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="ct1_waste_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))

import config.settings  # noqa: E402,F401 — .env'i yükler; anahtarlar SONRA temizlenir

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

PASS = 0
DNM = "Kuzum, masa üstüne bir tane dnm.txt dosyası açıp onu siler misin sonra?"
OPERA = "Bir de opera penceresini kapatır mısın?"
DESK = TMP / "Masaüstü"
DESK.mkdir(parents=True, exist_ok=True)
os.environ["JARVIS_KNOWN_DESKTOP"] = str(DESK)
_REAL_RUN = subprocess.run


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _head(text) -> str:
    """Olay önizlemesi (beyin: boşluk sadeleşir, ilk 140 karakter)."""
    return " ".join(str(text or "").split())[:140]


def _fake_recycle(cmd, **kw):
    """Sahte Geri Dönüşüm Kutusu çağrısı: hedef yerinden kalkar (taşındı taklidi)."""
    target = (kw.get("env") or {}).get("LUCY_DEL_PATH")
    if not target:
        # Yalnız geri dönüşüm çağrısını sahtele: platform.system() gibi ilgisiz alt süreçler gerçek kalsın.
        return _REAL_RUN(cmd, **kw)
    p = Path(target)
    if p.is_dir():
        p.rmdir()
    else:
        p.unlink()
    return SimpleNamespace(stdout="", stderr="", returncode=0)


# ---------------------------------------------------------------- tool_result.verified
def verified_helper():
    from core import tool_result as T

    check(T.verified("KAPANDI (doğrulandı): 1 pencere", "close_app"), "damga → doğrulanmış")
    check(T.verified("SİLİNDİ (DOĞRULANDI): x", "delete_file"), "Türkçe katlama (büyük harf damga)")
    check(not T.verified("DOĞRULANAMADI: 0/1 pencere kapandı", "close_app"), "doğrulanamadı → değil")
    check(not T.verified("Başarılı: 'x' yazıldı (5 karakter).", "write_file"), "damgasız başarı → değil")
    check(not T.verified("DOSYA YAZMA HATASI: doğrulandı.txt", "write_file"), "hata metnindeki sözcük sayılmaz")
    check(not T.verified("", "write_file") and not T.verified(None), "boş → değil")
    from core.agents import critic

    check(not hasattr(critic, "_verified") or critic._verified is T.verified,
          "denetçinin damga denetimi tek kaynaktan (tool_result.verified)")


# ---------------------------------------------------------------- write_file / delete_file
def write_file_dogrular():
    from core import tool_result as T
    from tools import local as L

    out = L.write_file("masaüstü/dnm.txt", "")
    check((DESK / "dnm.txt").exists() and "(doğrulandı)" in _head(out) and T.verified(_head(out), "write_file"),
          f"boş dnm.txt yazıldı ve doğrulandı: {out}")
    out = L.write_file("masaüstü/dnm.txt", "Merhaba Eray\nikinci satır\r\nüçüncü")
    check("(doğrulandı)" in _head(out) and T.is_ok(out), f"çok satırlı içerik geri okunup doğrulandı: {out}")
    out = L.write_file("masaüstü/dnm.txt", "\nek satır", mode="append")
    check("(doğrulandı)" in _head(out) and (DESK / "dnm.txt").read_text(encoding="utf-8").endswith("ek satır"),
          f"ekleme de doğrulanır: {out}")
    deep = DESK / ("uzun_klasor_adi_" * 6) / ("daha_da_uzun_alt_klasor_" * 4)
    out = L.write_file(str(deep / "dnm.txt"), "x")
    check("(doğrulandı)" in _head(out), f"uzun yolda damga önizlemenin içinde (ilk 140): {_head(out)}")
    with patch.object(Path, "write_text", lambda self, *a, **k: 0):   # yazma diske inmedi taklidi
        out = L.write_file("masaüstü/hayalet.txt", "içerik")
    check(not T.verified(out, "write_file") and T.classify(out).status == "unverified",
          f"geri okunamayan yazma 'yazdım' sayılmaz: {out}")
    (DESK / "dnm.txt").write_text("eski", encoding="utf-8")
    real_write = Path.write_text
    with patch.object(Path, "write_text", lambda self, data, *a, **k: real_write(self, data[:-1], *a, **k)):
        out = L.write_file("masaüstü/dnm.txt", "yeni içerik")   # eksik yazıldı taklidi
    check(T.classify(out).status == "unverified", f"içerik eşleşmezse doğrulanamadı: {out}")


def delete_file_dogrular():
    from core import tool_result as T
    from tools import local as L

    if sys.platform != "win32":
        return
    (DESK / "dnm.txt").write_text("", encoding="utf-8")
    with patch("subprocess.run", _fake_recycle), patch.object(L, "_recycled", return_value=True):
        out = L.delete_file("masaüstü/dnm.txt")
    check(not (DESK / "dnm.txt").exists() and "(doğrulandı)" in _head(out) and T.verified(_head(out), "delete_file"),
          f"dnm.txt Geri Dönüşüm Kutusu'na gitti, doğrulandı: {out}")
    (DESK / "dnm.txt").write_text("", encoding="utf-8")
    with patch("subprocess.run", _fake_recycle), patch.object(L, "_recycled", return_value=False):
        out = L.delete_file("masaüstü/dnm.txt")
    check(T.classify(out).status == "unverified" and not T.verified(out, "delete_file"),
          f"yerinde yok ama kutuda da yok (kalıcı silinmiş olabilir) → doğrulanamadı: {out}")
    (DESK / "dnm.txt").write_text("", encoding="utf-8")
    with patch("subprocess.run", _fake_recycle), patch.object(L, "_recycled", return_value=None):
        out = L.delete_file("masaüstü/dnm.txt")   # kutu okunamadı (ağ / çıkarılabilir sürücü)
    check(T.is_ok(out) and not T.verified(out, "delete_file") and "denetlenemedi" in out
          and "geri alınabilir olduğunu söyleme" in out, f"kutu denetlenemezse damga yok, 'geri alınabilir' yok: {out}")
    (DESK / "dnm.txt").write_text("", encoding="utf-8")
    with patch("subprocess.run", lambda *a, **k: SimpleNamespace(stdout="", stderr="erişim reddedildi", returncode=1)):
        out = L.delete_file("masaüstü/dnm.txt")
    check(T.classify(out).status == "unverified" and (DESK / "dnm.txt").exists(), f"silinmediyse 'sildim' yok: {out}")


def recycle_record():
    """Geri Dönüşüm Kutusu kaydı ($I dosyası, Windows 10/11 sürüm 2) okunur — sahte kutu klasöründe."""
    import time
    from tools import local as L

    fake_bin = TMP / "bin"
    sid = fake_bin / "S-1-5-21-test"
    sid.mkdir(parents=True, exist_ok=True)
    target = DESK / "dnm.txt"
    path = str(target)
    raw = (path + "\x00").encode("utf-16-le")
    rec = (2).to_bytes(8, "little") + (0).to_bytes(8, "little") + (0).to_bytes(8, "little") \
        + (len(path) + 1).to_bytes(4, "little") + raw
    since = time.time()
    (sid / "$IABC123.txt").write_bytes(rec)
    check(L._recycled(target, since, bin_root=fake_bin) is True, "kutuda kaydı olan yol bulunur")
    check(L._recycled(DESK / "baska.txt", since, bin_root=fake_bin) is False, "kaydı olmayan yol bulunmaz")
    check(L._recycled(target, since + 3600, bin_root=fake_bin) is False, "eski kayıt bu silmenin kanıtı değil")
    check(L._recycled(target, since, bin_root=TMP / "yok") is None, "kutu okunamıyorsa bilinmiyor (None)")


# ---------------------------------------------------------------- web: yeni bilgi yok
class _FakeDDGS:
    urls: list = []

    def __init__(self, timeout=8):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def text(self, query, region=None, max_results=4):
        return [{"title": f"{query} {i}", "body": "fiyat bilgisi", "href": u} for i, u in enumerate(self.urls)]


def ayni_kaynak_yeni_bilgi_yok():
    from core import tool_result as T
    from core.turn import lane as LN, provenance as PV
    from tools import web as W

    same = [f"https://magaza{i}.example/rtx-5070" for i in range(4)]
    other = [f"https://forum{i}.example/rtx-5070-fiyat" for i in range(4)]
    prefix = "YENİ BİLGİ YOK:"

    def search(q, urls, fx=None):
        _FakeDDGS.urls = urls
        with patch.object(W, "DDGS", _FakeDDGS), patch.object(W, "_fetch_live_fx", return_value=fx), \
                patch.object(W, "_fetch_live_weather", return_value=None):
            return W.search_web_live(q, max_results=4)

    PV.begin_turn(None)   # kullanıcı turu (beyin `ask` → tool_guard.begin_turn)
    first = search("RTX 5070 fiyatı", same)
    check(not first.startswith(prefix) and "magaza0" in first, f"ilk arama yeni bilgi: {first[:80]}")
    second = search("RTX 5070 en ucuz nerede", same)
    check(second.startswith(W.NO_NEW_INFO) and second.startswith(
        "YENİ BİLGİ YOK: bu arama öncekilerle aynı kaynakları getirdi. Aramayı tekrarlama; bir kaynağı oku ya da "
        "elindekiyle cevabı yaz.\n"), f"aynı 4 kaynak → yeni bilgi yok: {second[:120]}")
    check(T.is_ok(second) and "magaza0" in second, "sınıflandırma ok kalır, sonuçlar yine verilir")
    third = search("RTX 5070 forum yorumları", other)
    check(not third.startswith(prefix), f"farklı kaynaklar → önek yok: {third[:80]}")
    mixed = search("RTX 5070 karşılaştırma", same[:2] + ["https://yeni.example/x"])
    check(not mixed.startswith(prefix), "bir tek yeni kaynak bile varsa önek yok")
    fx = search("dolar kaç TL", same, fx="[CANLI DÖVİZ PİYASASI]: 1 USD = 41.00 TL")
    check(not fx.startswith(prefix) and "CANLI DÖVİZ" in fx, "canlı kur satırı varken önek yok (canlı veri yenidir)")
    # Paralel havuz turun kutusunu taşır (beyin `lane.pooled`): havuzda dönen tekrar da yakalanır.
    box = {}
    th = threading.Thread(target=LN.pooled(lambda _: box.setdefault("v", search("RTX 5070 indirim", other)),
                                           SimpleNamespace(_agent_task_id="")), args=(None,))
    th.start()
    th.join(10)
    check(box.get("v", "").startswith(prefix), "paralel havuzdaki arama da aynı tur kutusunu görür")
    PV.begin_turn(None)
    check(not search("RTX 5070 fiyatı", same).startswith(prefix), "yeni kullanıcı turu temiz başlar (tur kapsamı)")

    # Arka plan görevleri (`task_scope`, ayrı iş parçacığı): her görev kendi kapsamı; görevler arasında paylaşılmaz.
    def task(urls_list):
        out = []

        def run():
            with PV.task_scope(None):
                out.extend(search(f"görev araması {i}", u) for i, u in enumerate(urls_list))
        t = threading.Thread(target=run)
        t.start()
        t.join(10)
        return out

    r1 = task([same, same])
    r2 = task([same])
    check(not r1[0].startswith(prefix) and r1[1].startswith(prefix), "görev içinde tekrar kanıtı")
    check(not r2[0].startswith(prefix), "başka görev öncekinin kaynaklarını 'görülmüş' saymaz")
    PV.adopt(None)   # hiçbir kapsam yok → önek yok (yanlış "elindekiyle yaz" denmez)
    check(not search("RTX 5070 fiyatı", same).startswith(prefix) and
          not search("RTX 5070 fiyatı", same).startswith(prefix), "kapsamsız aramada önek eklenmez")
    PV.begin_turn(None)
    for i in range(6):   # sayaç yok: farklı kaynak getiren aramalar hiç kısılmaz
        r = search(f"RTX 5070 kaynak {i}", [f"https://k{i}-{n}.example" for n in range(4)])
        check(not r.startswith(prefix), "yenilik varsa önek yok (sayaç değil)")
    PV.adopt(None)


# ---------------------------------------------------------------- beyin kapısı
def _lane_mod():
    import importlib.util

    spec = importlib.util.spec_from_file_location("_lane_ct1w", ROOT / "tests" / "understanding_lane_test.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class _TC:
    def __init__(self, i, name, args="{}"):
        self.id = f"c{i}"
        self.function = SimpleNamespace(name=name, arguments=args)


class _ToolMsg:
    def __init__(self, calls):
        self.content = ""
        self.tool_calls = calls

    def model_dump(self, exclude_none=True):
        return {"role": "assistant", "content": "", "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
            for c in self.tool_calls]}


def _turn(message, rounds, results, hedefler, summary=None):
    """Sahte beyin turu: model sırayla `rounds` araç çağrılarını yapar, sonra düz cevap verir. Araç sonuçları
    `results` (ad → metin ya da çağrılabilir). Denetçi sahte: (çağrı sayısı, add_stage kayıtları, log satırları)."""
    from core import agent_events as E
    from core import brain as B
    from core.agents.critic import Verdict

    real_emit = E.emit
    M = _lane_mod()
    j = M._fake_jarvis(lambda *a, **k: "", [])
    msgs = [_ToolMsg([_TC(i * 10 + k, n, a) for k, (n, a) in enumerate(r)]) for i, r in enumerate(rounds)]
    seen = []

    def create(**kw):
        seen.append(kw)
        msg = msgs[len(seen) - 1] if len(seen) <= len(msgs) else M._Msg("Oluşturdum ve sildim, ikisi de doğrulandı.")
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._needs_approval = lambda name, args: False

    def tool(name, args, question="", on_approval=None):
        r = results[name]
        return r(**args) if callable(r) else r

    j._execute_tool = tool
    critic = MagicMock(return_value=Verdict(accepted=True, score=100))
    stages = []
    lines = []

    class _H(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())

    lg = logging.getLogger("jarvis.critic")
    h = _H(level=logging.INFO)
    lg.addHandler(h)
    old_level, old_disable = lg.level, logging.root.manager.disable
    lg.setLevel(logging.INFO)
    logging.disable(logging.NOTSET)
    a = M.A(hedefler=hedefler)
    obs_patch = patch("core.agents.observer.summary", return_value=summary) if summary is not None else None

    def run():
        ctx = [patch("core.agent_events.emit", real_emit), patch("core.agents.critic.evaluate", critic),
               patch("core.agents.observer.second_opinion", return_value=None), patch.object(B, "save_skill"),
               patch("core.metrics.add_stage", lambda n, s: stages.append((n, s)))]
        if obs_patch is not None:
            ctx.append(obs_patch)
        for c in ctx:
            c.start()
        try:
            return j.ask(message, anlam_box=M.box(a))
        finally:
            for c in reversed(ctx):
                c.stop()

    try:
        out, _save = M._patched(run)
    finally:
        lg.removeHandler(h)
        lg.setLevel(old_level)
        logging.disable(old_disable)
    return out, critic.call_count, stages, lines


def dnm_txt_denetcisiz():
    from tools import local as L

    if sys.platform != "win32":
        return
    rounds = [[("write_file", '{"path": "masaüstü/dnm.txt", "content": ""}')],
              [("delete_file", '{"path": "masaüstü/dnm.txt"}')]]
    (DESK / "dnm.txt").unlink(missing_ok=True)  # isolate creation from prior failed deletion fixture
    results = {"write_file": L.write_file, "delete_file": L.delete_file}
    with patch("subprocess.run", _fake_recycle), patch.object(L, "_recycled", return_value=True), \
            patch("memory.agent_journal.cleanup") as cleanup:
        out, n, stages, lines = _turn(DNM, rounds, results,
                                      [{"eylem": "oluştur", "nesne": "masaüstünde dnm.txt", "yetenek": "dosya"},
                                       {"eylem": "sil", "nesne": "dnm.txt", "yetenek": "silme"}])
    check(n == 0, f"doğrulanmış yazma + silme turunda denetçi ÇAĞRILMAZ (9.38 sn israf): {n}")
    check(("critic_skipped", 0) in stages and not any(s[0] == "critic" for s in stages),
          f"SÜRE satırında critic yok, critic_skipped var: {stages}")
    check(any("[DENETİM] atlandı: doğrulanmış araç sonuçları" in ln for ln in lines), f"log satırı: {lines}")
    check(not (DESK / "dnm.txt").exists() and out, f"iş gerçekten yapıldı, cevap var: {out!r}")
    check(cleanup.called, "denetçisiz kabulde de geri alma yedekleri temizlenir (disk şişmez)")


def hedef_sayisi_ve_kanit():
    """I1: atlama Anlama'nın hedefleriyle sınırlı (yapısal alan, ADR-043): istenen işin bir kısmı hiç yapılmadıysa
    denetçi görür; anlam yoksa denetçi çalışır. M3: beynin çağırdığı her yan etkili araç doğrulanmış kanıtta olmalı."""
    from core import agent_events as E
    from core.agents import critic
    from core.brain_agent import _critic_needless

    w = "Başarılı (doğrulandı): 'dnm.txt' yazıldı (0 karakter)."
    d = "SİLİNDİ (doğrulandı): Geri Dönüşüm Kutusu'nda, geri alınabilir — dnm.txt"
    rounds = [[("write_file", '{"path": "masaüstü/dnm.txt", "content": ""}')],
              [("delete_file", '{"path": "masaüstü/dnm.txt"}')]]
    _, n, _, _ = _turn(DNM, rounds, {"write_file": w, "delete_file": d},
                       [{"eylem": "oluştur ve sonra sil", "nesne": "masaüstünde dnm.txt", "yetenek": "dosya"}])
    check(n == 0, f"tek hedef ('oluştur ve sil') + 2 doğrulanmış eylem → atlanır: {n}")
    _, n, stages, _ = _turn(DNM + " Sonra da Opera'yı kapat.", rounds, {"write_file": w, "delete_file": d},
                            [{"eylem": "oluştur", "nesne": "dnm.txt", "yetenek": "dosya"},
                             {"eylem": "sil", "nesne": "dnm.txt", "yetenek": "silme"},
                             {"eylem": "kapat", "nesne": "Opera", "yetenek": "uygulama"}])
    check(n == 1 and ("critic_skipped", 0) not in stages, f"3 hedef + 2 doğrulanmış eylem → denetçi çalışır: {n}")

    real_emit = E.emit
    tid = E.new_task_id("turn")
    with patch("core.agent_events.emit", real_emit):
        E.emit("tool_finished", task_id=tid, name="write_file", ok=True, status="ok", preview=w)
        E.emit("tool_finished", task_id=tid, name="delete_file", ok=True, status="ok", preview=d)
    M = _lane_mod()
    two = M.box(M.A(hedefler=[M.H("dosya", "oluştur", "dnm.txt"), M.H("silme", "sil", "dnm.txt")]))
    with patch("core.metrics.add_stage"), patch("memory.agent_journal.cleanup"):
        check(_critic_needless(tid, two, ["write_file", "delete_file"]), "anlam + kanıt tam → atlanır")
        check(not _critic_needless(tid, None, ["write_file", "delete_file"]), "anlam yok → denetçi çalışır")
        check(not _critic_needless(tid, M.box(None), ["write_file"]), "anlam alınamadı → denetçi çalışır")
        check(not _critic_needless(tid, M.box(M.A(hedefler=[]), ready=True), ["write_file"]),
              "hedefsiz anlam → denetçi çalışır")
        check(not _critic_needless(tid, two, ["write_file", "delete_file", "delete_file"]),
              "M3: beynin çağırdığı bir yan etkili aracın olayı yok → denetçi çalışır")
        check(not _critic_needless(tid, two, ["write_file", "delete_file", "close_app"]),
              "M3: olaysız başka yan etkili araç → denetçi çalışır")
        check(_critic_needless(tid, two, ["write_file", "see_screen", "delete_file"]),
              "okuma aracı kanıt sayımına girmez")
    ev = [{"name": "write_file", "ok": True, "preview": w}]
    check(not critic.verified_turn(ev, {}, goals=0, used=["write_file"]), "hedef sayısı 0 → atlanmaz")
    check(critic.verified_turn(ev, {}, goals=1, used=["write_file"]), "1 hedef, 1 doğrulanmış eylem → atlanır")


def dogrulanmamissa_denetci():
    rounds = [[("close_app", '{"name": "opera"}')]]
    out, n, stages, _ = _turn(OPERA, rounds, {"close_app": "DOĞRULANAMADI: 0/1 pencere kapandı; hâlâ açık: Opera."},
                              [{"eylem": "kapat", "nesne": "Opera", "yetenek": "uygulama"}])
    check(n == 1 and ("critic_skipped", 0) not in stages, f"doğrulanamayan kapatmada denetçi çalışır: {n} {stages}")
    # Sözleşmesiz yan etkili araç (PowerShell) damgası olsa bile güvenilmez: denetçi çalışır.
    rounds = [[("write_file", '{"path": "masaüstü/a.txt", "content": "x"}')],
              [("run_powershell", '{"command": "echo doğrulandı"}')]]
    _, n, _, _ = _turn(DNM, rounds, {"write_file": "Başarılı (doğrulandı): 'a.txt' yazıldı (1 karakter).",
                                     "run_powershell": "doğrulandı"},
                       [{"eylem": "oluştur", "nesne": "a.txt", "yetenek": "dosya"}])
    check(n == 1, f"sözleşmesiz araç çıktısındaki 'doğrulandı' denetçiyi atlatmaz: {n}")
    # Doğrulanmış kapatma: denetçi yok.
    _, n, _, _ = _turn(OPERA, [[("close_app", '{"name": "opera"}')]],
                       {"close_app": "KAPANDI (doğrulandı): 1 pencere — Opera"},
                       [{"eylem": "kapat", "nesne": "Opera", "yetenek": "uygulama"}])
    check(n == 0, f"doğrulanmış kapatmada denetçi yok: {n}")


def anomali_varsa_denetci():
    rounds = [[("write_file", '{"path": "masaüstü/dnm.txt", "content": ""}')],
              [("delete_file", '{"path": "masaüstü/dnm.txt"}')]]
    results = {"write_file": "Başarılı (doğrulandı): 'dnm.txt' yazıldı (0 karakter).",
               "delete_file": "SİLİNDİ (doğrulandı): dnm.txt — Geri Dönüşüm Kutusu'nda; geri alınabilir."}
    summary = {"task_id": "x", "tools": 2, "errors": 2, "seconds": 1.0,
               "anomalies": [{"code": "error_pile", "severity": "medium", "detail": "2 araç hatası üst üste"}]}
    _, n, stages, _ = _turn(DNM, rounds, results,
                            [{"eylem": "oluştur", "nesne": "dnm.txt", "yetenek": "dosya"}], summary=summary)
    check(n == 1 and ("critic_skipped", 0) not in stages, f"gözlemci anomali bildirdiyse denetçi çalışır: {n}")


def main():
    for fn in (verified_helper, write_file_dogrular, delete_file_dogrular, recycle_record, ayni_kaynak_yeni_bilgi_yok,
               dnm_txt_denetcisiz, hedef_sayisi_ve_kanit, dogrulanmamissa_denetci, anomali_varsa_denetci):
        fn()
    print(f"CT1 ISRAF TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
