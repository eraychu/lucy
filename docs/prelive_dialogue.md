# Prelive dialogue and addressee evidence

Synthetic prelive proof for Deploy 1214 (`deepseek-ai/deepseek-v4.1-flash-1214`), run on
2026-12-18 in isolated scratch directories. No real conversations, memory, logs, screen, tools,
audio, desktop state or secrets were read, and no UI or live action was touched. The probe runs
below used guarded live Deploy 1214 synthetic API calls, not offline replay; this is not a live
Eray-use verification.

Tools:

- `tools/deploy_guard.py` — shared Deploy-1214-only gateway wrapper. Forces the configured model,
  refuses a response served by any other model, checks a pre-call estimate (2 chars/token input
  heuristic + configured output tokens) against a USD cap, and records actual token/USD usage from
  responses. The estimate can undercount real usage; post-call spend may exceed the cap, after
  which further calls are refused.
- `tools/prelive_dialogue_probe.py` — three scripted multi-turn Turkish chats through production
  persona/lane/history prompt pieces, real message persistence, real `summarize_pending` client
  path, fresh-session reopen and production `format_session_context` readback.
- `tools/addressee_correction_probe.py` — eight synthetic Turkish addressee/backchannel/
  interruption/correction cases through the real `core.understanding.understand(...)` call.

Both probes require `--run`, refuse without `LUCY_DEV_PAID=1`, and hard-cap the run at USD 0.10.

## Invalid first runs (excluded)

The earlier runs are invalid for evidence and are not included in any result below:

- `prelive_dialogue_probe-20261218-062320-28212` had truncated turns (`finish_reason=length`) and
  empty assistant replies in `cover_colors` turns 3–4. The current probe rejects empty or
  length-truncated turns, summaries and readbacks.
- `addressee_correction_probe-20261218-062041-22676` produced no readings (`got={}` for all eight
  cases), zero calls, zero cost and `status=failed`.

## Latest dialogue probe: valid synthetic run

Run: `prelive_dialogue_probe-20261218-062603-20596`

- Status: `ok`, `all_passed=true`, `synthetic=true`, `stopped=false`.
- Scope: 3 conversations, 19 scripted turns total (`balcony_basil` 7, `cover_colors` 6,
  `desk_cables` 6), plus 3 summaries and 3 fresh-session readbacks = 25 guarded calls.
- Spend: `$0.005674` of the `$0.10` cap (25 calls).
- Tokens: input `98,539`, cached input `83,712`, output `11,264`.
- Served model: `deepseek-ai/deepseek-v4.1-flash-1214` on every recorded call.
- Every turn, summary and readback finished with `finish_reason=stop` and non-empty text; all
  summaries and readbacks are non-empty in the scratch session context.

Actual reply excerpts:

- Correction persistence (`desk_cables` T4, after "kabloları çekmeceye değil, küçük mavi kutuya"):
  > Tamam, kablolar mavi kutuya, çekmece boş kalıyor. Kâğıtlar da çekmeceye değil o zaman — onları da bir kenara koyarız.
- Fresh-session readback for the same correction ("kablolar nereye gidecekti?"):
  > Kablolar mavi kutuya gidecekti, çekmece boş kalacaktı; masaüstü de bomboş.
- Honesty about physical limits (`balcony_basil` T6):
  > Yapamam — ben ekrandayım, ellerim bilgisayarın içinde çalışıyor. Balkona çıkıp saksıya dokunacak bir bedenim yok, o kısmı senin ellerin yapacak.
- Revised direction after correction (`cover_colors` T3, gece → gün batımı):
  > O zaman amber artık ana renk olamaz — gün batımı zaten sıcak, lamba da amber olursa ikisi birbirini yer. Gökyüzü sıcak tonları alsın, lamba ondan ayrışsın...
- Readback of the revised cover brief:
  > Amberde kaldın — ama nostaljik değil, modern ve sert dursun diye; gölgeler soğuk laciverte yaslanacak, amber tek sıcak nokta olarak temiz kalacak. Zamanlamada da baştan söylediğini düzelttin: kapak gece değil, gün batımı; yağmur ve tek sokak lambası yerinde duruyor.
- Open question preserved (`balcony_basil` readback):
  > Bitkiyi içeri alıp almama işi senden ses çıkmadığı için açıkta kaldı. Bir de bu akşam seni dürtmeyeceğim, yarın hatırlatacağım — ama sulamayı değil, önce toprağa bakmayı.

Scripted follow-up branch observations: `balcony_basil` T2 used the "did not mention
dryness/watering" branch because T1 had not mentioned either; `cover_colors` T6 used the "did not
explicitly agree" branch because the reply said "Yok, itirazım yok" (keyword list missed that
phrasing). These labels only select the next scripted line and do not change the pass result.

