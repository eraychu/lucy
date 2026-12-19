# Session 2 voice-thin measurement report

## Scope and method

Parsed only the three synthetic Session 2 logs: `old/ext` is a fresh rerun of Session1 code `243a280` under the extended guard on 2026-12-19 (8 samples; that code predates off/gating and telemetry, so this is not a historical/Session1 measurement), interim with telemetry and gating before lazy imports (`int`, 30 lines including one missing result), and final with telemetry and gating after lazy imports (`fin`, 30 lines). Build order was fixed old/ext → interim → final (not randomized), while ON/OFF arms were alternated within each pair/task/channel. Interim and final are separate builds and are never pooled or mixed. Total: 68 sample rows, 67 emitted `VOICE_RESULT` records.

One observation per cell. Every row was a fresh sequential process; timers start at typed ingress or synthetic speech end and exclude process launch/startup. Warm rows are also fresh processes: the target follows a same-process synthetic greeting used for priming (not a persistent pre-warmed process). Isolated synthetic text/WAV fixtures were generated per process from the scripted utterance; there is no claim of identical generated WAV bytes across runs. Deploy 1214, no microphone, GUI, live desktop, or tests. No live run or test was performed for this report. No win claim: single samples, one initial sample per cell, no repetitions, no significance claim.

Table columns: group (`old/ext` fresh extended-guard rerun of Session1 code `243a280`; `int` interim; `fin` final), `i` pair id, `ch` T/V, `flag` = `PAIR_OFF` (0 on/enabled, 1 off; old has no off switch), `exit` process code, `disk` normalized independent check, `ms v/a` verified-disk/answer ms, `att/calls` attempts vs `usage.calls`, `usd u/m` `usage.usd` / partial `metrics_usd`, `bytes m/t` `model_bytes`/`tools_bytes`, telemetry `context_ms/mcp_ms/admitted/attempted/returned/effect_verified/draft_reason`, `rej` guard rejected, `cut` barge/cut/extra/extra_end/extra_stt ms. `—` means unavailable; `n/e` means no result. `*` on old usage cells: old stored `usage.calls/usd` as 0 (unavailable), not a measured zero; old partial `metrics_usd` exists on voice rows only. In interim/final, `metrics_rows=1` and `metrics_usd` are present on emitted voice rows only; typed rows have null `metrics_usd` and `metrics_rows=0`.

The single missing interim row is `int:repeat` `i=3` T flag 0 exit 1: its line contains only `RuntimeError: PAIR_ID cumulative input budget exceeded` and no `VOICE_RESULT`. It is not a disk pass and its requests are absent from usage/purpose totals.

## Top findings

- Typed ON context median (raw rows, pair ids 1–4, `PAIR_OFF=0`, same 4 cells per build): interim 2062.5 ms (range 1953–2328) vs final 305 ms (range 297–328). This large context/timing drop did not produce a lower overall verified median (old/ext 5726.5, interim enabled 6328, final enabled 6804.5 ms).
- Default flags and tool schemas retained: there was no reliable latency win and byte/tool savings were not uniform (ON lower verified in 14/16 matched pairs, model_bytes in 11/16, tools_bytes in 11/16), so this evidence does not justify changing default flags or trimming tool schemas.
- Final repeat reached 8/8 disk PASS and 6/8 exit 0 but still had 2 guard-rejected voice rows; interim repeat had 3 guard hits: missing typed result (budget RuntimeError) plus 2 rejected voice rows, one disk PASS and one disk FAIL, so it is not 7/8 disk PASS.
- Old/ext is a fresh rerun of Session1 code `243a280` under the extended guard, not historical; Session1 narrow emitted 7 results (trial 5 recovered only offline).
- Usage totals are partial even from isolated per-process `usage.json` because a learning call may still be completing; `metrics_usd` is partial voice-row instrumentation only. No mixed or pooled samples across builds/arms are used.

## All samples

