"""Per-spawn summary of a RoR2 agent sweep from logs/bosslab.log: skills started, RoR2 hits by kind, host strikes and
how many of them the player actually took damage from (within 0.35 s), projectile landings, and the motor's travel.
    tools/.venv/Scripts/python.exe tools/ror2/sweep_summary.py [log]"""
import collections
import re
import sys
from pathlib import Path

log = Path(sys.argv[1] if len(sys.argv) > 1 else "logs/bosslab.log")


def ts(line):
    m = re.match(r"\S+ (\d+):(\d+):([\d.]+)", line)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None


segments, took = [], []
for line in log.read_text(encoding="utf8", errors="replace").splitlines():
    t = ts(line)
    m = re.search(r"lab: spawning (.+?) \(", line)
    if m:
        segments.append({"name": m.group(1), "skills": collections.Counter(), "hits": collections.Counter(), "strikes": [],
                         "lands": [], "travel": []})
        continue
    if not segments:
        continue
    seg = segments[-1]
    if (m := re.search(r"ai: ror2\.\w+ skill \w+ step 0 \((\w+)\)", line)):
        seg["skills"][m.group(1)] += 1
    elif (m := re.search(r"ai: ror2\.\w+ (\w+) hit ", line)):
        seg["hits"][m.group(1)] += 1
    elif "mc_host: strike #" in line:
        seg["strikes"].append(t)
    elif (m := re.search(r"lands ([\d.]+) m from the player", line)):
        seg["lands"].append(float(m.group(1)))
    elif (m := re.search(r"trace .* travel ([\d.]+) m/s", line)):
        seg["travel"].append(float(m.group(1)))
    if "combat: player took" in line:
        took.append(t)
for s in segments:
    landed = sum(1 for t in s["strikes"] if any(0 <= x - t <= 0.35 for x in took))
    trav = sorted(s["travel"])
    med = trav[len(trav) // 2] if trav else 0
    miss = f" misses {len(s['lands'])} (median {sorted(s['lands'])[len(s['lands']) // 2]:.1f} m)" if s["lands"] else ""
    print(f"{s['name'][:26]:26s} skills {dict(s['skills'])} hits {dict(s['hits'])} strikes {len(s['strikes'])} damaged {landed}{miss} travel median {med:.1f} m/s")
