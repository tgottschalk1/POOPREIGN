#!/usr/bin/env bash
# Owner-safety guard for the agent launch harness (source me). AGENTS.md hard rule: a Nightreign the OWNER started is
# never terminated. Nothing here kills by image name, and "a game is running" is never read as permission to close it:
# the harness refuses to launch instead. A game is closed only when its identity is PROVED - same PID, still
# nightreign.exe, and the same process INSTANCE (creation timestamp; Windows reuses PIDs) - and only when something
# causally ties it to this run's launch. Anything less: leave it running, print the PID, let a human close it.
#   guard_launch_start   mark the time just before launching (nothing older can be ours)
#   require_no_game      prints a refusal and returns 1 when any nightreign.exe is already running
#   record_launched_pid  claim ownership of the game this run started, or refuse and explain why
#   owned_pid/owned_stamp  the recorded PID / its creation stamp (fail when missing or ambiguous)
#   close_game_if_owned  close a PID only after re-proving it is that same instance
#   abort_if_no_game_started  stop a run whose launch never produced a game, with me3's own error
LAUNCHED_PID=""
GUARD_T0=""
OWNERSHIP_FILE=logs/agent_session.txt

# A bare `powershell -File x.ps1` is refused by the machine's execution policy ("running scripts is disabled"), so
# every process fact silently came back empty and the guard claimed no ownership of a game that WAS running
# (2026-11-02 batch). -ExecutionPolicy Bypass is per-call and changes no machine setting; pwsh (PowerShell 7) is
# preferred because Windows PowerShell's Security module does not load on this machine.
ps_script() {
  local script=$1; shift
  if command -v pwsh >/dev/null 2>&1; then pwsh -NoProfile -ExecutionPolicy Bypass -File "$script" "$@"
  else powershell -NoProfile -ExecutionPolicy Bypass -File "$script" "$@"; fi
}
procinfo() { ps_script tools/game_procinfo.ps1 "${1:-games}" 2>/dev/null | tr -d '\r' | grep .; }

game_pids() {
  tasklist //FI "IMAGENAME eq nightreign.exe" //FO CSV //NH 2>/dev/null |
    grep -i '"nightreign' | cut -d'"' -f4 | grep -E '^[0-9]+$'
}

guard_launch_start() {   # a game that already existed at this moment can never be the one we start
  GUARD_T0=$(procinfo now | grep -E '^[0-9]{14}$')
  [ -n "$GUARD_T0" ] || echo "WARNING: no process timestamps available - this run will not claim ownership of any game"
}

require_no_game() {
  local pids
  pids=$(game_pids | tr '\n' ' ')
  [ -z "${pids// /}" ] && return 0
  echo "REFUSING TO LAUNCH: nightreign.exe is already running (PID: ${pids% })."
  echo "The owner may be playing. This harness never closes a game it did not start - a preflight check is not permission."
  echo "Close the game yourself, or re-run with --reuse to drive the session that is already open."
  return 1
}

record_launched_pid() {
  LAUNCHED_PID=""; rm -f "$OWNERSHIP_FILE"
  local lines n pid created parent why
  lines=$(procinfo games)
  n=$(printf '%s\n' "$lines" | grep -c .)
  if [ "$n" != 1 ]; then
    echo "OWNERSHIP REFUSED: $n nightreign.exe running after the launch ($(printf '%s' "$lines" | cut -d'|' -f1 | tr '\n' ' '))."
    echo "This run owns none of them and will close nothing - close a leftover test game by hand."
    return 1
  fi
  pid=$(printf '%s' "$lines" | cut -d'|' -f1); created=$(printf '%s' "$lines" | cut -d'|' -f2)
  parent=$(printf '%s' "$lines" | cut -d'|' -f4)
  case "$created" in [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]) ;; *) created="" ;; esac
  if [ -z "$GUARD_T0" ] || [ -z "$created" ] || [ "$created" -lt "$GUARD_T0" ]; then
    echo "OWNERSHIP REFUSED: game $pid was created ${created:-at an unknown time}, not after this run's launch (${GUARD_T0:-unknown}) - left running."
    return 1
  fi
  # Causal proof, not coincidence: our launcher chain is its parent, or our freshly rotated log holds the DLL's own
  # "pid N" line - the DLL is only injected by the me3 profile this script starts. A game that merely appeared while
  # our launch failed (e.g. the owner started one) satisfies neither and is left alone.
  why=""
  case "$parent" in me3-launcher.exe|me3.exe) why="started by $parent" ;; esac
  [ -z "$why" ] && grep -qE "pid $pid([^0-9]|$)" logs/bosslab.log 2>/dev/null && why="this run's bosslab.log records our injected DLL in pid $pid"
  if [ -z "$why" ]; then
    echo "OWNERSHIP REFUSED: game $pid started after us but nothing ties it to our launcher (parent '$parent', no DLL"
    echo "pid line in logs/bosslab.log). It is left running - close it by hand if it is a test game."
    return 1
  fi
  LAUNCHED_PID=$pid
  mkdir -p logs && printf '%s\t%s\n' "$pid" "$created" > "$OWNERSHIP_FILE"
  echo "launched test game PID $pid (created $created, $why)"
}

