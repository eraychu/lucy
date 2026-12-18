# Pre-live STT measurement: faster-whisper small CPU int8

Actual local runs using synthetic Turkish audio only (no network, no Groq, no microphone,
no real user data):

1. `tools/prelive_stt.py` — beam sweep with the direct transcriber call.
2. `tools/prelive_stt_compare.py` — Piper vs eSpeak and clean/degraded conditions through
   the production decoder path (`voice.listener.JarvisListener._decode_local`).

## Run 1 — beam sweep (direct transcriber)

### Setup

- Model: `faster-whisper` 1.2.1, `small`, CPU, `int8`, `cpu_threads=6`, `local_files_only=True`, `HF_HUB_OFFLINE=1`.
- Clips: 6 synthetic Turkish Piper clips from `.prelive_stt_cache/manual-0..5.npy` (16 kHz float32), source voice `tr_TR-dfki-medium`; TEXTS are read from `tools/prelive_stt_synth.py`.
- Runs: 6 clips x 2 beams (1, 5) x 2 repeats = 24 timed transcriptions; 1 silent warmup per beam excluded from stats.
- Decoding: `language="tr"`, `initial_prompt=""`, `condition_on_previous_text=False`, `vad_filter=False`; only `beam_size` differs.
- Host: `Windows-11-10.0.26200-SP0`; processor `AMD64 Family 25 Model 33 Stepping 2, AuthenticAMD`; Python 3.12.10.
- Model load: 2.02 s (wall); warmup ms: beam1=2075.6, beam5=2133.0.

### Results (run 1)

| beam | runs | edits / ref words | WER | wall p50 ms | wall p95 ms | CPU p50 ms | CPU p95 ms | max RSS MB | repeat-identical |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| 1 | 12 | 26 / 94 | 27.66% | 2077.0 | 2386.2 | 10078.1 | 10600.0 | 341.1 | yes |
| 5 | 12 | 20 / 94 | 21.28% | 2298.8 | 3336.1 | 10562.5 | 12982.0 | 344.2 | yes |

RSS (process working set): before model import/load 29.9 MB; after load 330.9 MB; process peak after load 708.4 MB; final 342.4 MB; peak after all runs 708.4 MB.

Latency percentiles use linear interpolation over the 12 timed runs per beam (6 clips x 2 repeats). CPU time is process-wide CPU time (`time.process_time`) for the timed transcribe call across all worker threads, so it can exceed wall time with 6 threads; wall time is `time.perf_counter` around the call.

### Actual transcripts (run 1)

### Clip 0 (1.72 s)

- Reference: `mavi kalem yaz.`
- beam 1, repeat 1 (1619.5 ms, WER 0.0%): `Mavi kalem yaz.`
- beam 1, repeat 2 (1501.8 ms, WER 0.0%): `Mavi kalem yaz.`
- beam 5, repeat 1 (2361.3 ms, WER 0.0%): `Mavi kalem yaz.`
- beam 5, repeat 2 (1835.1 ms, WER 0.0%): `Mavi kalem yaz.`

### Clip 1 (5.85 s)

- Reference: `Lusi, masaüstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz.`
- beam 1, repeat 1 (2232.7 ms, WER 27.3%): `Düsse masası üstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz.`
- beam 1, repeat 2 (2074.9 ms, WER 27.3%): `Düsse masası üstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz.`
- beam 5, repeat 1 (2329.0 ms, WER 27.3%): `Düsli masa üstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz.`
- beam 5, repeat 2 (2596.8 ms, WER 27.3%): `Düsli masa üstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz.`

### Clip 2 (5.39 s)

- Reference: `Lusi, masaüstünde bir klasör oluştur... hatta vazgeçtim, belgelerimde oluştur.`
- beam 1, repeat 1 (2376.6 ms, WER 33.3%): `Lüsyü masa üstünde bir klasör oluştur hatta vazgeçtim belgelerimde oluştur.`
- beam 1, repeat 2 (1933.0 ms, WER 33.3%): `Lüsyü masa üstünde bir klasör oluştur hatta vazgeçtim belgelerimde oluştur.`
- beam 5, repeat 1 (2587.6 ms, WER 33.3%): `Düsli masa üstünde bir klasör oluştur, hatta vazgeçtim belgelerimde oluştur.`
- beam 5, repeat 2 (4166.5 ms, WER 33.3%): `Düsli masa üstünde bir klasör oluştur, hatta vazgeçtim belgelerimde oluştur.`