| group | i | ch | flag | exit | disk | ms v/a | att/calls | usd u/m | bytes m/t | telemetry ctx/mcp/adm/att/ret/eff/reason | rej | cut |
|---|---:|---|---:|---:|---|---|---|---|---|---|---|---|
| old/ext | 1 | T | — | 0 | PASS | 5765/8265 | 5/0* | 0*/— | — | — | — | — |
| old/ext | 1 | V | — | 0 | PASS | 4938/6453 | 4/0* | 0*/0.002752 | — | — | — | — |
| old/ext | 2 | T | — | 0 | PASS | 4750/7610 | 5/0* | 0*/— | — | — | — | — |
| old/ext | 2 | V | — | 0 | PASS | 5140/8172 | 5/0* | 0*/0.002923 | — | — | — | — |
| old/ext | 3 | T | — | 0 | PASS | 6906/11062 | 5/0* | 0*/— | — | — | — | — |
| old/ext | 3 | V | — | 0 | PASS | 12187/13843 | 7/0* | 0*/0.003344 | — | — | — | — |
| old/ext | 4 | T | — | 0 | PASS | 5688/8297 | 6/0* | 0*/— | — | — | — | — |
| old/ext | 4 | V | — | 0 | PASS | 9578/11562 | 7/0* | 0*/0.003195 | — | — | — | — |
| int:repeat | 1 | T | 0 | 0 | PASS | 4922/8000 | 5/4 | 0.004091/— | 217322/128996 | 2438/0/1/1/1/1/no_draft | N | — |
| int:repeat | 1 | V | 0 | 0 | PASS | 5500/8234 | 4/4 | 0.002963/0.002732 | 214938/128596 | 391/0/1/1/1/1/ok | N | — |
| int:repeat | 2 | T | 0 | 0 | PASS | 5968/8921 | 5/4 | 0.003094/— | 218364/128996 | 2172/0/1/1/1/1/no_draft | N | — |
| int:repeat | 2 | V | 0 | 0 | PASS | 5922/9750 | 5/5 | 0.003189/0.002927 | 306076/192894 | 375/0/2/2/2/1/ok | N | — |
| int:repeat | 3 | T | 0 | 1 | n/e | n/e | n/e | n/e | n/e | n/e | n/e | n/e |
| int:repeat | 3 | V | 0 | 1 | PASS | 9860/— | 6/5 | 0.003246/0.002951 | 305793/192894 | 343/0/4/4/4/1/ok | Y | — |
| int:repeat | 4 | T | 0 | 0 | PASS | 5688/8750 | 6/6 | 0.003501/— | 305621/193294 | 2438/0/2/2/2/1/no_draft | N | — |
| int:repeat | 4 | V | 0 | 1 | FAIL | —/— | 6/5 | 0.003147/0.002866 | 303920/192894 | 437/0/2/2/2/0/meaning | Y | — |
| int:pair | 1 | T | 0 | 0 | PASS | 5641/8656 | 5/4 | 0.003023/— | 217609/128996 | 2125/0/1/1/1/1/no_draft | N | — |
| int:pair | 1 | T | 1 | 0 | PASS | 8610/10172 | 5/5 | 0.003470/— | 233080/133326 | 407/0/1/1/1/1/no_draft | N | — |
| int:pair | 1 | V | 1 | 0 | PASS | 7719/9265 | 5/5 | 0.003507/0.003263 | 237647/133326 | 438/0/1/1/1/1/no_draft | N | — |
| int:pair | 1 | V | 0 | 0 | PASS | 6062/7750 | 4/4 | 0.002977/0.002739 | 215197/128596 | 390/0/1/1/1/1/ok | N | — |
| int:pair | 2 | T | 1 | 0 | PASS | 8625/10485 | 5/5 | 0.003017/— | 232758/133326 | 375/0/1/1/1/1/no_draft | N | — |
| int:pair | 2 | T | 0 | 0 | PASS | 5921/9156 | 5/5 | 0.003274/— | 218140/128996 | 2328/0/1/1/1/1/no_draft | N | — |
| int:pair | 2 | V | 0 | 0 | PASS | 6203/8672 | 4/4 | 0.003052/0.002802 | 215547/128596 | 375/0/1/1/1/1/ok | N | — |
| int:pair | 2 | V | 1 | 0 | PASS | 7250/10532 | 6/5 | 0.003947/0.003432 | 327776/197624 | 375/0/2/2/2/1/no_draft | N | — |
| int:pair | 3 | T | 0 | 0 | PASS | 6453/9641 | 6/6 | 0.003290/— | 306557/193294 | 1953/0/3/3/3/1/no_draft | N | — |
| int:pair | 3 | T | 1 | 0 | PASS | 12891/14735 | 8/8 | 0.003946/— | 334316/197624 | 281/0/3/3/3/1/no_draft | N | — |
| int:pair | 3 | V | 1 | 0 | PASS | 11437/13531 | 7/7 | 0.003478/0.003196 | 420512/261922 | 375/0/4/4/4/1/no_draft | N | — |
| int:pair | 3 | V | 0 | 0 | PASS | 12078/14641 | 7/7 | 0.003490/0.003219 | 485675/321490 | 375/0/4/4/4/1/meaning | N | — |
| int:pair | 4 | T | 1 | 0 | PASS | 13266/14813 | 8/8 | 0.003534/— | 332181/197624 | 297/0/2/2/2/1/no_draft | N | — |
| int:pair | 4 | T | 0 | 0 | PASS | 6875/11156 | 6/5 | 0.003154/— | 305472/193294 | 2000/0/2/2/2/1/no_draft | N | — |
| int:pair | 4 | V | 0 | 0 | PASS | 11875/14187 | 7/7 | 0.003413/0.003142 | 484544/321490 | 407/0/3/3/3/1/meaning | N | — |
| int:pair | 4 | V | 1 | 0 | PASS | 10813/12375 | 7/7 | 0.003459/0.003167 | 420026/261922 | 390/0/3/3/3/1/no_draft | N | — |
| int:warm | 1 | T | 1 | 0 | PASS | 5094/7094 | 6/6 | 0.003170/— | 244028/133326 | 2766/0/1/1/1/1/no_draft | N | — |
| int:warm | 1 | T | 0 | 0 | PASS | 2062/5187 | 7/6 | 0.003164/— | 246550/133726 | 2344/0/1/1/1/1/no_draft | N | — |
| int:pending | 1 | T | 1 | 0 | PASS | 8922/10797 | 5/5 | 0.002993/— | 232508/133326 | 453/0/1/1/1/1/no_draft | N | — |
| int:pending | 1 | T | 0 | 0 | PASS | 8421/9812 | 5/5 | 0.002965/— | 232519/133326 | 297/0/1/1/1/1/no_draft | N | — |
| int:cut | 1 | V | 1 | 0 | PASS | 7969/9328 | 6/5 | 0.003102/0.002712 | 267017/133326 | 453/0/1/1/1/1/no_draft | N | barge=10375/cut=10375/extra=9844/end=13547/xstt=16391 |
| int:cut | 1 | V | 0 | 0 | PASS | 7094/8500 | 5/5 | 0.003157/0.002742 | 244868/128596 | 422/0/1/1/1/1/ok | N | barge=9594/cut=9594/extra=8984/end=12688/xstt=15313 |
| fin:repeat | 1 | T | 0 | 0 | PASS | 5141/10625 | 5/4 | 0.004096/— | 217397/128996 | 344/0/1/1/1/1/no_draft | N | — |
| fin:repeat | 1 | V | 0 | 0 | PASS | 10297/12031 | 4/4 | 0.002992/0.002752 | 215087/128596 | 516/0/1/1/1/1/ok | N | — |
| fin:repeat | 2 | T | 0 | 0 | PASS | 4547/7406 | 5/4 | 0.002969/— | 217381/128996 | 406/0/1/1/1/1/no_draft | N | — |
| fin:repeat | 2 | V | 0 | 0 | PASS | 8516/9860 | 4/4 | 0.002989/0.002763 | 215360/128596 | 469/0/1/1/1/1/ok | N | — |
| fin:repeat | 3 | T | 0 | 0 | PASS | 8218/11765 | 6/6 | 0.003385/— | 307940/193294 | 469/0/3/3/3/1/no_draft | N | — |
| fin:repeat | 3 | V | 0 | 1 | PASS | 12281/— | 6/5 | 0.003218/0.002952 | 306156/192894 | 422/0/4/4/4/1/ok | Y | — |
| fin:repeat | 4 | T | 0 | 0 | PASS | 7109/10984 | 6/5 | 0.003158/— | 305623/193294 | 641/0/2/2/2/1/no_draft | N | — |
| fin:repeat | 4 | V | 0 | 1 | PASS | 15562/— | 6/5 | 0.003132/0.002886 | 305153/192894 | 625/0/3/3/3/1/ok | Y | — |
| fin:pair | 1 | T | 0 | 0 | PASS | 5016/7875 | 5/5 | 0.003038/— | 217211/128996 | 328/0/1/1/1/1/no_draft | N | — |
| fin:pair | 1 | T | 1 | 0 | PASS | 7610/8750 | 4/4 | 0.002949/— | 214364/128596 | 437/0/1/1/1/1/no_draft | N | — |
| fin:pair | 1 | V | 1 | 0 | PASS | 9375/10953 | 5/5 | 0.003050/0.002824 | 237167/133326 | 531/0/1/1/1/1/no_draft | N | — |
| fin:pair | 1 | V | 0 | 0 | PASS | 7703/9312 | 4/4 | 0.002972/0.002738 | 214905/128596 | 422/0/1/1/1/1/ok | N | — |
| fin:pair | 2 | T | 1 | 0 | PASS | 7203/10609 | 5/5 | 0.003169/— | 304146/192894 | 343/0/2/2/2/1/no_draft | N | — |
| fin:pair | 2 | T | 0 | 0 | PASS | 4578/7391 | 5/5 | 0.003382/— | 217614/128996 | 297/0/1/1/1/1/no_draft | N | — |
| fin:pair | 2 | V | 0 | 0 | PASS | 7015/8703 | 4/4 | 0.002966/0.002726 | 214997/128596 | 344/0/1/1/1/1/ok | N | — |
| fin:pair | 2 | V | 1 | 0 | PASS | 9015/10421 | 5/5 | 0.003071/0.002848 | 237368/133326 | 344/0/1/1/1/1/no_draft | N | — |
| fin:pair | 3 | T | 0 | 0 | PASS | 6250/9156 | 6/5 | 0.003262/— | 306976/193294 | 297/0/3/3/3/1/no_draft | N | — |
| fin:pair | 3 | T | 1 | 0 | PASS | 9907/13532 | 6/6 | 0.003388/— | 398221/257192 | 297/0/5/5/5/1/no_draft | N | — |
| fin:pair | 3 | V | 1 | 0 | PASS | 13578/15516 | 7/7 | 0.003505/0.003244 | 420650/261922 | 360/0/4/4/4/1/no_draft | N | — |
| fin:pair | 3 | V | 0 | 0 | PASS | 11859/15656 | 7/7 | 0.003600/0.003320 | 490579/321490 | 453/0/5/5/5/1/ok | N | — |
| fin:pair | 4 | T | 1 | 0 | PASS | 9891/11422 | 5/5 | 0.003153/— | 305025/192894 | 421/0/2/2/2/1/no_draft | N | — |
| fin:pair | 4 | T | 0 | 0 | PASS | 6594/9844 | 6/6 | 0.003230/— | 305720/193294 | 313/0/2/2/2/1/no_draft | N | — |
| fin:pair | 4 | V | 0 | 0 | PASS | 11671/13765 | 6/6 | 0.003283/0.003034 | 395676/257192 | 407/0/3/3/3/1/ok | N | — |
| fin:pair | 4 | V | 1 | 0 | PASS | 12672/14187 | 7/7 | 0.003461/0.003203 | 419686/261922 | 360/0/3/3/3/1/no_draft | N | — |
| fin:warm | 1 | T | 1 | 0 | PASS | 6047/7125 | 6/6 | 0.003103/— | 243715/133326 | 360/0/1/1/1/1/no_draft | N | — |
| fin:warm | 1 | T | 0 | 0 | PASS | 4313/7578 | 7/7 | 0.003266/— | 246654/133726 | 422/0/1/1/1/1/no_draft | N | — |
| fin:pending | 1 | T | 1 | 0 | PASS | 7250/9813 | 4/4 | 0.003007/— | 214760/128596 | 344/0/1/1/1/1/no_draft | N | — |
| fin:pending | 1 | T | 0 | 0 | PASS | 9438/10985 | 5/5 | 0.002994/— | 232434/133326 | 422/0/1/1/1/1/no_draft | N | — |
| fin:cut | 1 | V | 1 | 0 | PASS | 8781/12031 | 7/7 | 0.003369/0.002968 | 357418/197624 | 344/0/2/2/2/1/no_draft | N | barge=12953/cut=12953/extra=12422/end=16140/xstt=18343 |
| fin:cut | 1 | V | 0 | 0 | PASS | 7219/9625 | 5/5 | 0.003138/0.002731 | 244892/128596 | 375/0/1/1/1/1/ok | N | barge=10531/cut=10531/extra=10000/end=13703/xstt=15953 |

