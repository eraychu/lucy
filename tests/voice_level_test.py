"""Her spoken voice: one loudness for every clip, her own persistent level, the hand that changes it, the self facts that
tell her she speaks aloud, and the cleanup that keeps tags and emoji out of the TTS text. Pure arrays: no audio device,
no TTS call, no model call, no Lucy."""
from __future__ import annotations

import math
import os
import struct
import sys
import tempfile
import time
import wave
from io import BytesIO
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="lucy_voice_level_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ.pop("JARVIS_VOICE_LEVEL", None)

from core import config, preferences  # noqa: E402
from voice import loudness, self_facts  # noqa: E402

FAILS: list[str] = []
SR = 44100


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


def speechlike(amp: float, seconds: float = 1.6, seed: int = 1) -> np.ndarray:
    """Voiced bursts (a few harmonics, syllable-rate modulation) with pauses between them, peak ~= amp."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(SR * seconds)) / SR
    x = sum(np.sin(2 * np.pi * f * t) / k for k, f in enumerate((140, 280, 420, 700), start=1))
    env = np.clip(np.sin(2 * np.pi * 3.0 * t), 0, None) ** 0.7          # syllables with silent gaps
    x = x * env + 0.01 * rng.standard_normal(t.size) * env
    return (x / np.abs(x).max() * amp).astype(np.float32)


def to_wav(x: np.ndarray, data_size: int | None = None) -> bytes:
    pcm = np.clip(np.rint(x * 32767), -32768, 32767).astype("<i2").tobytes()
    n = len(pcm) if data_size is None else data_size
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", (36 + n) & 0xFFFFFFFF, b"WAVE", b"fmt ", 16, 1, 1, SR, SR * 2, 2, 16, b"data", n) + pcm


def db(a: float, b: float) -> float:
    return 20 * math.log10(a / b)


def active(wavb: bytes) -> tuple[float, float]:
    x, sr = loudness._parse_wav(wavb)
    return loudness._active_rms(x, sr), float(np.abs(x).max())


def at_rms(rms: float, seed: int = 7) -> bytes:
    """A speech-like clip whose ACTIVE-speech RMS (the figure the playback measures) is `rms`."""
    x = speechlike(0.5, seed=seed)
    k = rms / loudness._active_rms(x, SR)
    return to_wav((x * k).astype(np.float32))


def dbfs(rms: float) -> float:
    return 20 * math.log10(rms)


def test_reference_is_her_typical_level() -> None:
    """Rehearsal 2026-12-08: 81 clips measured median +4.3 dB above the old 0.118 reference, so the typical RAW Fish clip is
    0.19 (-14.4 dBFS). 2026-12-13 (Eray: "sürekli bağırıyor"): 583 logged clips came out of the playback at exactly that
    level (-14.4 dBFS, 43 % of them through the soft limiter) - a shout at any normal listening level. The raw reference stays
    (it is what `raw_db` is measured against); the OUTPUT now follows a compression curve to about -18 dBFS."""
    check("TARGET_RMS is still the typical RAW clip (0.118 * 10^(4.3/20) = 0.194 -> 0.19)",
          abs(loudness.TARGET_RMS - 0.118 * 10 ** (4.3 / 20)) < 0.01 and loudness.TARGET_RMS == 0.19, str(loudness.TARGET_RMS))
    check("her normal playback level is a conversational -18 dBFS (-17.5 .. -20), not -14.4", -20.0 <= loudness.NORMAL_OUT_DB <= -17.5,
          f"{loudness.NORMAL_OUT_DB:.2f}")
    typical = at_rms(0.19)
    out, info = loudness.condition(typical, level=100)
    check("a typical raw clip is played at her normal level (+-0.7 dB of NORMAL_OUT_DB)",
          abs(dbfs(active(out)[0]) - loudness.NORMAL_OUT_DB) < 0.7, f"{dbfs(active(out)[0]):.2f}")
    check("raw_db of the typical clip is about 0 (hotter/softer than typical is measured against it)", abs(info["raw_db"]) < 0.5,
          str(info["raw_db"]))
    check("the typical clip does not touch the limiter any more (was 43 % of the clips)", not info["limited"], str(info))
    # the logged range of the Fish clips (absolute active RMS, 12-08 + 12-12): p5 -19.2, median -14.1, p95 -11.4, max -9.4 dBFS
    outs = {}
    for name, d in (("p5", -19.2), ("median", -14.1), ("p95", -11.4), ("max", -9.4)):
        o, i = loudness.condition(at_rms(10 ** (d / 20)), level=100)
        outs[name] = dbfs(active(o)[0])
        check(f"logged clip {name} ({d} dBFS) plays at -22 .. -16.5 dBFS and without the limiter",
              -22.0 <= outs[name] <= -16.5 and not i["limited"], f"{outs[name]:.2f} {i['limited']}")
    check("a hot clip is pressed harder than a normal one (the 4.7 dB between median and max shrinks to under 2 dB)",
          0 < outs["max"] - outs["median"] < 2.0, f"{outs['max'] - outs['median']:.2f}")
    check("…but the dynamics are kept: a quieter clip still plays quieter than a hot one", outs["p5"] < outs["median"] < outs["max"])
    soft = at_rms(0.05)   # -26 dBFS: below the comfort level, a soft delivery
    out, _i = loudness.condition(soft, level=100)
    check("a clip below the comfort level (a soft delivery) is untouched, not lifted", abs(db(active(out)[0], active(soft)[0])) < 0.05)
    check("the curve never turns a clip up", all(loudness._curve_db(d) <= d + 1e-9 for d in range(-60, 1)))
    check("the curve rises with the input (a louder raw clip is never played quieter)",
          all(loudness._curve_db(d + 1) > loudness._curve_db(d) for d in range(-60, 0)))
    hot = at_rms(0.4)   # -8 dBFS: far hotter than any logged clip
    out, info = loudness.condition(hot, level=100)
    check("even a clip far hotter than any logged one stays under -15 dBFS", dbfs(active(out)[0]) < -15.0, f"{dbfs(active(out)[0]):.2f}")
    # the simulated limiter rate on the logged clips: raw peak ~0.95 at the logged level, level 100
    check("her highest setting (150) is what drives the limiter, not level 100",
          loudness.condition(at_rms(0.19), level=150)[1]["out_peak"] > loudness.condition(at_rms(0.19), level=100)[1]["out_peak"])
    # two normal clips of different strength stay different (they used to be flattened to one level)
    a, b = at_rms(0.08, seed=8), at_rms(0.19, seed=9)
    (oa, _x), (ob, _y) = loudness.condition(a, level=100), loudness.condition(b, level=100)
    check("normal clips of different strength keep their difference", dbfs(active(ob)[0]) > dbfs(active(oa)[0]) + 3.0)


def test_normalisation() -> None:
    quiet, loud = to_wav(speechlike(0.05)), to_wav(speechlike(0.95, seed=2))
    rq, rl = active(quiet)[0], active(loud)[0]
    check("the two raw clips really differ in level (>12 dB)", db(rl, rq) > 12, f"{db(rl, rq):.1f}")
    oq, iq = loudness.condition(quiet, level=100)
    ol, il = loudness.condition(loud, level=100)
    (aq, pq), (al, pl) = active(oq), active(ol)
    check("a quiet (soft) clip is NOT lifted: it stays at its own level (+-0.5 dB)", abs(db(aq, rq)) < 0.5, f"{db(aq, rq):.2f}")
    check("a quiet clip stays well below her normal level", dbfs(aq) < loudness.NORMAL_OUT_DB - 8, f"{dbfs(aq):.2f}")
    check("loud clip is pressed down to a conversational level (under -16 dBFS, above her normal)",
          loudness.NORMAL_OUT_DB < dbfs(al) < -16.0, f"{dbfs(al):.2f}")
    check("never clips (peak stays under the ceiling)", max(pq, pl) <= loudness.CEIL + 1e-3 and max(pq, pl) < 1.0, f"{pq} {pl}")
    check("the loud clip was turned DOWN, the quiet one never UP (normalisation gain <= 1.0)",
          il["gain"] < 1.0 and iq["gain"] == 1.0 and loudness.MAX_GAIN == 1.0, f"{il['gain']:.2f} {iq['gain']:.2f}")
    # a soft delivery she chose ([whisper]) keeps its softness; her level setting still scales it afterwards
    whisper = to_wav(speechlike(0.03, seed=5))
    ow, iw = loudness.condition(whisper, level=100)
    check("a whispered clip is returned at its own level, not lifted to full level", abs(db(active(ow)[0], active(whisper)[0])) < 0.5, str(iw))
    o150, _i = loudness.condition(whisper, level=150)
    check("her level setting still scales a soft clip (150% = +3.5 dB)", abs(db(active(o150)[0], active(whisper)[0]) - 3.52) < 0.5)
    check("the raw excess of a hot clip is measured (dB against her normal)", il["raw_db"] > 3 and iq["raw_db"] < -3, f"{il['raw_db']} {iq['raw_db']}")
    # a quiet clip with one sharp transient, at her highest level: the gain would push the spike far past full scale
    peaky = speechlike(0.03, seed=3)
    peaky[20000] = 0.9
    out, info = loudness.condition(to_wav(peaky), level=150)
    check("level 150 on a peaky clip is limited, not clipped", info["limited"] and active(out)[1] < 1.0 and active(out)[1] <= loudness.CEIL + 1e-3, str(info))
    # silence and garbage pass untouched
    sil = to_wav(np.zeros(SR // 2, dtype=np.float32))
    check("a silent clip is returned untouched", loudness.condition(sil)[0] == sil)
    check("garbage bytes are returned untouched and never raise", loudness.condition(b"not a wav")[0] == b"not a wav")
    # a REALLY empty data chunk (the RIFF size says the file is complete) with a chunk behind it: that chunk is not audio
    junk = b"LIST" + struct.pack("<I", 8) + b"INFOabcd"
    hdr = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(junk), b"WAVE", b"fmt ", 16, 1, 1, SR, SR * 2, 2, 16, b"data", 0)
    parsed = loudness._parse_wav(hdr + junk)
    check("an empty data chunk followed by a LIST chunk reads as no samples", parsed is not None and parsed[0].size == 0,
          str(None if parsed is None else parsed[0].size))
    # a streaming header (data size 0 / 0xFFFFFFFF) is still read, and the output has a correct header
    for sz in (0, 0xFFFFFFFF):
        o, i = loudness.condition(to_wav(speechlike(0.9), data_size=sz), level=100)
        with wave.open(BytesIO(o)) as wf:
            ok = wf.getnframes() > SR and wf.getsampwidth() == 2 and wf.getnchannels() == 1
        check(f"streaming header ({sz:#x}) is read and rewritten correctly", i is not None and ok)


def test_level_scaling() -> None:
    clip = to_wav(speechlike(0.6, seed=4))
    base = active(loudness.condition(clip, level=100)[0])[0]
    half = active(loudness.condition(clip, level=50)[0])[0]
    low = active(loudness.condition(clip, level=25)[0])[0]
    check("level 50 is half the amplitude of level 100 (-6 dB +-0.5)", abs(db(half, base) + 6.02) < 0.5, f"{db(half, base):.2f}")
    check("level 25 is quieter than 50", low < half)
    check("level_percent defaults to 100", loudness.level_percent() == 100.0)


def test_setting_persists_and_hand() -> None:
    preferences.PATH = TMP / "preferences.json"
    preferences._cache.update(sig=None, data=None)
    check("the setting exists, is prefs-writable, default 100", "voice.level" in config.SETTINGS and config.SETTINGS["voice.level"].prefs
          and config.SETTINGS["voice.level"].default == 100.0)
    out = loudness.hand(40)
    check("the hand reports before and after, verified", "doğrulandı" in out and "önce %100" in out and "şimdi %40" in out, out)
    check("the level reads back", loudness.level_percent() == 40.0)
    preferences._cache.update(sig=None, data=None)   # a restart: the file is read afresh
    check("the level survives a restart (read from the preference file)", loudness.level_percent() == 40.0)
    check("the file really holds it", '"level": 40' in preferences.PATH.read_text(encoding="utf-8"))
    nxt = active(loudness.condition(to_wav(speechlike(0.6)))[0])[0]
    full = active(loudness.condition(to_wav(speechlike(0.6)), level=100)[0])[0]
    check("the NEXT clip is played at the new level (no level passed)", abs(db(nxt, full) - db(0.4, 1.0)) < 1.0,
          f"{db(nxt, full):.2f}")
    out = loudness.hand(None)
    check("no level = read the current one", "%40" in out and "Windows" in out, out)
    check("…and with no clip measured it says so instead of inventing one", "Henüz ölçülmüş" in out, out)
    out = loudness.hand(500)
    check("out of range is refused honestly and changes nothing", out.startswith("HATA") and loudness.level_percent() == 40.0, out)
    check("a non-number is refused", loudness.hand("çok").startswith("HATA"))
    os.environ["JARVIS_VOICE_LEVEL"] = "80"
    try:
        out = loudness.hand(60)
        check("an environment override that wins is reported, not claimed as done", out.startswith("DOĞRULANAMADI"), out)
    finally:
        os.environ.pop("JARVIS_VOICE_LEVEL", None)
    # the declared hand: `system_settings action=voice` (shared tool, one more action)
    from core.arac import masaustu
    check("the tool reaches the hand", "KONUŞMA SESİ AYARLANDI" in masaustu._ayar({"action": "voice", "level": 70}, None))
    check("…and does not touch the Windows volume path", loudness.level_percent() == 70.0)
    check("effect class: reading without level is okuma", masaustu._ayar_etki({"action": "voice"}) == "okuma")
    check("effect class: setting a level is a reversible local change (gezinme)", masaustu._ayar_etki({"action": "voice", "level": 70}) == "gezinme")
    sch = [a for a in masaustu.ARACLAR if a.ad == "system_settings"][0].sema
    check("the schema offers the action", "voice" in sch["properties"]["action"]["enum"])
    loudness.hand(100)


def clip(raw_db: float, *, level: float = 100.0, limited: bool = False, sent: str = "Tamam.", expr_gain: float = 1.0, now: float,
         out_rms: float | None = None) -> None:
    """One recorded clip as the playback would write it (`out_rms` follows the real curve unless given)."""
    out = loudness.expected_out_db(raw_db, level, 1.0) if out_rms is None else dbfs(out_rms)
    loudness.record({"raw_db": raw_db, "gain": 1.0, "level": level, "judged": True, "limited": limited, "dur": 1.0,
                     "out_rms": 10 ** (out / 20), "out_peak": 0.6, "raw_peak": 0.95}, sent=sent, expr_gain=expr_gain, now=now)


def test_self_facts() -> None:
    loudness.reset_for_tests()
    preferences._cache.update(sig=None, data=None)
    check("no speaker in the process: no lines (scripts and tests are unchanged)", self_facts.fact_lines() == [])
    loudness.mark_ready()
    check("at normal level with no notable clip she is told nothing (the medium fact lives in [SESLİ MOD])",
          self_facts.fact_lines() == [])
    loudness.set_level(40)
    lines = self_facts.fact_lines()
    check("her level shows once she changed it", len(lines) == 1 and "%40" in lines[0] and "kısık ayarlı" in lines[0], str(lines))
    loudness.set_level(100)
    check("…and is gone at normal", self_facts.fact_lines() == [])
    now = time.time()
    loudness.record({"raw_db": 6.2, "gain": 0.5, "level": 100.0, "judged": True, "limited": False, "dur": 2.0,
                     "out_rms": 0.118, "out_peak": 0.6, "raw_peak": 0.95}, sent="[angry] Bak şimdi.", expr_gain=1.0, now=now)
    lines = self_facts.fact_lines(now + 5)
    check("a hot last clip is told: tone, raw excess, what the playback did (not in her first person)",
          len(lines) == 1 and "angry" in lines[0] and "6 dB" in lines[0] and "bastırıldı" in lines[0]
          and "indirdim" not in lines[0] and "az önce" in lines[0], str(lines))
    loudness.reset_for_tests(); loudness.mark_ready()
    clip(0.4, sent="[calm] Tamam.", expr_gain=0.85, now=now)
    check("a typical clip with nothing to say adds no line", self_facts.fact_lines(now + 5) == [])
    loudness.reset_for_tests(); loudness.mark_ready()
    clip(5.0, now=now)   # the hottest logged clip (-9.4 dBFS raw = +5 dB over typical raw) at level 100: pressed to about -16.9 dBFS
    lines = self_facts.fact_lines(now + 5)
    check("the hottest logged clip at level 100 is not claimed to play above normal (the curve alone does not shout)",
          not any("çalma düzeyi" in x or "belirgin yüksek çalındı" in x or "sınırlayıcı" in x for x in lines), str(lines))
    # a soft delivery stays soft under the playback: at level 150 it is still BELOW normal, so no "above normal" claim
    loudness.reset_for_tests(); loudness.mark_ready()
    loudness.set_level(150)
    clip(-8.0, level=150.0, sent="[whisper] Tamam.", now=now)
    lines = self_facts.fact_lines(now + 5)
    check("a whispered clip at level 150 is not claimed to be above normal", len(lines) == 1 and "yüksek ayarlı" in lines[0], str(lines))
    loudness.reset_for_tests(); loudness.mark_ready()
    clip(0.0, level=150.0, now=now)
    lines = self_facts.fact_lines(now + 5)
    check("a normal clip at level 150 really plays above normal: said", len(lines) == 2 and "4 dB üstündeydi" in lines[1], str(lines))
    # a run of hot sentences (what she did not see before: she denied shouting while the clips were hot)
    loudness.set_level(100)
    loudness.reset_for_tests(); loudness.mark_ready()
    for k in range(5):
        clip(0.0, level=150.0 if k % 2 else 100.0, limited=k == 3, now=now + k)
    lines = self_facts.fact_lines(now + 6)
    check("a run of loud sentences is told as a run with the limiter count",
          len(lines) == 1 and "son 5 cümleden 2 tanesi" in lines[0] and "1 tanesinde tepe sınırlayıcı" in lines[0], str(lines))
    txt = self_facts.measure_text(now + 6)
    check("the voice hand's measurement carries the mean level, the hottest and the counts",
          "5 cümle ölçüldü" in txt and "dBFS" in txt and "2 tanesi normalden belirgin yüksek" in txt and "1 tanesinde" in txt, txt)
    check("…and is plain fact: no apology, no denial", "özür" not in txt.lower() and "bağırmıyorum" not in txt.lower())
    loudness.set_level(100)
    out = loudness.hand(None)
    check("reading the voice hand returns the same measurement", "Son sözlerimin ölçümü" in out and "5 cümle ölçüldü" in out, out)
    loudness.reset_for_tests(); loudness.mark_ready()
    clip(0.0, limited=True, now=now)
    lines = self_facts.fact_lines(now + 5)
    check("one limiter hit on the last clip alone is told", len(lines) == 1 and "sınırlayıcı devreye girdi" in lines[0], str(lines))
    check("a stale run is not told", self_facts.fact_lines(now + loudness.FRESH_SEC + 5) == [])
    check("the recent window keeps at most RECENT_MAX clips",
          (loudness.reset_for_tests(), [clip(0.0, now=now + k) for k in range(20)], len(loudness.recent_clips(now + 20)))[2] == loudness.RECENT_MAX)
    loudness.reset_for_tests(); loudness.mark_ready()
    check("delivery tags are read out of the text that was sent", loudness.tags_of("[angry] Bak [pause] bu.") == ["angry", "pause"])
    clip(3.5, sent="[angry] x", now=time.time())
    from core import self_knowledge
    check("self_knowledge.facts carries the conditional voice lines", any("angry" in x and "bastırıldı" in x for x in self_knowledge.facts()))
    loudness.reset_for_tests()


def test_cleanup() -> None:
    from voice.speaker import _Clip, _tag_clip, clean_text_for_speech as c
    for fish in (True, False):
        check(f"[tavir: gecistirme] is never spoken (fish={fish})", c("Evet bakıyorum. [tavir: gecistirme]", fish) == "Evet bakıyorum.")
        check(f"[sitem: k719207] is never spoken (fish={fish})", c("Tamam. [sitem: k719207] Sonra.", fish) == "Tamam. Sonra.")
        check(f"[anim: nod, ifade: sakin] is never spoken (fish={fish})", c("[anim: nod, ifade: sakin] Merhaba Eray", fish) == "Merhaba Eray")
        check(f"emoji never reaches the TTS (fish={fish})", c("Güzel 😅 oldu 👍🏽 ❤️ ⭐ ⏰", fish) == "Güzel oldu")
        check(f"a tag family added tomorrow is stripped too (fish={fish})", c("Bak [yeni_aile: a, b] tamam", fish) == "Bak tamam")
        check(f"an unclosed control tag is dropped to the end (fish={fish})", c("Bak [mood: x, y", fish) == "Bak")
        # audit 2026-12-13 (cause 5): 12-13 07:45 she opened a reply with «[tur: sakin, kısık ses]» (a delivery note in the
        # control-tag shape); whatever the key, closed, unclosed or cut by a sentence split, it is never spoken
        check(f"[tur: sakin, kısık ses] is never spoken (fish={fish})", c("[tur: sakin, kısık ses] Selam Eray.", fish) == "Selam Eray.")
        check(f"an unknown delivery word in brackets is dropped (fish={fish})", c("Tamam [kısık ses] bakıyorum", fish) == "Tamam bakıyorum")
        check(f"a stray bracket is not spoken (fish={fish})", c("k719207] sonra [ ve", fish) == "k719207 sonra ve")
        check(f"a Markdown link keeps its words (fish={fish})", c("[şuna](http://x.y) bak", fish) == "şuna bak")
    check("a Fish delivery tag keeps its behaviour", c("Merhaba [sigh] ben [pause] buradayım", True) == "Merhaba [sigh] ben [pause] buradayım")
    check("a Turkish delivery alias still maps to the Fish tag", c("Şuna bak [bağırıyor] ha", True) == "Şuna bak [shout] ha")
    check("without Fish tags the delivery tags are dropped", c("Merhaba [sigh] ben", False) == "Merhaba ben")
    check("a time like 5:30 is not a tag", c("Saat 5:30 oldu", True) == "Saat 5:30 oldu")
    cl = _tag_clip(b"RIFFxx", "[angry] x")
    check("a synthesized clip remembers what was sent, and is still bytes", isinstance(cl, _Clip) and cl == b"RIFFxx" and cl.sent == "[angry] x"
          and _tag_clip(None, "x") is None)


def main() -> int:
    for fn in (test_reference_is_her_typical_level, test_normalisation, test_level_scaling, test_setting_persists_and_hand, test_self_facts, test_cleanup):
        print(fn.__name__)
        fn()
    print(f"\n{'FAILED: ' + ', '.join(FAILS) if FAILS else 'all ok'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
