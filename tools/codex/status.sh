#!/usr/bin/env bash
# List delegated Codex tasks: bash tools/codex/status.sh [task-id]
# With a task id, prints its report (or the last few events while it runs).
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
root="$REPO/.codex-tasks"
[ -d "$root" ] || { echo "no codex tasks yet"; exit 0; }
if [ -n "${1:-}" ]; then
  d="$root/$1"; echo "status: $(cat "$d/status" 2>/dev/null)  started: $(cat "$d/started" 2>/dev/null)  finished: $(cat "$d/finished" 2>/dev/null)"
  if [ -s "$d/report.md" ]; then cat "$d/report.md"
  else tail -c 2000 "$d/events.jsonl" 2>/dev/null; echo; tail -5 "$d/stderr.log" 2>/dev/null; fi
  exit 0
fi
for d in "$root"/*/; do
  id=$(basename "$d")
  st=$(cat "$d/status" 2>/dev/null)
  line=$(grep -m1 '^STATUS:' "$d/report.md" 2>/dev/null)
  printf '%-32s %-10s %s %s\n' "$id" "$st" "$(cat "$d/started" 2>/dev/null | cut -c6-16)" "$line"
done
