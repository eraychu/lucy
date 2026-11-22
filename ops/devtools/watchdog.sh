#!/usr/bin/env bash
# Orchestrator watchdog: prints one line only when something changes or looks wrong.
cd /c/Users/Eraychu/Jarvis || exit 1
WF="C:/Users/Eraychu/.claude/projects/C--Users-Eraychu-Jarvis/8d9b004a-2245-46c5-80a3-62d60921436e/subagents/workflows"
IGN="$(dirname "$0")/watchdog_ignore.txt"
declare -A seen
snap_data() { ls --time-style=+%s -l data/*.json 2>/dev/null | awk '{print $6, $7}'; }
prev_data="$(snap_data)"
while read -r id st _; do [ -n "$id" ] && seen[$id]=$st; done < <(agy-job list 2>/dev/null | awk '{print $1, $2}')
prev_main="$(git status --porcelain 2>/dev/null)"
prev_head="$(git branch --show-current 2>/dev/null)"
while true; do
  # 1) agy jobs: state changes
  while read -r id st _; do
    [ -z "$id" ] && continue
    if [ "${seen[$id]}" != "$st" ]; then echo "agy job $id: $st"; seen[$id]=$st; fi
  done < <(agy-job list 2>/dev/null | awk '{print $1, $2}')
  # 2) stalled workflows: unfinished and no file activity for 20-25 min
  for d in "$WF"/wf_*; do
    [ -d "$d" ] || continue
    grep -qx "$(basename "$d")" "$IGN" 2>/dev/null && continue
    ns=$(grep -c '"type":"started"' "$d/journal.jsonl" 2>/dev/null); nr=$(grep -c '"type":"result"' "$d/journal.jsonl" 2>/dev/null)
    [ "${ns:-0}" -le "${nr:-0}" ] && continue
    newest=$(find "$d" -type f -printf '%T@\n' 2>/dev/null | sort -n | tail -1 | cut -d. -f1)
    [ -z "$newest" ] && continue
    age=$(( $(date +%s) - newest ))
    if [ $age -gt 1200 ] && [ $age -lt 1500 ]; then echo "possible stall: $(basename "$d") no activity for $((age/60)) min"; fi
  done
  # 3) writes to real data/ while Lucy is not running (grace 3 min after Lucy was last seen)
  lucy_n=$(powershell -NoProfile -c "@(Get-CimInstance Win32_Process -Filter \"Name like 'python%' and CommandLine like '%run_jarvis3d.py%'\").Count" 2>/dev/null | tr -d '\r\n ')
  [ "${lucy_n:-0}" -gt 0 ] && last_lucy=$(date +%s)
  cur_data="$(snap_data)"
  if [ "$cur_data" != "$prev_data" ]; then
    if [ $(( $(date +%s) - ${last_lucy:-0} )) -gt 180 ]; then
      changed=$(diff <(echo "$prev_data") <(echo "$cur_data") | grep '^>' | awk '{print $3}' | tr '\n' ' ')
      [ -n "$changed" ] && echo "data write without live Lucy: $changed"
    fi
    prev_data="$cur_data"
  fi
  # 4) main tree must stay untouched while tasks work in worktrees (tracked edits or staged files)
  cur_main="$(git status --porcelain 2>/dev/null)"
  if [ "$cur_main" != "$prev_main" ]; then
    new=$(diff <(echo "$prev_main") <(echo "$cur_main") | grep '^>' | cut -c3- | tr '\n' ';')
    [ -n "$new" ] && echo "main tree changed: $new"
    prev_main="$cur_main"
  fi
  # 5) main checkout left off its branch for > 1 poll without a live slot marker (C5 slot crash, R2-1)
  cur_head="$(git branch --show-current 2>/dev/null)"
  if [ "$cur_head" != "lucy/anayasa-2026-11-20" ] && [ "$prev_head" != "lucy/anayasa-2026-11-20" ] && [ ! -f /c/Users/Eraychu/Jarvis-wt/live/.slot_active ]; then
    echo "main checkout is on '${cur_head:-DETACHED}' with no live slot marker"
  fi
  prev_head="$cur_head"
  sleep 120
done
