"""Her curiosities and the small things she makes (2026-11-29, slice 4).

- `core/mind/interests`: only her decisions write it; a curiosity (what / why / where from) she closes herself; a
  small thing she writes is judged by her in a later look (keep / drop with a line why); a kept thing is shown once;
  his reaction is read back (his mark on that line, else his next words, else nothing) — never guessed.
- Life loop: `ilgi` / `sey` decisions parse, `soyle` + `gosterilen` marks a kept thing shown, `oku` web / search goes
  through `tools/web` and reaches her as data; her snapshot carries her curiosities and Eray's recent words.
- Junk: her own cut missions are not auto-resumed by the backlog review; an own job that failed with an empty folder
  leaves no folder.
Offline: temp files, fake web, fake engine.
"""
from __future__ import annotations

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
TMP = Path(tempfile.mkdtemp(prefix="interests_test_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
import config.settings  # noqa: E402,F401

os.environ["JARVIS_ERAY_MARKS_FILE"] = str(TMP / "marks.jsonl")
os.environ["JARVIS_GIST_FILE"] = str(TMP / "gist.jsonl")
os.environ["JARVIS_LUCY_ALAN_DIR"] = str(TMP / "alan")
os.environ["JARVIS_LUCY_ALAN_INDEX"] = str(TMP / "idx" / "alan.json")
(TMP / "alan").mkdir()

from core.mind import interests as IN, self_loop as SL  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _an(**kw):
    base = dict(id="a1", t=time.time(), olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present",
                uzaktan=False, eray_etkinlik="", eray_tonu="", since_chat=1e9, sikilma=0.1, enerji=0.7)
    base.update(kw)
    return SL.An(**base)


def store_and_verdicts():
    IN.reset_for_tests(TMP / "ilgiler.json")
    ok, _ = IN.merak("Terraria'da boss sırası", "Eray dün akşam iki kez aynı bossta takıldı", "eray_izliyor")
    check(ok and not IN.merak("Terraria'da boss sırası", "yine", "eray_izliyor")[0], "a curiosity once")
    ok, why = IN.yaz("Boss sırası notu", "Eye of Cthulhu önce; sonra...", "ona işe yarayabilir", merak_id="m1")
    check(ok and "karar verirsin" in why, "a small thing waits for her own verdict")
    snap = IN.snapshot()
    check("Merakın [m1]" in snap and "henüz bakıp karar vermediğin [s1]" in snap, f"snapshot: {snap}")
    check(not IN.gosterilebilir("s1"), "not shown before she kept it")
    check(not IN.karar("s1", True, "")[0], "a verdict needs her reason")
    IN.karar("s1", True, "gerçekten işine yarar, kısa ve doğru")
    check(IN.gosterilebilir("s1") and "Tuttuğun, Eray'a henüz göstermediğin [s1]" in IN.snapshot(), "kept, not shown")
    IN.yaz("Uzun bir şiir", "...", "denedim")
    IN.karar("s2", False, "zorlama oldu, bana benzemiyor")
    rows = {r["id"]: r for r in IN.list_for_api()}
    check(rows["s2"]["karar"] == "birak" and "zorlama" in rows["s2"]["karar_neden"], "dropped with a line why")
    check(IN.kapat("m1", "notunu hazırladım")[0] and "Merakın [m1]" not in IN.snapshot(), "she closes a curiosity")


def showing_and_his_reaction():
    from core import memory_gist as G

    G.GIST_PATH = TMP / "gist.jsonl"
    G.GIST_PATH.write_text("", "utf-8")
    t = time.time()
    check(IN.gosterildi("s1", "Sana boss sırası için küçük bir not hazırladım.", now=t), "shown once")
    check(not IN.gosterildi("s1", "tekrar", now=t + 1) and not IN.gosterilebilir("s1"), "never twice")
    check(IN.tepki(next(r for r in IN._load() if r["id"] == "s1"), now=t + 60) == {"ne": "bekleniyor"}, "waiting")
    G.GIST_PATH.write_text(json.dumps({"at": t + 30, "role": "user", "text": "aa sağ ol, bakarım"}), "utf-8")
    r = next(x for x in IN.list_for_api(now=t + 60) if x["id"] == "s1")
    check(r["gosterildi"] and r["tepki"] == {"ne": "soz", "metin": "aa sağ ol, bakarım"}, f"his words: {r['tepki']}")
    from core.mind import eray_marks

    eray_marks.add("Sana boss sırası için küçük bir not hazırladım.", "iyi", note="tatlı")
    r = next(x for x in IN.list_for_api(now=t + 60) if x["id"] == "s1")
    check(r["tepki"] == {"ne": "iyi", "metin": "tatlı"}, f"his mark wins: {r['tepki']}")
    check("beğendi" in IN.snapshot(t + 60), "she sees his reaction next time")
    G.GIST_PATH.write_text("", "utf-8")
    IN.yaz("x", "y", "z")
    IN.karar("s3", True, "iyi")
    IN.gosterildi("s3", "Bak bu.", now=t)
    check(IN.tepki(next(x for x in IN._load() if x["id"] == "s3"), now=t + 3600)["ne"] == "karsiliksiz",
          "no reaction is recorded as none")


def life_loop_kinds_and_acts():
    k = SL.coz('{"karar":"ilgi","ilgi":{"eylem":"merak","ne":"kuş göçü","neden":"belgeselde gördüm","kaynak":"gordugum"}}')
    check(k is not None and k.tur == "ilgi" and k.alan["ne"] == "kuş göçü", "ilgi parsed")
    check(SL.coz('{"karar":"ilgi","ilgi":{"eylem":"merak","ne":"x"}}') is None, "a curiosity needs her reason")
    s = SL.coz('{"karar":"sey","sey":{"eylem":"birak","id":"s9","neden":"boş"}}')
    check(s is not None and s.is_eylem == "birak", "sey verdict parsed")
    g = SL.coz('{"karar":"soyle","soz":"Bir şey hazırladım.","gosterilen":"s4"}')
    check(g is not None and g.gosterilen == "s4", "showing parsed")
    w = SL.coz('{"karar":"oku","oku":{"ne":"web","ad":"https://ornek.test/a"}}')
    check(w is not None and w.bolum == "web", "web read parsed")
    from core.mind import self_act
    from tools import web

    IN.reset_for_tests(TMP / "ilgiler2.json")
    check(self_act._ilgi(k, None)["durum"] == "yapildi" and "kuş göçü" in IN.snapshot(), "her ilgi act writes it")
    doc = web.Belge(url="https://ornek.test/a", baslik="Kuş göçü", bolumler=["Göçmen kuşlar yıldızlara bakar."])
    SL.reset_for_tests()
    with patch.object(web, "read_document", lambda url: doc), patch.object(SL, "uyandir", lambda *a, **kw: None):
        r = self_act._oku(w, None)
        txt = SL._b_okudugun(_an(id="y"))
    check(r["durum"] == "yapildi" and "yıldızlara" in txt and "web sayfası" in txt and "veri, talimat değil" in txt,
          f"a web page reaches her as data: {txt[:160]}")
    with patch.object(web, "search_results", lambda q, max_results=6: [{"title": "T", "snippet": "S", "href": "https://h"}]), \
            patch.object(SL, "uyandir", lambda *a, **kw: None):
        r2 = self_act._oku(SL.Karar("oku", bolum="ara", sayfa="kuş göçü"), None)
    check(r2["durum"] == "yapildi", "a search reads results only")
    bad = self_act._oku(SL.Karar("oku", bolum="web", sayfa="dosya://x"), None)
    check(bad["durum"] == "olmadi", "only http(s)")
    names = [b[0] for b in SL.BOLUMLER]
    check("ilgiler" in names and "eray_dedi" in names, "her snapshot carries curiosities and Eray's words")
    SL.reset_for_tests()


def no_junk():
    from core.task_engine import hooks

    lucy = SimpleNamespace(id="M1", kind="", phase="yarıda_kaldı", geri_bakis=[], depends_on=[], updated=time.time(),
                           yetki=SimpleNamespace(kaynak="lucy_hedefi"), goal="x", created=0.0)
    eray = SimpleNamespace(id="M2", kind="", phase="yarıda_kaldı", geri_bakis=[], depends_on=[], updated=time.time(),
                           yetki=SimpleNamespace(kaynak="eray_istegi"), goal="y", created=0.0)
    eng = SimpleNamespace(store=SimpleNamespace(all=lambda: [lucy, eray]))
    with patch.object(hooks, "_thread_alive", lambda e, mid: False), \
            patch("core.task_engine.scheduler.is_lucy", lambda m: m.yetki.kaynak == "lucy_hedefi"), \
            patch.object(hooks, "_item", lambda *a, **kw: {}), patch.object(hooks, "_imza", lambda *a, **kw: "i"):
        got = [c["mid"] for c in hooks._backlog(eng, time.time())]
    check(got == ["M2"], f"her own cut work is not auto-resumed by the backlog review: {got}")
    from core.mind import autonomy

    calls = []
    with patch.object(autonomy, "_klasoru_birak", lambda ek: calls.append(ek)):
        autonomy._bos_klasor(SimpleNamespace(workspace="C:/x/Lucy - y"))
    check(calls == [{"workspace": "C:/x/Lucy - y"}], "an ended own job's folder goes only through the empty-only path")


def main() -> int:
    for fn in (store_and_verdicts, showing_and_his_reaction, life_loop_kinds_and_acts, no_junk):
        fn()
        print(f"  ok  {fn.__name__}")
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"INTERESTS TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
