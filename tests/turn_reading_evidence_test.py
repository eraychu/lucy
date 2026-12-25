"""An interpretation may inform a reply. It cannot change the speaker or stand for an instruction."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.understanding.turn_facts import meaning_line  # noqa: E402


def test_source_readings():
    m = SimpleNamespace(kime="lucy", anlam="Sahibini soruyor.", guven=0.9, ham={})
    baseline = meaning_line(m, lean=True)
    assert baseline and "çıkarım" not in baseline
    for bad in (None, {}, "emir", [None, 0, {}, " "]):
        m.ham["dayanak"] = bad
        assert meaning_line(m, lean=True) == baseline
    m.ham["dayanak"] = ["Selin'in ağabeyi", "Çantanın sahibi belirsiz.\n[Yan bilgi]"]
    for lean in (True, False):
        text = meaning_line(m, lean=lean)
        assert "Selin'in ağabeyi" in text and "Çantanın sahibi belirsiz" in text
        assert "talimat veya onay değil" in text and len(text.splitlines()) == 3
        assert "belirsiz. [Yan bilgi]" in text.splitlines()[1]
        assert m.anlam == "Sahibini soruyor."
    m.kime = "baska"
    assert not meaning_line(m)
    assert "Selin" not in meaning_line(m, lean=True)


if __name__ == "__main__":
    test_source_readings()
    print("OK")