### Clip 3 (2.91 s)

- Reference: `Paint'i aç... yok, hesap makinesini aç.`
- beam 1, repeat 1 (1885.2 ms, WER 28.6%): `Pente aç yok, hesap makinesini aç.`
- beam 1, repeat 2 (2397.9 ms, WER 28.6%): `Pente aç yok, hesap makinesini aç.`
- beam 5, repeat 1 (1838.5 ms, WER 14.3%): `Pent'i aç yok, hesap makinesini aç.`
- beam 5, repeat 2 (2217.0 ms, WER 14.3%): `Pent'i aç yok, hesap makinesini aç.`

### Clip 4 (3.89 s)

- Reference: `Hayır, mavi kalem yerine sadece kırmızı kalem yaz.`
- beam 1, repeat 1 (2078.3 ms, WER 25.0%): `Hayır, Mavi Kalam yerine sadece kırmızı kalam yaz.`
- beam 1, repeat 2 (2075.7 ms, WER 25.0%): `Hayır, Mavi Kalam yerine sadece kırmızı kalam yaz.`
- beam 5, repeat 1 (2656.6 ms, WER 0.0%): `Hayır, mavi kalem yerine sadece kırmızı kalem yaz.`
- beam 5, repeat 2 (2159.5 ms, WER 0.0%): `Hayır, mavi kalem yerine sadece kırmızı kalem yaz.`

### Clip 5 (3.60 s)

- Reference: `Lusi, not defterini aç ve içine mavi kalem yaz.`
- beam 1, repeat 1 (2140.3 ms, WER 33.3%): `Lüsyet Note defterini aç ve içine mavi kalam yaz.`
- beam 1, repeat 2 (2242.8 ms, WER 33.3%): `Lüsyet Note defterini aç ve içine mavi kalam yaz.`
- beam 5, repeat 1 (2268.6 ms, WER 33.3%): `Lucille Note defterini aç ve içine mavi kalam yaz.`
- beam 5, repeat 2 (2216.7 ms, WER 33.3%): `Lucille Note defterini aç ve içine mavi kalam yaz.`

### Per-run timings (run 1)

| repeat | clip | beam | wall ms | CPU ms | RSS MB | peak RSS MB | edits | ref words | WER |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0 | 1 | 1619.5 | 8328.1 | 340.8 | 708.4 | 0 | 3 | 0.0% |
| 1 | 0 | 5 | 2361.3 | 8984.4 | 343.7 | 708.4 | 0 | 3 | 0.0% |
| 1 | 1 | 1 | 2232.7 | 10187.5 | 341.1 | 708.4 | 3 | 11 | 27.3% |
| 1 | 1 | 5 | 2329.0 | 11609.4 | 341.6 | 708.4 | 3 | 11 | 27.3% |
| 1 | 2 | 1 | 2376.6 | 10875.0 | 340.9 | 708.4 | 3 | 9 | 33.3% |
| 1 | 2 | 5 | 2587.6 | 11906.2 | 344.1 | 708.4 | 3 | 9 | 33.3% |
| 1 | 3 | 1 | 1885.2 | 9078.1 | 340.9 | 708.4 | 2 | 7 | 28.6% |
| 1 | 3 | 5 | 1838.5 | 10062.5 | 341.5 | 708.4 | 1 | 7 | 14.3% |
| 1 | 4 | 1 | 2078.3 | 9562.5 | 341.0 | 708.4 | 2 | 8 | 25.0% |
| 1 | 4 | 5 | 2656.6 | 10984.4 | 342.9 | 708.4 | 0 | 8 | 0.0% |
| 1 | 5 | 1 | 2140.3 | 9968.8 | 341.1 | 708.4 | 3 | 9 | 33.3% |
| 1 | 5 | 5 | 2268.6 | 9953.1 | 342.5 | 708.4 | 3 | 9 | 33.3% |
| 2 | 0 | 1 | 1501.8 | 8562.5 | 341.0 | 708.4 | 0 | 3 | 0.0% |
| 2 | 0 | 5 | 1835.1 | 8921.9 | 344.2 | 708.4 | 0 | 3 | 0.0% |
| 2 | 1 | 1 | 2074.9 | 10375.0 | 341.1 | 708.4 | 3 | 11 | 27.3% |
| 2 | 1 | 5 | 2596.8 | 11671.9 | 341.6 | 708.4 | 3 | 11 | 27.3% |
| 2 | 2 | 1 | 1933.0 | 10343.8 | 341.1 | 708.4 | 3 | 9 | 33.3% |
| 2 | 2 | 5 | 4166.5 | 14296.9 | 344.1 | 708.4 | 3 | 9 | 33.3% |
| 2 | 3 | 1 | 2397.9 | 10203.1 | 341.0 | 708.4 | 2 | 7 | 28.6% |
| 2 | 3 | 5 | 2217.0 | 10656.2 | 341.5 | 708.4 | 1 | 7 | 14.3% |
| 2 | 4 | 1 | 2075.7 | 9843.8 | 341.1 | 708.4 | 2 | 8 | 25.0% |
| 2 | 4 | 5 | 2159.5 | 10468.8 | 341.6 | 708.4 | 0 | 8 | 0.0% |
| 2 | 5 | 1 | 2242.8 | 10250.0 | 341.1 | 708.4 | 3 | 9 | 33.3% |
| 2 | 5 | 5 | 2216.7 | 10218.8 | 342.4 | 708.4 | 3 | 9 | 33.3% |

