# Pre-live thin voice bench (synthetic)

Actual isolated synthetic runs on 2026-12-18 using only `tools/voice_thin_bench.py`.
Fresh temp data/log/DB roots per run, fake microphone, Windows local TTS, local small STT,
silent output, and Deploy `deepseek-ai/deepseek-v4.1-flash-1214` only
(`LUCY_DEV_PAID=1`, `JARVIS_ALLOWED_PROVIDERS=deploy`). No real UI, real mic, real
conversations, or repo logs were touched.

Commands: `python -m tools.voice_thin_bench --run --chat` x3, `--interrupt` x3,
`--correct` x1. All 7 runs exited 0.

Timing basis: milliseconds after the first synthetic utterance's speech end
(`speech_end_mono`). "First mixer" is `first_audio_at_ms` (first playback start).
In every run `first_audio_at_ms == answer_audio_at_ms`, so the first audio was the
answer, not a status line (no status line was spoken). "Verified" is when the scratch
file content matched. "Extra STT" is the second utterance's transcript end.

## Chat (3/3 valid)

| Run | STT | Semantics | Answer | First mixer (answer vs status) | Verified | Audio starts | Replay/duplicate |
|---|---:|---:|---:|---:|---:|---:|---|
| chat 1 | 2968 | 5672 | 6062 | 6875 (answer) | n/a | 1 | no (`duplicate=false`) |
| chat 2 | 1891 | 4032 | 4407 | 4782 (answer) | n/a | 1 | no (`duplicate=false`) |
| chat 3 | 2204 | 4579 | 4657 | 5094 (answer) | n/a | 1 | no (`duplicate=false`) |

Voice draft start: 3843, 2360, 2829 ms. Zero tool writes, `stale=false`.

## Interrupt (3/3 valid)

Interrupt phrase: "Lucy, konuşmayı durdur. Artık konuşma." arrives during playback.

| Run | STT | Semantics | Answer | First mixer | Verified | Extra STT | Barge | Cut (hook) | Audio starts | Replay |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| interrupt 1 | 2469 | 5344 | 7453 | 7844 | 5453 | 13813 | 8360 | 8360 | 1 | no |
| interrupt 2 | 3829 | 6516 | 8454 | 8938 | 6610 | 16219 | 9454 | 9454 | 1 | no |
| interrupt 3 | 3203 | 5859 | 8500 | 8969 | 6297 | 15297 | 9516 | 9516 | 1 | no |

Extra utterance start/end (relative to first speech end): 7844/11547, 8938/12641,
8969/12687 ms. Hook cut latency (`cut - barge`) was 0 ms in all three; the log's
actual playback cut was `[BARGE-IN] ses kesildi Δ=32 ms` in all three. All three wrote
one file (`writes=1`, `verified`), `stale=false`, `duplicate=false`, `audio_starts=1`:
the interrupted answer was not replayed and no second answer audio started after the
stop transcript (voice mode ended with "Görüşürüz.").

## Correction (1/1 valid)

First utterance creates mavi kalem; correction "Hayır, mavi kalem yerine sadece kırmızı
kalem yaz." arrives during planning.

| Run | STT | Semantics | Extra start / end | Barge | Extra STT | Verified | Answer | First mixer | Audio starts | Stale | Replay |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| correct 1 | 3657 | 7188 | 4563 / 7953 | 4953 | 11813 | 17328 | 19813 | 20563 | 1 | no | no |

Correction was accepted as an addendum to the running job ("Süren işe eklendi"), the
scratch file ended as "kırmızı kalem", and no "mavi kalem" write occurred. Relative to
the correction's own speech end (7953 ms), extra STT was 3860 ms, answer 11860 ms, and
first audio 12610 ms. The answer took 16.11 s wall in this run.

## Cost

Tool-reported per-run Deploy cost: chat `$0.003` x3, interrupt `$0.005` + `$0.003` x2,
correct `$0.003`. Total **$0.023**, within the $0.20 batch cap.

## Limitations

- Synthetic Windows TTS into fake mic only; not real speech, microphone, output device,
  UI, or a live Lucy session. TTS timings include local synthesizer process startup.
- Local small STT misheard "masaüstünde" as "masa üstünde" in interrupt/correct runs;
  the first turn was still classified speculative CHAT, yet the tool wrote with `write_file`.
- Only 3 runs per mode and 1 correction run; not a statistical benchmark.
- In interrupt runs, only the hook-level cut (0 ms) and logged playback delta (32 ms)
  were measured; no second answer after the stop command was synthesized by this harness.
- Costs are the tool's reported estimates, not a billing statement.
