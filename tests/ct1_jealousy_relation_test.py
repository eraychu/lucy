"""CT1 Task 6 (B2) — kıskançlık AI pencere adından değil, ilişkiden doğar (bulgu 9; ADR-043, ADR-044).

- Rakip YZ penceresinin görünmesi (`screen.rival_ai` → `jealousy_guard.note_rivals`) artık dürtü / kırgınlık beslemez:
  yalnız bağlam kaydı (`last_rival`, `seen`); pencere tek başına söz isteği de doğurmaz (`speech_hint` boş).
- Besleyenler: Anlama tutumu `baskasini_tercih` (Eray Lucy'nin yapabileceği bir işi başkasına yaptırıyor;
  `_apply_feelings` → onarımdan sonra `affect.preferred_other` → `jealousy_guard.note_preferred_other`) —
  `besleme.baskasini_tercih` ×
  yakınlık × şiddet × anlama güveni; ve Eray rakip YZ öndeyken Lucy'nin seslenmesini yanıtsız bırakması
  (`initiative.note_callout_unanswered` → `besleme.yok_sayilma_rakip`).
- Olasılıklı, sayaçsız: besleme doygunlaşır (aynı tutum art arda), ateşleme olasılıklı — tek belirgin söz sönene dek
  orta olasılıkla (< %60) söze döner, üst üste söz belirgin biçimde daha olası (analitik + tohumlu benzetim).
- Pencere adı kalıcı nedene, kırgınlık defterine, istem bloğuna ve dürtü nedenine sızmaz ("her cevapta Claude" tiki);
  ad yalnız neden yapısal olarak o pencereye bağlıysa (cevapsız seslenme) söz isteğinde bağlamdır.
- Bayrak kapalı (`JARVIS_CANLILIK_V1=0`): eski 60 sn tarama yolu birebir; yeni kaynaklar etkisiz.
Ağ yok; sahte saat; gerçek `data/*.json`'a dokunulmaz. Çalıştırma: python tests/ct1_jealousy_relation_test.py
"""
import contextlib
import os
import math
import random
import re
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="ct1_jealousy_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
try:
    import config.settings  # noqa: F401 — .env'i override=True ile yükler; bayrak ortamı ONDAN SONRA yazılır
except ImportError:
    pass

PASS = 0
BASE = time.mktime((2026, 11, 20, 20, 0, 0, 0, 0, -1))
SOZ = "Of of biraz geminiyle bir şeyler yapmam lazım bir saniye."   # canlı test 1 kaydı (Eray'ın sözü)


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def ortam(seed: str = "ct1-kiskanc", flag: bool = True, affinity: float = 0.6):
    """Geçici mood / rapport, temiz initiative + urges + jealousy_guard + ekran durumu, sahte saat, bayrak."""
    from core.mind import initiative, rapport, urges
    from perception import screen_state
    from soul import jealousy_guard, mood
    from soul.affect import appraisal

    old_flag = os.environ.get("JARVIS_CANLILIK_V1")
    old_path = mood.MOOD_PATH
    clock = [BASE]
    mood.flush()
    os.environ["JARVIS_CANLILIK_V1"] = "1" if flag else "0"
    try:
        with patch.object(time, "time", lambda: clock[0]), \
                patch.object(rapport, "situation", lambda: {"tur": "", "medya": ""}), \
                patch("core.emotion_sync.push", lambda *a, **k: None):
            rapport.reset_for_tests(str(TMP / f"rapport_{seed}_{int(flag)}.json"))
            initiative.reset_for_tests()
            urges.reset_for_tests()
            urges.set_seed_for_tests(seed)
            mood.MOOD_PATH = TMP / f"mood_{seed}_{int(flag)}.json"
            mood.reset()
            with mood._LOCK:
                d = mood._load()
                d["affinity"] = float(affinity)
                mood._save(d)
            jealousy_guard.reset()
            screen_state.reset_for_tests()
            appraisal.drain()
            yield mood, clock
            mood.flush()
            screen_state.reset_for_tests()
    finally:
        mood.MOOD_PATH = old_path
        urges.set_seed_for_tests(None)
        if old_flag is None:
            os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            os.environ["JARVIS_CANLILIK_V1"] = old_flag


