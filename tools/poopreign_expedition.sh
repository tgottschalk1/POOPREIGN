#!/usr/bin/env bash
# POOPREIGN agent test: launch into the Roundtable Hold (tools/poopreign_session.sh), open M -> Expeditions, commence a
# solo expedition with the first target, wait for the expedition map, then take a census (logs/poopreign_census.json)
# and a map screenshot. Leaves the game running in the expedition (close it with tools/kill_test_game.sh).
#   tools/poopreign_expedition.sh            CENSUS_WAIT=seconds after landing (default 20)
set -u
cd "$(dirname "$0")/.."
source tools/game_window.sh
umr() { for t in 1 2 3; do um "$@" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
key() { umr win drive --proc nightreign "focus" "scanmode on" "hold $1 ${2:-150}"; }
bash tools/poopreign_session.sh >/dev/null
game_size
key 0x4D; sleep 3        # M: the hold's map menu, "Expeditions" first
key 0x46; sleep 4        # F: Expeditions
umr win shot --exe nightreign.exe logs/pr_exp_menu.png
key 0x46; sleep 3        # F: select the highlighted target
key 0x46; sleep 3        # F: Commence Solo Expedition
n=$(wc -l < logs/bosslab.log)
for i in $(seq 1 90); do  # the expedition map: the player is replaced (a load) and placed far from the hold
  tail -n +"$n" logs/bosslab.log | grep -q "havok re-centre" && break
  sleep 2
done
sleep "${CENSUS_WAIT:-20}"
printf 'poopreign census\n' > logs/lab_cmd.txt; sleep 3
umr win shot --exe nightreign.exe logs/pr_landed.png
grep -E "poopreign: (census|loop)" logs/bosslab.log | tail -3
