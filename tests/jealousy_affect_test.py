"""C3 "Duygu" Task 5 — kıskançlık duyguya neden kaydıyla bağlanır (tasarım §3 "Kıskançlık", K4, K5, E1; ADR-044).

CT1 B2 (Task 6) güncellemesi: kıskançlık pencere adından değil ilişkiden doğar. Rakip YZ penceresi (`screen.rival_ai`)
artık yalnız bağlamdır (dürtü / duygu beslemez); duygu yolunu süren olay `jealousy_guard.note_preferred_other`
(Anlama tutumu `baskasini_tercih`). Aşağıdaki duygu kontrolleri (önce sönme, derinleşmeme, bağ farkı, onarım, metin
kipi, kilit sırası) aynı `mood.apply_rival` yolunu bu kaynakla sınar; ayrıntısı tests/ct1_jealousy_relation_test.py.

- `screen.rival_ai` aboneliğinin tek sahibi `soul/jealousy_guard` (modül yüklenince; bayrak açıkken etkin);
  `initiative` aboneliği yok; pencere olayı dürtü beslemez, "başkasını tercih" olay başına bir kez besler.
- `note_preferred_other` → `affect.appraise(AffectEvent("rival", sub="baskasini_tercih"))` → `mood.apply_rival`: önce
  zaman sönmesi, eksen etkisi `apply_jealousy` ile aynı ve kırgınlıkla azalan, neden kaydı ("Eray yapabileceğin bir
  işi başkasına yaptırıyor (ön planda «…»)").
- K4: yalnız yakın / özel bağda hafif kırgınlık (`ic_dunya.kiskanclik.kirginlik × güç`), birleşmede derinleşme yok
  (`grievances.open_(…, deepen=False)`): tekrarlanan olay derinleştirmez; gönül almayla onarılır.
- E1 (metin kipi): kendiliğinden söz yok; duygu ve neden kaydolur, sonraki istem bilir.
- Bayrak kapalı: `check()` + `apply_jealousy(0.6)` + 300 sn bekleme birebir bugünkü gibi.
Ağ yok; sahte saat; gerçek `data/mood.json` / `data/rapport.json` / `data/will.json`a dokunulmaz.
"""
import contextlib
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="jealousy_affect_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
try:
    import config.settings  # noqa: F401 — .env'i override=True ile yükler; bayrak ortamı ONDAN SONRA yazılır
except ImportError:
    pass

PASS = 0
BASE = time.mktime((2026, 11, 20, 12, 0, 0, 0, 0, -1))
RIVAL = "ChatGPT — Google Chrome"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def ortam(seed: str = "rakip", flag: bool = True, affinity: float = 0.6):
    """Geçici mood / rapport, temiz initiative + urges + jealousy_guard, sahte saat, tohumlu günlük kayma, bayrak."""
    from core.mind import initiative, rapport, urges
    from soul import jealousy_guard, mood
    from soul.affect import appraisal

    old_flag = os.environ.get("JARVIS_CANLILIK_V1")
    old_path = mood.MOOD_PATH
    clock = [BASE]
    mood.flush()
    os.environ["JARVIS_CANLILIK_V1"] = "1" if flag else "0"
    urges.set_seed_for_tests(seed)
    try:
        with patch.object(time, "time", lambda: clock[0]), \
                patch.object(rapport, "situation", lambda: {"tur": "", "medya": ""}), \
                patch("core.emotion_sync.push", lambda *a, **k: None):
            rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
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
            appraisal.drain()
            yield mood, clock
            mood.flush()
    finally:
        mood.MOOD_PATH = old_path
        urges.set_seed_for_tests(None)
        if old_flag is None:
            os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            os.environ["JARVIS_CANLILIK_V1"] = old_flag


def _rival(name: str = RIVAL, gone=()):
    """Ekran Durumu'nun yayını (perception/screen_state._publish_rival ile aynı yük). Abone hatası yutulmaz: kontrol."""
    from core import bus

    n_err = len(bus.errors(50))
    titles = (name,) if name else ()
    bus.publish(bus.SCREEN_RIVAL_AI, titles=titles, gone=tuple(gone), all=titles)
    errs = bus.errors(50)[n_err:]
    check(not errs, f"rakip olayının abonesi hata vermez: {errs}")


def _tercih(siddet: float = 1.0, who: str = RIVAL):
    """Anlama tutumu `baskasini_tercih` (CT1 B2): kıskançlığın ilişkiden doğan kaynağı; `who` öndeki rakip (bağlam)."""
    from soul import jealousy_guard

    return jealousy_guard.note_preferred_other(siddet, who=who)