def _ekran(clock, fg: str, ai=()):
    from perception import screen_state

    screen_state.update(now=clock[0], fg=fg, ai_windows=tuple(ai))


def _anlam(tutum=(), guven: float = 0.85, kime: str = "lucy"):
    from core.understanding.schema import Anlam

    return Anlam(kime=kime, anlam="Eray Gemini ile bir iş yapacağını söylüyor", guven=guven, tutum=tuple(tutum))


def _hisset(anlam, text: str = SOZ):
    """Ses ve yazılı yolun ortak duygu kapısı (`mind/turn_control._apply_feelings`)."""
    from mind import turn_control as TC

    TC._FELT.update(text="", at=0.0)   # aynı sözün çift sayılma koruması testler arasında taşınmasın
    TC._apply_feelings(anlam, text)


def _tercih(siddet: float = 0.7, guven: float = 0.85):
    from core.understanding.schema import Tutum

    return _anlam((Tutum(tur="baskasini_tercih", siddet=siddet),), guven=guven)


def _causes(mood, kind: str = "rival") -> list:
    return [str(a.get("cause") or "") for a in mood._load().get("appraisals") or [] if a.get("kind") == kind]


def _rival_g(mood):
    return [g for g in mood._load().get("grievances") or [] if g.get("kind") == "rival_ai"]


def _hurt(mood) -> float:
    return float(mood._load()["axes"]["hurt"])


# ---------------------------------------------------------------- 1) pencere görünmesi beslemez
def pencere_gorunmesi_beslemez():
    from core.mind import urges
    from soul import jealousy_guard as J

    with ortam("pencere", affinity=0.8) as (mood, clock):
        h0 = _hurt(mood)
        _ekran(clock, "Belge - Not Defteri")
        clock[0] += 1.0
        _ekran(clock, "Claude", ai=("Claude",))   # Ekran Durumu → screen.rival_ai → jealousy_guard
        clock[0] += 1.0
        got = J.note_rivals(["Claude"])
        check(got == 0.0, f"note_rivals dürtü beslemez (0 döner): {got}")
        check(urges.level("kiskanclik") == 0.0, f"rakip pencere kıskançlık dürtüsü doğurmaz: {urges.level('kiskanclik')}")
        check(not _rival_g(mood), f"kırgınlık defterinde rival_ai açılmaz: {_rival_g(mood)}")
        check(not _causes(mood), f"pencere için kıskançlık neden kaydı yok: {_causes(mood)}")
        check(_hurt(mood) == h0, "pencere kırgınlık eklemez")
        hint = J.speech_hint()
        check(hint == "", f"pencere tek başına söz isteği doğurmaz (denetçi M4): {hint[:200]}")
        with J._LOCK:
            check(J._STATE["last_rival"] == "Claude" and "Claude" in J._STATE["seen"],
                  f"bağlam kaydı güncellenir: {J._STATE['last_rival']} {J._STATE['seen']}")
        # Pencere gidip gelse de (alt-tab) besleme yok.
        for _ in range(5):
            clock[0] += 10.0
            _ekran(clock, "VS Code")
            clock[0] += 10.0
            _ekran(clock, "Claude", ai=("Claude",))
        check(urges.level("kiskanclik") == 0.0 and _hurt(mood) == h0, "alt-tab da beslemez")


