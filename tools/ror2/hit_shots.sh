#!/usr/bin/env bash
# Screenshots at RoR2 hit-runtime moments (agent check: does something visible meet the player when a hit lands?).
# Needs a running Boss Lab session started by tools/lab_test.sh (muted). For each registry id: spawn it in front of
# the camera, then for SECONDS watch logs/bosslab.log and shoot logs/hits_<id>_<n>.png 0.25 s after a projectile
# launch ("launch") and at each hit ("hit"), at most MAX per id.  Usage: tools/ror2/hit_shots.sh <id> [id...]
set -u
cd "$(dirname "$0")/../.."
SECONDS_PER=${SECONDS_PER:-25}; MAX=${MAX:-6}
labcmd() { printf '%s\n' "$@" > logs/lab_cmd.txt; for i in $(seq 1 20); do [ -f logs/lab_cmd.txt ] || break; sleep 0.3; done; }
shot() { um win shot --exe nightreign.exe "logs/$1.png" >/dev/null 2>&1; }
for id in "$@"; do
  labcmd "spawnfront $id"
  start=$(wc -l < logs/bosslab.log); n=0; seen=$start; end=$((SECONDS + SECONDS_PER))
  while [ $SECONDS -lt $end ] && [ $n -lt $MAX ]; do
    now=$(wc -l < logs/bosslab.log)
    if [ "$now" -gt "$seen" ]; then
      ev=$(sed -n "$((seen + 1)),${now}p" logs/bosslab.log | grep -o "launches [A-Za-z0-9]*\| [a-z]* hit Strike[A-Za-z0-9]*" | tail -1)
      seen=$now
      if [ -n "$ev" ]; then
        case "$ev" in launches*) sleep 0.25 ;; esac
        n=$((n + 1)); shot "hits_${id}_$n"; echo "$id $n: $ev"
      fi
    fi
    sleep 0.1
  done
done