## Summary: old/ext (Session1 243a280 fresh extended rerun) vs interim enabled vs final enabled (same 8 cells)

Cells are pair ids 1-4, typed and voice, with `PAIR_OFF=0` and extended enabled in interim/final; old/ext is the fresh extended-guard rerun of Session1 code `243a280` (8 rows), not a historical run. Values are verified-disk median/max ms (`n` in parentheses).

| Slice | old/ext 243a280 rerun | interim enabled same 8 | final enabled same 8 |
|---|---:|---:|---:|
| all | 5726.5/12187 (8) | 6328/12078 (8) | 6804.5/11859 (8) |
| typed | 5726.5/6906 (4) | 6187/6875 (4) | 5633/6594 (4) |
| voice | 7359/12187 (4) | 9039/12078 (4) | 9687/11859 (4) |

All 24 rows were disk PASS and exit 0; interim/final enabled rows had 0 guard rejections (old/ext predates the rejection field). Answer median/max ms: old 8281/13843, interim enabled 9398.5/14641, final enabled 9234/15656. Raw-row typed ON context medians (pair ids 1–4, flag 0) were 2062.5 ms interim vs 305 ms final. Final enabled median verified latency is not lower than old overall or voice (typed median is slightly lower than old/interim); maxima are slightly lower overall. With one observation per cell this is not a win claim; the higher final median overall is negative evidence for a latency win.

