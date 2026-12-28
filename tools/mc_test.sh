#!/usr/bin/env bash
# tools/lab_test.sh with a recovery for its flaky scripted title-screen Continue: when the lab never got a player
# ("spawnfront failed (player false"), tools/mc_session.sh loads the save on the running game and the test is run
# again with --reuse. Same arguments and environment as lab_test.sh; output in logs/lt.txt.
cd "$(dirname "$0")/.."
bash tools/lab_test.sh "$@" > logs/lt.txt 2>&1
if grep -q "spawnfront failed (player false" logs/lt.txt; then
  echo "title screen: recovering the session"
  bash tools/mc_session.sh || exit 1
  [ "${1:-}" = "--reuse" ] && shift
  bash tools/lab_test.sh --reuse "$@" > logs/lt.txt 2>&1
fi
tail -3 logs/lt.txt
