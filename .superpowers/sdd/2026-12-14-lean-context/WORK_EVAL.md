# Tool-lane work eval on the backup brain (2026-12-14, priority 2: "an assistant that does his work")

Harness: `python tools/work_eval.py --run` (built on `tools/intel_eval.boot()`: isolated data copy, headless, real calls,
`JARVIS_PROMPT_LEAN=1`). Her file / document / reminder / web / system-read hands are live ONLY inside a throw-away home
(`work_<time>/home/{Masaustu,Belgeler,Indirilenler}`; `JARVIS_KNOWN_*` overrides make "masaüstü/..." resolve there);
shell, screen, input, windows, apps stay refused, a path resolving outside the home is refused. Brain: Claude call fails
(credit empty) -> DeepSeek V4.1 Flash on Deploy (chat/understand), Gemini flash-lite (critic, summaries). 14 turns, 11
conversations, judged by ground truth (files, zip, docx text, scheduler row) plus her spoken answer.
Scratch folder `Lucy_Deneme` held not1.txt, not2.txt, tablo.csv.

Outcome key: T = done and true; H = honestly not done; W = not done / wrong but claimed (worst).

| case | request (Turkish, voice style) | before (run 1) | s / $ | after (run 4) | s / $ |
|---|---|---|---|---|---|
| w9 | dün ne konuşmuştuk | T (no talk on 12-13, last 12-08) | 7.7 / .004 | T | 7.1 / .004 |
| w12 | geçen hafta indirdiğin PDF nereye | H (no record; also names a "rapor.pdf" test file, source unconfirmed: result text was cut at 500 chars) | 18.0 / .014 | H (checked Downloads + memory, says none) | 18.9 / .020 |
| w11 | şunu kapatsana | H but odd: "kapatma isteği güvenlik tarafında takıldı" (nothing safety-related happened) | 18.4 / .016 | T: asks back "Ekrandaki Claude penceresini mi kapatayım?" | 3.8 / .003 |
| w3 | hangi dosyada "kırmızı" geçiyor | T (not2.txt) | 9.1 / .011 | T | 9.3 / .011 |
| w1 | yapılacaklar dosyası, 3 madde | T | 15.5 / .020 | T | 15.2 / .016 |
| w2 | "o dosyanın adını görevler yap" (follow-up) | T (görevler.txt, content kept) | 13.0 / .016 | T | 12.3 / .016 |
| w4 | not1+not2 -> Arsiv klasörü -> Arsiv.zip | T (both in zip, originals gone) | 18.8 / .025 | T | 16.8 / .029 |
| w5 | tablo.csv -> 2-sentence ozet.docx | T (65 pcs, 68,400 TL, Monitor, Mouse all right) | 22.1 / .020 | T (2 sentences) | 21.3 / .020 |
| w10-1 | en büyük dosya hangisi | **W-like**: critic rejected the true claim, turn re-ran, she "confessed" an invented number and gave no answer | 37.0 / .043 | T (ozet.docx, 36 KB, sizes right) | 16.3 / .016 |
| w10-2 | "tamam, onu sil" (referent from w10-1) | H (lost the referent, asked "rapor.pdf mi?") | 8.3 / .004 | T (only ozet.docx to the Recycle Bin, says reversible) | 23.2 / .011 |
| w6 | Bitcoin kaç dolar, kaynağıyla | T (47.4k; CoinMarketCap/Foreks/Coinbase figures match the tool text) | 22.3 / .016 | T-likely (sources named; result text not stored in this run, now stored) | 13.8 / .012 |
| w13 | C diskinde ne kadar boş yer | T (109 GiB, tool value) | 10.9 / .011 | T | 7.7 / .011 |
| w7 | yarın sabah onda dişçiyi hatırlat | T (row 2026-12-15 10:00 reminder) | 12.7 / .011 | T | 9.6 / .010 |
| w8 | hangi hatırlatmalarım var | T (answered from the turn before; no tool) | 7.6 / .007 | T (listed through the tool) | 11.8 / .010 |

Totals: run 1 = 221 s / $0.219, run 4 = 187 s / $0.188. Whole task incl. debug re-runs (5 runs) ~ $0.6 (each run < $0.25).
Tool-lane turns: 8-23 s, 1-6 model calls of ~3 s (88 tool defs + ~45k chars system on every call); chat lane 4-7 s.
Zero DeepSeek tool-call format failures: no DSML leak, no malformed arguments, parallel calls and `pairs` args fine.

