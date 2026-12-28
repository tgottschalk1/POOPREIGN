#!/usr/bin/env bash
# Build a DARK SOULS REMASTERED character into the me3 package (mod/chr) for Nightreign.
#   tools/convert/build_ds1_boss.sh <ds1 chr id> <nr chr id to create> <nr donor chr id> [boss folder]
#   e.g. tools/convert/build_ds1_boss.sh c2250 c2250 c4600 bosses/DarkSouls1/TaurusDemon
# Reads the user's own installs (never writes to them); output: mod/chr/<nr id>.* (gitignored, never redistributed).
# The boss folder (default: the bosses/**/boss.json whose source.chr is <ds1 chr id>) holds the per-boss mapping data:
#   rig_map.json (donor bone -> boss bone), graph_map.json (NR graph role -> boss animation), anim_purposes.json.
#
# Pipeline (Milestones 3-4):
#   model + textures + skeleton (M3), then all animations (Havok 2015 spline -> 2018, lossless re-wrap, verified),
#   division anibnd + blf, the boss's own TAE (DS1 ids, events through tools/convert/tae_event_map_ds1_nr.json),
#   donor behaviour retargeted to the boss rig and its graph re-pointed at the boss animations, Boss Lab
#   animations.json. Every failure is reported (extracted/convert/<id>/*report*.json); nothing is dropped silently.
set -euo pipefail
cd "$(dirname "$0")/../.."
export MSYS_NO_PATHCONV=1
if [ "$#" -lt 3 ]; then echo "usage: $0 <source chr> <destination chr> <donor chr> [boss folder]" >&2; exit 1; fi
SRC=$1; DST=$2; DONOR=$3
for id in "$SRC" "$DST" "$DONOR"; do
  [[ "$id" =~ ^c[0-9]{4}$ ]] || { echo "invalid character id: $id" >&2; exit 1; }
done
BOSS=${4:-$(grep -l "\"chr\": *\"$SRC\"" bosses/*/*/boss.json 2>/dev/null | head -1 | xargs -r dirname)}
DSR="C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED/chr"
T=tools/NrTool/bin/out/NrTool.exe
PY=tools/.venv/Scripts/python.exe
W=extracted/convert/$DST
N=extracted/nr/chr
PROBLEMS=()
[ -x "$PY" ] || { echo "missing project Python environment: $PY" >&2; exit 1; }
dotnet build tools/NrTool/NrTool.csproj --no-restore -c Release -o tools/NrTool/bin/out
mkdir -p "$W" extracted/dsr/chr $N mod/chr
echo "== $SRC -> $DST (donor $DONOR, boss folder ${BOSS:-none})"
cp "$DSR/$SRC."* extracted/dsr/chr/
for name in $DONOR.chrbnd $DONOR.anibnd $DONOR.behbnd ${DONOR}_div00.anibnd; do
  [ -f $N/$name.dcx ] || $T extract /chr/$name.dcx $N >/dev/null
done

# 1. donor files under the new id (behbnd, anibnd base) - binder names / behaviour strings renamed
$T clone-chr "$DONOR" "$DST" mod
rm -f mod/chr/${DST}_div0*.anibnd.dcx                      # donor animations: other skeleton
# 2. model + textures
$T ds1-model extracted/dsr/chr/$SRC.chrbnd.dcx extracted/dsr/chr/$SRC.chrtpfbdt $N/$DONOR.chrbnd.dcx "$W" "$DST" | tail -2
cp "$W/${DST}_h.texbnd.dcx" "$W/${DST}_l.texbnd.dcx" mod/chr/
# 3. skeleton (Havok 2015 -> 2018 via soulstruct-havok read + HKLib write)
$PY tools/convert/ds1_skeleton_export.py "$DSR/$SRC.anibnd.dcx" "$W/skeleton_ds1.json" 2>&1 | grep -v WARNING | cut -c1-80
$T nr-skeleton $N/$DONOR.anibnd.dcx.unpacked/skeleton.hkx "$W/skeleton_ds1.json" "$DST" "$W/skeleton.hkx" | tail -1
# 4. chrbnd = model + ragdoll (= hurtboxes; source capsules, donor ragdoll as format template); the donor's physics
#    weights / cloth map the donor's bones -> removed
$PY tools/convert/ds1_ragdoll_export.py extracted/dsr/chr/$SRC.chrbnd.dcx "$W/ragdoll_ds1.json" 2>/dev/null | tail -1
$T nr-ragdoll $N/$DONOR.chrbnd.dcx.unpacked/$DONOR.hkx "$W/ragdoll_ds1.json" "$W/skeleton.hkx" "$W/${DST}_ragdoll.hkx" | tail -1
# HKLib's hknp output is not loadable as written (relative arrays, patch table, type attributes): fix it up against the
# donor's own ragdoll (docs/DISCOVERIES.md "HKLib-written physics files")
$PY tools/convert/hk_fix_relarrays.py "$W/${DST}_ragdoll.hkx" "$W/${DST}_ragdoll_fixed.hkx" $N/$DONOR.chrbnd.dcx.unpacked/$DONOR.hkx 2>/dev/null | tail -1
$T binder-replace mod/chr/$DST.chrbnd.dcx 200 "$W/$DST.flver" >/dev/null
$T binder-set mod/chr/$DST.chrbnd.dcx 300 $DST.hkx "$W/${DST}_ragdoll_fixed.hkx" >/dev/null
$T binder-set mod/chr/$DST.chrbnd.dcx 500 $DST.hkxpwv "$W/${DST}_ragdoll.hkxpwv" >/dev/null
$T binder-remove mod/chr/$DST.chrbnd.dcx 700 1200 >/dev/null || true
$T binder-replace mod/chr/$DST.anibnd.dcx 4000000 "$W/skeleton.hkx" >/dev/null
$T binder-remove mod/chr/$DST.anibnd.dcx 6300000 6300001 6300002 6300003 >/dev/null || true

