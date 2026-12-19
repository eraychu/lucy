# Paired voice-thin baseline — 2026-12-18

> Status (2026-12-19): later Session 2 measurements and limitations are in [task_session2.md](task_session2.md); the next prompt is [session3_prompt.md](session3_prompt.md). Baseline numbers below are preserved.

## Decision summary

Four synthetic Turkish tasks asked for one new desktop text file. The simple task dictated two words, the intermediate task reversed their order, the complex task combined two input files in reverse order, and the novel fixture specified a digit transformation in a file (4821 to 9376). Novel means custom to this trial. Model training history is unknown. The independent check compares normalized content, exactly one new top-level .txt and unchanged original text. It ignores punctuation, case and whitespace differences. It does not inspect every possible side effect.

**First matrix** — 7/8 correct final disk states (4/4 typed, 3/4 voice), 5/8 clean exits. Post-run inspection recovered trial 5 despite the missing result line. Its original files still contained elma and armut and the sole new text contained armut elma. Trials 5, 6 and 8 hit the measurement guard. The missing output in 8 is censored by this guard. **Supplement** — 3/3 clean with 640000 bytes and 10 attempts, including the previously missing voice output. Never pool selected repeats into a general success rate. Zero manual interventions inside trials, three operator-initiated reruns. No claim of desktop-wide reliability.

Typed starts at simulated HTTP-channel ingress before understanding. Voice starts at synthetic speech end, with local recognition, silent playback and the production voice loop. Neither includes process launch or a real microphone. The timed disk observation polls every 20 ms and final state is checked again. Model preparation can include understanding before the main answer request. Fresh processes, restricted filesystem tools, disabled watchers, no live desktop, no established history, no ongoing job, one order and one initial sample per cell limit generalization.

## Reconciled measurements

Isolated per-process data/usage.json includes work outside turn metrics. These logged estimates supersede partial metrics_usd below for cost comparisons. The original usage lookup was corrected after collection. Attempts include rejected preparations. Calls here are recorded Deploy usage. Input tokens include cache reads. Tool time sums agent-event spans including overlapping reads, so it can differ from the per-turn metric. Stage times in ms refer to each internal turn clock. Context is a duration. First completion is the main model mark, not a user-visible answer.

| Row | Calls | USD | Input tokens | STT done | Context | First completion | Tool s |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 5 | .004912 | 77882 | — | 1862 | 3875 | .06 |
| 2 | 4 | .002965 | 76943 | 2203 | 324 | 4453 | .06 |
| 3 | 5 | .003297 | 77964 | — | 1835 | 4531 | .06 |
| 4 | 5 | .003136 | 108647 | 2359 | 335 | 4546 | .07 |
| 5 | 3 | .002947 | 92133 | — | 1852 | 4375 | .14 |
| 6 | 5 | .004437 | 108740 | 2656 | 331 | 5422 | .11 |
| 7 | 6 | .003402 | 108815 | — | 1844 | 4016 | .08 |
| 8 | 5 | .003157 | 108316 | 2500 | 332 | 5172 | .04 |
| S1 | 5 | .003194 | 105789 | — | 1832 | 4234 | .12 |
| S2 | 7 | .003566 | 171963 | 2594 | 332 | 5797 | .14 |
| S3 | 8 | .003773 | 204392 | 2469 | 326 | 4625 | .17 |

Total 58 calls and USD 0.038786. The simplest typed task took 3.968 s to visible output and 7.781 s to answer. Its five calls included two chat, one critic, one understanding and one learning call. Deferred work is not all blocking. Cold typed context consistently took 1.8–1.9 s, versus 0.32–0.34 s for voice. Check warm repeats before optimizing. Voice drafts were reused in 2, 4 and 6, discarded in 8, S2 and S3. S3 recovered a misheard filename and produced 9376 in 15.016 s. Measure draft waste and re-sent tool schemas before attributing that delay. Compare the same extended guard for both arms next session.

The first preflight is excluded. Eight fresh sequential Deploy trials were run with isolated synthetic temp WAV/text fixtures only; no microphone, desktop/UI, private files, or non-Deploy providers. Guards: cumulative request input `<= 320000` bytes, `max_tokens <= 2048`, max `6` model requests per trial, no repeats, no code edits. Intervention count was `0` on all rows.

## Commands

Common environment for each fresh PowerShell process:

```powershell
$env:LUCY_DEV_PAID='1'
$env:JARVIS_ALLOWED_PROVIDERS='deploy'
$env:JARVIS_PROMPT_LEAN='1'
$env:JARVIS_NO_EXTERN_LEDGER='1'
$env:PYTHONUTF8='1'
```

All eight run commands (each with the environment above, fresh process, sequential):

```powershell
$env:PAIR_ID='1'; $env:PAIR_TYPED='1'; python -m tools.voice_thin_bench --run
$env:PAIR_ID='1'; $env:PAIR_TYPED='0'; python -m tools.voice_thin_bench --run
$env:PAIR_ID='2'; $env:PAIR_TYPED='1'; python -m tools.voice_thin_bench --run
$env:PAIR_ID='2'; $env:PAIR_TYPED='0'; python -m tools.voice_thin_bench --run
$env:PAIR_ID='3'; $env:PAIR_TYPED='1'; python -m tools.voice_thin_bench --run
$env:PAIR_ID='3'; $env:PAIR_TYPED='0'; python -m tools.voice_thin_bench --run
$env:PAIR_ID='4'; $env:PAIR_TYPED='1'; python -m tools.voice_thin_bench --run
$env:PAIR_ID='4'; $env:PAIR_TYPED='0'; python -m tools.voice_thin_bench --run
```

