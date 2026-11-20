"""C3 "Duygu" Task 1 — küslük (`kus`) kırgınlıktan doğar, zamanla ve gönül almayla çözülür (ADR-044; tasarım §1).

- Bayrak `canlilik.v1` açık: küslük tur saymaz. Açık bir kırgınlık açılınca ya da derinleşince doğar, kendiliğinden
  söner (yakınlık, rica, öfke çarpanlarıyla), özür / sıcak söz / okşama çözer; Lucy'nin cevapları dokunmaz.
- Süre ölçüleri tohumlu benzetimden (`tools/affect_sim.py`, 8 tohum; medyanlar, None = pencereden uzun = ∞).
- Bayrak kapalı: `sulk_turns` yolu birebir bugünkü gibi.
Ağ yok; sahte saat; gerçek `data/mood.json` / `data/rapport.json`a dokunulmaz.
"""
import ast
import contextlib
import os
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
TMP = Path(tempfile.mkdtemp(prefix="sulk_affect_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
try:
    import config.settings  # noqa: F401 — .env'i override=True ile yükler; bayrak ortamı ONDAN SONRA yazılır
except ImportError:
    pass

PASS = 0
SEEDS = range(8)
BASE = time.mktime((2026, 11, 20, 12, 0, 0, 0, 0, -1))


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def ortam(seed: str = "sulk", flag: bool = True):
    """Geçici mood / rapport, sahte saat, tohumlu günlük kayma, bayrak."""
    from core.mind import rapport, urges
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


def _hakaret(mood):
    return mood.on_user_message("sen aptalsın", signals=_tutum("hakaret", 0.8))


def _esik() -> float:
    from core.mind import urges

    return float(urges.params()["kuslik"]["esik"])


_SWEEP: dict = {}


def _sweep(name: str) -> list:
    if name not in _SWEEP:
        from tools import affect_sim as S

        _SWEEP[name] = S.sweep(name, seeds=SEEDS, minutes=240, step_sec=20)
    return _SWEEP[name]


def _med(name: str, key: str = "kus_bitti_dk") -> float:
    from tools import affect_sim as S

    return S.medyan([r[key] for r in _sweep(name)])


# ---------------------------------------------------------------- birim
def kuslik_sayacsiz():
    with ortam("sayacsiz") as (mood, clock):
        _hakaret(mood)
        k0 = mood.kus_level()
        check(k0 >= _esik(), f"hakaret küstürdü: {k0}")
        for _ in range(50):
            mood.on_lucy_reply("Hı.")
            mood._on_lucy_spoke(text="Hı.")
        k1 = mood.kus_level()
        check(abs(k1 - k0) < 1e-12, f"50 Lucy cevabı küslüğü değiştirmez (saat durağan): {k0} -> {k1}")
        check(mood.status()["sulk_turns"] == 0, "bayrak açık: sulk_turns yazılmaz (status 0)")
        check(int(mood._load().get("sulk_turns") or 0) == 0, "bayrak açık: veride sulk_turns 0 kalır")
        check("kus" in mood.status(), "status() küslük düzeyini gösterir (debugPanel)")
        check(mood.label() == "sulk", "küslük sürüyor")


def kirginliktan_dogar():
    from soul.affect import grievances

    with ortam("dogar") as (mood, clock):
        _hakaret(mood)
        check(mood.label() == "sulk", f"hakaret tutumu küstürür: {mood.label()}")
        check(mood.is_sulking() and mood.emotion_axes()["sulking"], "is_sulking / emotion_axes küslüğü görür")
    with ortam("dogar-yokluk") as (mood, clock):
        mood.apply_absence(70)
        check(bool(grievances.open_list(mood._load())), "70 dk habersiz yokluk kırgınlık açar (sitem)")
        check(mood.label() != "sulk", f"hafif kırgınlık tek başına küstürmez: {mood.label()} / {mood.kus_level()}")
        check(0.0 < mood.kus_level() < _esik(), f"küslük eşiğin altında kalır: {mood.kus_level()}")


def ofkeyken_ozur_tek_seferde_bitirmez():
    with ortam("ofke-ozur") as (mood, clock):
        _hakaret(mood)
        mood.set_axes(anger=0.9)
        check(mood.is_furious(), "öfke ANGER_FURIOUS üstünde")
        k0 = mood.kus_level()
        mood.on_user_message("özür dilerim, haklısın, kırmak istemedim", signals=_tutum("ozur", 1.0))
        k1 = mood.kus_level()
        check(k1 < k0, f"samimi özür küslüğü biraz çözer: {k0} -> {k1}")
        check(mood.label() == "sulk", f"öfke yüksekken samimi özür küslüğü tek seferde bitirmez: {k1}")


def rica_hissi_silmez():
    from core.mind import rapport
    from soul.affect import grievances

    out, at_event = {}, {}
    for rica in (False, True):
        with ortam("rica-taban") as (mood, clock):
            _hakaret(mood)
            clock[0] += 5 * 60
            if rica:   # canlı sıra: Anlama'nın davranış değişikliği (rica kabulü) duygudan önce uygulanır
                rapport.accept("kuslik", "azalt", "bana bu kadar küsme", siddet=0.8, gecerlilik="bugun",
                               current={"tur": "", "medya": ""}, now=clock[0])
            mood.on_user_message("bana bu kadar küsme", signals=[])
            at_event[rica] = mood.kus_level()
            if rica:
                check(float(mood._load()["kus"].get("rica") or 0.0) < 0.0, "rica Eray'ın sözünde saklandı")
            clock[0] += 15 * 60
            out[rica] = (mood.kus_level(), grievances.floor(mood._load()), mood.emotion_axes()["hurt"])
    check(abs(at_event[True] - at_event[False]) < 1e-12, "rica geriye dönük işlemez (söz anına kadar aynı)")
    check(out[True][0] < out[False][0], f"rica küslüğü kısaltır: {out[True][0]} < {out[False][0]}")
    check(out[True][1] == out[False][1], f"rica kırgınlık tabanına dokunmaz: {out[True][1]} / {out[False][1]}")
    check(abs(out[True][2] - out[False][2]) < 1e-9, "rica kırgınlık eksenine dokunmaz")


def kirginlik_yoksa_kus_yok():
    from soul.affect import grievances

    with ortam("taban") as (mood, clock):
        _hakaret(mood)
        clock[0] += 15 * 60
        check(mood.kus_level() > 0.0, "küslük henüz sürüyor")
        data = mood._load()
        for g in data["grievances"]:
            g["repaired"] = g["severity"]   # gönlü tamamen alındı (en kısa barışma süresi geçti)
        mood.on_user_message("neyse", signals=[])   # grievances.tick kapatır
        check(not grievances.open_list(mood._load()), "kırgınlık defteri kapandı")
        check(mood.kus_level() == 0.0, f"açık kırgınlık yoksa küslük yok: {mood.kus_level()}")
        check(float((mood._load().get("kus") or {}).get("duzey") or 0.0) == 0.0, "saklı küslük düzeyi de sıfırlandı")
        check(mood.label() != "sulk", "etiket küs değil")


def istem_sayisiz():
    from soul import affect

    with ortam("istem") as (mood, clock):
        _hakaret(mood)
        texts = []
        for _adim in range(2):
            d = mood.prompt_directives()
            block = affect.prompt_block()
            check(not re.search(r"\btur\b", d, re.IGNORECASE), f"yönergede 'tur' yok: {d}")
            check(not re.search(r"\btur\b", block, re.IGNORECASE), "duygu bloğunda 'tur' yok")
            check(not re.search(r"\d", d), f"yönergede rakam yok: {d}")
            for line in block.splitlines():
                if line.startswith("- Hislerin") or line.startswith("- Davranış"):
                    check(not re.search(r"\d", line), f"his / davranış satırında rakam yok: {line}")
            texts.append(block)
            clock[0] += 8 * 60
            mood.on_user_message("özür dilerim", signals=_tutum("ozur", 0.6))
        check("küssün" in texts[0], f"küslük his sözüyle bloğa girer: {texts[0]}")
        mood._load()["kus"]["duzey"] = _esik() * 0.75   # eşiğin altına çözülmüş (his bandında)
        block = affect.prompt_block()
        check(mood.label() != "sulk" and "küslüğün çözülüyor" in block, f"çözülen küslük his sözüyle: {block}")
        hisler = [ln for ln in block.splitlines() if ln.startswith("- Hislerin")]
        check(hisler and not re.search(r"\d", hisler[0]), "çözülüyor satırında rakam yok")
    with ortam("istem-yokluk") as (mood, clock):
        mood.apply_absence(70)
        block = affect.prompt_block()
        check("küssün" not in block and "küslüğün çözülüyor" not in block,
              f"hiç küsmediyse (yalnız sitem) küslük sözü yok: {block}")


def rica_kilit_disinda():
    """Kilit sırası: Eray'ın küslük ricası (`rapport.tilt`) hiçbir yolda mood kilidi altında okunmaz."""
    from core.mind import rapport
    from soul import affect

    seen = []
    real = rapport.tilt

    def spy(*a, **kw):
        from soul import mood as m

        seen.append(m._LOCK._is_owned())
        return real(*a, **kw)

    # Okuma yolları rapport'a HİÇ gitmez (initiative kilidi altında boredom → emotion_axes → label çağrılıyor;
    # rapport.accept rapport kilidi altında initiative kilidini alıyor → ters sıra kilitlenme doğardı).
    with ortam("okuma") as (mood, clock):
        _hakaret(mood)
        rapport.accept("kuslik", "azalt", "bana bu kadar küsme", siddet=0.8, gecerlilik="bugun",
                       current={"tur": "", "medya": ""}, now=clock[0])
        mood.on_user_message("bana bu kadar küsme", signals=[])
        clock[0] += 60
        reads = []

        def read_spy(*a, **kw):
            reads.append(1)
            return real(*a, **kw)

        with patch.object(rapport, "tilt", read_spy), patch.object(rapport, "situation", lambda: 1 / 0):
            check(mood.label() == "sulk", "küs (okuma yolu)")
            mood.emotion_axes(), mood.is_sulking(), mood.status(), mood.kus_level(), mood.is_active()
            mood.prompt_line(), mood.prompt_directives(), mood.avatar_emotion(), mood.bias_emotion("happy")
            affect.prompt_block(), affect.expression()
        check(not reads, f"okuma yolları rapport.tilt çağırmaz: {len(reads)}")
    with ortam("kilit") as (mood, clock):
        with patch.object(rapport, "tilt", spy):
            _hakaret(mood)
            clock[0] += 60
            mood.on_user_message("neyse", signals=[])
            mood.on_user_message("özür dilerim", signals=_tutum("ozur", 0.4))
            mood.on_user_message("canım", signals=_tutum("sevgi", 0.5))
            mood.on_user_message("haha", signals=_tutum("saka", 0.5))
            mood.apply_touch("headpat", "head", 0.5)
            mood.apply_touch("shake", "body", 0.5)
            mood.apply_absence(70)
            mood.apply_apology(0.5)
            mood.apply_compliment(0.5)
            mood.note("test", valence=0.01)
            mood.tick_turn()
            mood.note_spoken("Hı.")
            mood.label(), mood.status(), mood.emotion_axes(), mood.is_sulking(), mood.is_active()
            affect.prompt_block()
            mood.prompt_line()
    check(seen, "rica en az bir kez okundu")
    check(not any(seen), f"rapport.tilt mood kilidi altında çağrılmadı: {seen.count(True)} / {len(seen)}")


def bayrak_kapali():
    with ortam("kapali", flag=False) as (mood, clock):
        d = mood.on_user_message("sen aptalsın")
        check(d["sulk_turns"] == 2, f"bayrak kapalı: hakaret 2 tur: {d['sulk_turns']}")
        check(mood.label() == "sulk", "bayrak kapalı: küs")
        mood.on_lucy_reply("Hıh.")
        check(mood.status()["sulk_turns"] == 1, "bayrak kapalı: cevapla bir tur azalır")
        mood.set_axes(anger=0.1)
        mood.on_user_message("özür dilerim canım, haklısın, kırmak istemedim")
        check(mood.status()["sulk_turns"] == 0, "bayrak kapalı: samimi özür + düşük öfke barıştırır")
        check(float((mood._load().get("kus") or {}).get("duzey") or 0.0) == 0.0, "bayrak kapalı: kus yazılmaz")
        check(mood.kus_level() == 0.0, "bayrak kapalı: kus_level 0")
    from soul import affect

    with ortam("kapali-istem", flag=False) as (mood, clock):
        mood.on_user_message("sen aptalsın")
        block = affect.prompt_block()
        check(mood.label() == "sulk", "bayrak kapalı: küs (tur)")
        check("küssün" not in block and "küslüğün çözülüyor" not in block,
              f"bayrak kapalı: duygu bloğuna yeni küslük sözü girmez (istem birebir eski): {block}")
        check("tur daha küs kal" in mood.prompt_directives(), "bayrak kapalı: eski tur yönergesi aynen")


def kaynak_denetimi():
    """`data["sulk_turns"] =` ataması yalnız bayrak kapalı dalda: `not _canlilik()` / `not live` gövdesi ya da
    `if _canlilik():`'in else / elif kolu."""
    src = (ROOT / "soul" / "mood.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    parents: dict = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    def is_off_guard(test) -> bool:
        parts = test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And) else [test]
        for p in parts:
            if isinstance(p, ast.UnaryOp) and isinstance(p.op, ast.Not):
                x = p.operand
                if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "_canlilik":
                    return True
                if isinstance(x, ast.Name) and x.id == "live":
                    return True
        return False

    def is_on_test(test) -> bool:
        return isinstance(test, ast.Call) and isinstance(test.func, ast.Name) and test.func.id == "_canlilik"

    def guarded(node) -> bool:
        child, cur = node, parents.get(node)
        while cur is not None:
            if isinstance(cur, ast.If) and child in cur.body and is_off_guard(cur.test):
                return True
            if isinstance(cur, ast.If) and child in cur.orelse and is_on_test(cur.test):
                return True   # `if _canlilik(): … else/elif …` — else kolu bayrak kapalı yoldur
            child, cur = cur, parents.get(cur)
        return False

    writes = []
    for node in ast.walk(tree):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
            node, ast.AugAssign) else []
        for tgt in targets:
            if isinstance(tgt, ast.Subscript) and isinstance(tgt.slice, ast.Constant) \
                    and tgt.slice.value == "sulk_turns":
                writes.append(node)
    check(writes, "denetlenecek sulk_turns yazımı bulundu")
    bad = [n.lineno for n in writes if not guarded(n)]
    check(not bad, f"bayrak açık yolda sulk_turns yazımı yok (satırlar: {bad})")
    from soul import mood

    check("kus" in mood.DEFAULTS, "DEFAULTS['kus'] (eski mood.json varsayılanla okunur)")


def ic_dunya_kuslik():
    import yaml

    from core.mind import urges

    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))["ic_dunya"]["kuslik"]
    keys = ("alinganlik", "tau_sn", "esik", "tekrar_derinlik", "yakinlik_etkisi", "rica_etkisi", "ofke_etkisi",
            "onarim", "sicaklik", "oksama")
    for key in keys:
        check(isinstance(raw.get(key), (int, float)), f"persona.yaml ic_dunya.kuslik.{key} tek yerde")
    yedek = urges._compute({}, "yedek")
    check(all(k in yedek["kuslik"] for k in keys), "persona okunamazsa tek tip yedek kuslik bölümü")
    urges.set_seed_for_tests("tohum-a")
    a = urges.params()["kuslik"]
    urges.set_seed_for_tests("tohum-b")
    b = urges.params()["kuslik"]
    urges.set_seed_for_tests(None)
    check(a != b, f"günlük kayma kuslik'e de uygulanır: {a} / {b}")
    ya = urges._compute({"gunluk_kayma": 0.15}, "a")["kuslik"]
    yb = urges._compute({"gunluk_kayma": 0.15}, "b")["kuslik"]
    check(ya != yb, "yedek kuslik de günlük kayar")