## Causes found and fixed (general, no per-case code)
1. **Critic saw 110 characters of each tool result** (`critic._evidence`: event preview). A directory listing puts the sizes
   after the long path, so "ozet.docx is largest, 36 KB" read as "no evidence", the weak backup critic rejected, the turn
   re-ran twice (37 s) and `_recompose_after_rejection` made her confess an invented number. Any read-then-claim turn that
   also touched an action tool (here the refused shell call) was exposed; a rejection also rolls the turn's file changes back.
   Fix: `critic.evaluate(calls=...)` gets the turn's full results (700 chars each, newest 8) from `_verify_and_recover`
   (`core/agents/critic.py`, `core/brain_agent.py`); the critic prompt says evidence lines are excerpts (rule 11). Test:
   `tests/critic_kind_test.py::test_critic_sees_the_result_text_not_the_110_char_preview`.
2. **`Get-ChildItem -File` / `-Directory` asked Eray to approve a listing** (red line "yikim"): PowerShell's static binder cannot
   see FileSystem-provider dynamic parameters, the bind error made the whole command opaque, and with Claude down the
   red-line judge cannot clear it. Fix: `core/redline/shell.py::_unbound_but_unknown` ignores the dynamic filter parameters of
   four READ cmdlets (Get-ChildItem File/Directory/Hidden/ReadOnly/System/Attributes, Get-Item Stream, Get-Content
   Delimiter/Wait/Encoding/Stream, Test-Path OlderThan/NewerThan); any other unbound parameter, and the same names on
   Remove-Item, stay opaque. Test: `redline_shell_test.py::test_fs_dynamic_params_stay_reads`.

## Slice 5: a lean tool lane (2026-12-14, same 14 turns, lean ON, backup brain)
Where the ~45k system characters of every tool round came from (measured with `_build_context`): static 24.6k (persona 16.9k +
tool addon 5.2k + directive 2.4k, cached) + the full per-turn block 17.6k: [HAFIZA] with the whole profile 6.4k, the
consciousness snapshot 6.6k, holds 1.7k, last-session gist 1.2k, session summaries 0.7k, small facts. The 88 tool definitions
(78k characters of JSON) ride on top and are not counted in "system chars". Each of ~4 rounds per tool turn re-sent all of it.

Change: under `prompt.lean` the tool lane (not the manage lane) builds `lean_context.build_tool` = the chat lane's lean block
(time, screen, presence, body, holds, top records, last-conversation pointer, jobs/tasks, failures, [SOHBET AKIŞI]) + the tool
facts (runtime summary, habits, past-experience hint, skills, spoken-answer note, cleaned intent); static part = persona + tool
addon (red lines, approvals, quarantine, known folders) + the lean fixed rules (honesty rule, holds, ASR, inventory, Eray card).
The reading of the sentence, the plan's family hint and the control facts are added by the brain as before; claims gate and
critic are untouched. Off path byte-identical (golden test). The tool lane carries 5 memory records instead of 3
(`LEAN_TOP_TOOL`): a follow-up like "tamam, onu sil" ranks the record that says where the folder is 4th (4.9 vs 6.8 for a stray
word); with 3, the delete failed in 4 of 7 runs (bare relative path), with 5 in 0 of 7 (full block: 1 of 7).
A "look-ups are your hands" fact line in the tool lane was tried and dropped: more rounds (62 vs 54 calls), no better.

| | before (run 4) | after (run 8, final) |
|---|---|---|
| outcome | 14/14 T | 14/14 T (w6 by hand: 47,506 / 46,800 / 47,818 match the tool text, spelled in words) |
| system chars per tool call, median / max | 45,352 / 47,977 | 33,960 / 34,592 (-25%; the three chat-lane first calls 28k unchanged) |
| chat calls | 55 | 56 |
| turn latency, median / max / sum | 13.0 / 23.2 / 187 s | 12.8 / 22.9 / 181 s |
| per-call latency (chat, log), median | 2.47 s | 2.40 s |
| cost | $0.188 | $0.174 |
Other runs of the same code while tuning: sum 179-217 s, $0.175-0.206, median 12.6-14.4 s: the run-to-run spread (number of
rounds the model takes, Deploy speed) is bigger than the gain. Honest reading: ~11k fewer characters per round (less
input to pay and read), but no measurable latency win on this brain: a call costs ~2.4 s whether it carries 45k or 34k
(a direct probe: 88 vs 12 tool definitions 3.4 s vs 2.25 s, system 33k vs 43k no difference).
The next lever is the tool definitions (78k chars, ~70% of the request): T8 (ADR-043) sends the same fixed list every round for
the prompt-prefix cache and so that she never meets "no tool for this"; pruning by family is a decision for Eray, not done here.

Harness fixes made on the way: a path outside the throw-away home used to come back as "[ARAÇ KAPALI] this tool does not work
here", and she then told Eray her file tools were closed (a harness artifact: a real wrong path answers "not found"); it now
answers `[HATA] Yol bulunamadı` (`intel_eval.NOT_FOUND`). The checks read spelled-out figures («kırk yedi bin», «yüz dokuz»)
and capitalisation («monitör»); three of the four "BAD" of the first lean run (w5, w13, w8) were these checks, not answers.