def _causes(mood, kind: str = "rival") -> list:
    return [str(a.get("cause") or "") for a in mood._load().get("appraisals") or [] if a.get("kind") == kind]


def _rival_g(mood):
    import copy

    gs = [g for g in mood._load().get("grievances") or [] if g.get("kind") == "rival_ai"]
    return copy.deepcopy(gs[0]) if gs else None


def _hurt(mood) -> float:
    return float(mood._load()["axes"]["hurt"])


def _held(lock) -> bool:
    """Kilit şu an (çağıran iş parçacığında) tutuluyor mu? Başka bir iş parçacığı beklemeden almayı dener."""
    got = []

    def probe():
        ok = lock.acquire(blocking=False)
        got.append(ok)
        if ok:
            lock.release()

    th = threading.Thread(target=probe)
    th.start()
    th.join()
    return not got[0]


# ---------------------------------------------------------------- neden kaydı
def neden_kaydi():
    from core import bus
    from soul import affect

    seen = []

    def on_affect(**p):
        seen.append(p)

    bus.subscribe(bus.AFFECT_CHANGED, on_affect, module="jealousy_affect_test")
    try:
        with ortam("neden", affinity=0.6) as (mood, clock):
            h0 = _hurt(mood)
            _rival()
            check(not _causes(mood) and _hurt(mood) == h0, "CT1 B2: rakip penceresi neden / duygu yazmaz")
            _tercih()
            causes = _causes(mood)
            check(causes and "başkasına" in causes[-1] and "ChatGPT" not in causes[-1],
                  f"başkasını tercih → neden kaydı (pencere adı kalıcı metne girmez): {causes}")
            check(_hurt(mood) > h0, "kıskançlık duygusu kıpırdar (kırgınlık)")
            snap = affect.snapshot()
            check(snap.causes and any("başkasına" in c for _a, c, _e in snap.causes), f"causes boş değil: {snap.causes}")
            block = affect.prompt_block()
            check("başkasına" in block and "Nedenleri" in block and "ChatGPT" not in block,
                  f"istemde neden, pencere adı yok: {block[:400]}")
            check(any(p.get("kind") == "rival" for p in seen), f"AFFECT_CHANGED kind=rival yayınlandı: {seen}")
    finally:
        bus.unsubscribe(bus.AFFECT_CHANGED, on_affect)


# ---------------------------------------------------------------- önce sönme
def once_sonme():
    with ortam("sonme", affinity=0.2) as (mood, clock):   # yeni bağ: kırgınlık defteri açılmaz, yalnız eksen
        mood.set_axes(hurt=0.6)
        clock[0] += 3600.0   # 60 dk: kırgınlık ekseni 30 dk yarılanır → 0.15
        _tercih()
        h = _hurt(mood)
        decayed = 0.6 * 0.5 ** 2
        expect = decayed + 0.16 * 0.2 * (1.0 - decayed)   # güç = yakınlık (0.2) × şiddet (1) × (1 − sönmüş kırgınlık)
        check(abs(h - expect) < 0.01, f"bayat kırgınlık önce söner, sonra eklenir: {h:.3f} (beklenen {expect:.3f})")
        check(h < 0.6, f"eski hata yok (sönmeden toplama): {h:.3f}")
        check(_rival_g(mood) is None, "yeni bağda kırgınlık defteri açılmaz")


