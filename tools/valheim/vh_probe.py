"""Print a Valheim prefab's hierarchy, components and script fields (exploration aid for new imports).

    tools/.venv/Scripts/python.exe tools/valheim/vh_probe.py Assets/Characters/Troll/Troll.prefab [--fields Humanoid,MonsterAI]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vh_unity as vu  # noqa: E402


def main():
    a = argparse.ArgumentParser()
    a.add_argument("prefab")
    a.add_argument("--fields", default="")
    a.add_argument("--depth", type=int, default=3)
    args = a.parse_args()
    env = vu.load_for(args.prefab)
    root = vu.prefab(env, args.prefab)
    show = set(filter(None, args.fields.split(",")))
    for go, depth in vu.walk(root):
        if depth > args.depth:
            continue
        comps = []
        for c in vu.components(go):
            r = c.deref()
            name = r.type.name
            if name == "MonoBehaviour":
                name = vu.script_name(r.read())
                if name in show:
                    print("  " * depth + f"[{name}] " + json.dumps(vu.tree(r), default=str)[:6000])
            comps.append(name)
        print("  " * depth + f"{go.m_Name}  ({', '.join(comps)})")


if __name__ == "__main__":
    main()