## Pair on/off effects and correctness

`PAIR_OFF=0` (ON) enables the direct typed path or voice draft; `PAIR_OFF=1` (OFF) uses the non-direct/no-draft path. Each arm has 8 pair cells per build.

| Build/arm | verified med/max all | T | V | disk PASS | exit 0 | rejected | att/calls | usage USD | metrics USD partial | median model/tools bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| interim ON (flag 0) | 6328/12078 | 6187/6875 | 9039/12078 | 8/8 | 8/8 | 0 | 44/42 | 0.025673 | 0.011902 (4 rows) | 261806/161145 |
| interim OFF (flag 1) | 9719/13266 | 10758/13266 | 9266/11437 | 8/8 | 8/8 | 0 | 51/50 | 0.028358 | 0.013058 (4 rows) | 329978.5/197624 |
| final ON (flag 0) | 6804.5/11859 | 5633/6594 | 9687/11859 | 8/8 | 8/8 | 0 | 43/42 | 0.025733 | 0.011818 (4 rows) | 261667/161145 |
| final OFF (flag 1) | 9633/13578 | 8750.5/9907 | 11023.5/13578 | 8/8 | 8/8 | 0 | 44/44 | 0.025746 | 0.012119 (4 rows) | 304585.5/192894 |

All 32 emitted pair rows across both builds were disk PASS, exit 0, guard rejected 0, so correctness did not differ by arm. Across 16 matched ON/OFF pairs, ON had lower verified ms in 14/16, lower model_bytes in 11/16, and lower tools_bytes in 11/16. Median verified latency favors ON in each build and channel slice, and typed ON has lower median bytes/tools, but byte/tool savings are not uniform (complex voice ON rows can be larger). Interim OFF used more attempts/calls/USD than interim ON; final OFF was nearly identical in calls/USD to ON. These are single observations, not a general cost or speed claim.

