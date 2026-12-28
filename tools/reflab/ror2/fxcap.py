"""RoR2 lab effect capture: spawn an AI-less master, force a state in slow motion, screenshot at game times.
usage: fxcap.py <tag> <master> <state> <machine> <dist> <timescale> <t1,t2,...> [angle]

The master is placed at the player's height, <dist> m along the player's flattened forward turned by [angle] deg
(the spawn command's ground raycast put it on top of golemplains' arches, out of view)."""
import json
import math
import sys
import time

sys.path.insert(0, r"C:\GameMashups\NightreignBossMashup\tools\reflab\ror2")
import reflab

tag, master, state, machine, dist, ts, times = sys.argv[1:8]
angle = float(sys.argv[8]) if len(sys.argv) > 8 else 0.0
lab = reflab.connect()
lab("clear")
st = lab("status")
px, py, pz = st["player"]
fx, _, fz = st["playerFwd"]
yaw = math.atan2(fx, fz) + math.radians(angle)
d = float(dist)
r = lab(f"spawn master={master} x={px + math.sin(yaw) * d:.3f} y={py:.3f} z={pz + math.cos(yaw) * d:.3f} ai=0")
i = r["id"]
time.sleep(3.5)  # past the spawn state (Lemurian SpawnState ~1.4 s emerging from the ground)
lab(f"face id={i}"); lab(f"aim id={i}")
time.sleep(0.5)
lab(f"timescale v={ts}")
lab(f"state id={i} state={state} machine={machine}")
t0 = time.time(); ts = float(ts)
for t in [float(x) for x in times.split(",")]:
    while (time.time() - t0) * ts < t:
        time.sleep(0.005)
    lab(f"shot name=cmp_{tag}_{int(t*1000):05d}")
lab("timescale v=1")
print(json.dumps({"id": i, "spawned": r.get("pos"), "player": st["player"], "shots": times}))
