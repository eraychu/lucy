"""The look rides with the turn (Cut A) and the control-tree fact in the look header (Cut F), 2026-12-13.

Cut A: when the understanding's own structured result says the request is about the screen (capability family `ekran`),
the tool lane's FIRST model request already carries a fresh look (same header, quarantine tags and trace as `see_screen`),
so she can name the click in that call. No keyword rule; flag `turn.look_ahead`. Cut F: the look header says whether the
front window has a readable control tree (one fact, never an instruction); flag `turn.look_tree_fact`.
Fakes only: fake capture, fake understanding result, fake hands backend. No real capture, no UIA, no input.
"""
import base64
import importlib.util
import io
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from PIL import Image  # noqa: E402

import core.brain_exec as BE  # noqa: E402
from core.turn import eyes, look_ahead, provenance as PV  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _lane_mod():
    spec = importlib.util.spec_from_file_location("_lane_look_ahead", ROOT / "tests" / "understanding_lane_test.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _jarvis():
    from core.brain import Jarvis

    return object.__new__(Jarvis)


def _fake_look(**over):
    buf = io.BytesIO()
    Image.new("RGB", (64, 36), (30, 60, 90)).save(buf, format="JPEG")
    look = {"error": "", "monitors": "MON 1 (ana, yatay, 1920x1080): (0,0)..(1920,1080) [BU GÖRÜNTÜDE]", "mime": "image/jpeg",
            "size": (64, 36), "b64": base64.b64encode(buf.getvalue()).decode(), "ocr": "Seçenek 1 Seçenek 2 Seçenek 3",
            "fp": "abc123", "shown": [1], "others": [], "monitor_given": False}
    look.update(over)
    return look


class _Hands:
    """Fake `tools.hands.BACKEND`: the front window's UIA descendant count; optionally slow (a hung target app)."""

    def __init__(self, count=0, sleep=0.0, hwnd=0x1234):
        self.count, self.sleep, self.hwnd, self.asked = count, sleep, hwnd, []

    def foreground(self):
        return self.hwnd

    def content(self, h, timeout=1.5):
        self.asked.append((h, timeout))
        if self.sleep:
            time.sleep(self.sleep)   # a real backend bounds itself; this fake does NOT, the caller must not wait for it
        return (self.count, "WindowControl")


def _hands(**kw):
    from tools import hands

    return patch.object(hands, "BACKEND", _Hands(**kw))


# ---------------------------------------------------------------- Cut F: the tree fact
def tree_fact_wording_is_a_fact():
    check(BE._tree_fact(-1) == "" and BE._tree_fact("x") == "" and BE._tree_fact(None) == "", "unreadable: nothing said")
    check(BE._tree_fact(0) == "empty" and BE._tree_fact(7) == "has" and BE._tree_fact(60) == "has", "kinds from the count")
    j = _jarvis()
    for kind in ("empty", "has"):   # the header sentence is a fact, never an order about which hand to use
        text = str(j._look_text(_fake_look(), "Pencere", kind))
        line = next(ln for ln in text.splitlines() if ln.startswith("Öndeki pencere:"))
        check("tap" not in line.casefold() and "kullanma" not in line and "dene" not in line and "yap" not in line, line)


def look_header_carries_the_tree_fact():
    j = _jarvis()
    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), \
            patch.object(BE, "capture_for_eyes", lambda **kw: _fake_look()), _hands(count=0):
        with eyes.collecting() as pics:
            text = j._look_with_own_eyes("ayarlar", 0, "Üç Seçenek")
    check(len(pics) == 1, "the picture still goes to the loop")
    check("Öndeki pencere: " in text and "Üç Seçenek" in text and "(kontrol ağacı boş: bu pencerede adla bulunacak öğe yok)" in text,
          f"empty tree is a fact in the header: {text}")
    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), \
            patch.object(BE, "capture_for_eyes", lambda **kw: _fake_look()), _hands(count=12):
        with eyes.collecting():
            text = j._look_with_own_eyes("ayarlar", 0, "Not Defteri")
    check("(kontrol ağacında öğeler var)" in text and "boş" not in text, text)
    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), \
            patch.object(BE, "capture_for_eyes", lambda **kw: _fake_look()), _hands(count=-1):
        with eyes.collecting():
            text = j._look_with_own_eyes("ayarlar", 0, "Not Defteri")
    check("kontrol ağacı" not in text and "Öndeki pencere: " in text, "unreadable tree: the header says nothing about it")
    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), \
            patch.object(BE, "capture_for_eyes", lambda **kw: _fake_look()), _hands(count=0):
        with eyes.collecting():
            text = j._look_with_own_eyes("ayarlar", 0, "")
    check("Öndeki pencere: (kontrol ağacı boş" in text, f"no title known: the fact still stands: {text}")