## Raw narrow repeat vs Session1

The narrow repeat rows have `extended=false` (old narrow guard, no extended path). Session1 narrow emitted 7 results: 7/8 disk pass, 5/8 exit 0, and 3 guard hits, with trial 5's missing result recovered only by offline inspection. Here no offline recovery was done.

| Build | rows | emitted | disk PASS | exit 0 | guard hits | notes |
|---|---:|---:|---:|---:|---:|---|
| Session1 narrow | 8 | 7 (trial 5 missing, recovered offline) | 7/8 | 5/8 | 3 | historical Session1 narrow reference; trial 5 missing result recovered by offline inspection |
| interim repeat | 8 | 7 | 6/8 (6/7 emitted) | 5/8 | 3 | 3 guard hits: i3 T missing (budget RuntimeError) plus 2 rejected voice rows: i3 V rejected/draft=ok/disk=PASS; i4 V rejected/draft=meaning/disk=FAIL |
| final repeat | 8 | 8 | 8/8 | 6/8 | 2 | 2 guard-rejected voice rows: i3 V rejected/draft=ok/disk=PASS; i4 V rejected/draft=ok/disk=PASS |

Interim repeat is not a 7/8 disk pass: only 6/8 rows verified PASS, with 3 guard hits: one missing typed result due to budget RuntimeError (exit 1, unverified) plus two guard-rejected voice rows, one disk PASS and one disk FAIL. Final repeat reached 8/8 disk PASS and 8/8 emitted results with 6/8 exit 0, but two voice rows were still guard-rejected even though their disk state passed; rejection therefore did not imply disk failure, and the two builds differ in both telemetry timing and outcome. No pooling or general success rate is claimed.