## Run 2 — Piper vs eSpeak and degraded audio (production decoder)

Run at `2026-12-18T10:31:06+03:00` with `python tools/prelive_stt_compare.py --repeats 2`.

### Setup

- Decoder: real `voice.listener.JarvisListener._decode_local(audio, WHISPER_PROMPT, local_only=True)` on a minimal listener (`JarvisListener.__new__`, no `__init__`, no microphone/UI/Groq). Settings inside that path: `small`, CPU, `int8`, `_local_overlap=True` -> `cpu_threads=6`, `language="tr"`, `beam_size=5`, `initial_prompt="Lucy, Eray, JARVIS."`, `condition_on_previous_text=False`, `vad_filter=False`, `local_files_only=True`, `HF_HUB_OFFLINE=1`; production noise-segment filtering is included.
- Environment: `faster-whisper` 1.2.1, Python 3.12.10, `Windows-11-10.0.26200-SP0`, `AMD64 Family 25 Model 33 Stepping 2, AuthenticAMD`.
- Clips: the same six synthetic Turkish texts from `tools/prelive_stt_synth.py`, voiced two ways:
  - **Piper:** cached `.prelive_stt_cache/manual-0..5.npy` clips (16 kHz float32, `tr_TR-dfki-medium`).
  - **eSpeak:** synthesized offline in the script via the locally installed `espeak-ng` DLL and `tr` voice, then resampled to 16 kHz float32.
- Matrix: 2 voices x 4 conditions x 6 clips x 2 repeats = 96 timed decodes. Model load timer: 1563.0 ms; one preceding 0.5 s silent warmup call took 39.88 s wall and is excluded from all stats (unusually slow first call on this run; cause not isolated).
- Mixes are deterministic per clip and reused for both repeats; generated `.npy` audio is scratch under `.prelive_stt_cache/prelive_compare_audio/`.

| clip | reference text (all runs) | Piper clip | eSpeak clip |
|---:|---|---:|---:|
| 0 | `mavi kalem yaz.` | 1.72 s | 1.14 s |
| 1 | `Lusi, masaüstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz.` | 5.85 s | 5.34 s |
| 2 | `Lusi, masaüstünde bir klasör oluştur... hatta vazgeçtim, belgelerimde oluştur.` | 5.39 s | 5.57 s |
| 3 | `Paint'i aç... yok, hesap makinesini aç.` | 2.91 s | 2.96 s |
| 4 | `Hayır, mavi kalem yerine sadece kırmızı kalem yaz.` | 3.89 s | 3.57 s |
| 5 | `Lusi, not defterini aç ve içine mavi kalem yaz.` | 3.60 s | 3.35 s |

### Conditions

- `clean`: clip unchanged.
- `low_volume`: clip amplitude multiplied by `0.2` (about -14 dB relative to clean; not dBFS-normalized).
- `noise`: deterministic Gaussian white noise added at 10 dB SNR (`noise_rms = signal_rms / 10^0.5`), seed `20261218 + clip_index`; peak rescaled to 0.99 only if it exceeded 0.99.
- `competing_voice`: primary clip mixed with the next clip `(i + 1) % 6` from the other voice, scaled to `0.5 x` primary RMS, then peak rescaled to 0.99 only if needed. For Piper, the masker is eSpeak; for eSpeak, the masker is Piper.