# ---------------------------------------------------------------- tohumlu benzetim (8 tohum)
def zamanla_cozulur():
    rows = _sweep("hakaret")
    sure = [r["kus_bitti_dk"] for r in rows]
    check(all(s is not None and 15.0 <= s <= 90.0 for s in sure), f"onarımsız hakarette küslük 15–90 dk: {sure}")
    check(len(set(sure)) > 1, f"tohumlar arasında süre değişir: {sure}")
    for r in rows:
        kus, kirgin = r["kus_bitti_dk"], r["kirginlik_bitti_dk"]
        check(kirgin is None or kirgin > kus, f"kırgınlık küslükten uzun sürer: {kirgin} > {kus}")
        after = [lab for dk, lab in r["etiketler"] if dk >= kus]
        check(after and after[0] == "annoyed", f"küslük bitince 'kırgın ama konuşuyor' (annoyed): {r['etiketler']}")


def ozur_samimiyeti():
    s, z, h = _med("hakaret_samimi_ozur"), _med("hakaret_zayif_ozur"), _med("hakaret")
    check(s < z < h, f"süre sıralaması samimi < zayıf < özürsüz: {s} / {z} / {h}")


def tekrar_daha_derin():
    from tools import affect_sim as S

    t = S.medyan([r["kus_son_hakaretten_dk"] for r in _sweep("tekrar_hakaret")])
    h = _med("hakaret")
    check(t > h, f"tekrar hakaret (son hakaretten) ilkinden uzun: {t} > {h}")


