"""C3 "Duygu" Task 3 — laf sokma izi sayaçsız; umursanmama ve ilgisizlik hafif kırgınlık (ADR-044, ADR-043; tasarım §1
"Laf sokma izi", §3 K6 ve "İlgisizlik").

- Bayrak `canlilik.v1` açık: Lucy'nin kırgınlığı en son ne zaman dile getirdiği zamanla sönen bir izdir
  (`kuslik.sitem_izi_tau_sn`); kaç cevap verdiği ipucunu değiştirmez.
- Önceki seslenme cevapsız kalmışken yeni seslenme ("umursanmadım" düzeyi > 0) ve Anlama'nın `ilgisizlik` tutumu
  hafif bir kırgınlık + neden kaydı bırakır; kırgınlık defterine yazılmaz. Mood çağrısı `initiative` kilidi dışında.
- `signals=[]` (Anlama çalıştı, tutum yok) bayrak açıkken kelime yolu (`short_streak`, `_SHORT_OK`) yoktur.
- Bayrak kapalı: `short_streak` ve cevap sıralı laf sokma birebir bugünkü gibi.
Ağ yok; sahte saat; gerçek `data/mood.json` / `data/rapport.json`a dokunulmaz.
"""
import contextlib
import os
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
TMP = Path(tempfile.mkdtemp(prefix="affect_traces_"))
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
def ortam(seed: str = "iz", flag: bool = True):
    """Geçici mood / rapport, temiz initiative, sahte saat, tohumlu günlük kayma, bayrak."""
    from core.mind import initiative, rapport, urges
    from soul import mood

    old_flag = os.environ.get("JARVIS_CANLILIK_V1")
    old_path = mood.MOOD_PATH
    clock = [BASE]
    mood.flush()
    os.environ["JARVIS_CANLILIK_V1"] = "1" if flag else "0"
    urges.set_seed_for_tests(seed)
    try:
        with patch.object(time, "time", lambda: clock[0]), \
                patch.object(rapport, "situation", lambda: {"tur": "", "medya": ""}):
            rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
            initiative.reset_for_tests()
            mood.MOOD_PATH = TMP / f"mood_{seed}_{int(flag)}.json"
            mood.reset()
            yield mood, clock
            mood.flush()
    finally:
        mood.MOOD_PATH = old_path
        urges.set_seed_for_tests(None)
        if old_flag is None:
            os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            os.environ["JARVIS_CANLILIK_V1"] = old_flag


def _tutum(tur: str, siddet: float):
    from core.understanding.schema import Tutum

    return [Tutum(tur=tur, siddet=siddet)]


def _hurt(mood) -> float:
    return float(mood._load()["axes"]["hurt"])


def _hint(i: int = 0) -> str:
    from soul.affect.snapshot import build

    return build().grievances[i][4]


def _causes(mood) -> list:
    return [str(a.get("cause") or "") for a in mood._load().get("appraisals") or []]


def _grievances(mood) -> list:
    import copy

    return copy.deepcopy(mood._load().get("grievances") or [])


# ---------------------------------------------------------------- laf sokma izi
def sitem_izi_zamanla():
    from core.mind import urges

    with ortam("sitem") as (mood, clock):
        mood.on_user_message("sen aptalsın", signals=_tutum("hakaret", 0.8))
        check("henüz söylemedin" in _hint(), f"henüz dile getirmedi: {_hint()}")
        mood.on_lucy_reply("Bana aptalsın demen hiç hoş değildi.")
        check("tonuna yansısın" in _hint(), f"az önce söyledi → yalnız ton: {_hint()}")
        for _ in range(10):
            mood.on_lucy_reply("Hı.")
            mood._on_lucy_spoke(text="Hı.")
        check("tonuna yansısın" in _hint(), f"araya 10 cevap girse de ipucu değişmez (saat durağan): {_hint()}")
        data = mood._load()
        check("reply_count" not in data or int(data.get("reply_count") or 0) == 0,
              "bayrak açık: cevap sayacı (reply_count) yazılmaz")
        check(not any(g.get("mention_turns") for g in data.get("grievances") or []),
              "bayrak açık: cevap sırası (mention_turns) yazılmaz")
        tau = float(urges.params()["kuslik"]["sitem_izi_tau_sn"])
        clock[0] += 1.2 * tau
        check("yakında söyledin" in _hint(), f"iz yarı sönünce: yakında söyledin: {_hint()}")
        for _ in range(10):
            mood.on_lucy_reply("Peki.")
        check("yakında söyledin" in _hint(), f"cevaplar izi söndürmez: {_hint()}")
        clock[0] += 3.0 * tau
        check("uygun bir anda" in _hint(), f"iz sönünce uygun anda: {_hint()}")
        mood.on_lucy_reply("Aptalsın demeni hâlâ unutmadım.")
        check("tonuna yansısın" in _hint(), f"yeniden söyleyince iz tazelenir: {_hint()}")