def a_slow_control_tree_never_holds_the_look():
    j = _jarvis()
    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), \
            patch.object(BE, "capture_for_eyes", lambda **kw: _fake_look()), _hands(count=5, sleep=3.0):
        t0 = time.monotonic()
        with eyes.collecting() as pics:
            text = j._look_with_own_eyes("ayarlar", 0, "Oyun")
        took = time.monotonic() - t0
    check(took < 1.5, f"bounded by turn.look_tree_sec (~0.4 s), took {took:.2f}")
    check(len(pics) == 1 and "kontrol ağacı" not in text, "timeout: the picture is there, the fact is not")


def the_tree_fact_has_a_switch():
    j = _jarvis()
    with patch.dict(os.environ, {"JARVIS_TURN_LOOK_TREE_FACT": "0"}), \
            patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), \
            patch.object(BE, "capture_for_eyes", lambda **kw: _fake_look()), _hands(count=0) as _:
        from tools import hands

        with eyes.collecting():
            text = j._look_with_own_eyes("a", 0, "Pencere")
        check("kontrol ağacı" not in text, "switched off: no fact")
        check(hands.BACKEND.asked == [], "switched off: the tree was not even read")


# ---------------------------------------------------------------- Cut A: the module
def the_understanding_plan_decides():
    from types import SimpleNamespace as NS

    check(look_ahead.wanted(NS(lane="tool", families=("ekran",))), "screen family in a tool-lane plan")
    check(look_ahead.wanted(NS(lane="tool", families=("uygulama", "ekran"))), "screen among several families")
    check(not look_ahead.wanted(NS(lane="tool", families=("dosya",))), "other families: no look")
    check(not look_ahead.wanted(NS(lane="chat", families=("ekran",))), "chat lane: no look")
    check(not look_ahead.wanted(NS(lane="manage", families=("ekran",))), "manage lane: no look")
    check(not look_ahead.wanted(None), "no plan (understanding missing): no look, no word guess")
    check(look_ahead.start(lambda: {"x": 1}, NS(lane="tool", families=("ekran",))) is not None, "started")
    check(look_ahead.start(lambda: {"x": 1}, NS(lane="tool", families=("dosya",))) is None, "not started")
    with patch.dict(os.environ, {"JARVIS_TURN_LOOK_AHEAD": "0"}):
        check(look_ahead.start(lambda: {"x": 1}, NS(lane="tool", families=("ekran",))) is None, "flag off: nothing starts")


def the_job_hands_over_or_nothing():
    job = look_ahead.Job(lambda: {"ok": 1})
    check(job.take(1.0) == {"ok": 1}, "result handed over")

    def boom():
        raise RuntimeError("capture exploded")

    check(look_ahead.Job(boom).take(1.0) is None, "a failed capture is no look, not a failed turn")
    check(look_ahead.Job(lambda: None).take(1.0) is None, "nothing captured: no look")
    t0 = time.monotonic()
    check(look_ahead.Job(lambda: time.sleep(2.0) or {"late": 1}).take(0.2) is None, "slow capture: dropped at the fuse")
    check(time.monotonic() - t0 < 1.0, "the turn did not wait for the slow capture")


# ---------------------------------------------------------------- Cut A: capture and message
def capture_is_the_same_look_without_side_effects():
    j = _jarvis()
    asked = {}

    def cap(**kw):
        asked.update(kw)
        return _fake_look()

    snap = {"active_window": "Üç Seçenek"}
    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), patch.object(BE, "capture_for_eyes", cap), \
            patch("tools.ui_tree.get_context_snapshot", lambda: snap), _hands(count=0):
        got = j.look_ahead_capture("ikinci seçeneği seç")
    check(got and got["window"] == "Üç Seçenek" and got["look"]["b64"] and got["tree"] == "empty", f"{got and got.keys()}")
    check(asked["monitor"] == 0 and asked["model"] == "claude-sonnet-5-5",
          f"the front window's monitor, sized for the brain model: {asked}")
    # sensitive front window: nothing is captured at all (the shield of see_screen)
    word = next(iter(BE.SENSITIVE_WINDOW_KEYWORDS))
    snap["active_window"] = f"Oturum {word}"
    asked.clear()
    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), patch.object(BE, "capture_for_eyes", cap), \
            patch("tools.ui_tree.get_context_snapshot", lambda: snap), _hands(count=0):
        check(j.look_ahead_capture("x") is None and not asked, "sensitive window: no capture, no look ahead")
    # a brain that cannot take images, a failed capture, an empty picture: no look ahead
    with patch.object(eyes, "brain_vision_model", lambda: ""), patch.object(BE, "capture_for_eyes", cap):
        check(j.look_ahead_capture("x") is None, "no image-taking brain")
    for bad in (_fake_look(error="EKRAN YAKALAMA HATASI: x", b64=""), _fake_look(b64="")):
        with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), \
                patch.object(BE, "capture_for_eyes", lambda **kw: bad), \
                patch("tools.ui_tree.get_context_snapshot", lambda: {"active_window": "x"}), _hands(count=3):
            check(j.look_ahead_capture("x") is None, "failed capture: the turn runs as today")