## Usage, partial cost, and request purpose totals

Usage totals are from isolated per-process `usage.json`, but even `usage.json` is partial: a learning call may still be completing when the process snapshots/exits, so usage calls/USD and purpose totals are partial/lower bounds rather than guaranteed complete process totals. `metrics_usd` is partial instrumentation on emitted voice rows only. Old usage calls/USD were stored as 0 (unavailable), so old cost totals are not comparable.

| Build | emitted | attempts | usage.calls | usage USD | metrics USD partial (rows) | chat | critic | understand | learn | kirmizi_cizgi | purpose total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| old/ext | 8 | 44 | 0* | 0* | 0.012214 (4) | n/a | n/a | n/a | n/a | n/a | n/a |
| interim | 29 | 166 | 157 | 0.095813 | 0.041890 (14) | 92 | 8 | 31 | 31 | 4 | 166 |
| final | 30 | 163 | 157 | 0.096295 | 0.040989 (14) | 90 | 9 | 32 | 32 | 0 | 163 |

Interim purpose total (166) equals its emitted-row attempts (166) but omits any requests from the missing row; final purpose total (163) equals attempts (163). Both usage.json and purpose totals remain partial because learning may still be completing, so they are lower bounds. Interim includes 4 `kirmizi_cizgi` requests; final has none. Credits/draft reasons also differ by build: interim `no_draft/ok/meaning` = 20/6/3; final = 21/9/0. `mcp_ms` is 0 on every telemetry row in both builds, so there is no MCP evidence; context_ms varies widely (e.g. cold typed vs warm).

## Warm priming in budget

`warm_overhead_ms` is a separate pre-trial priming clock inside a fresh process: a synthetic greeting runs in the same process before the target, and the target follows that same-process synthetic greeting (this is not a persistent pre-warmed process). Priming model requests are included in the partial attempts, `usage.calls`, `usage.usd`, and purpose totals above (warm rows are part of the 30-row interim/final totals), but priming ms is not added to verified/answer ms; do not double-count it or read verified ms as full warm wall time.

| Build | flag | warm_overhead_ms | verified/answer | att/calls | usage USD | purposes | disk/exit/rejected |
|---|---:|---:|---|---:|---:|---|---|
| interim | 1 | 5468 | 5094/7094 | 6/6 | 0.003170 | chat=3,learn=2,understand=1 | PASS/exit 0/rej N |
| interim | 0 | 5078 | 2062/5187 | 7/6 | 0.003164 | chat=3,critic=1,learn=2,understand=1 | PASS/exit 0/rej N |
| final | 1 | 2547 | 6047/7125 | 6/6 | 0.003103 | chat=3,learn=2,understand=1 | PASS/exit 0/rej N |
| final | 0 | 2765 | 4313/7578 | 7/7 | 0.003266 | chat=3,critic=1,learn=2,understand=1 | PASS/exit 0/rej N |

All four warm rows were fresh processes and passed disk, exit 0, no rejection, with telemetry admitted/attempted/returned/effect_verified = 1/1/1/1 and tiny first-model times. Interim priming overhead (5078-5468 ms) exceeded verified ms in both rows; final overhead (2547-2765 ms) was lower but still substantial. Priming is not free in budget or warm wall time even when verified ms excludes it.

## Pending.open question is not an active job

Pending rows (typed pair 1, both flags, both builds) ran the ordinary simple task while a `pending.open` question existed; the pending question is not an active job and did not block execution.

| Build | flag | verified/answer | att/calls | usage USD | telemetry | disk/exit/rejected |
|---|---:|---|---:|---:|---|---|
| interim | 1 | 8922/10797 | 5/5 | 0.002993 | 453/0/1/1/1/1/no_draft | PASS/exit 0/rej N |
| interim | 0 | 8421/9812 | 5/5 | 0.002965 | 297/0/1/1/1/1/no_draft | PASS/exit 0/rej N |
| final | 1 | 7250/9813 | 4/4 | 0.003007 | 344/0/1/1/1/1/no_draft | PASS/exit 0/rej N |
| final | 0 | 9438/10985 | 5/5 | 0.002994 | 422/0/1/1/1/1/no_draft | PASS/exit 0/rej N |

All four pending rows passed disk, exit 0, no guard rejection, one write each, and completed the simple task. Pending was not uniformly faster than the matching pair1 typed row: interim flag0 8421 vs 5641 ms verified, flag1 8922 vs 8610; final flag0 9438 vs 5016, flag1 7250 vs 7610. This is correctness evidence for the pending condition, not a latency win.

