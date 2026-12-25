"""Offline test: smart_endpoint devam yakalaması boyunca STT prompt'u kapatılır.

İlk segment normal prompt'la (sabit adlar + varsa bağlam ipucu) çalışır. Devam yakalama + bitirme
boyunca `_build_prompt()` boş döner ve `_last_hint` temizlenir; böylece Whisper ipucu parçasını
söz olarak uydurmaz ve konuşulan adlar eksilmeden transcript'e girer. Bayrak her çıkış yolunda
(return/break/exception) önceki değerine döner. Mikrofon/cihaz/ağ/kayıt/log yoktur.
"""
from __future__ import annotations

import os
import queue
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="jarvis_cont_prompt_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_MIC_SWITCH_FILE"] = str(TMP / "mic_switch.json")

import config.settings  # noqa: E402,F401 — existing test pattern; keys are cleared right after

for _k in [k for k in list(os.environ) if "_API_KEY" in k or k.startswith("AWS_")]:
    os.environ.pop(_k, None)

import numpy as np  # noqa: E402

from voice import listener as L  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class Harness:
    """listen_once'i gerçek akışıyla çalıştırır; cihaz/STT/STB kısımlarını stub'lar."""

    FIRST_TEXT = "Ekranda gördüğüm şey şu,"
    CONT_TEXT = "Eray ve JARVIS yarın gelecek."
    HINT = "Opera tarayıcı"

    def __init__(self, hint=HINT):
        self.cap_calls: list[dict] = []
        self.fin_calls: list[dict] = []
        self.ensure_calls: list[int] = []
        self.seg = np.zeros(1600, dtype=np.float32)
        self.cont_mode = "segment"  # segment | none | str | stale
        self.fail_capture = False
        self.fail_finish = False
        self.cont_text = self.CONT_TEXT
        self.first_text = self.FIRST_TEXT
        self.generation = 7
        self.first_confidence = None

        li = L.JarvisListener.__new__(L.JarvisListener)
        li._stop_event = threading.Event()
        li._stream = None
        li._stream_lock = threading.Lock()
        li._frame_q = queue.Queue(maxsize=10)  # boş: ikinci devam turu tetiklenmez
        li.speech_threshold = 0.0065
        li._user_speaking = False
        li._settled = None
        li._settled_gen = None
        li._preview = None
        li._preview_inflight = []
        li._pending_capture_gen = None
        li._active_mic_gen = None
        li._capture_gen = None
        li._queue_gen = None
        li._last_hint = ""
        li.last_confidence = None
        li.last_hearing_hint = None
        li.last_voice_turn_id = None
        li.prompt_hint_fn = (lambda: hint) if hint is not None else None

        def ensure():
            self.ensure_calls.append(1)

        li._ensure_stream = ensure
        li._release_stream = lambda: None
        li._drop_stale_audio = lambda **kwargs: "stale-dropped"
        self.li = li

        def capture(**kwargs):
            prompt = li._build_prompt()
            self.cap_calls.append({
                "prompt": prompt,
                "suppress": bool(getattr(li, "_suppress_prompt", False)),
                "last_hint": getattr(li, "_last_hint", ""),
                "pending": getattr(li, "_pending_capture_gen", None),
            })
            if len(self.cap_calls) == 1:
                return self.seg
            if self.fail_capture:
                raise RuntimeError("continuation capture failed")
            if self.cont_mode == "none":
                return None
            if self.cont_mode == "str":
                return "error"
            if self.cont_mode == "stale":
                self.generation = 8
            return self.seg

        def finish(seg):
            prompt = li._build_prompt()
            self.fin_calls.append({
                "prompt": prompt,
                "suppress": bool(getattr(li, "_suppress_prompt", False)),
                "last_hint": getattr(li, "_last_hint", ""),
                "pending": getattr(li, "_pending_capture_gen", None),
            })
            if len(self.fin_calls) == 1:
                li.last_confidence = self.first_confidence
                return self.first_text
            if self.fail_finish:
                raise RuntimeError("continuation finish failed")
            return self.cont_text

        li._capture_segment = capture
        li._finish_segment = finish

    def run(self):
        li = self.li
        with mock.patch.object(L, "_log_stt", lambda *a, **k: None), \
             mock.patch.object(L, "_observe_laughter", lambda *a, **k: None), \
             mock.patch.object(L, "_mic_generation", lambda: self.generation), \
             mock.patch.object(L.mic_switch, "is_off", lambda: False), \
             mock.patch.object(L.liveness, "beat", lambda *a, **k: None), \
             mock.patch.object(L.sd, "InputStream", side_effect=AssertionError("microphone opened")), \
             mock.patch("core.presence.note_voice", lambda *a, **k: None), \
             mock.patch("perception.remote_input.note_voice_input", lambda *a, **k: None):
            return li.listen_once(smart_endpoint=True)