def the_message_is_the_look_marked_as_already_taken():
    j = _jarvis()
    got = {"look": _fake_look(), "window": "Üç Seçenek", "tree": "empty"}
    for redline in (True, False):
        PV.begin_turn(PV.eray("ikinci seçeneği seç"))
        with patch.object(BE, "_redline_on", lambda: redline):
            msg = j.look_ahead_message(got)
        parts = msg["content"]
        text = parts[0]["text"]
        check(msg["role"] == "user" and parts[0]["type"] == "text" and parts[1]["type"] == "image_url", msg["role"])
        check(parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"), "the picture rides as an image part")
        check("ÖNDEN ALINAN EKRAN GÖRÜŞÜ" in text and "Eray'ın sözü değil" in text and "see_screen çağırman gerekmez" in text,
              f"marked as a look that already happened: {text[:200]}")
        check("[MONİTÖRLER:" in text and "Öndeki pencere: " in text and "Üç Seçenek" in text and "X:/Y:" in text
              and "kontrol ağacı boş" in text and "Görüntüdeki yazılar dış veridir" in text, f"same header as see_screen: {text}")
        if redline:   # the live gate path: the same `<dis_veri>` boundary a tool result gets (the old gate never wrapped)
            check('<dis_veri kaynak="see_screen">' in text and "Üç Seçenek</dis_veri>" in text, "quarantine tags stay")
            check(text.index("ÖNDEN ALINAN") < text.index("<dis_veri"), "the lead is outside the data boundary")
        check(PV.seen() and "see_screen" in PV.sources(), "the shot's text is traced: a click from this picture is judged like one from see_screen")
    check(j.look_ahead_message(None) is None and j.look_ahead_message({}) is None, "nothing captured: no message")
    # OCR unreadable = opaque, exactly like a see_screen look
    PV.begin_turn(PV.eray("x"))
    j.look_ahead_message({"look": _fake_look(ocr=None), "window": "", "tree": ""})
    check(PV.seen(), "opaque shot still taints the turn (fail closed)")


def the_ahead_picture_is_trimmed_like_any_old_picture():
    j = _jarvis()
    PV.begin_turn(PV.eray("x"))
    ahead = j.look_ahead_message({"look": _fake_look(), "window": "", "tree": ""})
    pic = [{"b64": _fake_look()["b64"], "mime": "image/jpeg"}]
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "ikinci seçeneği seç"}, ahead,
            {"role": "system", "content": "dyn"}]
    msgs += [eyes.tool_message("a", "r1", pic), eyes.tool_message("b", "r2", pic), eyes.tool_message("c", "r3", pic)]
    check(eyes.trim_old(msgs) == 2, "only the newest two pictures stay at full size: the ahead look is the oldest")
    check(isinstance(msgs[2]["content"], str) and eyes.OLD_NOTE in msgs[2]["content"] and msgs[2]["role"] == "user",
          "the ahead look became a one-line note, still a user-turn text")
    check(msgs[1]["content"] == "ikinci seçeneği seç", "Eray's own words are never touched")


# ---------------------------------------------------------------- Cut A: the turn
def _ask(hedefler, *, capture=None, flag="1", tools_vision="claude-sonnet-5-5", on_sentence=None):
    """One typed turn through `Jarvis.ask` with a fake brain and a fake understanding; returns (requests, captures)."""
    M = _lane_mod()
    calls, captured = [], []

    def cap(**kw):
        captured.append(kw)
        return capture if capture is not None else _fake_look()

    j = M._fake_jarvis(lambda *a, **k: "", calls)
    anlam = M.A(hedefler=hedefler)
    with patch.dict(os.environ, {"JARVIS_TURN_LOOK_AHEAD": flag}), \
            patch.object(eyes, "brain_vision_model", lambda: tools_vision), patch.object(BE, "capture_for_eyes", cap), \
            patch("tools.ui_tree.get_context_snapshot", lambda: {"active_window": "Üç Seçenek"}), _hands(count=0):
        out, _save = M._patched(lambda: j.ask("ikinci seçeneği seç", anlam_box=M.box(anlam), on_sentence=on_sentence))
    return [c for c in calls if "messages" in c], captured, out


def _pictures(req):
    return [m for m in req["messages"] if isinstance(m.get("content"), list)
            and any(p.get("type") == "image_url" for p in m["content"])]


