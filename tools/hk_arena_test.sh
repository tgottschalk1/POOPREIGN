#!/usr/bin/env bash
# Short Hollow Knight 2D arena check (agent automation). Starts Nightreign once
# through tools/lab_test.sh's launcher path (or reuses it with --reuse), enters
# one arena per argument and screenshots it: logs/hk_<key>_<n>.png (half size).
#   tools/hk_arena_test.sh [--reuse] pure_vessel [god_tamer ...]
#   env WAIT (seconds before the first shot, default 14), SHOTS (default 3),
#   GAP (default 4), MOVE=1 strafes left/right between shots, HITS=1 applies
#   native damage to the boss's hurt proxy ("hkhit"); NOINV=1 keeps the player
#   mortal so hero damage (hazard proxies) is exercised. ATTACK=1 swings the
#   native weapon (real hits on the hurt proxy), JUMP=1 jumps (apex is logged),
#   PROXIES=1 logs every proxy's position and state ("hkproxies"), EDGE=1 walks
#   to the left end and then the right end (pit / edge spike hazards). The game this script
#   launched is closed at the end unless KEEP=1 (never rebuild while it runs).
set -u
cd "$(dirname "$0")/.."
PY=tools/.venv/Scripts/python.exe
WAIT=${WAIT:-14}; SHOTS=${SHOTS:-3}; GAP=${GAP:-4}
umr() { for t in 1 2 3; do um "$@" 2>/dev/null && return 0; sleep 1; done; return 1; }
shot() { umr win shot --exe nightreign.exe "logs/$1.png" >/dev/null 2>&1; "$PY" -c "from PIL import Image; im=Image.open('logs/$1.png'); im.resize((im.width//2, im.height//2)).save('logs/$1.png')"; }
key() { umr win drive --proc nightreign "focus" "scanmode on" "hold $1 ${2:-120}" >/dev/null 2>&1; }
click() { umr win drive --proc nightreign "focus" "move $1 $2" "click $1 $2" >/dev/null 2>&1; }
labcmd() { printf '%s\n' "$@" > logs/lab_cmd.txt; for i in $(seq 1 20); do [ -f logs/lab_cmd.txt ] || break; sleep 0.3; done; }
REUSE=0; [ "${1:-}" = "--reuse" ] && { REUSE=1; shift; }
if [ $REUSE = 0 ] || ! tasklist 2>/dev/null | grep -qi nightreign; then
  [ -f logs/bosslab.log ] && mv logs/bosslab.log "logs/bosslab_$(date +%H%M%S).log"
  for attempt in 1 2 3; do
    (MSYS_NO_PATHCONV=1 cmd /c "tools\launch_bosslab.bat" > logs/me3_last.txt 2>&1 &)
    for i in $(seq 1 45); do grep -q "ImGui initialised" logs/bosslab.log 2>/dev/null && break; sleep 2; done
    grep -q "ImGui initialised" logs/bosslab.log 2>/dev/null && break
    echo "launch attempt $attempt failed - retrying"; sleep 5
  done
  sleep 7; key 0x0D 300; sleep 4
  click 957 711; sleep 4
  for i in $(seq 1 15); do
    grep -q "discovery: COMPLETE" logs/bosslab.log && break
    click 960 808; sleep 2; key 0x0D 200
    sleep 8
  done
  sleep 3; key 0x4D 150; sleep 3; click 186 972; sleep 1; key 0x46 150; sleep 9   # map -> Sparring Grounds
  if [ "${NOINV:-0}" = 1 ]; then labcmd test; else labcmd test invincible; fi; sleep 1
fi
to_sparring() {  # title screen -> Continue -> map -> Sparring Grounds
  click 960 808; sleep 2; key 0x0D 200; sleep 14
  key 0x4D 150; sleep 3; click 186 972; sleep 1; key 0x46 150; sleep 10
}
in_sparring() {  # the lab logs the player position every 10 s; Sparring Grounds floor is Y~9.3
  tail -40 logs/bosslab.log 2>/dev/null | grep 'pos: player' | tail -1 | awk -F'[(,)]' '{ y=$3+0; exit !(y > 8 && y < 13) }'
}
for attempt in 1 2 3; do
  for i in $(seq 1 18); do in_sparring && break; sleep 5; done
  in_sparring && break
  echo "not in Sparring Grounds yet (attempt $attempt)"; to_sparring
done
for k in "$@"; do
  entered=0
  for attempt in 1 2 3 4; do
    before=$(grep -c "arena2d: entered" logs/bosslab.log 2>/dev/null)
    labcmd "arena2d hollow_knight_$k"
    # Large source worlds (Silksong Grand Mother Silk: ~4 s) load before the entry line appears.
    for w in $(seq 1 30); do
      [ "$(grep -c "arena2d: entered" logs/bosslab.log 2>/dev/null)" -gt "$before" ] && break
      grep -q "already active or loading" <(tail -3 logs/bosslab.log) && break
      sleep 0.5
    done
    [ "${PROXIES:-0}" = 1 ] && labcmd hkdebug
    [ "$(grep -c "arena2d: entered" logs/bosslab.log 2>/dev/null)" -gt "$before" ] && { entered=1; break; }
    echo "arena entry refused (attempt $attempt): $(grep 'lab: ' logs/bosslab.log | tail -1 | cut -c40-160)"
    to_sparring; if [ "${NOINV:-0}" = 1 ]; then labcmd test; else labcmd test invincible; fi; sleep 1
  done
  [ $entered = 1 ] || { echo "could not enter $k"; continue; }
  sleep "$WAIT"
  for n in $(seq 1 "$SHOTS"); do
    shot "hk_${k}_$n"
    if [ "${MOVE:-0}" = 1 ]; then key 0x41 $((600 + n * 150)); key 0x44 $((900 + n * 100)); fi
    if [ "${HITS:-0}" = 1 ]; then for a in 1 2 3; do labcmd hkhit; sleep .5; done; fi
    if [ "${JUMP:-0}" = 1 ]; then for a in 1 2; do key 0x20 400; sleep 1.5; done; fi
    if [ "${ATTACK:-0}" = 1 ]; then for direction in 0x44 0x41; do key $direction 100; for a in 1 2 3 4; do click 960 540; sleep .45; done; done; fi
    if [ "${PROXIES:-0}" = 1 ]; then labcmd hkproxies; fi
    if [ "${EDGE:-0}" = 1 ]; then key 0x41 3500; sleep 1; key 0x44 7000; sleep 1; fi
    sleep "$GAP"
  done
  labcmd return2d; sleep 4
done
grep "hk:\|arena2d: entered\|arena2d: leave\|WARN" logs/bosslab.log | tail -40 | cut -c25-260
if [ $REUSE = 0 ] && [ "${KEEP:-0}" != 1 ]; then
  PID=$(tasklist //FI "IMAGENAME eq nightreign.exe" //FO CSV //NH 2>/dev/null | grep -i nightreign | cut -d'"' -f4)
  [ -n "$PID" ] && taskkill //PID "$PID" //F >/dev/null 2>&1 && echo "closed test game $PID"
  sleep 8  # let the controller reader and me3 see the game exit before any relaunch
  for leftover in me3-launcher.exe me3.exe; do taskkill //IM "$leftover" //F >/dev/null 2>&1; done
fi
