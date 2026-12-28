#!/usr/bin/env bash
# POOPREIGN agent session: (re)start Nightreign through the POOPREIGN launcher and Continue into the Roundtable Hold
# (no Sparring Grounds - expeditions start from the hold). Leaves the game running; tools/kill_test_game.sh closes it.
#   tools/poopreign_session.sh            fresh launch
#   SHOT=name tools/poopreign_session.sh  also saves logs/<name>.png once in the hold
set -u
cd "$(dirname "$0")/.."
source tools/game_window.sh
umr() { for t in 1 2 3; do um "$@" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
key() { umr win drive --proc nightreign "focus" "scanmode on" "hold $1 ${2:-120}"; }
click() { umr win drive --proc nightreign "focus" "move $1 $2" "click $1 $2"; }
bash tools/kill_test_game.sh >/dev/null 2>&1
[ -f logs/bosslab.log ] && mv logs/bosslab.log "logs/bosslab_$(date +%H%M%S).log"
for attempt in 1 2 3; do
  (MSYS_NO_PATHCONV=1 cmd /c "tools\launch_poopreign.bat" > logs/me3_last.txt 2>&1 &)
  ( for i in $(seq 1 60); do powershell -NoProfile -File tools/game_window.ps1 quarter >/dev/null 2>&1 && break; sleep 2; done ) &
  for i in $(seq 1 45); do grep -q "ImGui initialised" logs/bosslab.log 2>/dev/null && break; sleep 2; done
  grep -q "ImGui initialised" logs/bosslab.log 2>/dev/null && break
  echo "launch attempt $attempt failed - retrying"; sleep 5
done
tasklist //FI "IMAGENAME eq nightreign.exe" //FO CSV //NH 2>/dev/null | grep -i nightreign | cut -d'"' -f4 > logs/agent_session.txt
sleep 3; quarter_window
sleep 4; key 0x0D 300; sleep 4
click $(sx 957) $(sx 711); sleep 4
for i in $(seq 1 15); do
  grep -q "discovery: COMPLETE" logs/bosslab.log && break
  click $(sx 960) $(sx 808); sleep 2; key 0x0D 200
  sleep 8
done
sleep 6
[ -n "${SHOT:-}" ] && umr win shot --exe nightreign.exe "logs/${SHOT}.png"
grep -E "poopreign: (expedition|loop|new run)" logs/bosslab.log | tail -3
