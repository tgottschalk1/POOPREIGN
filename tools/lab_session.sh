#!/usr/bin/env bash
# Boss Lab test loop (agent automation): restart Nightreign through me3, reach the Sparring Grounds, select boss
# number $1 in the Lab list (0-based, PgDn presses) and spawn it. Screenshots in logs/session_*.png.
# Usage: tools/lab_session.sh <boss index> [label]
set -u
cd "$(dirname "$0")/.."
IDX=${1:-0}; LABEL=${2:-run}
PY=/c/GameMashups/EldenTD/tools/.venv/Scripts/python.exe   # Pillow for half-size screenshots
shot() { umr win shot --exe nightreign.exe "logs/session_$1.png" >/dev/null 2>&1; "$PY" -c "from PIL import Image; im=Image.open('logs/session_$1.png'); im.resize((im.width//2, im.height//2)).save('logs/session_$1_s.png')"; }
key() { umr win drive --proc nightreign "focus" "scanmode on" "hold $1 ${2:-120}" >/dev/null 2>&1; }
click() { umr win drive --proc nightreign "focus" "move $1 $2" "click $1 $2" >/dev/null 2>&1; }
umr() { for t in 1 2 3; do um "$@" 2>/dev/null && return 0; sleep 1; done; return 1; }   # um's launcher can fail transiently
source tools/game_guard.sh
require_no_game || exit 1   # a running game is the owner's until proven otherwise: refuse, never kill by image name
guard_launch_start
[ -f logs/bosslab.log ] && mv logs/bosslab.log "logs/bosslab_$(date +%H%M%S).log"
for attempt in 1 2 3; do       # the first launch after a game crash often fails silently - retry
  (MSYS_NO_PATHCONV=1 cmd /c "tools\launch_bosslab.bat" > logs/me3_last.txt 2>&1 &)
  for i in $(seq 1 45); do grep -q "ImGui initialised" logs/bosslab.log 2>/dev/null && break; sleep 2; done
  grep -q "ImGui initialised" logs/bosslab.log 2>/dev/null && break
  echo "launch attempt $attempt failed - retrying"; sleep 5
done
abort_if_no_game_started || exit 1
record_launched_pid || true
sleep 7; key 0x0D 300; sleep 4
click 957 711; sleep 4          # "previous session not ended" dialog (harmless if absent)
for i in $(seq 1 12); do         # Continue (retried: the first click can land before the menu accepts input)
  grep -q "discovery: COMPLETE" logs/bosslab.log && break
  grep -q "discovery: PlayerIns\|discovery: COMPLETE" logs/bosslab.log || click 960 807
  sleep 8
done
sleep 3; key 0x4D 150; sleep 3; click 186 972; sleep 1; key 0x46 150; sleep 9   # map -> Sparring Grounds
key 0x70; sleep 0.7; key 0x77; sleep 0.7                                         # Lab on, invincible
for i in $(seq 1 "$IDX"); do key 0x22; sleep 0.5; done
key 0x71; sleep 6; key 0x70; sleep 2                                             # spawn, close menu
shot "${LABEL}"
grep "lab:\|spawn\|discovery: ChrIns\|ERROR\|WARN" logs/bosslab.log | tail -8 | cut -c40-240
