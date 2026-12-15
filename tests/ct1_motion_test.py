"""CT1 B9 (canlı test 1, bulgu 11) — Eray varken de gezinme: `hareket` dürtüsü + boş monitörde keşif.

Eray: "ağır iş yokken iki monitörde de, özellikle sol monitör boşken orada takılabilir; her zaman etrafta." Bugün
gezinme yalnız tick tetiğinde ve sıkılma ≥ 0.35 + etkinlik beyaz listesindeydi; yön rastgele 140 px.

The urge to roam comes from the ADR-044 urge engine (`urges` channel `hareket`, not floor-bound): boredom and an
empty monitor feed it, `initiative.tick` rolls it each step; receptivity `body_receptivity("hareket")` =
manners(activity) × (1 + request tilt) × listening share(floor). Eray's presence does NOT zero it. One mind (ADR-065):
a fired urge WAKES her life loop (`self_loop.uyandir("durtu", durtu="hareket")`); whether she walks is her decision.
These sims count the wakes. The place is the shell's (`body/destinations.resolve("kesif")`, pure). Seeded; fake
shell; no Qt window.
"""
import contextlib
import hashlib
import json
import os
os.environ.setdefault("JARVIS_YASAM_V1", "1")   # her own-life loop is off by default since 2026-12-15; this test exercises it
import random
import statistics
import sys
import tempfile
import threading
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="ct1_motion_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
import config.settings  # noqa: E402,F401  (.env loads with override=True: the env below is written AFTER it)

# Lucy's life / will stores: fail-closed isolation (abort if not under TMP).
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")


def _yalitim():
    from core.mind import commitments, life, rapport, will
    from soul import mood

    with mood._WRITE_LOCK:
        mood._PENDING = None
    mood.MOOD_PATH = TMP / "mood.json"
    commitments.reset_for_tests(str(TMP / "commitments.json"))
    for ad, yol in (("life", life.STORE), ("will", will.STORE), ("rapport", rapport.STORE),
                    ("mood", mood.MOOD_PATH), ("commitments", commitments.STORE)):
        if TMP.resolve() not in Path(yol).resolve().parents:
            raise SystemExit(f"ABORT: {ad} store not under temp dir: {yol}")


_yalitim()

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _ctx(activity: str, since_chat: float = 1e9):
    from core.mind.initiative import Context

    return Context(activity=activity, title="x", idle_sec=0, audio=0, fullscreen=False, since_chat=since_chat)


def _fresh(seed: str):
    from core import posture
    from core.mind import commitments, initiative as I, rapport, urges as U
    from soul import mood

    I.reset_for_tests()
    U.reset_for_tests()
    U.set_seed_for_tests(seed)
    rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
    commitments.reset_for_tests(str(TMP / f"commitments_{seed}.json"))
    posture.reset_machine()
    mood.flush()
    mood.MOOD_PATH = TMP / f"mood_{seed}.json"
    mood.reset()
    return I, U


@contextlib.contextmanager
def _world(I, clock, activity="diğer", boredom=0.5, empty=False, can_roam=True):
    """Sahte dünya: saat, algı, sıkılma, 'yerinde dur' kuralı ve monitör boşluğu (gerçek masaüstü yok)."""
    from core import state_manager
    from core.mind import body_urge

    with patch.object(I, "boredom", lambda now=None: boredom), patch.object(I, "sense", lambda: _ctx(activity)), \
         patch.object(I.time, "time", lambda: clock[0]), \
         patch.object(state_manager, "can", lambda action, now=None: can_roam if action == "roam" else True), \
         patch.object(body_urge, "empty_monitor", lambda: empty), \
         patch.object(I, "_lucy_audible", lambda: False):
        yield


@contextlib.contextmanager
def _wakes(clock, t0=0.0):
    """Record her life loop's `hareket` wakes (the urge rose); the urge is spent as her `git: gez` would spend it."""
    from core.mind import self_loop as SL, urges as U

    seen: list[float] = []

    def wake(olay, ayrinti="", durtu="", now=None):
        if durtu == "hareket":
            seen.append(clock[0] - t0)
            U.discharge("hareket", "spoke", now=clock[0])

    with patch.object(SL, "uyandir", wake):
        yield seen


def _sim(seed: int, holder: str = "bos", activity: str = "diğer", minutes: int = 60, boredom: float = 0.5,
         empty: bool = False) -> list[float]:
    """Eray at the PC (presence `present`), Lucy has no job; a 5 s tick (engineering period). Returns the moments (s)
    the urge to roam woke her life loop."""
    from core import presence as P
    from core.mind import urges as U

    I, _ = _fresh(f"sim-{seed}")
    I._RNG.seed(seed)
    clock = [50_000.0]
    t0 = clock[0]
    I.register(roam=lambda hedef=None: True)
    P.observe(0.0, 0.0, now=clock[0])
    check(P.state() == "present", "Eray bilgisayar başında")
    U.floor_set(holder)
    with _world(I, clock, activity=activity, boredom=boredom, empty=empty), _wakes(clock, t0) as moves:
        for _ in range(minutes * 12):
            clock[0] += 5.0
            I.tick()
    I.reset_for_tests()
    return moves