# ---------------------------------------------------------------- umursanmama (K6)
def ilk_seslenme_kirmaz():
    from core.mind import initiative as I

    with ortam("ilk") as (mood, clock):
        h0, c0 = _hurt(mood), _causes(mood)
        I.note_callout_unanswered()
        check(_hurt(mood) == h0, f"ilk cevapsız seslenme kırmaz: {h0} -> {_hurt(mood)}")
        check(_causes(mood) == c0, "ilk seslenmede neden kaydı yok")
        check(I._unheeded_level() > 0.0, "umursanmadım duygusu yine birikir (alıcılık için)")


def ikinci_seslenme():
    from core.mind import initiative as I, urges

    with ortam("ikinci") as (mood, clock):
        I.note_callout_unanswered()
        clock[0] += 120
        g0 = _grievances(mood)
        h0 = _hurt(mood)
        lvl = I._unheeded_level()
        aff = mood._num(mood._load(), "affinity", 0.55)
        k = float(urges.params()["duygu"]["umursanmama_kirginlik"])
        I.note_callout_unanswered()
        h1 = _hurt(mood)
        check(h1 > h0, f"ikinci cevapsız seslenme kırar: {h0} -> {h1}")
        want = h0 + k * lvl * (0.5 + aff) * (1.0 - h0)
        check(abs(h1 - want) < 1e-6, f"hurt += katsayı × düzey × (0.5 + yakınlık) × (1 − hurt): {h1} / {want}")
        check(h1 < 0.2, f"hafif kırgınlık: {h1}")
        check(any("seslendim, cevap vermedi" in c for c in _causes(mood)), f"neden kaydı: {_causes(mood)}")
        check(_grievances(mood) == g0, "kırgınlık defteri aynı (Eray meşgul olabilir; kabahat değil)")
    # yakın bağda daha çok koyar
    with ortam("ikinci-yakin") as (mood, clock):
        mood.note("test_bag", affinity=0.85 - 0.55)
        I.note_callout_unanswered()
        I.note_callout_unanswered()
        yakin = _hurt(mood)
    with ortam("ikinci-yeni") as (mood, clock):
        mood.note("test_bag", affinity=0.20 - 0.55)
        I.note_callout_unanswered()
        I.note_callout_unanswered()
        yeni = _hurt(mood)
    check(yakin > yeni > 0.0, f"yakın bağda umursanmamak daha çok koyar: {yakin} > {yeni}")


def eray_konusunca():
    from core.mind import initiative as I

    with ortam("konusunca") as (mood, clock):
        I.note_callout_unanswered()
        I.note_user_chat()
        h0, c0 = _hurt(mood), _causes(mood)
        I.note_callout_unanswered()
        check(_hurt(mood) == h0, f"Eray konuşunca sonraki seslenme kırmaz: {h0} -> {_hurt(mood)}")
        check(_causes(mood) == c0, "neden kaydı yok")


def kilit_sirasi():
    """`apply_ignored` initiative kilidi tutulurken çağrılmaz: kendi kilidini tutan sahte mood başka bir iş
    parçacığından initiative kilidini alabilmeli (tutulsaydı ters sıra kilitlenme doğardı)."""
    from core.mind import initiative as I
    from soul import mood as M

    seen = []

    def fake_apply_ignored(level, kaynak="seslenme"):
        got = []

        def other():
            ok = I._LOCK.acquire(timeout=1.0)
            got.append(ok)
            if ok:
                I._LOCK.release()

        with M._LOCK:   # sahte mood kendi kilidini tutuyor
            th = threading.Thread(target=other)
            th.start()
            th.join(2.0)
        seen.append((I._LOCK._is_owned(), bool(got and got[0]), float(level), kaynak))
        return {}

    with ortam("kilit") as (mood, clock):
        with patch.object(M, "apply_ignored", fake_apply_ignored):
            I.note_callout_unanswered()
            I.note_callout_unanswered()
    check(len(seen) == 1, f"yalnız ikinci seslenme duygu olayı üretir: {seen}")
    owned, other_got, level, kaynak = seen[0]
    check(not owned, "apply_ignored initiative kilidi altında çağrılmadı")
    check(other_got, "başka iş parçacığı initiative kilidini alabildi (kilit bırakılmıştı)")
    check(level > 0.0 and kaynak == "seslenme", f"olay önceki düzeyi taşır: {level} / {kaynak}")


