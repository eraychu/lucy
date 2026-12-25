"""Only a previously unseen reading may replace the unspoken chat stream."""
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.turn import lane, pull, voice_draft  # noqa: E402
from core.understanding.turn_facts import meaning_line, reading_line  # noqa: E402


def check(mode):
    source = {"alinti": "Kitabı Ada'ya bıraktım.", "kim": "Eray"}
    reading = SimpleNamespace(kime="lucy", anlam="Kimin?", guven=.95, derinlik="derin",
                              ham={"dayanak": [] if mode == "absent" else [source]})
    from core.turn import effort
    reading.derinlik = "az"
    assert effort.for_turn(reading, False) == ("low" if mode == "absent" else "high")
    box = {"ev": threading.Event(), "anlam": reading}
    heard, prompts = [], []
    gate = lane.LaneGate(lane.OpenGate(heard.append), box, deadline=0,
                         plan_fn=lambda _: SimpleNamespace(lane="tool" if mode == "tool" else "chat"),
                         on_final=lambda _: mode != "cancel")
    if mode == "effort":
        gate.effort = "low"
    messages = [{"role": "system", "content": meaning_line(reading) if mode == "ready" else "context",
                 "_lucy_effort": "low"}]

    def stream(*args, **kwargs):
        prompts.append(messages[0]["content"])
        if mode == "passed":
            gate("Önce.")
        if mode == "pull":
            gate.pulled = 1
        box["ev"].set()
        text = "İlk." if len(prompts) == 1 else "Yeni."
        gate(text)
        return text

    brain = SimpleNamespace(_stream_completion=stream)
    with patch.object(pull, "stream", stream), patch.object(voice_draft, "stream", lambda *a: (stream(), None)):
        reply, _ = lane.spoken_chat(brain, messages, 0, gate, None, lambda: False, "Kimin?",
                                    lean=mode == "lean", drafting=mode == "draft")
    if mode in ("late", "effort", "lean", "draft"):
        assert heard == ["Yeni."] and reply == "Yeni." and gate.said == heard, mode
        assert len(prompts) == 2 and source["alinti"] in prompts[1] and "Ada'nın" not in prompts[1]
        assert messages[0]["_lucy_effort"] == "high"
        fact = ("Bu cevapta henüz bir yazma işlemi olmadı. Konuşmadaki düzeltme yalnızca anlamı değiştirir. "
                "İşlem sorulmadıkça konunun kendisinde kal.")
        assert fact not in prompts[0]
        assert (fact in prompts[1]) == (mode == "lean"), mode
    else:
        assert len(prompts) == 1
        assert heard == ([] if mode in ("cancel", "tool") else ["Önce.", "İlk."] if mode == "passed" else ["İlk."])


def test_deadline():
    import time
    from core.turn.verdict import TurnVerdict

    for stop in (True, False):
        box = {"ev": threading.Event(), "anlam": None}
        box["verdict"] = TurnVerdict(box, speak_wait=0, settle_wait=1)
        heard = []
        gate = lane.wrap_speculative(lane.OpenGate(heard.append), SimpleNamespace(speculative=True), box, None)
        gate.source_context = ""
        assert gate.source_deadline == box["verdict"].settle_deadline
        gate.stop_event = threading.Event()
        timer = threading.Timer(.03, (gate.stop_event if stop else box["ev"]).set)
        start = time.monotonic()
        timer.start()
        gate("Bekle.")
        timer.join()
        assert time.monotonic() - start < .8
        assert heard == ([] if stop else ["Bekle."])
        assert gate.cancelled is False and not gate._late
        assert gate.tripped is stop


def test_stop_is_not_a_rejection():
    import time

    box = {"ev": threading.Event(), "anlam": None}
    heard = []
    stop = threading.Event()
    stop.set()
    gate = lane.LaneGate(lane.OpenGate(heard.append), box, deadline=time.monotonic() + 1,
                         plan_fn=lambda _: SimpleNamespace(lane="chat"))
    gate.stop_event = stop
    gate("Bekle.")
    assert gate.cancelled is False and gate.tripped is True and heard == []

    reading = SimpleNamespace(kime="selin", anlam="Başkasına.", guven=.95, derinlik="az", ham={"dayanak": []})
    box = {"ev": threading.Event(), "anlam": reading}
    heard = []
    gate = lane.LaneGate(lane.OpenGate(heard.append), box, deadline=time.monotonic() + 1,
                         plan_fn=lambda _: SimpleNamespace(lane="chat"), on_final=lambda _: False)
    box["ev"].set()
    gate("Bekle.")
    assert gate.cancelled is True and heard == []


