"""Focused regressions for visual control, browser compare, and visual tool runs."""
from contextlib import contextmanager
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.arac import compare, visual
from core.turn.visual_control import AxisControl, Rule


def test_axis_control_directions():
    control = AxisControl("orb", Rule("orb", 0, 0), Rule("center", -10, 0), step=6)
    assert control.decide({"self": (0, 0), "orb": (10, 0), "center": (0, 0)}) == 0
    # x distance grows, so departing rule (center offset -10) chooses -1.
    assert control.decide({"self": (0, 0), "orb": (20, 50), "center": (0, 0)}) == -1
    # x distance shrinks, so closing rule (orb y=40) chooses +1.
    assert control.decide({"self": (0, 0), "orb": (5, 40), "center": (0, 0)}) == 1
    assert control.decide({"self": (0, 0), "orb": (4, 40)}, closing=Rule("orb", -50, 0)) == -1

    lead_control = AxisControl("orb", Rule("orb", 0, 2), Rule("center", 0, 0), step=6)
    assert lead_control.decide({"self": (0, 0), "orb": (10, 0)}) == 0
    # Same x distance, velocity 2 px/frame with lead 2 gives error 6 > step/2.
    assert lead_control.decide({"self": (0, 0), "orb": (10, 2)}) == 1

    deadzone = AxisControl("orb", Rule("orb", 0, 0), Rule("center", 0, 0), step=6)
    assert deadzone.decide({"self": (0, 0), "orb": (10, 2)}) == 0


def test_axis_control_loss_recovery():
    control = AxisControl("orb", Rule("orb", 0, 0), Rule("center", 0, 0), step=6)
    assert control.decide({"self": (0, 0), "orb": (10, 20)}) == 1
    assert (control.losses, control.recoveries, control.lost) == (0, 0, False)

    assert control.decide({"self": (0, 0)}) == 0
    assert (control.losses, control.recoveries, control.lost) == (1, 0, True)
    assert control.decide({"orb": (10, 20)}) == 0
    assert (control.losses, control.recoveries, control.lost) == (2, 0, True)

    # Recovery uses the valid sample and starts with zero velocity after the gap.
    assert control.decide({"self": (0, 0), "orb": (10, 20)}) == 1
    assert (control.losses, control.recoveries, control.lost) == (2, 1, False)


class FakeBrowser:
    def __init__(self, open_state, state_result="", on_open=None):
        self.open_state = open_state
        self.state_result = state_result
        self.on_open = on_open
        self.open_calls = []
        self.state_calls = []

    def browser_open(self, url, new_tab=True, cancel_event=None):
        self.open_calls.append({"url": url, "new_tab": new_tab, "cancel_event": cancel_event})
        if self.on_open:
            self.on_open()
        state = self.open_state(url) if callable(self.open_state) else self.open_state
        return state

    def browser_state(self, wait_text="", cancel_event=None):
        self.state_calls.append({"wait_text": wait_text, "cancel_event": cancel_event})
        return self.state_result


def _compare_with(fake, args, cancel_event=None, dispatch=True):
    import tools
    from core.turn import voice_draft

    had_attr = hasattr(tools, "browser")
    old_attr = getattr(tools, "browser", None)
    old_mod = sys.modules.get("tools.browser")
    old_dispatch = voice_draft.may_dispatch
    tools.browser = fake
    sys.modules["tools.browser"] = fake
    voice_draft.may_dispatch = lambda: dispatch
    try:
        b = SimpleNamespace(beyin=None, cancel_event=cancel_event if cancel_event is not None else Event())
        return compare._compare(args, b)
    finally:
        voice_draft.may_dispatch = old_dispatch
        if old_mod is None:
            sys.modules.pop("tools.browser", None)
        else:
            sys.modules["tools.browser"] = old_mod
        if had_attr:
            tools.browser = old_attr
        else:
            delattr(tools, "browser")


def test_compare_rejects_invalid_urls():
    fake = FakeBrowser("[TARAYICI] asla")
    bad_lists = (
        ["ftp://a.test", "https://b.test"],
        ["https://a.test", "https://a.test"],
        ["https://a.test", "https://bad url.test"],
        ["https://a.test", "https://user:pw@b.test"],
        ["https://a.test"],
        "https://a.test",
        ["https://a.test", "https://b.test", "https://c.test", "https://d.test", "https://e.test"],
    )
    for urls in bad_lists:
        out = _compare_with(fake, {"urls": urls})
        assert out.startswith("HATA:"), (urls, out)
    out = _compare_with(fake, {"urls": ["https://a.test", "https://b.test"], "wait_text": 3})
    assert out.startswith("HATA:")
    assert fake.open_calls == [] and fake.state_calls == []


