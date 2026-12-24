"""After a barge-in her cut answer goes on only as she decides (2026-12-13 voice harness, mind/dialog_loop + core/live_voice).

Run 2026-12-13: "Dur bi saniye" mid-answer cut the clip in 32 ms; the understanding read it as `beklet`; ~11 s later the
loop resumed the REST of the answer verbatim as ONE 41 s clip (`push_stream(remaining)`). Code had chosen her words.
Now: he said something while her line stood cut -> when her answer is composed she gets the facts of the cut
(`live_voice.cut_facts`: sentence k of n, the unsaid draft, his words and how long ago, the spoken-medium fact) and what
she says, or nothing, is hers (`after_cut`); either way one clip per sentence. Nothing understood was said (a cough):
her own words go on where they stopped, split per sentence. A later "devam et" also goes through her, not a replay.
Reuses the real `run_voice_mode` harness of tests/ct1_addenda_test.py (fake listener, speaker, brain; no network).
Run: python tests/barge_resume_choice_test.py
"""
import importlib.util
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location("_ct1_addenda_harness_br", ROOT / "tests" / "ct1_addenda_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)   # the harness (env + helpers); its main() does not run

SORU = "Yıldızlar nasıl doğar?"
DUR = "Dur bir saniye."
DEVAM = "Devam et."
PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Speaker:
    """Records every pushed clip with its stream number; the first clip of a stream counts as said when it is cut."""
    provider = "fish"
    last = None

    def __init__(self, *a, **k):
        self.user_speaking_fn = None
        self.pushed, self.streams, self.pending, self.speaking, self.intr = [], 0, [], False, None
        _Speaker.last = self

    def is_speaking(self):
        return self.speaking

    def stop(self):
        if self.speaking and len(self.pending) > 1:
            self.intr = {"remaining": " ".join(self.pending[1:]), "spoken_part": self.pending[0], "said_n": 1,
                         "at": time.time() - 3}
        self.speaking = False

    def start_stream(self, **kw):
        self.streams += 1
        self.speaking, self.pending, self.intr = True, [], None
        return True

    def push_stream(self, s):
        self.pushed.append((self.streams, s))
        self.pending.append(s)

    def end_stream(self):
        pass

    def stream_completed(self):
        return False

    def speak(self, *a, **k):
        pass

    def get_last_interrupt(self):
        return self.intr

    def clear_last_interrupt(self):
        self.intr = None

    def resume_interrupted(self):
        return False

    def close(self):
        pass


def _run(interjection, line, main=(SORU,), devam_line=""):
    """One chat turn: three sentences stream, he cuts in (`interjection`; "" = a sound nobody understood), two more
    sentences are composed while she is cut. `line`: what `after_cut` gives back. Returns (speaker, after_cut calls,
    `_say` calls, console)."""
    from mind import dialog_loop as D

    barged, held = threading.Event(), threading.Event()
    cut_calls, said = [], []
    lines = [line, devam_line]

    def after_cut(cut, tail=(), heard=()):
        cut_calls.append({"cut": dict(cut or {}), "tail": list(tail), "heard": [dict(h) for h in heard]})
        return lines[min(len(cut_calls) - 1, 1)]

    def chat(text, kw):
        kw["on_lane"]("chat")
        for s in ("Bulut çöker.", "Ortası ısınır.", "Füzyon başlar."):
            kw["on_sentence"](s)
        H._wait(barged.is_set)
        if interjection:
            H._wait(held.is_set)   # the loop has understood his words
        else:
            H._wait(lambda: _Speaker.last.streams >= 2)   # nothing understood: her words already went on
        for s in ("Yıldız doğar.", "Milyarlarca yıl yanar."):
            kw["on_sentence"](s)
        return "Bulut çöker. Ortası ısınır. Füzyon başlar. Yıldız doğar. Milyarlarca yıl yanar."

    main_q = list(main)

    class _Listener:
        last_confidence = None

        def __init__(self, *a, **k):
            self.first = True

        def calibrate(self):
            pass

        def stop(self):
            pass

        def is_user_speaking(self):
            return False

        def listen_once(self, timeout=None, abort_event=None, wake_event=None, on_speech_start=None, **k):
            if abort_event is not None:
                if self.first and H._wait(lambda: len(_Speaker.last.pushed) >= 3):
                    self.first = False
                    on_speech_start()   # the barge reflex: her clip is cut
                    barged.set()
                    return interjection
                H._wait(abort_event.is_set, 10)
                return None
            if main_q:
                return main_q.pop(0)
            raise KeyboardInterrupt

    meanings = {SORU: H.A(anlam="yıldızların nasıl doğduğunu soruyor"),
                DUR: H.A(anlam="Eray kısa bir an beklemesini istiyor", durum_degisikligi=[{"tur": "beklet"}]),
                DEVAM: H.A(anlam="Eray kaldığı yerden devam etmesini istiyor", durum_degisikligi=[{"tur": "devam_et"}])}
    out, _heard, _calls = H._voice_run(
        list(main), meanings, [chat, lambda text, kw: (kw["on_lane"]("chat"), "")[1]], H._interrupts(),
        extra=[patch.object(D, "JarvisSpeaker", _Speaker), patch.object(D, "JarvisListener", _Listener),
               patch.object(D, "speak_live_event", side_effect=lambda *a, **k: held.set()),
               patch.object(D, "_say", side_effect=lambda sp, text, *a, **k: said.append(text)),
               patch("core.live_voice.after_cut", side_effect=after_cut)])
    return _Speaker.last, cut_calls, said, out


def facts_are_facts():
    """The fact line: where she was cut (k of n), the unsaid draft, his words with age and reading, the spoken medium;
    no length cap, no menu of moves."""
    from core.live_voice import cut_facts

    now_m, now_w = 1000.0, 5000.0
    f = cut_facts({"remaining": "Ortası ısınır. Füzyon başlar.", "spoken_part": "Bulut çöker", "said_n": 0,
                   "at": now_w - 11}, ["Yıldız doğar."],
                  [{"text": DUR, "at": now_m - 9, "gloss": "beklemesini istiyor"}], now_mono=now_m, now_wall=now_w)
    check("cevabın 3 cümlesinin 1. cümlesindeydin" in f, f"k of n: {f}")
    check("«Ortası ısınır. Füzyon başlar. Yıldız doğar.»" in f, f"the unsaid draft, tail included: {f}")
    check("«Bulut çöker»" in f and "11 sn önce" in f, f"what he heard last, how long ago: {f}")
    check(f"«{DUR}» (9 sn önce; anlaman: beklemesini istiyor)" in f, f"his words, age, reading: {f}")
    check("okunmaz, dinlenir" in f and "[SESSIZ]" in f, f"spoken-medium fact + the silent form: {f}")
    low = f.lower()
    check(not any(w in low for w in ("en fazla", "kelime", "kısa tut", "özetle", "devam et,")), f"no cap/menu: {f}")
    cut = dict(cut_word="kırmızı", spoken_part="Önce kırmızı", remaining="kırmızı olanı al.",
               last_said="Buldum.", said_n=1)
    estimated = cut_facts(cut, ["Sonra maviye bak."])
    check(estimated.count("kırmızı") == 1 and "«Önce»" in estimated and "«Buldum.»" in estimated,
          "the cut word does not appear in both the heard and remaining sections")
    check("nereye kadar duyduğu bilinmiyor" in estimated and "«kırmızı olanı al. Sonra maviye bak.»" in estimated,
          "the estimate is labelled and keeps the whole tail")
    first = cut_facts(dict(cut_word="Ada", spoken_part="Ada", remaining="Ada geldi."))
    check(first.count("Ada") == 1 and "önceki tahmini bölüm" not in first,
          "cut during first word gives no claim about an earlier prefix")
    repeated = cut_facts(dict(cut_word="çok", spoken_part="çok çok", remaining="çok yavaş."))
    check(repeated.count("çok") == 2, "real repetition survives the shared boundary")


def split_is_per_sentence():
    from voice.speaker import split_sentences

    check(split_sentences("Bir. İki? Üç... dört!\nBeş") == ["Bir.", "İki?", "Üç... dört!", "Beş"], "sentence split")


def a_hold_gets_her_choice_in_fresh_sentences():
    H._fresh()
    sp, cuts, said, out = _run(DUR, "Tamam, kısaca: yıldız doğar. Sonra uzun süre yanar.")
    check(len(cuts) == 1, f"one choice, when her answer was composed: {cuts}")
    c = cuts[0]
    check(c["cut"].get("remaining") == "Ortası ısınır. Füzyon başlar.", f"the cut reached her: {c}")
    check(c["tail"] == ["Yıldız doğar.", "Milyarlarca yıl yanar."], f"the unsaid tail reached her: {c}")
    check([h["text"] for h in c["heard"]] == [DUR] and "beklemesini" in c["heard"][0]["gloss"], f"his words: {c}")
    resumed = [s for n, s in sp.pushed if n == 2]
    check(resumed == ["Tamam, kısaca: yıldız doğar.", "Sonra uzun süre yanar."], f"her words, one clip each: {resumed}")
    check(not any("Ortası ısınır. Füzyon başlar." in s for s in resumed), "no verbatim remainder")
    check("LUCY (DEVAM) > Tamam, kısaca" in out and not said, f"logged; the answer is not voiced again: {said}")


def she_may_let_it_go_and_devam_brings_it_back_through_her():
    H._fresh()
    sp, cuts, said, out = _run(DUR, "", main=(SORU, DEVAM), devam_line="Nerede kalmıştım, yıldız doğuyordu.")
    check(sp.streams == 1 or not [s for n, s in sp.pushed if n >= 2 and s in ("Yıldız doğar.", "Ortası ısınır.")],
          f"nothing of the cut answer is replayed: {sp.pushed}")
    check("Kesilen cevaba dönmedi" in out, "her letting go is logged")
    check(len(cuts) == 2, f"'devam et' asks her again: {cuts}")
    d = cuts[1]
    check(d["cut"].get("remaining") == "Ortası ısınır. Füzyon başlar. Yıldız doğar. Milyarlarca yıl yanar.",
          f"the whole unsaid stayed a fact: {d}")
    check([h["text"] for h in d["heard"]] == [DEVAM], f"his 'devam et' reached her: {d}")
    check(said == ["Nerede kalmıştım, yıldız doğuyordu."], f"only her new words are spoken (no replay): {said}")


def a_sound_nobody_understood_resumes_her_own_words_per_sentence():
    H._fresh()
    sp, cuts, said, _out = _run("", "BU ÇAĞRILMAMALI")
    check(not cuts, f"no choice is asked when nothing was said: {cuts}")
    resumed = [s for n, s in sp.pushed if n == 2]
    check(resumed[:2] == ["Ortası ısınır.", "Füzyon başlar."], f"her words go on, one clip per sentence: {resumed}")


def main():
    for t in (facts_are_facts, split_is_per_sentence, a_hold_gets_her_choice_in_fresh_sentences,
              she_may_let_it_go_and_devam_brings_it_back_through_her,
              a_sound_nobody_understood_resumes_her_own_words_per_sentence):
        t()
    print(f"barge_resume_choice_test: {PASS} checks OK")


if __name__ == "__main__":
    main()
