"""Find FSM states that send an event (by name) anywhere in a world: senders.py <key> <EVENT>."""
import json, sys
from sources import ROOT
w = json.loads((ROOT / "extracted/silksong" / sys.argv[1] / "world/world.json").read_text(encoding="utf-8"))
ev = sys.argv[2]
for oid, o in w["objects"].items():
    for c in o["components"]:
        f = c.get("fsm")
        if not f: continue
        for s in f["states"]:
            for a in s["actions"]:
                t = json.dumps(a["params"])
                if f'"{ev}"' in t and a.get("enabled", True):
                    print(f"{'P' if o['prefab'] else 'S'} {o['name']} / {f['name']} / [{s['name']}] {a['type']} {t[:200]}")
