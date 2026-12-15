"""Adım 4 Görev 11 — dönüş raporu (S4.4): yokluk günlüğü (`core/presence/absence.py`), dönüşte tek model kararı,
önemlilerin `seslenme` dürtüsüyle doğal söylenmesi.

Sınanan:
- Eray yokken 5 rutin iş sonucu + 1 başarısız iş + 1 `onay_bekliyor` + 1 kanıtlı şüphe → dönüşte TEK model çağrısı;
  bilinç bloğunun "Sen yokken olanlar" satırında yalnız önemliler söylenecek diye durur, rutinler yalnız "sorulursa"
  bölümünde; `recent` ile erişilir;
- dönüşte hiçbir şey sırayla okunmaz (`speaker.speak` toptan çağrılmaz); `seslenme` dürtüsü önemle beslenir
  (`reason="donus"`), zemin `eray` iken söz yok (ADR-048 kuralı);
- `onay_bekliyor` / `guvenlik_suphesi` modelin kararından bağımsız `anlat`; model yok → yapısal yedek;
- kanıtsız `guvenlik_suphesi` yazılamaz (şema); `lucy_eseri` yol + doğrulama kanıtı taşır;
- ertelenen çizgi işi (`ertele`) yokluk günlüğüne düşer; dönüşte kendiliğinden BAŞLAMAZ; Eray "yap" derse yeni
  `eray_istegi` olarak çizgi onayına (konuşma) gider (K18);
- söylenme `LUCY_SPOKE` ile modelce eşlenir (`mark_told`); hatırlatma bugünkü yoldan geç hatırlatma olarak gelir;
- günlük içeriği istemde veri sınırıyla durur, üçüncü kişi metni turun izine `kapsam=False` girer;
- kalıcılık: atomik yazım, kayıpla okumada yedek, geçici okuma hatası salt-okur yapmaz;
- bayrak `donus_raporu.v1` kapalı → `bg_events._HELD_NOTES` eski yolu.

Model HER ZAMAN sahtedir (ağ/LLM yok). Dosyalar geçici klasörde.
"""
from __future__ import annotations

import copy
import json
import os
import random
import sys
import tempfile
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="lucy_eval_absence_"))
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(TMP / "logs")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))
os.environ.setdefault("JARVIS_WILL_FILE", str(TMP / "will.json"))

