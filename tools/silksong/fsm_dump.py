"""Print one object's FSMs compactly: states, transitions and action types."""
import argparse, json
from sources import ROOT

def short(p):
    s=json.dumps(p,separators=(",",":"))
    return s if len(s)<160 else s[:157]+"..."

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("key"); ap.add_argument("name"); ap.add_argument("--fsm"); ap.add_argument("--params",action="store_true")
    ap.add_argument("--states",nargs="*")
    a=ap.parse_args()
    w=json.loads((ROOT/"extracted/silksong"/a.key/"world/world.json").read_text(encoding="utf-8"))
    for oid,o in w["objects"].items():
        if o["name"]!=a.name: continue
        path=[];p=o
        while p: path.append(p["name"]); p=w["objects"].get(p["parent"]) if p["parent"] else None
        print("##","/".join(reversed(path)),oid,"active" if o["active"] else "inactive","comps:",[c.get("type") for c in o["components"]])
        for c in o["components"]:
            f=c.get("fsm")
            if not f or (a.fsm and f["name"]!=a.fsm): continue
            print(" FSM",f["name"],"start",f["start"])
            for s in f["states"]:
                if a.states and s["name"] not in a.states: continue
                tr=", ".join(f'{t["event"]}->{t["to"]}' for t in s["transitions"])
                print(f'  [{s["name"]}] {tr}')
                for x in s["actions"]:
                    if not x.get("enabled",True): continue
                    print("     ",x["type"],short(x["params"]) if a.params else "")
main()
