"""Re-apply the shared bullet aiming rules (build_ds3_enemy.aim_bullets) to existing DS2 / DS3 param specs.

    tools/.venv/Scripts/python.exe tools/ds3/refresh_bullet_aim.py [dst ...]

Bullet aim is a param-only change: the installed roster specs (extracted/sekiro/roster_specs/c63xx / c64xx.json, read by
tools/convert/build_sekiro_regulation.py) and the newest staged build of each model (so a later --install-staged keeps it)
are patched in place; models are not rebuilt. Rebuild the regulation afterwards.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
import build_ds3_enemy as builder  # noqa: E402
from ds3_common import ROOT  # noqa: E402

SPECS = ROOT / "extracted/sekiro/roster_specs"


def patch(path):
    data = json.loads(path.read_text())
    before = json.dumps(data, sort_keys=True)
    builder.aim_bullets(data["rows"])
    if json.dumps(data, sort_keys=True) == before:
        return False
    path.write_text(json.dumps(data, indent=1) + "\n")
    return True


def main(dsts):
    changed = []
    for spec in sorted(SPECS.glob("c6[34][0-9][0-9].json")):
        dst = spec.stem
        if dsts and dst not in dsts:
            continue
        targets = [spec]
        for game in ("ds3", "ds2"):
            builds = sorted((ROOT / f"extracted/{game}/build").glob(f"{dst}-*/spec.json"))
            if builds:
                targets.append(builds[-1])
        for t in targets:
            if patch(t):
                changed.append(str(t.relative_to(ROOT)))
    print(f"{len(changed)} spec(s) changed")
    for c in changed:
        print(" ", c)


if __name__ == "__main__":
    main(set(sys.argv[1:]))