def test_compare_success_strips_refs_and_honors_wait():
    def state_for(url):
        return (
            f"[TARAYICI] {url}\n"
            "[ETKİLEŞİMLİ ÖĞELER]\n[ref=41] Tikla\n[ref=42] Yavaşla\n"
            "[GÖRÜNÜR METİN ÖZETİ]:\nOrtak ifade ve ayrintili metin"
        )

    fake = FakeBrowser(state_for)
    event = Event()
    out = _compare_with(
        fake,
        {"urls": ["https://a.test", "https://b.test"], "wait_text": "Ortak ifade"},
        cancel_event=event,
    )
    assert "ref=41" not in out and "ref=42" not in out and "ETKİLEŞİMLİ ÖĞELER" not in out
    assert "https://a.test" in out and "https://b.test" in out
    assert out.count("Ortak ifade ve ayrintili metin") == 2
    assert "Beklenen ifade doğrulanamadı." not in out
    assert len(fake.open_calls) == 2 and all(c["new_tab"] for c in fake.open_calls)
    assert all(c["cancel_event"] is event for c in fake.open_calls)
    assert fake.state_calls == []

    loading = FakeBrowser(
        "[TARAYICI] yukleniyor\n[GÖRÜNÜR METİN ÖZETİ]:\nYukleniyor",
        state_result=state_for("https://gel.test"),
    )
    out = _compare_with(
        loading,
        {"urls": ["https://a.test", "https://b.test"], "wait_text": "Ortak ifade"},
        cancel_event=event,
    )
    assert len(loading.open_calls) == 2 and len(loading.state_calls) == 2
    assert all(c["wait_text"] == "Ortak ifade" for c in loading.state_calls)
    assert all(c["cancel_event"] is event for c in loading.state_calls)
    assert out.count("Ortak ifade ve ayrintili metin") == 2
    assert "ref=41" not in out and "Beklenen ifade doğrulanamadı." not in out


def test_compare_stops_on_cancel_and_failure():
    args = {"urls": ["https://a.test", "https://b.test"]}

    canceled = Event()
    canceled.set()
    fake = FakeBrowser("[TARAYICI] asla")
    out = _compare_with(fake, args, cancel_event=canceled)
    assert "İptal veya yeni talimat" in out
    assert fake.open_calls == [] and fake.state_calls == []

    fake = FakeBrowser("[TARAYICI] asla")
    out = _compare_with(fake, args, dispatch=False)
    assert "İptal veya yeni talimat" in out
    assert fake.open_calls == []

    event = Event()
    waiting = FakeBrowser(
        "[TARAYICI] yukleniyor\n[GÖRÜNÜR METİN ÖZETİ]:\nYukleniyor",
        on_open=event.set,
    )
    out = _compare_with(waiting, {"urls": args["urls"], "wait_text": "Hazir"}, cancel_event=event)
    assert "Yeni gözlem iptal edildi." in out
    assert len(waiting.open_calls) == 1 and waiting.state_calls == []

    event = Event()
    between = FakeBrowser(
        "[TARAYICI] A\n[GÖRÜNÜR METİN ÖZETİ]:\nOrtak metin",
        on_open=event.set,
    )
    out = _compare_with(between, {"urls": args["urls"], "wait_text": "Ortak metin"}, cancel_event=event)
    assert "İptal veya yeni talimat" in out
    assert len(between.open_calls) == 1

    broken = FakeBrowser("[HATA] acilmadi")
    out = _compare_with(broken, args)
    assert "Açılış doğrulanamadı." in out and len(broken.open_calls) == 1


@contextmanager
def _visual_env(kosul=True, play=None, memo=None):
    import core.turn

    had_attr = hasattr(core.turn, "provenance")
    old_attr = getattr(core.turn, "provenance", None)
    old_mod = sys.modules.get("core.turn.provenance")
    old_kosul = visual.KOSUL
    old_play = visual._play
    fake = SimpleNamespace(scope_memo=lambda key, typ: memo)
    core.turn.provenance = fake
    sys.modules["core.turn.provenance"] = fake
    visual.KOSUL = lambda: kosul
    if play is not None:
        visual._play = play
    try:
        yield
    finally:
        visual.KOSUL = old_kosul
        visual._play = old_play
        if old_mod is None:
            sys.modules.pop("core.turn.provenance", None)
        else:
            sys.modules["core.turn.provenance"] = old_mod
        if had_attr:
            core.turn.provenance = old_attr
        else:
            delattr(core.turn, "provenance")


