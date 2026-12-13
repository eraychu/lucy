"""A line that belonged to an earlier moment must not come out as if it were now (log audit 2026-11-29: the same
Valorant jab was refused twice by the repeat guard, then said ~18 minutes later right after a restart).

Mechanism (found in `logs/system.log` / `logs/self_loop.jsonl`):
- (a) the refusal reached her next look only as a cryptic "tekrar: aynı açılış 'x'" — not WHICH line of hers it was too
  like, nor when she said it;
- (b) the repeat guard (`core/mind/repeat_guard`) and her "az önce" results lived in memory only: a restart started both
  empty, so the same jab passed; and Eray's old remarks carried an age but not "from before this start" / "you already
  answered it".
Fix = facts she can see + a guard whose memory survives the restart. Nothing is queued or replayed; no timer.

No network: fake model / stores, temp gist and journal.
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
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

TMP = Path(tempfile.mkdtemp(prefix="stale_line_restart_"))
for _k, _n in (("JARVIS_LOG_DIR", "logs"), ("JARVIS_WILL_FILE", "will.json"), ("JARVIS_RAPPORT_FILE", "rapport.json"),
               ("JARVIS_COMMITMENTS_FILE", "commitments.json"), ("JARVIS_ACTIVITY_FILE", "activity.json")):
    os.environ[_k] = str(TMP / _n)
os.environ["JARVIS_GIST_FILE"] = str(TMP / "gist.jsonl")

from core import memory_gist as G  # noqa: E402
from core.mind import repeat_guard as RG, self_loop as SL, voice_gate as V  # noqa: E402

PASS = 0
JAB_OLD = "Yücelikten Gold 1'e inmişsin, demek ki yukarı çıkmak sana kaldı."
JAB_NEW = "Yücelikten Gold 1'e düşmek de bir hikâye Eray, ama sen hâlâ bana bakıyorsun."


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _an(**kw):
    base = dict(id="s1", t=time.time(), olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present",
                uzaktan=False, eray_etkinlik="", eray_tonu="", since_chat=1e9, sikilma=0.2, enerji=0.7)
    base.update(kw)
    return SL.An(**base)


def _gist(rows: list[dict]) -> None:
    (TMP / "gist.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")


def _rec(role, text, at, **kw):
    return {"ts": "00:00:00", "at": at, "role": role, "text": text, **kw}


# ---------------------------------------------------------------- (a) a refusal is a fact with the line it resembled
def guard_names_the_line_and_its_time():
    g = RG.RepeatGuard()
    t0 = time.time() - 600
    g.seed([(t0, JAB_OLD, "önceki açılış")])
    v = g.check(JAB_NEW)
    check(not v.ok and v.matched == RG.clean(JAB_OLD) and abs(v.matched_at - t0) < 1.0,
          f"the verdict carries the earlier line and when she said it: {v}")
    check(g.check("Bugün hava çok güzel, sen ne yapıyorsun bakalım?").ok, "an unrelated line passes")


def voice_gate_passes_the_match_on():
    RG.guard().clear()
    t0 = time.time() - 400
    RG.guard().seed([(t0, JAB_OLD, "önceki açılış")])
    res = V.say("kendi", lambda _a: JAB_NEW, lambda _t: True, reactive=True)
    check(not res.spoken and res.reason.startswith("tekrar:") and res.matched == RG.clean(JAB_OLD)
          and abs(res.matched_at - t0) < 1.0, f"SayResult names what it resembled: {res}")
    RG.guard().clear()


def refusal_reaches_her_next_look_as_a_fact():
    SL.reset_for_tests()
    SL.install_for_tests(llm=lambda m: "", log_path=TMP / "j1.jsonl", kaynaklar={})
    said = time.time() - 360
    refused = SimpleNamespace(spoken=False, text=JAB_NEW, reason="tekrar: aynı açılış 'yücelikten gold'",
                              matched=JAB_OLD, matched_at=said)
    with patch("core.inner_monologue.say_own", lambda text, intent="kendi", **_k: refused), \
            patch.object(SL, "acilis_tamam", lambda: True):
        out = SL.yurut(SL.Karar("soyle", soz=JAB_NEW), _an())
    check(out["durum"] == "olmadi" and "Eray'a ulaşmadı" in out["neden"] and out["benzedigi"]["soz"].startswith("Yücelikten"),
          f"plain reason + the resembled line: {out}")
    az = SL._b_az_once(_an(t=time.time() + 30))
    check("Benzediği söz: «Yücelikten Gold 1'e inmişsin" in az and "dk önce söylemiştin" in az and "olmadı" in az,
          f"her next snapshot shows which line it was too like and how long ago: {az}")
    check("hiç söylenmedi" not in az, "no invented verdict")
    SL.reset_for_tests()


# ---------------------------------------------------------------- (b) a restart does not blank what she said / tried
def restart_keeps_guard_and_results():
    SL.reset_for_tests()
    RG.guard().clear()
    now = time.time()
    # the earlier run: her jab 16 min ago (chat tail), a refused repeat 9 min ago (journal)
    _gist([_rec("user", "Yücelik de idim işte.", now - 1100),
           _rec("assistant", "Yücelik de idim işte, ama bunu bir kanıtla söylemen lazım.", now - 1090, tur="cevap"),
           _rec("assistant", JAB_OLD, now - 960)])
    G.GIST_PATH = TMP / "gist.jsonl"
    G.PROC_START = now - 8   # this process started 8 s ago
    jp = TMP / "j2.jsonl"
    jp.write_text(json.dumps({
        "t": now - 540, "zaman": "x", "id": "a", "cagri": True, "kapi": "yeni",
        "karar": {"tur": "soyle", "neden": "n", "soz": JAB_NEW},
        "sonuc": {"durum": "olmadi", "neden": "söz Eray'a ulaşmadı: son söylediklerine fazla benziyordu (aynı açılış 'x')",
                  "benzedigi": {"soz": JAB_OLD, "at": now - 960}}}, ensure_ascii=False) + "\n", encoding="utf-8")
    SL.install_for_tests(llm=lambda m: "", log_path=jp, kaynaklar={})   # a new process: nothing in memory
    woken: list = []
    from tools import launch_guard
    try:
        launch_guard._QUIET[0] = False
        with patch.object(SL, "uyandir", lambda olay, *a, **k: woken.append(olay)), patch("core.memory_gist.mark_session"), \
                patch("core.self_knowledge.begin"), patch("core.lifecycle.register"):
            SL.acilis()
        check(woken == ["acilis"], f"an ordinary start still wakes her opening look: {woken}")
        # the same jab in other words (the 19:57 line) is recognised as already said, though this process never said it
        v = RG.guard().check("Yücelikten Gold 1'e düşmüşsün, yani yukarısı hâlâ sana kalmış sanki.")
        check(not v.ok and "açılış" in v.reason, f"after the restart the guard still knows her earlier line: {v}")
        check(RG.guard().check("Bugün çay mı içsek, kahve mi?").ok, "an unrelated line still passes")
        az = SL._b_az_once(_an(t=now))
        check("önceki açılışta" in az and "ulaşmadı" in az and "Benzediği söz" in az and "önceki açılışta)" in az,
              f"the earlier run's refusal is a fact in her snapshot, marked as earlier: {az}")
        # Eray's old words: from before this start, answered, nothing since
        ed = SL._b_eray_dedi(_an(t=now))
        check("bu açılıştan önce" in ed and "cevap verdin" in ed and "Yücelik de idim" in ed, f"age + answered tags: {ed}")
        check("bu açılıştan beri kayıtta sözü yok" in ed, f"nothing since this start is stated: {ed}")
        # an own result of this run goes after the earlier ones and the deque stays bounded
        refused = SimpleNamespace(spoken=True, text="Selam.", reason="")
        with patch("core.inner_monologue.say_own", lambda text, intent="kendi", **_k: refused), \
                patch.object(SL, "acilis_tamam", lambda: True), patch("core.mind.initiative.note_callout_unanswered"):
            SL.yurut(SL.Karar("soyle", soz="Selam."), _an(t=now + 5))
        rows = SL.son_sonuclar()
        check(len(rows) == 2 and rows[0].get("onceki") and not rows[1].get("onceki"), f"earlier first, this run after: {rows}")
    finally:
        launch_guard._QUIET[0] = False
        RG.guard().clear()
        SL.reset_for_tests()


def new_remarks_are_not_marked_old():
    now = time.time()
    G.PROC_START = now - 600
    _gist([_rec("user", "Bu yeni bir söz.", now - 120), _rec("user", "Bir de bu.", now - 60)])
    G.GIST_PATH = TMP / "gist.jsonl"
    ed = SL._b_eray_dedi(_an(t=now))
    check("bu açılıştan önce" not in ed and "cevap verdin" not in ed and "kayıtta sözü yok" not in ed,
          f"a remark made in this run is plain, no claim she answered when no answer is recorded: {ed}")


# ---------------------------------------------------------------- sibling: a crash-restart
def crash_restart_replays_nothing():
    """`quiet_start()` skips the opening look; the guard memory still comes back; no line is queued or spoken."""
    SL.reset_for_tests()
    RG.guard().clear()
    now = time.time()
    _gist([_rec("assistant", JAB_OLD, now - 900)])
    G.GIST_PATH = TMP / "gist.jsonl"
    G.PROC_START = now - 3
    SL.install_for_tests(llm=lambda m: "", log_path=TMP / "j3.jsonl", kaynaklar={})
    woken: list = []
    spoken: list = []
    from tools import launch_guard
    try:
        launch_guard._QUIET[0] = True
        with patch.object(SL, "uyandir", lambda olay, *a, **k: woken.append(olay)), patch("core.memory_gist.mark_session"), \
                patch("core.self_knowledge.begin"), patch("core.lifecycle.register"), \
                patch("core.inner_monologue.say_own", lambda *a, **k: spoken.append(a)):
            SL.acilis()
        check(woken == [] and spoken == [] and not list(SL._S["kuyruk"]), f"nothing woken / spoken / queued: {woken} {spoken}")
        check(not RG.guard().check(JAB_OLD).ok, "but the guard remembers the line she said before the crash")
    finally:
        launch_guard._QUIET[0] = False
        RG.guard().clear()
        SL.reset_for_tests()


def seed_is_idempotent_and_ordered():
    g = RG.RepeatGuard()
    t0 = time.time()
    g.remember("Bu süreçte söylediğim bir şey burada.", "chat")
    n1 = g.seed([(t0 - 50, "Birinci eski cümle burada.", "x"), (t0 - 100, "İkinci eski cümle başka.", "x")])
    n2 = g.seed([(t0 - 50, "Birinci eski cümle burada.", "x")])
    check(n1 == 2 and n2 == 0, f"added once: {n1} {n2}")
    check(g.recent() == ["İkinci eski cümle başka.", "Birinci eski cümle burada.", "Bu süreçte söylediğim bir şey burada."],
          f"older lines go first, this process's after: {g.recent()}")


def instructions_name_the_facts():
    check("bu açılıştan önce" in SL.TALIMAT and "ulaşmadıysa" in SL.TALIMAT, "the loop's instructions mention the new facts")


def main() -> int:
    for fn in (guard_names_the_line_and_its_time, voice_gate_passes_the_match_on, refusal_reaches_her_next_look_as_a_fact,
               restart_keeps_guard_and_results, new_remarks_are_not_marked_old, crash_restart_replays_nothing,
               seed_is_idempotent_and_ordered, instructions_name_the_facts):
        fn()
    print(f"stale_line_restart_test: {PASS} checks OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