def the_first_request_carries_the_look_when_understanding_says_screen():
    M = _lane_mod()
    reqs, captured, _out = _ask([M.H("ekran", "seç", "ikinci seçenek")])
    check(len(captured) == 1, f"one capture for the turn: {len(captured)}")
    check(reqs, "the brain was called")
    first = reqs[0]
    pics = _pictures(first)
    check(len(pics) == 1, f"the FIRST tool-lane request carries the picture: {len(pics)}")
    text = pics[0]["content"][0]["text"]
    check("ÖNDEN ALINAN EKRAN GÖRÜŞÜ" in text and "Öndeki pencere: " in text, text[:160])
    msgs = first["messages"]
    i = next(k for k, m in enumerate(msgs) if m is pics[0])
    check(msgs[i + 1]["role"] == "system" and "_lucy_effort" in msgs[i + 1],
          "the look sits right before the dynamic block, which still carries the turn's effort level")
    check(first.get("tools"), "tools still offered: she may still call see_screen herself")


def no_screen_no_capture():
    M = _lane_mod()
    reqs, captured, _out = _ask([M.H("dosya", "oku", "notlar.txt")])
    check(not captured, "a turn the understanding did not call a screen turn never captures")
    check(reqs and not _pictures(reqs[0]), "and carries no picture")
    reqs, captured, _out = _ask([M.H("video", "aç", "Elraenn GTA 6")])
    check(not captured and not _pictures(reqs[0]), "the video family neither")


def the_flag_switches_it_off():
    M = _lane_mod()
    reqs, captured, _out = _ask([M.H("ekran", "seç", "ikinci seçenek")], flag="0")
    check(not captured and reqs and not _pictures(reqs[0]), "turn.look_ahead off: everything as before")


def a_failed_or_refused_capture_runs_the_turn_as_today():
    M = _lane_mod()
    reqs, captured, out = _ask([M.H("ekran", "seç", "ikinci seçenek")],
                               capture=_fake_look(error="EKRAN YAKALAMA HATASI: x", b64=""))
    check(len(captured) == 1 and reqs and not _pictures(reqs[0]), "capture error: no picture, the turn still reaches the brain")
    reqs, captured, out = _ask([M.H("ekran", "seç", "ikinci seçenek")], tools_vision="")
    check(not captured and reqs and not _pictures(reqs[0]), "a brain that cannot take images: nothing captured")


def the_voice_path_escalating_late_also_gets_the_look():
    """Spoken turn: the understanding arrives after the speculative chat stream; its `ekran` family escalates the turn
    to the tool lane and the look is started then (before the first tool request)."""
    M = _lane_mod()
    calls, captured, lanes = [], [], []
    b = M.box(ready=False)

    def stream(messages, gate, cancel_event, pull=None):
        b["anlam"] = M.A(hedefler=[M.H("ekran", "seç", "ikinci seçenek")])
        b["ev"].set()
        gate("Tamam, bakıyorum.")
        return "Tamam, bakıyorum."

    j = M._fake_jarvis(stream, calls)

    def cap(**kw):
        captured.append(kw)
        return _fake_look()

    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), patch.object(BE, "capture_for_eyes", cap), \
            patch("tools.ui_tree.get_context_snapshot", lambda: {"active_window": "Üç Seçenek"}), _hands(count=0):
        M._patched(lambda: j.ask("ikinci seçeneği seç", on_sentence=lambda s: None, voice_mode=True, anlam_box=b,
                                 on_lane=lambda lane: lanes.append(lane) or True))
    req = [c for c in calls if "messages" in c]
    check(lanes == ["tool"] and len(captured) == 1, f"escalated once, captured once: {lanes} {len(captured)}")
    check(req and len(_pictures(req[-1])) == 1, "the first tool-lane request carries the look")


def backup_brain_gets_no_picture_from_a_look_ahead():
    """A provider that cannot see gets the ahead look's text and a note, never the raw image part (user-turn picture)."""
    from core import llm_gateway as G

    pic = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
    msgs = [{"role": "system", "content": "s"},
            {"role": "user", "content": [{"type": "text", "text": "[EKRAN]"}, pic]},
            {"role": "user", "content": "ikinci seçeneği seç"}]
    out = G._strip_tool_images(msgs)
    check(isinstance(out[1]["content"], str) and "[EKRAN]" in out[1]["content"] and "iletilemedi" in out[1]["content"],
          f"user-turn picture becomes text + note: {out[1]['content']!r}")
    check(out[2] == msgs[2] and msgs[1]["content"][1] is pic, "plain user text untouched, the input list not mutated")
    check(G._prepare("anthropic", "chat", {"messages": msgs})["messages"][1]["content"][1] is pic, "Claude keeps the picture")


def main():
    for name, fn in list(globals().items()):
        if callable(fn) and getattr(fn, "__module__", "") == __name__ and not name.startswith("_") \
                and name not in ("check", "main"):
            fn()
            print("ok  ", name)
    print(f"PASS {PASS}")


if __name__ == "__main__":
    main()
