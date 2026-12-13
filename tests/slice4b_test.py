"""Slice 4b (2026-11-29): grudges soften fast but are remembered; wanting to show is a real wish; she can see her own
page changed; body-bound acts are off while the PC page holds her; she knows whether she sleeps and who asked;
`tools/clean_start.py` plans without touching anything (dry run) and only recycles inside her own space.
Offline: temp files only.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="slice4b_test_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
import config.settings  # noqa: E402,F401

os.environ["JARVIS_OWN_WRITES_FILE"] = str(TMP / "own_writes.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_GIST_FILE"] = str(TMP / "gist.jsonl")
os.environ["JARVIS_ERAY_MARKS_FILE"] = str(TMP / "marks.jsonl")

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def grudge_softens_fast_remembered_long():
    from soul import mood
    from soul.affect import grievances as G

    t0 = 1_800_000_000.0
    data: dict = {}
    G.open_(data, "insult", 'bana "aptal" dedi', 0.6, now=t0)
    hurt0, _a0 = mood._mood_floor(data, t0)   # the one floor computation (the old duplicate `G.floor` is gone)
    hurt1, ang1 = mood._mood_floor(data, t0 + 3 * 3600)
    check(hurt0 > 0.3 and hurt1 < 0.05 and ang1 < 0.05, f"the mood weight fades within hours: {hurt0} -> {hurt1}")
    check(G.open_list(data, t0 + 3 * 3600), "the memory is still there after three hours")
    g = data["grievances"][0]
    check(G.voice_hint(g, now=t0).startswith("henüz dile getirmedin"), "a fact, not an invitation to raise it")
    G.note_reply(data, "Hâlâ aptal dediğini unutmadım.", now=t0 + 60)   # words alone: no mention (6g)
    check(G.voice_hint(g, now=t0 + 600).startswith("henüz dile getirmedin"), "keyword match no longer counts")
    G.note_reply(data, "Hâlâ aptal dediğini unutmadım. [sitem: %s]" % G.gid(g), now=t0 + 60)
    check(G.voice_hint(g, now=t0 + 600).startswith("1 kez dile getirdin, en son"), G.voice_hint(g, now=t0 + 600))
    src = (ROOT / "soul" / "affect" / "snapshot.py").read_text(encoding="utf-8")
    check("Kırgınlık hatıraların" in src and "yapmamazlık da etme" in src, "snapshot frames hurts as memories")


def own_page_changed_is_visible():
    from core.mind import own_writes

    p = TMP / "sayfa.md"
    p.write_text("# Kuşlar\nGöçmen kuşlar yıldızlara bakar.\n", encoding="utf-8")
    own_writes.note(p)
    check(own_writes.changed_fact(p) == "", "as she left it: nothing to say")
    p.write_text("# Kuşlar\nGöçmen kuşlar yıldızlara bakar!\n", encoding="utf-8")
    f = own_writes.changed_fact(p)
    check("son yazdığından" in f and "+Göçmen kuşlar yıldızlara bakar!" in f, f"changed, with the small diff: {f}")
    check(own_writes.changed_fact(TMP / "yok.md") == "", "no record: no claim")
    check("okudu" not in f and "Eray" not in f, "no word on who changed it")


def wanting_to_show_is_a_wish():
    from core.mind import interests as IN, will

    will.reset_for_tests(str(TMP / "will.json"))
    IN.reset_for_tests(TMP / "ilgiler.json")
    IN.yaz("Fener notu", "Fenerler yalnız değil.", "hoşuma gitti")
    IN.karar("s1", True, "gerçekten güzel oldu", onem="cok")
    wid = IN.istek_of("s1")
    rec = next((r for r in will.view() if r["id"] == wid), None)
    check(wid and rec and rec["istek_siddeti"] >= 0.85, f"keeping it makes a strong wish to show it: {rec}")
    check("çok önemsiyorsun" in IN.snapshot(), "how much she cares is in her snapshot")
    t = time.time()
    IN.gosterildi("s1", "Bak, bir şey yazdım!", now=t)
    check(not IN.gosterildi("s1", "tekrar", now=t + 10), "not again while she waits for his answer")
    from core import memory_gist as G

    G.GIST_PATH = TMP / "gist.jsonl"
    G.GIST_PATH.write_text("", "utf-8")
    check(IN.gosterildi("s1", "Hadi bak ama!", now=t + 3600), "unanswered: she may show it again (her will)")
    r = next(x for x in IN.list_for_api() if x["id"] == "s1")
    check(r["gosterim_sayisi"] == 2, f"every showing recorded: {r}")


def page_and_sleep_facts():
    from core import listening
    from core.mind import self_loop as SL

    with patch("core.body_views.desktop_hidden", lambda: True), patch.object(SL, "_gorunum", lambda: "web"):
        check(SL.sayfada() == "web", "the PC page holds her body")
        an = SL.An(id="a", t=time.time(), olaylar=(), durtuler=frozenset({"hareket"}), ayrinti=(), varlik="present",
                   uzaktan=False, eray_etkinlik="", eray_tonu="", since_chat=1e9, sikilma=0.1, enerji=0.7,
                   duzey=(("hareket", 0.9),))
        son = SL.Bakis(id="b", t=0.0, imza={"x": 1}, duzeyler={})
        check(SL.yenilik(an, {"x": 1}, son) == [], "a walking urge is not news while she is in the page")
        check("sana bakıyor" in SL._b_kendin(an), "the snapshot says Eray is looking at her in the page")
        from core.mind import self_act

        r = self_act._git(SL.Karar("git", nereye="gez"), an)
        check(r["durum"] == "olmadi" and "sayfada" in r["neden"], "a body act is never done there")
    with patch("core.body_views.desktop_hidden", lambda: False):
        check(SL.sayfada() == "", "phone view / desktop: everything stays available")
    listening.reset_for_tests()
    listening.note(False, now=1000.0)
    listening.note_reason("Eray istedi", now=1100.0)
    listening.note(True, now=1101.0)
    f = listening.fact_line(now=1400.0)
    check("uyuyorsun" in f and "Eray istedi" in f and "4 dakikadır" in f, f"asleep, since when, who asked: {f}")
    listening.request(False)
    listening.take()
    listening.note(False, now=1500.0)
    check("Eray sayfadan istedi" in listening.fact_line(now=1501.0), listening.fact_line(now=1501.0))
    listening.reset_for_tests()
    from core import understanding

    check("hadi uyu" in understanding.SYSTEM and "uykum var" in understanding.SYSTEM,
          "understanding has sleep examples and non-examples")


def clean_start_plans_safely():
    from tools import clean_start as CS

    base = TMP / "repo"
    (base / "data" / "missions" / "done").mkdir(parents=True)
    (base / "memory").mkdir()
    lucy = TMP / "Lucy"
    (lucy / "Lucy Arşivi").mkdir(parents=True)
    (lucy / "Lucy Eserleri" / "Lucy - bir şey üretmek 2026-11-26 (2)").mkdir(parents=True)
    (lucy / "Lucy Defteri").mkdir()
    (lucy / "Lucy Arşivi" / "arsec.py").write_text("print(1)", "utf-8")
    (lucy / "Lucy Arşivi" / "ENVANTER.md").write_text("x", "utf-8")
    (lucy / "Lucy Defteri" / "bir şey üretmek.md").write_text("x", "utf-8")
    (lucy / "Lucy Defteri" / "Kuşlar.md").write_text("x", "utf-8")
    (base / "data" / "mood.json").write_text(json.dumps({"affinity": 0.7, "grievances": [{"kind": "absence",
                                                         "cause": "habersiz"}], "axes": {"hurt": 0.4}}), "utf-8")
    (base / "data" / "will.json").write_text(json.dumps({"istekler": [
        {"id": "a", "metin": "bir şey üretmek", "durum": "yapildi"}, {"id": "b", "metin": "Eray'la film", "durum": "acik"}]}),
        "utf-8")
    (base / "data" / "missions" / "M63.json").write_text(json.dumps(
        {"id": "M63", "phase": "yarıda_kaldı", "goal": "müzik ve görsel arşivini düzenlemek", "yetki": {"kaynak": "lucy_hedefi"}}),
        "utf-8")
    (base / "data" / "missions" / "done" / "M2.json").write_text(json.dumps(
        {"id": "M2", "phase": "başarısız", "goal": "x", "yetki": {"kaynak": "eray_istegi"}}), "utf-8")
    with patch.object(CS, "BASE", base), patch.object(CS, "DATA", base / "data"), \
            patch.object(CS, "GIST", base / "memory" / "gist_tail.jsonl"), patch.object(CS, "LUCY", lucy):
        p = CS.plan()
        check(any("absence" in x for x in p["mood"]) and len(p["will"]) == 1 and len(p["missions"]) == 1,
              f"plan: {p}")
        check(len(p["space"]) == 3 and not any("Kuşlar" in x or "ENVANTER" in x for x in p["space"]),
              f"only the named junk in her space: {p['space']}")
        check((lucy / "Lucy Arşivi" / "arsec.py").exists() and json.loads(
            (base / "data" / "will.json").read_text("utf-8"))["istekler"][0]["id"] == "a", "dry run changes nothing")
        try:
            CS.recycle(TMP / "outside.txt")
            check(False, "refuses outside her space")
        except ValueError:
            check(True, "refuses outside her space")


def main() -> int:
    for fn in (grudge_softens_fast_remembered_long, own_page_changed_is_visible, wanting_to_show_is_a_wish,
               page_and_sleep_facts, clean_start_plans_safely):
        fn()
        print(f"  ok  {fn.__name__}")
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"SLICE 4B TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
