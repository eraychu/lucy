"""C3 "Duygu" Task 6 — ukde ruh hâline siner: burukluk (tasarım §4; vizyon §8B; ADR-044).

- Ukdenin otoritesi `core/mind/will`, burukluğun otoritesi `soul/mood` (ayrı bir his; kopya yok). İstek içinde ukde
  olarak kalınca (`_to_grudge`: gönülsüz geçiştirme ya da retten sonra pazarlık hevesinin sönmesi) will olayı KENDİ
  kilidi bırakıldıktan sonra yayınlar: `affect.appraise(AffectEvent("ukde"))` → `mood.note_ukde` →
  - neden kaydı ("isteğin içinde kaldı: «…»" → burukluk),
  - anlık hafif keyif düşüşü (`ic_dunya.ukde.anlik × güç`), oyunbazlık hafif iner,
  - `ukde_izi {guc, at}` (daha güçlüyse yenilenir).
- İz `ukde.burukluk_tau_sn` ile kendiliğinden söner; sürerken valensin dinlenme hedefi `0.05 − ukde.iz × iz gücü`.
  İz anlamlıyken (`ozel_ses.unutma_esigi` üstü) duygu bloğunda sayısız "içinde bir burukluk var".
- Kilit sırası: `mood.note_ukde` will kilidi tutulurken çağrılmaz; `snapshot.build` mood kilidi altında will'e gitmez.
- Bayrak `canlilik.v1` kapalı: olay etkisiz, valens akışı ve istem birebir eski.
- Persona okunamazsa urges yedeğinde `ukde` (mühendislik) ve günlük kayma (iki tohumda farklı değer).
Ağ yok; sahte saat; gerçek `data/mood.json` / `data/will.json` / `data/rapport.json`a dokunulmaz.
"""
import contextlib
import math
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="ukde_affect_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
try:
    import config.settings  # noqa: F401 — .env'i override=True ile yükler; bayrak ortamı ONDAN SONRA yazılır
except ImportError:
    pass

PASS = 0
BASE = time.mktime((2026, 11, 20, 12, 0, 0, 0, 0, -1))


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def ortam(name: str, flag: bool = True):
    """Geçici mood / will / rapport / pending, sahte saat, tohumlu günlük kayma, bayrak."""
    from core.mind import pending as P, rapport, urges, will as W
    from soul import mood

    old_flag = os.environ.get("JARVIS_CANLILIK_V1")
    old = (mood.MOOD_PATH, mood._STATE, mood._STATE_PATH)
    clock = [BASE]
    mood.flush()
    os.environ["JARVIS_CANLILIK_V1"] = "1" if flag else "0"
    urges.set_seed_for_tests(name)
    try:
        with patch.object(time, "time", lambda: clock[0]), patch.object(W, "_eray_away", lambda: False):
            mood.MOOD_PATH = TMP / f"mood_{name}_{int(flag)}.json"
            mood._STATE = None
            mood._STATE_PATH = None
            mood.reset()
            rapport.reset_for_tests(str(TMP / f"rapport_{name}_{int(flag)}.json"))
            W.reset_for_tests(str(TMP / f"will_{name}_{int(flag)}.json"))
            if hasattr(P, "reset_for_tests"):
                P.reset_for_tests()
            yield SimpleNamespace(mood=mood, will=W, clock=clock)
            mood.flush()
    finally:
        mood.MOOD_PATH, mood._STATE, mood._STATE_PATH = old
        urges.set_seed_for_tests(None)
        if old_flag is None:
            os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            os.environ["JARVIS_CANLILIK_V1"] = old_flag


def _cevap(tur, alinti="olmaz", guven=0.9, ciddi=False):
    from core.understanding.schema import OneriCevabi

    return OneriCevabi(soru_id="", tur=tur, alinti=alinti, guven=guven, ciddi=ciddi)


def _ukde_kayitlari(mood) -> list:
    return [a for a in (mood._load().get("appraisals") or []) if a.get("kind") == "ukde"]


def _muzakere(e, metin: str, siddet: float) -> str:
    """İstek doğar, önerilir, Eray reddeder → müzakere. İstek kimliği döner."""
    W, t = e.will, e.clock[0]
    d = W.desire(metin, siddet, "ic_ses", now=t)
    W.propose(d["id"], soz="Biraz film izleyelim mi?", now=t)
    W.on_answer(d["id"], _cevap("ret"), now=t)
    return d["id"]


def _his(mood) -> str:
    from soul.affect.snapshot import build

    return build().prompt_block()