def _gaps(xs):
    return [b - a for a, b in zip(xs, xs[1:])]


# ---------------------------------------------------------------- testler
def eray_varken_gezinir():
    runs = {sd: _sim(sd) for sd in range(1, 6)}
    counts = [len(v) for v in runs.values()]
    check(all(n >= 1 for n in counts), f"Eray varken 60 dk'da her tohumda en az bir gezinme: {counts}")
    gaps = [g for v in runs.values() for g in _gaps([0.0, *v])]
    cv = statistics.pstdev(gaps) / statistics.mean(gaps)
    check(cv > 0.5, f"gezinme aralıkları düzensiz (sabit saat yok): CV {cv:.2f}")
    # E2E 2026-11-21 (Eray: "her zaman etrafta"): sıklık artırıldı; sınır "durmadan değil" sigortasıdır (~3 dk'da bir).
    check(max(counts) <= 20, f"birkaç kez, durmadan değil: {counts}")
    print(f"  gezinme (diğer, sıkılma 0.5, zemin boş, 60 dk, 5 tohum): {counts}; CV {cv:.2f}; "
          f"aralık en kısa {min(gaps):.0f} sn, en uzun {max(gaps):.0f} sn")
    return counts


def eray_konusurken_gezinmez(bos_counts):
    eray = [len(_sim(sd, holder="eray")) for sd in range(1, 6)]
    check(sum(eray) < sum(bos_counts), f"Eray konuşurken daha az gezinir (dinleme payı): {eray} < {bos_counts}")
    print(f"  zemin Eray'da: {eray} (zemin boş: {bos_counts})")


def bos_monitor_besler(bos_counts):
    dolu = [len(_sim(sd, empty=True)) for sd in range(1, 6)]
    check(sum(dolu) > sum(bos_counts), f"boş monitör hareket dürtüsünü besler: {dolu} > {bos_counts}")
    print(f"  bir monitör boşken: {dolu}")


def agir_iste_gezinmez():
    from core.mind import commitments

    I, U = _fresh("agir")
    clock = [70_000.0]
    with _world(I, clock):
        r0 = I.body_receptivity("hareket", _ctx("diğer"))
        check(r0 > 0.0, f"iş yokken alıcılık var: {r0:.3f}")
        jid = commitments.begin("masaüstüne bir not dosyası oluştur", task_id="turn-ct1-motion")
        check(bool(commitments.running_id()) and jid, "Lucy bir iş yapıyor")
        check(I.body_receptivity("hareket", _ctx("diğer")) == 0.0, "ağır işteyken gezinme alıcılığı 0")
        ok, why = I.allows_motion("roam", _ctx("diğer"))
        check(not ok, f"ağır işteyken gezinmez: {why}")
    I, U = _fresh("beyin-turu")
    with _world(I, clock):
        U.floor_set("lucy")   # Eray konuştu, Lucy'nin cevap sırası: beyin turu sürüyor
        check(I.body_receptivity("hareket", _ctx("diğer")) == 0.0, "beyin turu sürerken alıcılık 0")


def oyunda_kaba():
    from core.mind import urges as U

    I, _ = _fresh("oyun")
    clock = [80_000.0]
    with _world(I, clock, activity="oyun"):
        gorgu = U.params()["hareket"]["gorgu"]
        rec = I.body_receptivity("hareket", _ctx("oyun"))
        check(rec <= gorgu["oyun"] + 1e-9, f"oyunda alıcılık görgüyü aşmaz: {rec:.3f} ≤ {gorgu['oyun']:.3f}")
        check(gorgu["oyun"] < gorgu["diğer"] and gorgu["odaklı_iş"] < gorgu["boşta"]
              and gorgu["izliyor"] < gorgu["geziniyor"], f"oyun/odaklı iş/izleme düşük, boşta yüksek: {gorgu}")
        check(I.body_receptivity("hareket", _ctx("görüşme")) == 0.0, "görüşmede 0")
    n_oyun = sum(len(_sim(sd, activity="oyun")) for sd in range(1, 6))
    n_bosta = sum(len(_sim(sd, activity="boşta")) for sd in range(1, 6))
    check(n_oyun < n_bosta, f"oyunda boştakinden az gezinir: {n_oyun} < {n_bosta}")
    print(f"  oyunda {n_oyun} / boşta {n_bosta} gezinme (5 tohum × 60 dk)")


