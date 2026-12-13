"""The /pc glance card (core/pc_view.glance, GET /api/pc/glance, first-minute S5): alive / hears / today's estimated spend /
answer time (+ a grey line only when the previous run did not end cleanly).

Pins: the card only READS what other modules own (self_knowledge run record, mic switch + listening, metrics budget facts,
latency record file); the spend is labelled an estimate ("~$"); the answer time is the median of today's spoken turns from
`logs/latency_<today>.jsonl` (survives a restart; automated and non-spoken turns are not counted) and stays silent with too
few turns; a run that has not opened its voice reads "açılıyor: ses henüz yok"; a quiet loop reads "donmuş: <loop>"; the
previous-run line appears only for a run that was cut / closed / ended before her voice; one broken source leaves only its
own pill out; the route is behind the same door as every /api/pc route (a remote peer without the token is stopped).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="pc_glance_test_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_API_TOKEN"] = "tok-glance-test-0123456789"
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

os.environ["JARVIS_SELF_RUNS_FILE"] = str(TMP / "runs.json")

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from core import latency, listening, liveness, mic_switch, pc_view, self_knowledge as SK  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def fresh_run(voice: bool, age_sec: float = 7980.0):
    """A run record opened `age_sec` ago; `voice` = its `ses` stage was stamped."""
    SK.reset_for_tests()
    p = SK._path()
    if p.exists():
        p.unlink()
    now = time.time()
    SK.open_run(now=now - age_sec)
    SK.phase("pencere", now=now - age_sec + 3)
    if voice:
        SK.phase("ses", now=now - age_sec + 11)
    pc_view._GLANCE_CACHE.update(t=0.0, v=None)


def write_latency(rows):
    p = latency.log_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    pc_view._GLANCE_CACHE.update(t=0.0, v=None)
    return p


def turn(ms, **kw):
    return {"ts": datetime.now().isoformat(timespec="seconds"), "src": "voice", "first_audio_at_ms": ms, **kw}


def test_the_card_has_every_field():
    fresh_run(voice=True)
    write_latency([turn(2000), turn(3000), turn(4000)])
    c = TestClient(server.app, headers={"x-jarvis-token": os.environ["JARVIS_API_TOKEN"]})
    r = c.get("/api/pc/glance")
    check(r.status_code == 200, f"the route answers: {r.status_code}")
    g = r.json()
    for k in ("t", "acik", "duyuyor", "maliyet", "cevap", "onceki"):
        check(k in g, f"field {k} present")
    check(g["acik"]["durum"] == "acik" and g["acik"]["metin"].startswith("açık 2 sa "), f"alive: {g['acik']}")
    check(g["maliyet"]["metin"].startswith("bugün ~$") and g["maliyet"]["tahmin"] is True, f"spend is an estimate: {g['maliyet']}")
    check(g["cevap"]["metin"] == "cevap ~3.0 sn (son 3)", f"answer time: {g['cevap']}")
    check(g["duyuyor"]["durum"] in ("duyuyor", "uykuda", "mikrofon_kapali", "yok", "bilinmiyor"), f"hears: {g['duyuyor']}")


def test_alive_before_her_voice_and_when_a_loop_is_quiet():
    fresh_run(voice=False, age_sec=8)
    a = pc_view.glance()["acik"]
    check(a["durum"] == "aciliyor" and a["metin"] == "açılıyor: ses henüz yok", f"voice not up yet: {a}")
    fresh_run(voice=True)
    with patch.object(liveness, "frozen", lambda: ["qt"]):
        a = pc_view.glance()["acik"]
    check(a["durum"] == "donmus" and a["metin"] == "donmuş: qt", f"a quiet loop is named: {a}")
    SK.reset_for_tests()
    check(pc_view.glance()["acik"]["durum"] == "bilinmiyor", "no run open (a tool): unknown, not invented")


def test_hears():
    with patch.object(mic_switch, "is_off", lambda: True):
        check(pc_view.glance()["duyuyor"]["metin"] == "mikrofon kapalı", "mic switch off")
    with patch.object(mic_switch, "is_off", lambda: False), patch.object(listening, "state", lambda: {"uyuyor": True}):
        check(pc_view.glance()["duyuyor"]["metin"] == "uykuda", "asleep")
    with patch.object(mic_switch, "is_off", lambda: False), patch.object(listening, "state", lambda: {"uyuyor": False}):
        check(pc_view.glance()["duyuyor"]["metin"] == "duyuyor", "listening")
    with patch.object(mic_switch, "is_off", lambda: False), patch.object(listening, "state", lambda: {"uyuyor": None}):
        check(pc_view.glance()["duyuyor"]["metin"] == "ses döngüsü kapalı", "voice loop not running")


def test_spend_equals_the_budget_authority_and_says_estimate():
    from core import metrics

    facts = {"harcanan_bugun": 1.84, "gunluk_limit": 5.0}
    with patch.object(metrics, "budget_facts", lambda: facts):
        m = pc_view.glance()["maliyet"]
    check(m["metin"] == "bugün ~$1.84 / $5 çizgi" and m["bugun_usd"] == 1.84 and m["cizgi_usd"] == 5.0, f"with a daily line: {m}")
    with patch.object(metrics, "budget_facts", lambda: {"harcanan_bugun": 0.5, "gunluk_limit": None}):
        m = pc_view.glance()["maliyet"]
    check(m["metin"] == "bugün ~$0.5" or m["metin"] == "bugün ~$0.50", f"no line: {m}")
    live = pc_view.glance()["maliyet"]
    check(abs(live["bugun_usd"] - round(metrics.today_cost_usd(), 2)) < 0.011, "the unpatched value is metrics.today_cost_usd()")


def test_answer_time_from_the_file_when_ram_is_empty():
    latency._reset_for_tests()
    check(latency.summary("voice")["turns"] == 0, "RAM is empty (as after a restart)")
    rows = [turn(1000), turn(2000), turn(9000, auto="auto:drive-1"), turn(3000, src="ask"), turn(5000, selfcheck=True),
            turn(4000), turn(2400), {"ts": "x", "src": "voice", "note": "ses gelmedi"}]
    write_latency(rows)
    got = latency.recent_from_file(20, "voice")
    check([r["first_audio_at_ms"] for r in got] == [1000, 2000, 4000, 2400],
          f"only Eray's spoken turns with a heard sound, oldest first: {[r['first_audio_at_ms'] for r in got]}")
    c = pc_view.glance()["cevap"]
    check(c["p50_ms"] == 2200 and c["n"] == 4 and c["metin"] == "cevap ~2.2 sn (son 4)", f"median of 1000/2000/2400/4000: {c}")
    write_latency(rows[:2])
    check(pc_view.glance()["cevap"] is None, "two turns say nothing")
    check(latency.recent_from_file(20, "voice", path=TMP / "nope.jsonl") == [], "no file: empty")
    # the newest 20 only
    write_latency([turn(1000 + i) for i in range(30)])
    got = latency.recent_from_file(20, "voice")
    check(len(got) == 20 and got[0]["first_audio_at_ms"] == 1010 and got[-1]["first_audio_at_ms"] == 1029, "the last 20, in order")
    # cached: a changed file shows after the cache window, not before
    pc_view.glance()
    write_latency_nocache = latency.log_path()
    write_latency_nocache.write_text("".join(json.dumps(turn(9000)) + "\n" for _ in range(5)), encoding="utf-8")
    check(pc_view.glance()["cevap"]["p50_ms"] != 9000, "the file is not re-read inside the cache window")
    pc_view._GLANCE_CACHE.update(t=0.0, v=None)
    check(pc_view.glance()["cevap"]["p50_ms"] == 9000, "and is re-read after it")


def test_previous_run_line_only_when_it_did_not_end_cleanly():
    now = time.time()
    for end, voice, expect in (("kapatildi", True, None), ("yeniden_baslatildi", True, None)):
        SK.reset_for_tests()
        if SK._path().exists():
            SK._path().unlink()
        SK.open_run(now=now - 5000)
        SK.phase("pencere", now=now - 4990)
        if voice:
            SK.phase("ses", now=now - 4980)
        SK._guncelle(lambda k, e=end: k.update(bitis=now - 3000, nabiz=now - 3000, nasil=e))
        SK.reset_for_tests()
        SK.open_run(now=now - 10)
        pc_view._GLANCE_CACHE.update(t=0.0, v=None)
        check(pc_view.glance(now)["onceki"] is expect, f"a clean {end} with her voice up is not news")
    # the 12-10 case: 4 s, closed before her voice
    SK.reset_for_tests()
    SK._path().unlink()
    SK.open_run(now=now - 5000)
    SK.phase("pencere", now=now - 4997)
    SK.end_reason("konsol_kapatildi", now=now - 4996)
    SK.reset_for_tests()
    SK.open_run(now=now - 10)
    o = pc_view.glance(now)["onceki"]
    check(o and o["metin"].endswith("4 sn · ses açılmadan · konsol kapatıldı") and o["metin"].startswith("önceki açılış "),
          f"closed before her voice: {o}")
    # a run with no end mark
    SK.reset_for_tests()
    SK._path().unlink()
    SK.open_run(now=now - 5000)
    SK.phase("ses", now=now - 4990)
    SK.heartbeat(now=now - 4000)
    SK.reset_for_tests()
    SK.open_run(now=now - 10)
    o = pc_view.glance(now)["onceki"]
    check(o and "kapanış kaydı yok" in o["metin"] and "ses açılmadan" not in o["metin"], f"cut run: {o}")


def test_one_broken_source_leaves_only_its_pill_out():
    from core import metrics

    fresh_run(voice=True)

    def boom():
        raise OSError("disk")

    with patch.object(metrics, "budget_facts", boom):
        g = pc_view.glance()
    check(g["maliyet"] is None and g["acik"]["durum"] == "acik", "the spend pill is gone, the rest stays")


def test_the_route_is_behind_the_same_door():
    h = {"host": "192.168.1.5:8765"}
    check(server._guard_reason("/api/pc/glance", "192.168.1.50", h, {}, "GET")[0] == 401, "a remote peer without the token is stopped")
    ok = {**h, "x-jarvis-token": os.environ["JARVIS_API_TOKEN"]}
    check(server._guard_reason("/api/pc/glance", "192.168.1.50", ok, {}, "GET")[0] == 0, "a remote peer WITH the token passes")
    check(server._guard_reason("/api/pc/glance", "127.0.0.1", {"host": "127.0.0.1:8765"}, {}, "GET")[0] == 0,
          "this PC reads it like every /api/pc read")


def test_the_page_wiring():
    js = (ROOT / "frontend" / "js" / "pc.js").read_text(encoding="utf-8")
    html = (ROOT / "frontend" / "pc.html").read_text(encoding="utf-8")
    check("/api/pc/glance" in js and "bağlantı yok" in js and "every(10000, glance)" in js, "pc.js polls the card and says when the server is gone")
    check('id="pcGlance"' in html and "pc.js?v=20261213a" in html, "the card has its place and the script a new cache-bust")


def main() -> int:
    failed = []
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            print(f"  ok  {name}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
            failed.append(name)
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    if failed:
        print(f"PC GLANCE TEST FAILED: {', '.join(failed)} ({PASS} checks passed)")
        return 1
    print(f"PC GLANCE TEST PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