def _prompt_fragment_harness(
    first_text, decoded, *, first_conf=None, raises=None, on_decode=None, cached=True,
):
    h = Harness(hint=Harness.HINT)
    h.first_text = first_text
    h.first_confidence = first_conf
    h.decode_calls: list[tuple] = []
    li = h.li
    li._local_model = object() if cached else None

    def decode(audio, prompt, local_only=False):
        h.decode_calls.append((audio, prompt, local_only))
        if on_decode is not None:
            on_decode(h)
        if raises is not None:
            raise raises
        return decoded

    li._decode_local = decode
    return h


def _check_single_unprimed_decode(h, label):
    check(f"{label}: decode called once", len(h.decode_calls) == 1, f"calls={len(h.decode_calls)}")
    if h.decode_calls:
        audio, prompt, local_only = h.decode_calls[0]
        check(f"{label}: same segment", audio is h.seg)
        check(f"{label}: unprimed local-only", prompt == "" and local_only is True,
              repr((prompt, local_only)))


def test_prompt_fragment_redecodes_unprimed_once():
    old_conf = {"avg_logprob": -0.42, "no_speech": 0.1}
    new_conf = {"avg_logprob": -0.11, "no_speech": 0.02}
    h = _prompt_fragment_harness("Lucy Eray", ("Gerçek söz", new_conf), first_conf=old_conf)
    result = h.run()
    _check_single_unprimed_decode(h, "re-decode")
    check("re-decode: independent transcript used", result == "Gerçek söz", repr(result))
    check("re-decode: confidence updated", h.li.last_confidence == new_conf,
          repr(h.li.last_confidence))
    check("re-decode: first prompt remains primed",
          h.cap_calls[0]["prompt"] == f"{L.WHISPER_PROMPT} {Harness.HINT}",
          repr(h.cap_calls[0]["prompt"]))
    check("re-decode: no extra continuation capture",
          len(h.cap_calls) == 1 and len(h.fin_calls) == 1)


def test_prompt_fragment_empty_unprimed_result_drops():
    old_conf = {"avg_logprob": -0.42}
    new_conf = {"avg_logprob": -0.11}
    h = _prompt_fragment_harness("Eray, JARVIS", ("", new_conf), first_conf=old_conf)
    result = h.run()
    _check_single_unprimed_decode(h, "empty result")
    check("empty result: dropped by existing filter", result == "", repr(result))
    check("empty result: confidence updated", h.li.last_confidence == new_conf,
          repr(h.li.last_confidence))


def test_prompt_fragment_matching_speech_is_kept():
    old_conf = {"avg_logprob": -0.42}
    new_conf = {"avg_logprob": -0.11}
    h = _prompt_fragment_harness("Lucy Eray", ("Lucy Eray", new_conf), first_conf=old_conf)
    result = h.run()
    _check_single_unprimed_decode(h, "matching speech")
    check("matching speech: not discarded solely for prompt words",
          result == "Lucy Eray", repr(result))
    check("matching speech: confidence updated", h.li.last_confidence == new_conf,
          repr(h.li.last_confidence))


def test_prompt_fragment_requires_cached_local_model():
    old_conf = {"avg_logprob": -0.42}
    new_conf = {"avg_logprob": -0.11}
    h = _prompt_fragment_harness(
        "Lucy Eray", ("Değişmiş söz", new_conf), first_conf=old_conf, cached=False,
    )

    def fail_load(**kwargs):
        raise AssertionError("local model load attempted")

    h.li._get_local_model = fail_load
    result = h.run()
    check("no cached model: no decode", h.decode_calls == [], f"calls={len(h.decode_calls)}")
    check("no cached model: original transcript preserved",
          result == "Lucy Eray", repr(result))
    check("no cached model: original confidence preserved",
          h.li.last_confidence == old_conf, repr(h.li.last_confidence))


def test_prompt_fragment_decode_error_preserves_original():
    old_conf = {"avg_logprob": -0.42}
    new_conf = {"avg_logprob": -0.11}
    h = _prompt_fragment_harness(
        "Eray JARVIS", ("Değişmiş söz", new_conf), first_conf=old_conf,
        raises=RuntimeError("decode failed"),
    )
    with mock.patch.object(L, "_swallowed", lambda: None):
        result = h.run()
    _check_single_unprimed_decode(h, "decode error")
    check("decode error: original transcript preserved", result == "Eray JARVIS", repr(result))
    check("decode error: original confidence preserved",
          h.li.last_confidence == old_conf, repr(h.li.last_confidence))


