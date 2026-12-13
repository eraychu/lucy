"""Slice 6b — waste cut (2026-11-29): "nothing" must cost nothing.

Her life loop (`core/mind/self_loop.py`): a moment whose only news is the gesture urge resolves without a model;
an answered situation stays answered (back in a known quiet signature, urges she weighed there are not news again);
a notable on-screen moment is no deterministic wake (the urges decide); a sensor's "activity ended" is no wake;
the optional cheap gate (OFF by default) never gates Eray's own news and a failed gate is a yes; the day's health
numbers and plain warning lines; the dead-model registry of the vision path; the floating daily line's real numbers.
No network: every model is an injected fake, every store lives under a temp dir.
"""
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

TMP = Path(tempfile.mkdtemp(prefix="waste_6b_test_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_MISSIONS_DIR"] = str(TMP / "missions")
os.environ["JARVIS_LUCY_ALAN_DIR"] = str(TMP / "alan")
os.environ["JARVIS_LUCY_ALAN_INDEX"] = str(TMP / "idx" / "alan_index.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ["JARVIS_LLM_PERIOD_BUDGET_USD"] = "0"   # these tests pin the MONTHLY logic; the period has its own test (wake_cost_6d_test)

from core.mind import self_loop as SL  # noqa: E402

PASS = 0
T0 = 1795900000.0
FIXED = {"ekran": lambda: ("youtube", "oynuyor"), "is": lambda: (), "haber": lambda: (),
         "duygu": lambda: "happy", "defter": lambda: "x", "beden": lambda: "standing|"}
GECMIS = {k: (lambda: "h") for k in ("g_sozler", "g_beden", "g_bekleyen", "g_sonuclar")}
SECTIONS = {k: (lambda an, k=k: f"{k} bölümü") for k, _t, _f in SL.BOLUMLER}
DONE: list = []


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _an(**kw):
    base = dict(id="a1", t=T0, olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present", uzaktan=False,
                eray_etkinlik="video", eray_tonu="", since_chat=4000.0, sikilma=0.1, enerji=0.7)
    base.update(kw)
    return SL.An(**base)


def _kayit(k, an):
    DONE.append((k.tur, k.jest, an.id))
    return {"durum": "yapildi", "neden": ""}


class _Model:
    def __init__(self, answer='{"karar": "hic", "neden": "gerek yok"}'):
        self.answer, self.calls = answer, []

    def __call__(self, msgs):
        self.calls.append(msgs)
        return self.answer, {"prompt_tokens": 100, "completion_tokens": 20}, "claude-sonnet-5-5"


def _fresh(model=None, kapi=None, tohum=1):
    SL.reset_for_tests()
    DONE.clear()
    log = TMP / f"journal_{uuid.uuid4().hex}.jsonl"
    SL.install_for_tests(llm=model or _Model(), log_path=log, kaynaklar=SECTIONS, yurutucu=_kayit, kapi=kapi, tohum=tohum)
    return log


def _recs(log):
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]


R = {**FIXED, **GECMIS}


def gesture_urge_resolves_without_a_model():
    m = _Model()
    log = _fresh(m)
    SL.isle(_an(olaylar=("sohbet_bitti",)), okuyucular=R)   # a first look (the model is asked once)
    n = len(m.calls)
    with patch("core.mind.gesture.pick_for_urge", lambda *a, **k: "wave"):
        r = SL.isle(_an(id="j1", t=T0 + 40, durtuler=frozenset({"jest"}), duzey=(("jest", 0.9),)), okuyucular=R)
    check(len(m.calls) == n and not r["cagri"] and r["kapi"] == "jest_yerel" and r["yerel"], f"no model: {r['kapi']}")
    check(DONE[-1] == ("jest", "wave", "j1") and r["sonuc"]["durum"] == "yapildi", f"the single executor played it: {DONE}")
    check(r["karar"]["tur"] == "jest" and r["karar"]["jest"] == "wave", "journal carries the gesture she made")
    check(SL.son_kararlar(3, log)[-1]["tur"] == "jest", "phone admin / digests still see it")
    # nothing fits -> no gesture, urge only partly spent, still no model
    with patch("core.mind.gesture.pick_for_urge", lambda *a, **k: None):
        r = SL.isle(_an(id="j2", t=T0 + 80, durtuler=frozenset({"jest"}), duzey=(("jest", 0.9),)), okuyucular=R)
    check(len(m.calls) == n and r["sonuc"]["durum"] == "olmadi" and r["karar"] is None, "nothing fits: no call, no act")
    # a gesture riding with other news goes to the model (it may still choose a gesture there)
    r = SL.isle(_an(id="j3", t=T0 + 120, durtuler=frozenset({"jest", "yorum"}), duzey=(("jest", 2.0), ("yorum", 2.0))),
                okuyucular=R)
    check(r["cagri"] and len(m.calls) == n + 1, "jest with another fresh urge rides with the wake that happens anyway")
    # the catalogue picker itself returns a known gesture
    from core.mind import gesture, gesture_catalog

    g = gesture.pick_for_urge("happy")
    check(g is None or gesture_catalog.known(g), f"the catalogue picker: {g}")
    SL.reset_for_tests()


def answered_situation_stays_answered_with_urges():
    m = _Model()
    _fresh(m)
    r = SL.isle(_an(t=T0, olaylar=("sohbet_bitti",), durtuler=frozenset({"yorum"}), duzey=(("yorum", 1.0),)), okuyucular=R)
    check(r["cagri"] and len(m.calls) == 1, "first look in situation A weighs the urge")
    other = dict(R, ekran=lambda: ("youtube", "duraklatildi"))
    r = SL.isle(_an(id="b1", t=T0 + 30), okuyucular=other)
    check(r["cagri"] and len(m.calls) == 2, "a genuinely new situation B is looked at")
    r = SL.isle(_an(id="b2", t=T0 + 60, durtuler=frozenset({"yorum"}), duzey=(("yorum", 1.0),)), okuyucular=R)
    check(not r["cagri"] and r["kapi"] == "bilinen_durum" and len(m.calls) == 2,
          f"back in A with the same urge she weighed there: her answer, no call ({r['kapi']}, {r['yenilik']})")
    r = SL.isle(_an(id="b4", t=T0 + 120, durtuler=frozenset({"yorum"}), duzey=(("yorum", 3.0),)), okuyucular=R)
    check(r["cagri"] and "durtu:yorum" in r["yenilik"], f"the same urge clearly stronger is news again: {r['yenilik']}")
    r = SL.isle(_an(id="b5", t=T0 + 150, durtuler=frozenset({"sikilma"}), olaylar=("sikilma",)), okuyucular=other)
    check(r["cagri"], "an urge she never weighed in that situation is news")
    SL.reset_for_tests()


def interest_moment_is_not_a_deterministic_wake():
    m = _Model()
    _fresh(m)
    SL.isle(_an(olaylar=("sohbet_bitti",)), okuyucular=R)
    r = SL.isle(_an(id="i1", t=T0 + 40, olaylar=("ilginc_an",), ayrinti=("ekranda dikkatini çeken bir an",)), okuyucular=R)
    check(not r["cagri"] and r["kapi"] == "ayni_durum" and len(m.calls) == 1, "a notable moment alone asks no model")
    r = SL.isle(_an(id="i2", t=T0 + 80, olaylar=("durtu", "ilginc_an"), durtuler=frozenset({"yorum"}),
                    duzey=(("yorum", 2.0),), ayrinti=("ekranda dikkatini çeken bir an",)), okuyucular=R)
    check(r["cagri"] and "durtu:yorum" in r["yenilik"], "the urge it fed decides (and carries the fact to her snapshot)")
    SL.reset_for_tests()


def sensor_activity_end_is_no_wake():
    seen = []
    with patch.object(SL, "uyandir", lambda olay, *a, **k: seen.append(olay)):
        SL._on_activity(change="ended", activity={"kind": "watching", "key": "media"})
        SL._on_activity(change="ended", activity={"kind": "conversing", "key": "chat"})
        SL._on_activity(change="started", activity={"kind": "own_work"})
        check(seen == [], f"sensor bookkeeping wakes nobody: {seen}")
        SL._on_activity(change="ended", activity={"kind": "own_work", "key": "m1"})
        SL._on_activity(change="ended")
    check(seen == ["etkinlik_bitti", "etkinlik_bitti"], f"other activity ends still wake her: {seen}")


def cheap_gate_is_off_by_default_and_never_gates_eray():
    m = _Model()
    _fresh(m)   # no gate injected, a model injected: the real gate is unreachable
    r = SL.isle(_an(olaylar=("sohbet_bitti",), durtuler=frozenset({"yorum"}), duzey=(("yorum", 1.0),)), okuyucular=R)
    check(r["cagri"] and "ucuz_kapi" not in r and len(m.calls) == 1, "off: the Sonnet wake runs, no gate record")
    from core import config

    check(config.get("yasam.kapi_haiku") is False, "the config switch is OFF by default")
    asked = []

    def kapi_hayir(msgs):
        asked.append(msgs)
        return '{"dikkat": false, "neden": "sıradan bir an"}', {"prompt_tokens": 300, "completion_tokens": 10}, "claude-haiku-5-5"

    # Eray's own news is never gated
    log = _fresh(m, kapi=kapi_hayir)
    for i, kw in enumerate((dict(olaylar=("sohbet_bitti",)), dict(olaylar=("durtme",)), dict(olaylar=("davet",)),
                            dict(olaylar=("acilis",)))):
        n = len(m.calls)
        SL.isle(_an(id=f"e{i}", t=T0 + 100 * i, **kw), okuyucular=R)
        check(len(m.calls) == n + 1 and not asked, f"{kw}: straight to Sonnet, gate not asked")
    with patch("core.mind.commitments.pending", lambda *a, **k: {"goal": "x"}):
        r = SL.isle(_an(id="c1", t=T0 + 900, durtuler=frozenset({"yorum"}), duzey=(("yorum", 5.0),)),
                    okuyucular=dict(R, ekran=lambda: ("diger", "x")))
    check(r["cagri"] and not asked, "a promise/question she owes him bypasses the gate")
    with patch.object(SL, "_haber_imzasi", lambda: ("m1",)):
        r = SL.isle(_an(id="c2", t=T0 + 950, durtuler=frozenset({"yorum"}), duzey=(("yorum", 5.0),)),
                    okuyucular=dict(R, ekran=lambda: ("diger2", "x")))
    check(r["cagri"] and not asked, "an untold result of Eray's bypasses the gate")
    # world news: the gate may say no -> a quiet look without Sonnet; remembered; shadow audit flagged
    n = len(m.calls)
    ekran = dict(R, ekran=lambda: ("sayfa", "x"))
    SL.install_for_tests(llm=m, log_path=log, kaynaklar=SECTIONS, yurutucu=_kayit, kapi=kapi_hayir, tohum=3)
    with patch("core.config.get", lambda k, *a: 0.0 if k == "yasam.kapi_golge" else config_get(k)):
        r = SL.isle(_an(id="g1", t=T0 + 1000, olaylar=("sikilma",)), okuyucular=ekran)   # first look -> bypass
        r = SL.isle(_an(id="g2", t=T0 + 1100, durtuler=frozenset({"yorum"}), duzey=(("yorum", 5.0),)),
                    okuyucular=dict(R, ekran=lambda: ("baska", "x")))
    check(not r["cagri"] and r["kapi"] == "ucuz_kapi_hayir" and r["ucuz_kapi"]["dikkat"] is False
          and len(m.calls) == n + 1, f"gate said no: no Sonnet call ({r['kapi']})")
    check(r["karar"]["tur"] == "hic" and "usd" in r["ucuz_kapi"], "journalled as a quiet look with the gate's numbers")
    check("Değişen" in asked[0][1]["content"] and len(asked[0][1]["content"]) < 700, "a SMALL prompt")
    # a garbled gate answer is a yes
    log = _fresh(m, kapi=lambda msgs: "bilmiyorum")
    SL.isle(_an(olaylar=("sohbet_bitti",)), okuyucular=R)
    n = len(m.calls)
    r = SL.isle(_an(id="g3", t=T0 + 50, durtuler=frozenset({"yorum"}), duzey=(("yorum", 5.0),)),
                okuyucular=dict(R, ekran=lambda: ("baska", "x")))
    check(r["cagri"] and len(m.calls) == n + 1 and "ucuz_kapi" not in r, "unreadable gate = yes: Sonnet runs")
    SL.reset_for_tests()


def config_get(k):
    from core import config

    return config.__dict__["_orig_get"](k)


def shadow_audit_runs_sonnet_anyway():
    m = _Model()
    kapi = lambda msgs: ('{"dikkat": false, "neden": "x"}', None, "claude-haiku-5-5")   # noqa: E731
    _fresh(m, kapi=kapi, tohum=5)
    SL.isle(_an(olaylar=("sohbet_bitti",)), okuyucular=R)
    n = len(m.calls)
    with patch.object(SL, "_golge_orani", lambda: 1.0):
        r = SL.isle(_an(id="s1", t=T0 + 60, durtuler=frozenset({"yorum"}), duzey=(("yorum", 5.0),)),
                    okuyucular=dict(R, ekran=lambda: ("baska", "x")))
    check(r["cagri"] and len(m.calls) == n + 1 and r["ucuz_kapi"]["golge"] is True,
          "a gate 'no' is audited by a Sonnet look, flagged in the journal")
    SL.reset_for_tests()


def health_numbers_and_warning_lines():
    log = TMP / "health.jsonl"
    day = "2026-11-29"
    rows = []
    for i in range(30):
        rows.append({"zaman": f"{day} 10:{i:02d}:00", "cagri": True, "kapi": "yeni", "usd": 0.02,
                     "karar": {"tur": "hic" if i % 5 else "soyle"}})
    rows += [{"zaman": f"{day} 11:00:00", "cagri": False, "kapi": "jest_yerel", "yerel": True, "karar": {"tur": "jest"}},
             {"zaman": f"{day} 11:00:01", "cagri": False, "kapi": "ucuz_kapi_hayir", "karar": {"tur": "hic"},
              "ucuz_kapi": {"dikkat": False, "usd": 0.0001}},
             {"zaman": f"{day} 11:00:02", "cagri": False, "kapi": "bilinen_durum", "karar": {"tur": "hic"}},
             {"zaman": "2026-11-28 10:00:00", "cagri": True, "kapi": "yeni", "usd": 9.0, "karar": {"tur": "hic"}}]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    d = SL.saglik(log, day)
    check(d["bakis"] == 30 and d["hic"] == 24 and d["hic_payi"] == 0.8 and abs(d["usd"] - 0.6) < 1e-9
          and d["yerel_jest"] == 1 and d["bilinen_durum"] == 1 and d["ucuz_kapi"]["hayir"] == 1, f"counted: {d}")
    check(len(d["uyari"]) == 1 and "%80" in d["uyari"][0] and "$0.60" in d["uyari"][0], f"plain warning: {d['uyari']}")
    check(SL.saglik(log, "2026-11-28")["uyari"] == [], "a single yesterday look warns about nothing")
    d2 = {"bakis": 40, "hic_payi": 0.3, "usd": 4.0, "ucuz_kapi": {"golge": 10, "golge_eylem": 5}}
    check("Ucuz kapı gizliyor" in " ".join(SL.saglik_uyarilari(d2)), "a gate that hides acts is named")


def purpose_report_and_floating_line_facts():
    from core import metrics

    saved = metrics._usage, metrics._today
    try:
        day = "2026-11-10"
        metrics._today = lambda: day
        metrics._usage = {"days": {day: {"maliyet": {"toplam_usd": 5.0, "model": {}},
                                         "amaç_çağrı": {"yasam": 300, "vision": 100},
                                         "amaç_ayrım": {"yasam": {"n": 300, "uncached": 5, "cache_read": 5, "usd": 3.5},
                                                        "vision": {"n": 100, "uncached": 9000, "cache_read": 0, "usd": 0.0}}}}}
        r = metrics.purpose_report()
        check(r["amaclar"][0]["amac"] == "yasam" and r["amaclar"][0]["pay"] == 0.7 and r["fiyatsiz"] == ["vision"],
              f"per purpose: {r}")
        check(any("'yasam'" in u and "%70" in u for u in r["uyari"]) and any("vision" in u for u in r["uyari"]),
              f"a purpose that takes over the day is named, unpriced calls too: {r['uyari']}")
        f = metrics.budget_facts()
        check(f["limit_turu"] == "yuzen" and f["kalan_gun"] == 21 and f["harcanan_bugun"] == 5.0,
              f"the day's real numbers for her snapshot and the day card: {f}")
    finally:
        metrics._usage, metrics._today = saved
    line = SL._gun_rakamlari(False)
    check(line == "" or "harcandı" in line, "the snapshot states the numbers as facts")


def vision_remembers_dead_models():
    from tools import vision

    vision.reset_dead_for_tests()
    posts = []

    class _Resp:
        def __init__(self, code, text=""):
            self.status_code, self.text = code, text

        def json(self):
            return {}

    codes = {"m-dead": (404, "no endpoints found"), "m-flaky": (503, "busy"), "m-nocredit": (402, "")}

    def fake_post(url, **kw):
        model = kw["json"]["model"]
        posts.append(model)
        return _Resp(*codes[model])

    with patch.object(vision, "OPENROUTER_API_KEY", "k"), patch.object(vision._HTTP, "post", fake_post):
        for _ in range(3):
            vision._openrouter_vision("m-dead", "b", "image/jpeg", "p")
        check(posts == ["m-dead"], f"a model that is gone is not asked again: {posts}")
        for _ in range(2):
            vision._openrouter_vision("m-flaky", "b", "image/jpeg", "p")
        check(posts.count("m-flaky") == 2, "a transient 5xx is retried like before")
        vision._openrouter_vision("m-nocredit", "b", "image/jpeg", "p")
        check(vision._is_dead("openrouter", "anything") and not vision._is_dead("groq", "anything"),
              "no credit kills the provider (every model of it), not other providers")
        n = len(posts)
        vision._openrouter_vision("m-flaky", "b", "image/jpeg", "p")
        check(len(posts) == n and "m-flaky" not in vision._rank_fast_models(), "ranking skips dead models")
    vision.reset_dead_for_tests()
    check(not vision._is_dead("openrouter", "m-dead"), "reset for tests")


def main() -> int:
    from core import config

    config.__dict__["_orig_get"] = config.get
    for fn in (gesture_urge_resolves_without_a_model, answered_situation_stays_answered_with_urges,
               interest_moment_is_not_a_deterministic_wake, sensor_activity_end_is_no_wake,
               cheap_gate_is_off_by_default_and_never_gates_eray, shadow_audit_runs_sonnet_anyway,
               health_numbers_and_warning_lines, purpose_report_and_floating_line_facts, vision_remembers_dead_models):
        fn()
        print(f"  ok  {fn.__name__}")
    SL.reset_for_tests()
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"WASTE 6B TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