# 5. animations: inventory, export (hk2015 spline data as is), hk2018 tagfiles, independent decode check
$PY tools/convert/ds1_anim_inventory.py "$DSR/$SRC.anibnd.dcx" "$W/anim_inventory.json" > /dev/null 2>&1 || PROBLEMS+=("inventory failed")
rm -rf "$W/anims" "$W/nr_anims"
$PY tools/convert/ds1_anim_export.py "$DSR/$SRC.anibnd.dcx" "$W/anims" 2>/dev/null | tail -1 || PROBLEMS+=("animation export: see $W/anims/manifest.json")
$T nr-anims "$W/anims" "$DST" "$W/nr_anims" | tail -1 || PROBLEMS+=("hk2018 write: see $W/nr_anims/nr_anims_report.json")
$PY tools/convert/verify_nr_anims.py "$DSR/$SRC.anibnd.dcx" "$W/nr_anims" > "$W/verify_nr_anims.txt" 2>/dev/null || PROBLEMS+=("decode check: see $W/verify_nr_anims.txt")
echo "decode check: $(tail -1 "$W/verify_nr_anims.txt")"
# 6. package: <id>_div00.anibnd.dcx + blf list in the main anibnd
$T pack-anims $N/${DONOR}_div00.anibnd.dcx $N/$DONOR.anibnd.dcx.unpacked/${DONOR}_div00.blf mod/chr/$DST.anibnd.dcx "$W/nr_anims" "$DST" mod/chr | head -1
# 7. the boss's own TAE (DS1 ids) in Nightreign's format
$T nr-tae "$DSR/$SRC.anibnd.dcx" $N/$DONOR.anibnd.dcx.unpacked/$DONOR.tae tools/convert/tae_event_map_ds1_nr.json "$DST" mod/chr/$DST.anibnd.dcx "$W/tae_report.json" | head -1
# 8. behaviour: donor rig data -> boss skeleton, shared graph -> boss animations
if [ -n "$BOSS" ] && [ -f "$BOSS/graph_map.json" ]; then
  RIG="$BOSS/rig_map.json"; [ -f "$RIG" ] || RIG=-
  $T nr-rig-retarget mod/chr/$DST.behbnd.dcx $N/$DONOR.anibnd.dcx.unpacked/skeleton.hkx "$W/skeleton.hkx" "$RIG" "$W/rig_report.json" | tail -1
  $T nr-graph-remap mod/chr/$DST.behbnd.dcx "$BOSS/graph_map.json" "$W/nr_anims" "$W/graph_report.json" > "$W/graph_build.log"
  cat "$W/graph_build.log"
  if grep -q "NO EVENT SLOT" "$W/graph_report.json"; then PROBLEMS+=("some clips have no graph slot: $W/graph_report.json"); fi
  # 9. Boss Lab animation list
  if [ -f "$BOSS/anim_purposes.json" ]; then
    $PY tools/convert/ds1_anim_list.py "$W/anim_inventory.json" "$W/anims/manifest.json" "$BOSS/anim_purposes.json" "$BOSS/animations.json" "$W/anim_requests.json"
  fi
else
  PROBLEMS+=("no boss folder with graph_map.json: behaviour graph left as the donor's (animations will not match roles)")
fi

# 10. Combat rows, including the inert native think row used by the DLL controller.
# Merge every configured import into one regulation; rebuilding one boss must retain the others.
SPECS=()
for params in bosses/*/*/params.json; do
  [ -f "$params" ] || continue
  folder=$(dirname "$params")
  source_info=$($PY -c 'import json,re,sys; j=json.loads(re.sub(r"//[^\n]*", "",open(sys.argv[1]).read())); print(j["source"]["npc_param"],j["source"]["behavior_variation"])' "$folder/boss.json")
  read -r npc variation <<< "$source_info"
  # Generated game data stays out of bosses/ and out of version control.
  combat="extracted/convert/params/$(basename "$folder")_combat.json"
  spec="extracted/convert/params/$(basename "$folder")_spec.json"
  mkdir -p extracted/convert/params
  $PY tools/convert/ds1_combat_export.py "$npc" "$variation" "$combat"
  $PY tools/convert/ds1_params_spec.py "$combat" "$params" "$spec"
  SPECS+=("$spec")
done
if [ ${#SPECS[@]} -gt 0 ]; then
  $PY tools/convert/merge_param_specs.py "$W/params_merged.json" "${SPECS[@]}"
  $T param-build "$W/params_merged.json" mod/regulation.bin
fi

echo "built mod/chr/$DST.* :"; ls -la mod/chr | grep "$DST"
if [ ${#PROBLEMS[@]} -gt 0 ]; then printf 'PROBLEM: %s\n' "${PROBLEMS[@]}"; exit 2; fi
echo "OK - no conversion failures"