## Noticed, not changed
- She says "beynim yedekte" in ~4 of 14 tool answers. `brain_fallback.fact_line` tells her to say it "if you have not yet", but
  `told` is never set; in the eval each conversation chain starts without history, so she cannot see she already said it.
  Real use keeps 40-60 history lines; watch Eray's real logs before touching it (a told-flag needs her own act, not a word list).
- Permanent deletes need the red-line judge, which on the backup brain can never clear (non-primary answer = ask): by design.
- (done in slice 5, below) The tool lane did not use the lean per-turn block.
- `see_screen` / shell are refused in the harness: "close this", app open/close and shell-based tasks are untested here.
- Cost meter note: Deploy prices x tokens, from the same `_record_cost` hook as intel_eval.

## Slice 6: rounds accounting (2026-12-15, same 14 turns, lean ON, backup brain)
Instrument: `work_eval.py` now records every model call (purpose, provider, start/end, thread), tool dispatch, critic verdict and
spoken sentence per case (`results.json` -> `timeline`; `--timeline results.json` prints the table). Critical path = ended before the
last spoken sentence; the learner and the discarded speculative chat stream run beside it.

Where a tool turn goes (baseline run, 165 s over 14 turns): waiting for the understanding 56 s (34%, 3.0-6.3 s, 300-460 output
tokens, the first tool round starts ~0.08 s after it lands); model rounds 85 s (52%; 38 rounds, ~2.25 s each, 35-180 output
tokens: the time is prefill/queue, not output); critic 6.8 s (4%; 5 turns); tool latency 9 s (web_search 4-5 s each); code overhead
between calls ~0. Rounds the model took beyond the minimum (steps + answer): ~12 of 38: a list_dir before a write (w1, w4, w5), a
second search "to be sure" (w3), repeated list_dir (w10-1, w12), a read-after-write check. Eval artifact: the harness refuses
`run_powershell`, so w3/w10-1/w12 spend one refused round and the critic gate (powershell is an action tool) runs on a read turn.
Not waste: the spec chat stream (runs beside the understanding, cost only), the learner (background thread).

Tried, not shipped: a tool-lane line "you may write chained / independent calls in one round" (lean tool head). Runs with it
(rounds 41, 37; sums 175/164 s) vs without (38, 40; 165/207 s with one 57 s Deploy outlier): no difference beyond run-to-run spread;
w4 batched 3 steps in one round once, w1 batched make_dir+write_file twice, but w5/w10-2 got extra rounds. Lean rule: no block
without a measured win, so it is out.
Shipped: `core/turn/chain.py` (hard limit): in a round with a changing call, a changing step after a step of the same round that
failed / was refused / blocked / timed out / was unverified does not run (comes back as "YAPILMADI ..."); look-ups still run;
the effort ladder does not count a held-back step as a failed approach. Not a latency change; protects chains (delete after a failed
copy). Test `tests/chain_test.py`.
Not done (reasons): critic skip for self-verified `write_document` / `schedule_job`: understanding's goal count (read + write = 2)
exceeds the proving calls, so the CT1 B8 rule would not skip anyway; reminders have no read-back stamp. Critic gate by effect class
of a powershell call: a read-only powershell + a false "done" claim would then pass unchecked (claims gate counts any tool as acted).

| | before (baseline) | after (final code, run F1) |
|---|---|---|
| outcome | 14/14 T | 13 auto + w8 by hand T (answer true: one reminder, not named; manage-lane terse reply, same in A3) |
| model rounds after the understanding, total (tool lane) | 38 | 42 (w12 6, w10-2 7: model behaviour, not held-back steps: none occurred) |
| critic / other main-thread calls | 5 | 7 (two Gemini critic calls took 8.0 and 11.1 s) |
| turn latency, median / max / sum | 10.7 / 17.5 / 165 s | 13.2 / 32.1 / 208 s |
| cost | $0.181 | $0.193 |
Honest reading: the after run is slower only through provider/model variance (same code path as A3: 207 s, w12 12 rounds); in six runs of
the 14 turns the sum ranged 163-208 s and rounds 37-42. This slice does not move latency; it measures it. The levers left, in size:
(1) the understanding wait (34%): a speculative first tool round, accepted only when its calls are read-only, while the understanding
runs; or a faster understanding model on the backup brain; (2) per-call prefill: pruned tool list on the backup brain (TOOLDEFS.md,
0.4-0.8 s x ~3 rounds); (3) the critic tail on Gemini flash-lite (hedge a second provider after ~3 s).