# ---------------------------------------------------------------- doymaz
def doymaz():
    from soul.affect import grievances as G

    # Defter düzeyi: deepen=False birleşmede yalnız max(eski, yeni); sabit +0.12 yok. Varsayılan bugünkü gibi.
    d = {}
    first = G.open_(d, "x", "a", 0.1, 1000.0, deepen=False)
    again = G.open_(d, "x", "a", 0.1, 1010.0, deepen=False)
    check(abs(first - 0.1) < 1e-9 and again == 0.0 and abs(d["grievances"][0]["severity"] - 0.1) < 1e-9,
          f"deepen=False aynı şiddette derinleşmez: {d['grievances']}")
    up = G.open_(d, "x", "a", 0.16, 1020.0, deepen=False)
    check(abs(up - 0.06) < 1e-9 and abs(d["grievances"][0]["severity"] - 0.16) < 1e-9, "deepen=False max(eski, yeni)")
    d2 = {}
    G.open_(d2, "y", "a", 0.1, 1000.0)
    G.open_(d2, "y", "a", 0.1, 1010.0)
    check(abs(d2["grievances"][0]["severity"] - 0.22) < 1e-9, "varsayılan (deepen=True) bugünkü gibi derinleşir")

    with ortam("doymaz", affinity=0.7) as (mood, clock):
        _tercih()
        g1 = _rival_g(mood)
        h1 = _hurt(mood)
        check(g1 is not None, "yakın bağda kırgınlık açıldı")
        steps = []
        for _ in range(10):   # Eray aynı şeyi yakın zamanda 10 kez başkasına yaptırır
            clock[0] += 30.0
            before = _hurt(mood)
            _tercih()
            steps.append(_hurt(mood) - before)
        g10 = _rival_g(mood)
        h10 = _hurt(mood)
        check(g10 is not None and float(g10["severity"]) <= float(g1["severity"]) + 1e-9,
              f"kırgınlık şiddeti ilk değerin üstüne çıkmaz: {g1['severity']} -> {g10 and g10['severity']}")
        # Üst sınır: sönme olmasa bile her tekrar kalan payın 0.16 × güç'ünü ekler (güç = yakınlık 0.7 × şiddet 1);
        # doğrusal toplam (1 + 10 × 0.112) değil, (1 − h) çarpanıyla azalan geometrik yaklaşma.
        bound = 1.0 - (1.0 - h1) * (1.0 - 0.16 * 0.7) ** 10
        check(all(b <= a + 1e-9 for a, b in zip(steps, steps[1:])) and h10 <= bound + 1e-6,
              f"kırgınlıkla azalan etki (her tekrar daha az ekler): {h1:.3f} -> {h10:.3f} ≤ {bound:.3f} {steps}")
        check(len(_causes(mood)) <= 2, f"tekrarlanan olay neden kaydını doldurmaz: {_causes(mood)}")
        # Uzun aradan sonra yine de birleşmede derinleşme yok.
        clock[0] += 3600.0
        _tercih()
        g_late = _rival_g(mood)
        check(g_late is not None and float(g_late["severity"]) <= float(g1["severity"]) + 0.03,
              f"yeniden yeni rakip de kırgınlığı sabit adımla derinleştirmez: {g1['severity']} -> "
              f"{g_late and g_late['severity']}")


# ---------------------------------------------------------------- bağ farkı
def bag_farki():
    with ortam("bag-yakin", affinity=0.6) as (mood, clock):
        _tercih()
        g = _rival_g(mood)
        check(g is not None and 0.0 < float(g["severity"]) < 0.3,
              f"yakın bağda hafif rival_ai kırgınlığı açılır: {g}")
        check(_causes(mood), "yakın bağda neden kaydı var")
        check(mood.label() != "sulk", "kıskançlık tek başına küstürmez (hafif kırgınlık)")
        from soul.affect import grievances as G

        check("chatgpt" not in G._roots(g) and "kıskan" in G._roots(g),
              f"laf sokma izi kıskançlığı tanır, pencere adına bağlanmaz: {G._roots(g)}")
    with ortam("bag-ozel", affinity=0.8) as (mood, clock):
        _tercih()
        check(_rival_g(mood) is not None, "özel bağda da açılır")
    for aff, name in ((0.2, "yeni"), (0.35, "arkadaş")):
        with ortam(f"bag-{name}", affinity=aff) as (mood, clock):
            _tercih()
            check(_rival_g(mood) is None, f"{name} bağda kırgınlık açılmaz")
            check(_causes(mood), f"{name} bağda da neden kaydı var")


# ---------------------------------------------------------------- onarılır
def onarilir():
    from core.understanding.schema import Tutum

    with ortam("onarim", affinity=0.6) as (mood, clock):
        _tercih()
        g0 = _rival_g(mood)
        check(g0 is not None and float(g0.get("repaired") or 0.0) == 0.0, "kırgınlık açık, onarılmamış")
        clock[0] += 60.0
        mood.on_user_message("seni çok seviyorum", signals=[Tutum(tur="sevgi", siddet=0.8)])
        g1 = _rival_g(mood)
        check(g1 is None or float(g1.get("repaired") or 0.0) > 0.0,
              f"sevgi tutumu rival_ai kırgınlığını onarır: {g1}")