def varlik_sifirlamaz():
    from core import presence as P

    I, _ = _fresh("varlik")
    clock = [90_000.0]
    P.observe(0.0, 0.0, now=clock[0])
    with _world(I, clock):
        check(P.state() == "present" and I.body_receptivity("hareket", _ctx("diğer")) > 0.0,
              "Eray'ın varlığı alıcılığı sıfırlamaz (B9'un özü)")


def rica_egimi():
    from core.mind import rapport

    I, _ = _fresh("rica-hareket")
    clock = [95_000.0]
    cur = {"tur": "diğer", "medya": ""}
    with _world(I, clock), patch.object(rapport, "situation", lambda: dict(cur)):
        r0 = I.body_receptivity("hareket", _ctx("diğer"))
        rapport.accept("hareket", "azalt", "Eray biraz daha az gezinmemi istedi", siddet=0.6, gecerlilik="bugun",
                       current=cur)
        r1 = I.body_receptivity("hareket", _ctx("diğer"))
        check(r1 < r0, f"'daha az gezin' ricası alıcılığı kısar: {r0:.3f} -> {r1:.3f}")


def yerinde_dur_kurali():
    I, U = _fresh("yerinde-dur")
    clock = [100_000.0]
    U.feed("hareket", 1000.0, "çok kıpır kıpır")
    with _world(I, clock, can_roam=False):
        check(I.body_receptivity("hareket", _ctx("boşta")) == 0.0, "'yerinde dur' kuralı → alıcılık 0")
        ok, why = I.allows_motion("roam", _ctx("boşta"))
        check(not ok, f"'yerinde dur' varken gezinmez: {why}")
        I.register(roam=lambda hedef=None: True)
        with _wakes(clock) as moves:
            for _ in range(200):
                clock[0] += 5.0
                I.tick()
        check(not moves, f"the urge does not wake her to roam either: {moves[:2]}")
    I, U = _fresh("oturuyor")
    from core import posture
    posture.get_machine().base = "sitting"
    posture.get_machine().entered_source = "user"
    with _world(I, clock):
        check(I.body_receptivity("hareket", _ctx("boşta")) > 0.0,
              "Eray'ın oturttuğu yerde de kalkma dürtüsü zihnini uyandırır (E1 gevşetildi: kalkmak onun kararı)")
    posture.get_machine().entered_source = "auto"
    with _world(I, clock):
        check(I.body_receptivity("hareket", _ctx("boşta")) > 0.0,
              "kendi oturuşunda kalkma dürtüsü zihnini uyandırabilir (kalkmak onun kararı)")
    posture.get_machine().base = "sulking"
    with _world(I, clock):
        check(I.body_receptivity("hareket", _ctx("boşta")) > 0.0,
              "küs duruşu da kendi duruşu: kalkmak onun kararı (6g: çıkışsız poz yok)")
    posture.get_machine().entered_source = "user"
    with _world(I, clock):
        check(I.body_receptivity("hareket", _ctx("boşta")) > 0.0,
              "Eray'ın koyduğu küs duruş da onun kalkabileceği bir yer (E1 gevşetildi)")
    posture.reset_machine()


def davet_besler():
    """E2E 2026-11-21: "Biraz etrafta dolaş istersen." → anlam `gezinebilirsin`; eskiden yalnız "yerinde dur" kuralı
    kalkıyordu, Lucy "bir tur atayım" deyip yürümüyordu. Davet hareket dürtüsünü bir kez besler; kalkış yine olasılıklı."""
    from types import SimpleNamespace

    from soul import self_control

    I, U = _fresh("davet")
    I._RNG.seed(7)
    once = U.level("hareket")
    with patch("soul.self_control.state_manager.apply_rule", return_value={"modes": {}}),                 patch("soul.self_control.state_manager.clear_rule", return_value={"modes": {}}),                 patch("soul.self_control._sync_pose"):
        self_control.apply_change(SimpleNamespace(tur="gezinebilirsin"), "Biraz etrafta dolaş istersen.")
    sonra = U.level("hareket")
    check(sonra - once > 1.0, f"davet hareket dürtüsünü besler: {once:.2f} → {sonra:.2f}")
    clock = [200_000.0]
    I.register(roam=lambda hedef=None: True)
    U.feed("hareket", float(U.params()["besleme"]["hareket_davet"]), "davet", now=clock[0])
    with _world(I, clock, activity="lucy_ile", boredom=0.0, empty=False), _wakes(clock) as moves:
        for _ in range(36):   # 3 dk
            clock[0] += 5.0
            I.tick()
    check(moves, "after the invitation the urge to roam wakes her within minutes (no empty monitor, no boredom)")


