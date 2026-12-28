#!/usr/bin/env bash
# Stand the invincible player still at a few distances from each enemy and let its own AI attack (agent tests).
# Needs a Boss Lab session already in the arena (tools/lab_test.sh leaves one running); then:
#   bash tools/lab/hit_probe.sh <id> [id...]      env DISTS="3 8 16" (m), HOLD=14 (s per distance)
# Read the result with tools/lab/hit_probe.py --since <the printed start time>.
set -u
cd "$(dirname "$0")/../.."
DISTS=${DISTS:-"3 8 16"}; HOLD=${HOLD:-14}
labcmd() { printf '%s\n' "$@" > logs/lab_cmd.txt; for i in $(seq 1 20); do [ -f logs/lab_cmd.txt ] || break; sleep 0.3; done; }
echo "start $(date +%H:%M:%S)"
for id in "$@"; do
  labcmd despawn; sleep 1
  labcmd home; sleep 1
  labcmd "spawnfront $id"; sleep 5
  for d in $DISTS; do
    for k in $(seq 1 $((HOLD / 5))); do labcmd "placeplayer $d"; sleep 5; done
  done
  labcmd despawn; sleep 1
done
echo "end $(date +%H:%M:%S)"
