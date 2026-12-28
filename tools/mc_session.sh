#!/usr/bin/env bash
# Make a launched Boss Lab session usable for agent tests: Continue from the title screen until the player exists
# (checked after every attempt - the one-shot scripted Continue in lab_test.sh is flaky), then the Sparring Grounds
# with test mode on. Run after tools/lab_test.sh left the game on the title screen, then use lab_test.sh --reuse.
cd "$(dirname "$0")/.."
source tools/game_window.sh
for attempt in $(seq 1 6); do
  grep -q "discovery: COMPLETE" logs/bosslab.log && break
  um win drive --proc nightreign "focus" "move $(sx 960) $(sx 808)" "click $(sx 960) $(sx 808)" >/dev/null 2>&1; sleep 2
  um win drive --proc nightreign "focus" "scanmode on" "hold 0x0D 200" >/dev/null 2>&1
  for i in $(seq 1 10); do grep -q "discovery: COMPLETE" logs/bosslab.log && break; sleep 3; done
done
grep -q "discovery: COMPLETE" logs/bosslab.log || { echo "could not load the save"; exit 1; }
bash tools/to_sparring.sh