def kanal_zemine_tabi_degil():
    I, U = _fresh("zemin-hareket")
    check("hareket" in U.CHANNELS and "hareket" in U.SESSIZ_KANALLAR and "hareket" not in U.SOZ_KANALLARI,
          "hareket sessiz (beden) kanalı")
    U.feed("hareket", 5.0, "kıpır kıpır", now=1000.0)
    for holder in ("lucy", "eray"):
        U.floor_set(holder)
        rng = random.Random(11)
        fired = sum(U.should_fire("hareket", 1.0, 5.0, rng=rng, now=1000.0) for _ in range(400))
        check(0 < fired < 400, f"zemin {holder} iken de olasılıklı ateşler: {fired}/400")
        check(U.floor_blocks(0.0, channel="hareket", now=1000.0) is False, "zemin hareketi beklemez")
    U.floor_set("bos")
    try:
        U.try_claim("hareket")
        check(False, "hareket zemin talep edemez")
    except ValueError:
        check(True, "try_claim('hareket') hata")
    # Kanalsız ortalama yalnız söz kanallarından (bugünkü ortalama değişmez).
    p = U.params()["kanallar"]
    soz = [p[ch]["zemin_esigi"] for ch in U.SOZ_KANALLARI]
    for i, who in enumerate(("eray", "lucy", "eray")):
        U.floor_note_turn(who, now=2000.0 + i)
    live = U.floor_state(now=2003.0)["liveliness"]
    esik = sum(soz) / len(soz) * live
    check(U.floor_blocks(esik * 0.99, now=2003.0) and not U.floor_blocks(esik * 1.01, now=2003.0),
          "kanalsız zemin eşiği söz kanallarının ortalaması")
    # Söz kanalları zemin kuralını korur.
    U.feed("yorum", 1000.0, "çok güçlü an", now=3000.0)
    U.floor_set("eray")
    check(not any(U.should_fire("yorum", 10.0, 1.0, rng=random.Random(3), now=3000.0) for _ in range(500)),
          "söz kanalı zemin Eray'dayken asla ateşlenmez")
    U.floor_set("bos")


GOLDEN = "69837bb3ea70242354690e4040a6a2d16ba3f759e2cbc3d42e98fb0c2d3d4988"   # bu dilimden ÖNCEKİ _compute
# Bu dilimin ve SONRAKİ dilimlerin `_compute` sonuna eklediği bölümler (önceki dizi aynı kalır): C3 Task 6 `ukde`,
# C3 Task 7 `ifade`.
_NEW = ("kanallar.hareket.", "hareket.", "besleme.hareket_", "ukde.", "ifade.", "kanallar.haber.",
        "alicilik.seyir.")   # + MM5 haber; + 12-13 watching his game (alicilik.seyir.oyun, drawn after hareket)


def _flat(d, p=""):
    for k in sorted(d, key=str):
        v = d[k]
        if isinstance(v, dict):
            yield from _flat(v, f"{p}{k}.")
        elif isinstance(v, (list, tuple)):
            yield f"{p}{k}", [round(float(x), 9) for x in v]
        elif isinstance(v, float):
            yield f"{p}{k}", round(v, 9)
        else:
            yield f"{p}{k}", v


def gunluk_kayma_dizisi():
    from core.mind import urges as U

    out = U._compute({"gunluk_kayma": 0.15}, "ct1-kayma")
    items = [(k, v) for k, v in _flat(out) if not k.startswith(_NEW)]
    digest = hashlib.sha256(json.dumps(items, ensure_ascii=False).encode()).hexdigest()
    check(digest == GOLDEN, f"mevcut kanalların günlük kayması bu dilimden önceki tohumla aynı ({len(items)} değer)")
    check(abs(dict(items)["kanallar.yorum.tau_sn"] - 108.10500627) < 1e-6, "örnek: yorum.tau_sn aynı")
    check(abs(dict(items)["besleme.yok_sayilma_rakip"] - 0.262963745) < 1e-6, "örnek: dizinin sonu aynı")
    # Gerçek persona ile: hareket ayarları çıkarılınca önceki değerler birebir aynı (yeni değerler en sonda).
    import yaml

    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))["ic_dunya"]
    eski = json.loads(json.dumps(raw))
    eski.get("kanallar", {}).pop("hareket", None)
    eski.pop("hareket", None)
    for key in ("hareket_sikilma", "hareket_bos_ekran"):
        eski.get("besleme", {}).pop(key, None)
    a = [(k, v) for k, v in _flat(U._compute(raw, "ct1-persona")) if not k.startswith(_NEW)]
    b = [(k, v) for k, v in _flat(U._compute(eski, "ct1-persona")) if not k.startswith(_NEW)]
    check(a == b, "persona.yaml'daki hareket ayarları önceki kayma dizisini değiştirmez")
    for key in ("tau_sn", "k", "kismi_tuketim", "zemin_esigi"):
        check(isinstance(raw["kanallar"]["hareket"][key], (int, float)), f"persona hareket.{key} tek yerde")
    check(isinstance(raw["hareket"]["gorgu"], dict) and "dinleme_payi" in raw["hareket"]
          and "bos_ekran_tercihi" in raw["hareket"], "persona ic_dunya.hareket tablosu")