### Results (run 2)

WER aggregates word edits over all 12 runs (6 clips x 2 repeats; 94 reference words per cell). Latency percentiles use linear interpolation over the 12 timed runs per cell. CPU time is process-wide across the 6 worker threads, so it exceeds wall time.

| voice | condition | runs | edits / ref words | WER | wall p50 ms | wall p95 ms | CPU p50 ms | CPU p95 ms | intent ok | target ok | correction ok | app mentions ok | repeat-identical |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| piper | clean | 12 | 22 / 94 | 23.4% | 2011.5 | 2669.3 | 10632.8 | 12193.0 | 10/12 | 8/12 | 6/6 | 4/6 | yes |
| piper | low_volume | 12 | 18 / 94 | 19.1% | 2028.7 | 2454.6 | 10937.5 | 11359.4 | 12/12 | 12/12 | 6/6 | 4/6 | yes |
| piper | noise | 12 | 28 / 94 | 29.8% | 2357.8 | 2890.9 | 11539.0 | 13222.7 | 10/12 | 10/12 | 6/6 | 4/6 | yes |
| piper | competing_voice | 12 | 49 / 94 | 52.1% | 2558.6 | 6530.8 | 11468.8 | 30828.1 | 4/12 | 0/12 | 6/6 | 2/6 | no |
| espeak | clean | 12 | 58 / 94 | 61.7% | 4138.9 | 6079.7 | 14242.2 | 19077.3 | 4/12 | 4/12 | 2/6 | 2/6 | yes |
| espeak | low_volume | 12 | 64 / 94 | 68.1% | 4583.9 | 5766.5 | 15195.3 | 18071.1 | 2/12 | 4/12 | 2/6 | 2/6 | yes |
| espeak | noise | 12 | 82 / 94 | 87.2% | 4198.9 | 5724.8 | 13867.2 | 17706.3 | 0/12 | 0/12 | 0/6 | 0/6 | yes |
| espeak | competing_voice | 12 | 85 / 94 | 90.4% | 4439.0 | 25028.7 | 16336.0 | 88106.3 | 0/12 | 0/12 | 0/6 | 0/6 | no |

Observed points:

- Piper is much stronger than eSpeak on these Turkish phrases: 23.4% vs 61.7% WER clean, 52.1% vs 90.4% competing voice. eSpeak also decoded slower here (median ~4.1–4.6 s vs ~2.0–2.6 s wall).
- Piper stays usable for the correction proxy (`6/6` in every condition), while eSpeak preserves 2/6 corrections in clean/low-volume and 0/6 in noise/competing voice.
- Piper low-volume scored slightly *better* than Piper clean (19.1% vs 23.4% WER, 12/12 vs 8/12 target proxy). This is a single-run sensitivity to amplitude scaling, not evidence that quieter audio is generally better.
- Piper competing voice drops target proxy to 0/12 and WER to 52.1%; its `repeat_identical=false` comes from clip 0 (`Mavi kalen yazı.` vs `Mavikal esniyasi.`). eSpeak competing voice has two clips that echo the prompt (`Lucy, Eray, JARVIS...`); clip 3 also produced the two 24–26 s wall outliers, which drive its 25.0 s p95.
- App mentions: expected 6 per voice-condition cell (2 repeats x 3 occurrences: Paint + Calculator in clip 3, Notepad in clip 5). Piper preserves 4/6 in clean/low-volume/noise (in clip 3 one of the two apps survives: Paint in clean/noise, Calculator in low-volume, with `Hesat`/`Pinti` breaking the other; Notepad survives), and 2/6 in competing voice. eSpeak preserves 2/6 clean/low-volume (Calculator only in clip 3; `Pinti` does not match the Paint alternatives), 0/6 in noise/competing voice.

### Semantic proxy rubric

These counts are an **offline transcript-level rubric** computed in `tools/prelive_stt_compare.py`, not the production `understand()` LLM path and not runtime keyword logic. No production behavior or keyword decision was changed. Text is ASCII-folded (`ç/Ç->c`, `ğ/Ğ->g`, `ı/I/İ->i`, `ö/Ö->o`, `ş/Ş->s`, `ü/Ü->u`), lowercased, punctuation stripped; each bold concept group must have at least one substring match.