# ---------------------------------------------------------------- ilgisizlik (Anlama tutumu)
def ilgisizlik_tutumu():
    from core.mind import urges

    with ortam("ilgisiz") as (mood, clock):
        g0 = _grievances(mood)
        h0 = _hurt(mood)
        aff = mood._num(mood._load(), "affinity", 0.55)
        k = float(urges.params()["duygu"]["umursanmama_kirginlik"])
        mood.on_user_message("ok", signals=_tutum("ilgisizlik", 0.7))
        h1 = _hurt(mood)
        check(h1 > h0, f"ilgisizlik tutumu hafif kırar: {h0} -> {h1}")
        want = h0 + k * 0.7 * (0.5 + aff) * (1.0 - h0)
        check(abs(h1 - want) < 1e-6, f"aynı hafif kırgınlık yolu: {h1} / {want}")
        check(h1 < 0.2, f"hafif: {h1}")
        check(any("geçiştirdi" in c for c in _causes(mood)), f"neden kaydı: {_causes(mood)}")
        check(_grievances(mood) == g0, "kırgınlık defterine yazılmaz")
        check(mood._load()["tone"][-1]["tone"] == "ilgisiz", f"konuşma tonu ilgisiz: {mood._load()['tone']}")
    with ortam("ilgisiz-yok") as (mood, clock):
        h0 = _hurt(mood)
        for _ in range(3):
            mood.on_user_message("ok", signals=[])
        check(_hurt(mood) == h0, f"signals=[] üç 'ok' kırmaz (kelime yolu canlıda yok): {h0} -> {_hurt(mood)}")
        check(int(mood._load().get("short_streak") or 0) == 0, "bayrak açık + Anlama: short_streak kullanılmaz")
        check(not any("kısa" in c for c in _causes(mood)), "short_reply neden kaydı yok")
    with ortam("ilgisiz-eski-cagiran") as (mood, clock):
        h0 = _hurt(mood)
        for _ in range(3):
            mood.on_user_message("ok")   # anlam kutusu olmayan eski çağıran (signals=None): eski kelime yolu
        check(_hurt(mood) > h0, "signals=None eski çağıran: kelime yolu sürer (R8)")


# ---------------------------------------------------------------- bayrak kapalı
def bayrak_kapali():
    from core.mind import initiative as I
    from soul.affect import grievances as G

    for sig in (None, []):
        with ortam(f"kapali-kisa-{sig is None}", flag=False) as (mood, clock):
            h0 = _hurt(mood)
            mood.on_user_message("ok", signals=sig)
            mood.on_user_message("ok", signals=sig)
            check(int(mood._load()["short_streak"]) == 2, f"bayrak kapalı ({sig}): short_streak sayar")
            check(_hurt(mood) == h0, "iki 'ok' henüz kırmaz")
            mood.on_user_message("ok", signals=sig)
            check(int(mood._load()["short_streak"]) == 0, "üçüncüde sıfırlanır")
            check(abs(_hurt(mood) - (h0 + 0.03)) < 1e-9, f"bayrak kapalı: +0.03 kırgınlık: {_hurt(mood)}")
            check(mood._load()["last_trigger"] == "short_reply", "bayrak kapalı: short_reply tetiği")
    with ortam("kapali-ilgisiz", flag=False) as (mood, clock):
        h0 = _hurt(mood)
        mood.on_user_message("ok", signals=_tutum("ilgisizlik", 0.9))
        check(_hurt(mood) == h0, "bayrak kapalı: ilgisizlik tutumunun etkisi yok")
    with ortam("kapali-seslenme", flag=False) as (mood, clock):
        h0 = _hurt(mood)
        I.note_callout_unanswered()
        I.note_callout_unanswered()
        check(_hurt(mood) == h0, "bayrak kapalı: umursanmama kırgınlığa bağlanmaz")
        check(not any("seslendim" in c for c in _causes(mood)), "bayrak kapalı: neden kaydı yok")
    with ortam("kapali-sitem", flag=False) as (mood, clock):
        mood.on_user_message("sen aptalsın")
        check("henüz söylemedin" in _hint(), "bayrak kapalı: henüz söylemedin")
        mood.on_lucy_reply("Bana aptalsın demen hiç hoş değildi.")
        check("tonuna yansısın" in _hint(), f"bayrak kapalı: az önce: {_hint()}")
        mood.on_lucy_reply("Hı.")
        mood.on_lucy_reply("Hı.")
        check("yakında söyledin" in _hint(), f"bayrak kapalı: cevap sıralı (2 cevap → yakında): {_hint()}")
        mood.on_lucy_reply("Hı.")
        mood.on_lucy_reply("Hı.")
        check("uygun bir anda" in _hint(), f"bayrak kapalı: 4 cevap → uygun anda: {_hint()}")
        check(int(mood._load()["reply_count"]) == 5, "bayrak kapalı: reply_count sayar")
        check(G.RECENT_REPLIES == 2 and G.REST_REPLIES == 4, "bayrak kapalı sabitleri aynen")