def test_expired_source_settle_without_verdict_is_fast():
    import time

    box = {"ev": threading.Event(), "anlam": None}
    gate = lane.LaneGate(lambda _s: None, box, deadline=time.monotonic() + 10,
                         plan_fn=lambda _: SimpleNamespace(lane="chat"))
    gate.source_context = "context"
    gate.source_deadline = time.monotonic() - .01
    start = time.monotonic()
    gate.settle()   # absolute source deadline, even without a verdict (no fresh 8 s timer)
    assert time.monotonic() - start < .3
    assert not gate.decided and not gate.cancelled and gate.refresh == ""


def test_settle_polls_stop_event():
    import time

    box = {"ev": threading.Event(), "anlam": None}
    gate = lane.LaneGate(lambda _s: None, box, deadline=time.monotonic() + 2,
                         plan_fn=lambda _: SimpleNamespace(lane="chat"))
    gate.source_context = "context"
    gate.stop_event = threading.Event()
    timer = threading.Timer(.03, gate.stop_event.set)
    start = time.monotonic()
    timer.start()
    gate.settle()
    timer.join()
    assert time.monotonic() - start < .8
    assert not gate.decided and not gate.cancelled


def test_empty_stream_retries_once_when_source_arrives():
    import time

    source = {"alinti": "Kitabı Ada'ya bıraktım.", "kim": "Eray"}
    reading = SimpleNamespace(kime="lucy", anlam="Kimin?", guven=.95, derinlik="az", ham={"dayanak": [source]})
    for lean in (False, True):
        box = {"ev": threading.Event(), "anlam": None}
        heard, prompts = [], []
        gate = lane.LaneGate(lane.OpenGate(heard.append), box, deadline=time.monotonic() + 2,
                             plan_fn=lambda _: SimpleNamespace(lane="chat"), on_final=lambda _: True)
        messages = [{"role": "system", "content": "context", "_lucy_effort": "low"}]

        def stream(*args, **kwargs):
            prompts.append(messages[0]["content"])
            if len(prompts) == 1:
                return ""
            text = "Yeni."
            gate(text)
            return text

        def arrive():
            box["anlam"] = reading
            box["ev"].set()

        timer = threading.Timer(.03, arrive)
        brain = SimpleNamespace(_stream_completion=stream)
        timer.start()
        try:
            with patch.object(pull, "stream", stream), patch.object(voice_draft, "stream", lambda *a: (stream(), None)):
                reply, _ = lane.spoken_chat(brain, messages, 0, gate, None, lambda: False, "Kimin?",
                                            lean=lean, drafting=False)
        finally:
            timer.join()
        assert reply == "Yeni." and heard == ["Yeni."] and gate.said == heard, lean
        assert len(prompts) == 2 and source["alinti"] in prompts[1] and "Ada'nın" not in prompts[1]
        assert messages[0]["_lucy_effort"] == "high"


def test_empty_tool_stream_is_not_retried():
    import time

    source = {"alinti": "Kitabı Ada'ya bıraktım.", "kim": "Eray"}
    reading = SimpleNamespace(kime="lucy", anlam="Kimin?", guven=.95, derinlik="az", ham={"dayanak": [source]})
    box = {"ev": threading.Event(), "anlam": reading}
    heard, prompts = [], []
    gate = lane.LaneGate(lane.OpenGate(heard.append), box, deadline=time.monotonic() + 1,
                         plan_fn=lambda _: SimpleNamespace(lane="chat"), on_final=lambda _: True)
    messages = [{"role": "system", "content": "context", "_lucy_effort": "low"}]

    def stream(*args, **kwargs):
        prompts.append(messages[0]["content"])
        gate.pulled = 1
        box["ev"].set()
        return ""

    brain = SimpleNamespace(_stream_completion=stream)
    with patch.object(pull, "stream", stream), patch.object(voice_draft, "stream", lambda *a: (stream(), None)):
        reply, _ = lane.spoken_chat(brain, messages, 0, gate, None, lambda: False, "Kimin?",
                                    lean=True, drafting=False)
    assert reply == "" and heard == [] and len(prompts) == 1