# ------------------------------------------------------------------------------------------------ geçiştirme
def gecistirme_buruk():
    with ortam("buruk") as e:
        rid = _muzakere(e, "Eray'la bir film izlemek", 0.9)
        check(e.will.open_items(now=e.clock[0])[0]["durum"] == "muzakere", "ret → müzakere (istek güçlü)")
        check(not _ukde_kayitlari(e.mood), "müzakere sürerken burukluk yok")
        check("burukluk" not in _his(e.mood), "müzakere sürerken duygu bloğunda burukluk yok")
        v0 = float(e.mood._load()["valence"])
        p0 = float(e.mood._load()["axes"]["playful"])
        e.will.choose_stance(rid, "gecistirme", now=e.clock[0])
        g = e.will.grudges(now=e.clock[0])
        check(g and "film" in g[0]["metin"], f"geçiştirme → ukde (will): {g}")
        recs = _ukde_kayitlari(e.mood)
        check(len(recs) == 1, f"tek neden kaydı: {recs}")
        check(recs[0]["cause"].startswith("isteğin içinde kaldı") and "film izlemek" in recs[0]["cause"]
              and recs[0]["effect"] == "burukluk", f"neden kaydı: {recs[0]}")
        st = e.mood._load()
        from core.mind import urges

        p = urges.params()["ukde"]
        guc = float(g[0]["guc"])
        check(abs(float(st["ukde_izi"]["guc"]) - guc) < 1e-6 and st["ukde_izi"]["at"] == e.clock[0],
              f"ukde_izi = ukde gücü ({st['ukde_izi']} / {guc:.3f})")
        check(abs((v0 - float(st["valence"])) - float(p["anlik"]) * guc) < 1e-6,
              f"anlık keyif düşüşü = ukde.anlik × güç ({v0:.3f} → {st['valence']:.3f})")
        check(float(st["axes"]["playful"]) <= p0, "oyunbazlık artmaz (hafif iner)")
        check(e.mood.ukde_trace() > 0.0, "iz okunur (salt okunur)")
        blok = _his(e.mood)
        check("içinde bir burukluk var" in blok, f"duygu bloğunda burukluk: {blok}")
        check("isteğin içinde kaldı" in blok, "neden duygu bloğunda")
        his_satiri = next(ln for ln in blok.splitlines() if ln.startswith("- Hislerin:"))
        check(not any(ch.isdigit() for ch in his_satiri), f"his satırı sayısız: {his_satiri}")
        # Bildirim: affect.changed kind="ukde"
        from soul.affect import appraisal

        appraisal.drain()
        seen = []
        from core import bus

        with patch.object(bus, "publish", lambda *a, **kw: seen.append(kw.get("kind"))):
            rid2 = _muzakere(e, "pencerenin önünde oturup yağmuru izlemek", 0.9)
            e.will.choose_stance(rid2, "gecistirme", now=e.clock[0])
        check("ukde" in seen, f"affect.changed kind=ukde yayınlandı: {seen}")
        # İz daha güçlüyse yenilenir; zayıf ukde güçlü izi silmez.
        e.clock[0] += 60
        guclu = float(e.mood._load()["ukde_izi"]["guc"])
        e.mood.note_ukde("küçük bir istek", 0.01)
        check(float(e.mood._load()["ukde_izi"]["guc"]) == guclu, "zayıf ukde güçlü izi değiştirmez")
        e.mood.note_ukde("çok istediği bir şey", 0.95)
        check(abs(float(e.mood._load()["ukde_izi"]["guc"]) - 0.95) < 1e-9, "daha güçlü ukde izi yeniler")


# ------------------------------------------------------------------------------------------------ sönme
def _decay_now(mood) -> float:
    with mood._LOCK:
        data = mood._load()
        mood._decay(data, eray=False)
        mood._save(data)
        return float(data["valence"])


def kendiliginden_soner():
    from core.mind import urges

    with ortam("soner") as e:
        rid = _muzakere(e, "birlikte müzik dinlemek", 0.9)
        e.will.choose_stance(rid, "gecistirme", now=e.clock[0])
        tau = float(urges.params()["ukde"]["burukluk_tau_sn"])
        iz0 = e.mood.ukde_trace()
        e.clock[0] += tau
        check(abs(e.mood.ukde_trace() - iz0 * math.exp(-1.0)) < 1e-6, "iz burukluk_tau_sn ile üstel söner")
        # İz sürerken valensin dinlenme hedefi aşağıda: uzun bir aralıkta hedefe yaklaşır.
        with e.mood._LOCK:
            e.mood._load()["valence"] = 0.05
        e.clock[0] += 300
        v = _decay_now(e.mood)
        check(v < 0.05, f"iz sürerken valens 0.05'e değil daha aşağıya iner: {v:.4f}")
        # Birkaç tau sonra his sözü yok, hedef eski haline döner.
        e.clock[0] += 6 * tau
        check(e.mood.ukde_trace() < float(urges.params()["ozel_ses"]["unutma_esigi"]), "iz silikleşti")
        check("burukluk" not in _his(e.mood), "birkaç burukluk_tau_sn sonra his sözü yok")
        for _ in range(4):
            e.clock[0] += 3600
            v = _decay_now(e.mood)
        check(abs(v - 0.05) < 2e-3, f"valens hedefi eski haline döndü: {v:.4f}")
        check(e.will.grudges(now=e.clock[0]), "ukdenin kendisi (will) burukluktan uzun yaşar: ayrı his")


