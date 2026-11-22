"""Y1 Task 8 — small goals in will (ADR-058, D12).

- A goal (`tur="amac"`) is not a wish: absent from view, work_view, next_proposal, active_stance, grudges, decay,
  autonomy candidates; `desire(same text)` makes a separate wish and leaves the goal untouched.
- Slow decay (`amac_tau_sn`), evidence-required progress, close = yapildi / vazgecti, old will.json reads unchanged.
- prompt_line: "Amaçların" number-free, truncated first; the negotiation line survives with 3 goals.
No network; fail-closed temp isolation; seconds.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="will_goal_test_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
from soul import mood as _mood  # noqa: E402

_mood.MOOD_PATH = TMP / "mood.json"
_mood._STATE = None
_mood._STATE_PATH = None

from core.mind import rapport, will as W  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# fail closed: stores must resolve under the temp dir
for _p in (W.STORE, rapport.STORE if hasattr(rapport, "STORE") else TMP / "x", _mood.MOOD_PATH):
    assert str(TMP) in str(_p), f"isolation failed: {_p}"

T0 = 1_000_000.0


def fresh(name):
    rapport.reset_for_tests(str(TMP / f"rapport_{name}.json"))
    W.reset_for_tests(str(TMP / f"will_{name}.json"))
    assert str(TMP) in str(W.STORE)
    return W


def digits(s):
    return any(c.isdigit() for c in s)


def test_amac_onerilmez():
    w = fresh("a1")
    g = w.goal("Valorant'ta rank atlamak", 0.9, now=T0)
    check(g and g["tur"] == "amac", "goal created")
    check(w.next_proposal(now=T0) is None, "goal is never proposed")
    check(w.feed_strength(now=T0) == 0.0, "goal feeds nothing")
    check(w.view(T0) == [] and w.open_items(T0) == [] and w.work_view(T0) == [], "absent from view/open/work_view")
    check(w.active_stance(T0) is None and w.grudges(T0) == [], "no stance / grudge")
    check(w.running_work() == [], "not running work")
    check(w.decay(T0 + 10 ** 5) == 0, "decay leaves a live goal alone (a wish would have faded by now)")
    check(len(w._S["istekler"]) == 1 and w._S["istekler"][0].durum == "acik", "goal untouched by decay")
    check(w.propose(g["id"], "x", now=T0)["ok"] is False, "goal cannot be proposed")
    check(w.on_answer(g["id"], SimpleNamespace(tur="kabul", alinti="olur", ciddi=False, guven=1.0), now=T0) == "",
          "answer to a goal ignored")
    check(w.may_pursue(g["id"]) is False and w.note_started(g["id"], "g1", now=T0) is False, "goal is not workable")


def test_amac_yavas_soner():
    w = fresh("a2")
    p = w._params()
    g = w.goal("Bir şeyi öğrenmek", 0.8, now=T0)
    d = w.desire("Başka bir şey istemek", 0.8, kaynak="test", now=T0)
    t = T0 + float(p["istek_tau_sn"])
    gs = w.goals(t)
    check(len(gs) == 1 and gs[0]["id"] == g["id"], "goal live")
    wish = next(r for r in w._S["istekler"] if r.id == d["id"])
    check(gs[0]["guc"] > w.strength(wish, t, p), "goal outlives the wish after istek_tau_sn")
    check(abs(gs[0]["guc"] - 0.8 * 2.718281828 ** (-float(p["istek_tau_sn"]) / float(p["amac_tau_sn"]))) < 1e-9,
          "goal uses amac_tau_sn")


def test_sonen_amac_kapanir():
    # Gemini bullet 12: a goal faded below unutma_esigi must not stay `acik` forever (hidden from goals(), never pruned).
    w = fresh("a2b")
    p = w._params()
    g = w.goal("Unutulacak amaç", 0.5, now=T0)
    late = T0 + 10 * float(p["amac_tau_sn"])
    check(w.goals(late) == [], "faded goal hidden from goals()")
    check(w.decay(late) == 1, "decay closes the faded goal")
    rec = w._S["istekler"][0]
    check(rec.id == g["id"] and rec.durum == "sondu", "faded goal is sondu")
    check(w.goal_progress(g["id"], "n", "k", now=late) is False, "closed goal takes no progress")
    g2 = w.goal("Unutulacak amaç", 0.6, now=late)
    check(g2["id"] != g["id"] and g2["durum"] == "acik", "same text later opens a fresh goal")
    for i in range(w._KAPALI_SAKLA + 5):
        w._S["istekler"].append(w.Istek(id=f"x{i}", metin="k", istek_siddeti=0.1, kaynak="t", at=T0, son=T0,
                                        durum="sondu"))
    w._save()
    check(g["id"] not in {r.id for r in w._S["istekler"]}, "faded goal is prunable by _save")


def test_ilerleme_kanitli():
    w = fresh("a3")
    g = w.goal("Gitar çalmayı öğren", 0.7, now=T0)
    check(w.goal_progress(g["id"], "ilk akor", "", now=T0 + 1) is False, "empty evidence rejected")
    check(w.goal_progress(g["id"], "", "kanıt", now=T0 + 1) is False, "empty note rejected")
    check(w.goal_progress(g["id"], "ilk akor", "Eray dinledi", now=T0 + 2) is True, "evidence accepted")
    check(len(w.goals(T0 + 3)[0]["ilerleme"]) == 1, "one progress item")
    check(w.goal_progress("yok", "a", "b", now=T0) is False, "unknown id")


def test_kapanis():
    w = fresh("a4")
    g = w.goal("Bir amaç", 0.7, now=T0)
    check(w.goal_close(g["id"], "tamamlandi", now=T0 + 1) is False, "no new status 'tamamlandi' (D12)")
    check(w.goal_close(g["id"], "olmaz", now=T0 + 1) is False, "invalid status")
    check(w.goal_close(g["id"], "yapildi", "bitti", now=T0 + 2) is True, "closed as yapildi")
    check(w.goals(T0 + 3) == [], "closed goal not live")
    check(w._S["istekler"][0].durum == "yapildi", "durum yapildi")
    check(w.goal_close(g["id"], "vazgecti", now=T0 + 4) is False, "already closed")
    g2 = w.goal("Başka amaç", 0.7, now=T0)
    check(w.goal_close(g2["id"], "vazgecti", now=T0 + 5) is True, "dropped as vazgecti")


def test_eski_dosya_gocsuz():
    w = fresh("a5")
    old = {"istekler": [{"id": "abc", "metin": "eski istek", "istek_siddeti": 0.6, "kaynak": "ic_ses", "durum": "acik",
                         "at": time.time(), "son": time.time()}]}
    Path(w.STORE).write_text(json.dumps(old), encoding="utf-8")
    w._S.update(istekler=[], loaded=False)
    rec = w.view()
    check(len(rec) == 1 and rec[0]["tur"] == "istek", "old record is a wish")
    check(rec[0]["ilgili"] == [] and rec[0]["ilerleme"] == [], "defaults filled")
    check(w.goals() == [], "no goals from old file")
    check(not list(Path(w.STORE).parent.glob(f"{Path(w.STORE).name}.*.bak")), "no lossy backup for old file")


def test_prompt_amac_sayisiz():
    w = fresh("a6")
    w.goal("Bir şeyi sevmek", 0.8, now=time.time())
    w.goal("Yeni oyun denemek", 0.6, now=time.time())
    line = w.prompt_line()
    check("Amaçların" in line, "goals line present")
    check(not digits(line), "no digits")
    check(len(line) <= w.BOLUM_SINIRI, "within cap")
    w2 = fresh("a6b")
    check(w2.prompt_line() == "", "nothing -> empty")


def test_istek_ayri_hedef_ayni_metin():
    w = fresh("a7")
    g = w.goal("Aynı metin", 0.5, now=T0)
    d = w.desire("Aynı metin", 0.9, kaynak="test", now=T0)
    check(d["id"] != g["id"] and d["tur"] == "istek", "separate wish")
    gs = w.goals(T0)
    check(len(gs) == 1 and abs(gs[0]["guc"] - 0.5) < 1e-9, "goal strength unchanged")
    d2 = w.desire("Aynı metin", 0.3, kaynak="test", now=T0 + 1)
    check(d2["id"] == d["id"], "wish dedupes against wishes only")
    g2 = w.goal("Aynı metin", 0.2, now=T0 + 2)
    check(g2["id"] == g["id"], "goal dedupes against goals only")
    check(w.next_proposal(T0 + 2)["id"] == d["id"], "proposal is the wish")


def test_muzakere_satiri_uc_amacla():
    w = fresh("a8")
    now = time.time()
    d = w.desire("Eray ile gezmek istiyorum", 0.9, kaynak="test", now=now)
    w.propose(d["id"], "gezelim mi?", now=now)
    w.on_answer(d["id"], SimpleNamespace(tur="ret", alinti="hayır", ciddi=False, guven=0.3), now=now + 1)
    check(next(r for r in w._S["istekler"] if r.id == d["id"]).durum == "muzakere", "negotiation open")
    for i in range(3):
        w.goal(f"Uzun bir amaç cümlesi numara {'x' * 60} {i}", 0.9 - 0.1 * i, now=now)
    line = w.prompt_line(now + 2)
    check("Açık isteğin" in line and "[tavir:" in line, "negotiation/stance line survives with 3 goals")
    check(len(line) <= w.BOLUM_SINIRI, "within cap")
    small = w.prompt_line(now + 2, cap=len(line.split("\n")[0]) + 5)
    check("Açık isteğin" in small and "Amaçların" not in small, "goals truncate first")


def test_autonomy_adaylari():
    w = fresh("a9")
    from core.mind import autonomy

    w.goal("Bir bilgisayar işi gibi görünen amaç", 0.9, now=time.time())
    with patch.object(autonomy, "enabled", return_value=True):
        check(autonomy.candidates() == [], "goal is not an autonomy candidate")
    # a wish with a job still is
    w.desire("Dosyaları düzenle", 0.8, kaynak="test", is_tanimi="masaüstünü düzenle")
    with patch.object(autonomy, "enabled", return_value=True):
        check(len(autonomy.candidates()) == 1, "wish with job still a candidate")


def test_inner_monologue_baglami():
    w = fresh("a10")
    w.goal("Sadece bir amaç", 0.9, now=time.time())
    from core import inner_monologue

    ctx = inner_monologue._desire_context()
    check("Sadece bir amaç" not in ctx, "goal not in the wish context (D12; Task 10 adds its own goals line)")


def test_dosya_kaliciligi():
    w = fresh("a11")
    g = w.goal("Kalıcı amaç", 0.7, ilgili=["hobi:gezinmek", "hobi:gezinmek", ""], now=T0)
    check(g["ilgili"] == ["hobi:gezinmek"], "ilgili deduped")
    w._S.update(istekler=[], loaded=False)
    gs = w.goals(T0)
    check(len(gs) == 1 and gs[0]["tur"] == "amac" and gs[0]["ilgili"] == ["hobi:gezinmek"], "goal survives reload")


for name, fn in list(globals().items()):
    if name.startswith("test_") and callable(fn):
        fn()
print(f"will_goal_test: {PASS} checks PASS")
