"""Read-only: DARK SOULS REMASTERED cXXXX.anibnd.dcx -> skeleton JSON (bones, parents, reference pose) for
NrTool nr-skeleton, which writes the Nightreign (Havok 2018) skeleton.hkx with Smithbox's HKLib.

    python ds1_skeleton_export.py <dsr cXXXX.anibnd.dcx> <out.json>
"""
import json
import re
import sys

from soulstruct.containers import Binder
from soulstruct.havok.fromsoft.darksouls1r import SkeletonHKX


def ascii_name(name: str) -> str:
    """Same rule as NrTool Ds1Model.AsciiName: DS1 helper bones can have Japanese names (Shift-JIS in Havok, UTF-16 in
    the FLVER); every non-ASCII run becomes 'JP' so the skeleton and the model agree on a plain ASCII name."""
    return re.sub(r"[^ -~]+", "JP", name)


def main(anibnd, out):
    entry = next(e for e in Binder.from_path(anibnd).entries if e.name.lower().endswith("skeleton.hkx"))
    s = SkeletonHKX.from_bytes(entry.data).skeleton.skeleton
    data = {
        "name": s.name,
        "bones": [{"name": ascii_name(b.name), "lock_translation": bool(b.lockTranslation), "parent": int(p),
                   "t": list(map(float, pose.translation)), "r": list(map(float, pose.rotation)),
                   "s": list(map(float, pose.scale))}
                  for b, p, pose in zip(s.bones, s.parentIndices, s.referencePose)],
    }
    json.dump(data, open(out, "w"), indent=1)
    print(f"{len(data['bones'])} bones -> {out}; root {data['bones'][0]['name']}, pose[1] t {data['bones'][1]['t']} r {data['bones'][1]['r']}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