# ------------------------------------------------------------------------------------------------ retle ukde
def ret_ukdesi():
    with ortam("ret") as e:
        # Zayıf istek: ret pazarlık hevesini hemen söndürür → `_settle_negotiation` ukdeye geçirir.
        rid = _muzakere(e, "akşam yürüyüşe çıkmak", 0.3)
        g = e.will.grudges(now=e.clock[0])
        check(g and g[0]["id"] == rid, f"retten hemen sonra ukde: {g}")
        recs = _ukde_kayitlari(e.mood)
        check(len(recs) == 1 and "yürüyüşe" in recs[0]["cause"], f"retle ukde de neden kaydı bırakır: {recs}")
        check(e.mood.ukde_trace() > 0.0 and "içinde bir burukluk var" in _his(e.mood), "retle ukde → burukluk")
    with ortam("ret_sonra") as e:
        # Güçlü istek: müzakere sürer; zamanla heves söner → `decay` içinde ukde (kilit dışında olay).
        _muzakere(e, "yeni bir oyun denemek", 0.9)
        check(not _ukde_kayitlari(e.mood), "müzakere sürerken olay yok")
        e.clock[0] += 15000
        check(e.will.decay(now=e.clock[0]) == 1, "pazarlık hevesi söndü (decay)")
        check(e.will.grudges(now=e.clock[0]), "decay → ukde")
        check(len(_ukde_kayitlari(e.mood)) == 1, "decay ile ukde de aynı olayı üretir")


# ------------------------------------------------------------------------------------------------ kilit sırası
def _held_elsewhere(lock) -> bool:
    """Başka bir iş parçacığı kilidi alabiliyor mu? Alamıyorsa kilit şu an (bu iş parçacığında) tutuluyor."""
    got = []

    def probe():
        ok = lock.acquire(timeout=1.0)
        got.append(ok)
        if ok:
            lock.release()

    th = threading.Thread(target=probe)
    th.start()
    th.join()
    return not got[0]


def kilit_sirasi():
    import importlib

    snapshot = importlib.import_module("soul.affect.snapshot")   # paketteki `snapshot()` fonksiyonu adı gölgeler

    with ortam("kilit") as e:
        calls = []
        real = e.mood.note_ukde

        def spy(metin, guc, now=None):
            calls.append(_held_elsewhere(e.will._LOCK))
            return real(metin, guc, now=now)

        with patch.object(e.mood, "note_ukde", spy):
            rid = _muzakere(e, "bir resim çizmek", 0.9)
            e.will.choose_stance(rid, "gecistirme", now=e.clock[0])
            _muzakere(e, "bir şiir okumak", 0.3)   # retle hemen ukde (on_answer)
            _muzakere(e, "kahve molası vermek", 0.9)
            e.clock[0] += 15000
            e.will.decay(now=e.clock[0])           # zamanla ukde (decay)
        check(len(calls) == 3, f"üç ukde → üç olay: {calls}")
        check(not any(calls), "mood.note_ukde will kilidi tutulurken çağrılmadı")
        # snapshot.build mood kilidi altında will'e gitmez.
        seen = []
        real_load = e.will._load

        def load_spy():
            seen.append(_held_elsewhere(e.mood._LOCK))
            return real_load()

        with patch.object(e.will, "_load", load_spy):
            blok = snapshot.build().prompt_block()
        check("burukluk" in blok, "burukluk mood'un kendi izinden okunur")
        check(seen, "casus çalıştı: snapshot.build will'i (tavır, salt okunur) gerçekten okudu")
        check(not any(seen), f"snapshot.build mood kilidi altında will'i çağırmadı: {seen}")
        # will kilidi altında kuyruğa giren olay, dış çağrı kilidi tutarken boşaltılmaz (ters sıra doğmaz).
        with e.will._LOCK:
            e.will._FEEL_QUEUE.append(("kilit altında kalan istek", 0.5))
            e.will._flush_feelings()
            check(len(e.will._FEEL_QUEUE) == 1, "kilit tutulurken kuyruk boşaltılmaz")
        e.will._flush_feelings()
        check(not e.will._FEEL_QUEUE, "kilit bırakılınca kuyruk boşaltılır")


