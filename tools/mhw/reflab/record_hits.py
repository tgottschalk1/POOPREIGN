"""Attack timing pass: hunter straight ahead of the monster, force each attack, log every hit (recorder "hit" events:
damage, action, motion, motion frame). Melee from 4 m, breath / fireballs from 12 m.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/record_hits.py [start id] [--names em001]
(--names: the Leviathon action table the monster uses; Rathalos uses Rathian's em001)
"""
import re
import time
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import record_actions as ra  # noqa: E402

ATTACK = re.compile(r"(^|_)(BITE|BREATH|KICK|TAIL|ATTACK|DASH|CHARGE|RUSH|SCRATCH|NAGIHARAI|BODY)(_|$)")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    table = sys.argv[sys.argv.index("--names") + 1] if "--names" in sys.argv else "em001"
    only = sys.argv[sys.argv.index("--ids") + 1] if "--ids" in sys.argv else None  # explicit attack list (Deviljho)
    args = [a for a in args if a not in (table, only)]
    names = ra.actions(table)
    start = int(args[0]) if args else 0
    ids = [int(x) for x in only.split(",")] if only else \
        [i for i, n in sorted(names.items()) if i >= start and i > 0 and ATTACK.search(n) and not ra.DROP.search(n)]
    print(len(ids), "attacks", flush=True)
    ra.send("god on")
    for aid in ids:
        dist = 1200 if "BREATH" in names[aid] else 400
        ra.send(f"front {dist}", f"record on h{aid}")
        ra.send(f"force {aid}")
        time.sleep(7)
        ra.send("record off")
        print(f"h{aid} {names[aid]}", flush=True)


if __name__ == "__main__":
    main()