def test_prompt_fragment_invalid_decode_result_preserves_original():
    old_conf = {"avg_logprob": -0.42}
    new_conf = {"avg_logprob": -0.11}
    cases = [
        ("none", None),
        ("empty list", []),
        ("one tuple", ("tek",)),
        ("three tuple", ("a", "b", "c")),
        ("none text", (None, new_conf)),
        ("string", "bozuk"),
    ]
    for name, decoded in cases:
        h = _prompt_fragment_harness("Eray JARVIS", decoded, first_conf=old_conf)
        result = h.run()
        _check_single_unprimed_decode(h, name)
        check(f"{name}: original transcript preserved", result == "Eray JARVIS", repr(result))
        check(f"{name}: original confidence preserved",
              h.li.last_confidence == old_conf, repr(h.li.last_confidence))


def test_prompt_fragment_mic_stale_during_decode_drops():
    old_conf = {"avg_logprob": -0.42}
    new_conf = {"avg_logprob": -0.11}
    h = _prompt_fragment_harness(
        "Lucy Eray", ("Yeni söz", new_conf), first_conf=old_conf,
        on_decode=lambda hh: setattr(hh, "generation", 8),
    )
    drop_calls = []

    def drop(**kwargs):
        drop_calls.append(kwargs)
        return "stale-dropped"

    h.li._drop_stale_audio = drop
    result = h.run()
    _check_single_unprimed_decode(h, "mic stale")
    check("mic stale: existing stale drop returned", result == "stale-dropped", repr(result))
    check("mic stale: drop called without extra args", drop_calls == [{}], repr(drop_calls))
    check("mic stale: new confidence not published",
          h.li.last_confidence == old_conf, repr(h.li.last_confidence))


def test_prompt_fragment_stop_prevents_or_preserves():
    old_conf = {"avg_logprob": -0.42}
    new_conf = {"avg_logprob": -0.11}

    h = _prompt_fragment_harness("Lucy Eray", ("Yeni söz", new_conf), first_conf=old_conf)
    h.li._stop_event.set()
    result = h.run()
    check("stop before re-decode: no decode", h.decode_calls == [],
          f"calls={len(h.decode_calls)}")
    check("stop before re-decode: original kept",
          result == "Lucy Eray" and h.li.last_confidence == old_conf, repr(result))

    h = _prompt_fragment_harness(
        "Lucy Eray", ("Yeni söz", new_conf), first_conf=old_conf,
        on_decode=lambda hh: hh.li._stop_event.set(),
    )
    result = h.run()
    _check_single_unprimed_decode(h, "stop during")
    check("stop during re-decode: original kept",
          result == "Lucy Eray" and h.li.last_confidence == old_conf, repr(result))


def test_prompt_fragment_non_triggers_skip_decode():
    old_conf = {"avg_logprob": -0.42}
    new_conf = {"avg_logprob": -0.11}
    cases = [
        ("single name", "Eray", "Eray"),
        ("single prompt token punctuation", "JARVIS!", "JARVIS!"),
        ("extra words", "Eray JARVIS yarın gelecek", "Eray JARVIS yarın gelecek"),
        ("ordinary speech", "Bugün hava güzel", "Bugün hava güzel"),
        ("non-contiguous", "Lucy yarın Eray", "Lucy yarın Eray"),
        ("full prompt rejected", L.WHISPER_PROMPT, ""),
    ]
    for name, text, expected in cases:
        h = _prompt_fragment_harness(text, ("Yeni söz", new_conf), first_conf=old_conf)
        result = h.run()
        check(f"{name}: no decode", h.decode_calls == [], f"calls={len(h.decode_calls)}")
        check(f"{name}: expected result", result == expected, repr(result))
        check(f"{name}: confidence untouched",
              h.li.last_confidence == old_conf, repr(h.li.last_confidence))