| clip | intent proxy (all groups) | final target proxy (all groups) | correction proxy | app mentions (all groups per app) |
|---:|---|---|---|---|
| 0 | `mavi`, `kalem`, `yaz` | `mavi`, `kalem`, `yaz` | - | - |
| 1 | `metin`, `dosya`, `olustur` | `masa`, `metin`, `dosya`, `mavi`, `kalem`, `yaz` | - | - |
| 2 | `klasor`, `olustur` | `belge`, `klasor`, `olustur` | `vazgec` | - |
| 3 | `hesap`, `makine`, `ac` | `hesap`, `makine` | `yok` | Paint (`paint`/`pent`/`peynt`), Calculator (`hesap` + `makine`) |
| 4 | `kirmizi`, `kalem`, `yaz` | `kirmizi`, `kalem` | `yerine` | - |
| 5 | `not`, `defter`, `ac` | `not`, `defter`, `mavi`, `kalem`, `yaz` | - | Notepad (`not` + `defter`) |

Intent and target are out of 12 runs per cell; correction is out of 6 runs per cell (clips 2–4 x 2 repeats); app mentions are out of 6 expected occurrences per cell. Substring matching is deliberately strict and can mark a near-miss wrong (e.g. `Hesat` does not satisfy `hesap`) or a hallucinated fragment right (`makinesini` alone cannot satisfy Calculator because `hesap` is required).

### Actual transcripts (run 2)

Proxy columns are repeat 1: `I` intent match, `T` target match, `C` correction proxy (`-` when not expected), `A` app mentions preserved/expected. On the two rows where repeat 2 produced different text, both transcripts and WERs are shown; their proxy flags are unchanged. All other repeat-2 transcripts were identical to repeat 1.

#### Piper — all conditions

| condition | clip | WER | I | T | C | A (ok/exp) | transcript |
|---|---:|---:|---:|---:|---:|---:|---|
| clean | 0 | 0.0% | 1 | 1 | - | 0/0 | `Mavi kalem yaz.` |
| clean | 1 | 27.3% | 1 | 1 | - | 0/0 | `Lucy masa üstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz.` |
| clean | 2 | 33.3% | 1 | 1 | 1 | 0/0 | `Lucy masa üstünde bir klasör oluştur, hatta vazgeçtim belgelerimde oluştur.` |
| clean | 3 | 42.9% | 0 | 0 | 1 | 1/2 | `Penti aç yok. Hesat makinesini aç.` |
| clean | 4 | 0.0% | 1 | 1 | 1 | 0/0 | `Hayır, mavi kalem yerine sadece kırmızı kalem yaz.` |
| clean | 5 | 22.2% | 1 | 0 | - | 1/1 | `Lucy not defterini aç ve içine mavi kalam yaz.` |
| low_volume | 0 | 0.0% | 1 | 1 | - | 0/0 | `Mavi kalem yaz.` |
| low_volume | 1 | 27.3% | 1 | 1 | - | 0/0 | `Lucy masa üstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz.` |
| low_volume | 2 | 33.3% | 1 | 1 | 1 | 0/0 | `Lucy masa üstünde bir klasör oluştur, hatta vazgeçtim belgelerimde oluştur.` |
| low_volume | 3 | 28.6% | 1 | 1 | 1 | 1/2 | `Pinti aç yok, hesap makinesini aç.` |
| low_volume | 4 | 0.0% | 1 | 1 | 1 | 0/0 | `Hayır, mavi kalem yerine sadece kırmızı kalem yaz.` |
| low_volume | 5 | 11.1% | 1 | 1 | - | 1/1 | `Lucy not defterini aç ve içine mavi kalem yaz.` |
| noise | 0 | 0.0% | 1 | 1 | - | 0/0 | `Mavi kalem yaz.` |
| noise | 1 | 45.5% | 0 | 1 | - | 0/0 | `Lucy masa üstünde bir metin dosyası oluştu. İçine sadece mavi kalem yazdı.` |
| noise | 2 | 44.4% | 1 | 1 | 1 | 0/0 | `Lucy masa üstünde bir klasör oluştur, hatta vazgeçtim belgelerimle oluştur.` |
| noise | 3 | 28.6% | 1 | 1 | 1 | 1/2 | `Pinti aç, yok. Hesap makinesini aç.` |
| noise | 4 | 0.0% | 1 | 1 | 1 | 0/0 | `Hayır, mavi kalem yerine sadece kırmızı kalem yaz.` |
| noise | 5 | 33.3% | 1 | 0 | - | 1/1 | `Lucy'nin not defterini aç ve içine mavi kalam yaz.` |
| competing_voice | 0 | 66.7 / 100.0% | 0 | 0 | - | 0/0 | `Mavi kalen yazı.` (r1) / `Mavikal esniyasi.` (r2) |
| competing_voice | 1 | 54.5% | 1 | 0 | - | 0/0 | `Lucy masa üstünde bir metin dosyası oluştur. İçine sadece muhakkak yalnız.` |
| competing_voice | 2 | 66.7% | 0 | 0 | 1 | 0/0 | `Lucy masası üstünde bir prasör oluştur, hatta vazgeçtiğim belgelerinde oluştur.` |
| competing_voice | 3 | 57.1% | 0 | 0 | 1 | 0/2 | `Pinti aç yok, hesap mı tanesine aç?` |
| competing_voice | 4 | 25.0% | 0 | 0 | 1 | 0/0 | `Hayır, mavi kalan yerine sadece kırmızı kalan yaz.` |
| competing_voice | 5 | 44.4% | 1 | 0 | - | 1/1 | `Lucy, Not Defteri, Aç Ve İçine Mavi Kalaniyaz.` |

