"""Per-attack hit rates from a Boss Lab log (agent tests, 2026-12-12).

python tools/lab/hit_probe.py [--log logs/bosslab.log] [--since HH:MM:SS] [--window 4.0]

For every `ai: <id> starts <clip> at <m> m` line, the attack counts as a hit when a `combat: player took N damage`
line follows within `window` seconds and before that enemy's next attack starts. Pair with tools/lab/hit_probe.sh,
which stands the (invincible) player still at a few distances, so a miss here means the attack cannot hit a target
that does not move: wrong aim, wrong reach, a projectile that never spawns or flies off.
"""
import argparse
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--log", default="logs/bosslab.log")
ap.add_argument("--since", default=None, help="only lines at or after this HH:MM:SS")
ap.add_argument("--window", type=float, default=4.0)
args = ap.parse_args()

TS = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+)")
START = re.compile(r"ai: (\S+) starts (-?\d+) at ([\d.]+) m")
HIT = re.compile(r"combat: player took (\d+) damage")
events = []
for line in Path(args.log).read_text(errors="replace").splitlines():
    m = TS.match(line)
    if not m:
        continue
    t = datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S.%f")
    if args.since and t.strftime("%H:%M:%S") < args.since:
        continue
    if s := START.search(line):
        events.append((t, "start", s[1], int(s[2]), float(s[3])))
    elif h := HIT.search(line):
        events.append((t, "hit", None, int(h[1]), 0.0))

stats = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, []]))  # id -> clip -> [starts, hits, damage, dists]
for i, (t, kind, who, clip, dist) in enumerate(events):
    if kind != "start":
        continue
    row = stats[who][clip]
    row[0] += 1
    row[3].append(dist)
    for t2, kind2, who2, val, _ in events[i + 1:]:
        if (t2 - t).total_seconds() > args.window or (kind2 == "start" and who2 == who):
            break
        if kind2 == "hit":
            row[1] += 1
            row[2] += val
            break

for who, clips in stats.items():
    starts = sum(r[0] for r in clips.values())
    hits = sum(r[1] for r in clips.values())
    print(f"{who}: {hits}/{starts} attacks hit")
    for clip, (n, h, dmg, dists) in sorted(clips.items()):
        d = f"{min(dists):.1f}-{max(dists):.1f} m"
        print(f"   {clip:>8}  {h}/{n}  {d:>13}  {'avg ' + str(dmg // h) if h else 'NEVER HIT'}")
