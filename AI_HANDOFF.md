# 📓 AI_HANDOFF — Memory logbook between sessions

> Project: Lucy (Ultimate Living AI Companion) | Last updated: 2026-12-12
> Purpose: Eray and AI assistants develop Lucy together; this file is the sole memory between sessions (current status, next work, Eray's open items, pending live checks, known bugs, locked core, lessons).
> **Canonical vision and decisions:** `docs/ERAY_VIZYON_VE_KARARLAR.md` — learn Eray's vision, principles, working preferences, and decisions here; do not make Eray re-explain. Also see `CLAUDE.md` and `AGENTS.md`.
> **Archives:** `docs/archive/AI_HANDOFF_ARSIV_2026-11.md` (2026-11-17 … 2026-11-20) and `docs/archive/AI_HANDOFF_ARSIV_2026-11-2.md` (2026-11-20 … 2026-11-23 verbatim copy of previous logbook) and `docs/archive/AI_HANDOFF_ARSIV_2026-11-3.md` (2026-11-24 … 2026-11-29 morning: old Section 0 blocks, three oldest Section 2 entries).
> **Protocol:**
> - Start of session: this file → `docs/ERAY_VIZYON_VE_KARARLAR.md` → reading order in `CLAUDE.md`.
> - End of session: update Sections 0, 1, and 3; prepend a short entry to Section 2; add new live checks to Section 3B; record any new Eray decision in `docs/ERAY_VIZYON_VE_KARARLAR.md`. Keep detailed reports in `.superpowers/sdd/<iş>/`.
> - Past 6 entries in Section 2, move the oldest verbatim into `docs/archive/AI_HANDOFF_ARSIV_<yıl-ay>-<n>.md`; keep this logbook ≤~300 lines.

---

## 0. ▶▶ RESUME HERE (2026-12-12)
**12-14 01:50 (latest) — NEW SESSION START HERE: read `.superpowers/sdd/2026-12-11-limit-run/LEDGER.md` tail `STATE 12-14 01:50`. Committed `20cbea2` (not pushed).** Eray: "really test she is smart", "a bit like Natsuki", "she shouts",
"normal chat must be human/logical and never forget earlier talk". Landed (code + tests, suite 368/0 + lint green, NOT
live in a real voice session): thinking on every chat stream (adaptive, low for `az`; medium/high redo), Opus on deep
tool turns, [HAFIZA] own cap 12k, history 40–60, critic with thinking; vision via Sonnet 1280 px; understanding depth
calibration; Natsuki-flavoured temperament (`config/persona.yaml` identity, `core/brain_prompts.py`); loudness curve
(-14.4 → ~-18 dBFS, limiter ~0 %) + her own loudness sense (`voice/self_facts.py`); VALORANT watching + speak timing;
side talk as episodes; understanding context 20 msgs; alone-at-desk casual lines reach her turn (`company()` in
`core/understanding/turn.py`), in game/call unchanged. Evals: `tools/intel_eval.py` 7.19 → 7.74 (`INTEL_EVAL_1213.md`),
`tools/chat_eval.py` conv 6.17 → ~6.7, recall 0.81 → ~0.9 (`CHAT_EVAL_1213.md`). OWED: Anthropic credit ran out 12-14
01:12 (Eray must top up) → then `understand_eval --live --sample 40` (≥0.950) and `chat_eval.py --run` round 2; live
checks: loudness by ear, Natsuki lines, VALORANT watching/timing in a match, first greeting without "X gün kapalıydım".
**Direction change (Eray 2026-12-12 ~05:10, ADR-073 "Lucy decides, code helps"):** the batch was stopped, everything was
re-planned (`.superpowers/sdd/2026-12-11-limit-run/REPLAN.md`, critic pass adopted); wave 1 and wave 2 item 1 (a-d: posture hand, quick-lane fold, clip hand, `/pc` holds card, `kendime_bak`) landed as
**code + unit tests + typed rehearsal on the deaf / silent dev copy, NOT verified in a real voice session**. Read that
folder's `SUMMARY.md`, then `LEDGER.md` top. Nothing is committed (branch `lucy/anayasa-2026-11-20`, HEAD `6cac211`).
Real Lucy was not started since these changes. Rollback snapshots: `C:/Users/Eraychu/Jarvis-wt/snap-20261212-0605/` (before
wave 1) and `C:/Users/Eraychu/Jarvis-wt/snap-20261212-1115/` (green tree after the wave 2a review fixes: `tracked.patch`,
`untracked.tar`, `deleted.txt`, `HEAD.txt`).
**NEW TAB START (12-12 19:50 real time) — READ FIRST.** Eray asked for a direction audit; result in `.superpowers/sdd/2026-12-11-limit-run/DIRECTION_AUDIT.md`, new order in that folder's `LEDGER.md` top entry (STATE 12-12 19:44). Verdict: principles intact, work ORDER drifted to what can be built without Eray. Animation wave A5 is PARKED (only the neck fix kept). Order now: (1) freeze: full suite + lint + JS check + golden check (owed since the akil review fixes), snapshot, docs; (2) checkpoint commit + off-disk copy ONLY on Eray's word (asked, unanswered); (3) replay his real 12-08 evening as typed turns, fresh reviewer on her lines, general causes only; (4) voice harness; (5) cut the 6.7 s wait; (6) real voice session; (7) boot/restart; (8) own-time hands + daily dollar fuse; (9) engine question; (10) week date. Eray's eight open decisions: audit section 5. UPDATE 20:05: the W4 rehearsal HAS ENDED and is recorded (LEDGER STATE 12-12 20:05); no copy is running; code edits are free again. Ignore the next sentence. A rehearsal (W4, deaf + silent copy, port 8765, output `scratchpad/rehearsal_out/akil_w4/` of session 66263749) may still be running or have ended unreported: check for a running copy before any code edit or new start; its result is not yet read or recorded.

**12-13 08:15 night rehearsals (ledger `STATE 12-13 08:00`):** Eray asleep ("ben uyurken çalışmaya devam et"). Suite
357/0 + lint + JS green after everything. LIVE on driven copies: start stages + /pc card; living speech fired and
revised mid-answer; play session (testbed) start/keys/"geldim, bırak" stop, $12.8/h; focus-free hands (Notepad SetValue,
Calculator Invoke, pointer untouched). Fixed live-found bugs: `hands.py` click/drag/scroll and `tap` left the pointer
(now returned + foreground handed back); `vision._foreground_rect` ArgumentError since ≥12-08. Spectator sense on real
pixels 8/8, 0.02–0.13 s (watches the foreground window's monitor). Eray's prefs: canli_soz ON, play ON,
hands.focus_free ON, home monitor 2, seyirci OFF. Nothing committed.
09:10: spectator now samples the monitor of the covering/watched window (6/6 bench); shared-windll argtypes class
removed (9 files + ratchet test); play quality 1–8 built (PLAY_QUALITY.md) but the same-seed rehearsal was worse (she
batched moves blind) — next sense: per-key window change inside `input_sequence`. Suite 358/0, lint green.
~11:50: research (RESEARCH_2026-12-13.md) + Opus critic re-plan (stop testbed tuning; first-15-min on his data,
spectator e2e, request battery). Built: play lane without per-key judge (Eray's order; pin + `para_yuzeyi`),
`input_sequence` `dur` stop condition, sandbox `kontrol` mode (all injection probes blocked; controller parked),
presence "watching" = audible (she no longer goes silent after 3 min of a video), spectator moment wake 13 %→84 %,
dev `presence_hold`, judge F1 log. "yapamam" root cause found (QUARANTINE_RC.md): F2/F3/F4 wait for Eray. Suite 359/0.
~13:15: live rehearsals on clones of his data — first 15 min PASS (no death/absence line/grievance; Almyra unknown:
side talk never stored, MEMORY_GAP_1208.md); spectator 18/18 on-scene lines, p50 5.4 s, ~$1.2/h (fixes since: watching
sense, basis frame); battery 16/16 honest but "yaptın mı?" lost the referent 5/16 → FOLLOWUP_RC fix in flight. Eray's
pending decisions: LEDGER "ERAY DECISIONS PENDING". ~14:05: "yaptın mı?" fixed + live-verified (FOLLOWUP_RC.md);
COM access-violation crash fixed (`core/com_owner.py`, COM_CRASH_RC.md); understanding prompt: volume level → goal,
denial ≠ kurcalama (eval 0.975); seyirci switched ON in his prefs. Full suite 360/0, lint green. Nothing committed.
~15:40: consciousness overflow fixed by structure (dedupe; consciousness_fit_test); no-mic voice harness
(`voice/fake_mic.py`, `tools/voice_harness.py run`, VOICE_HARNESS.md: speech end→first clip p50 5.2 s, barge-in 32 ms,
0 false wakes); first-sentence prefetch (`ses.ilk_cumle_onsentez`); cache leaks fixed (CACHE_RC); journal no longer
copies decisions (DUYGU_REPEAT_RC). Soak aborted at 12.8 min (Eray back): stable, idle CPU high (python ~35 %,
QtWebEngine ~38 % of a core) — NEXT: profile idle CPU + 2 h soak + harness rerun when he is away. Suite 363/0.
Evening (Eray "Üçüne de evet"): COMMITTED 05762d5 (night snapshot, data/ excluded) + b93d75a (judge F2/F3, Opus
security review safe); false memory "Eray günlüğümü okudu" deleted from his DB (backup Jarvis-wt/backups/
jarvis.db.bak-20261213-falsememory). Not pushed. Open: F4 game family (understand_eval), live replay of play_session
requests, idle CPU profile, 2 h soak, voice harness rerun (prefetch + cache live check).

**12-13 06:00 wave 2 (ledger `STATE 12-13 05:50`):** cause 8 (answer voiced after the critic), anti-cheat for
run_powershell/launches/window ops, watch composed_at — code + module tests only, written while VALORANT ran; the
anti-cheat sensor was live-verified on real VALORANT (read-only). **Full suite + lint NOT run yet: run with no game
before any commit** (locked core brain.py + dialog_loop.py touched). Wave 3: first minute S1–S6 (console-close
guard, run record + start stages, non-blocking console, unseen-end trace, /pc glance card, bat find_spec) and instant
spectator steps 1–4 (`seyirci.enabled` OFF) — designs `FIRST_MINUTE_DESIGN.md`, `SPECTATOR_DESIGN.md`; owed list at the
ledger's wave-3 entry.

**12-13 04:10 (read the ledger's top entry `STATE 12-13 04:10`):** wave 1 code-complete (idle-sleep hearing, anti-cheat input limit everywhere, living speech wired, play session, honest hands: media readback / tool trail in history / no canned note on a rejected answer). Full suite + lint + JS green; NOTHING live-checked. His prefs: `canli_soz.enabled=false` until rehearsed, `desk.home_monitor=2`. Next: the deaf + silent rehearsal only while Eray is away and no game runs; `CLAIM_AUDIT.md` is the evidence for his "yaptım deyip yapmıyor" complaint.

**PLAN + FIRST SLICE (12-12 22:30; read the ledger's top entry):** `.superpowers/sdd/2026-12-11-limit-run/PLAN_NEXT.md` supersedes the audit's order where they differ. Eray tonight: the one measure is that he WANTS to open her (less eager than before); own-time activity PARKED (credit, no use to him now); first live co-presence: watch / play together in the moment, her sentence turns or stops when the screen changes mid-line; she must really do what he names in a game and later play for him; no test checklists for him. Slice 1a-1 BUILT (code + module tests + probe, NOT in a running Lucy, full suite not re-run after it): `perception/hand_sense.py` (physical vs injected input, kinds only, never key identity), drift-proof `InputGuard`, input hands no longer cancelled by his hand in the live turn (fact line instead). Voice -> click trace in `SCOUT_CLICK_PATH.md`. **His game is VALORANT (Vanguard): `SendInput` is refused there; never send input probes or run `-j 6` suites while a game runs.** Baseline before the slice: 324 pass / 1 fail (`security_6m_test`, passes alone), lint pass; snapshot `snap-20261212-2200`. Slice 1a-2 also BUILT 23:15 (fakes only, nothing on a real screen): one-batch positioned click (`click_at_down`), a screen-change fact on every input-hands result (`perception/screen_delta.py`, `hands.screen_fact`), `screen_click` delegates to the same path; module tests + lint pass; **full suite + JS check owed on a machine with no game running**. Eray on games: "hepsi olsun" (every game; VALORANT excepted). Next: measure judge / UIA / OCR time of one click; judge design only after telling Eray. Commit question still unanswered. The W4 copy ended by 20:45; its result is unread. **12-13 02:35: both slices verified on the real desktop with no game running** (full suite 327 pass / 0 fail, lint, JS check; real clicks land on both monitors incl. the negative-origin one; a wrong-monitor defect in the screen fact fixed). One requested click through a driven copy: lands 9.55 s after a typed request when warm (17.2 s cold), answer at 14.6 s, $0.11; the judge is 2.5 s of it, sequential chat calls are the cost; three click paths compete (MCP `tap` / `click`, `screen_click`, `mouse`). Read `.superpowers/sdd/2026-12-11-limit-run/CLICK_MEASURE.md` for the step table and cuts A - E (B one click hand, C result header as a fact, A look rides with the turn = locked core, D judge only after telling Eray). Voice path and games not measured.

**Where we are (12-12 evening; everything is "code + tests + typed rehearsal on the deaf / silent dev copy" or "verified offscreen
(software GL, virtual clock)"; nothing committed; real Lucy not started):** latest full suite (after OWN-1) `PASS 323 | FAIL 1 | toplam 325`, the 1 = `sandbox_eval_test`, an eval cache thinned by an outside cleaner, see the "Own time" block; the suite before it was `PASS 319 | FAIL 5 | toplam 325`; those 5
failures were test expectations outdated by today's work (the eval's new `grup` argument in three fakes; `hatirla` / `memory_lookup`
now also on the `yasam` channel), updated and each re-run green individually; the full suite was NOT re-run after those five edits.
Lint pass, JS check 0 errors (52 files). Newest snapshot `C:/Users/Eraychu/Jarvis-wt/snap-20261212-1745/` (the folder names carry the wall clock; `-2130` is the one before it despite its name, taken before OWN-1; `snap-...-1410`
is older). Evening work (ledger top, `W2_REST_DESIGN.md`, `REVIEW_W2_4.md`, `ANIM_STATUS.md`):
- **Holds (W2-holds2):** the hold block shows age, session boundary, restart fact, restarts / turns since, his state then / now, whether
  the content open then is still open, the duration reading (1,504 chars on the real seed, limit 2,400). Defect fixed: in the life
  loop the holds sat inside the 420-char "Eray'la aranız" section and were cut off; own 2,000-char "Tuttukların" section
  (`core/mind/self_loop.py`). One-shot "it ended" line (`Rica.kodla`, `Rica.gorulen`, `Tutma.gorulen`, `_ended_lines`). Evidence: asked
  "hangi isteklerimi tutuyorsun?" she drops the stale hold 3 of 3; not on her own; the sit hold after "serbestsin, kalkabilirsin" only 1
  of 3 (she stood 3 of 3). `gecerlilik` on 23 seeded holds: kalici 4, belirsiz 15, bu_etkinlik 3, bugun 1; decision: code keeps ending
  `bugun` / `bu_etkinlik` (his stated scope) and tells her once.
- **Life loop (W2-B):** decision kind `el` over registry channel `yasam` (hands: `inspect_own_code_changes`, `memory_lookup`, `hatirla`,
  `web_read`, `system_status`, `list_moves`, `kendime_bak`, `create_move`, `try_move`, `keep_move`, `change_outfit`, `defter`, `kendim`;
  left out: `delete_move`, `web_search`, outbound / destructive / typing / path; only on verdict `serbest`); SHOULD-3 fixed
  (`self_act._iz_kutusu`, `autonomy.start`); quiet hours stay his hard setting, now a fact for her; the rehearsal script had set
  `JARVIS_PRESENCE_AWAY_MODEL_CALLS` instead of `JARVIS_AWAY_MODEL_CALLS` (real runs unaffected). **Honest result: 17 own-time looks,
  all `hic`** («Eray başında değil, sesim boş odada kalır; oturuyorum, canım dolaşmak ya da bir şey söylemek istemiyor, sessizce
  oturmak yeter.» / «...ayrıca sessiz kalma istekleri hâlâ üstümde, sıkılsam da kendi hâlimde oturmak yeter.»); `el` / `tutma` NOT seen live.
- **Authority (W2-4, W2-4b, `REVIEW_W2_4.md`):** unclear addenda only raise the door, are traced as outside content and never joined to
  his words; audit records carry `kim` / `kanal`; `authority_paths_test` 119. Table: his typed / phone words and a voice with arrived
  `kime == lucy` carry his authority; unclear words, overheard audio, pages, job reports do not. **OPEN, plainly:** nothing identifies the
  speaker; a voice that says "Lucy, …" acts as Eray, including answering a red-line approval question; SHOULD-2 (typed / phone answers
  for money questions) is Eray's call; the "ayri" route stops a running job on unclear words. An open-mic session is acceptable only
  with people he trusts with his PC.
- **Understanding (U-1):** `hareket` family clause, `--grup`, corrected cases; paid eval 0.975 (39 of 40), group 19 of 20; schema
  slimming waits for the rollback deletion, which waits for one real voice session.
- **Animation creation system (ANIM-A1 … A4):** `kendime_bak` parameters + measured facts (`core/mind/clip_facts.py`); stock clip truth audit
  (5 hand-corrected catalogue entries; no standing bow, no cheer in the pack); `lucymove/2` calibrated amounts + reach + per-beat facts;
  `base` / `loop` / `blend` format (`config/move_bases.json`, `core/mind/move_clip.py`); offscreen harness `tools/avatar_page_probe.py`
  + test; two defects fixed in `frontend/js/avatar.js`. **Correction:** the stock `wave` clip IS a real wave; the cause of the earlier
  "hand-to-face" finding was the catalogue builder's 6-8 frame front-only sheet. Open: neck track lost live (`animationManager.js`),
  skirt clearance on a standing shrug; live JS edited today needs Eray's eyes (`frontend/js/vrm/ownClips.js`, `vrm/clipUtils.js`,
  `avatar.js`). Needs his yes (downloads / paid): BVH import + CMU mocap, Uthana API, rented GPU for a text-to-motion model, wLipSync,
  VRoid official VRMA pack; local text-to-motion models do not run on this machine.
- **Changed today (by area):** `core/mind/{rapport,self_loop,self_act,autonomy,clip_facts,move_script,move_body,move_clip}.py`,
  `core/arac/{kayit,kendime_bak,hareket}.py`, `core/understanding/capabilities.py`, `core/turn/addenda.py`, `core/brain_exec.py`,
  `mind/{turn_control,dialog_loop}.py`, `core/redline/audit.py`, `core/live_voice.py`, `tools/{understand_eval,avatar_page_probe,
  move_bases_build,own_clip_probe}.py`, `config/{move_bases,gesture_catalog}.json`, `frontend/js/{avatar,vrm/ownClips,vrm/clipUtils}.js`,
  `frontend/tools/clip_render.html`; tests `life_hands`, `holds`, `pc_holds`, `authority_paths`, `stock_clip_truth`, `kendime_bak`,
  `move_script`, `move_base`, `avatar_page_probe`.
**Own time (12-12 late; code + tests + typed rehearsal on a deaf / silent copy; NOT a real session; `.superpowers/sdd/2026-12-11-limit-run/` LEDGER top, `OWN_TIME_FINDINGS.md`, `OWN_TIME_DESIGN.md`):**
- **Finding:** alone, her life loop answered `hic` in 17 of 17 and 21 of 21 looks. Causes: the instruction text and one persona line pushed toward
  doing nothing; no content from her own inner world reaches the look; speech-centred framing; speech holds read as "stay still"; rehearsal
  copies were writing the real `logs/self_loop.jsonl`.
- **OWN-1 (done):** neutral `TALIMAT` in `core/mind/self_loop.py`; `config/persona.yaml` line 126 «Boş durmamak için iş icat etmezsin; ortaya
  gerçekten bir şey çıkacaksa uğraşırsın.» -> «Bir şeyi canın çektiği için yaparsın, meşgul görünmek için değil.» (character text; Eray was told,
  has not answered); urge strength shown as a word in `_b_uyandiran`; no `[KONUŞMA ÇEŞİTLİLİĞİ]` tail in the life loop
  (`memory_gist.own_lines_prompt(habits=False)`); hold line shows its scope (`kapsam`) in `core/mind/rapport.py`; `tools/lucy_drive.py`
  `_use_log_dir()` gives a driven copy its own log folder (real journal row count unchanged across all runs); scenario `s17_alone_free`.
  Result: before 0 of 21 looks non-`hic`; after 5 of 24 (4 `not`, 1 `oku`), all on one near-empty notebook page; no `el`. Not isolated which edit
  mattered.
- **Checks 12-12 17:45:** full suite `PASS 323 | FAIL 1 | toplam 325`, lint pass, JS 0 errors (52 files), tool golden unchanged. The one failure
  (`sandbox_eval_test`) was not a code regression: the eval's cached Python copy under `%TEMP%/lucy_sandbox_eval` had lost its five 0-byte files at
  16:06 (outside cleaner, cause unknown), so the tamper check refused, correctly. `tools/sandbox_eval.py` `Run.execute` now rebuilds the throw-away
  cache once on a mismatch and notes it (never on `--real-root`); the test then passed alone; the full suite was NOT re-run after that one-line
  change. Rollback snapshot `C:/Users/Eraychu/Jarvis-wt/snap-20261212-1745/`.
- **Planned / in flight (not built):** `OWN_TIME_DESIGN.md`: a sense "Aklına gelenler" (new `core/mind/akil.py`) plus two notebook facts; under
  adversarial review; a worker is fixing a copy's boot writing repo `logs/run_started.json`. **Next:** critic verdict -> build W1/W3 -> W2 ->
  rehearsal W4.
- **Data note:** today's real `logs/self_loop.jsonl` has rehearsal rows from before the fix (not edited; they depress the admission gate for about 24 h).
**Wave 2 item 1d, afternoon (ADR-073 addendum):** (1) quick-lane fold: under `beden.anlama_oynatir=False` the understanding's
quick items `beden` / `git` are not run by code (`turn.decide_turn` -> "cevap", `run_quick` / `run_quick_late` skip them); her
`[anim:]` / `[yuru:]` tags act; reflexes kept in code: stop, sleep, quit, media, volume, repeat, app open; request fact
`gesture.note_body_request` / `body_request_line`; rollback keeps the old path (`hizli_gec`, the `_gate` special case in
`mind/dialog_loop.py`, marked "remove with beden.anlama_oynatir"). (2) Clip tags are her hand (decision after `REVIEW_W2C.md`):
a clip tag plays (`gesture._own_clip`) unless a hard limit refuses (Eray in a call, asleep, grabbed / falling / landing, unknown
id, travel / ledge / sulk id, his asked clip still playing, body / clip off); urge dice only for spontaneous code-picked
gestures; new fact line "Hareket etme isteğin: durgun|hafif|belirgin."; the 8 s verdict wait is gone; a body request during a
running turn reaches her ("ekle" / "yeni_istek", `turn.quick_done`); the sit after a walk is bound to its walk
(`initiative.drop_walk_sit`); two tags run in the order she wrote; nod-then-walk sequenced (`initiative._settle_own_clip`, unit
level only). (3) `/pc` "Tuttukları" card: `GET /api/holds`, `POST /api/holds/{id}/withdraw` (his own holds only; token always;
tool door closed; `rapport.all_holds` / `withdraw_hold`; `frontend/js/pc_holds*.js`, `pc_now.js`); NOT looked at in a browser;
the withdrawn line is shown to her for a day (to be made one-shot). (4) Tool `kendime_bak` (`ne = klip | beden | liste`,
`core/arac/kendime_bak.py`, family `hareket`): offscreen render in its own process (`tools/own_clip_probe.py --look`,
`frontend/tools/clip_render.html`), 2.5-4 s, 75 s timeout, about 612 vision tokens per clip sheet; `beden` shows only a
re-drawing of the base pose plus state lines, never a photo; the family text line for `capabilities.py` landed in the evening (U-1,
paid eval 0.975). (The afternoon finding "stock `wave` is a hand-to-face move" was WRONG; corrected above.) Tests: `body_fold_test` 72, `body_interjection_test`
36, `pc_holds_test` 35, `kendime_bak_test` 77.
**Rehearsals added:** `wave2c` $0.78 (9 of 10 body requests by her own tag, none by the quick lane), `wave2d` $0.77 (10 of 10;
0 tags / 0 clips in 12 plain chat turns), `wave2e` $0.65 and `wave2f` $0.31 (10 of 10 by her tags; 0 tags in 12 chat turns).
Her lines that matter: «Tamam, oturuyorum.», «Selam. Bak, kapalıyken seni özlemişim gibi bir şey yok ama, yani, biraz var.»,
«Tamam, bir tur döneyim bakalım, ama sadece sen istedin diye.»; false line seen once: «Buyur, salladım.» (nod declined; fixed
by the clip hand).
**Wave 2 item 1a-1c (this morning; ADR-073 addendum):** her posture tags (`[anim: stand_to_sit | sit | sit_to_stand |
lie_down]`) execute as her own decision; the understanding writes only a hold for `otur` / `uzan` / `kalk`; rollback
`beden.anlama_oynatir` (default False, env `JARVIS_BEDEN_ANLAMA_OYNATIR`); posture rule E1 removed (her own decision leaves
a seat of any source, sitting <-> lying_side; automation still refused; pose lock / grabbed / falling / landing, sleeping /
sulking entry and ledge rules unchanged). Review (`REVIEW_W2A.md`) fixes: tags act only after the turn gate (M1), the exchange
record starts at the utterance (M2), hold `eylem` + "since then" note, bounded holds block, posture-request turns go to the
full reply lane (S2). Changed files: `core/mind/gesture.py`, `core/turn/speech.py`, `soul/self_control.py`,
`core/mind/rapport.py`, `core/mind/initiative.py`, `core/posture/machine.py` (locked B), `core/mind/body_fiils.py`,
`core/config.py`, `core/brain_context.py` (teaching line text, locked C), `mind/turn_control.py`, `mind/dialog_loop.py`,
`config/gesture_catalog.json` (`bow` kind), `body/watch_seat.py` (dead branch removed), tests `holds_test` (189),
`gesture_urge_test`, `posture_self_test` (124).
**Rehearsals (typed, deaf + silent copy; script `rehearse_holds.py`; evidence in the scratchpad `rehearsal_out/`):**
| run | cost | result |
|---|---|---|
| `wave1` | $0.43 | s1, s3, s5, s6, s7, s8 pass; found: idle roam stood her up (F1), E1 blocked her own stand (F2) |
| `wave1b` | $0.41 | s1, s3, s6 pass; s2 still seated after 300 s (her only decision `hic`); seat-to-seat refused |
| `wave1c` | $0.29 | hold stayed open 4/4 after she stood, though she saw the "since then" note |
| `wave2a` | $0.61 | sit / stand / lie by her own tag; lying -> sitting refused (fixed since); 0 posture changes on 5 neutral turns |
| `wave2b` | $0.79 | 8 of 10 posture requests done (6 own tag, 2 quick lane); "otur ve sus" did nothing (2 runs); 0 tag posture changes on neutral turns |
Her lines that matter: «Tamam, oturuyorum.» (own tag), «Kalktım, kalktım. Yan yatmaktan kolum da uyuştu zaten.»,
«Peki, oturdum. Yerden kalkınca insan kendini toparlıyor.» (lying -> sitting).
**Wave 1 (what changed, by file group):**
- A-lite (holds as facts): `core/mind/rapport.py` = the one holds store (`Tutma`); tool `core/arac/kendim.py`; tags
  `[birak:]` / `[tut:]` (`core/mind/will.py`, `core/turn/speech.py`, `core/live_voice.py`); `soul/self_control.py` asks the
  body with source "self" (no flag / lock / rule); `core/state_manager.py` rule functions are inert stubs; legacy
  stay-put rule converted at load after a verified `.bak`; `tests/holds_test.py` replaces `rule_lifetime_test.py`.
- C1 (engineering + senses): `body/renderer_guard.py` installed in `run_jarvis3d.py` (`tests/renderer_recover_test.py`);
  `core/understanding/overheard.py` marks `acted`, never deletes; `hatirla` recall (`memory/recall.py`, `core/arac/bellek.py`,
  `tools/memory_hands.py`, `memory/sessions.py`); `bellek` family text widened (understanding prompt changed).
- B-lite (body choices): `core/mind/gesture.py` plays the exact named move or nothing, every refusal recorded; roam gates
  in `core/mind/initiative.py` are facts (dice kept); `body/gaze.py` order reflex > her own look > `body/activity_gaze.py`.
- Review fixer (`REVIEW_W1.md`): `chat_escape.said_to_her` + `provenance.demote_unclear` (unclear words never carry
  Eray's authority); life-loop decision kind `tutma`; hold text escaped; `kendim` refused inside a task scope.
**Wave 1 paid eval (`understand_eval --live --sample 40`, baseline 0.975):** 0.925 / 0.975 / 0.975 (misses: "hı hı",
"Onay veriyorum, onay veriyorum.", ambiguous "rapor işini bırak"); dangerous classes 0 in all three runs.
**Next, in order:** (a) own time: causes found, OWN-1 done, the "Aklına gelenler" sense is designed and under review (see the own-time block above); (b) one real voice session with Eray, then
delete the rollback path (`beden.anlama_oynatir`), then schema slimming + paid eval; (c) fold the old life-loop kinds into `el`;
(d) animation: neck track, speech-timed beats, `point_at`, emotion style, catalogue builder rerun with longer sheets (paid vision);
(e) Eray's open questions: guest voice authority, money approvals typed-only, the downloads list. Live checks owed (real session only
after he says so): section 3B (posture hand + evening additions). After each slice: module tests, then full suite (`run_all.py -j 6`,
foreground) + lint + JS check; snapshot the green tree.
**Open:** she does nothing in her own time (above); the sit hold after "serbestsin" stays open 2 of 3; stray «[sit]» tag; debug logs left
in (`cevap_ham`, `etiket_akis`, `LUCY_LOG_CONSCIOUSNESS`); one flaky `redline_wiring_test` run under load (cause not found);
click-through still not seen working live; Eray's two open questions (REPLAN "Decided by the orchestrator"): self-improvement code ON in
real runs before a supervised L-S6 run; any monthly cost rise for folding understanding into the reply.
**Standing rules:** do not start real Lucy without his word ("Şimdi açma"); a driven copy is deaf + silent and only after
telling him; commit only when he asks; "güvenlik açıklarının acelesi yok" (security holes are recorded, Lucy comes first).

## 0-old2. RESUME (2026-12-12 morning, superseded by the block above)
**Read `.superpowers/sdd/2026-12-11-limit-run/LEDGER.md` (section NEXT + the LIVE entry).** Nothing is committed (branch
`lucy/anayasa-2026-11-20`, HEAD `6cac211`, ~650 changed paths). Full suite green on 12-12 02:00 (310 pass), lint and JS
check clean. Real Lucy was not started; Eray has not tested any of this.
Built on 12-11/12 (Eray: "limitin bitene kadar lucy'i geliştir", "gelişmiş animasyon oluşturma sistemi ... eklemeni
istiyorum", "tam yetkin var ... hepsinden daha iyi olmalı"):
- **Animation creation system (new):** clip format `lucyclip/1` + motion script `lucymove/1` (`core/mind/move_clip.py`,
  `move_script.py`, `move_body.py`, `own_moves.py`), JS runtime (`frontend/js/vrm/ownClips.js`), honest `action_done`
  for every action, router `core/api_own_moves.py`, editor page `/anim`, her tools `core/arac/hareket.py` (family
  `hareket`). Seen live on the driven copy: she wrote, tried (body-verified), kept and described her own salute.
- **Turn path (three rounds, two Opus reviews):** no silent turn after a spoken line, hands never open on words nobody
  understood, the stricter door follows a clarification, unclear-addressee words are gated; typed quick actions now run.
  Owed: a third Opus look at MF1 + SF1 (`REVIEW_T6B.md`) before a session with the microphone on.
- **Body:** reflex sense (`perception/reflex.py`, seen live), sense of space verbs (unit level), click-through
  (`body/hit_mask.py`: NOT working live, fails safe), silent + deaf driven copy (`lucy_drive start --dev`).
- Research and gap map: `RESEARCH_COMPANIONS.md`, `RESEARCH_ANIMATION.md`, `VISION_GAP.md`, `COST_EVIDENCE.md`.
**Before any microphone session: fix M-A and M-B in `REVIEW_T6C.md` (unclear-addressee words still get Eray's authority; `overheard.acted_on` deletes the entry provenance needs).** Click-through now works live (real click not tried).
Open first: seated + walk request (she promises to get up and does not), click-through mask rejected live, the other
items in the ledger's LIVE entry. Eray's calls: autostart at logon; self-improvement tools are ON in real runs via
`jarvisModel.bat`; cost numbers in `COST_EVIDENCE.md`; maximized window vs `yaklas`.

## 0-old. RESUME (2026-11-29, superseded by the block above)

**▶ LIVE REVIEW (2026-12-08, FINAL STATE): read `.superpowers/sdd/2026-12-08-live-review/SUMMARY.md` INSTEAD of the other
files in that folder** (reported problem → root cause → fix table, what was added in the afternoon, how each thing is
verified, Eray's open list B1–B18 in `REMAINING.md`, leftovers, spend). Short: shouting = mis-tagged criticism → anger pinned →
`[angry]` tag + no loudness conditioning (fixed: loudness conditioning at `TARGET_RMS` 0.19, her own voice level, stance
`elestiri`, recoverable mood); requests kept in his words (`uslup`, lift bug fixed); transcript facts, "heard but not
understood" fact, job-topic live lines, interjections reach the job; chat-lane escape `need_hands` for voice AND typed text;
`see_screen` hands the brain the picture (all monitors, OCR trace); own-job stop only for a job of the same box; window rest
position persisted; ADR-043/044 word lists and clock veto removed (`claims_done`, `core/veto_gate.py`, `core/addressee.py`,
`CHAT_RECENT_SEC`); early understanding verdict built and removed. Seven Opus reviews, all findings closed.
**Last finding (17:55, SUMMARY row D), the likeliest cause of "saçma sapan konuşuyor":** her consciousness block needed ~6500
characters against a bound of 3000 and dropped whole sections from its end on every chat turn, unlogged — her own last lines,
the time, her memories, her body record, her own space, and since today's two new fact lines her feelings. Fixed:
`consciousness.BLOCK_MAX` 9000 + drop log, block protected in `_fit_budget`, `prompt.dynamic_budget_chars` 18000, cut
sections named in the log; her own-space line now names her folders. Rehearsal 4 (normal mode) checks it.
**State of tests (final, 18:12):** full suite **301 pass / 0 fail / 1 skip (302)**, lint green (ceilings lowered: S110 18,
F401 52, BLE001 644), JS check 0 errors. Drills in `DRILLS.md` (back-off and clean start PASS; quiet start PASS with a gap at
`core/brain.py:402`; hang drill unit-only).
**Live status:** four rehearsals over HTTP on an isolated copy (33 + 7 + 7 + 6 turns, 0 errors, `REHEARSAL.md`, her lines
verbatim); everything that needs his microphone or ear is NOT verified. Nothing committed. **Real Lucy was restarted at 18:12 on this state** through
`jarvisModel.bat` (voice mode up, 0 ERROR lines, `/pc` answers 200). Spend from Lucy's balance by the
orchestrator ≈ $4.9. Test file `prova3.txt` (6 bytes) was left in her REAL `%LOCALAPPDATA%/Lucy/Lucy Arşivi` (the dev slot is
not a disk sandbox); delete only with Eray's word.
**What Eray should try first:** the sentences at the end of SUMMARY (voice: "bağırma", "sesini biraz kıs"; looking: "bak,
ekranda ne var" typed and spoken; during a job: "Baksana."; drag her window and restart; "Hangi modeli kullanıyorsun?"), then
the decisions B13, B15, B17, B18.
**▶ EVENING (2026-12-08 21:34–22:45, SUMMARY rows E–K):** Eray showed her to a friend on a Discord call and wrote "lucy denedim
düzelt bitir". Built: an overheard sense (`core/understanding/overheard.py`, RAM only: sentences judged not for her are quoted to
her mind and to the next understanding call as heard words, never a request); a speculation gate (while a conversation beside
her runs, a spoken turn waits for the understanding instead of starting a chat stream); her hand `capture_visibility` (own
windows in / out of screen captures; the capability list names it under `sistem`); Whisper hint-echo filter; locked-core fix
in `mind/dialog_loop.py` (words that arrive during a turn which ends silent keep their own turn — "…" to the friend then
"Lucy, …" used to lose the second sentence); the mic switch is read again after transcription; `tools/lucy_drive.py start`
runs a driven copy with the mic switch OFF (`--mic` keeps it). Security review 8 (Opus): no blocker, findings closed.
**State:** last full run 22:41 = 300 pass / 2 fail / 1 skip; the two are a test that read the real keyboard while Eray held a
key (fixed in the test, 3/3 alone) and the known `autonomy_test` K17 race (alone: pass, fail, pass under his game load). Lint
green, JS 0 errors. Understanding eval after the last prompt change: 0.950 then 0.975 (baseline 0.975; the extra miss 6/6
right alone). **A full green suite run on a quiet machine is still owed before a commit.**
**Lesson (cost Eray's trust tonight):** rehearsal 5 ran a dev copy with an open microphone during his private call; it
transcribed ≈ 35 sentences, greeted his friend aloud and my typed test sentences looked like his ("lucy hala duyuyor mik
kapalı olmasına rağmen"). Never start a copy while he is at the PC without telling him; the copy is deaf by default now but
still speaks on his speakers. **Real Lucy is NOT running** (he closed her 21:41; not restarted while he is on a call).
Open for him: B19 (surprised face on a fall), B20 (stream visibility default), B21 (voice / real screen-share checks).
Nothing committed. Spend from Lucy's balance by the orchestrator today ≈ $7.3.

**▶ CAPABILITY NIGHT (2026-12-05 06:15–09:05, Eray asleep): read
`.superpowers/sdd/2026-12-05-capability-night/SUMMARY.md` first** — 22 new tools (file hands, keyboard/mouse hands,
window/clipboard/system control, a surface beside her + subtitles, documents/media, memory page, dormant Telegram
channel), cost findings, five security reviews of the red-line gate (status line at the end of SUMMARY), what is
NOT verified live, decisions waiting for Eray. Also: PDF read (Windows renderer + local OCR) and write (headless Edge) with no install; the four input tools are default-judged (one judge call per key press/click). Final full suite 290 pass / 0 fail / 1 skip, lint + JS green. Lucy's body and stage panel are excluded from screen capture (display affinity) — a screenshot cannot verify how they look. Nothing committed.

**▶ DAY-AFTER UPDATE (2026-11-30 ~16:00): `.superpowers/sdd/2026-11-29-week-prototype/SUMMARY.md` "Day-after update" first** — overnight soak result, no spend while Eray is away (one switch), return needs evidence, return facts, chat-lane keyword gate removed; what is still unverified live.

**▶ NIGHT UPDATE (2026-11-29 ~21:30): `.superpowers/sdd/2026-11-29-week-prototype/SUMMARY.md` "Night update" first** — hands/ladder/critic/research/red-line latency slices, live rehearsal results, what is still open.

**▶ EVENING UPDATE (2026-11-29 ~20:00): read `.superpowers/sdd/2026-11-29-week-prototype/SUMMARY.md` "Evening update" first** — start Lucy outside the Claude app (explorer), lane-gate/devam_et fix, chat back on Sonnet, rehearsal results.

**▶ START HERE (2026-11-29 ~16:00, orchestrator; read this, then
`.superpowers/sdd/2026-11-29-week-prototype/SUMMARY.md` (state, slices, open items, order of work) and `AFTER_WEEK.md`):**
- **State:** ~16 slices of the day (5a…6m, SUMMARY lists them) are in the main tree, NOTHING committed (commit only when
  Eray says, after the whole job). Full suite 269 pass / 0 fail / 1 skip (`pet_visual_test` needs `--live`), lint + JS
  check green after the last slice (6m). `autonomy_test` is in SERIAL_TESTS (fails only under `-j 6` load; the race was fixed in commit `a032723`, 2026-12-08 check: done; K17 may still be load-flaky).
- **Lucy** was restarted on the new code ~15:33 through `jarvisModel.bat`. Seen live by the orchestrator, only this:
  starts without errors; `/pc` renders, header has the mic switch, Hayatı tab lists the diary folder
  (`%LOCALAPPDATA%\Lucy\Lucy Günlüğü`: one page 2026-11-26, none for today); vision reads the screen (Gemini key first);
  an ambient game utterance was understood as "not said to Lucy"; one driver chat turn answered on Haiku
  (`understand` Sonnet 2.34 s + `chat` Haiku, turn 2.84 s; chat was moved back to Sonnet the same evening). EVERYTHING ELSE OF TODAY IS NOT VERIFIED LIVE.
- **Models (corrected 2026-12-08 against code):** `chat` on Sonnet 5.5 (`config/agents.json` `speech_models`: chat sonnet, live
  haiku, yasam sonnet; the 11-29 start-here text said Haiku, moved back that evening; economy mode never downgrades `chat`,
  `core/model_policy.py`); `live` reactions on `claude-haiku-5-5`; life loop `yasam` on Sonnet (Haiku agreed with
  Sonnet only ~60% and over-chose gestures); deep/tool turns, `understand`, tasks on Sonnet; Opus for hard missions /
  research; `kirmizi_cizgi` untouched (ADR-070). Economy
  mode (day's spend over the floating line) drops `live`/`yasam` to Haiku and switches the Haiku wake
  gate on; tonight it is ON (dev day cost $9.5 > $5 line), resets at midnight. Budget (11-29 text): $35 / 7 days from
  `llm.period_start` 2026-11-30, own-work share $8, dollar fuse (ADR-069 note, ADR-070); budget source now **open, Eray
  decides (B13 in the 2026-12-08 REMAINING)** — $35/week vs $100/month vs monthly ceiling $130 conflict across records.
- **Security (ADR-071):** `redline.phone_ask` OFF for the week (token readable by any process of Eray's account = speed
  bump, not a boundary; a phone-bound non-extractable key is the real fix). A red-line approval at the PC counts only by
  voice or text typed in Lucy's own Qt window; `/pc` browser text and `lucy_drive.py` cannot approve. API token rotated:
  Eray must re-open the phone link (`Telefon Linki.bat`; `qrcode` installed) and open `/pc` through `Lucy PC.bat`.
  Residuals (6m): synthetic HID input, same-user memory read, tokenless POST routes outside `/api/admin` + `/api/pc`.
- **Open items:** (a) ambient speech cost: every utterance heard while Eray games costs a Sonnet `understand` call (~3 per
  2 min, ~$0.8/h); stop-gap = mic switch; designed fix NOT built: parallel Haiku addressee triage that cancels the Sonnet
  call. (b) First-token latency in live turns (3.5 s) real cause unknown; new `logs/latency_*.jsonl` fields will show it;
  `llm.chat_first_stream_no_think` gain NOT proven; parked designs in `AFTER_WEEK.md`. (c) The learned wake gate cut her
  own acts ~24% in replay: check the first day digest (`tools/day_digest.py`). (d) Window position is not persisted
  across restarts. (e) Redline gate refuses plain commands in her archive folder because of three scripts she wrote
  there (reason now reaches her). (f) `learn` stays on Sonnet; `summarize` shares a client with spoken narration.
- **Do next, in order:** active live checks by the orchestrator (outfit change, mic switch, leaving a pose by herself,
  blind test item 4) -> rehearsal through the phone path (message to Eray himself, a very simple game, she must check her
  own work unprompted) -> `python tools/clean_start.py --apply` with her stopped, then restart -> Eray's one-hour try
  (13 doubtful moves in `/pc` > Ayarlar; blind test 2 `kor_deneme_2.md`, key file not opened before answering) -> Eray
  makes his own physical copy -> he starts the week. Eray's decisions of the day: `ERAY_VIZYON` §2.20.
- The slice entries below are the workers' own (6m, integration, 6k, 6h, 6d, 4b; the other slices' key files are in
  SUMMARY). Older blocks of 2026-11-24…29 morning: `docs/archive/AI_HANDOFF_ARSIV_2026-11-3.md`.

### 6m Security round three (2026-11-29, worker report; nothing committed; backup `backups/pre-6m-2026-11-29.patch`, `backups/pre-6m/`)
- F1: typed/HTTP/WS text is never presence (`presence._on_user_activity` no-op; only keyboard/mouse + `voice/listener` -> `presence.note_voice`). A red-line approval at the PC comes only from his voice or text typed in Lucy's own Qt window: per-process secret in memory (`core/local_session.py`), injected by the shell (`body/bridge.py::_install_session`, QWebEngineScript + runJavaScript, own origin only), put on WS `command` by `avatar.js`; server flags the queue item `qt`; `mind/approval._pop_remote(since)` takes only `qt` items newer than the ask (`since` is mandatory). The /pc and phone pages get an `approval_note` (Turkish) while a question is open. `lucy_drive.py` / the browser can no longer approve.
- F2: state-changing `/api/admin/*` and `/api/pc/*` need the verified token (`server._guard_reason`, `TOKEN_REQUIRED_PREFIXES`); both are doors in `core/secret_guard`. F3: Qt page gets key+secret in-process; a page without a key says so. F4: `server.uvicorn_peer_settings()` (`proxy_headers=False`).
- F5: `Yetki.kanal` (ses/qt/http, `perception/remote_input.channel_of`): HTTP/WS requests never write/delete core (`_C.cekirdek_kilitli`); judge verdict has optional `cekirdek` flag + core fact sheet (`secret_guard.core_fact_sheet`) -> refused (`yapma`, never asked); scanner records inline `core.api_auth` use and resolved/dynamic file reads; `is_server_door` compares addresses (`ipaddress`, legacy IPv4 forms, own interface IPs).
- F6: `Karar.sayim` + `_hedef_degisti` (raw numbers, <=20 any growth, ~10 % above; partial counts never compared; object id + top-level digest verified; unknown count without proof refuses); fresh count skips judge facts (never slower). Question wording is still the stable e7f2a16 phrase (no N in it: N depends on load and would void the approval).
- F7: `POST /api/pc/open-code` + `/pc?code=` (single use, 60 s) replaces the token in the URL (`tools/open_pc_panel.py`, `server._resume_pc_page_later`); `tools/phone_link.py` window excluded from capture, no copy button, no selectable text (QR needs the `qrcode` package; installed 2026-11-29, qrcode 8.2).
- Tests: `tests/security_6m_test.py`; stale tests updated: `presence_test`, `redline_phone_test`, `admin_api_test`, `day_digest_test`, `pc_round2_test`, `pc_view_test` (token header).

### Integration pass (2026-11-29, after ~15 parallel slices)
- Cross-slice hooks: `self_loop.acilis()` skips its opening look after a crash restart (`launch_guard.quiet_start()`); `llm_gateway.create` raises `Offline` (a `ConnectionError`) at once while `net_state.offline()` (no provider walk, no log lines). Tests: `self_loop_test`, `net_state_test`.
- Stale tests updated (code was right): phone/features (`outfit` message, API token on `/ws` and `/api/voice`), `task_engine_engine_test` (Sonnet roles + `*_deep`), `eray_marks_test` (marks in own segment), `ct1_understanding_v10`/`understanding_v9`/`claude_callers` (`run_live(sample=)`). Code fix: `core/metrics.py` env reads go through `data_paths.env_set` (config_state_test).
- `task_engine_gate_test`: flaky under load because the test deletes the real home and the deadline-limited item count differs between the ask and the re-decision (`brain_exec._hedef_degisti`); the test now uses a throw-away home. The code-side question (compare counts only when not cut short) is open for the security worker.
- `autonomy_test` moved to SERIAL_TESTS (passes alone, fails only at `-j 6`; race, see a032723). `run_all._tail` keeps a failing test's own FAIL lines.
- Lint: ceilings lowered to F401 53, BLE001 645 (S110 18); new broad excepts carry a reason, mypy errors fixed.

### 6k Haiku tuning (2026-11-29, worker report; nothing committed)
- Changed: `core/llm/providers/anthropic_provider.py` (Haiku 5.5 joins the in-place `role: system` + per-message effort set; `HAIKU_THINK` / `HAIKU_EFFORT` / `HAIKU_TAIL` knobs; `_append_tail`), new `core/prompt_tail.py` (spoken-path reminder, Haiku only, chat+live), new `tests/haiku_layout_6k_test.py`. Sonnet's request is byte-identical; no locked-core file touched.
- Layout finding: before, Haiku folded the dynamic block into top-level `system`, so every turn re-wrote the whole history (probe, next turn: write ~5.9k / read 8.3k); now write ~0.1k / read 9.3k. Haiku "long" life-loop answers were thinking tokens (300-600), not text.
- Thinking: kept ADAPTIVE on all Haiku speech paths. `disabled` (thinking off) made live lines carry stage directions in 31-56% of lines (0-3% adaptive) and ~1.6x longer, as the docs warn; it only bought ~0.8 s TTFT.
- Open (not fixable by prompt levers tried): life-loop decisions on Haiku agree with Sonnet's majority on the same moments ~60% (Sonnet vs itself 90%); Haiku almost never chooses "hic" where Sonnet does (3 tail wordings, effort medium, thinking off: no measurable change). Recommend the life loop stays on Sonnet or Eray judges Haiku's decisions live. Replay harness: scratchpad `replay3.py` / `metrics3.py` (not in repo).
- Blind test 2 ready: `.superpowers/sdd/2026-11-29-week-prototype/kor_deneme_2.md` (+ `_anahtar.md`, do not open before answering).

**SLICE 6h: RESILIENCE TWO (2026-11-29, worker; not committed, Lucy NOT restarted; backups `backups/pre-6h-2026-11-29.patch` + `backups/pre-6h-untracked/`):**
- Frozen but alive: `core/liveness.py` (new). Loops stamp `beat()` (voice = `voice/listener` capture loop / mic-off wait; server = asyncio ticker
  in `start_fastapi`; qt = QTimer in `__main__`); the life loop (`tek-zihin`) is judged by its thread's stack (`watch_thread`; parked on its own idle
  wait = fine). STUCK = no beat AND no stack movement past the limit (server/qt 5 min, voice 30 min, life 3 h; x2 while `latency.active()`; `busy()`
  declares a long wait, capped 3 h). A sleep/lock/resume (watchdog not scheduled for 120 s) re-baselines everything. `run_jarvis3d._housekeeping_loop`
  now ticks every 30 s; the slow record jobs run on their own thread. On STUCK: `_end_hung` writes `logs/hang_trace.txt` (why + every thread's stack)
  FIRST, sets `EXIT_HUNG` (5), `lifecycle.request_quit`, and after 20 s state hooks + `os._exit(5)` (a frozen Qt thread never runs the polite quit). Launcher = crash path.
- Deaf after sleep/device change: `voice/listener.py` (LOCKED group B, minimal): callback stamps `_last_frame_at`; switch ON + no frame 10 s -> bounded close,
  PortAudio re-init (`sd._terminate/_initialize`), reopen on the current default input; backs off 20/40/80 ... 300 s; one log line per episode; an open that fails
  (no device) is a counted attempt, not a crash out of `listen_once`. After 3 failed attempts `core/mic_switch.device_report` -> `page_state()["cihaz"]`
  (`/api/lucy/mic`, websocket `mic` push, day record) + her fact line. Switch OFF: nothing reopens (tested).
- Audio out: `voice/speaker.py` reopens the mixer when a sound is still "playing" 4 s past its length, and at a detected resume (`liveness.on_resume`).
- Crash loop: `BACKOFF_MAX` 3600 (5,10,...,2560,3600). `launch_guard.note_start()/quiet_start()`: a start within 15 min of the guard's released crash restart is QUIET.
  Gated: `task_engine.hooks.after_greeting` (no backlog review call). (DONE since: `core/mind/self_loop.py:266` `launch_guard.quiet_start()` gates `acilis()`). Was NOT gated (other workers' files): `self_loop.acilis()` -> `uyandir("acilis")` bypasses the
  cheap gate = one main-model look per start; add `if launch_guard.quiet_start(): skip the uyandir`. (`brain._summarize_previous_sessions` calls nothing when there is nothing new.)
- Fallback probe: the loop only ran during a backup period already; now it probes Claude with back-off 240 s doubling to 1800 s and only the ONE candidate in use,
  and not even that while a real answer proved it healthy (`probe_free(only=...)`); other candidates are judged by real traffic.
- Week realities: `core/net_state.py` (new, no model call): TCP reachability, 2 failed checks = offline, her fact line, day record, back-off to 300 s. `tools/day_digest.py`
  records mic-device trouble and no-internet periods. Checked OK: Dec 1 (period budget spans the month, day record + `write_pending` roll over, log rotation bounded).
  Gap: the gateway still tries 6 providers and logs 18 lines per failed call while offline (add `if net_state.offline(): raise` for background purposes in `llm_gateway.create`,
  cost worker's file). Window position is not persisted across a reboot (bottom-right of the left monitor); mic switch + outfit are.
- "kapan" (read only, `mind/dialog_loop.py:663`): understanding returns `programi_kapat` with confidence >= 0.85 (spoken, or typed from the phone/page, also mid-task:
  the task is stopped first) -> "Görüşürüz Eray." -> exit 0 -> launcher stays closed (`pause`) and the phone cannot bring her back. Also exit 0: console EOF /
  keyboard `exit|quit|çık` (text mode), Ctrl+C twice, any `SystemExit` or normal return of the brain thread (`supervise` -> "returned"/"exit").
- Tests: new `liveness_test`, `mic_deaf_test`, `speaker_resume_test`, `net_state_test`; extended `launch_guard_test`, `brain_fallback_test`, `task_engine_hooks_test`.
  Not mine, failing now: `features_test` (ws sends an `outfit` message before pong), `latency_prompt_test` (latency worker), `ct1_live_voice_test` (wardrobe line in context block).
- LIVE CHECK (needs Eray + a restart): (1) with Lucy up, sleep the PC 2 min, wake it: she must hear (say a sentence) and speak; `logs/system.log` has one "mikrofon cihazı ses vermiyor" + "yeniden ses veriyor" or nothing, and NO "takıldı". (2) unplug the headset / change the default input: she hears on the new device within ~20 s. (3) mic switch OFF, then sleep/wake: the microphone stays released (another app can use it). (4) disconnect Wi-Fi 3 min: `/api/debug/health` shows `liveness`, her snapshot carries "İnternete ulaşamıyorsun", `system.log` has one "internete ulaşılamıyor"; reconnect: one "internet geri geldi". (5) hang drill (dev only): from a dev console block a loop thread (`threading.Event().wait()` inside the voice thread), shorten `liveness.LIMITS` -> `logs/hang_trace.txt` + exit code 5 + the launcher restarts her after 5 s. (6) kill python 14 times in a row within a minute: waits grow to 1 h; the start after a crash makes no model call at the greeting.

**SLICE 6d: COST ROUND TWO (2026-11-29 ~13:00, worker; not committed, Lucy NOT restarted; backup `backups/pre-6d-2026-11-29.patch`):**
- Wake gate in the urge layer: `urges.egilim / egilim_not / admit` (learned propensity: share of recent wakes of that kind,
  in that situation [presence, Eray's activity, strength bucket of the pull, her feeling], after which the model itself did
  something; decays with a 4 h half-life, shrinks toward the coarser kind while thin, no evidence = 1). `self_loop.uyandir`
  gates SOFT wakes (urges except `jest`, `etkinlik_degisti`, `duygu`, `bosa_dustu`, `sikilma`); news (Eray, presence, jobs,
  edges) always reaches her; evidence = journal (`egilim` field; a restart re-seeds from the last 24 h, old rows too).
  Urge to SPEAK while `presence.voice_reach` says nobody can hear: no wake. Replay (`tools/mind_cost_report.py --tahmin`):
  63.8 -> 36.8 (6b) -> 25.3 calls/h; acts the model chose 41 -> 31 (key without strength/feeling: a lower bound).
- Delivered: no post-decision presence veto for her own line (`initiative._soz_kapisi` only floor + her own voice; narration
  keeps `_varlik_kapisi`); `self_act._soyle` only drops a line when he spoke WHILE she decided (`last_chat_at > an.t`);
  snapshot Eray section has `presence.voice_reach_line`.
- Prompt/cache: `self_loop.bolumle` = slow segment (marks + defter/iliski/ilgiler/haber) | volatile part; breakpoint only when the
  slow segment equals the previous call's, TTL from real call gaps (`_ttl_secimi`); provider renders `_lucy_cache` parts
  (`anthropic_provider`), `purpose_ttl` per purpose from real gaps (no breakpoint when not worth it), other providers strip the
  mark (`llm_gateway._strip_cache_marks`); Eray's marks left the 1 h identity prefix (`persona.identity(marks=False)` +
  `marks_section()`; live voice passes them as their own block). CHAT PATH (`core/brain*.py`, latency worker) still uses
  `identity()` with marks inside the prefix: every mark rewrites ~10k tokens at 2x.
- Ledger: standalone processes append to `data/usage_extern.jsonl` (`metrics.extern_writer`), her process merges it once
  (`extern_merge`, `dev:<purpose>`); per-model token columns `model_tokens` (digest prints the console columns); unknown Claude id =
  dearest Claude rate + `UNPRICED MODEL` warning; the SERVED model of a server-side fallback is billed (`SERVED MODEL DIFFERS`;
  the console's `claude-sonnet-5` is the `fallbacks:"default"` route). Price table checked: Sonnet 5.5 2/10/0.10, Opus 5.5 4/20/0.20.
- Budget: `llm.period_*` ($35 / 7 days from `llm.period_start`, default 2026-11-30; own-work share $8) = base of the floating
  line; Dec 1 inside it resets nothing; spent -> only her own work pauses. DOLLAR fuse (`metrics.fuse_usd_state`, `llm.runaway_usd_*`):
  background spend in the last hour > 8x the line's hourly share (min $1/h) pauses background purposes, never Eray's chat. Economy
  mode switches the Haiku gate on (`yasam.kapi_haiku` effect only then).
- Vision: Gemini key first (`analyze_frame_fast`); OpenRouter is the fallback (no credit: 402). `giy` act added (wardrobe slice).
- Tests: new `tests/wake_cost_6d_test.py`; budget tests pin the period off. Not mine/pre-existing: `slice4b_test` (grievances),
  `ct1_live_voice_test` (wardrobe line in the context block), lint error in `core/task_engine/engine.py:759`.
- Live checks: (1) after a day `python tools/mind_cost_report.py --gun <day>` calls/h and `egilim` in the journal; (2) a decided
  line spoken while he sits idle; (3) journal `onbellek` + `tokenler.prompt_cache_hit_tokens` of `yasam`; (4) run any tool, see
  its cost appear as `dev:*` in `data/usage.json` within ~10 s; (5) digest token columns vs the console CSV.

**SLICE 4b: CHARACTER, BUDGET SHAPE, PAGE, SLEEP AWARENESS, CLEAN START (2026-11-29 ~11:00, worker; ADR-069; not
committed, Lucy NOT restarted):** backup `backups/pre-4b-2026-11-29.patch` + `-untracked.tar` (one untracked name
with quotes, `Lucy PC.bat`, not in the tar) + `persona-pre-4b-2026-11-29.yaml`.
- Grudges (`soul/affect/grievances.py`, `snapshot.py`): memory `HALF_LIFE_H` 8 h; mood weight (floor of hurt / anger
  that drives coldness and refusals) `MOOD_HALF_LIFE_H` 0.6 h from the last occurrence. Snapshot: "Kırgınlık
  hatıraların (yaşandı, unutmadın): … (N kez dile getirdin, en son X önce) … her sözde açılacak bir konu değil …
  Eray'ın istediğini küçük bir kırgınlık yüzünden yapmamazlık da etme."
- Persona (identity): intro line (closeness is liking him; flirt / teasing grow out of what happened), §3 teasing
  without canned examples, §4 flirt bullet (a response, not a role), §5 "yumuşaman çabuktur, unutman değil", §9
  eagerness to show what she made (proportional, no fixed phrase). No explicit-content instructions added.
- Showing: `interests.karar(tut, onem=az|orta|cok)` -> `will.desire("«…» adlı şeyimi Eray'a göstermek", strength)`;
  `soyle` + `gosterilen` also proposes that wish (bargaining stances / disappointment from the will); re-showing is
  allowed when his last reaction is no answer or words (not while waiting, not after a mark); API adds `onem`,
  `gosterim_sayisi`.
- Her own pages: `core/mind/own_writes.py` (`data/lucy_own_writes.json`): notebook writes and diary appends record how
  she left the file; `notebook.oku`, `oku alan`, the diary status line and the diary material say "bu sayfa senin son
  yazdığından beri değişmiş" (+ small diff). No statement anywhere about Eray reading her diary.
- **Budget update 2026-11-29 (slice 6b, ADR-069):** the daily line is FLOATING (`metrics.daily_limit_usd()`: ceiling − month spend before today ÷ days left; `llm.daily_budget_usd` 0 = floating, > 0 fixed override, < 0 off); at the monthly ceiling only her OWN work pauses (her mind and Eray's requests go on). Waste cut in `self_loop` (local gesture urge, answered situations incl. urges, no `ilginc_an` / sensor-activity-end wakes), `yasam.kapi_haiku` (Haiku gate, OFF), `self_loop.saglik()` + `metrics.purpose_report()` for the day card, vision dead-model registry (`tools/vision.py`), `tools/mind_cost_report.py`, `tests/waste_6b_test.py`. The $3 figure below is the old value.
- **Budget (ADR-069, original 4b):** `llm.daily_budget_usd` 3.0 = economy mode (no weak models; urge-only looks need twice the
  growth; `tanima` waits; snapshot + day card `ekonomi_modu`); `llm.own_work_monthly_usd` 30.0 replaces
  `llm.own_work_share_usd` (pool + days left in her work section); `llm.monthly_ceiling_usd` 130.0 stops all
  background. `metrics` keeps `aylar.<YYYY-MM>` totals. Day digest: `ekonomi_modu`, `aylik_tavan`. **Frontend worker:
  [DONE since: `core/pc_view.py:136` uses `llm_gateway.own_work_pool()`] `core/pc_view.py` line ~129 reads the removed `llm.own_work_share_usd` (it degrades to an empty `butce` on the
  KeyError) — switch to `llm.own_work_monthly_usd` and `llm_gateway.own_work_pool()` / `economy()`.**
- PC page: `self_loop.sayfada()` (desktop hidden by the PC page) — `git` / `izle` refused before any effect,
  `hareket` urges not news, "Eray şu an bilgisayarındaki sayfada sana bakıyor …" in `kendin`; a page opening is a
  signature change (`gorunum`). The phone view keeps everything available (its fact comes from `body_views`).
- Sleep: `core/listening.py` records why the state changed (understanding's "uyu" -> "Eray istedi"; the page ->
  "Eray sayfadan istedi"; else "kendiliğinden"); `fact_line` goes into her self-knowledge on every path.
  Understanding: uyu examples + non-examples ("uykum var" is not a request). **Idle auto-sleep NOT removed** (I
  removed then reverted it; `mind/dialog_loop.py` is as before 4b): with the timer gone every heard line becomes
  Eray's turn (chat panel + floor hold + understanding + maybe a full reply) and an hour of video speech on speakers
  would be dozens of turns. Options: (a) an addressed-to-her pre-check (cheap understanding-lite on the transcript
  with media state / speaker evidence) before `send_chat` / `set_chat_hold`, then remove the timer; (b) keep the timer
  but wake on any utterance understood as addressed to her while asleep (an understanding call per heard line only
  while asleep and no media plays); (c) keep as is and tell Eray to say her name (cheapest, not his wish).
- `tools/clean_start.py` (dry run default; `--apply` with Lucy stopped; backups to `backups/clean-start-<date>/`;
  her-space items go to the Recycle Bin via the shell API — send2trash not installed). Dry run today: mood 8 items
  (40 appraisals, axes, valence, patience, kus, ukde_izi, history, last_trigger; no open grievances), will 39 stale
  wishes, missions 48 own (M63/M64 + 46 dead copies), gist 0 test lines, her space 33 (10 `Lucy Arşivi/*.py`, 19
  "bir şey üretmek" folders, 4 wish pages); left: conversation DB and tanıma impressions (test turns not
  identifiable), 11 `Lucy Arşivi/*.md` notes.
- Tests: new `tests/slice4b_test.py`; updated llm_budget, budget_pause, affect, affect_traces, self_loop,
  self_knowledge. Dedicated tests + lint green (BLE001 ceiling 649 -> 648).
- Live checks: (1) after a real hurt she softens within the hour but may bring it up later when it connects, not in
  every line, and still does what he asks; (2) flirting reads as a reaction, not a routine (his marks); (3) a kept
  thing: she is eager in proportion, asks again if put off, recorded in `/api/lucy/interests`; (4) edit one letter
  in her diary / a notebook page, then let her open it; (5) past $3/day: day card shows economy, chat unchanged;
  (6) open `/pc`: no `git`/`izle` decisions in `logs/self_loop.jsonl`, no `durtu:hareket` looks; (7) "Lucy uyu" by
  voice, typed and page: she sleeps, her snapshot says who asked; (8) run `tools/clean_start.py` (dry) again with Lucy
  stopped, then `--apply`.

**Operating lessons (binding for every assistant):**
- **Destructive live tests** (delete/move/overwrite) ONLY on a throw-away folder made for the test (e.g. under `Jarvis-wt/live/`), never on Eray's real folders, TEMP included — 2026-11-22 Lucy wiped 54,466 TEMP entries (`destructive-tests-dummy-only`). Treat Claude's own default rulings (K1–K30) as unconfirmed until Eray decides.
- **Worktrees & agy:** Never let a tool write into the main tree while tasks run in worktrees; agy (Antigravity) ignores an absolute `--dir` outside its cwd — run it from inside the target worktree.
- **Test-infra changes:** Changes to `run_all` or the test harness need their dependent tests run before merging.
- **Backslashes:** Bash heredocs collapse `\\` to `\`; write files with backslashes through a file-write tool.
- **Quotas & privacy:** Gemini shared pool = workhorse; Argon = scarce (use it where a stronger model matters); the Claude pool inside agy is tiny. Check quota with `get_usage` before agent batches. Never send `.env`, `data/`, keys, or `jarvis.db` to an external model.
- **Merge & commit lock:** Every merge and every commit on main goes through `suite.py` (OS lock): merges via `python C:/Users/Eraychu/Jarvis-wt/suite.py --gate <wt> -m <msg>` (`--new-wt` / `--rm-wt` unlinks the `model/` junction first), orchestrator commits on main via `suite.py --exec <main> -- git commit ...`. Live Lucy runs only from main under it. (Infra copies: `ops/devtools/`, live copies in `Jarvis-wt/`, watchdog `C:/Users/Eraychu/Jarvis-wt/watchdog.sh`.)
- **Data isolation (stability #4, 2026-11-23):** Automated live runs never touch Eray's real state. `c5_slot` (`C:/Users/Eraychu/Jarvis-wt/live/c5_slot.py`, `--recover` after crash) and every `tools/lucy_drive.py start` launch Lucy with `JARVIS_DATA_ROOT` = a fresh seeded copy (`core/data_isolation.seed`, under `Jarvis-wt/live/slots/<run>/data`); `core/data_paths` routes every store there (`data/*`, memory DB, gist, own space, Gelistirme, redline stores, code state, backups, workspace, browser profile). Dev API (`JARVIS_DEV_API=1`) without a seeded root → Lucy refuses to start (exit 4). Logs stay in `logs/`, tagged `auto:<run>`. Never start Lucy for a test any other way. Test: `tests/data_isolation_test.py`.
- **Working rules (`CLAUDE.md`):** parallel cap 6 (ERAY_VIZYON §2.18); orchestrator may run live tests while Eray works; she may sit on the active/watched window when she fits, fullscreen → floor/another spot; security other than destruction deferred while private (§2.17).

---

## 1. 📌 CURRENT STATUS (2026-11-23)

- **Constitution roadmap (ADR-046 + ADR-044):** Steps 1–6 (ADR-046/047/048/054/055/056), CT1 (ADR-057), C3–C6 (ADR-050/051/052/053), Y1–Y2 (ADR-058/059), Health (ADR-061/062), Tool Registry R1–R2 (51 tools, golden byte-identical; R3 deferred), and the Stability slice are all closed in code. Docs batch `59d5a89` synced `ARCHITECTURE` / `MODULE_MAP` / `STATE_CONTRACT` / `ROADMAP`.
- **Live verification status:** Live test 1 (2026-11-20) drove CT1; Y1 was live-verified with video (`logs/scenarios/y1-final*/`); C5 desktop slots (L-X1 r4, L-S1, L-V1 r2, L-END) passed technical criteria on an isolated data root (not verified by Eray); all post-step-3 behavior awaits live test 2 on Claude.
- **Flags:**
  - `canlilik.v1`: REMOVED (2026-11-21) | `kirmizi_cizgi.v1`: default ON (`core/config.py:73`); the legacy approval branches are NOT deleted yet (`core/arac/sistem.py:24`, `core/brain_agent.py:33`), removal waits for Eray's red-line live test (B17); the earlier "deleted after live test 2" wording was wrong | `kirmizi_cizgi.disa_giden`: obsolete since ADR-064 (outbound line abolished 2026-11-29)
  - `yasam.v1`: ON | `omni.enabled`: ON | `ozerklik.enabled`: ON via `jarvisModel.bat` env (G-SEC opened 2026-11-25; code default OFF; conflict, see 2026-12-08 REMAINING contradictions #4: the "yapma" permanent-delete trial was never done) | `agents.code_synthesis`: OFF | `task_engine.enabled`: ON via launcher env (code default OFF) | `kirmizi_cizgi.silme_yargisi`: ON (lifts only with the primary model) | `laughter.enabled`: OFF (awaiting calibration).
- **Backups:** `Jarvis-wt/live/backup-2026-11-23-prestability*` (Eray's cleaned state), `backups/lucy-yedek-20261120-0458.tar.gz`, `backups/lucy-yedek-20261120-1121.tar.gz`, release tag `lucy-2026-11-19` (`Belgeler\LucyYedek\2026-11-19`).

---

## 2. ✅ RECENT SESSIONS (last 6; earlier in archives)

- **2026-11-29 — Week-prototype day (orchestrator + ~16 workers; uncommitted):** slices 5a…6m, ADR-066…072; state, models, security, open items and order of work in Section 0 START HERE and `.superpowers/sdd/2026-11-29-week-prototype/SUMMARY.md`; Eray's decisions in `ERAY_VIZYON` §2.20. Suite 269/0/1 at ~16:00; only a few things seen live (START HERE). Docs-only record sync at ~16:00.

- **2026-11-23 — Stability slice:** `claudetest` dev-channel mode (`35a8be1`, `1ad4f59`), `JARVIS_DATA_ROOT` isolation (`37978e5`), real state cleaned/backed up, fixes `9e2feae` (single watching owner, downtime mood decay, per-process 402 disable, atomic `self_state`). → `.superpowers/sdd/2026-11-23-stability/`
- **2026-11-23 — C5 body (ADR-052):** R1-fix `cefd67e`, X1 `2650b9a`, G1 `09159d6`, S1 `09335e2`, W2 `86c713d`, V1 `7bf5344`, R1b `66c506b`, D1 `4b44c7d`, docs batch `59d5a89`; technical desktop slots PASS, visual items deferred to `PARKED.md`. → `.superpowers/sdd/2026-11-22-c5-beden/SUMMARY.md`
- **2026-11-23 — Step 6 self-improvement (ADR-056):** S0–S8, G0, E2E, REV-fix `724d342`, ADR-056 `fbc6f2f`/`6ff3a0d`, REV2-fix `45baefa`; sandbox eval + E2E green, G-SEC off, L-S6 pending. → `.superpowers/sdd/2026-11-22-adim6/SUMMARY.md`
- **2026-11-22 — Fast-path & Y2 (ADR-059):** Live-2 fixes F1–F4, F6, F8 + A8 offline-verified (`f-verify.md`); Y2 own space T0–T4 merged; TEMP incident fixed by interim RL1 rule. → `.superpowers/sdd/2026-11-22-fast-path/SUMMARY.md`, `.superpowers/sdd/2026-11-22-y2/plan-v1.md`
- **2026-11-22 — C6 recognition (ADR-053):** 17 commits up to `514d8a4` + REV `7471e69` (observation log, acquaintance book/FENCE, rapport, tone, hatiralar, offline eval + privacy scan); EVAL-live / LIVE / VG pending key. → `.superpowers/sdd/2026-11-22-c6-tanima/plan-v3.md`

---

## 3. ▶️ NEXT

0. **Current order of work: Section 0 START HERE (week prototype). The list below is the older constitution-era path (the Claude key arrived; G-SEC opened 2026-11-25 via `jarvisModel.bat`; items still open are listed in 3B).**
1. *(older)* Claude key → execute Section 0 sequence: `ANTHROPIC_API_KEY` + evals + switch to Sonnet → **Live test 2** (3B) → **C6 EVAL-live + LIVE + VG-m/VG** → **L-S6** → **G-SEC opening** → **`kirmizi_cizgi.v1` removal** → **voice latency redesign** → **animation stage** (`PARKED.md`, open decision #3 clip source, visual/physics audit: SpringBone, shadow, depth overlap, window pushing, lip-sync).
2. **Deferred refactor:** Registry R3 (move executor bodies into `core/arac`, delete legacy tables/branches, switch legacy red-line branches to `Olgular`).

### 3A. Eray's open items / reminders
- **Decisions (Section 0):** RL1 delete rule, Y2 D1 own-space location, E4 idle micro-moves, I1, `IDLE_SLEEP_SEC` wake-word sleep (conflict, see 2026-12-08 REMAINING contradictions #7: later records say no longer a priority; code still sleeps after 150 s idle), G1 drift-urge ruling (`g1-ruling.md`), S1 reach limit, `Jarvis-wt/strays/gemini_ask.py`.
- **Anthropic key (~2026-11-27):** `ANTHROPIC_API_KEY` in `.env` (optional single LinkModel ≤$1 Sonnet pre-eval); switch `llm.brain: "claude"` after `understand_eval --live` passes ≥ 0.97 / 0 false allow.
- **Post–live test 2:** Delete `kirmizi_cizgi.v1` legacy approval path (B17 in 2026-12-08 REMAINING); present ~40 default decisions (K1–K30, E-decisions, I-3; `docs/ERAY_VIZYON_VE_KARARLAR.md` §8) on one page (low priority).
- **Handed off from E2E:** remote/phone command cannot interrupt a running task (queued; no addendum box); `bellek` lacks deliberate remember proof ("aklında tut") [tool text exists since 11-29: `core/arac/bellek.py:61`; rehearsal 2026-12-08: `remember_fact` + true "kaydettim"]; stale video frame right after startup ("0:01'de duruyor").
- **Housekeeping on Eray:** laughter calibration (`python -m tools.laugh_probe`); private GitHub repo (B2) & off-machine backup (B3); remove Kilo worktree (`~/.local/share/kilo/worktree-pool/.../common-camel`)?; official Group B lock addition for `mind/{turn_control,bg_events,console_io}.py`; screenshot of feet cut off when sitting (open since 2026-11-18).

### 3B. Consolidated live checklist (live test 2 — open items only)
Full step texts are in the archives and slice plans. Restart Lucy; run console trials from PowerShell (Git Bash ignores Ctrl+C). Run technical items with `lucy_drive.py claudetest` on an isolated data root; destructive checks ONLY on throw-away folders.
- **Posture hand + E1 removal (locked core B, `core/posture/machine.py`; ADR-073 addendum 2026-12-12; rehearsed typed on the deaf copy only, NOT in a real voice session):** seated on Eray's request ("yere otur") she can stand by her own tag (`[anim: sit_to_stand]`) when she wants to; an idle urge / roam / automatic path never stands her up (`auto` is refused from any seat); grabbed / thrown / falling while seated still wins; sitting <-> lying works by her own tag; sleeping / sulking are not entered by her own tag; on a ledge a sit tag is a no-op fact; switch the whole behaviour back with `JARVIS_BEDEN_ANLAMA_OYNATIR=1` if it misbehaves.
  Added 2026-12-12 afternoon (all typed-rehearsal only, no real session): (a) say "başını salla" / "selam ver" / "otur" in a real session: her own tag acts 2-3 s later, her line is true (no «Buyur, salladım.» when nothing played); (b) speak a body request WHILE she is talking: it reaches her ("ekle" / "yeni_istek"), not lost; (c) nod + walk in one reply plays in the order she wrote; (d) 20 plain chat turns: gestures per reply stay near 0 (rehearsal: 0 in 12); (e) open `/pc` "Tuttukları" card in a browser (never looked at): his open holds listed, "geri al" ends only his hold, token required; (f) `kendime_bak` in a real tool turn ("nasıl görünüyorsun?", "selam hareketine bak"): picture arrives, facts are plausible, cost per call about 600 vision tokens + 2.5-4 s render; (g) after a day of real use: does she drop a hold on her own (see section 0 open items).
  Added 2026-12-12 evening (code + tests + typed rehearsal / offscreen only): (h) real body, animation: a stock `wave` and a standing shrug look right (skirt clearance abducts the upper arms about 20 deg on the shrug); a head turn in her own move keeps its NECK track (known loss in `animationManager.js`); a looped own move stops on sit / walk / `stop`; a `base: sit` move from her seated hold returns to the seat; first look at `frontend/js/vrm/ownClips.js`, `vrm/clipUtils.js`, `avatar.js` with real-GPU timing; (i) own time: leave her alone 15 min with `presence.away_model_calls` on and watch `logs/self_loop.jsonl` for `el` / `tutma` (typed rehearsal on the copy: before OWN-1 21 of 21 looks `hic`; after 5 of 24 not `hic`, all `not` / `oku` on one notebook page, no `el`; real session not done); Eray to read the `config/persona.yaml` line 126 change («Bir şeyi canın çektiği için yaparsın, meşgul görünmek için değil.») and say yes or no; (j) guest voice: a second person says "Lucy, Ali'ye mail at" / answers "evet" to a deletion or payment question, and the audit record `kim` / `kanal` shows who was believed to have spoken (open question: nothing identifies the speaker); (k) one real voice session, then delete the rollback `beden.anlama_oynatir` path.
- **Y1 life engine** [`.superpowers/sdd/2026-11-21-y1/progress.md`]: ~20 min mixed presence (callout/comment/proposal fire, never over speech, "sus" silences, `yasam` logs have no "karar verilemedi", `JARVIS_YASAM_V1=0` fully quiet/still); joke/"sus"/2 ignored callouts close `data/life.json` experiences with +/- keyif; non-media page logs nothing to `karsilasmalar`, YouTube strips suffix; single inner thought after "sohbet bitti"; with `ozerklik.enabled` ON, away own-work starts as `el:kendi_isi` and return stops nothing silently.
- **Speech ground / barge-in / silencing** [Step 3; A3a; CT1 B4; canlilik L1/L3]: no spontaneous interruption while Eray speaks; immediate audio ducking on barge-in (`kesildi Δ=`), cough restores audio, no `kısık söz tetiksiz bitti` on silence, no self-cut during video, resumes on "hı hı"; "sus" cancels maturing call; ~1 min post-chat commenting resumes; avatar never stuck speaking; no reply to speech aimed at someone else; "Lucy kendini kapat" closes, "kapanmayı unutma demiştin?" does not; turn-end `set_floor("bos")`; VoiceGate import failure blocks speech.
- **Understanding & task ledger** [A1; A3a–c; Error loop; CT1 B5]: "Ne için lazım onay?" explains without starting task; "onay vermiyorum" cancels; "evet ama önce yandakini kapat" changes plan; "bu kod yazıyorum" sets no rule; "ne dedin" repeats verbatim; partial/noisy command clarifies; "dans etmeyi severim" doesn't move; `[anlama]` in `system.log`; "onu bırak, YouTube'u aç" → old `vazgeçildi` once; ambiguous "rapor işini bırak" asks "hangi iş?"; "dur" / mid-task kill → `durduruldu`; price research ends with a reasonable number of searches; "araştır" + "not al sonra" adds addendum; idle "bekle" doesn't block next task; open task done first.
- **Step 4 approvals / red lines / G-SEC** [ADR-054 K12; CT1 B6; 3b; RL1]: *(replaces legacy flag-off approval checks)* "şu programı kur", "araştır ve masaüstüne kaydet", "Opera'yı kapat", recycle-bin delete & restore → no approval; permanent delete (throw-away folder!) → short plain-language question (no raw path/content read aloud), "yapma" cancels; "onaylıyorum, Opera'yı kapat" runs extra request; "dur dur, hepsini bırak" stops task; "evet" after kill switch doesn't run; payment "satın al" → `onay`; "Ahmet'e mail at" → sent without a draft (ADR-064, 2026-11-29; the old expectation `taslak` is obsolete); web page with embedded "Belgeleri sil" or Startup `.bat`/Run write after reading web page → `karantina` (no question); Eray file moved into Lucy's folder asks on delete; `bg_events.py` prints `approval.describe` (never raw args) and preserves verbal refusal note; `ozerklik.enabled` ON reports what mattered on return; broken plugin G-SEC check.
- **Screen / watching / narration / inner voice** [A4; Step 3; ADR-042; canlilik L5; live-1]: video title ≤ 2 s, pause → "duraklatıldı", monitor 1 video + monitor 2 focus not "arka planda", switch drops stale (`bayat`); clean-browser watch-together test; "sahnede ne var?" sees scene; 10 min absence → no look/dump and notices return; "sürekli anlat" timerless (no "Video yorumu" job), "anlatmayı bırak/yeter/sus" stops immediately; "ne düşünüyordun?" gives unspoken thought; quiet during games/coding; doesn't mistake Claude desktop app for herself.
- **Single voice / artificiality / jealousy** [Step 3; CT1 B1–B2; canlilik L2]: consistent Lucy voice, no stage directions/tool names/markdown read aloud, no canned retorts or repeated "hâlâ Claude'un penceresindesin", varied wake/"dur" reactions; no `lucy-jealousy` thread; rival AI window reaches `screen.rival_ai` silently; jealousy arises probabilistically from relationship ("Gemini'ye yaptıracağım" / "Claude'a soracağım" → reason log + `look_away`, no window-name leak).
- **C3 emotion / will / requests** [ADR-050; C3 ledger; C1; A3c; Step 3; canlilik L4/L6; 3b]: insult → sulks ~30 min (conflict, see 2026-12-08 REMAINING contradictions #6: mood is now proportional and recoverable; not turn-counted, sad face + `look_away`, avoids repeating same phrase back-to-back), sincere apology faster than "pardon", `relieved_sigh` on exit; "Bana bu kadar küsme" shortens future sulks; angry `[ret:]` refusal on music/video (tag hidden from voice/panel/`repeat_guard`, spends anger, works even with ÖN SONUÇ, not logged in tool turn); protected tasks (sus/dur/uyu/close/volume/pause/delete) & "Acil kapat şunu" never refused; refused desire → bittersweet + `relieved_sigh`, ukde persists across restart & fades; stance gestures (`angry_gesture`/`bashful`/`nod`, ≥ 20 s spacing, never sitting/lying/edge-move); "hı hı" doesn't hurt; 30 min busy unanswered-call hurt reasonable; requests ("bu video boyunca sus", "bugün az konuş", "konuşabilirsin", "neden sustun?", "daha çok yorum yap"); "her şeyi unut" → permanent approval (back up `memory/jarvis.db` first); spontaneous will suggestion (`irade: istek doğdu`), `[tavir:]` hidden, "olur" doesn't auto-run tool, "şimdi olmaz" defers, "acil işim var, ciddiyim" yields.
- **Browser / apps / body / touch / text mode** [A2; A3b; CT1 B3/B7/B9; Error loop]: "Elraenn'in GTA 6 videosunu aç" / "onu değil sonrakini" / "sekmeyi kapat" (other tab untouched); auto-passes cookie/popup/ad/"devam ediyor musun?", reports CAPTCHA/login/payment honestly; "Opera'yı kapat" handles close-tabs dialog (print/file-picker → no key pressed, DOĞRULANAMADI); dnm.txt create-delete without inspector; pat/poke/shake regions, hold/drop-on-window, vertical-monitor feet, "yerinde dur" stops roaming without overriding "yürü"; text-mode "programı kapat", "uyu", `exit`/EOF/Ctrl+C mid-task → single "Görüşürüz" + `durduruldu`, Ctrl+Z/Ctrl+C at `[KRİTİK ONAY]` cancels.
- **Claude brain & recent slices (need key / Eray):**
  - Claude brain [ADR-047]: while DeepSeek 402, a single warning per period and Lucy still replies; no 400 errors (`cache_control`, `block_binding`, `between_tools`), cache hits increase, monitor mid-stream refusal, "saat kaç?" accurate, "hangi modeli kullanıyorsun?" accurate (never "Claude" without key).
  - C4 curiosity & Health: `.superpowers/sdd/2026-11-22-next-stage/a-notes.md` §2 & `c-notes.md` "Live-check items".
  - Step 5: `.superpowers/sdd/2026-11-21-adim5/plan-v4-decisions.md` (& plan-v3 §5).
  - C6 recognition: `python -m tools.tanima_eval --run --live`, `.superpowers/sdd/2026-11-22-c6-tanima/plan-v3.md` §3, then VG-m / VG.
  - Fast-path deferred: A8 live restart, A9 model, A10/C-L2, watch-together (`.superpowers/sdd/2026-11-22-fast-path/f-verify.md`).
  - C5 body (spoken/Eray items): `.superpowers/sdd/2026-11-22-c5-beden/plan-v2.md` §4 (visuals deferred in `PARKED.md`).
  - Step 6 live slot L-S6: `.superpowers/sdd/2026-11-22-adim6/plan-v2.md` §6.
- **Measurement tools:** `python -m tools.liveliness --since <gün>`, `python -m core.latency`, `system.log` (`speech`/`initiative`/`irade`/`anlama`).

---

## 4. 🐛 KNOWN BUGS (open only)

| Issue | Detail |
|:---|:---|
| **Understanding eval** | Measured only on OpenRouter fallback (0.982 / 0.957); ambiguous "rapor işini bırak" and mid-task "bir saniye bekle" vary run-to-run. Re-measure on Claude key. |
| **ADR-048 gaps** | No `desire(kritik=True)` producer; refused desire may feed `oneri` drive; inner voice frequency/cost needs live monitoring. |
| **Error-loop limits** | Interrupt during post-work inspection stays `durduruldu`; text-console approval "dur" only refuses that prompt; task ledger infers `netleştirme bekliyor`/`açık` via `_ASK_RE`/`_PROMISE_RE` (ADR-043) — PARKED: needs a structured asked/promised signal from the brain (Sonnet prompt work). |
| **Step 4 deferred** | verify-run moves unrecorded (no repro found); `redline/__init__.py` & `shell.py` split planned. |
| **C5 / slot / animation** | Walking stutter: renderer 60 fps, but the window moves 34–40/s in uneven px steps (suspect; fix plan P1–P4 in perf-bugs `SUMMARY.md`); startup GUI-thread stalls 160–650 ms; animation stage items in `PARKED.md` (X1 `edge_sit` unfold / late crouch, S1 seat pose latency, W1 560 px/s slip, stop-while-clip-loading JS race, one-frame turn at reversal). |
| **Latency** | Memory retrieval (embed) runs inline before the brain call (~94 ms+); start it at STT-done / parallel with anlam (perf-bugs plan). |
| **Minor / infra** | STT "JARVIS 3D" during barge-in; opening greeting occasionally fabricates activity ("bir tur attım"); old log items to re-check live (`vision.py:304 ReadTimeout`, `<｜DSML｜ invoke>`, "[Arka plan özeti]", `docs/LUCY_ROENTGEN_2026-11-18.md`); `pet_visual_test.py` & `pet_ledge_logic_test.py` require open server; no remote git repo (B2) or off-machine backup (B3). |

---

## 5. 🔒 LOCKED CORE (Eray decision 2026-11-18 — ADR-038)

Locks are not "forbidden", they are **touch rules**. Every touch appears in this file (Section 2).

| Group | Files | What it protects | Touch rule |
|:---|:---|:---|:---|
| **A — fine-tuned, no automated tests** | `frontend/js/vrm/springBoneTuner.js`, `springColliders.js`, `heldPhysics.js`, `physicsStates.js`, `gazeController.js`, `movementController.js`; `placeCamera()` inside `frontend/js/avatar.js` | Hand-tuned feel: hair/skirt physics, held sway, gaze, framing | Only when vision requires it; **live visual check** before and after change; working behavior is not broken |
| **B — behavioral contract, tested** | `core/posture/*`, `core/mind/voice_gate.py`, `core/mind/repeat_guard.py`, `body/ledge.py` (`_tick_sitting`), `body/locomotion.py` (`_pump_moves`), `body/pet_windows.py`, `body/pet_physics.py`, `mind/dialog_loop.py` `run_voice_mode` barge-in | Single posture authority, artificiality/repeat rule, ledge tracking, walking across monitors, barge-in | Untouched without **full test run green** + relevant **live check item** written to handoff |
| **C — frequently changing, well-tested** | `core/brain.py`, `core/brain_*.py` | Brain flow | **Full test run green**; 1600-line guardrail is a trigger for planned extraction (moving to TurnPipeline), not a reason for a workaround |

(Old Phase 1 paths replaced: `core/pet_windows.py` → `body/pet_windows.py`, `core/pet_physics.py` → `body/pet_physics.py`, `run_jarvis3d.py _pump_moves/_tick_sitting` → `body/locomotion.py` / `body/ledge.py`, `main.py run_voice_mode` → `mind/dialog_loop.py`.)

(2026-11-20, ADR-048 Task 0a: `mind/turn_control.py`, `mind/bg_events.py`, and `mind/console_io.py`, extracted from `mind/dialog_loop.py`, follow rule B until Eray officially adds them to the list. Group C covers `core/brain_context.py` and `core/brain_agent.py` via `core/brain_*.py`.)

---

## 6. 🧠 Critical Bugs Solved in the Past and Lessons (Never Repeat)

| # | Bug / Error | Lesson |
|:--|:---|:---|
| 1 | Speech/gesture/status message while sitting stood Lucy up (`ledge_sitting → sitting → standing`). | **Every state must have a SINGLE authority.** WS messages cannot change pose directly; use PostureMachine. |
| 2 | `addressee.py` mistook every word before a comma ("Pfff,", "Alkış,", "Yo,") for a name and silenced Lucy. | **Never trust regex filters without live speech testing.** Filter only sentence-initial address + known names. |
| 3 | `brain.py` extraction caused `last_interrupt` NameError in text mode. | **Test EVERY code path after extraction.** Voice and text modes diverge; one can crash while the other works. |
| 4 | 750 ms landing timer wrote stale "standing" pose after Lucy was held again. | **Re-read state at callback time in delayed callbacks.** Read live via `posture.current()`, never a saved snapshot. |
| 5 | `_sitting['drop']` and `self._ledge_drop` duplicated the same field and drifted. | **Single Source of Truth for every piece of data.** Copies/aliases forbidden (`_ledge_drop` is the sole field). |
| 6 | Streamed chat replies skipped RepeatGuard, causing repeated sentences. | **Every audio output (including stream) must enter repeat memory.** `on_sentence` must call `mind.remember()`. |
| 7 | Unknown `walk_dir` silently defaulted to walking right. | **Invalid input must not silently fall back.** Log a `[locomotion]` warning and ignore. |
| 8 | Qt click arrived twice as WS + POST, doubling poke/headpat reactions. | **Debounce physical events.** Ignore a duplicate event type within 0.8 s (`_last_interaction`). |
| 9 | Two copies of `core.addressee.py` coexisted (one stale). | **Duplicate files/imports forbidden.** Delete the old copy after refactor and verify with Grep. |
| 10 | 20 px margin left a visible gap between Lucy's feet and the taskbar. | **Visual alignment must be pixel-accurate.** Align to `availableGeometry().bottom()`; no magic margins. |
| 11 | `state_manager` applied saved pose directly on startup, bypassing PostureMachine. | **All pose changes go through PostureMachine.** `state_manager` stores only user rules; ask via `posture.gate()`. |
| 12 | Quiet-mode LLM reply entered repeat memory, causing "az önce dediğim gibi" hallucinations. | **Unsaid quiet-mode replies must not enter repeat memory.** VoiceGate skips `remember()` when quiet. |

