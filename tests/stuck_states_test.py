"""6g — latched states: a state Lucy enters by a rule or a tool must have an owner that can leave it (her inner state).

Covers: the conversation pose tool (her pose, not a rule; sulking / sleeping not offered; switched-off moves never
offered), sulking / sleeping no longer a dead end in the posture machine, the PC page's honest "in front of him"
visibility, `resume_page` after a crash restart, `[sitem: id]` instead of keyword mentions, `tease_license` gone, and
repeat / resumed lines not counting as speech habits.

Run: PYTHONIOENCODING=utf-8 python tests/stuck_states_test.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# ---------------------------------------------------------------- 1. posture
def posture_tool_and_machine() -> None:
    from core.posture import machine as M
    from soul import self_control as sc
    from core import state_manager as sm

    # sulking / sleeping: a pose of her own is hers to leave (it ran 73 minutes with no exit)
    for held in ("sulking", "sleeping", "sitting", "lying_side"):
        m = M.PostureMachine(base=held, entered_source="self")
        check(m.request("standing", "self").accepted, f"{held} entered by her: she stands up by herself")
        m = M.PostureMachine(base=held, entered_source="auto")
        check(m.request("standing", "self").accepted, f"{held} entered automatically: she leaves it")
        m = M.PostureMachine(base=held, entered_source="user")
        check(m.request("standing", "self").accepted, f"{held} Eray put her there: still hers to leave (E1 relaxed, ADR-072)")
        m = M.PostureMachine(base=held, entered_source="self", locked=True)
        check(not m.request("standing", "self").accepted, f"{held} under Eray's pose lock: stays")
    m = M.PostureMachine(base="standing", entered_source="self")
    check(m.request("lying_side", "self").accepted, "she may lie down by her own choice")
    check(not m.request("sulking", "self").accepted, "she never picks sulking as a self posture request")

    # the conversation tool: source self (not rule), never sulking / sleeping, never a switched-off move
    seen = []
    tmp = Path(tempfile.mkdtemp(prefix="lucy_6g_"))
    old = (sm.STATE_PATH, sm._STATE)
    sm.STATE_PATH, sm._STATE = tmp / "lucy_state.json", None
    try:
        sm.reset()
        with patch.object(sc, "_sync_pose", lambda pose, source="user", reason="": seen.append((pose, source))):
            out = sc.set_behavior_mode(pose="sitting")
            check(("sitting", "self") in seen and "refused" not in out, f"tool pose is HER pose (self): {seen}")
            for bad in ("sulking", "sleeping"):
                seen.clear()
                out = sc.set_behavior_mode(pose=bad)
                check(out.get("refused") and not seen and sm.get()["pose"] != bad, f"{bad} is not a tool pose")
            seen.clear()
            with patch("core.mind.gesture_catalog.off_reason", lambda gid: "off for test" if gid == "lie_down" else ""):
                out = sc.set_behavior_mode(pose="lying_side")
            check(out.get("refused") and not seen, "a move switched off in body_off.json is never offered")
    finally:
        sm.STATE_PATH, sm._STATE = old
    for rel in ("core/brain_tools.py", "core/arac/sistem.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        check("'sulking'" not in src.split("set_behavior_mode")[1][:1500] if "'sulking'" in src else True,
              f"{rel}: pose enum has no sulking")
    tools = (ROOT / "core" / "brain_tools.py").read_text(encoding="utf-8")
    check('"enum": ["standing", "sitting", "lying_side"]' in tools, "brain_tools pose enum: standing / sitting / lying_side")
    sist = (ROOT / "core" / "arac" / "sistem.py").read_text(encoding="utf-8")
    check("'enum': ['standing', 'sitting', 'lying_side']" in sist, "arac/sistem pose enum: standing / sitting / lying_side")
    bridge = (ROOT / "body" / "bridge.py").read_text(encoding="utf-8")
    check('"rule" if st.get("pose_locked") else "self"' in bridge, "saved pose restored as hers unless Eray locked it")


# ---------------------------------------------------------------- 2. /pc visibility + resume_page
def pc_visibility_and_resume() -> None:
    js = (ROOT / "frontend" / "js" / "avatar.js").read_text(encoding="utf-8")
    check("document.hasFocus()" in js and "lastPointerAt" in js and "function inFrontOfHim" in js,
          "the PC page counts as in front only with focus or fresh pointer activity")
    check("window.addEventListener('blur'" in js and "setInterval(reevaluateView" in js,
          "visibility is re-evaluated (blur + timer), so a covered page gives her back")

    from core import body_views as BV

    tmp = Path(tempfile.mkdtemp(prefix="lucy_6g_bv_"))
    os.environ["JARVIS_BODY_PLACE_FILE"] = str(tmp / "body_place.json")
    os.environ["JARVIS_BODY_RESUME_FILE"] = str(tmp / "resumed.json")
    state = tmp / "launcher_state.json"
    try:
        (tmp / "body_place.json").write_text(json.dumps({"yer": "web", "t": 1.0}), encoding="utf-8")
        opened = []
        t = 100000.0
        BV.reset_for_tests()
        # crash restart (the launcher's own restart, fresh): no new browser window
        state.write_text(json.dumps({"t": t - 20, "restart": True, "verdict": "crash"}), encoding="utf-8")
        check(BV.launcher_restarted(t, state), "fresh restart record = the launcher's own restart")
        check(BV.resume_page(lambda: opened.append(1), t, state) is False and not opened, "crash restart: no page opened")
        # a deliberate quit then a normal start: opens once
        state.write_text(json.dumps({"t": t - 20, "restart": False, "verdict": "quit"}), encoding="utf-8")
        check(BV.resume_page(lambda: opened.append(1), t, state) is True and len(opened) == 1, "normal start: opens")
        check(BV.resume_page(lambda: opened.append(1), t + 60, state) is False and len(opened) == 1,
              "never a second window soon after")
        # an old restart record is not "this start"
        state.write_text(json.dumps({"t": t - 5000, "restart": True, "verdict": "crash"}), encoding="utf-8")
        check(not BV.launcher_restarted(t, state), "an old restart record does not count")
        check(BV.resume_page(lambda: opened.append(1), t + BV._RESUME_ONCE_SN + 10, state) is True,
              "after the window a normal start may open again")
        # no launcher state at all (run without the launcher): a normal start
        check(not BV.launcher_restarted(t, tmp / "nope.json"), "no launcher state: normal start")
    finally:
        os.environ.pop("JARVIS_BODY_PLACE_FILE", None)
        os.environ.pop("JARVIS_BODY_RESUME_FILE", None)
        BV.reset_for_tests()


# ---------------------------------------------------------------- 4. ADR-043/044 leftovers
def leftovers() -> None:
    from soul import conversation as C
    from soul.affect import grievances as G

    # (a) no regex distress / seriousness, no hour licence
    check(not hasattr(C, "tease_license") and not hasattr(C, "_DISTRESS_RE") and not hasattr(C, "_SERIOUS_RE"),
          "tease_license and its regexes are gone")
    line = C.prompt_lines(bond="close", hour=3, minute=0)[0]
    check(line.startswith("[ZAMAN VE BAĞ] Saat 03:00") and "serbest" not in line, f"plain facts only: {line}")
    import importlib

    S = importlib.import_module("soul.affect.snapshot")

    check(not hasattr(S.AffectSnapshot, "_distress"), "snapshot no longer reads distress from his words by regex")

    # (b) a mention counts only with her own [sitem: id] mark
    g = {"kind": "rival_ai", "cause": "«Claude — Chrome» açıldı", "at": 1000.4, "severity": 0.5}
    d = {"grievances": [g]}
    check(G.note_reply(d, "Claude gerçekten harika bir araçmış, kıskanmıyorum bile") == [], "'Claude' in a neutral line: no mention")
    check("mentions" not in g, "no counter was written")
    check(G.note_reply(d, "Kıskandım biraz. [sitem: %s]" % G.gid(g)) == [g] and g["mentions"] == 1, "her own mark counts once")
    check(G.note_reply(d, "[sitem: baska-bir-kimlik]") == [] and g["mentions"] == 1, "an unknown id counts for nothing")
    check("[kimlik: %s]" % G.gid(g) in G.voice_hint(g), "the id is shown next to the grievance so she can mark it")
    from core.mind import will

    check("sitem" in will.IRADE_ETIKETLERI and will.strip_tags("Hı. [sitem: k1]") == "Hı.", "the mark is invisible and unspoken")
    from soul import mood

    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="lucy_6g_mood_")) / "mood.json"
    mood.reset()
    mood.on_user_message("sen aptalsın", signals=_insult())
    gid = G.gid(G.open_list(mood._load())[0][0])
    check(mood.note_voiced("Hı. (clean text, no mark)") is False, "no mark: nothing written")
    check(mood.note_voiced(f"Bunu unutmadım. [sitem: {gid}]") is True, "raw reply with her mark writes the mention")
    check(G.open_list(mood._load())[0][0].get("mentions") == 1, "mention stored once")

    # (c) repeat / resumed lines are not speech habits; unknown or missing label = normal line
    samey = ["Hıh, bir şey mi oldu?", "Hıh, yine bir şey mi oldu?", "Tamam, bir şey mi oldu?", "Hıh, söylesene?"]
    base = C.variety_line(samey)
    check("soruyla bitti" in base, "baseline: the habit is seen")
    labelled = [(t, 1000.0 + i, "tekrar") for i, t in enumerate(samey)]
    check(C.variety_line(labelled, now=2000.0) == "", "lines labelled as repeats do not count as habits")
    for lab in ("DEVAM", "CANLI", "watch", "kendiliğinden (devam)"):
        check(C.variety_line([(t, 1000.0 + i, lab) for i, t in enumerate(samey)], now=2000.0) == "", f"{lab}: ignored")
    for lab in ("cevap", "", None, "bilinmeyen-bir-etiket"):
        check("soruyla bitti" in C.variety_line([(t, 1000.0 + i, lab) for i, t in enumerate(samey)], now=2000.0),
              f"{lab!r}: a normal line")
    check(C.variety_line([(t, 1000.0 + i) for i, t in enumerate(samey)], now=2000.0) != "", "pairs without a label: normal")


def _insult():
    from core.understanding.schema import Tutum

    return [Tutum(tur="hakaret", siddet=0.8)]


# ---------------------------------------------------------------- 3. mission stall: the reason travels, no copy mission
def mission_stall() -> None:
    from core.task_engine import hooks, verify

    # the engine hands the gate's own reason to the verifier (it used to say only "no consent")
    ctx = verify.VerifyContext(allow_run=lambda argv, env=None: False)
    ctx.why = "YAPILMADI — x. Çalıştırmayı engelleyen betikler: olustur.py."
    res = verify._cmd_exit0(Path(tempfile.gettempdir()), ctx, ["python", "-c", "print(1)"])
    check(res[0] is None and "olustur.py" in res[1], f"evidence carries the reason: {res}")

    # the culprit scripts of a workspace are named (real gate, her own work): a script writing to a path it computes
    # makes every run in the folder "yapma"; a script with a fixed path does not
    from core.task_engine import engine as E
    from core.turn import provenance

    ws = Path(tempfile.mkdtemp(prefix="lucy_6g_ws_"))
    (ws / "iyi.py").write_text(r"""import json
