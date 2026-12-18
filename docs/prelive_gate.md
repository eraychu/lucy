# Pre-live gate: voice timing contract

Scope: signed STT capture spans in latency/timeline, duplicate audio-callback attribution, the permanent
`tests/voice_timing_contract_test.py` contract (4 tests), shared-ctypes handle safety, and process-job isolation.

## Verification result

**Green offline on unrestricted Windows.** The previous sandbox-bound failures were not reproduced; the full suite
and lint gate pass with no failures or timeouts.

- Full suite, run once offline:
  `python tests/run_all.py -j 6` (process-only cleared `JARVIS_ALLOWED_PROVIDERS`, `JARVIS_LLM_BRAIN`, and
  `GIT_CONFIG_*`; no real keys, shims, network, game, or paid provider)
  - **PASS 407 | FAIL 0 | TIMEOUT 0 | SKIP 1 | total 408**
  - The single skip is `pet_visual_test` (live server/`--live` required).
  - `proc_handles_test` passed in the suite (9.1 s); `windll_shared_mutation_test` passed (10.7 s);
    `voice_timing_contract_test` and the related voice/latency tests also passed.
  - All tests previously failing only in the restricted sandbox now passed: Playwright (`browser_settle_test`,
    `kendime_bak_test`), shutdown privilege (`desk_control_test`), headless Edge PDF (`doc_pdf_test`),
    temp/ACL paths (`redline_paths_test`, `sandbox_eval_test`), and process-tree termination
    (`task_engine_mission_test`, `task_engine_engine_test`, `task_engine_tools_test`).
- Focused tests and lint after the fixes:
  - `python tests/windll_shared_mutation_test.py` -> `OK (14 checks)`.
  - `python tests/proc_handles_test.py` -> `52/52 passed` (standalone, repeated with the host environment and with
    overrides cleared); production `core/proc_handles.py` already uses a private
    `ctypes.WinDLL("kernel32", use_last_error=True)` handle.
  - `python tools/lint.py` -> `LINT GEÇTİ`: ruff gate OK, S110 18 (ceiling 18), F401 50 (ceiling 50),
    BLE001 641 (ceiling 641), mypy (13 targets) OK. No ceilings were raised.
- `rss_mb()` runtime check after the private-handle change returned `(25.98, 25.98)` MiB for the current process.

## Resolution

- `tools/prelive_stt.py` now creates private `ctypes.WinDLL("kernel32", use_last_error=True)` and
  `ctypes.WinDLL("psapi", use_last_error=True)` handles instead of mutating the process-wide
  `ctypes.windll.kernel32` / `ctypes.windll.psapi` functions. Its `argtypes`/`restype` assignments therefore stay
  local to the tool and cannot corrupt other callers in the same process.
- `tests/proc_handles_test.py` failure diagnosis: the test source at `8c168de` and the production
  `core/proc_handles.py` source are unchanged from the current tree (`git diff 8c168de -- tests/proc_handles_test.py
  core/proc_handles.py` is empty). The reported failure did not reproduce standalone or in the full `-j 6` run;
  the available process actions are already isolated to test-owned process trees (Job Objects with `taskkill /T`
  fallback, and the test's child checks inspect only its own descendants). No fixture or production change was
  warranted, and no test was weakened or system process action added.
- The earlier scoped `tests/ct1_waste_test.py` subprocess-mock fix (delegating calls without `LUCY_DEL_PATH` to the
  real `subprocess.run`) remains in place and now passes in the full suite.

## Remaining limitations

- The suite is offline and synthetic: it does not exercise a real microphone/audio capture, live STT/TTS or LLM
  provider, paid network calls, desktop UI/screen/mic, or Unity/game runtime. `pet_visual_test` remains skipped
  without `--live`.
- Process-job tests use isolated test-owned PowerShell/Python children and do not prove behavior under every
  third-party job-object or antivirus configuration.
- The proc_handles failure was not reproducible in this environment; if it reappears, capture its exact command,
  failing check line, and environment before changing code.
- A single full-suite run is a snapshot, not a load-stress guarantee; voice/timeline timing contracts were not
  re-proven on Eray's live turns here.
