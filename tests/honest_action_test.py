"""6c honesty: a body move is "done" only when the body took it (`jarvis_bridge.send_action` result), a refusal is
journalled as NOT done + reason in the ActionLedger (her snapshot says so), and no memory of her own says she did it.

No keyword/regex decisions (ADR-043), no counters or caps (ADR-044).
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

import jarvis_bridge as JB  # noqa: E402
from core import posture  # noqa: E402
from core.mind import action_ledger as L, gesture as G, gesture_catalog as GC, initiative as I  # noqa: E402
from tests.fixtures import gesture_catalog_fixture as GCF  # noqa: E402

GCF.install()
PASS = 0
T0 = 1_000_000.0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Loop:
    def is_running(self):
        return True


def _fresh():
    L.reset()
    G.reset_for_tests("honest")
    I.reset_for_tests()
    posture.reset_machine()
    posture.register_applier(None)


def _with_body(sent):
    """A body that takes everything (a running loop + a broadcast that records the payload)."""
    async def _bc(payload):
        sent.append(payload)

    def _run(coro, loop):
        coro.close()
        sent.append("queued")
    return (patch.object(JB, "broadcast", _bc), patch.object(JB, "_loop", _Loop()),
            patch("asyncio.run_coroutine_threadsafe", _run))


def accepted_move_is_pending_not_done():
    _fresh()
    sent = []
    p1, p2, p3 = _with_body(sent)
    with p1, p2, p3:
        r = JB.send_action("wave", {}, source="auto")
    check(bool(r) and r.ok and r.reason == "", f"the body took it: {r!r}")
    check(L.snapshot()["pending"] == ["wave"] and not L.snapshot()["done"], "taken = pending, done only on action_done")
    check(not L.recent_failures(), "no failure written for an accepted move")


def no_body_connection_is_refused():
    _fresh()
    with patch.object(JB, "_loop", None):
        r = JB.send_action("wave", {}, source="auto")
    check(not r and "beden bağlantısı yok" in r.reason, f"nothing left the process -> falsy + reason: {r!r}")
    check(L.snapshot()["pending"] == [], "a refused move is never pending")
    f = L.recent_failures()
    check(len(f) == 1 and f[0]["id"] == "wave" and "bağlantı" in f[0]["reason"], f"journalled as not done: {f}")


def off_move_refused_for_her_not_for_eray():
    _fresh()
    sent = []
    p1, p2, p3 = _with_body(sent)
    with p1, p2, p3, patch.object(GC, "off_reason", lambda g: "ayak kayıyor" if g == "cartwheel" else ""):
        mine = JB.send_action("cartwheel", {}, source="auto")
        eray = JB.send_action("cartwheel", {}, source="user")
    check(not mine and "kapalı" in mine.reason and "ayak kayıyor" in mine.reason, f"her pick refused: {mine!r}")
    check(bool(eray), "Eray's own command still plays it")
    check(L.recent_failures() and L.recent_failures()[0]["id"] == "cartwheel", "the refusal is in the journal")
    check(not JB.send_action("", {}, source="auto"), "no action name -> not done")


def sit_on_window_without_window_is_refused():
    _fresh()
    with patch.object(JB, "_window_controller", None):
        r = JB.send_action("sit_on_window", {}, source="user")
    check(not r and "masaüstü penceresi yok" in r.reason, f"no desktop window: {r!r}")
    check(L.snapshot()["pending"] == [] and L.recent_failures(), "pending dropped, failure recorded")
    with patch.object(JB, "_window_controller", lambda cmd: {"ok": True}):
        r2 = JB.send_action("sit_on_window", {}, source="user")
    check(bool(r2) and L.snapshot()["pending"] == ["sit_on_window"], "a taken sit is pending until the shell confirms")


def posture_refusal_is_not_success():
    # No shell registered: the decision is made here and returned.
    _fresh()
    posture.request("ledge_sitting", "physical", "test")
    r = JB.send_action("sit", {}, source="auto")   # she sits on a ledge; an auto "sit" is refused (kenarda)
    check(not r and "duruş reddetti" in r.reason, f"posture authority said no: {r!r}")
    check(L.recent_failures() and L.recent_failures()[0]["id"] == "sit", "refusal journalled")
    # A shell is registered: the request is queued (request() -> None) and the same side-effect-free decision tells.
    _fresh()
    queued = []
    posture.register_applier(lambda cmd: queued.append(cmd))
    posture.get_machine().request("ledge_sitting", "physical", "test")
    r = JB.send_action("sit", {}, source="auto")
    check(len(queued) == 1 and not r and "duruş reddetti" in r.reason, f"queued but refused by the decision: {r!r} {queued}")
    ok = JB.send_action("lie_down", {}, source="user")
    check(bool(ok), "a user request the posture accepts is taken")
    posture.register_applier(None)


def refused_gesture_leaves_no_memory():
    # `_embody` (feeling -> gesture): the body refuses -> the body memory does not say she did it.
    _fresh()
    with patch.object(G, "react", lambda kind, now=None: (G.note_played("nod", T0), "nod")[1]), \
            patch.object(JB, "send_action", return_value=JB.ActionResult(False, "beden bağlantısı yok")), \
            patch("core.emotion_sync.push", lambda **k: None):
        G._embody("küstü")
    check(G.recent_body_line(T0 + 1) == "", f"refused -> no 'you did' line: {G.recent_body_line(T0 + 1)!r}")
    check(G.recent_motion(T0 + 1) < 0.01, "refused -> no motion trace either")
    with patch.object(G, "react", lambda kind, now=None: (G.note_played("nod", T0), "nod")[1]), \
            patch.object(JB, "send_action", return_value=JB.ActionResult(True)), \
            patch("core.emotion_sync.push", lambda **k: None):
        G._embody("küstü")
    check("başını sallayarak" in G.recent_body_line(T0 + 1), "accepted -> she remembers it")
    # not_played takes back only the newest entry of that clip and never goes negative
    _fresh()
    G.note_played("wave", T0)
    G.note_played("nod", T0 + 1)
    G.note_played("wave", T0 + 2)
    G.not_played("wave")
    check([g for g, _ in G._state["log"]] == ["wave", "nod"] and G._state["last"] == "nod", f"{G._state['log']}")
    G.not_played("never_played")
    check(len(G._state["log"]) == 2, "an unknown clip changes nothing")


def conversation_pick_refused_leaves_no_memory():
    import threading
    from core.turn import speech

    _fresh()
    box = {"ev": threading.Event(), "anlam": None}
    box["ev"].set()
    with patch.object(JB, "send_action", return_value=JB.ActionResult(False, "x")), \
            patch.object(JB, "set_emotion", lambda *a, **k: None), \
            patch.object(G, "choose", lambda *a, **k: (G.note_played("wave"), ("wave", "yerinde"))[1]):
        w = speech._wrap_directives(lambda s: None, requested=speech.requested_body(box))
        w("Selam! [anim: el salla]")
    check(not any(g == "wave" for g, _ in G._state["log"]), "a reply's refused gesture is not remembered as done")


def play_gesture_reports_the_refusal():
    # The performer `dialog_loop._jest` returns the bridge's bool: refused -> (False, ...), urge not spent as "spoke",
    # no gesture memory.
    _fresh()
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    i = src.index("def _jest(g):")
    check("return bool(_jb_jest.send_action(" in src[i:i + 700] and "return True" not in src[i:i + 700],
          "_jest returns what the body said, not a constant True")
    calls = []

    def _jest(g):
        calls.append(g)
        return bool(JB.send_action(str(g), {}, source="auto"))
    I.register(jest=_jest)
    with patch.object(JB, "_loop", None):
        ok, why = I.play_gesture("wave", now=T0)
    check(not ok and "oynatmadı" in why and calls == ["wave"], f"refused: {ok} {why}")
    check(G.recent_body_line(T0 + 1) == "", "no memory of a gesture she did not make")
    check(L.recent_failures() and "bağlantı" in L.recent_failures()[0]["reason"], "the reason is in the ledger")
    sent = []
    p1, p2, p3 = _with_body(sent)
    with p1, p2, p3:
        ok, why = I.play_gesture("wave", now=T0 + 5)
    check(ok and "elini kaldırıp salladın" in G.recent_body_line(T0 + 6), f"accepted: {ok} {why}")


def snapshot_tells_her_she_did_not():
    from core.nervous_system import consciousness as C

    _fresh()
    L.refused("wave", "beden bağlantısı yok")
    src = (ROOT / "core" / "nervous_system" / "consciousness.py").read_text(encoding="utf-8")
    check("actions.recent_failures" in src and "yaptım DEME" in src, "her snapshot already carries ledger failures")
    check(C is not None and L.recent_failures()[0]["reason"] == "beden bağlantısı yok", "the failure is there to read")
    # refused() never touches an older pending item of the same id
    _fresh()
    L.pending("wave")
    L.refused("wave", "x")
    check(L.snapshot()["pending"] == ["wave"], "refused() leaves pending alone")


def main():
    accepted_move_is_pending_not_done()
    no_body_connection_is_refused()
    off_move_refused_for_her_not_for_eray()
    sit_on_window_without_window_is_refused()
    posture_refusal_is_not_success()
    refused_gesture_leaves_no_memory()
    conversation_pick_refused_leaves_no_memory()
    play_gesture_reports_the_refusal()
    snapshot_tells_her_she_did_not()
    print(f"HONEST ACTION TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
