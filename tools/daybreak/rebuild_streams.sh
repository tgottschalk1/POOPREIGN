#!/usr/bin/env bash
# Rebuild every stream that depends on the encounter numbers, in order; stops at the first failure. Writes only extracted/daybreak.
cd C:/GameMashups/NightreignBossMashup || exit 1
export PYTHONUTF8=1; P=tools/.venv/Scripts/python.exe
step(){ local n=$1; shift; local s=$(date +%s); "$@" > logs/chain_$n.log 2>&1; local r=$?; echo "$n $r in $(( $(date +%s)-s )) s"; [ $r = 0 ] || { tail -4 logs/chain_$n.log | cut -c1-400; echo "CHAIN STOPPED"; exit 1; }; }
step lotf $P tools/daybreak/lotf_stream.py
step raids $P tools/ror2/check_daybreak_raids.py
step encounters $P tools/daybreak/encounters_stream.py
step mhw_edits $P tools/mhw/stage_daybreak.py --edits
step hk $P tools/daybreak/hk_stream.py
# the shared files (two minutes) only need the names of encounters and hk
( step shared $P tools/daybreak/chr_stream.py shared ) & shared=$!
step balance $P -B tools/daybreak/balance_stream.py
step balance_check $P tools/daybreak/balance_check.py
step loop $P tools/daybreak/loop_stream.py
step items $P tools/daybreak/items_stage.py
step item_art $P tools/daybreak/item_art.py
step soft_fx $P tools/daybreak/soft_fx.py
step mist $P tools/daybreak/mist_check.py --fix
step regulation $P tools/daybreak/regulation.py
# reads the finished regulation: rare bosses, camps, items and strikes per loop, then proves that everything can appear
step loop_tables $P tools/daybreak/loop_tables.py
step loop_coverage $P tools/daybreak/loop_coverage.py
wait $shared || { echo "CHAIN STOPPED"; exit 1; }
echo "CHAIN OK"