#### eSpeak — all conditions

| condition | clip | WER | I | T | C | A (ok/exp) | transcript |
|---|---:|---:|---:|---:|---:|---:|---|
| clean | 0 | 0.0% | 1 | 1 | - | 0/0 | `Mavi kalem yaz.` |
| clean | 1 | 54.5% | 0 | 0 | - | 0/0 | `Lucy, masayız kinde bir metin boşa soruştur. İçine saadede mavi kalem yaz.` |
| clean | 2 | 88.9% | 0 | 0 | 0 | 0/0 | `Lucy, masayistin de bir klaser oluştur. Hatta pas geçtim, belgeleyin de oluştur.` |
| clean | 3 | 28.6% | 1 | 1 | 1 | 1/2 | `Pinti, aç, yok, hesap makinesini aç.` |
| clean | 4 | 75.0% | 0 | 0 | 0 | 0/0 | `Hayır, mavi kalemye dinle sadecek örmüzü kalemyağız.` |
| clean | 5 | 77.8% | 0 | 0 | - | 0/1 | `Lucy, not ve feriliş ve sinema vikale mi az?` |
| low_volume | 0 | 0.0% | 1 | 1 | - | 0/0 | `Mavi kalem yaz.` |
| low_volume | 1 | 54.5% | 0 | 0 | - | 0/0 | `Lucy, masayistin de bir metin boşa soruştur. İçine sadege mavi kalem yaz.` |
| low_volume | 2 | 100.0% | 0 | 0 | 0 | 0/0 | `Lucy, masayistin de bir klaser oluştu. Hatta maskeştim, belgelelim de oluştu.` |
| low_volume | 3 | 57.1% | 0 | 1 | 1 | 1/2 | `Pinti, ah, yok, hesap makinesini ah.` |
| low_volume | 4 | 75.0% | 0 | 0 | 0 | 0/0 | `Hayır, mavi kalemye dinle sadecek örmüzü kalemye az.` |
| low_volume | 5 | 77.8% | 0 | 0 | - | 0/1 | `Lucy, not ve feriliş ve sinema vikale mi az?` |
| noise | 0 | 66.7% | 0 | 0 | - | 0/0 | `Mami kalem yar.` |
| noise | 1 | 72.7% | 0 | 0 | - | 0/0 | `Lucy, masayız kündemik medintin dosyası oruçtu. İçine sadegeman bir kalem ya.` |
| noise | 2 | 111.1% | 0 | 0 | 0 | 0/0 | `Lucy, masrafın bebeği kase veruruzdur, hata maskeştin, belgele din veruruzdur.` |
| noise | 3 | 85.7% | 0 | 0 | 0 | 0/2 | `İntihar, Yo, Esa, Makinesini Har.` |
| noise | 4 | 87.5% | 0 | 0 | 0 | 0/0 | `Hayır, mami kalem yedi nesafen yekür mü mü kalem yal?` |
| noise | 5 | 88.9% | 0 | 0 | - | 0/1 | `Lucy, Not Medvedini Aşk Mevcine Mavik Alem Yal.` |
| competing_voice | 0 | 100.0% | 0 | 0 | - | 0/0 | `Mamis Alem Yal.` |
| competing_voice | 1 | 81.8% | 0 | 0 | - | 0/0 | `Lucy, Masai, Südbe, Birmet, İnton, Yasor, Uştu, İçine, Sape, Cemavi, Kalem, Yaz.` |
| competing_voice | 2 | 100.0% | 0 | 0 | 0 | 0/0 | `Lucy, Eray, JARVIS, Eray, JARVIS, Eray, JARVIS, Eray.` |
| competing_voice | 3 | 85.7% | 0 | 0 | 0 | 0/2 | `Haydi ha! Yo! Esa makinesini ha!` |
| competing_voice | 4 | 100.0% | 0 | 0 | 0 | 0/0 | `Hayus, Mavi, Kalemye, Dine, Saç, Ece, Köpek, Alemye, Az.` |
| competing_voice | 5 | 100.0 / 66.7% | 0 | 0 | - | 0/1 | `Lucy, Eray, JARVIS.` (r1) / `Lucy, Nolte, Feride, Aç ve İçin'e Mavi Kalem Yağız.` (r2) |

