"""Net root-motion travel per exported DS3/DS2 clip: how far a clip carries the character, and which way.

    python tools/lab/root_travel.py extracted/ds3/src/c6211 [clip ...]

Reads <src>/export/clips/<id>.json root_motion samples ([x, y, z, yaw], forward = +z in the clip's own frame as
written by the exporter; DS3 locomotion moves along -z, so 'fwd' below is -z). Prints duration, forward / side travel
at the end and the furthest backward point, so back-steps / retreat jumps stand out ("keeps jumping backwards").
"""
import json
import sys
from pathlib import Path


def travel(path):
    c = json.loads(Path(path).read_text(encoding="utf-8"))
    rm = c.get("root_motion") or {}
    s = rm.get("samples") or [[0, 0, 0, 0]]
    fwd = [-p[2] for p in s]
    return c.get("duration", 0), fwd[-1], s[-1][0], min(fwd), max(fwd), s[-1][3] if len(s[-1]) > 3 else 0


if __name__ == "__main__":
    src = Path(sys.argv[1]) / "export" / "clips"
    want = set(sys.argv[2:])
    for p in sorted(src.glob("*.json"), key=lambda x: int(x.stem) if x.stem.isdigit() else 0):
        if want and p.stem not in want:
            continue
        d, f, x, lo, hi, yaw = travel(p)
        print(f"{p.stem:>8} {d:6.2f}s  fwd {f:+7.2f}  side {x:+6.2f}  back-most {lo:+7.2f}  fwd-most {hi:+7.2f}  yaw {yaw:+.2f}")