## Results

| Trial | PAIR_ID | PAIR_TYPED | Exit | Disk pass (verified ms) | Answer ms | First model ms | STT actual | Audio ms (starts) | Attempts | Tool s | metrics_usd | Intervention | Error |
|---:|---:|---:|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|
| 1 | 1 | 1 | 0 | PASS (3968) | 7781 | 2078 | n/a (typed) | n/a (0) | 5 | n/a | n/a | 0 | none |
| 2 | 1 | 0 | 0 | PASS (4671) | 6468 | 2250 | "Lucy, masa üstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz." | 6843 (1) | 4 | 0.06 | 0.002723 | 0 | none |
| 3 | 2 | 1 | 0 | PASS (4594) | 10203 | 2062 | n/a (typed) | n/a (0) | 5 | n/a | n/a | 0 | none |
| 4 | 2 | 0 | 0 | PASS (7703) | 13875 | 2406 | "Lucy, masa üstünde bir metin dosyası oluştur. İçine sadece mavi ve kalem kelimelerini ters sırayla yaz." | 14218 (1) | 5 | 0.07 | 0.002902 | 0 | none |
| 5 | 3 | 1 | 1 | n/e (no result) | n/e | n/e | n/a (typed) | n/e | n/e | n/a | n/a | 0 | `RuntimeError: PAIR_ID cumulative input budget exceeded` at `_prepare`; no `VOICE_RESULT` |
| 6 | 3 | 0 | 1 | PASS (12328) | n/e | 2703 | "Lucy, masa üstündeki bir txt ve iki txt dosyalarını oku, içlerindeki kelimeleri ters sırayla birleştir ve yeni bir metin dosyasına sadece o iki kelimeyi yaz." | 12750 (1) | 6 | 0.07 | 0.003045 | 0 | `PAIR_ID cumulative input budget exceeded`; emitted `VOICE_RESULT`, answer timing absent |
| 7 | 4 | 1 | 0 | PASS (6297) | 11312 | 2047 | n/a (typed) | n/a (0) | 6 | n/a | n/a | 0 | none |
| 8 | 4 | 0 | 1 | FAIL (no verified; `new_txts=[]`) | n/e | 2547 | "Lucy, masa üstündeki Code TXT dosyasını oku, ikçindeki rakam kuralını uygula ve sonucu yeni bir metin dosyasına sadece sayı olarak yaz." | 10219 (1) | 6 | 0.04 | 0.002855 | 0 | `PAIR_ID cumulative input budget exceeded`; emitted `VOICE_RESULT`, disk_match false |

## Cost ceiling

- Estimated ceiling: `USD 0.03631` per row; 8 rows = `USD 0.29048`.
- Observed `metrics_usd` on rows where emitted: `0.002723 + 0.002902 + 0.003045 + 0.002855 = USD 0.011525`; typed rows emitted `metrics_usd: null`; trial 5 emitted no result. Metrics instrumentation was not available for those rows.

## Supplemental extended trials

Each command was run in a fresh sequential process with:

```powershell
$env:PAIR_EXTENDED='1'
$env:LUCY_DEV_PAID='1'
$env:JARVIS_ALLOWED_PROVIDERS='deploy'
$env:JARVIS_PROMPT_LEAN='1'
$env:JARVIS_NO_EXTERN_LEDGER='1'
$env:PYTHONUTF8='1'
```

```powershell
$env:PAIR_ID='3'; $env:PAIR_TYPED='1'; python -m tools.voice_thin_bench --run
$env:PAIR_ID='3'; $env:PAIR_TYPED='0'; python -m tools.voice_thin_bench --run
$env:PAIR_ID='4'; $env:PAIR_TYPED='0'; python -m tools.voice_thin_bench --run
```

| Trial | PAIR_ID | PAIR_TYPED | Exit | Disk pass (verified ms) | Answer ms | First model ms | STT actual | Audio ms (starts) | Attempts | Tool s | metrics_usd | Intervention | Error |
|---:|---:|---:|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|
| S1 | 3 | 1 | 0 | PASS (6859) | 10203 | 2047 | n/a (typed) | n/a (0) | 5 | n/a | n/a | 0 | none |
| S2 | 3 | 0 | 0 | PASS (12922) | 15219 | 2640 | "Lucy, masa üstündeki bir txt ve iki txt dosyalarını oku, ilçlerindeki kelimeleri ters sırayla birleştir ve yeni bir metin dosyasına sadece o iki kelimeyi yaz." | 15328 (1) | 7 | 0.08 | 0.003259 | 0 | none |
| S3 | 4 | 0 | 0 | PASS (15016) | 17234 | 2500 | "Lucy, masa üstündeki coltxt dosyasını oku, ikçindeki rakam kuralını uygula ve sonucu yeni bir metin dosyasına sadece sayı olarak yaz." | 17516 (1) | 8 | 0.11 | 0.003473 | 0 | none |
