#!/usr/bin/env bash
# Codex polish-ror2-sekiro (.codex-tasks/polish-ror2-sekiro/report.md): Bull horn material, Jellyfish / Clay Templar / Imp Overlord.
set -u
cd "$(dirname "$0")/.."
export PATH="$PWD/tools/pyshim:$PATH"
tools/.venv/Scripts/python.exe tools/convert/sekiro_owner_effects.py --install extracted/sekiro/bull_material_stage/manifest.json || exit 1
bash tools/ror2/rebuild_all.sh jellyfish claybruiser impboss
