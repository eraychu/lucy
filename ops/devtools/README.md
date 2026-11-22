# Dev tools snapshot (orchestrator infrastructure)

Versioned copies of the orchestrator scripts that live OUTSIDE the repo. The live copies are the ones in use:

| Live path | Snapshot | Purpose |
|---|---|---|
| `C:/Users/Eraychu/Jarvis-wt/suite.py` | `suite.py` | Merge gate: OS lock + FIFO queue; `--gate <wt> -m <msgfile>` (commit staged, rebase main, full suite + lint, ff-merge), `--exec <wt> -- cmd`, `--new-wt NAME`, `--rm-wt NAME`; exit 75 = lock busy |
| `C:/Users/Eraychu/Jarvis-wt/live/c5_slot.py` | `c5_slot.py` | Live desktop slot under the lock: `--slot S --branch B|none`, `--status`, `--recover`, `--restore-slot S [--apply]`; PRE/POST data manifests |
| `C:/Users/Eraychu/Jarvis-wt/watchdog.sh` | `watchdog.sh` | Optional orchestrator watchdog (agy jobs, stalls, data writes, main-tree changes) |

If `Jarvis-wt/` is missing: `mkdir C:/Users/Eraychu/Jarvis-wt/live`, copy `suite.py` and `watchdog.sh` to
`Jarvis-wt/`, `c5_slot.py` to `Jarvis-wt/live/`. After editing a live copy, refresh the snapshot here.
Excluded from ruff (`pyproject.toml` extend-exclude "ops"); not part of Lucy's runtime.
