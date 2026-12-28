"""summary.py <key>...: attacks, TAE events and damage rows of the latest staged build of each RoR2 key."""
import json, sys
from pathlib import Path
roster = json.loads(Path("data/ror2_roster.json").read_text())["models"]
for key in sys.argv[1:]:
    dst = roster[key]["dst"]
    builds = sorted(Path("extracted/ror2/build").glob(f"{dst}-*"))
    if not builds:
        print(key, "no build"); continue
    w = builds[-1]
    r = json.loads((w / "build_report.json").read_text())
    print(f"== {key} {dst} {r['status']} physics={r.get('physics')} hp={r.get('hp')} {r.get('error', '')[:300]}")
    if r["status"] == "failed":
        continue
    ai = json.loads((w / "graph_map.json").read_text())
    ev = json.loads((w / "tae_events.json").read_text())["animations"]
    clips = json.loads((Path("extracted/ror2") / key / "clips.json").read_text())
    for k, v in ev.items():
        if v["events"]:
            print(f"   {k} {clips[k]['name']}: " + ", ".join(f"t{e['type']}@{e['start']}" for e in v["events"]))
    for row in json.loads((w / "spec.json").read_text())["rows"]:
        if row["param"] in ("AtkParam_Npc", "Bullet"):
            st = row["set"]
            print(f"   {row['param']} {row['id']} {row.get('name','')}: " + " ".join(f"{k}={st[k]}" for k in ("atkPhys", "atkFire", "atkMag", "atkThun", "hit0_Radius", "initVellocity", "hitRadius", "life") if k in st))