## Cut/barge after first audio: one write

`--interrupt` cut rows are voice pair 1, both flags and both builds. They are reported separately from ordinary voice rows; each cut row verified disk before the first audio/barge, and each wrote exactly once.

| Build | flag | verified/answer | audio=extra | barge/cut | extra_end | extra_stt | writes | disk/exit/rejected |
|---|---:|---|---:|---:|---:|---:|---:|---|
| interim | 1 | 7969/9328 | 9844/9844 | 10375/10375 | 13547 | 16391 | 1 | PASS/exit 0/rej N |
| interim | 0 | 7094/8500 | 8984/8984 | 9594/9594 | 12688 | 15313 | 1 | PASS/exit 0/rej N |
| final | 1 | 8781/12031 | 12422/12422 | 12953/12953 | 16140 | 18343 | 1 | PASS/exit 0/rej N |
| final | 0 | 7219/9625 | 10000/10000 | 10531/10531 | 13703 | 15953 | 1 | PASS/exit 0/rej N |

All 4 cut rows had writes=1, disk PASS, originals unchanged, exit 0, and no guard rejection. Barge/cut landed after the first audio started (`audio=extra`, `barge=cut`), with extra end-of-audio and extra STT ms shown; the second user utterance did not produce a second write. Final cut flag1 telemetry showed admitted/attempted/returned=2/2/2 with effect_verified=1; other cut rows showed 1/1/1/1, so attempt/return counts can include the interrupted follow-up without an extra disk effect.

## Reproducibility switches

Following `docs/task_baseline.md`, each row is a fresh sequential PowerShell process. Common environment:

```powershell
$env:LUCY_DEV_PAID='1'
$env:JARVIS_ALLOWED_PROVIDERS='deploy'
$env:JARVIS_PROMPT_LEAN='1'
$env:JARVIS_NO_EXTERN_LEDGER='1'
$env:PYTHONUTF8='1'
```

- `old/ext` baseline: fresh rerun on 2026-12-19 of Session1 commit `243a280` under the extended guard with `PAIR_EXTENDED=1`, `PAIR_ID` 1-4, `PAIR_TYPED` 1/0; that code predates `PAIR_OFF`, telemetry, and bytes/purpose fields (no off switch). It is not a historical/Session1 measurement.
- Narrow repeat (`int:repeat`/`fin:repeat`): leave `PAIR_EXTENDED` unset/0 and `PAIR_WARM`/`PAIR_PENDING` unset; `PAIR_ID` 1-4, `PAIR_TYPED` 1/0, `PAIR_OFF=0`; `python -m tools.voice_thin_bench --run`.
- Pair on/off (`pair`): `PAIR_EXTENDED=1`, `PAIR_ID` 1-4, `PAIR_TYPED` 1/0, `PAIR_OFF=0` (ON) or `PAIR_OFF=1` (OFF), `PAIR_WARM`/`PAIR_PENDING` unset; `python -m tools.voice_thin_bench --run`.
- Warm (`warm`): `PAIR_EXTENDED=1`, `PAIR_ID=1`, `PAIR_TYPED=1`, `PAIR_WARM=1`, `PAIR_OFF=0` or `1`; `python -m tools.voice_thin_bench --run`.
- Pending (`pending`): `PAIR_EXTENDED=1`, `PAIR_ID=1`, `PAIR_TYPED=1`, `PAIR_PENDING=1`, `PAIR_OFF=0` or `1`; `python -m tools.voice_thin_bench --run`.
- Cut/barge (`cut`): `PAIR_EXTENDED=1`, `PAIR_ID=1`, `PAIR_TYPED=0`, `PAIR_OFF=0` or `1`, `PAIR_WARM`/`PAIR_PENDING` unset, and `python -m tools.voice_thin_bench --run --interrupt`.

Example one-flag invocation (repeat):

```powershell
$env:PAIR_ID='1'; $env:PAIR_TYPED='0'; $env:PAIR_OFF='0'; python -m tools.voice_thin_bench --run
```

## Limitations and negative evidence

