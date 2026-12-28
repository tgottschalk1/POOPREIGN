#!/usr/bin/env bash
# Rebuild every RoR2 character end to end after an extractor / effect / controller change (game must be closed):
# effects re-extracted (ror2_vfx.py), character rebuilt + installed (build_ror2_enemy.py), its effect world exported +
# installed (export_effects.py, install_effects.py), then the death mist re-applied to the rebuilt models
# (tools/death_mist.py; a rebuild replaces chrbnd / anibnd) and the regulation reinstalled (seed preserved).
#   bash tools/ror2/rebuild_all.sh [key ...]      (default: the whole roster)
set -u
cd "$(dirname "$0")/../.."
PY=tools/.venv/Scripts/python.exe
if tasklist //FI "IMAGENAME eq nightreign.exe" 2>/dev/null | grep -qi nightreign.exe; then
  echo "nightreign.exe is running - not rebuilding" >&2; exit 1
fi
KEYS=("$@")
[ ${#KEYS[@]} -eq 0 ] && KEYS=($($PY -c "import json;r=json.load(open('data/ror2_roster.json'))['models'];print(' '.join(k for k,v in r.items() if v.get('dst') and not v.get('skip')))"))
mkdir -p logs/ror2_rebuild
fail=()
for k in "${KEYS[@]}"; do
  log=logs/ror2_rebuild/$k.txt
  {
    $PY tools/ror2/ror2_vfx.py "$k" && \
    $PY tools/ror2/build_ror2_enemy.py "$k" --install && \
    $PY tools/ror2/export_effects.py "$k" && \
    $PY tools/ror2/install_effects.py "$k"
  } > "$log" 2>&1 && echo "OK $k ($(grep -c 'hit sound' "$log") hit sounds)" || { echo "FAILED $k (see $log)"; fail+=("$k"); }
done
$PY tools/death_mist.py 2>&1 | tail -1
bash tools/ror2/reinstall_regulation.sh
$PY tools/poopreign/validate_native_package.py 2>&1 | tail -1
[ ${#fail[@]} -eq 0 ] || { echo "failed: ${fail[*]}"; exit 1; }