# ---------------------------------------------------------------- yer seçimi (saf, Qt'siz)
MON_SOL = {"ad": "diğer monitör", "geom": (-1920, 0, 1920, 1040), "bos": True}
MON_SAG = {"ad": "ana monitör", "geom": (0, 0, 1920, 1040), "bos": False}
PET = {"x": 1500, "w": 300}   # Lucy sağ (ana) monitörde
VSCODE = {"left": 0, "top": 0, "right": 900, "bottom": 1040, "active": True,
          "title": "main.py - Visual Studio Code"}


def bos_monitor_tercihi():
    from body import destinations as D

    rng = random.Random(5)
    picks = [D.resolve("kesif", PET, [MON_SAG, MON_SOL], [VSCODE], rng) for _ in range(200)]
    check(all(p is not None for p in picks), "her çekilişte bir yer")
    sol = sum(1 for p in picks if p["monitor"] == "diğer monitör")
    check(sol > 120, f"sol monitör boşken çoğunlukla orada: {sol}/200")
    check(all(-1920 + 150 <= p["x"] <= -150 for p in picks if p["monitor"] == "diğer monitör"),
          "sol monitördeki x monitörün içinde (gövde taşmaz)")
    # Tercihin kendisi (etkin pencere yok): taban oran yalnız boş alandan (~%57 sol: 1620 px / 1200 px); aynı tohumlarla
    # tercih 1 → taban, tercih 3 → belirgin biçimde sol. Sabit yön oranı yok, boşluk ağırlığı var.
    def sol_payi(tercih):
        return sum(1 for i in range(400) if D.resolve("kesif", PET, [MON_SAG, MON_SOL], [], random.Random(i),
                                                       tercih=tercih)["monitor"] == "diğer monitör") / 400

    s1, s3 = sol_payi(1.0), sol_payi(3.0)
    check(0.45 < s1 < 0.70, f"tercih 1: oran yalnız boş alandan (~%57): {s1:.2f}")
    check(s3 > s1 + 0.15, f"boş monitör tercihi oranı belirgin artırır: {s1:.2f} -> {s3:.2f}")
    check(D.resolve("kesif", PET, [], [], random.Random(1)) is None, "monitör bilgisi yoksa yer yok")
    check(D.resolve("odak_yani", PET, [MON_SAG], [], random.Random(1)) is None, "bu dilimde yalnız 'kesif'")
    print(f"  boş sol monitör (VS Code açık): {sol}/200 solda; etkin pencere yokken tercih 1/3: {s1:.2f}/{s3:.2f}")


def etkin_pencereyi_ortmez():
    from body import destinations as D

    half = PET["w"] // 2
    for i in range(300):
        p = D.resolve("kesif", PET, [MON_SAG], [VSCODE], random.Random(i))
        check(p is not None, "sağ monitörde örtmeyen yer var")
        check(not (VSCODE["left"] - half < p["x"] < VSCODE["right"] + half),
              f"Lucy etkin pencereyi örtmez: x={p['x']}")
        check(abs(p["x"] - (PET["x"] + half)) >= PET["w"], f"Lucy'nin bulunmadığı bölge: x={p['x']}")
    tam = dict(VSCODE, right=1920)   # ekranı kaplayan etkin pencere: o monitörde yer yok → öteki monitör
    picks = [D.resolve("kesif", PET, [MON_SAG, dict(MON_SOL, bos=False)], [tam], random.Random(i)) for i in range(50)]
    check(all(p and p["monitor"] == "diğer monitör" for p in picks), "tam ekran etkin pencere → öteki monitör")
    check(D.resolve("kesif", PET, [MON_SAG], [tam], random.Random(1)) is None, "hiç uygun yer yoksa None")


def ekran_durumu_bos_monitor():
    from perception import screen_state as S

    S.reset_for_tests()
    check(S.empty_monitor_count(2) == 0, "Ekran Durumu hiç yazılmadıysa boş sayılmaz (bilinmiyor)")
    code = "main.py - Visual Studio Code"
    S.update(now=1000.0, fg=code, monitors=[("ana monitör", code)])
    check(S.empty_monitor_count(2) == 1, "iki monitör, yalnız birinde pencere → bir boş monitör")
    S.update(now=1001.0, fg=code, monitors=[("ana monitör", code), ("diğer monitör", "Lucy")])
    check(S.empty_monitor_count(2) == 1, "yalnız Lucy'nin kendi penceresi olan monitör boştur")
    S.update(now=1002.0, fg=code, monitors=[("ana monitör", code), ("diğer monitör", "Kedi videosu - YouTube")])
    check(S.empty_monitor_count(2) == 0, "iki monitör de dolu")
    S.reset_for_tests()