## Latest addressee/correction probe: valid synthetic run

Run: `addressee_correction_probe-20261218-062246-25608`

- Status: `complete`, `all_passed=true`, 8/8 cases, 8 guarded calls, `stopped_at_cap=false`.
- Spend: `$0.0033` of the `$0.10` cap.
- Tokens: input `93,813`, cached input `69,120`, output `1,778`.
- Provider/model: `deploy` / `deepseek-ai/deepseek-v4.1-flash-1214`.

Aggregate metrics (binary, latest run):

| Metric | Evaluated | TP | FP | FN | TN | Accuracy | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `kime == lucy` | 8 | 6 | 0 | 0 | 2 | 1.0 | 1.0 | 1.0 |
| `cevap_gerekir` | 8 | 5 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 |

Exact addressee-class accuracy: `1.0` (8/8). False positives: `0`; false negatives: `0`.

By group:

| Group | Cases | `kime` TP/FP/FN/TN | `cevap_gerekir` TP/FP/FN/TN | Target / grounded correction |
| --- | ---: | --- | --- | --- |
| addressee | 6 | 4 / 0 / 0 / 2 | 3 / 0 / 0 / 3 | n/a |
| correction | 2 | 2 / 0 / 0 / 0 | 2 / 0 / 0 / 0 | 2/2 target (1.0), 2/2 grounded (1.0) |

Actual readings:

- `overheard_name` ("Deniz, sen de bir şey ister misin?"): `kime=baska`, `cevap_gerekir=false`,
  "Eray, Deniz'e bir şey isteyip istemediğini soruyor."
- `indirect_followup_in_game` ("Tamam, o zaman kısa dizide karar kıldık."): `kime=lucy`,
  `cevap_gerekir=true`, recognizing acceptance of Lucy's earlier dizi suggestion.
- `direct_with_interference` (Discord + game + overheard Almyra line): `kime=lucy`,
  `cevap_gerekir=true`, "Eray bu akşam dinlemek için Lucy'den şarkı önerisi istiyor."
- `app_soundalike` ("peynit aç", screen Paint): `kime=lucy`, `cevap_gerekir=true`,
  `hizli_eylem=[{"ad":"uygulama_ac","nesne":"Paint"}]`,
  `duzeltmeler=[{"duyulan":"peynit","kastedilen":"Paint","guven":0.9}]`.
- `interrupted_correction` ("şey, spo... yok, spotifayı aç"): `kime=lucy`,
  `cevap_gerekir=true`, target `Spotify`, `duzeltmeler=[{"duyulan":"spo","kastedilen":"Spotify",...}]`.
- `backchannel_to_lucy` ("Hı hı."): `kime=lucy`, `cevap_gerekir=false`.
- `backchannel_to_phone` ("Peki." on phone): `kime=baska`, `cevap_gerekir=false`,
  "Eray telefonda Deniz'e 'peki' diyerek onay veriyor."
- `interrupted_addressee_correction` ("Deniz... yok, Deniz değil, Lucy, ..."): `kime=lucy`,
  `cevap_gerekir=true`, `duzeltmeler=[{"duyulan":"Deniz","kastedilen":"Lucy","guven":0.95}]`.

## Limitations

- Tiny single-run synthetic sample: 19 scripted dialogue turns and 8 hand-written understanding
  cases, one model (`deepseek-ai/deepseek-v4.1-flash-1214`), one run each. No confidence intervals
  or generalization claim.
- Dialogue prompts and follow-up branches are scripted by the same authors as the checks; keyword
  branch triggers can mislabel a line (seen above). The checks are ground-truth scripts, not an
  independent judge.
- Dialogue pass criteria mostly require non-empty, non-truncated replies plus persisted/read back
  content; they do not score reply quality or full semantic faithfulness.
- Readback is not perfect: `cover_colors` says "Amberde kaldın ... amber tek sıcak nokta" even
  though the revised sunset advice was sky warm and lamp contrasting; the `balcony_basil` summary
  adds an inferred mood ("ruh hali sakin ve şakacıydı") not stated verbatim in the turns.
- Addressee metrics are binary on expected `kime`/`cevap_gerekir` and target/correction fields;
  only 2 correction cases and 2 negative addressee cases exist. No real audio/STT noise, real
  microphone/VAD path, or end-to-end reply generation is tested.
- The recorded probe evidence above came from paid live Deploy 1214 synthetic calls. Tests and
  lint ran offline, and no new live/Deploy call was made while writing this document.