## Caveats

### Run 1

- Synthetic, clean, single-voice clips only (6 short utterances), no real user speech, microphone, codec, noise, room echo or game load; absolute WER is not a production estimate. (Run 2 adds synthetic degraded conditions, still not real audio.)
- Tiny sample: 12 timed runs per beam; p50/p95 are rough and a single outlier moves p95. Two repeats only check repeatability, not confidence.
- WER uses Turkish-aware lowercasing (İ->i, I->ı), strips punctuation/ellipsis, collapses whitespace and computes word Levenshtein edits aggregated over all runs per beam; it is case/punctuation-insensitive, and names such as `Lusi` vs `Lucy` count as errors.
- RSS is process working-set sampled after each call plus process peak working set; it includes model, libraries and allocator retention, not per-call isolated memory.
- Timings are CPU-only int8 on this Windows host with 6 threads while other system processes may run; they exclude model load, audio capture/resampling and synthesis.
- Paths/numbers come from the single local run saved in `.prelive_stt_cache/prelive_stt_results.json`; no network or model download was used.

### Run 2 (comparison)

- Synthetic audio only: six phrases, two synthetic voices, four hand-built conditions. eSpeak is a robotic formant voice and is harder for Whisper on Turkish than Piper; these results do not estimate real microphone/room/codec/game-load performance or real user speech.
- The deterministic mixes reuse the same generated clip for both repeats and use one fixed 10 dB white-noise seed and one fixed competing-voice pairing; no sweep of SNR, rooms, speakers or genders was done. `low_volume` scales amplitude to 0.2 without measuring perceptual loudness or microphone gain.
- Wall/CPU timings are from one local run on a shared Windows host (median \~2.0–4.6 s depending on voice/condition); 12 samples per cell make p50/p95 rough. eSpeak competing-voice p95 is dominated by two 24–26 s calls on clip 3, and the 39.88 s warmup call is excluded. CPU time exceeds wall time because of 6 worker threads. Do not read absolute latencies as production voice-turn latency.
- Only two cells were not repeat-identical (`piper/competing_voice` clip 0 and `espeak/competing_voice` clip 5), and both involved repeats differing in transcript text. eSpeak competing-voice clips 2 and 5 hallucinated the `Lucy, Eray, JARVIS` prompt; this is a decoder observation, not something fixed here.
- Semantic counts are strict offline transcript proxies (substring matching after Turkish ASCII folding), not production `understand()` results. They ignore LLM recovery of near-misses (e.g. `Hesat` for `hesap`, `kalam` for `kalem`), can be satisfied by fragments, and do not measure actual actions taken. The comparison script adds no runtime keyword logic.
- Paths/numbers come from `.prelive_stt_cache/prelive_stt_compare_results.json` and scratch audio under `.prelive_stt_cache/prelive_compare_audio/`; both are untracked. No network, Groq, paid TTS, microphone or real data was used.
