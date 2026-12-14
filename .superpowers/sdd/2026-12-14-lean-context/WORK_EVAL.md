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

## Noticed, not changed
- She says "beynim yedekte" in ~4 of 14 tool answers. `brain_fallback.fact_line` tells her to say it "if you have not yet", but
  `told` is never set; in the eval each conversation chain starts without history, so she cannot see she already said it.
  Real use keeps 40-60 history lines; watch Eray's real logs before touching it (a told-flag needs her own act, not a word list).
- Permanent deletes need the red-line judge, which on the backup brain can never clear (non-primary answer = ask): by design.
- The tool lane does not use the lean per-turn block (`needs_tools` keeps the full context): ~45k system chars per call is
  the main latency and cost; a lean tool lane is the next speed lever.
- `see_screen` / shell are refused in the harness: "close this", app open/close and shell-based tasks are untested here.
- Cost meter note: Deploy prices x tokens, from the same `_record_cost` hook as intel_eval.