owned_pid() {  # single recorded PID; fails when the record is missing, empty or holds several PIDs
  local lines pid
  [ -f "$OWNERSHIP_FILE" ] || return 1
  lines=$(tr -d '\r' < "$OWNERSHIP_FILE" | grep .)
  [ "$(printf '%s\n' "$lines" | grep -c .)" = 1 ] || return 1
  pid=$(printf '%s\n' "$lines" | awk -F'\t' 'NR==1{print $1}' | tr -dc '0-9')
  [ -n "$pid" ] || return 1
  printf '%s\n' "$pid"
}

owned_stamp() {  # creation stamp of the recorded instance; empty for a record written without one
  [ -f "$OWNERSHIP_FILE" ] || return 1
  tr -d '\r' < "$OWNERSHIP_FILE" | awk -F'\t' 'NR==1{print (NF>1 ? $2 : "")}' | tr -dc '0-9'
}

close_game_if_owned() {  # $1 PID, $2 creation stamp ("" = record written without one)
  local pid=$1 stamp=${2:-} line created recorded
  [ -n "$pid" ] || { echo "no owned PID - every running game is left alone"; return 1; }
  line=$(procinfo games | grep "^$pid|")
  [ -z "$line" ] && { echo "test game $pid is no longer running"; return 0; }
  created=$(printf '%s' "$line" | cut -d'|' -f2)
  if [ -n "$stamp" ]; then
    if [ "$created" != "$stamp" ]; then
      echo "REFUSING: PID $pid is a nightreign.exe created $created, not the instance we started ($stamp) - the PID was"
      echo "reused by a later game. Left running."
      return 1
    fi
  else
    # No stamp recorded. A process that started AFTER the record was written cannot be the one it describes.
    recorded=$(date -r "$OWNERSHIP_FILE" +%Y%m%d%H%M%S 2>/dev/null | grep -E '^[0-9]{14}$')
    if [ -z "$recorded" ] || [ -z "$created" ] || [ "$created" -gt "$recorded" ]; then
      echo "REFUSING: PID $pid (created $created) is newer than its ownership record (${recorded:-unknown}) - a reused"
      echo "PID, not our game. Left running."
      return 1
    fi
  fi
  taskkill //PID "$pid" //F >/dev/null 2>&1 && { echo "closed test game $pid"; return 0; }
  echo "could not close test game $pid - left running"
  return 1
}

close_launched_game() { close_game_if_owned "${LAUNCHED_PID:-}" "$(owned_stamp 2>/dev/null)"; }

abort_if_no_game_started() {  # the launch produced no process at all: driving a window that does not exist is useless
  local err
  game_pids | grep -q . && return 0
  echo "LAUNCH FAILED: no nightreign.exe after the launch attempts - the game never started, so this run is aborting"
  echo "instead of driving a window that does not exist. me3 output (logs/me3_last.txt, last attempt only):"
  err=$(grep -iE "error|steam|missing|denied|not found|failed" logs/me3_last.txt 2>/dev/null | tail -5)
  [ -z "$err" ] && err=$(tail -5 logs/me3_last.txt 2>/dev/null)
  [ -z "$err" ] && err="  (no logs/me3_last.txt - the launcher never ran)"
  printf '%s\n' "$err" | cut -c1-240
  echo "Common cause: me3 needs Steam running (it refuses with 'Steam is required to run this game'); also check"
  echo "bin/ArenaPadReader.exe and bin/NightreignBossLab.dll exist. Nothing was killed; no game is running."
  return 1
}