# ------------------------------------------------------------------------------------------------ bayrak kapalı
def bayrak_kapali():
    import importlib

    snapshot = importlib.import_module("soul.affect.snapshot")

    with ortam("kapali", flag=False) as e:
        rid = _muzakere(e, "Eray'la bir film izlemek", 0.9)
        v0 = float(e.mood._load()["valence"])
        e.will.choose_stance(rid, "gecistirme", now=e.clock[0])
        check(e.will.grudges(now=e.clock[0]), "bayrak kapalı: ukde will'de yine kalır")
        st = e.mood._load()
        check(not _ukde_kayitlari(e.mood), "bayrak kapalı: neden kaydı yok")
        check(float(st["valence"]) == v0, "bayrak kapalı: valens değişmedi")
        check(st["ukde_izi"] == {"guc": 0.0, "at": 0.0}, f"bayrak kapalı: iz yazılmadı: {st['ukde_izi']}")
        # Eski mood.json'da iz kalmış olsa da kapalı yol yok sayar: hedef 0.05, istemde burukluk yok.
        with e.mood._LOCK:
            st["ukde_izi"] = {"guc": 0.9, "at": e.clock[0]}
            st["valence"] = 0.5
            st["last_ts"] = e.clock[0]
        check(e.mood.ukde_trace() == 0.0, "bayrak kapalı: iz okunmaz")
        check("burukluk" not in snapshot.build().prompt_block(), "bayrak kapalı: istemde burukluk yok")
        e.clock[0] += 600
        v = _decay_now(e.mood)
        f = 0.5 ** (10.0 / 20.0)
        check(abs(v - (0.5 * f + 0.05 * (1.0 - f))) < 1e-9, f"bayrak kapalı: valens akışı birebir eski ({v:.5f})")


# ------------------------------------------------------------------------------------------------ yedek + kayma
def yedek_ve_kayma():
    from core.mind import urges

    out = urges._compute({}, "a")
    check(out["ukde"] == urges._YEDEK_UKDE, f"persona yoksa yedek (kaymasız): {out['ukde']}")
    a = urges._compute({"gunluk_kayma": 0.15}, "tohum-1")["ukde"]
    b = urges._compute({"gunluk_kayma": 0.15}, "tohum-2")["ukde"]
    check(a != b, f"iki tohumda farklı değer: {a} / {b}")
    # Yeni bölüm sona eklendi: persona'daki ukde ayarları önceki kayma dizisini (hareket dahil) değiştirmez
    # (bölümün sonda olduğunun altın özeti tests/ct1_motion_test.py `gunluk_kayma_dizisi`).
    from soul import persona

    raw = dict(persona.ic_dunya() or {})
    eski = {k: v for k, v in raw.items() if k != "ukde"}
    full, onceki = urges._compute(raw, "dizi"), urges._compute(eski, "dizi")
    check(set(full["ukde"]) == {"anlik", "iz", "burukluk_tau_sn"}, f"anahtarlar: {sorted(full['ukde'])}")
    check({k: v for k, v in full.items() if k != "ukde"} == {k: v for k, v in onceki.items() if k != "ukde"},
          "persona ic_dunya.ukde önceki bölümlerin kaymasını değiştirmez")
    pu = raw.get("ukde") or {}
    check(set(pu) >= {"anlik", "iz", "burukluk_tau_sn"}, f"persona ic_dunya.ukde tanımlı: {pu}")
    urges.set_seed_for_tests("canli")
    try:
        p = urges.params()["ukde"]
        check(0 < p["anlik"] <= 1 and 0 < p["iz"] <= 1 and p["burukluk_tau_sn"] > 0, f"params ukde: {p}")
    finally:
        urges.set_seed_for_tests(None)


def gercek_dosyalar_dokunulmadi(before: dict):
    from soul import mood

    mood.flush()
    time.sleep(mood.FLUSH_DELAY_SEC + 0.3)
    for path, mt in before.items():
        now = path.stat().st_mtime_ns if path.exists() else None
        check(now == mt, f"gerçek {path.name} dokunulmadı")


if __name__ == "__main__":
    real = {ROOT / "data" / n: None for n in ("mood.json", "will.json", "rapport.json")}
    real = {p: (p.stat().st_mtime_ns if p.exists() else None) for p in real}
    for fn in (gecistirme_buruk, kendiliginden_soner, ret_ukdesi, kilit_sirasi, bayrak_kapali, yedek_ve_kayma):
        fn()
        print(f"OK {fn.__name__}")
    gercek_dosyalar_dokunulmadi(real)
    print(f"ukde_affect_test: {PASS} kontrol geçti")