VALID_ARGS = {
    "seconds": 5,
    "closing": {"target": "orb", "offset": 0, "lead": 2},
    "departing": {"target": "center", "offset": -10, "lead": 1},
}


def test_visual_run_rejects_invalid_args():
    calls = []

    def play(*args):
        calls.append(args)
        return "olmamali"

    bad_args = (
        {"seconds": 0, "closing": VALID_ARGS["closing"], "departing": VALID_ARGS["departing"]},
        {"seconds": 101, "closing": VALID_ARGS["closing"], "departing": VALID_ARGS["departing"]},
        {"seconds": True, "closing": VALID_ARGS["closing"], "departing": VALID_ARGS["departing"]},
        {"seconds": 5, "departing": VALID_ARGS["departing"]},
        {"seconds": 5, "closing": {"target": "baska", "offset": 0, "lead": 0},
         "departing": VALID_ARGS["departing"]},
        {"seconds": 5, "closing": {"target": "orb", "offset": 121, "lead": 0},
         "departing": VALID_ARGS["departing"]},
        {"seconds": 5, "closing": VALID_ARGS["closing"],
         "departing": {"target": "orb", "offset": 0, "lead": 21}},
    )
    with _visual_env(kosul=True, play=play, memo={}):
        b = SimpleNamespace(beyin=None, cancel_event=Event())
        for args in bad_args:
            out = visual._run(args, b)
            assert out.startswith("YAPILMADI —"), (args, out)
        assert calls == []


def test_visual_run_requires_surface_and_free_lock():
    calls = []

    def play(*args):
        calls.append(args)
        return "olmamali"

    b = SimpleNamespace(beyin=None, cancel_event=Event())
    with _visual_env(kosul=False, play=play, memo={}):
        out = visual._run(VALID_ARGS, b)
        assert out == "YAPILMADI — Boing kurulu değil veya bir oyun zaten sürüyor."
        assert calls == []

    with _visual_env(kosul=True, play=play, memo={}):
        assert visual._LOCK.acquire(blocking=False)
        try:
            out = visual._run(VALID_ARGS, b)
            assert out == "YAPILMADI — Boing kurulu değil veya bir oyun zaten sürüyor."
            assert calls == []
        finally:
            visual._LOCK.release()


def test_visual_run_success_memo_and_error():
    calls = []

    def play(control, seconds, cancel, seed, show):
        calls.append((control, seconds, cancel, seed, show))
        return "Boing sonucu"

    b = SimpleNamespace(beyin=None, cancel_event=Event())
    memo = {}
    with _visual_env(kosul=True, play=play, memo=memo):
        out = visual._run(VALID_ARGS, b)
        assert out == "Boing sonucu"
        assert memo == {"result": "Boing sonucu"}
        assert len(calls) == 1
        control, seconds, cancel, seed, show = calls[0]
        assert isinstance(control, AxisControl)
        assert control.reference == "orb"
        assert (control.closing.target, control.closing.offset, control.closing.lead) == ("orb", 0, 2)
        assert (control.departing.target, control.departing.offset, control.departing.lead) == (
            "center", -10, 1)
        assert seconds == 5 and cancel is b.cancel_event
        assert type(seed) is int and isinstance(show, bool)

        again = visual._run(VALID_ARGS, b)
        assert again == "Yeni maç açılmadı. Bu isteğin oturum sonucu: Boing sonucu"
        assert len(calls) == 1

    error_memo = {}

    def broken(*args):
        raise OSError("bozuk")

    with _visual_env(kosul=True, play=broken, memo=error_memo):
        out = visual._run(VALID_ARGS, b)
        assert out == "DOĞRULANAMADI — izole oyun görüntüsü kesildi. Oturum sonlandırıldı."
        assert error_memo == {}
        visual._play = play
        calls.clear()
        assert visual._run(VALID_ARGS, b) == "Boing sonucu"
        assert len(calls) == 1


def test_window_input_boundaries():
    from queue import Queue
    from tools.boing_surface import _focused_command

    events = []
    pg = SimpleNamespace(QUIT=1, WINDOWFOCUSLOST=2, KEYDOWN=3, K_ESCAPE=27,
                         event=SimpleNamespace(get=lambda: events, pump=lambda: None),
                         key=SimpleNamespace(get_focused=lambda: True))
    commands = Queue()
    commands.put("1")
    for event in (SimpleNamespace(type=1), SimpleNamespace(type=2), SimpleNamespace(type=3, key=27)):
        events[:] = [event]
        assert _focused_command(pg, commands) == ""
    events.clear()
    assert _focused_command(pg, commands) == "1"
    pg.key.get_focused = lambda: False
    commands.put("-1")
    assert _focused_command(pg, commands) == ""