- One observation per cell, one initial sample; no repeats, confidence intervals, or generalization. Build order was fixed old/ext → interim → final (not randomized); ON/OFF arms were alternated within each pair/task/channel. No win claim.
- Interim and final are separate builds: interim has telemetry/gating before lazy imports, final after; they are not mixed or pooled. Draft reasons differ (interim includes `meaning`; final does not), and final cut flag1 recorded an extra admitted/attempted/returned attempt without an extra disk effect.
- Interim repeat has 3 guard hits: one missing result due to budget RuntimeError (no verified disk for that cell) and two guard-rejected voice rows, one disk PASS (draft reason `ok`) and one disk FAIL (`effect_verified=0`, draft reason `meaning`); its usage/purpose totals omit the missing row.
- Final repeat verifies 8/8 disk with 2 guard hits (both guard-rejected voice rows) and only 6/8 clean exits; guard rejection does not always mean disk failure.
- Old/ext is a fresh rerun of Session1 commit `243a280` under the extended guard (not historical) and lacks telemetry, purposes, bytes/tools, and usable usage calls/USD (stored 0); only partial voice `metrics_usd` is comparable for cost, and typed rows have no partial metrics in any build. Session1 narrow emitted 7 results (trial 5 recovered only offline).
- Final enabled median verified latency is higher than old/ext overall and voice; typed median is slightly lower, and final typed ON context median fell to 305 ms from 2062.5 ms interim, yet final ON median verified latency was slightly higher than interim ON. Byte/tool savings for pair ON are not uniform, and final pair OFF cost was nearly equal to ON; default flags and tool schemas were retained because the evidence does not support changing them.
- Even isolated per-process `usage.json` is partial because learning may still be completing at snapshot/exit; usage calls/USD and purpose totals are lower bounds, and `metrics_usd` covers only emitted voice rows.
- Warm priming (2.5-5.5 s overhead) runs in a fresh process before target via a same-process synthetic greeting, not a pre-warmed process; primed ms is excluded from verified/answer ms but included in partial request/usage budget totals, and interim warm overhead exceeded verified ms.
- Pending was not uniformly faster than pair1 typed. Cut latency includes extra audio end and extra STT after barge; only one write occurred.
- All telemetry rows report `mcp_ms=0`; no MCP latency evidence. No live desktop, microphone, GUI, or test suite was used; synthetic logs and isolated fixtures only, with WAV fixtures regenerated per process and no claim of identical generated WAV bytes.

## Supplement: PAIR_ID=1 running-commitment check and architecture notes

Two fresh runs used the same environment with `PAIR_ID=1 PAIR_TYPED=1 PAIR_EXTENDED=1 PAIR_RUNNING=1`, changing only `PAIR_OFF` (0 then 1). Both exited 0 with disk PASS, one readback write and no duplicate; `direct=false` in both. Verified/answer ms were 11578/13015 with 4 calls (ON, `PAIR_OFF=0`) vs 20640/24500 with 5 calls (OFF, `PAIR_OFF=1`). In both arms the prior synthetic commitment's `running_id` was no longer running after the new ask; this used a ledger fixture only (no live concurrent worker). No speed comparison is claimed: both arms used the same fallback. The Session 3 handoff prompt is in `docs/session3_prompt.md`.

## Offline verification evidence

- Latest clean offline `python tests/run_all.py -j 4`: **412 pass, 0 fail, 0 timeout, 1 live pet skip** (`pet_visual_test` needs `--live`); `python tools/lint.py` passed.
- Earlier `-j 6` run had intermittent `sandbox_eval` cursor-control and `proc_handles` failures; both passed standalone. An earlier `-j 3` run had a long-job `None` failure. These intermittent results are not proof that all flakes are solved.
- Canonical-root shared mission lock is now tested in the same process; there is no cross-process guarantee.
- A/B rollback coverage used a stub critic and the actual temporary journal; only the outer `task_finished` event was tested (nested recovery emitted none).

Architecture notes (new, short):

- Ask scope roots track events for each ask; they are not execution authority.
- Attempts/contextvars propagate through `lane.pooled`.
- Nested retries share one journal id.
- Separate statuses cover admission, dispatch, return, and effects.
- File write and edit perform actual readback; tail verification uses seeks.
- Other tool effects remain unverified unless an existing action-specific check covers them; critic review is conditional, not universal.
- Speech gates are limited; no idempotency guarantee is claimed.
- Timing context: eager SDK imports were removed; import-only 7-run median was 77.38 ms.
- Report timings were measured before the final shared mission lock and nested finish-event fix; they are not timings of the final main code.
- The design is Hermes-inspired (patterns only), with no code or text copied.

Next live checks: real barge-in (microphone/playback interruption) and a real GUI postcondition. Neither is proven by these synthetic runs.