def test_late_hearing_correction_refresh():
    source = {"alinti": "Kitabı Ada'ya bıraktım.", "kim": "Eray"}
    hearing = reading_line([SimpleNamespace(duyulan="kitabı adaya", kastedilen="kitabı Ada'ya", guven=.9)])
    fact = ("Bu cevapta henüz bir yazma işlemi olmadı. Konuşmadaki düzeltme yalnızca anlamı değiştirir. "
            "İşlem sorulmadıkça konunun kendisinde kal.")
    for mode in ("hearing", "present", "both", "cancel", "tool", "pull"):
        reading = SimpleNamespace(kime="lucy", anlam="Kimin?", guven=.95, derinlik="az",
                                  ham={"dayanak": [source] if mode == "both" else []})
        box = {"ev": threading.Event(), "anlam": reading, "hearing_line": hearing}
        heard, prompts = [], []
        gate = lane.LaneGate(lane.OpenGate(heard.append), box, deadline=0,
                             plan_fn=lambda _: SimpleNamespace(lane="tool" if mode == "tool" else "chat"),
                             on_final=lambda _: mode != "cancel")
        content = "context" + (("\n" + hearing) if mode == "present" else "")
        messages = [{"role": "system", "content": content, "_lucy_effort": "low"}]

        def stream(*args, **kwargs):
            prompts.append(messages[0]["content"])
            if mode == "pull":
                gate.pulled = 1
            box["ev"].set()
            text = "İlk." if len(prompts) == 1 else "Yeni."
            gate(text)
            return text

        brain = SimpleNamespace(_stream_completion=stream)
        with patch.object(pull, "stream", stream), patch.object(voice_draft, "stream", lambda *a: (stream(), None)):
            reply, _ = lane.spoken_chat(brain, messages, 0, gate, None, lambda: False, "Kimin?",
                                        lean=True, drafting=False)
        if mode == "hearing":
            assert heard == ["Yeni."] and reply == "Yeni." and len(prompts) == 2, mode
            assert prompts[1].count(hearing) == 1, mode
            assert fact not in prompts[1] and messages[0]["_lucy_effort"] == "high", mode
        elif mode == "both":
            assert heard == ["Yeni."] and reply == "Yeni." and len(prompts) == 2, mode
            assert source["alinti"] in prompts[1] and hearing in prompts[1], mode
            assert fact in prompts[1] and messages[0]["_lucy_effort"] == "high", mode
        elif mode in ("present", "pull"):
            assert len(prompts) == 1 and heard == ["İlk."] and reply == "İlk.", mode
            assert fact not in prompts[0] and messages[0]["_lucy_effort"] == "low", mode
        else:
            assert len(prompts) == 1 and heard == [] and messages[0]["_lucy_effort"] == "low", mode
            assert fact not in prompts[0], mode
            assert (gate.cancelled if mode == "cancel" else gate.escalate), mode


def test_voice_hearing_line_capture():
    from core import understanding
    from core.turn import lean_context
    from core.understanding import overheard, turn_facts
    from mind import turn_control as tc

    reading = SimpleNamespace(kime="lucy", anlam="Kimin?", guven=.95, derinlik="az", ham={"dayanak": []})
    line = "duyulan: «bir»; büyük olasılıkla kastedilen: «iki»"
    for voice, ret, want in ((True, line, line), (True, "", None), (True, None, None), (False, line, None)):
        done = threading.Event()
        with patch.object(lean_context, "enabled", return_value=False), \
                patch.object(understanding, "understand", return_value=reading), \
                patch.object(turn_facts, "_spoken", return_value=voice), \
                patch.object(turn_facts, "note", return_value=ret), \
                patch.object(overheard, "note", return_value=""), patch.object(overheard, "remember"), \
                patch("core.claudetest.active", return_value=False), \
                patch("core.mind.gesture.begin_exchange"), patch("core.mind.gesture.note_body_request"), \
                patch.object(tc, "_apply_changes", return_value=[]), \
                patch.object(tc, "_answer_missions", return_value=[]), \
                patch.object(tc, "_apply_feelings"), patch.object(tc, "_apply_will"), \
                patch.object(tc, "_lat_mark"), \
                patch.object(tc, "_note_acquaintance"), \
                patch.object(tc, "_note_company", side_effect=lambda *a, **k: done.set()):
            box = tc._start_understanding("sesli söz")
            assert box["ev"].wait(2) and done.wait(2), (voice, ret)
            assert box.get("hearing_line") == want, (voice, ret, box)


if __name__ == "__main__":
    for name in ("late", "lean", "draft", "effort", "absent", "ready", "passed", "pull", "cancel", "tool"):
        check(name)
    test_deadline()
    test_stop_is_not_a_rejection()
    test_expired_source_settle_without_verdict_is_fast()
    test_settle_polls_stop_event()
    test_empty_stream_retries_once_when_source_arrives()
    test_empty_tool_stream_is_not_retried()
    test_late_hearing_correction_refresh()
    test_voice_hearing_line_capture()
    print("10 voice paths and 8 deadline/stop/settle/hearing paths OK")