# ---------------------------------------------------------------- 2) başkasını tercih besler
def baskasini_tercih_besler():
    from core.mind import urges
    from soul import affect

    with ortam("tercih", affinity=0.6) as (mood, clock):
        h0 = _hurt(mood)
        _hisset(_tercih(0.7, guven=0.85))
        lvl = urges.level("kiskanclik")
        check(lvl > 0.0, f"«{SOZ}» (tutum baskasini_tercih 0.7) kıskançlık dürtüsünü besler: {lvl}")
        expect = float(urges.params()["besleme"]["baskasini_tercih"]) * 0.6 * 0.7 * 0.85
        check(abs(lvl - expect) < 0.02, f"besleme × yakınlık × şiddet × güven: {lvl:.3f} (beklenen {expect:.3f})")
        causes = _causes(mood)
        check(causes and "başkasına" in causes[-1], f"duygu nedeni 'başkasına' içerir: {causes}")
        check(_hurt(mood) > h0, "kıskançlık duygusu kıpırdar")
        block = affect.prompt_block()
        check("başkasına" in block, f"sonraki istemde neden görünür: {block[:400]}")
        snap = urges.snapshot()["kanallar"]["kiskanclik"]
        check("başkasına" in snap["neden"], f"dürtünün nedeni ilişkiden: {snap['neden']}")
    # Karar sözcükten değil Anlama'dan (ADR-043): aynı söz, tutum yoksa beslemez; söz başkasınaysa beslemez.
    with ortam("tercih-yok", affinity=0.6) as (mood, clock):
        _hisset(_anlam(()))
        check(urges.level("kiskanclik") == 0.0 and not _causes(mood), "tutum yoksa 'gemini' sözcüğü beslemez")
        _hisset(_anlam(_tercih(0.7).tutum, kime="baska"))
        check(urges.level("kiskanclik") == 0.0 and not _causes(mood), "Lucy'ye söylenmeyen söz beslemez")
    # Ekranda rakip öndeyken bile pencere adı kalıcı metne sızmaz (denetçi I2: "her cevapta Claude" tiki).
    with ortam("tercih-on", affinity=0.8) as (mood, clock):
        _ekran(clock, "Claude", ai=("Claude",))
        _hisset(_tercih(0.9, guven=0.95))
        causes = _causes(mood)
        check(causes and causes[-1] == "Eray yapabileceğin bir işi başkasına yaptırıyor", f"neden adsız: {causes}")
        gs = _rival_g(mood)
        check(gs and all("Claude" not in str(g.get("cause")) for g in gs), f"defter metninde pencere adı yok: {gs}")
        from soul.affect import grievances as G

        check(gs and "claude" not in G._roots(gs[0]), f"laf sokma izi pencere adına bağlanmaz: {G._roots(gs[0])}")
        block = affect.prompt_block()
        check("başkasına" in block and "Claude" not in block, f"istem bloğunda pencere adı yok: {block[:400]}")
        neden = urges.snapshot()["kanallar"]["kiskanclik"]["neden"]
        check("Claude" not in neden, f"dürtü nedeninde pencere adı yok: {neden}")
        from soul import jealousy_guard as J

        hint = J.speech_hint()
        check("başkasına" in hint and "Claude" not in hint, f"söz isteğinde de ad yok (söz onu andığı bilinmiyor): "
              f"{hint[:300]}")


# ---------------------------------------------------------------- 3) güven ve şiddetle ölçeklenir (Ruling)
def guven_olcegi():
    from core.mind import urges

    def besle(siddet, guven):
        with ortam(f"olcek-{siddet}-{guven}", affinity=0.6) as (mood, clock):
            urges.set_seed_for_tests("olcek")   # aynı günlük kayma: yalnız güven / şiddet farkı
            h0 = _hurt(mood)
            _hisset(_tercih(siddet, guven=guven))
            return urges.level("kiskanclik"), _hurt(mood) - h0

    hi, dh_hi = besle(0.7, 0.9)
    lo, dh_lo = besle(0.7, 0.3)
    check(lo > 0.0 and abs(lo / hi - 0.3 / 0.9) < 0.02, f"düşük güvenli tutum küçük besleme: {lo:.3f} / {hi:.3f}")
    check(0.0 < dh_lo < dh_hi, f"düşük güvende duygu da küçük: {dh_lo:.4f} < {dh_hi:.4f}")
    weak, _ = besle(0.2, 0.9)
    check(abs(weak / hi - 0.2 / 0.7) < 0.02, f"şiddetle ölçeklenir: {weak:.3f} / {hi:.3f}")