def isaretle_bosluk():
    from body import destinations as D

    mons = D.mark_empty([dict(MON_SAG, bos=None), dict(MON_SOL, bos=None)], [VSCODE])
    check([m["bos"] for m in mons] == [False, True], f"pencere merkezi olmayan monitör boş: {mons}")


# ---------------------------------------------------------------- kabuk (sahte; Qt penceresi yok)
class _Pet:
    """Sahte kabuk: Qt yöntemleri (`x`, `width`, `_roam_screens`) çağrıldığı iş parçacığını kaydeder; pencereler Win32
    FİZİKSEL koordinatta verilir, `_ledge_logical` sahte DPI ölçeğiyle mantıksala çevirir."""

    def __init__(self, dpr=1.0, screens=None, windows=(), pos=(1500, 300)):
        self._dragging = self._dropping = False
        self._walk_target = None
        self._sitting = None
        self._depth = self._depth_target = 1.0
        self.dpr, self.pos = dpr, pos
        self.screens = screens if screens is not None else [MON_SAG, dict(MON_SOL, bos=None)]
        self.windows = list(windows)
        self.cmds: list = []
        self.handled: list = []
        self.qt_calls: list = []
        from body.locomotion import LocomotionMixin

        self._roam_destination = types.MethodType(LocomotionMixin._roam_destination, self)   # gerçek yer çözümü
        for ad in ("_report_walk", "_roam_no_place", "_report_roam_end"):   # Y1: istekli yürüyüşün gerçek sonucu
            setattr(self, ad, types.MethodType(getattr(LocomotionMixin, ad), self))
        self._roam_req = None

    def _report_screen(self, force=False):   # the arrival report refreshes the place telemetry first
        self.reports = getattr(self, "reports", []) + [force]

    def enqueue(self, cmd):
        self.cmds.append(cmd)
        return True

    def _qt(self, name):
        self.qt_calls.append((name, threading.get_ident()))

    def x(self):
        self._qt("x")
        return self.pos[0]

    def width(self):
        self._qt("width")
        return self.pos[1]

    def _roam_screens(self):
        self._qt("screens")
        return [dict(m) for m in self.screens]

    def _roam_windows(self):
        return list(self.windows)

    def _ledge_logical(self, r):
        return dict(r, **{k: round(r[k] / self.dpr) for k in ("left", "top", "right", "bottom")})

    def _handle_cmd(self, cmd):
        self.handled.append(cmd)


def kabuk_hedefe_yurur():
    from body.bridge import BridgeMixin
    from body.locomotion import LocomotionMixin
    from core import posture

    posture.reset_machine()
    pet = _Pet(windows=[VSCODE])
    roam = types.MethodType(LocomotionMixin._initiative_roam, pet)
    check(roam() and pet.cmds[-1] == {"op": "roam", "niyet": "kesif", "source": "auto"},
          f"hedef yoksa kesif niyeti (C5 W1: sabit walk_dir yok): {pet.cmds}")
    check(roam({"x": 420, "monitor": "ana monitör"}) and pet.cmds[-1]["op"] == "walk_to"
          and pet.cmds[-1]["x"] == 420, f"hedef varsa walk_to: {pet.cmds[-1]}")
    # İnisiyatif iş parçacığı: yalnız kuyruğa niyet; Qt'ye hiç dokunmaz.
    out = []
    th = threading.Thread(target=lambda: out.append(roam({"niyet": "kesif"})))
    th.start()
    th.join()
    check(out == [True] and pet.cmds[-1] == {"op": "roam", "niyet": "kesif", "source": "auto"},
          f"niyet kuyruğa 'roam' komutu olarak girer: {pet.cmds[-1]}")
    check(not pet.qt_calls, f"_initiative_roam Qt çağırmaz (iş parçacığı dışı): {pet.qt_calls}")
    n = len(pet.cmds)
    check(not roam({"niyet": ""}) and len(pet.cmds) == n, "niyetsiz hedef → komut yok")
    # GUI iş parçacığı: komut çözülür ve walk_to kurulur.
    random.seed(3)
    check(LocomotionMixin._roam_to(pet, pet.cmds[-1]) and pet.handled[-1]["op"] == "walk_to",
          f"_roam_to yeri çözer → walk_to: {pet.handled}")
    check(all(t == threading.get_ident() for _n, t in pet.qt_calls), "Qt yalnız GUI (ana) iş parçacığında okundu")
    pet._dragging = True
    k = len(pet.handled)
    check(not LocomotionMixin._roam_to(pet, {"op": "roam", "niyet": "kesif"}) and len(pet.handled) == k,
          "kuyrukta beklerken tutulduysa yürümez")
    pet._dragging = False
    check(not LocomotionMixin._roam_to(pet, {"op": "roam", "niyet": "odak_yani"}) and len(pet.handled) == k,
          "çözülemeyen niyet → yürüme yok")
    # CT1 final 12: kuyrukta beklerken Eray bir yere yürüttüyse (walk_to) gezinme onu EZMEZ; iniş/oturma gibi ayakta
    # olmayan duruşta yürünmez.
    pet._walk_target = (900, 300)
    check(not LocomotionMixin._roam_to(pet, {"op": "roam", "niyet": "kesif"}) and len(pet.handled) == k
          and pet._walk_target == (900, 300), "kullanıcının walk_to hedefi ezilmez")
    pet._walk_target = None
    posture.get_machine().base = "lying_side"
    check(not LocomotionMixin._roam_to(pet, {"op": "roam", "niyet": "kesif"}) and len(pet.handled) == k,
          "ayakta değilken (iniş/yatma) kuyruktaki gezinme yürümez")
    posture.reset_machine()
    # Köprü: `roam` op'u GUI iş parçacığında `_roam_to`'ya gider.
    seen = []
    stub = types.SimpleNamespace(_sitting=None, _roam_to=lambda cmd: seen.append(cmd))
    BridgeMixin._handle_cmd(stub, {"op": "roam", "niyet": "kesif", "source": "auto"})
    check(seen == [{"op": "roam", "niyet": "kesif", "source": "auto"}], f"_handle_cmd('roam') → _roam_to: {seen}")
    posture.get_machine().base = "lying_side"
    check(not roam({"x": 10}) and not roam({"niyet": "kesif"}) and len(pet.cmds) == n, "yatarken hiç yürümez")
    posture.reset_machine()


