#!/usr/bin/env bash
# Close the Nightreign an agent test launched. The ONLY process this ever closes is the exact instance the launching
# harness recorded in logs/agent_session.txt (PID + creation timestamp; tools/lab_test.sh, tools/poopreign_session.sh).
# A session the owner started has no such record and is always left running - its PID is printed instead. A PID that
# has since been reused by another game is refused too. Prints what it did.
cd "$(dirname "$0")/.."
source tools/game_guard.sh
RUNNING=$(game_pids | tr '\n' ' ')
[ -z "${RUNNING// /}" ] && { echo "no game running"; exit 0; }
PID=$(owned_pid) || {
  echo "running game(s) ${RUNNING% } have no agent ownership record (logs/agent_session.txt missing or ambiguous) - left alone"
  exit 1
}
if ! game_pids | grep -qx "$PID"; then
  echo "the agent game $PID has exited; running game(s) ${RUNNING% } are not ours - left alone"
  rm -f logs/agent_session.txt
  exit 1
fi
# Windows remembers a per-app mute: unmute before closing, or the owner's next session starts silent
powershell -NoProfile -ExecutionPolicy Bypass -File tools/game_window.ps1 unmute >/dev/null 2>&1 || true
close_game_if_owned "$PID" "$(owned_stamp)" || exit 1
rm -f logs/agent_session.txt
sleep 4