def rica_kisaltir():
    r, h = _med("hakaret_rica"), _med("hakaret")
    check(r < h, f"'bana bu kadar küsme' ricası kısaltır: {r} < {h}")


def yakinlik():
    y, n = _med("yakin_bag"), _med("yeni_bag")
    check(y < n, f"yakın bağda daha çabuk barışır: {y} < {n}")


def sicak_sohbet():
    w, h = _med("hakaret_sicak_sohbet"), _med("hakaret")
    check(w < h, f"sıcak sohbet çözülmeyi hızlandırır: {w} < {h}")


def cok_cevap():
    a = [r["kus_bitti_dk"] for r in _sweep("hakaret_cok_cevap")]
    b = [r["kus_bitti_dk"] for r in _sweep("hakaret")]
    check(a == b, f"50 Lucy cevabı küslük süresini değiştirmez: {a} / {b}")


def medyan_yardimcisi():
    from tools import affect_sim as S

    check(S.medyan([1.0, None, 3.0]) == 3.0, "None = ∞ (sona sıralanır)")
    check(S.medyan([None, None, 1.0]) == float("inf"), "çoğunluk None → ∞")
    check(S.medyan([1.0, 2.0, 3.0, 4.0]) == 2.5, "çift sayıda ortalama")
    check(S.medyan([1.0, 2.0, None, None]) == float("inf"), "ortanın biri ∞ → ∞")


if __name__ == "__main__":
    for fn in (medyan_yardimcisi, kaynak_denetimi, ic_dunya_kuslik, kuslik_sayacsiz, kirginliktan_dogar,
               ofkeyken_ozur_tek_seferde_bitirmez, rica_hissi_silmez, kirginlik_yoksa_kus_yok, istem_sayisiz,
               rica_kilit_disinda, bayrak_kapali, zamanla_cozulur, ozur_samimiyeti, tekrar_daha_derin, rica_kisaltir, yakinlik,
               sicak_sohbet, cok_cevap):
        fn()
        print(f"OK {fn.__name__}")
    print(f"sulk_affect_test: {PASS} kontrol geçti")
