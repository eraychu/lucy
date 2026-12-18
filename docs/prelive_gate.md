# Pre-live gate: voice timing contract

Scope: signed STT capture spans in latency/timeline, duplicate audio-callback attribution, and the permanent
`tests/voice_timing_contract_test.py` contract (4 tests).

## Verification result

**Not fully green in the current Windows sandbox.** The required work and contract tests pass, but the full suite
still has environment-bound failures that must be re-run on an unrestricted Windows session before declaring the
pre-live gate green.

- Full suite: `python tests/run_all.py -j 6 --save .tmp_voice_timing\baseline.md`
  - **PASS 396 | FAIL 10 | TIMEOUT 0 | SKIP 1 | total 407**
  - All owned/related timing and voice tests passed, including `voice_timing_contract_test` (4/4),
    `voice_latency_6e_test`, `ct1_live_voice_test`, `ct1_close_app_test`, `voice_stt_hedge_test`,
    `voice_stt_resilience_test`, `latency_pair_test`, `latency_attribution_test`, `latency_io_test`,
    `latency_prompt_test`, `speak_timing_test`, `redline_shell_test`, and `task_engine_gate_test`.
- Scoped test-mock fix: `tests/ct1_waste_test.py` patched `subprocess.run` globally, so the first lazy
  `platform.system()` probe (`subprocess.check_output` from `platform._syscmd_ver`) hit `_fake_recycle` and raised
  `KeyError: 'env'`. The mock now delegates calls without `LUCY_DEL_PATH` to the real `subprocess.run`; focused rerun
  passed: `CT1 ISRAF TESTI GECTI (58 kontrol)`. The full suite was not rerun after this focused fix, so the baseline
  above remains 10 failures; nine are environment-bound and listed below.
- Lint: `python tools/lint.py` passes all gates (`LINT GEÇTİ`): ruff gate OK, S110 18 (ceiling 18),
  F401 50 (ceiling 50), BLE001 641 (ceiling 641), mypy (13 targets) OK.
  - The host moved the temporary timing probes outside the checkout and restored the original lint scope.
  - The new broad `except Exception` in `voice/listener.py` (stale stream close across mic off/on) carries a scoped
    `# noqa: BLE001` reason, matching the file's existing `_swallowed()` convention; BLE001 stays at its ceiling.
  - `python -m ruff check core/latency.py voice/listener.py tools/voice_timeline.py
    tests/voice_timing_contract_test.py tests/ct1_waste_test.py` -> `All checks passed!`.
- Focused tests after the fixes:
  - `python tests/voice_overlap_test.py` -> `37/37 passed`.
  - `python tests/mic_off_on_invalidation_test.py` -> `MIKROFON KAPAT-AC GECERSIZLIK TESTI GECTI (69 kontrol)`.
  - `python tests/voice_timing_contract_test.py` -> `Ran 4 tests ... OK`.
  - Direct runs of the last two tests hit `PermissionError` here because `tempfile.mkdtemp`/`TemporaryDirectory`
    create POSIX `0700` directories under the harness temp root that the confined token cannot read or clean up.
    The passing reruns used an in-process `os.mkdir` shim forcing `0o777` for temp directory creation; test source
    files were not modified.
- Turn-id check: production `voice/listener.py` already sets each voice turn id with `uuid.uuid4().hex`, not a
  process-local counter, so no additional uniqueness change was needed.

## Environment-bound failures

| Test | Observed failure | Root cause / classification |
| --- | --- | --- |
| `browser_settle_test` | Playwright cannot launch `driver\node.exe` (`[WinError 5] Erişim engellendi`) | Sandbox denies Node executable launch. |
| `kendime_bak_test` | Same Playwright Node launch access denied; render produces no image | Sandbox denies Node executable launch. |
| `desk_control_test` | `SeShutdownPrivilege` cannot be enabled; `AbortSystemShutdownW` returns 5 instead of 1116 | Sandbox process token lacks shutdown privilege / denies API. |
| `doc_pdf_test` | 21/42 pass; Edge exits `2147483651` without producing PDF, cascading to `dosya bulunamadı` and `FileNotFoundError` | Headless Edge cannot produce output in sandbox; downstream failures are missing fixtures, not PDF read/write logic. |
| `redline_paths_test` | 83/86; `%TEMP% + ' \x'`, `+ '..\x'`, and `\\?\` variants classify as `gecici` instead of `eray` | Harness `%TEMP%` is nested under `...\Temp\dsh-TKtY54`; siblings of that folder still live under the parent `Temp` root, unlike a normal `...\Local\Temp` layout. |
| `sandbox_eval_test` | `KumHavuzuYok: izin verilemedi (5: Successfully processed 0 files; Failed processing 1 files ... runtime: Erişim engellendi)` | Sandbox ACL (`icacls`) setup denied. |
| `task_engine_mission_test` | Timeout assertion: grandchild process still alive (`süreç AĞACI öldü`) | `taskkill /T /F` denied in sandbox; synthetic probe returned exit 1 with `ERROR: Access denied` and left the child alive. |
| `task_engine_engine_test` | `cancel_kills_children()`: processes started on cancel still alive | Same sandbox `taskkill` denial. |
| `task_engine_tools_test` | `kayıtlı PID öldürülebilir` assertion fails; spawned PID stays alive | Same sandbox `taskkill` denial. |

## Coverage gaps and re-run requirement

- The contract tests use synthetic latency/timeline records and fakes; no real microphone/audio capture, live STT/TTS
  provider, or desktop voice turn was exercised in this sandbox.
- Real Windows PDF/OCR, Playwright rendering, privileged shutdown, ACL sandbox setup, and process-tree killing remain
  unverified here because the sandbox denies them.
- Re-run the full suite and `python tools/lint.py` on an unrestricted Windows session before the live gate, and run
  the two tempfile-backed focused tests directly without the sandbox-only `os.mkdir` shim. The full suite baseline
  above was not rerun after the scoped `ct1_waste_test.py` fix; no lint ceilings were raised.
