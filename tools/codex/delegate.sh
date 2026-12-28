#!/usr/bin/env bash
# Run one Codex task non-interactively in this repo (Claude -> Codex delegation).
#
#   bash tools/codex/delegate.sh <task-id> <task-file|-> [--full|--ro] [--model M] [--effort E]
#
# The task text is appended to tools/codex/PREAMBLE.md (standing rules + report
# format). Everything lands in .codex-tasks/<task-id>/:
#   prompt.md     what Codex was given
#   events.jsonl  Codex's JSONL event stream (tool calls, messages)
#   report.md     Codex's final message (STATUS / CHANGED / VERIFIED / ...)
#   status        running | done | failed:<exit code>
#   started, finished, pid
# Runs in the foreground; Claude starts it with run_in_background so it is
# notified on exit. Sandbox: workspace-write (repo only, network on) by default;
# --full = no sandbox (needed for DLL builds / vcpkg caches); --ro = read-only.
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
id="${1:?task id}"; task="${2:?task file or -}"; shift 2
sandbox=(-s workspace-write -c sandbox_workspace_write.network_access=true -c approval_policy="never")
extra=()
while [ $# -gt 0 ]; do
  case "$1" in
    --full) sandbox=(--dangerously-bypass-approvals-and-sandbox) ;;
    --ro) sandbox=(-s read-only -c approval_policy="never") ;;
    --model) extra+=(-m "$2"); shift ;;
    --effort) extra+=(-c "model_reasoning_effort=\"$2\""); shift ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
  shift
done

dir="$REPO/.codex-tasks/$id"
if [ -f "$dir/status" ] && [ "$(cat "$dir/status")" = running ]; then
  echo "task $id is already running" >&2; exit 3
fi
mkdir -p "$dir"
{ cat "$REPO/tools/codex/PREAMBLE.md"; echo; if [ "$task" = - ]; then cat; else cat "$task"; fi; } > "$dir/prompt.md"
rm -f "$dir/report.md" "$dir/finished"
echo running > "$dir/status"
date -Iseconds > "$dir/started"
echo $$ > "$dir/pid"

codex exec -C "$REPO" "${sandbox[@]}" "${extra[@]}" --color never --json \
  -o "$dir/report.md" - < "$dir/prompt.md" > "$dir/events.jsonl" 2> "$dir/stderr.log"
rc=$?
date -Iseconds > "$dir/finished"
if [ $rc -eq 0 ]; then echo done > "$dir/status"; else echo "failed:$rc" > "$dir/status"; fi
echo "== codex task $id: $(cat "$dir/status")"
[ -f "$dir/report.md" ] && cat "$dir/report.md" || tail -20 "$dir/stderr.log"
exit $rc