def ekran_yonu():
    """Y1 §2.16 direct ask: 'sol' = a monitor left of Lucy's, 'sag' = right, 'diger' = any other; none → None (honest
    failure, never a random spot)."""
    from body import destinations as D

    MON_UST = {"ad": "monitör 3", "geom": (1920, -1080, 1920, 1080), "bos": True}   # right-hand, above
    for i in range(60):
        p = D.resolve("kesif", PET, [MON_SAG, MON_SOL], [], random.Random(i), ekran="sol")
        check(p is not None and p["monitor"] == "diğer monitör", f"sol → the left monitor: {p}")
        p = D.resolve("kesif", PET, [MON_SAG, MON_SOL], [], random.Random(i), ekran="diger")
        check(p is not None and p["monitor"] == "diğer monitör", f"diger → any other monitor: {p}")
    check(D.resolve("kesif", PET, [MON_SAG, MON_SOL], [], random.Random(1), ekran="sag") is None,
          "no monitor on the right → None (no fake target)")
    check(D.resolve("kesif", PET, [MON_SAG], [], random.Random(1), ekran="diger") is None, "single monitor: diger → None")
    check(D.resolve("kesif", PET, [MON_SAG, MON_SOL], [], random.Random(1), ekran="yukari") is None, "unknown side → None")
    sag = {D.resolve("kesif", PET, [MON_SAG, MON_SOL, MON_UST], [], random.Random(i), ekran="sag")["monitor"]
           for i in range(30)}
    check(sag == {"monitör 3"}, f"sag → only the monitor to the right: {sag}")
    sol_pet = {"x": -1000, "w": 300}   # Lucy on the left monitor
    check([m["ad"] for m in D.yandaki([MON_SAG, MON_SOL], sol_pet, "sag")] == ["ana monitör"], "side is relative to Lucy")
    check(D.yandaki([MON_SAG, MON_SOL], sol_pet, "sol") == [], "nothing further left")
    tam = {"left": -1920, "top": 0, "right": 0, "bottom": 1040, "active": True}   # left monitor fully covered
    # X1 r3: a direct ask does not fail because windows cover that screen: least-covering spot there.
    for i in range(20):
        p = D.resolve("kesif", PET, [MON_SAG, MON_SOL], [tam], random.Random(i), ekran="sol")
        check(p is not None and p["monitor"] == "diğer monitör" and -1920 + 150 <= p["x"] <= -150,
              f"left monitor fully covered → still a spot on it: {p}")
    kismi = {"left": -1920, "top": 0, "right": -200, "bottom": 1040, "active": True}
    p = D.resolve("kesif", PET, [MON_SAG, MON_SOL], [kismi], random.Random(3), ekran="sol")
    check(p is not None and p["x"] >= -160, f"least-covering spot (body mostly off the window): {p}")
    check(D.resolve("kesif", PET, [MON_SAG, MON_SOL], [tam], random.Random(1), ekran="sag") is None,
          "no monitor that side → still None")
    check(D.resolve("kesif", {"x": -1000, "w": 300}, [MON_SOL], [tam], random.Random(1)) is None,
          "idle roaming keeps cover avoidance → None")