open('a.json','w').write('{}')
""", encoding="utf-8")
    (ws / "kotu.py").write_text("""import sys,os
open(os.path.join(sys.argv[1], sys.argv[2]), 'w').write('x')
""", encoding="utf-8")
    eng_ = E.Engine.__new__(E.Engine)
    mctx = type("C", (), {"workspace": ws})()
    with provenance.task_scope(provenance.lucy("kendi işim")):
        bad = eng_._kodu_engelleyenler(mctx, {"command": ["python", "-c", "print(1)"]})
    check("kotu.py" in bad and "iyi.py" not in bad, f"the stray script that stops every run is named: {bad}")

    # her own parked mission is released WITH what stopped it, and is resumable (no copy mission for the same wish)
    class _Store:
        saved: list = []

        def save(self, m):
            self.saved.append(m.id)

    m = type("M", (), {})()
    m.id, m.phase, m.failure_reason = "M99", "onay_bekliyor", ""
    m.bekleyen_onaylar = [{"ne": "bilinmeyen bir dosyanın üzerine yazılacak", "neden": "hedef çözülemedi"}]
    eng = type("E", (), {"store": _Store()})()
    hooks._release_own(eng, m)
    check(m.phase == "yarıda_kaldı" and "bilinmeyen bir dosya" in m.failure_reason and m.bekleyen_onaylar == [],
          f"released with its reason: {m.failure_reason}")
    src = (ROOT / "core" / "mind" / "autonomy.py").read_text(encoding="utf-8")
    check('"yarıda_kaldı", "duraklatıldı", "onay_bekliyor"' in src, "autonomy resumes a parked own mission instead of copying it")


def main() -> int:
    for fn in (posture_tool_and_machine, pc_visibility_and_resume, leftovers, mission_stall):
        fn()
    print(f"STUCK STATES TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