def test_prompt_fragment_dynamic_prompt():
    old_conf = {"avg_logprob": -0.42}
    new_conf = {"avg_logprob": -0.11}
    original_prompt = L.WHISPER_PROMPT
    L.WHISPER_PROMPT = "Selin, Deniz, JARVIS."
    try:
        h = _prompt_fragment_harness("Selin Deniz", ("Yeni cümle", new_conf), first_conf=old_conf)
        result = h.run()
        _check_single_unprimed_decode(h, "dynamic prompt fragment")
        check("dynamic prompt: independent result used", result == "Yeni cümle", repr(result))
        check("dynamic prompt: confidence updated",
              h.li.last_confidence == new_conf, repr(h.li.last_confidence))

        cases = [
            ("old prompt fragment ignored", "Lucy Eray", "Lucy Eray"),
            ("dynamic single name", "Selin", "Selin"),
            ("dynamic non-contiguous", "Selin yarın Deniz", "Selin yarın Deniz"),
            ("dynamic extra words", "Selin Deniz yarın gelecek", "Selin Deniz yarın gelecek"),
            ("dynamic full prompt rejected", L.WHISPER_PROMPT, ""),
        ]
        for name, text, expected in cases:
            h = _prompt_fragment_harness(
                text, ("Yeni cümle", new_conf), first_conf=old_conf,
            )
            result = h.run()
            check(f"{name}: no decode", h.decode_calls == [], f"calls={len(h.decode_calls)}")
            check(f"{name}: expected result", result == expected, repr(result))
            check(f"{name}: confidence untouched",
                  h.li.last_confidence == old_conf, repr(h.li.last_confidence))
    finally:
        L.WHISPER_PROMPT = original_prompt


def test_prompt_fragment_continuation_segments_not_redecoded():
    old_conf = {"avg_logprob": -0.42}
    new_conf = {"avg_logprob": -0.11}
    h = _prompt_fragment_harness(
        "Lucy, Eray,", ("ilk söz,", new_conf), first_conf=old_conf,
    )
    h.cont_text = "Eray JARVIS"
    result = h.run()
    _check_single_unprimed_decode(h, "continuation")
    check("continuation: first re-decode result kept",
          result == "ilk söz, Eray JARVIS", repr(result))
    check("continuation: second segment did not change confidence",
          h.li.last_confidence == new_conf, repr(h.li.last_confidence))
    check("continuation: both segments finished once",
          len(h.cap_calls) == 2 and len(h.fin_calls) == 2,
          f"cap={len(h.cap_calls)} fin={len(h.fin_calls)}")


def test_first_prompt_normal_and_continuation_prompt_empty():
    h = Harness(hint=Harness.HINT)
    li = h.li
    result = h.run()

    expected_first = f"{L.WHISPER_PROMPT} {Harness.HINT}"
    check("first capture prompt normal", h.cap_calls[0]["prompt"] == expected_first, repr(h.cap_calls[0]["prompt"]))
    check("first finish prompt normal", h.fin_calls[0]["prompt"] == expected_first, repr(h.fin_calls[0]["prompt"]))
    check("first segment flag off", h.cap_calls[0]["suppress"] is False and h.fin_calls[0]["suppress"] is False)
    check("first finish last_hint is context hint", h.fin_calls[0]["last_hint"] == Harness.HINT)
    check("continuation capture ran", len(h.cap_calls) == 2 and len(h.fin_calls) == 2)
    check("continuation capture prompt empty", h.cap_calls[1]["prompt"] == "", repr(h.cap_calls[1]["prompt"]))
    check("continuation finish prompt empty", h.fin_calls[1]["prompt"] == "", repr(h.fin_calls[1]["prompt"]))
    check("continuation flag on during capture+finish",
          h.cap_calls[1]["suppress"] is True and h.fin_calls[1]["suppress"] is True)
    check("continuation last_hint cleared in scope",
          h.cap_calls[1]["last_hint"] == "" and h.fin_calls[1]["last_hint"] == "")
    check("continuation had pending generation during capture",
          h.cap_calls[1]["pending"] == 7 and h.fin_calls[1]["pending"] is None)
    check("flag restored after continuation", getattr(li, "_suppress_prompt", False) is False)
    check("pending capture generation cleared", li._pending_capture_gen is None)
    check("last_hint stays cleared after scope", li._last_hint == "")

    combined = "Ekranda gördüğüm şey şu, Eray ve JARVIS yarın gelecek."
    check("transcript preserves every spoken word", result == combined, repr(result))
    check("spoken names preserved", "Eray" in result and "JARVIS" in result, repr(result))

    li.prompt_hint_fn = lambda: "Sonraki bağlam"
    after = li._build_prompt()
    check("prompt normal again after continuation", after == f"{L.WHISPER_PROMPT} Sonraki bağlam", repr(after))
    check("stream stub only, no device opened", h.ensure_calls == [1] and li._stream is None)