def tau_okunamazsa_ton_yeter():
    """m6: sitem izi tau'su okunamazsa (persona / params bozuk) ipucu tekrar eden iğneye değil, güvenli "ton yeter"
    bandına düşer."""
    from soul.affect import grievances as G

    g = {"cause": "bana aptal dedi", "last_mention": BASE - 10.0}
    with patch.object(G, "_sitem_tau", lambda: None):
        hint = G.voice_hint(g, now=BASE)
    check("ton yeter" in hint and "iğne" not in hint, f"tau yok → ton yeter: {hint}")
    check("henüz söylemedin" in G.voice_hint({"cause": "x"}, now=BASE), "hiç söylemediyse ipucu aynen")


# ---------------------------------------------------------------- iç dünya parametreleri
def ic_dunya_parametreleri():
    import yaml

    from core.mind import urges

    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))["ic_dunya"]
    check(isinstance(raw["kuslik"].get("sitem_izi_tau_sn"), (int, float)), "persona: kuslik.sitem_izi_tau_sn")
    check(isinstance(raw["duygu"].get("umursanmama_kirginlik"), (int, float)), "persona: duygu.umursanmama_kirginlik")
    yedek = urges._compute({}, "yedek")
    check("sitem_izi_tau_sn" in yedek["kuslik"] and "umursanmama_kirginlik" in yedek["duygu"],
          "persona okunamazsa tek tip yedek")
    urges.set_seed_for_tests("tohum-a")
    a = urges.params()
    urges.set_seed_for_tests("tohum-b")
    b = urges.params()
    urges.set_seed_for_tests(None)
    check(a["kuslik"]["sitem_izi_tau_sn"] != b["kuslik"]["sitem_izi_tau_sn"], "sitem izi günlük kayar")
    check(a["duygu"]["umursanmama_kirginlik"] != b["duygu"]["umursanmama_kirginlik"], "umursanmama günlük kayar")
    ya = urges._compute({"gunluk_kayma": 0.15}, "a")
    yb = urges._compute({"gunluk_kayma": 0.15}, "b")
    check(ya["kuslik"]["sitem_izi_tau_sn"] != yb["kuslik"]["sitem_izi_tau_sn"]
          and ya["duygu"]["umursanmama_kirginlik"] != yb["duygu"]["umursanmama_kirginlik"], "yedek de günlük kayar")
    # önceki kayma dizisi aynı kalır (yeni anahtarlar sona eklendi)
    check(set(a["duygu"]) >= {"konusma_yorgunlugu_tau_sn", "umursanmama_kirginlik"}, "duygu bölümü tam")


if __name__ == "__main__":
    for fn in (ic_dunya_parametreleri, sitem_izi_zamanla, ilk_seslenme_kirmaz, ikinci_seslenme, eray_konusunca,
               kilit_sirasi, ilgisizlik_tutumu, bayrak_kapali, tau_okunamazsa_ton_yeter):
        fn()
        print(f"OK {fn.__name__}")
    print(f"affect_traces_test: {PASS} kontrol geçti")