def kabuk_istek_sonucu():
    """Shell side of a requested walk: the side reaches `_roam_to`; the real outcome goes back to the backend
    (`initiative.note_walk`): yola_cikti, then vardi only when the body is really at the target (geometry), yarida
    when it stopped early; yer_yok with the geometric reason. No report without a request id."""
    from body.locomotion import LocomotionMixin
    from core import posture
    from core.mind import initiative

    posture.reset_machine()
    seen = []
    with patch.object(initiative, "note_walk", lambda istek, durum, neden="": seen.append((istek, durum, neden))):
        pet = _Pet(windows=[])
        roam = types.MethodType(LocomotionMixin._initiative_roam, pet)
        check(roam({"niyet": "kesif", "ekran": "sol", "istek": "r1"})
              and pet.cmds[-1] == {"op": "roam", "niyet": "kesif", "source": "auto", "ekran": "sol", "istek": "r1"},
              f"side and request id forwarded: {pet.cmds[-1]}")
        random.seed(11)
        check(LocomotionMixin._roam_to(pet, pet.cmds[-1]) and pet.handled[-1]["op"] == "walk_to", "walk set up")
        x = pet.handled[-1]["x"]
        check(-1920 <= x < 0, f"target is on the left monitor: {x}")
        check(seen[-1][:2] == ("r1", "yola_cikti"), f"shell reports the walk started: {seen}")
        check(pet._roam_req and pet._roam_req["istek"] == "r1", "arrival is tracked")
        pet.pos = (x - pet.pos[1] // 2, pet.pos[1])   # body centre at the target
        pet._report_roam_end()
        check(seen[-1][:2] == ("r1", "vardi") and pet._roam_req is None, f"verified arrival: {seen[-1]}")
        check(getattr(pet, "reports", [])[-1:] == [True], "arrival forces a fresh place report first (R1)")
        # stopped half-way (e.g. grabbed): not an arrival
        pet.pos = (1500, 300)
        LocomotionMixin._roam_to(pet, {"op": "roam", "niyet": "kesif", "ekran": "sol", "istek": "r2"})
        pet.pos = (200, 300)
        pet._report_roam_end()
        check(seen[-1][:2] == ("r2", "yarida"), f"stopped early → yarida: {seen[-1]}")
        pet.pos = (1500, 300)
        check(not LocomotionMixin._roam_to(pet, {"op": "roam", "niyet": "kesif", "ekran": "sag", "istek": "r3"}),
              "no monitor on the right → no walk")
        check(seen[-1][:2] == ("r3", "yer_yok") and "sağında" in seen[-1][2], f"honest geometric reason: {seen[-1]}")
        pet._dragging = True
        LocomotionMixin._roam_to(pet, {"op": "roam", "niyet": "kesif", "istek": "r4"})
        check(seen[-1][:2] == ("r4", "engellendi"), f"held → engellendi: {seen[-1]}")
        pet._dragging = False
        n = len(seen)
        LocomotionMixin._roam_to(pet, {"op": "roam", "niyet": "kesif"})
        check(len(seen) == n and pet._roam_req is None, "a roam without a request id: no report, no tracking")
    posture.reset_machine()


def dpi_olcek():
    """%150 ölçek: Win32 fiziksel pencere (0..900 px) mantıksal 0..600'dür; Qt ekranı 1280 mantıksal px. Dönüşümsüz
    karışık uzayda etkin pencere 0..900 sanılır ve uygun yer kalmaz; doğru uzayda yer [700, 900] aralığıdır."""
    from body.locomotion import LocomotionMixin

    mon = {"ad": "ana monitör", "geom": (0, 0, 1280, 693), "bos": None}
    pet = _Pet(dpr=1.5, screens=[mon], windows=[VSCODE], pos=(1000, 200))
    random.seed(7)
    xs = [LocomotionMixin._roam_destination(pet, "kesif") for _ in range(100)]
    check(all(p is not None and 700 <= p["x"] <= 900 for p in xs),
          f"ölçek 1.5: etkin pencere mantıksal aralıkta elenir: {sorted({p['x'] for p in xs if p})[:5]}")
    ham = _Pet(dpr=1.0, screens=[mon], windows=[VSCODE], pos=(1000, 200))
    check(LocomotionMixin._roam_destination(ham, "kesif") is None,
          "karşılaştırma: fiziksel dikdörtgen mantıksal sanılsaydı yer kalmazdı (dönüşüm gerçekten etkili)")


def main():
    counts = eray_varken_gezinir()
    eray_konusurken_gezinmez(counts)
    bos_monitor_besler(counts)
    agir_iste_gezinmez()
    oyunda_kaba()
    varlik_sifirlamaz()
    rica_egimi()
    yerinde_dur_kurali()
    davet_besler()
    kanal_zemine_tabi_degil()
    gunluk_kayma_dizisi()
    bos_monitor_tercihi()
    etkin_pencereyi_ortmez()
    ekran_durumu_bos_monitor()
    isaretle_bosluk()
    kabuk_hedefe_yurur()
    ekran_yonu()
    kabuk_istek_sonucu()
    dpi_olcek()
    print(f"CT1 HAREKET TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
