"""Report Silksong FSM actions and behaviours the shared source runtime lacks.

Reads exported worlds under extracted/silksong/<key>/world/world.json and the
action list compiled into HkSim (--list-actions). Read-only.
"""
import argparse
import collections
import json
import subprocess

from sources import ROOT

SIM = ROOT / "build/RelWithDebInfo/HkSim.exe"


def supported():
    out = subprocess.run([str(SIM), "--list-actions"], capture_output=True, text=True, check=True).stdout
    return {line.strip() for line in out.splitlines() if line.strip()}


def walk(world):
    for oid, obj in world["objects"].items():
        for comp in obj["components"]:
            yield oid, obj, comp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keys", nargs="*")
    parser.add_argument("--top", type=int, default=60)
    args = parser.parse_args()
    roster = json.loads((ROOT / "data/silksong_roster.json").read_text())["bosses"]
    have = supported()
    usage = collections.Counter(); bosses = collections.defaultdict(set)
    behaviours = collections.Counter()
    for boss in roster:
        if args.keys and boss["key"] not in args.keys: continue
        path = ROOT / "extracted/silksong" / boss["key"] / "world/world.json"
        world = json.loads(path.read_text(encoding="utf-8"))
        for oid, obj, comp in walk(world):
            t = comp.get("type")
            if comp.get("mono") and t != "PlayMakerFSM": behaviours[t] += 1
            fsm = comp.get("fsm")
            if not fsm: continue
            for state in fsm["states"]:
                for action in state["actions"]:
                    if not action.get("enabled", True) or not action["type"]: continue
                    if action["type"] not in have:
                        usage[action["type"]] += 1; bosses[action["type"]].add(boss["key"])
    print(f"{len(usage)} unsupported action types, {sum(usage.values())} uses")
    for name, n in usage.most_common(args.top):
        print(f"{n:5d}  {name:45s} {','.join(sorted(bosses[name]))}")
    print("\nMonoBehaviours:", len(behaviours))
    for name, n in behaviours.most_common(args.top): print(f"{n:5d}  {name}")


if __name__ == "__main__": main()