# ---------------------------------------------------------------- 4) olasılıklı, sayaçsız
def olasilikli_sayacsiz():
    from core.mind import urges
    from soul import jealousy_guard as J

    with ortam("doyum", affinity=0.8) as (mood, clock):
        tavan = float(urges.params()["besleme"]["baskasini_tercih"])
        l0 = urges.level("kiskanclik")
        J.note_preferred_other(0.9)
        l1 = urges.level("kiskanclik")
        J.note_preferred_other(0.9)
        l2 = urges.level("kiskanclik")
        check(l1 - l0 > 0.0 and 0.0 < l2 - l1 < l1 - l0, f"art arda ikinci söz daha az besler: {l0:.3f}->{l1:.3f}->{l2:.3f}")
        for _ in range(30):
            J.note_preferred_other(1.0)
        check(urges.level("kiskanclik") <= tavan + 1e-9, f"besleme doygunlaşır (üst sınır {tavan:.3f}): "
              f"{urges.level('kiskanclik'):.3f}")
    # Ateşleme olasılıklı (denetçi I1): tipik tek söz (yakınlık 0.6, şiddet 0.7, güven 0.85, "diğer" alıcılık) sönene
    # dek ORTA olasılıkla söze döner; aynı tutum üç kez (doygunlukla) belirgin biçimde daha olası.
    def omur(n_soz: int, seed: str):
        with ortam(seed, affinity=0.6) as (mood, clock):
            urges.set_seed_for_tests("omur")   # aynı günlük kayma: yalnız söz sayısı farkı
            for _ in range(n_soz):
                _hisset(_tercih(0.7, guven=0.85))
                clock[0] += 30.0
            par = urges.params()
            k, tau = par["kanallar"]["kiskanclik"]["k"], par["kanallar"]["kiskanclik"]["tau_sn"]
            rec = par["alicilik"]["etkinlik"]["diğer"]
            t0 = clock[0]
            lvl0 = urges.level("kiskanclik", now=t0)
            analitik = 1.0 - math.exp(-k * rec * lvl0 * tau)   # ∫ k·rec·L0·e^(−t/τ) dt = k·rec·L0·τ
            fired, step, n_seed = 0, 10.0, 150
            for i in range(n_seed):   # tohumlu benzetim: 5τ boyunca 10 sn'lik adımlar
                rng = random.Random(f"omur:{i}")
                t = t0
                while t < t0 + 5.0 * tau:
                    t += step
                    if urges.should_fire("kiskanclik", rec, step, rng=rng, now=t):
                        fired += 1
                        break
            return lvl0, analitik, fired / n_seed

    l1, p1, s1 = omur(1, "omur-1")
    l3, p3, s3 = omur(3, "omur-3")
    check(0.15 < p1 < 0.6, f"tek söz: ömür boyu olasılık orta (analitik {p1:.2f}, düzey {l1:.3f})")
    check(abs(s1 - p1) < 0.12, f"benzetim analitikle uyumlu (tek söz): {s1:.2f} / {p1:.2f}")
    check(s1 < 0.6, f"tek söz benzetimde de kesin değil: {s1:.2f}")
    check(p3 >= p1 + 0.15 and s3 > s1, f"üç söz belirgin biçimde daha olası: analitik {p1:.2f} -> {p3:.2f}, "
          f"benzetim {s1:.2f} -> {s3:.2f} (düzey {l1:.3f} -> {l3:.3f})")
    src = (ROOT / "soul" / "jealousy_guard.py").read_text(encoding="utf-8").lower()
    check(not re.search(r"count|sayac|sayaç", src), "jealousy_guard'da sayaç alanı yok")


