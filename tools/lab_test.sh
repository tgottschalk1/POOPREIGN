#!/usr/bin/env bash
# Fast Boss Lab visual test (agent automation): start Nightreign once (or reuse a running Boss Lab session with
# --reuse), reach the Sparring Grounds, then for each registry id: spawn it through logs/lab_cmd.txt, wait, and
# screenshot (logs/test_<id>_<n>.png, half size). Usage: tools/lab_test.sh [--reuse] <id> [id...]
#   env WAIT (seconds before the first shot, default 5), SHOTS (shots per enemy, default 2), GAP (default 3),
#   ANGLE (degrees: spawn off to the side of the camera so beams toward the player cross the view), HOME_TP=0 (no
#   teleport back to the start between spawns), ARENA (test arena after launch, default large; none = Sparring Grounds)
set -u
cd "$(dirname "$0")/.."
source tools/game_window.sh
source tools/game_guard.sh
source tools/lab_warp.sh
PY=tools/.venv/Scripts/python.exe
if ! command -v um >/dev/null 2>&1; then
  echo "Missing um input/capture command; configure it before launching an agent test." >&2
  exit 1
fi
WAIT=${WAIT:-5}; SHOTS=${SHOTS:-2}; GAP=${GAP:-3}
umr() { for t in 1 2 3; do um "$@" 2>/dev/null && return 0; sleep 1; done; return 1; }
shot() { umr win shot --exe nightreign.exe "logs/$1.png" >/dev/null 2>&1; "$PY" -c "from PIL import Image; im=Image.open('logs/$1.png'); (im.resize((im.width//2, im.height//2)) if im.width > 1280 else im).save('logs/$1.png')"; }
key() { umr win drive --proc nightreign "focus" "scanmode on" "hold $1 ${2:-120}" >/dev/null 2>&1; }
click() { umr win drive --proc nightreign "focus" "move $1 $2" "click $1 $2" >/dev/null 2>&1; }
labcmd() { printf '%s\n' "$@" > logs/lab_cmd.txt; for i in $(seq 1 20); do [ -f logs/lab_cmd.txt ] || break; sleep 0.3; done; }
REUSE=0; [ "${1:-}" = "--reuse" ] && { REUSE=1; shift; }
if [ $REUSE = 1 ] && game_pids | grep -q .; then
  echo "reusing the running session (PID $(game_pids | tr '\n' ' ')) - not relaunching, not closing it"
else
  # A running game is the owner's until proven otherwise: refuse, never kill by image name (AGENTS.md).
  require_no_game || exit 1
  guard_launch_start
  [ -f logs/bosslab.log ] && mv logs/bosslab.log "logs/bosslab_$(date +%H%M%S).log"
  for attempt in 1 2 3; do
    (MSYS_NO_PATHCONV=1 cmd /c "tools\launch_bosslab.bat" > logs/me3_last.txt 2>&1 &)
    # Agent tests are muted (CLAUDE_HANDOFF.md). Restore audio before closing the test process.
    ( for i in $(seq 1 60); do
        if ps_script tools/game_window.ps1 quarter >/dev/null 2>&1; then
          ps_script tools/game_window.ps1 mute >/dev/null 2>&1
          break
        fi
        sleep 2
      done ) &
    for i in $(seq 1 45); do grep -q "ImGui initialised" logs/bosslab.log 2>/dev/null && break; sleep 2; done
    grep -q "ImGui initialised" logs/bosslab.log 2>/dev/null && break
    echo "launch attempt $attempt failed - retrying"; sleep 5
  done
  abort_if_no_game_started || exit 1   # me3 can refuse to start the game (no Steam): say so instead of waiting blind
  record_launched_pid || true          # ownership must be provable: see tools/game_guard.sh
  ps_script tools/game_window.ps1 mute >/dev/null 2>&1
  sleep 3; quarter_window
  sleep 4; key 0x0D 300; sleep 4
  click $(sx 957) $(sy 711); sleep 4
  for i in $(seq 1 15); do   # Continue until the player exists (the first clicks can land before the menu accepts input)
    grep -q "discovery: COMPLETE" logs/bosslab.log && break
    click $(sx 960) $(sy 808); sleep 2; key 0x0D 200
    sleep 8
  done
  sleep 3; key 0x4D 150; sleep 3; click $(sx 186) $(sy 972); sleep 1; key 0x46 150; sleep 9   # map -> Sparring Grounds
  labcmd test invincible home; sleep 1
  quarter_window