# ---------------------------------------------------------------- tek abonelik
def tek_abonelik():
    from core import bus
    from core.mind import initiative, urges

    subs = bus.stats()["subscribers"].get(bus.SCREEN_RIVAL_AI) or []
    check(len(subs) == 1 and subs[0].startswith("jealousy_guard("),
          f"screen.rival_ai'nin tek abonesi duygunun sahibi soul/jealousy_guard: {subs}")
    check(not hasattr(initiative, "_on_rival_ai"), "initiative'in rakip aboneliği kalktı")
    with ortam("tek", affinity=0.6) as (mood, clock):
        calls = []
        real = initiative.feed_event

        def counting(channel, kind, scale=1.0, reason=""):
            calls.append((channel, kind))
            return real(channel, kind, scale=scale, reason=reason)

        with patch.object(initiative, "feed_event", counting):
            _rival()
            check(not calls and urges.level("kiskanclik") == 0.0,
                  f"CT1 B2: rakip penceresi kıskançlık dürtüsü beslemez (yalnız bağlam): {calls}")
            _tercih(0.5)
        check(calls == [("kiskanclik", "baskasini_tercih")], f"kıskançlık dürtüsü olay başına bir kez beslenir: {calls}")
        lvl = urges.level("kiskanclik")
        expect = float(urges.params()["besleme"]["baskasini_tercih"]) * 0.6 * 0.5
        check(abs(lvl - expect) < 0.02, f"dürtü tek besleme kadar: {lvl:.3f} (beklenen {expect:.3f})")
    # Sesli kipte de abonelik yüklenir: initiative yüklendiğinde (eskiden abonelik oradaydı) duygunun sahibi de yüklü.
    code = ("import sys; import core.mind.initiative; from core import bus; "
            "print('jg' if 'soul.jealousy_guard' in sys.modules else 'yok'); "
            "print(bus.stats()['subscribers'].get(bus.SCREEN_RIVAL_AI))")
    env = dict(os.environ, JARVIS_CANLILIK_V1="1")
    out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True, timeout=120,
                         env=env, stdin=subprocess.DEVNULL)
    lines = out.stdout.strip().splitlines()
    check(out.returncode == 0 and lines and lines[0] == "jg" and "jealousy_guard" in lines[-1]
          and "initiative" not in lines[-1],
          f"initiative yüklenince jealousy_guard da abone: {out.stdout} {out.stderr[-300:]}")


# ---------------------------------------------------------------- metin kipi (E1)
def metin_kipi():
    from core import mind
    from core.mind import initiative as I
    from core.mind.initiative import Context
    from soul import affect

    def ctx():
        return Context(activity="diğer", title="Belge - Not Defteri", idle_sec=0, audio=0, fullscreen=False,
                       since_chat=1e9)

    said = []
    with ortam("metin", affinity=0.7) as (mood, clock):
        check(not I._S.callbacks.get("speak"), "metin kipi: konuşmacı (speak) kayıtlı değil")
        with patch.object(mind, "say", lambda *a, **k: said.append(a)), patch.object(I, "sense", ctx), \
                patch.object(I, "boredom", lambda now=None: 0.0):
            _tercih()
            results = []
            for _ in range(120):   # 10 dk, 5 sn'de bir tick
                clock[0] += 5.0
                results.append(I.tick())
        check("jealousy" not in results and not said, f"metin kipinde kendiliğinden söz denemesi yok: {set(results)}")
        check(_causes(mood), "duygu ve neden kaydı var")
        check(_hurt(mood) > 0.0, "kıskançlık duygusu kaydoldu")
        block = affect.prompt_block()
        check("başkasına" in block, f"sonraki istemde neden görünür: {block[:400]}")


# ---------------------------------------------------------------- kilit sırası
def kilit_sirasi():
    from core.mind import initiative, urges, will
    from soul import jealousy_guard, mood as M

    seen = {}
    real_feed = initiative.feed_event
    real_rival = M.apply_rival

    def feed(channel, kind, scale=1.0, reason=""):
        seen["feed_mood"] = _held(M._LOCK)
        seen["feed_jg"] = _held(jealousy_guard._LOCK)
        return real_feed(channel, kind, scale=scale, reason=reason)

    def rival(strength, name="", kaynak=""):
        seen["rival_ini"] = _held(initiative._LOCK)
        seen["rival_will"] = _held(will._LOCK)
        seen["rival_urges"] = _held(urges._LOCK)
        seen["rival_jg"] = _held(jealousy_guard._LOCK)
        return real_rival(strength, name, kaynak=kaynak)

    with ortam("kilit", affinity=0.6) as (mood, clock):
        with patch.object(initiative, "feed_event", feed), patch.object(M, "apply_rival", rival):
            _tercih()
    check(seen.get("feed_mood") is False and seen.get("feed_jg") is False,
          f"dürtü beslemesi mood / jealousy_guard kilidi altında değil: {seen}")
    check(seen.get("rival_ini") is False and seen.get("rival_will") is False and seen.get("rival_urges") is False
          and seen.get("rival_jg") is False, f"mood.apply_rival initiative/will/urges kilidi altında çağrılmaz: {seen}")