def test_mid_game_pause_resume_and_cleanup():
    import io
    import json
    from core.turn import voice_draft

    class FakeChild:
        def __init__(self, samples):
            self._alive = True
            self.killed = False
            self.written = []
            self.stdout = io.BytesIO(
                b"".join((json.dumps(s) + "\n").encode() for s in samples)
            )
            self.stdin = self

        def write(self, data):
            self.written.append(data.decode().strip())
            return len(data)

        def flush(self):
            pass

        def close(self):
            pass

        def poll(self):
            return None if self._alive else 0

        def kill(self):
            self._alive = False
            self.killed = True

        def wait(self, timeout=None):
            return 0

    samples = [
        [{"self": [10, 100], "orb": [50, 140], "center": [50, 100]}, [1, 0], False],
        [{"self": [10, 100], "orb": [45, 140], "center": [50, 100]}, [1, 0], False],
        [{"self": [10, 100], "orb": [40, 140], "center": [50, 100]}, [2, 0], False],
        [{"self": [10, 100], "orb": [35, 140], "center": [50, 100]}, [2, 0], True],
    ]
    fake_child = FakeChild(samples)
    popen_calls = []

    def fake_popen(*args, **kwargs):
        popen_calls.append(args)
        return fake_child

    # Pause after 1 action (revision), then resume with opposite offset rule in same match.
    dispatch_seq = iter([True, True, False, True, True, True, True])
    old_popen = visual.subprocess.Popen
    old_dispatch = voice_draft.may_dispatch
    old_sleep = visual.time.sleep
    visual.subprocess.Popen = fake_popen
    voice_draft.may_dispatch = lambda: next(dispatch_seq, True)
    visual.time.sleep = lambda _s: None
    memo = {}
    b = SimpleNamespace(beyin=None, cancel_event=Event())
    try:
        with _visual_env(kosul=True, play=None, memo=memo):
            first_out = visual._run(
                {"seconds": 5,
                 "closing": {"target": "orb", "offset": 0, "lead": 0},
                 "departing": {"target": "center", "offset": 0, "lead": 0}},
                b,
            )
            assert "duraklatıldı" in first_out and "Lucy 1 – rakip 0" in first_out
            assert "paused" in memo and "result" not in memo
            assert not fake_child.killed and len(popen_calls) == 1
            assert fake_child.written == ["1"]

            # Resume with offset -100 so target is above self -> action flips to -1 on same match.
            second_out = visual._run(
                {"seconds": 5,
                 "closing": {"target": "orb", "offset": -100, "lead": 0},
                 "departing": {"target": "center", "offset": 0, "lead": 0}},
                b,
            )
            assert "aynı izole oyun sürdürüldü" in second_out and "Lucy 2 – rakip 0" in second_out
            assert "paused" not in memo and "result" in memo
            assert fake_child.killed and len(popen_calls) == 1
            assert fake_child.written == ["1", "-1", "-1"]

            # Third call in the same turn must not start a new match.
            third_out = visual._run(VALID_ARGS, b)
            assert third_out.startswith("Yeni maç açılmadı.") and len(popen_calls) == 1

        # Verify explicit cleanup when a paused session is never resumed.
        orphan = FakeChild(samples)
        visual.subprocess.Popen = lambda *a, **kw: orphan
        dispatch_seq = iter([True, False])
        cleanup_memo = {}
        with _visual_env(kosul=True, play=None, memo=cleanup_memo):
            out = visual._run(VALID_ARGS, b)
            assert "duraklatıldı" in out and "paused" in cleanup_memo and not orphan.killed
            assert visual.close_paused_session(cleanup_memo) is True
            assert orphan.killed and "paused" not in cleanup_memo
            assert visual.close_paused_session(cleanup_memo) is False
    finally:
        visual.subprocess.Popen = old_popen
        voice_draft.may_dispatch = old_dispatch
        visual.time.sleep = old_sleep


def main():
    tests = (
        test_axis_control_directions,
        test_axis_control_loss_recovery,
        test_compare_rejects_invalid_urls,
        test_compare_success_strips_refs_and_honors_wait,
        test_compare_stops_on_cancel_and_failure,
        test_visual_run_rejects_invalid_args,
        test_visual_run_requires_surface_and_free_lock,
        test_visual_run_success_memo_and_error,
        test_window_input_boundaries,
        test_mid_game_pause_resume_and_cleanup,
    )
    for test in tests:
        test()
        print("ok", test.__name__)


if __name__ == "__main__":
    main()
