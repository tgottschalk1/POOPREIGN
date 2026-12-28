#!/usr/bin/env bash
# Bring a loaded Boss Lab session (player in the Roundtable / anywhere) to the Sparring Grounds with test mode on.
# Used after a manual or scripted Continue; tools/lab_test.sh --reuse then spawns there.
cd "$(dirname "$0")/.."
source tools/game_window.sh
umr() { for t in 1 2 3; do um "$@" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
key() { umr win drive --proc nightreign "focus" "scanmode on" "hold $1 ${2:-120}"; }
click() { umr win drive --proc nightreign "focus" "move $1 $2" "click $1 $2"; }
for i in $(seq 1 20); do grep -q "discovery: COMPLETE" logs/bosslab.log && break; sleep 3; done
sleep 4; key 0x4D 150; sleep 3; click $(sx 186) $(sx 972); sleep 1; key 0x46 150; sleep 12
printf 'test invincible home\n' > logs/lab_cmd.txt; sleep 12
grep "pos: player" logs/bosslab.log | tail -1