# ---------------------------------------------------------------- bayrak kapalı
def bayrak_kapali():
    from core.mind import initiative, urges
    from soul import jealousy_guard as J

    with ortam("kapali", flag=False, affinity=0.6) as (mood, clock):
        h0 = _hurt(mood)
        _rival()
        check(_tercih() == 0.0, "bayrak kapalı: başkasını tercih etkisiz")
        check(urges.level("kiskanclik") == 0.0, "bayrak kapalı: olay dürtü beslemez")
        check(_hurt(mood) == h0 and not _causes(mood), "bayrak kapalı: olay duyguya yazmaz (eski tarama yolu)")
        before = mood.apply_rival(0.9, "ChatGPT")
        check(float(before["axes"]["hurt"]) == h0, "bayrak kapalı: apply_rival etkisiz")
        with patch.object(initiative, "allows_speech", lambda intent, ctx=None: (True, "test")), \
                patch.object(J, "_emit", lambda payload: None):
            ev = J.check(window_titles=["ChatGPT — Chrome"], now=clock[0])
            check(isinstance(ev, dict) and ev.get("trigger") == "ai_window", f"eski yol tetiklenir: {ev}")
            check(abs(_hurt(mood) - (h0 + 0.16 * 0.6)) < 1e-6, f"apply_jealousy(0.6) aynen: {_hurt(mood):.4f}")
            data = mood._load()
            check(abs(float(data["jealousy_until"]) - (clock[0] + 300.0)) < 1e-6, "300 sn bekleme aynen")
            check(not _causes(mood), "eski yol neden kaydı yazmaz (bugünkü gibi)")
            check(J.check(window_titles=["ChatGPT — Chrome"], now=clock[0] + 5) is None, "bekleme: hemen tekrar yok")
            clock[0] += 301.0
            check(mood.jealousy_ready(), "300 sn sonra hazır")
    import re

    src = (ROOT / "soul" / "jealousy_guard.py").read_text(encoding="utf-8")
    m = re.search(r"\ndef note_rivals\(.*?(?=\ndef )", src, re.S)
    check(m and "apply_jealousy" not in m.group(0), "apply_jealousy yalnız bayrak kapalı yolda (note_rivals kullanmaz)")


# ---------------------------------------------------------------- iç dünya parametresi
def ic_dunya_parametresi():
    import yaml

    from core.mind import urges

    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))["ic_dunya"]
    check(isinstance((raw.get("kiskanclik") or {}).get("kirginlik"), (int, float)), "persona: kiskanclik.kirginlik")
    yedek = urges._compute({}, "yedek")
    check("kirginlik" in (yedek.get("kiskanclik") or {}), "persona okunamazsa tek tip yedek")
    urges.set_seed_for_tests("tohum-a")
    a = urges.params()
    urges.set_seed_for_tests("tohum-b")
    b = urges.params()
    urges.set_seed_for_tests(None)
    check(a["kiskanclik"]["kirginlik"] != b["kiskanclik"]["kirginlik"], "kiskanclik.kirginlik günlük kayar")
    ya = urges._compute({"gunluk_kayma": 0.15}, "a")
    yb = urges._compute({"gunluk_kayma": 0.15}, "b")
    check(ya["kiskanclik"]["kirginlik"] != yb["kiskanclik"]["kirginlik"], "yedek de günlük kayar")


if __name__ == "__main__":
    import soul.jealousy_guard  # noqa: F401 — duygunun sahibi (abonelik modül yüklenince)
    import core.mind.initiative  # noqa: F401

    for fn in (ic_dunya_parametresi, tek_abonelik, neden_kaydi, once_sonme, doymaz, bag_farki, onarilir, metin_kipi,
               kilit_sirasi, bayrak_kapali):
        fn()
        print(f"OK {fn.__name__}")
    print(f"jealousy_affect_test: {PASS} kontrol geçti")
