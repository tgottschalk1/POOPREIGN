#!/usr/bin/env bash
# Agent test: visit the four Lords of the Fallen camps in a RUNNING test expedition, by day, and report who engaged and attacked.
#   tools/daybreak/test_camps.sh [--all] [--wait <s per creature>] [site ...]      default: 3230 3420 3830 3010 (never-seen creatures first)
# Before the start of the game: test_camps_rows.py, then test_regulation.py tools/daybreak/test_rows/camps_all.json; then test_run.sh.
set -u
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; PY="$D/../.venv/Scripts/python.exe"
opts=(); sites=()
while [ $# -gt 0 ]; do
  case "$1" in
    --all) opts+=(--all) ;;
    --wait) opts+=(--wait "${2:?seconds}"); shift ;;
    [0-9]*) sites+=("$1") ;;
    *) echo "unknown: $1"; exit 2 ;;
  esac
  shift
done
[ ${#sites[@]} -gt 0 ] || sites=(3230 3420 3830 3010)
[ -f "$D/test_rows/camps.json" ] || { echo "run test_camps_rows.py first"; exit 1; }
tasklist //FI "IMAGENAME eq nightreign.exe" 2>/dev/null | grep -qi nightreign.exe || { echo "the game is not running"; exit 1; }
for s in "${sites[@]}"; do "$PY" -X utf8 "$D/test_camps.py" go "$s" ${opts[@]+"${opts[@]}"} || echo "$s: stopped"; done
