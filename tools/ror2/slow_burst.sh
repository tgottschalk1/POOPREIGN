#!/usr/bin/env bash
# Slow-motion screenshots right after a RoR2 hit-runtime event (agent check of short effects: a 0.24 s explosion is
# gone before one window capture finishes at full speed). Needs a running Boss Lab session (tools/lab_test.sh, muted).
# Spawns <id> in front of the camera, sets the effect clock to SPEED (default 0.1; the attacks are not slowed), waits
# for a log line matching PATTERN (default "projectile hit|lands|blast hit"), then takes N shots GAP s apart and
# writes logs/burst_<id>.png (2x2 or 3x2 sheet). Usage: tools/ror2/slow_burst.sh <id> [timeout s]
set -u
cd "$(dirname "$0")/../.."
id=$1; timeout=${2:-40}
SPEED=${SPEED:-0.1}; N=${N:-4}; GAP=${GAP:-0.35}; PATTERN=${PATTERN:-"projectile hit|lands|blast hit|melee hit"}
PY=tools/.venv/Scripts/python.exe
labcmd() { printf '%s\n' "$@" > logs/lab_cmd.txt; for i in $(seq 1 20); do [ -f logs/lab_cmd.txt ] || break; sleep 0.3; done; }
labcmd "despawn"; sleep 1
labcmd "spawnfront $id"; sleep 1
labcmd "ror2fxspeed $SPEED"
n0=$(wc -l < logs/bosslab.log); end=$((SECONDS + timeout)); got=""
key=${id#ror2.}
while [ $SECONDS -lt $end ]; do
  got=$(sed -n "$((n0 + 1)),\$p" logs/bosslab.log | grep -E "ai: $id .*($PATTERN)" | head -1)
  if [ -n "$got" ]; then
    for i in $(seq 1 "$N"); do um win shot --exe nightreign.exe "logs/burst_$i.png" >/dev/null 2>&1; sleep "$GAP"; done
    break
  fi
  sleep 0.03
done
labcmd "ror2fxspeed 1"
[ -z "$got" ] && { echo "$id: no event in ${timeout}s"; exit 1; }
echo "$id: ${got#*ai: }" | cut -c1-160
"$PY" - "$id" "$N" <<'EOF'
import sys
from PIL import Image
key, n = sys.argv[1], int(sys.argv[2])
ims = [Image.open(f"logs/burst_{i}.png").convert("RGB").resize((640, 360)) for i in range(1, n + 1)]
W = Image.new("RGB", (1280, 360 * ((len(ims) + 1) // 2)))
for i, im in enumerate(ims):
    W.paste(im, ((i % 2) * 640, (i // 2) * 360))
W.save(f"logs/burst_{key}.png")
EOF
