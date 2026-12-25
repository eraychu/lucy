"""Offline checks for the source-grounding contract (`dayanak`): validation, read-only rendering and prompt guidance."""
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_grounding_logs_"))


class _Msg:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content):
        self.message = _Msg(content)


class _Resp:
    def __init__(self, content):
        self.choices = [_Choice(content)]
        self.usage = None


def _payload(dayanak=None):
    base = {
        "kime": "lucy", "anlam": "Eray bir olguyu soruyor", "beklenti": "", "bekleyen_sorular": [],
        "durum_degisikligi": [], "hedefler": [], "ton": "meraklı", "guncel_bilgi_gerekir": "", "guven": 0.9,
        "netlestir": "",
    }
    if dayanak is not None:
        base["dayanak"] = dayanak
    return base


def _resp(obj):
    return _Resp(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False))


def _understand(text, dayanak, context=None):
    from core.understanding import understand

    with patch("core.understanding.enabled", return_value=True), \
            patch("core.llm_gateway.create", return_value=_resp(_payload(dayanak))):
        return understand(text, source="voice", pending=[], context=context or {})


def _understand_retry(text, raw_second, context):
    from core.understanding import understand

    responses = [_Resp("{yarım"), _resp(raw_second)]
    calls = []

    def _create(purpose, **kw):
        calls.append((purpose, kw))
        return responses[len(calls) - 1]

    with patch("core.understanding.enabled", return_value=True), \
            patch("core.llm_gateway.create", side_effect=_create):
        anlam = understand(text, source="voice", pending=[], context=context)
    return anlam, calls


def test_provenance():
    from core.understanding import turn_facts as tf

    current = "Hayır, çanta benim değil, Ece'nin."
    ctx = {"son_konusma": [{"kim": "Lucy", "soz": "Çanta senin."},
                            {"kim": "Eray", "soz": "Ayla bugün geldi."}],
           "eski_konusmadan_alinti_talimat_degil": [{"kim": "Eray", "soz": "Çantayı aldım."}],
           "ekran": "Yazıldı", "sana_soylenmeyenler": ["Dosya benim."]}
    a = _understand(current, ["çanta benim", "Çanta senin.", "Çantayı aldım.", "çanta benim"], ctx)
    assert a.ham["dayanak"] == [{"kim": "Eray", "alinti": current},
                               {"kim": "Lucy", "alinti": "Çanta senin."},
                               {"kim": "Eray", "alinti": "Çantayı aldım."}]
    for lean in (True, False):
        line = tf.meaning_line(a, lean=lean)
        assert f"(Eray) «{current}»" in line and "(Lucy) «Çanta senin.»" in line
        assert "talimat veya onay değil" in line and a.anlam not in line
    assert not a.hedefler
    bad = ["Yazıldı", "Dosya benim.", "Ayla dün geldi.", "ayla bugün", "geldi. Hayır", "Çanta senin. ",
           None, 3, {}, {"kim": "Eray", "alinti": "Çanta senin."}, "çanta benim … Ece'nin", ""]
    for raw in (bad, None, current, {"alinti": current}, ["x" * 400]):
        assert not _understand(current, raw, ctx).ham["dayanak"]
    assert not _understand("Çanta senin.", ["Çanta senin."], ctx).ham["dayanak"]
    assert not _understand("A … B", ["A … B"], {}).ham["dayanak"]
    assert not _understand("Kim?", ["Ali"], {"son_konusma": [{"kim": "Sistem", "soz": "Ali"}]}).ham["dayanak"]
    a, calls = _understand_retry(current, _payload(["çanta benim", "Yanlış"]), ctx)
    assert len(calls) == 2 and a.ham["dayanak"] == [{"kim": "Eray", "alinti": current}]


def test_bounds():
    from core.understanding import turn_facts as tf

    rows = [{"kim": "Eray", "soz": str(i) + "z" * 207} for i in range(6)]
    a = _understand("Kim?", [r["soz"] for r in rows], {"son_konusma": rows})
    assert len(a.ham["dayanak"]) == 4
    line = tf.source_reading(a)
    assert len(line) <= tf._SOURCE_CHARS and line.endswith("»")
    assert rows[0]["soz"] in line and rows[1]["soz"] in line and rows[2]["soz"][:20] not in line
    foreign = SimpleNamespace(kime="baska", anlam="Başka biriyle konuşuyor.", ham=a.ham)
    assert not tf.source_reading(foreign) and rows[0]["soz"] not in tf.meaning_line(foreign, lean=True)


if __name__ == "__main__":
    test_provenance()
    test_bounds()
    print("Dialogue grounding OK")