fi
to_sparring() {  # title screen -> Continue -> map -> Sparring Grounds (a failed menu run leaves the title screen up)
  click $(sx 960) $(sy 808); sleep 2; key 0x0D 200; sleep 14
  key 0x4D 150; sleep 3; click $(sx 186) $(sy 972); sleep 1; key 0x46 150; sleep 10
}
in_sparring() {  # the lab logs the player position every 10 s in test mode; the Sparring Grounds floor is Y~9.3
  # The Roundtable also has a floor at 10.7 m. Confirm the actual arrival first.
  grep -q 'Sparring Grounds warp arrival' logs/bosslab.log || return 1
  # no position line yet (title screen, loading) is NOT in the Sparring Grounds: awk on empty input exited 0
  tail -40 logs/bosslab.log 2>/dev/null | grep 'pos: player' | tail -1 | awk -F'[(,)]' '{ seen=1; y=$3+0 } END { exit !(seen && y > 8 && y < 13) }'
}
# ARENA (default large): warp into a Boss Lab test arena after reaching the Sparring Grounds (owner 2026-10-26: the
# Sparring Grounds are too small, bosses got stuck). large = m16_00 open field (no live natives, music off); also
# straghess / heolstor / chapel; ARENA=none keeps the Sparring Grounds. In an arena the home teleport is off (its
# remembered spot belongs to the Sparring Grounds).
ARENA=${ARENA:-large}
in_arena() { [ "$ARENA" != none ] && lab_warp_confirmed "$ARENA"; }
if ! in_arena; then
  for attempt in 1 2 3; do
    for i in $(seq 1 6); do in_sparring && break; sleep 5; done
    in_sparring && break
    echo "not in Sparring Grounds yet (attempt $attempt)"; to_sparring; labcmd test invincible home; sleep 1
  done
  if [ "$ARENA" = none ] && ! in_sparring; then
    echo "Sparring Grounds arrival unconfirmed; skipping spawns" >&2
    exit 1
  fi
  if [ "$ARENA" != none ]; then
    n=$(( $(wc -l < logs/bosslab.log) + 1 ))
    labcmd "warp $ARENA"
    for i in $(seq 1 30); do lab_warp_confirmed "$ARENA" "$n" && break; sleep 2; done
    if ! lab_warp_confirmed "$ARENA" "$n"; then
      echo "Warp to $ARENA unconfirmed; skipping spawns" >&2
      exit 1
    fi
    sleep 6; quarter_window
  fi
fi
[ "$ARENA" != none ] && HOME_TP=0
for id in "$@"; do
  # HOME=0: no teleport back to the start between spawns (the home warp drops the player out of the world ~1 in 3)
  back=$([ "${HOME_TP:-1}" = 0 ] && echo "" || echo "home")
  if [ -n "${ANGLE:-}" ]; then labcmd despawn $back; sleep 1.5; labcmd "spawnangle $ANGLE $id"; else labcmd despawn $back; sleep 1.5; labcmd "spawnfront $id"; fi
  sleep "$WAIT"
  for n in $(seq 1 "$SHOTS"); do shot "test_${id}_$n"; sleep "$GAP"; done
  # AFTER="mcfx explosion;shot:fx;kill;sleep:0.9;shot:poof": lab commands, sleeps and named shots per spawn
  if [ -n "${AFTER:-}" ]; then
    IFS=';' read -ra steps <<< "$AFTER"
    for step in "${steps[@]}"; do
      case "$step" in
        sleep:*) sleep "${step#sleep:}" ;;
        shot:*) shot "test_${id}_${step#shot:}" ;;
        *) labcmd "$step"; sleep 0.3 ;;
      esac
    done
  fi
done
grep "lab:\|camera:\|ai:\|ERROR\|WARN" logs/bosslab.log | tail -12 | cut -c25-300
# the game stays up for the next run; close only the PID this run started (never before a rebuild: the DLL stays locked)
[ -n "${LAUNCHED_PID:-}" ] && echo "test game still running as PID $LAUNCHED_PID - close it with: bash tools/kill_test_game.sh"
exit 0
