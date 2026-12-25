# AI_OPERATOR_NOTES — tooling facts and gotchas for every assistant

> [Geliştirme kuralları](../AGENTS.md) · [Güncel kanıt](../AI_HANDOFF.md) · [Kabul planı](spine_autonomy_plan.md)
> 22 Aralık 2026. Tekrar oynatma, izole sürücü ve gerçek kullanıcı denemelerini ayrı raporla. Mikrofon kapalıyken sesli kullanım kanıtlanmaz.

## 1. Proving Lucy works (fastest first)
- **Replay bench** (`tools/replay_bench.py`): his real past turns, blind picks when it matters. (Claude subscription ended,
  so do not call `claude -p`; use Deploy DeepSeek 1214 or free web pools.)
- **Work bench** (`tools/work_eval.py`): tool-lane jobs, check the active provider first. Check model authorization and the recorded spending cap in line with [AGENTS.md](../AGENTS.md).
- **Live copy:** `tools/lucy_drive.py start --dev` (isolated data root under `Jarvis-wt/live/slots/`, mic off), then
  `say`, `claudetest` (dev flag that skips her will for technical checks; red lines, quarantine and secrets still
  apply), `tail`, `shot`, `state`, `stop`. It shares port 8765 and his `/pc` tab and speaks on his speakers — tell him.
- **His real use** is the final proof: `logs/jarvis.log`, her lines, `data/usage.json` (spend: read the provider
  console too — copies write their own ledgers).
- Her windows are excluded from capture (`WDA_EXCLUDEFROMCAPTURE`, `body/pet_windows.py`); for video set
  `JARVIS_ALLOW_SELF_CAPTURE=1` and use `tools/lucy_video.py`.
- Destructive tests only on a throw-away folder: on 2026-11-22 a relaxed ruling let her wipe 54,466 entries of his
  `%TEMP%`. A slot isolates data, not the disk.

## 2. Environment
- System Python 3.12, no `.venv`. Tests `python tests/run_all.py -j 6` (foreground), lint `python tools/lint.py`.
  The pre-commit hook runs a secret scan, lint and fast tests.
- Commit author in this repo: `Eraychu <eraychu@local>` (no global git identity is set; pass `-c user.name/-c
  user.email`).
- Worktrees live in `C:/Users/Eraychu/Jarvis-wt/` (nested ones break ruff). Parallel work: `python
  C:/Users/Eraychu/Jarvis-wt/suite.py --new-wt <slug>`, merge with `--gate <wt> -m <msg-file>`, `--rm-wt <slug>`;
  other commits on the branch via `suite.py --exec`. After changing shared test infra, run the tests that import it.
- Bash heredocs collapse `\\` to `\`: write such files with a file tool.
- Orphans: dead sessions leave `watchdog.sh` / `agy-job` loops and an AI Studio Camoufox proxy (~1.4 GB). A process
  with no live `claude.exe` ancestor is an orphan; the Claude app, Opera, terminal tabs and live MCP servers are not.
- Never put remove/uninstall/delete commands in a runnable `powershell` block in a reply — Eray clicks Run buttons.

## 3. Free text pools (non-secret work only; verify their output)
- **Gemini app (AI Pro):** `C:\Users\Eraychu\gemini-app\` (needs a fresh Firefox cookie export by Eray; never read or
  send `cookies.txt`, `cookies.json`, `cookie_cache/`).
- **AI Studio proxy:** `C:\Users\Eraychu\aistudio-proxy-src\` (`http://127.0.0.1:2048/v1`; sometimes empty/503 —
  retry or switch).
- **OpenRouter free:** `C:\Users\Eraychu\openrouter-free\or_ask.py`; only `:free` ids (the account has paid credit).
- **Antigravity (agy):** Gemini pool; `/usage` in agy shows quota.
- Never send `.env`, `data/`, keys, `jarvis.db` or cookies to any external model.

## 4. Sağlayıcı ve çalışma koşulları

Canlı ve geliştirme için varsayılan tercih Deploy DeepSeek 1214. Etkin model, görsel destek ve düşünme ayarını kullanılan yolda doğrula. Eski ortam örneklerinden veya model adından etkin ayar çıkarma. Sağlayıcı sorunu ücretli geçiş izni vermez. Yetki için [AGENTS.md](../AGENTS.md) geçerlidir.

## 5. Reminders Eray asked for
- Remove the legacy `kirmizi_cizgi.v1` approval path once the new one is verified (still in `core/`).
- Present the ~40 default rulings Claude made for him as one grouped page (decisions doc).
- Old live-test-3b leftovers: repeat-jab, 10-min absence, "yapma" on permanent deletion.

## 6. İş bölümü ve iletişim

[AGENTS.md](../AGENTS.md) prompt biçimini, çalışma kurallarını ve bütçeyi belirler. Model seçimi ve yardımcıların görevleri için [ajan yönlendirmesine](CODEX_AGENT_ROUTING.md) bak. Eski bakiye ve kota tahminlerini güncel izin veya kullanılabilirlik kanıtı sayma.

Eray’a gerçek model adlarıyla, kısa ve anlaşılır Türkçe yaz. Sonuç, kanıt ve açık kalan noktaları kolay okunur biçimde aktar.