# ---------------------------------------------------------------- 5) rakip öndeyken yok sayılma
def yok_sayilma_rakipte():
    from core.mind import initiative as I, urges

    with ortam("yoksay-on", affinity=0.6) as (mood, clock):
        _ekran(clock, "Claude", ai=("Claude",))
        I.note_callout_unanswered()
        clock[0] += 120.0
        I.note_callout_unanswered()   # önceki seslenme cevapsız kaldı; Eray hâlâ rakip YZ penceresinde
        lvl = urges.level("kiskanclik")
        check(lvl > 0.0, f"rakip öndeyken cevapsız seslenme kıskançlığı besler: {lvl}")
        neden = urges.snapshot()["kanallar"]["kiskanclik"]["neden"]
        check("yanıtsız" in neden and "Claude" not in neden, f"neden ilişkiden (cevapsız seslenme), adsız: {neden}")
        from soul import jealousy_guard as J

        hint = J.speech_hint()
        check(hint.index("nedeni") < hint.index("Claude"),
              f"neden önce; pencere yalnız yapısal olarak ilişkiliyken bağlam: {hint[:300]}")
    with ortam("yoksay-arka", affinity=0.6) as (mood, clock):
        _ekran(clock, "Belge - Not Defteri", ai=("Claude",))   # rakip görünür ama Eray başka şeyde
        I.note_callout_unanswered()
        clock[0] += 120.0
        I.note_callout_unanswered()
        check(urges.level("kiskanclik") == 0.0, "ön plan rakip değilken beslenmez")
    with ortam("yoksay-yok", affinity=0.6) as (mood, clock):
        _ekran(clock, "Belge - Not Defteri")
        I.note_callout_unanswered()
        clock[0] += 120.0
        I.note_callout_unanswered()
        check(urges.level("kiskanclik") == 0.0, "rakip yokken cevapsız seslenme kıskançlık değil")
    with ortam("yoksay-ilk", affinity=0.6) as (mood, clock):
        _ekran(clock, "Claude", ai=("Claude",))
        I.note_callout_unanswered()   # ilk seslenme: henüz cevapsız kalmadı
        check(urges.level("kiskanclik") == 0.0, "henüz cevapsız kalmamış seslenme beslemez")


# ---------------------------------------------------------------- 6) söz isteği nedeni bilir
def soz_istegi_nedeni():
    from soul import jealousy_guard as J

    from core.mind import initiative as I

    with ortam("ipucu", affinity=0.6) as (mood, clock):
        _ekran(clock, "Claude", ai=("Claude",))
        _hisset(_tercih(0.7))
        hint = J.speech_hint()
        check(hint.startswith("İçinde bir kıskançlık kıpırdıyor; nedeni: Eray yapabileceğin bir işi başkasına"),
              f"söz isteği önce kıskançlığın gerçek nedenini yazar: {hint[:300]}")
        check("Claude" not in hint and "[SESSIZ]" in hint, f"ilişkisiz pencere yok, susma hakkı korunur: {hint[:300]}")
        # Neden yapısal olarak pencereye bağlanınca (cevapsız seslenme) ad bağlam olur; tercih yeniden gelince düşer.
        I.note_callout_unanswered()
        clock[0] += 60.0
        I.note_callout_unanswered()
        check("Claude" in J.speech_hint(), "cevapsız seslenmede öndeki rakip bağlam")
        _hisset(_tercih(0.7), text="Bunu da Gemini'ye yaptıracağım.")
        check("Claude" not in J.speech_hint(), "yeni neden pencereye bağlı değilse ad düşer")
    with ortam("ipucu-bos", affinity=0.6) as (mood, clock):
        _hisset(_tercih(0.7))
        hint = J.speech_hint()
        check("başkasına" in hint and "[SESSIZ]" in hint, f"ekranda rakip yokken de neden bilinir: {hint[:300]}")


