"""Offline checks of the microphone level hint, no device or speech."""
from pathlib import Path
import re
import sys
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from voice.input_level import VoiceLevelTracker  # noqa: E402


def _assert_clean_cue(text):
    assert text and not re.search(r"\d", text)
    assert not re.search(r"dB|dBFS|Hz|delta|dbfs|medyan", text, re.IGNORECASE)


def test_input_level():
    tracker = VoiceLevelTracker()

    def measure(*parts, learn=True):
        return tracker.measure_and_record(parts, ambient_rms=.003, speech_threshold=.0065, learn=learn)

    with patch("core.system_log.system_log") as log:
        quiet = np.zeros(4800)
        speech = np.full(4800, .05)
        louder = 2 * speech
        softer = np.full(4800, .025)
        between = np.full(4800, .037)
        click = quiet.copy()
        click[0] = 1
        assert measure(quiet) is None and measure(click) is None
        assert measure(np.full(4800, np.nan)) is None

        # First sample: acoustic fields, no comparison, no classification, no known normal.
        first = measure(quiet, speech, click)
        assert first.delta is None and first.previous_delta is None and first.n == 0
        assert abs(first.dbfs + 26.02) < .02
        _assert_clean_cue(first.text)
        assert "karşılaştırma yok" in first.text and "normal" not in first.text
        assert "yüksek" not in first.text and "düşük" not in first.text and "yakın" not in first.text
        assert "dbfs=" in log.call_args_list[-1].args[-1]
        assert "delta=none" in log.call_args_list[-1].args[-1]
        assert "previous_delta=none" in log.call_args_list[-1].args[-1]
        assert log.call_args_list[-1].args[-1].endswith(" n=0")

        # +6 dB with learn=False: numeric deltas, history untouched.
        up = measure(louder, learn=False)
        assert abs(up.delta - 6.02) < .02 and abs(up.previous_delta - 6.02) < .02
        assert up.n == 1
        _assert_clean_cue(up.text)
        assert "yüksek" in up.text and "düşük" not in up.text
        assert "genel düzey" not in up.text
        msg = log.call_args_list[-1].args[-1]
        assert "delta=+6.0" in msg and "previous_delta=+6.0" in msg and msg.endswith(" n=1")

        # -6 dB from the single learned sample, then appended.
        down = measure(softer)
        assert abs(down.delta + 6.02) < .02 and abs(down.previous_delta + 6.02) < .02
        assert down.n == 1
        _assert_clean_cue(down.text)
        assert "düşük" in down.text and "yüksek" not in down.text

        # Similar to last learned; median differs but history is too short to mention it.
        same = measure(softer, learn=False)
        assert abs(same.previous_delta) < .02 and same.n == 2
        _assert_clean_cue(same.text)
        assert "yakın" in same.text and "yüksek" not in same.text and "düşük" not in same.text
        assert "genel düzey" not in same.text

        # Diverging last vs recent median: higher than the last, lower than the median.
        tracker.reset()
        for _ in range(4):
            measure(speech)
        measure(softer)
        diverge = measure(between, learn=False)
        assert diverge.n == 5
        assert 2.0 < diverge.previous_delta < 4.0
        assert -4.0 < diverge.delta < -2.0
        _assert_clean_cue(diverge.text)
        cue = diverge.text.lower()
        assert "ses düzeyi bir önceki söze göre daha yüksek" in cue
        assert "son sözlerin genel düzeyine göre düşük" in cue

        # Same divergence with only two samples: no median mention.
        tracker.reset()
        measure(speech)
        measure(softer)
        short = measure(between, learn=False)
        assert short.n == 2 and short.previous_delta > 2.0
        assert "yüksek" in short.text and "genel düzey" not in short.text
        _assert_clean_cue(short.text)

        # Reset clears learned history and restores first-sample behavior.
        tracker.reset()
        after_reset = measure(speech)
        assert after_reset.delta is None and after_reset.previous_delta is None and after_reset.n == 0
        _assert_clean_cue(after_reset.text)
        assert "karşılaştırma yok" in after_reset.text

        # Numeric local diagnostics keep dbfs/delta/n and add numeric previous_delta.
        pattern = re.compile(
            r"^dbfs=-?\d+\.\d delta=(?:none|[+-]\d+\.\d) "
            r"previous_delta=(?:none|[+-]\d+\.\d) n=\d+$")
        for call in log.call_args_list:
            assert call.args[:2] == ("info", "voice_level")
            message = call.args[-1]
            assert "dBFS" not in message and pattern.match(message)

        # Retained coverage: maxlen still caps learned history.
        for _ in range(20):
            measure(speech)
        full = measure(speech)
        assert full.n == 15
        _assert_clean_cue(full.text)


if __name__ == "__main__":
    test_input_level()
    print("input level OK")