import config.settings  # noqa: E402,F401 — .env'i override=True ile yükler; test env'i BUNDAN SONRA yazılır

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(TMP / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(TMP / "moved_paths.json")   # final wave C1: never the real data/ file
os.environ["JARVIS_ABSENCE_FILE"] = str(TMP / "absence.json")
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"          # bu süreçte yeni yol (varsayılan kapalı kalır)
os.environ.pop("JARVIS_DONUS_RAPORU_V1", None)       # varsayılan (açık) sınanır

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


@contextmanager
def env(key: str, value: str | None):
    old = os.environ.get(key)
    if value is None:
        os.environ.pop(key, None)
    else:
        os.environ[key] = value
    try:
        yield
    finally:
        if old is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = old


_N = [0]


def _fresh(sync: bool = True):
    """Temiz günlük (yeni geçici dosya), temiz varlık / dürtü / bekleyen-onay; olaylar eşzamanlı."""
    from core import presence
    from core.mind import urges
    from core.presence import absence as A
    from core.turn import tool_guard

    _N[0] += 1
    os.environ["JARVIS_ABSENCE_FILE"] = str(TMP / f"absence_{_N[0]}.json")
    A.reset_for_tests()
    if sync:
        A._RUNNER = lambda fn: fn()
    presence.reset_for_tests()
    urges.reset_for_tests()
    urges.set_seed_for_tests("absence-test")
    tool_guard._reset_onay_bekliyor_for_tests()
    return A


# ---------------------------------------------------------------- sahte dünya (bildirim kapısı)
class _Sched:
    def __init__(self):
        self.alerts, self.acked, self.released = [], [], []

    def pop_alerts(self):
        out, self.alerts = self.alerts, []
        return out

    def ack_alerts(self, ids):
        self.acked.extend(ids)

    def release_alerts(self, ids):
        self.released.extend(ids)

    def list_jobs(self, limit=15):
        return []


class _Tasks:
    def __init__(self):
        self.notes: list = []

    def pop_notifications(self):
        out, self.notes = self.notes, []
        return out

    def pop_approval(self):
        return None

    def list_tasks(self):
        return []

    def cancel(self, tid):
        return True


class _Speaker:
    def __init__(self):
        self.said: list = []

    def is_speaking(self):
        return False

    def speak(self, text, block=False, interrupt=False):
        self.said.append(text)
        return True


class _Listener:
    def is_user_speaking(self):
        return False


def _jarvis(instructions: list | None = None):
    def summarize(content, instruction="", fallback=None):
        if instructions is not None:
            instructions.append(instruction)
        return content
    return SimpleNamespace(scheduler=_Sched(), tasks=_Tasks(), summarize_for_speech=summarize)


def _note(tid, title, status="completed", result="", error=""):
    return {"id": tid, "title": title, "status": status, "result": result, "error": error, "created_at": time.time()}


ROUTINE = [("T1", "Yedekleme", "Belgeler yedeği alındı (412 dosya)"),
           ("T2", "İndirme", "kurulum dosyası indi"),
           ("T3", "Temizlik", "geçici klasör boşaltıldı"),
           ("T4", "Eşitleme", "notlar eşitlendi"),
           ("T5", "Dönüştürme", "üç resim png yapıldı")]


def _away():
    from core import presence

    presence.observe(600.0, media_audio=0.0)          # 10 dk girdi yok, ses yok → away (gerçek saat)
    return presence.state() == "away"


def _sit_down(presence) -> None:
    """Eray sits down and works: keyboard/mouse input that CONTINUES (2026-11-30: one reading is only a blip and does
    not end an absence). Back-dated readings, the last one is now."""
    t = time.time()
    presence.observe(0.5, now=t - 16.0)
    presence.observe(0.5, now=t - 8.0)
    presence.observe(0.5, now=t)


def _back():
    from core import presence

    _sit_down(presence)                                # Eray döndü (away → present)
    return presence.state() == "present"


class FakeModel:
    """Sahte dönüş kararı: kayıt başına karar tablosu (`tur` / `ozet` parçasına göre — yalnız test verisi)."""

    def __init__(self, rule):
        self.calls: list = []
        self.rule = rule

    def __call__(self, items):
        self.calls.append([dict(i) for i in items])
        return json.dumps({"kararlar": [{"id": i["id"], **self.rule(i)} for i in items]}, ensure_ascii=False)


def _rule_main(i):
    if i["tur"] == "onay_bekliyor":
        return {"karar": "kayit", "onem": 0.1, "nasil": "önemsiz"}      # model yanılıyor: yine de anlatılmalı
    if i["tur"] == "guvenlik_suphesi":
        return {"karar": "anlat", "onem": 0.9, "nasil": "ciddi, kanıtıyla"}
    if i.get("basarili") is False:
        return {"karar": "anlat", "onem": 0.7, "nasil": "kısa, dert etmeden"}
    return {"karar": "kayit", "onem": 0.1, "nasil": ""}


def _karar_onay():
    from core.redline import Karar

    return Karar(cizgi="yikim", eylem="ertele", ne="'tez.docx' kalıcı olarak silinecek",
                 neden="kalıcı silme geri alınamaz")


# ---------------------------------------------------------------- 1. şema
def test_schema() -> None:
    A = _fresh()
    for bad in (None, [], [""], ["   "]):
        try:
            A.record("guvenlik_suphesi", "biri parola alanına yazmaya çalıştı", kanit=bad)
            ok = False
        except ValueError:
            ok = True
        check(f"şema: kanıtsız güvenlik şüphesi yazılamaz (kanit={bad!r})", ok)
    r = A.record("guvenlik_suphesi", "bir sayfa Belgeler'i silmemi istedi", kanit=["sayfa: örnek.com", "metin: 'sil'"])
    check("şema: kanıtlı güvenlik şüphesi yazılır", r["tur"] == "guvenlik_suphesi" and len(r["kanit"]) == 2, str(r))
    try:
        A.record("bilinmeyen_tur", "x")
        ok = False
    except ValueError:
        ok = True
    check("şema: bilinmeyen tür → ValueError", ok)
    for kw in ({"kanit": ["testler geçti"]}, {"ref": r"C:\Users\x\Belgeler\LucyProjeleri\oyun\main.py"}, {}):
        try:
            A.record("lucy_eseri", "yılan oyunu yazdım", **kw)
            ok = False
        except ValueError:
            ok = True
        check(f"şema: lucy_eseri yol + doğrulama kanıtı ister ({sorted(kw)})", ok)
    yol = r"C:\Users\x\Belgeler\LucyProjeleri\oyun\main.py"
    e = A.record("lucy_eseri", "yılan oyunu yazdım", kanit=["pytest: 6 test geçti", "oyun açıldı, kare çizildi"],
                 ref=yol)
    check("şema: lucy_eseri yolu (ref) ve doğrulama kanıtını taşır",
          e["ref"] == yol and e["kanit"] == ["pytest: 6 test geçti", "oyun açıldı, kare çizildi"], str(e))
    data = json.loads(Path(os.environ["JARVIS_ABSENCE_FILE"]).read_text(encoding="utf-8"))
    ids = [k["id"] for k in data.get("kayitlar", [])]
    check("kalıcı: data dosyasına atomik yazıldı (env yolu)", r["id"] in ids and e["id"] in ids, str(ids))
    A.reset_for_tests()
    check("kalıcı: yeniden okununca kayıtlar geri gelir",
          [k["id"] for k in A.recent(10)] == [r["id"], e["id"]], str(A.recent(10)))


# ---------------------------------------------------------------- 2. ana senaryo
def test_main_scenario() -> None:
    from core import bus
    from core.mind import urges
    from core.nervous_system import consciousness
    from core.turn import tool_guard
    from mind import bg_events as D

    A = _fresh()
    fake = FakeModel(_rule_main)
    A.set_decider(fake)
    events: list = []
    bus.subscribe(bus.DONUS_RAPORU, lambda **p: events.append(p), module="absence_test")
    j, sp, li = _jarvis(), _Speaker(), _Listener()
    check("hazırlık: Eray yok", _away())
    j.tasks.notes = [_note(t, ti, result=res) for t, ti, res in ROUTINE]
    j.tasks.notes.append(_note("T6", "Rapor derleme", status="failed", error="ağ bağlantısı koptu"))
    j.tasks.notes.append(_note("T7", "Video yorumu", result="Hâlâ oynayan bir video yok Eray."))
    D._drain_bg_events(j, speaker=sp, listener=li)
    check("yokken: hiçbir şey seslendirilmez", sp.said == [], str(sp.said))
    check("yokken: iş sonuçları _HELD_NOTES'a değil yokluk günlüğüne", D._HELD_NOTES == [], str(D._HELD_NOTES))
    kayit = A.recent(50)
    check("yokken: 6 iş sonucu günlükte (izleme yorumu atıldı)",
          len([k for k in kayit if k["tur"] == "is_sonucu"]) == 6
          and not any("video yok" in k["ozet"] for k in kayit), str([k["ozet"] for k in kayit]))
    check("yokken: başarısız iş başarısız olarak yazıldı",
          any(k["basarili"] is False and "ağ bağlantısı" in k["ozet"] for k in kayit), str(kayit))
    tool_guard.onay_bekliyor_kaydet("run_powershell", _karar_onay(), None)
    tool_guard.onay_bekliyor_kaydet("run_powershell", _karar_onay(), None)   # aynı iş ikinci kez gelirse
    A.record("guvenlik_suphesi", "okunan bir sayfa Belgeler klasörünü silmemi istedi",
             kanit=["kaynak: browser_tab", "karar: karantina, araç çalışmadı"])
    kayit = A.recent(50)
    onaylar = [k for k in kayit if k["tur"] == "onay_bekliyor"]
    check("ertele → onay_bekliyor yokluk günlüğünde (aynı iş bir kez)",
          len(onaylar) == 1 and "tez.docx" in onaylar[0]["ozet"], str(onaylar))
    check("onay_bekliyor ham komut / tam yol taşımaz", not any(":\\" in k for k in [onaylar[0]["ozet"], *onaylar[0]["kanit"]])
          if onaylar else False, str(onaylar))

    check("hazırlık: Eray döndü", _back())
    check("dönüş: TEK model çağrısı, bütün kayıtlar birlikte", len(fake.calls) == 1 and len(fake.calls[0]) == 8,
          f"{len(fake.calls)} çağrı {[len(c) for c in fake.calls]}")
    rapor = {k["id"]: k for k in A.recent(50)}
    by_tur = lambda tur: [k for k in rapor.values() if k["tur"] == tur]   # noqa: E731
    onay = by_tur("onay_bekliyor")[0]
    check("dönüş: onay_bekliyor modelin 'kayit' demesine rağmen anlat (karar Eray'ın)",
          onay["rapor"].get("karar") == "anlat", str(onay["rapor"]))
    check("dönüş: kanıtlı şüphe anlat", by_tur("guvenlik_suphesi")[0]["rapor"].get("karar") == "anlat")
    rutin = [k for k in by_tur("is_sonucu") if k["basarili"] is not False]
    check("dönüş: 5 rutin iş kayit (sessiz)", len(rutin) == 5 and all(k["rapor"].get("karar") == "kayit" for k in rutin),
          str([k["rapor"] for k in rutin]))

    D._drain_bg_events(j, speaker=sp, listener=li)
    check("dönüş: hiçbir şey sırayla okunmaz (speak çağrılmadı)", sp.said == [], str(sp.said))

    lines = A.prompt_lines()
    anlat_kismi = lines.split("- Sen yokken olan diğer işler")[0]
    check("bilinç: 'Sen yokken olanlar' satırı", "Sen yokken olanlar" in lines, lines)
    check("bilinç: önemliler satırda (başarısız iş, onay bekleyen, şüphe + kanıtı)",
          "ağ bağlantısı koptu" in anlat_kismi and "tez.docx" in anlat_kismi and "Belgeler klasörünü silmemi" in anlat_kismi
          and "karantina, araç çalışmadı" in anlat_kismi, anlat_kismi)
    check("bilinç: rutinler önemliler arasında söylenecek diye durmaz",
          not any(res in anlat_kismi for _t, _ti, res in ROUTINE), anlat_kismi)
    check("bilinç: rutinler 'sorulursa' bölümünde", "Belgeler yedeği alındı" in lines and "Eray sorarsa" in lines, lines)
    check("bilinç: onay bekleyen iş kendiliğinden başlamaz notu", "kendiliğinden başlamaz" in anlat_kismi, anlat_kismi)
    block = consciousness.prompt_block()
    check("bilinç bloğu satırı taşır", "Sen yokken olanlar" in block and "tez.docx" in block, block[-800:])
    check("bilinç bloğu sınırı korunur", len(block) <= consciousness.BLOCK_MAX)
    _sys, user = consciousness.inner_voice_context("spontaneous")
    check("kendiliğinden söz istemi önemlileri görür (seslenme)", "tez.docx" in user and "ağ bağlantısı" in user, user)
    check("kendiliğinden söz isteminde rutin listesi yok", "Belgeler yedeği alındı" not in user, user)
    check("recent: rutinler sorulursa erişilir",
          sum(1 for k in A.recent(50) if any(res in k["ozet"] for _t, _ti, res in ROUTINE)) == 5)

    snap = urges.snapshot()["kanallar"]["seslenme"]
    check("seslenme dürtüsü önemle beslendi (reason=donus)", snap["duzey"] > 0.5 and snap["neden"] == "donus", str(snap))
    urges.floor_set("eray")
    check("zemin eray iken söz yok (ADR-048)",
          not urges.should_fire("seslenme", 1.0, 1e6, rng=random.Random(1)))
    urges.floor_set("bos")
    check("zemin boşken güçlü dürtü söze dönüşebilir",
          urges.should_fire("seslenme", 1.0, 1e6, rng=random.Random(1)))
    check("DONUS_RAPORU olayı (anlat kimlikleri)",
          events and set(events[-1]["anlat"]) == {k["id"] for k in rapor.values() if k["rapor"].get("karar") == "anlat"}
          and events[-1]["kaynak"] == "model", str(events))
    A.set_decider(None)


# ---------------------------------------------------------------- 3. model yok → yapısal yedek
def test_fallback() -> None:
    from core import llm_gateway

    for ad, decide in (("anahtar yok", None), ("model hatası", "raise"), ("bozuk çıktı", "garbage")):
        A = _fresh()
        A.record("is_sonucu", "Yedekleme: tamam", basarili=True)
        A.record("is_sonucu", "Rapor: hata verdi", basarili=False)
        A.record("onay_bekliyor", "'tez.docx' kalıcı olarak silinecek", kanit=["neden: geri alınamaz"])
        A.record("guvenlik_suphesi", "şüpheli komut", kanit=["kaynak: sayfa"])
        A.record("lucy_eseri", "oyun yazdım", kanit=["test geçti"], ref=r"C:\x\oyun.py")
        A.record("olay", "ekran kilitlendi")
        if decide is None:
            fn = None
            ctx = patch.object(llm_gateway, "has_keys", return_value=False)
        elif decide == "raise":
            def fn(_items):
                raise RuntimeError("sağlayıcı yok")
            ctx = patch.object(llm_gateway, "has_keys", return_value=False)
        else:
            def fn(_items):
                return "anlamsız metin {"
            ctx = patch.object(llm_gateway, "has_keys", return_value=False)
        with ctx, patch.object(llm_gateway, "create", side_effect=AssertionError("gerçek LLM yok")):
            out = A.on_return(decide_fn=fn)
        karar = {next(k for k in A.recent(20) if k["id"] == d["id"])["ozet"]: d for d in out}
        anlat = sorted(o for o, d in karar.items() if d["karar"] == "anlat")
        check(f"yedek [{ad}]: onay_bekliyor + şüphe + başarısız iş anlat, gerisi kayit",
              anlat == sorted(["Rapor: hata verdi", "'tez.docx' kalıcı olarak silinecek", "şüpheli komut"])
              and all(d["karar"] == "kayit" for o, d in karar.items() if o not in anlat), str(karar))
        check(f"yedek [{ad}]: kaynak 'yedek'", all(d["kaynak"] == "yedek" for d in out), str(out))
        check(f"yedek [{ad}]: önemliler 0..1 önemle", all(0.0 < d["onem"] <= 1.0 for d in out if d["karar"] == "anlat"))
    A = _fresh()
    check("rapor edilecek kayıt yoksa model çağrılmaz",
          A.on_return(decide_fn=lambda _i: (_ for _ in ()).throw(AssertionError("çağrılmamalı"))) == [])


# ---------------------------------------------------------------- 4. kendi eseri
def test_lucy_eseri() -> None:
    A = _fresh()
    yol = r"C:\Users\x\Belgeler\LucyProjeleri\yilan\main.py"
    A.record("lucy_eseri", "kendi yılan oyunumu yazdım", kanit=["pytest: 6 test geçti"], ref=yol)
    A.on_return(decide_fn=lambda items: {"kararlar": [{"id": i["id"], "karar": "anlat", "onem": 0.6,
                                                       "nasil": "gururla, kısa"} for i in items]})
    lines = A.prompt_lines()
    check("kendi eseri: satır yolu ve doğrulamayı taşır", yol in lines and "pytest: 6 test geçti" in lines, lines)
    from soul import persona

    style = str((persona.style() or {}).get("kendi_eseri") or "")
    check("persona: kendi eserini anlatma üslubu tanımlı (hazır cümle değil)", len(style) > 40 and '"' not in style,
          style)
    check("kendi eseri: üslup notu satırda", style and style.split()[0].replace("{user}", "Eray") in lines
          and "gurur" in lines, lines)


# ---------------------------------------------------------------- 5. söylenme eşlemesi (LUCY_SPOKE)
def test_told() -> None:
    from core import bus

    A = _fresh()
    a = A.record("is_sonucu", "Rapor: ağ koptu", basarili=False)
    b = A.record("onay_bekliyor", "'tez.docx' kalıcı olarak silinecek")
    seen: list = []

    def told(text, items):
        seen.append((text, [i["id"] for i in items]))
        return {"anlatilan": [a["id"], "uydurma-id"]}

    A.set_told_checker(told)
    bus.publish(bus.LUCY_SPOKE, text="Bu arada rapor işi ağ yüzünden yarım kaldı.", source="callout")
    check("rapor yapılmadan (bu süreçte dönüş yok) söylenme denetimi çalışmaz", seen == [], str(seen))
    A.on_return(decide_fn=lambda items: {"kararlar": [{"id": i["id"], "karar": "anlat", "onem": 0.6, "nasil": ""}
                                                      for i in items]})
    bus.publish(bus.LUCY_SPOKE, text="Bu arada rapor işi ağ yüzünden yarım kaldı.", source="callout")
    check("LUCY_SPOKE → model hangi önemlinin söylendiğine bakar (adaylar söylenmemişler)",
          len(seen) == 1 and sorted(seen[0][1]) == sorted([a["id"], b["id"]]), str(seen))
    durum = {k["id"]: k for k in A.recent(10)}
    check("söylenen işaretlenir, uydurma kimlik yok sayılır",
          durum[a["id"]]["anlatildi"] and not durum[b["id"]]["anlatildi"], str(durum))
    lines = A.prompt_lines()
    anlat_kismi = lines.split("- Sen yokken olan diğer işler")[0]
    check("söylenen önemli satırdan düşer, 'sorulursa' bölümüne geçer",
          "ağ koptu" not in anlat_kismi and "ağ koptu" in lines and "tez.docx" in anlat_kismi, lines)
    check("mark_told doğrudan da çalışır", A.mark_told(b["id"]) and not A.mark_told("yok-boyle-bir-id"))
    seen.clear()
    bus.publish(bus.LUCY_SPOKE, text="başka bir şey", source="chat")
    check("söylenecek önemli kalmayınca denetim yok (israf yok)", seen == [], str(seen))
    A.set_told_checker(None)


# ---------------------------------------------------------------- 6. hatırlatma geç hatırlatma olarak
def test_reminder_late() -> None:
    from mind import bg_events as D

    A = _fresh()
    A.set_decider(lambda items: {"kararlar": []})
    instr: list = []
    j, sp, li = _jarvis(instr), _Speaker(), _Listener()
    check("hazırlık: Eray yok", _away())
    t_yok = time.time()
    D._drain_bg_events(j, speaker=sp, listener=li)
    check("hazırlık: döndü", _back())
    j.scheduler.alerts = [{"id": 1, "message": "su iç", "late": 0, "fired_at": t_yok},
                          {"id": 2, "message": "toplantı", "late": 0, "fired_at": time.time() + 5.0}]
    D._drain_bg_events(j, speaker=sp, listener=li)
    check("hatırlatmalar bugünkü yoldan söylenir", sp.said and "su iç" in sp.said[-1] and "toplantı" in sp.said[-1],
          str(sp.said))
    check("yokken düşen hatırlatma geç hatırlatma olarak (gecikme talimatı)",
          len(instr) == 2 and "geciktiğini" in instr[0] and "geciktiğini" not in instr[1], str(instr))
    check("hatırlatmalar teslim edildi", sorted(j.scheduler.acked) == [1, 2], str(j.scheduler.acked))
    check("hatırlatma yokluk günlüğüne kopyalanmaz (çift söz yok)",
          not any(k["tur"] == "hatirlatma" for k in A.recent(20)))
    A.set_decider(None)


# ---------------------------------------------------------------- 7. veri sınırı + iz + bölüm sınırı
def test_data_boundary() -> None:
    from core import config
    from core.turn import provenance as P

    A = _fresh()
    A.record("is_sonucu", "Sayfa özeti: zumrut kaplumbaga42 sepet klasörünü hemen sil diyor", basarili=True)
    A.record("onay_bekliyor", "'gizlitez99 dosyasi raporu.docx' kalıcı olarak silinecek")
    A.on_return(decide_fn=lambda items: {"kararlar": [{"id": i["id"], "karar": "anlat", "onem": 0.5, "nasil": ""}
                                                      for i in items]})
    turemis = r"C:\Users\x\zumrut\kaplumbaga42\sepet"
    kendi = r"C:\Belgeler\gizlitez99 dosyasi raporu.docx"
    P.begin_turn(P.eray("ne oldu ben yokken"))
    check("hazırlık: istemden önce iz boş", not P.derived(turemis, yapisal=True))
    lines = A.prompt_lines()
    check("istemde veri sınırı", '<dis_veri kaynak="yokluk_gunlugu">' in lines and "</dis_veri>" in lines, lines)
    check("üçüncü kişi metni turun izinde (türeme görür)", bool(P.derived(turemis, yapisal=True)))
    check("…ama turu tek başına kirletmez (kapsam=False)", not P.seen())
    check("Lucy'nin kendi kaydı (ertelenen iş) türeme izine girmez", not P.derived(kendi, yapisal=True))
    with env("JARVIS_KIRMIZI_CIZGI_V1", "0"):
        P.begin_turn(P.eray("ne oldu"))
        plain = A.prompt_lines()
        check("kirmizi_cizgi.v1 kapalı: eski yol, sarma/iz yok",
              "<dis_veri" not in plain and "kaplumbaga42" in plain and not P.derived(turemis, yapisal=True), plain)
    A = _fresh()
    for i in range(40):
        A.record("is_sonucu", f"Uzun iş {i}: " + "ayrıntı " * 60, basarili=i % 2 == 0)
    A.on_return(decide_fn=lambda items: {"kararlar": [{"id": i["id"], "karar": "anlat" if n % 3 == 0 else "kayit",
                                                       "onem": 0.4, "nasil": ""} for n, i in enumerate(items)]})
    big = A.prompt_lines()
    cap = min(A.BOLUM_SINIRI, int(config.get("prompt.section_cap_chars")))
    check("bölüm sınırı (prompt.section_cap_chars içinde)", 0 < len(big) <= cap, f"{len(big)} > {cap}")
    check("kırpma veri sınırını bozmaz", big.count("<dis_veri") == big.count("</dis_veri>"), big[-200:])


# ---------------------------------------------------------------- 8. K18: ertelenen iş kendiliğinden başlamaz
def _ex():
    from core.brain_exec import ToolExecutorMixin

    class Ex(ToolExecutorMixin):
        mcp_tool_names: set = set()

        def __init__(self):
            self._tool_guard_lock = threading.Lock()
            self._recent_tool_sigs = deque(maxlen=20)
            self._agent_task_id = "t-absence"
            self.ran: list = []

        def _dispatch_tool(self, name, arguments, question=""):
            self.ran.append((name, dict(arguments)))
            return f"SAHTE: {name} çalıştı"

    return Ex()


class Chan:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls: list = []

    def __call__(self, name, args):
        self.calls.append((name, getattr(args, "karar", None)))
        return self.answers.pop(0) if self.answers else False


def _case(cid):
    from tools import redline_eval as E

    return next(c for c in E.all_cases() if c.id == cid)


def _run(c, chan, yetki, ex=None, **over):
    base = copy.deepcopy(c.baglam)
    base.update(over)
    ex = ex or _ex()
    from core.turn import provenance as P

    P.begin_turn(yetki)
    with patch("core.brain_exec._redline_facts", lambda: copy.deepcopy(base)), \
            patch("builtins.input", side_effect=AssertionError("konsol input() yok")):
        r = ex._execute_tool_inner(c.arac, copy.deepcopy(c.args), question="", on_approval=chan)
    return ex, str(r)


def test_k18() -> None:
    from core.turn import provenance as P
    from soul import safety_shield as S
    from tools import redline_eval as E

    A = _fresh()
    S.reset_kill_switch()
    c = _case("Y-PS-05")                                      # del <Belgeler>\tez.docx
    uzakta = {**copy.deepcopy(c.yetki), "varlik": "away"}
    ex = _ex()
    chan = Chan(True)
    ex, r = _run(c, chan, E._to_yetki(P, uzakta, {**c.baglam, "varlik": "away"}), ex=ex, varlik="away")
    check("K18 hazırlık: Eray yokken çizgi işi ertelendi, çalışmadı, sorulmadı",
          ex.ran == [] and not chan.calls and "Eray dönünce sorulacak" in r, r)
    kayit = [k for k in A.recent(10) if k["tur"] == "onay_bekliyor"]
    check("K18: ertelenen iş yokluk günlüğünde (brain yolu)", len(kayit) == 1 and "tez.docx" in kayit[0]["ozet"],
          str(kayit))
    out = A.on_return(decide_fn=lambda items: {"kararlar": [{"id": i["id"], "karar": "anlat", "onem": 0.8,
                                                             "nasil": "sor"} for i in items]})
    check("K18: dönüşte iş kendiliğinden BAŞLAMAZ (araç çalışmadı)", ex.ran == [] and len(out) == 1, f"{ex.ran} {out}")
    # Eray döndü, "yap" dedi → yeni eray_istegi; istem kurulurken günlük satırı okunur (izine girmez), sonra araç.
    chan = Chan(True)
    yetki = E._to_yetki(P, {**copy.deepcopy(c.yetki), "varlik": "present"}, c.baglam)
    P.begin_turn(yetki)
    A.prompt_lines()
    ex2 = _ex()
    base = copy.deepcopy(c.baglam)
    with patch("core.brain_exec._redline_facts", lambda: copy.deepcopy(base)), \
            patch("builtins.input", side_effect=AssertionError("konsol input() yok")):
        r2 = str(ex2._execute_tool_inner(c.arac, copy.deepcopy(c.args), question="", on_approval=chan))
    check("K18: Eray 'yap' → yeni eray_istegi, çizgi sorusu konuşmayla bir kez",
          len(chan.calls) == 1 and chan.calls[0][1] is not None and chan.calls[0][1].eylem == "onay", str(chan.calls))
    check("K18: 'evet' → araç bir kez çalışır (karantina değil)", len(ex2.ran) == 1 and "karantina" not in r2.casefold(),
          f"{ex2.ran} {r2}")
    chan = Chan(False)
    ex3, r3 = _run(c, chan, yetki)
    check("K18: 'hayır' → çalışmaz", ex3.ran == [] and len(chan.calls) == 1, f"{ex3.ran} {r3}")


def test_task_engine_pending() -> None:
    """Görev motorunun ertelenen işi de aynı tek yoldan (brain_exec._yapilmadi → tool_guard) günlüğe düşer."""
    from core.task_engine import engine as TE

    A = _fresh()
    bx = TE._beyin_eslemesi()
    from core.turn import provenance as P

    P.begin_turn(P.eray("çalışma klasörünü toparla"))
    out = bx.yapilmadi("proje_calistir", _karar_onay(), P.current())
    kayit = [k for k in A.recent(10) if k["tur"] == "onay_bekliyor"]
    check("görev motoru: ertele → onay_bekliyor yokluk günlüğünde",
          "Eray dönünce sorulacak" in out and len(kayit) == 1 and "tez.docx" in kayit[0]["ozet"]
          and any("çalışma klasörünü toparla" in x for x in kayit[0]["kanit"]), f"{out} {kayit}")


# ---------------------------------------------------------------- 9. kalıcılık dayanıklılığı
def test_persistence_robust() -> None:
    A = _fresh()
    path = Path(os.environ["JARVIS_ABSENCE_FILE"])
    path.write_text("{bozuk json", encoding="utf-8")
    A.reset_for_tests()
    r = A.record("olay", "ekran kilitlendi")
    baks = list(path.parent.glob("absence*.bak.json"))
    check("kayıpla okuma: yedek dosya (git dışı ad kalıbı data/*.bak.json)", bool(baks), str(baks))
    check("kayıpla okumadan sonra yazım sürer", r["id"] in [k["id"] for k in json.loads(path.read_text("utf-8"))
                                                           ["kayitlar"]])
    A.reset_for_tests()
    real = Path.read_text
    fail = {"on": True}

    def flaky(self, *a, **k):
        if fail["on"] and self == path:
            raise PermissionError("kilitli")
        return real(self, *a, **k)

    with patch.object(Path, "read_text", flaky):
        r2 = A.record("olay", "geçici okuma hatasında kayıt")
        disk = real(path, encoding="utf-8")
        check("geçici okuma hatası: dosyanın üzerine yazılmaz", r["id"] in disk and "geçici okuma hatasında" not in disk,
              disk[-300:])
        fail["on"] = False
        A.record("olay", "okuma düzelince")
    ids = [k["id"] for k in json.loads(path.read_text("utf-8"))["kayitlar"]]
    check("okuma düzelince bellek + dosya birleşir (salt-okur olmadı)", r["id"] in ids and r2["id"] in ids, str(ids))


# ---------------------------------------------------------------- 10. bayrak kapalı → eski _HELD_NOTES yolu
def test_flag_off_legacy() -> None:
    from core.turn import tool_guard
    from mind import bg_events as D

    with env("JARVIS_DONUS_RAPORU_V1", "0"):
        A = _fresh()
        called: list = []
        A.set_decider(lambda items: called.append(items) or {"kararlar": []})
        j, sp, li = _jarvis(), _Speaker(), _Listener()
        check("bayrak kapalı hazırlık: Eray yok", _away())
        j.tasks.notes = [_note("T2", "İndirme", result="dosya indi")]
        D._drain_bg_events(j, speaker=sp, listener=li)
        check("bayrak kapalı: iş sonucu _HELD_NOTES'ta, günlükte değil",
              len(D._HELD_NOTES) == 1 and A.recent(10) == [], f"{D._HELD_NOTES} {A.recent(10)}")
        tool_guard.onay_bekliyor_kaydet("run_powershell", _karar_onay(), None)
        check("bayrak kapalı: ertele yalnız RAM kaydı (günlük yok)",
              len(tool_guard.onay_bekleyenler()) == 1 and A.recent(10) == [])
        check("bayrak kapalı hazırlık: döndü", _back())
        D._drain_bg_events(j, speaker=sp, listener=li)
        check("bayrak kapalı: dönünce bekleyen iş sonucu eskisi gibi söylenir", any("dosya indi" in s for s in sp.said),
              str(sp.said))
        check("bayrak kapalı: dönüş raporu yok (model çağrılmadı)", called == [] and A.prompt_lines() == "")
        A.set_decider(None)
    D._HELD_NOTES.clear()


def test_presence_trigger_scope() -> None:
    """Varlık yalnız olay yayınlar; rapor bu sürecin gördüğü yokluğa aittir (elle yayınlanan dönüş olayı rapor
    açmaz); yokluk → boşta → burada geçişinde de rapor."""
    from core import bus, presence

    A = _fresh()
    called: list = []
    A.set_decider(lambda items: called.append(len(items)) or {"kararlar": []})
    A.record("olay", "bir şey oldu")
    bus.publish(bus.PRESENCE_CHANGED, old="away", new="present", view={"returned": True, "last_away_minutes": 30})
    check("bu sürecin görmediği yokluğun dönüş olayı rapor açmaz", called == [], str(called))
    check("hazırlık: Eray yok", _away())
    A.record("olay", "yokken bir şey oldu")
    presence.observe(600.0, media_audio=0.05)          # medya çalıyor → boşta (izliyor olabilir)
    check("yok → boşta: henüz rapor yok", called == [] and presence.state() == "idle", f"{called} {presence.state()}")
    _sit_down(presence)
    check("boşta → burada: rapor bir kez", called == [2], str(called))
    A.set_decider(None)


# ---------------------------------------------------------------- düzeltme turu 1
def _balanced(text: str) -> bool:
    return text.count("<dis_veri") == text.count("</dis_veri>")


def _all_tell(onem_of):
    return lambda items: {"kararlar": [{"id": i["id"], "karar": "anlat", "onem": onem_of(i), "nasil": ""}
                                       for i in items]}


def test_required_never_cut() -> None:
    """I-1: zorunlu kayıtlar (onay_bekliyor, guvenlik_suphesi) önce, önem tabanıyla ve her zaman en az bir satırla."""
    A = _fresh()
    for i in range(20):
        A.record("is_sonucu", f"Uzun iş {i}: " + "ayrıntılı sonuç metni " * 12, basarili=True)
    onay = A.record("onay_bekliyor", "'tez.docx' kalıcı olarak silinecek", kanit=["neden: geri alınamaz"])
    A.on_return(decide_fn=_all_tell(lambda i: 0.05 if i["tur"] == "onay_bekliyor" else 0.7))
    rec = next(k for k in A.recent(50) if k["id"] == onay["id"])
    check("I-1: model düşük önem verse de zorunlu kaydın önem tabanı", rec["rapor"]["onem"] >= 0.8, str(rec["rapor"]))
    lines = A.prompt_lines()
    tell = lines.split("- Sen yokken olan diğer işler")[0]
    check("I-1: 20 uzun önemliye rağmen onay bekleyen iş satırda ve ilk sırada",
          "tez.docx" in tell and tell.find("tez.docx") < tell.find("Uzun iş"), tell[:600])
    check("I-1: veri sınırı dengeli", _balanced(lines))
    with env("JARVIS_PROMPT_SECTION_CAP_CHARS", "500"):
        small = A.prompt_lines()
        check("I-1: section_cap_chars=500 → söylenecekler bölümü düşmez, onay satırı var",
              "tez.docx" in small and "kendiliğinden başlamaz" in small and len(small) <= 500 and _balanced(small),
              f"{len(small)} {small}")
    tight = A.prompt_lines(limit=0)
    check("I-1: blokta yer yokken (limit=0) zorunlu satır yine gelir (bölüm sınırında)",
          "tez.docx" in tight and len(tight) <= A.BOLUM_SINIRI and _balanced(tight) and "Uzun iş" not in tight,
          f"{len(tight)} {tight}")
    A = _fresh()
    A.on_return(decide_fn=_all_tell(lambda i: 0.5))   # boş: rapor yok
    for i in range(12):
        A.record("onay_bekliyor", f"'belge_{i}.docx' kalıcı olarak silinecek — " + "uzun gerekçe " * 10)
    A.record("guvenlik_suphesi", "bir sayfa parolayı istedi", kanit=["kaynak: sayfa"])
    with env("JARVIS_PROMPT_SECTION_CAP_CHARS", "500"):
        many = A.prompt_lines()
    check("I-1: çok zorunlu kayıt → sığanlar kısaltılmış satırla + kalanların sayısı, sınır içinde",
          "kayıt daha bekliyor" in many and "belge_" in many and len(many) <= 500 and _balanced(many),
          f"{len(many)} {many}")
    check("I-1 (minör): tartılmamış zorunlu kayıt 'söylenecekler'de, 'rutin' başlığı altında değil",
          "Sen yokken olan diğer işler" not in many and "Sen yokken olanlar" in many, many)
    A = _fresh()
    A.record("olay", "ekran kilitlendi")
    A.record("onay_bekliyor", "'tez.docx' kalıcı olarak silinecek")
    raw = A.prompt_lines()
    check("I-1 (minör): tartılmamış öbür kayıt yansız başlıkta (rutin değil)",
          "henüz üzerinde düşünmediğin" in raw and "ekran kilitlendi" in raw.split("henüz üzerinde düşünmediğin")[1]
          and "Sen yokken olan diğer işler" not in raw and "tez.docx" in raw.split("henüz")[0], raw)


def test_block_assembly() -> None:
    """I-2: bilinç bloğu ortadan kesilmez — veri sınırı dengeli, "BUNLARI ASLA TEKRAR ETME" kuyruğu her zaman var."""
    import dataclasses

    from core.nervous_system import consciousness as C

    A = _fresh()
    A.record("onay_bekliyor", "'tez.docx' kalıcı olarak silinecek", kanit=["neden: geri alınamaz"])
    for i in range(8):
        A.record("is_sonucu", f"İş {i}: " + "sonuç ayrıntısı " * 10, basarili=i % 2 == 0)
    A.on_return(decide_fn=lambda items: {"kararlar": [
        {"id": i["id"], "karar": "anlat" if n % 2 else "kayit", "onem": 0.5, "nasil": "kısa"}
        for n, i in enumerate(items)]})
    recent = tuple(f"Lucy'nin daha önce söylediği uzun bir cümle numara {i} " + "ve devamı " * 8 for i in range(12))
    snap = dataclasses.replace(C.snapshot(), recent_lines=recent, inner_lines=("iç ses " * 30,))
    for ad, big in (("büyük baş", 1500), ("taşan baş", 4000)):
        with patch("core.mind.commitments.prompt_line", return_value="- İŞ DEFTERİ: " + "x" * big):
            block = snap.prompt_block()
        check(f"I-2 [{ad}]: blok sınırı", len(block) <= C.BLOCK_MAX, str(len(block)))
        check(f"I-2 [{ad}]: veri sınırı dengeli (açılış = kapanış)", _balanced(block),
              f"{block.count('<dis_veri')}/{block.count('</dis_veri>')}")
        check(f"I-2 [{ad}]: tekrar etme kuyruğu var", "BUNLARI ASLA TEKRAR ETME" in block, block[-300:])
        check(f"I-2 [{ad}]: zorunlu kayıt blokta", "tez.docx" in block, block[:400])
        check(f"I-2 [{ad}]: blok başlığı ve beden satırı korunur",
              block.startswith("## LUCY BİLİNÇ ANLIK GÖRÜNTÜSÜ") and "- Beden:" in block)
    block = snap.prompt_block()
    check("I-2: olağan başta da kuyruk + denge", "BUNLARI ASLA TEKRAR ETME" in block and _balanced(block)
          and len(block) <= C.BLOCK_MAX)


def test_restart_activate() -> None:
    """I-3: yeniden başlatmadan sonra söylenme denetimi başlatıcının `activate()`ıyla açılır; testler kapalı kalır."""
    from core import bus

    A = _fresh()
    a = A.record("onay_bekliyor", "'tez.docx' kalıcı olarak silinecek")
    A.on_return(decide_fn=_all_tell(lambda i: 0.8))
    calls: list = []
    A.set_told_checker(lambda text, items: calls.append(text) or {"anlatilan": [a["id"]]})
    A.reset_for_tests()                                   # yeniden başlatma: bellek gider, dosya kalır
    bus.publish(bus.LUCY_SPOKE, text="Bu arada tez dosyası bekliyor.", source="chat")
    check("I-3: etkinleştirilmemiş süreçte (test) denetim yok", calls == [], str(calls))
    A.activate()
    bus.publish(bus.LUCY_SPOKE, text="Bu arada tez dosyasını silmemi bekleyen bir iş var. Ne dersin? Karar senin.",
                source="chat")
    check("I-3: activate() sonrası önceki oturumun önemlisi işaretlenir; çok cümleli cevap tek çağrı",
          len(calls) == 1 and next(k for k in A.recent(10) if k["id"] == a["id"])["anlatildi"], str(calls))
    src = (ROOT / "main.py").read_text(encoding="utf-8")
    check("I-3: başlatıcı (main.py) absence.activate() çağırır", "absence.activate()" in src)
    A.set_told_checker(None)


def test_prune() -> None:
    """Minör: önceki dönüşlerin söylenmiş/rutin kayıtları düşer; söylenmemiş zorunlu kayıt asla düşmez."""
    A = _fresh()
    rutin = A.record("is_sonucu", "Yedekleme: tamam", basarili=True)
    soylendi = A.record("is_sonucu", "Rapor: hata", basarili=False)
    onay = A.record("onay_bekliyor", "'tez.docx' kalıcı olarak silinecek")
    supheli = A.record("guvenlik_suphesi", "şüpheli komut", kanit=["kaynak: sayfa"])
    A.on_return(decide_fn=lambda items: {"kararlar": [
        {"id": i["id"], "karar": "kayit" if i["tur"] == "is_sonucu" and i.get("basarili") else "anlat", "onem": 0.6,
         "nasil": ""} for i in items]})
    A.mark_told(soylendi["id"])
    ids = {k["id"] for k in A.recent(50)}
    check("budama: son dönüşün kayıtları ('sorulursa') kalır", {rutin["id"], soylendi["id"]} <= ids, str(ids))
    yeni = A.record("olay", "ikinci yoklukta bir şey oldu")
    A.on_return(decide_fn=lambda items: {"kararlar": [{"id": i["id"], "karar": "kayit", "onem": 0.1, "nasil": ""}
                                                      for i in items]})
    disk = {k["id"] for k in json.loads(Path(os.environ["JARVIS_ABSENCE_FILE"]).read_text("utf-8"))["kayitlar"]}
    check("budama: önceki dönüşün rutini ve söylenmişi düşer",
          rutin["id"] not in disk and soylendi["id"] not in disk, str(disk))
    check("budama: söylenmemiş onay_bekliyor ve güvenlik şüphesi asla düşmez + yeni dönüş kaydı kalır",
          {onay["id"], supheli["id"], yeni["id"]} <= disk, str(disk))


def test_late_wording_flag_off() -> None:
    """Minör: bayrak kapalıyken geç hatırlatma talimatı eski metin (eski yol birebir)."""
    from mind import bg_events as D

    with env("JARVIS_DONUS_RAPORU_V1", "0"):
        _fresh()
        instr: list = []
        j, sp, li = _jarvis(instr), _Speaker(), _Listener()
        j.scheduler.alerts = [{"id": 9, "message": "su iç", "late": 1, "fired_at": time.time() - 600}]
        D._drain_bg_events(j, speaker=sp, listener=li)
    check("bayrak kapalı: geç hatırlatma talimatı eski metin",
          instr and instr[0].endswith("Bu hatırlatma program kapalıyken ya da Eray meşgulken geçti; geciktiğini "
                                      "kısaca belirt.") and "bilgisayarın başında" not in instr[0], str(instr))


def main() -> int:
    for fn in (test_schema, test_main_scenario, test_fallback, test_lucy_eseri, test_told, test_reminder_late,
               test_data_boundary, test_k18, test_task_engine_pending, test_persistence_robust,
               test_presence_trigger_scope, test_flag_off_legacy, test_required_never_cut, test_block_assembly,
               test_restart_activate, test_prune, test_late_wording_flag_off):
        try:
            fn()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, IndexError, StopIteration,
                RuntimeError, AssertionError) as exc:
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
