#!/usr/bin/env bash
# Rebuild the combined regulation and reinstall it without rerolling the installed POOPREIGN native plan (seed and
# encounter choices preserved). Needed after any RoR2 build that changes params or hashed inputs (ror2.json,
# data/enemies.json): the launcher refuses a stale native package. Game must be closed.
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=tools/.venv/Scripts/python.exe
out=$("$PY" tools/convert/build_sekiro_regulation.py 2>&1 | tail -1)
build=$(printf '%s' "$out" | grep -o 'regulation-[0-9-]*' | tail -1)
[ -n "$build" ] || { echo "regulation build failed: $out" >&2; exit 1; }
"$PY" tools/scaling/reinstall_current.py "extracted/sekiro/build/$build" 2>&1 | tail -1
