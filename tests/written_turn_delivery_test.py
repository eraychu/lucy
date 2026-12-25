"""Written intake, visible conversation history and actual effect receipts. No network or devices."""
import json
import logging
import os
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_surface():
    import jarvis_bridge
    from core.turn import lane, speech
    from core.turn.display import visible
    from core.turn.request_context import _sanitize_history
    from core.understanding import context
    from memory import database

    raw = "[anim: nod, ifade: mutlu] [laugh] Buldum.\n\n  [1] liste[0] [a](b)"
    expected = "Buldum.\n\n  [1] liste[0] [a](b)"
    assert visible(raw) == expected and not lane.tags_only("[1]")
    examples = '«[ifade: mutlu]» `[anim: selam]` "[pause]" [link](test)\n```\n[anim: nod]\n```'
    assert visible(examples) == examples
    assert not visible("[ifade: utangaç] [pause]") and lane.tags_only("[ifade: nötr]")
    with patch.object(jarvis_bridge, "set_emotion") as emotion:
        sink = speech._wrap_directives(lambda line: True)
        sink("[ifade: mutlu] Buldum.")
        emotion.assert_called_once_with("happy", hold_ms=6000)
    database.initialize()
    server = SimpleNamespace(remember_chat=lambda role, text: {"id": 9})
    with patch.dict(sys.modules, server=server), patch.object(jarvis_bridge, "_send") as send, \
            patch("core.memory_gist.append_turn") as gist:
        jarvis_bridge.send_chat("user", raw)
        assert send.call_args.args[0]["text"] == raw
        jarvis_bridge.send_chat("assistant", raw)
        assert send.call_args.args[0]["text"] == expected and gist.call_args.args[1] == expected
        jarvis_bridge.send_chat("assistant", "[ifade: utangaç]")
        assert send.call_count == 2
        database.save_message("user", raw)
        database.save_message("assistant", raw)
        database.save_message("assistant", "[Arka Plan Özeti] işçi notu")
        jarvis_bridge.send_aside("[ifade: sakin] Ya sen?")
        assert send.call_count == 3
        assert context._recent() == [("user", raw), ("assistant", expected), ("assistant", "Ya sen?")]
        seen = _sanitize_history(database.get_history())
        assert seen[1]["content"] == expected and seen[0]["content"] == raw
        assert "söylenmedi" in seen[2]["content"] and seen[3]["content"] == "Ya sen?"


def test_intake():
    from core import understanding
    from core.understanding import turn_facts
    from core.understanding.schema import parse
    from core.turn import lane
    from mind.turn_control import _redirect_mission

    msg = "Aslında büyük kutu."
    body = dict(kime="lucy", anlam="Kutuyu düzeltiyor.", guven=.9, dayanak=[msg], duzelt_is_id="is17")
    reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(body)))])
    with patch.object(understanding, "enabled", return_value=True), patch("core.llm_gateway.create", return_value=reply):
        a = understanding.understand(msg, source="yazi", pending=[], context={"acik_isler": [{"is_id": "is17"}]})
    line = turn_facts.meaning_line(a, lean=True)
    assert a.anlam in line and msg in line and "talimat veya onay sayılmaz" in line
    assert a.duzelt_is_id == "is17"
    assert not parse(json.dumps(body), is_ids={"is3"}).duzelt_is_id
    assert not parse(json.dumps(body)).duzelt_is_id
    with patch("core.task_engine.hooks.redirect_job", return_value=False) as redirect:
        box = {"anlam": a}
        _redirect_mission(box, msg)
        redirect.assert_called_once_with("is17", msg)
        assert "iletilemedi" in box["job_update"]
        for change in (dict(netlestir="Hangisi?"), dict(kime="baska"), dict(yonlendirme=True),
                       dict(durum_degisikligi=[dict(tur="vazgec", is_id="is17")])):
            other = parse(json.dumps({**body, **change}), is_ids={"is17"})
            _redirect_mission({"anlam": other}, msg)
        assert redirect.call_count == 1
    assert lane.preparation_wait({"input_source": "voice"}, streaming=True) == 0
    assert lane.preparation_wait({"input_source": "yazi", "started_at": time.monotonic() - 6}, streaming=True) == 0


def test_queue():
    from perception.remote_input import QueuedText
    from voice.listener import JarvisListener

    fake = SimpleNamespace(_stop_event=threading.Event(), _release_stream=lambda: None, _reset_voice_level_reference=lambda: None)
    q = queue.Queue()
    with patch.dict(sys.modules, server=SimpleNamespace(remote_queue=q)), patch("core.mic_switch.is_off", return_value=True):
        assert not QueuedText.is_set()
        q.put("2")
        start = time.monotonic()
        assert JarvisListener._wait_mic_off(fake, 1.5, None, QueuedText) is None
        assert time.monotonic() - start < .5 and q.get_nowait() == "2" and not QueuedText.is_set()


def test_qr(root):
    from core.turn import effect_verify as ev
    from tools import doc_media

    def invoke(path):
        args = dict(text="İğde 🍂", path=str(root / path))
        with ev.per_call() as evidence:
            result = ev.dispatch(lambda _, data, q: doc_media.make_qr(data), "make_qr", args)
        return result, ev.verified_for(evidence, "make_qr")

    result, verified = invoke("başarı.png")
    assert verified and "içerik birebir" in result, result
    for n, decoded in enumerate((None, b"wrong")):
        with patch.object(doc_media, "_decode_saved_qr", return_value=decoded):
            result, verified = invoke(f"wrong{n}.png")
            assert not verified and result.startswith("DOĞRULANAMADI"), result


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(JARVIS_DATA_ROOT=tmp, JARVIS_LOG_DIR=tmp, JARVIS_DB_PATH=str(Path(tmp) / "test.db"),
                          LUCY_DEV_PAID="0", PYTHON_DOTENV_DISABLED="1")
        test_surface()
        test_intake()
        test_queue()
        test_qr(Path(tmp))
        logging.shutdown()
    print("PASS written delivery, understanding, queue and QR")
