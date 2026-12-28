#!/usr/bin/env bash
# HD2 in-game effect check on a running agent test session (start one with tools/lab_test.sh first):
#   bash tools/hd2/hd2_rec_test.sh <registry id> [angle deg=40] [seconds=8] [tag]
# Spawns the unit at <angle> off the camera (shots cross the view), wakes it (hurtboss 10), records the game window
# (um win record), extracts every frame and writes logs/rec/<tag>_sheet.png: the 16 frames with the most bright red
# (bolts, flashes) and their neighbours. Prints the unit's last log lines and the player's hits.
set -u
cd "$(dirname "$0")/../.."
id=$1; angle=${2:-40}; secs=${3:-8}; tag=${4:-${id#hd2.}}
FF=${FFMPEG:-/c/Users/you/AppData/Local/universal-modder/ffmpeg/bin/ffmpeg.exe}
PY=tools/.venv/Scripts/python.exe
mark=$(wc -l < logs/bosslab.log)
ANGLE=$angle WAIT=1 SHOTS=1 GAP=0.1 AFTER="hurtboss 10" bash tools/lab_test.sh --reuse "$id" >/dev/null 2>&1
sleep 2
rm -rf "logs/rec/$tag" "logs/rec/$tag".*
mkdir -p logs/rec
um win record --exe nightreign.exe --out "$(cygpath -w "$PWD/logs/rec/$tag")" --seconds "$secs" >/dev/null 2>&1
mkdir -p "logs/rec/$tag" && "$FF" -loglevel error -i "logs/rec/$tag.mkv" -fps_mode passthrough "logs/rec/$tag/%04d.png"
"$PY" - "$tag" <<'PYEOF'
import glob, sys
import numpy as np
from PIL import Image
tag = sys.argv[1]
fs = sorted(glob.glob(f'logs/rec/{tag}/*.png'))
score = []
for i, f in enumerate(fs):
    a = np.asarray(Image.open(f).convert('RGB')).astype(int)
    m = (a[..., 0] > 200) & (a[..., 1] < 150) & (a[..., 2] < 130)
    m[:60] = False
    score.append((int(m.sum()), i))
top = sorted(i for _, i in sorted(score, reverse=True)[:6])
sel = sorted(set(j for i in top for j in (i - 1, i, i + 1) if 0 <= j < len(fs)))[:16]
ims = [Image.open(fs[i]) for i in sel]
w, h = ims[0].size
tw, th = w // 2, h // 2
s = Image.new('RGB', (tw * 4, th * 4))
for k, im in enumerate(ims):
    s.paste(im.resize((tw, th)), ((k % 4) * tw, (k // 4) * th))
s.save(f'logs/rec/{tag}_sheet.png')
print(f'{len(fs)} frames; sheet frames {sel} -> logs/rec/{tag}_sheet.png')
PYEOF
tail -n +"$mark" logs/bosslab.log | grep -c "player took" | sed 's/^/player hits: /'
tail -n +"$mark" logs/bosslab.log | grep "ai: $id" | tail -3 | cut -c25-170