def test_first_prompt_without_hint_is_fixed_prompt():
    h = Harness(hint=None)
    result = h.run()
    check("first capture prompt fixed when no hint", h.cap_calls[0]["prompt"] == L.WHISPER_PROMPT)
    check("first finish prompt fixed when no hint", h.fin_calls[0]["prompt"] == L.WHISPER_PROMPT)
    check("continuation prompts empty without hint",
          h.cap_calls[1]["prompt"] == "" and h.fin_calls[1]["prompt"] == "")
    check("no-hint run keeps transcript", result == "Ekranda gördüğüm şey şu, Eray ve JARVIS yarın gelecek.", repr(result))


def test_break_and_stale_paths_restore_flag():
    cases = [
        ("capture None break", {"cont_mode": "none"}, Harness.FIRST_TEXT),
        ("capture str break", {"cont_mode": "str"}, Harness.FIRST_TEXT),
        ("stale return", {"cont_mode": "stale"}, "stale-dropped"),
        ("empty continuation hallucination break", {"cont_text": ""}, Harness.FIRST_TEXT),
    ]
    for name, attrs, expected in cases:
        h = Harness(hint=Harness.HINT)
        for key, value in attrs.items():
            setattr(h, key, value)
        li = h.li
        result = h.run()
        check(f"{name}: result", result == expected, f"expected={expected!r} got={result!r}")
        check(f"{name}: flag restored", getattr(li, "_suppress_prompt", False) is False)
        check(f"{name}: pending cleared", li._pending_capture_gen is None)
        check(f"{name}: continuation capture saw empty prompt",
              len(h.cap_calls) == 2 and h.cap_calls[1]["prompt"] == "" and h.cap_calls[1]["suppress"] is True)
        li.prompt_hint_fn = lambda: "Tekrar bağlam"
        check(f"{name}: later prompt normal",
              li._build_prompt() == f"{L.WHISPER_PROMPT} Tekrar bağlam")


def test_exceptions_restore_flag_and_prior_value():
    for kind in ("capture", "finish"):
        h = Harness(hint=Harness.HINT)
        if kind == "capture":
            h.fail_capture = True
        else:
            h.fail_finish = True
        li = h.li
        raised = False
        try:
            h.run()
        except RuntimeError:
            raised = True
        check(f"{kind} exception propagates", raised)
        check(f"{kind} exception restores flag", getattr(li, "_suppress_prompt", False) is False)
        check(f"{kind} exception clears pending", li._pending_capture_gen is None)
        check(f"{kind} exception emitted empty continuation prompt",
              h.cap_calls[1]["prompt"] == "" and h.cap_calls[1]["suppress"] is True)
        li.prompt_hint_fn = lambda: "Kurtarıldı"
        check(f"{kind} exception: later prompt normal",
              li._build_prompt() == f"{L.WHISPER_PROMPT} Kurtarıldı")

    # Önceki bayrak değeri True ise devam scope'u onu False'a çevirmemeli (restore = previous).
    h = Harness(hint=Harness.HINT)
    h.cont_mode = "none"
    h.li._suppress_prompt = True
    h.run()
    check("prior True flag restored after continuation break", h.li._suppress_prompt is True)
    check("all continuation paths suppressed", all(c["prompt"] == "" for c in h.cap_calls))
    h.li._suppress_prompt = False
    h.li.prompt_hint_fn = lambda: "Bağlam"
    check("flag off gives normal prompt again", h.li._build_prompt() == f"{L.WHISPER_PROMPT} Bağlam")


def main() -> int:
    for fn in (
        test_first_prompt_normal_and_continuation_prompt_empty,
        test_first_prompt_without_hint_is_fixed_prompt,
        test_break_and_stale_paths_restore_flag,
        test_exceptions_restore_flag_and_prior_value,
        test_prompt_fragment_redecodes_unprimed_once,
        test_prompt_fragment_empty_unprimed_result_drops,
        test_prompt_fragment_matching_speech_is_kept,
        test_prompt_fragment_requires_cached_local_model,
        test_prompt_fragment_decode_error_preserves_original,
        test_prompt_fragment_invalid_decode_result_preserves_original,
        test_prompt_fragment_mic_stale_during_decode_drops,
        test_prompt_fragment_stop_prevents_or_preserves,
        test_prompt_fragment_non_triggers_skip_decode,
        test_prompt_fragment_dynamic_prompt,
        test_prompt_fragment_continuation_segments_not_redecoded,
    ):
        fn()
    print("\n".join(RESULTS))
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