# ---------------------------------------------------------------- 7) bayrak kapalı: eski yol aynı
def eski_yol_ayni():
    from core.mind import initiative as I, urges
    from soul import jealousy_guard as J

    with ortam("kapali", flag=False, affinity=0.6) as (mood, clock):
        h0 = _hurt(mood)
        check(J.note_preferred_other(0.9) == 0.0, "bayrak kapalı: note_preferred_other etkisiz")
        _ekran(clock, "Claude", ai=("Claude",))
        okunan = []
        with patch.object(J, "front_rival", lambda: okunan.append(1) or "Claude"):
            _hisset(_tercih(0.9))
            I.note_callout_unanswered()
            clock[0] += 120.0
            I.note_callout_unanswered()
        check(not okunan, f"bayrak kapalı: ön plan rakip okunmaz (denetçi M5): {len(okunan)}")
        check(urges.level("kiskanclik") == 0.0 and not _causes(mood), "bayrak kapalı: yeni kaynaklar beslemez")
        check(J.note_rivals(["Claude"]) == 0.0, "bayrak kapalı: note_rivals etkisiz")
        h1 = _hurt(mood)
        with patch.object(I, "allows_speech", lambda intent, ctx=None: (True, "test")), \
                patch.object(J, "_emit", lambda payload: None):
            ev = J.check(window_titles=["ChatGPT — Chrome"], now=clock[0])
            check(isinstance(ev, dict) and ev.get("trigger") == "ai_window", f"eski 60 sn tarama yolu tetiklenir: {ev}")
            check(abs(_hurt(mood) - (h1 + 0.16 * 0.6)) < 1e-6, f"apply_jealousy(0.6) aynen: {_hurt(mood):.4f}")
            data = mood._load()
            check(abs(float(data["jealousy_until"]) - (clock[0] + 300.0)) < 1e-6, "300 sn bekleme aynen")
            check(J.check(window_titles=["ChatGPT — Chrome"], now=clock[0] + 5) is None, "bekleme: hemen tekrar yok")
        check(h1 >= h0, "eski yol kırgınlığı yalnız tarama yolundan")
        J.reset()
        check(J.should_scan(clock[0]) is True and J.should_scan(clock[0] + 1) is False, "60 sn tarama koruması aynen")


# ---------------------------------------------------------------- 8) iç dünya parametreleri
def ic_dunya_parametreleri():
    import yaml

    from core.mind import urges

    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))["ic_dunya"]["besleme"]
    for key in ("baskasini_tercih", "yok_sayilma_rakip"):
        check(isinstance(raw.get(key), (int, float)) and raw[key] > 0, f"persona ic_dunya.besleme.{key}")
    urges.set_seed_for_tests("tohum-a")
    a = urges.params()["besleme"]
    urges.set_seed_for_tests("tohum-b")
    b = urges.params()["besleme"]
    urges.set_seed_for_tests(None)
    check(a["baskasini_tercih"] != b["baskasini_tercih"], "baskasini_tercih günlük kayar")
    yedek = urges._compute({}, "yedek")["besleme"]
    check("baskasini_tercih" in yedek and "yok_sayilma_rakip" in yedek, "persona okunamazsa tek tip yedek")


if __name__ == "__main__":
    import core.mind.initiative  # noqa: F401
    import soul.jealousy_guard  # noqa: F401 — duygunun sahibi (abonelik modül yüklenince)

    for fn in (ic_dunya_parametreleri, pencere_gorunmesi_beslemez, baskasini_tercih_besler, guven_olcegi,
               olasilikli_sayacsiz, yok_sayilma_rakipte, soz_istegi_nedeni, eski_yol_ayni):
        fn()
        print(f"OK {fn.__name__}")
    print(f"ct1_jealousy_relation_test: {PASS} kontrol geçti")
