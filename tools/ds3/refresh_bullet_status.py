"""Re-apply DS3 bullet status build-up (build_ds3_enemy.apply_bullet_statuses) to existing DS3 param specs.

    tools/.venv/Scripts/python.exe tools/ds3/refresh_bullet_status.py [dst ...]

Owner 2026-12-08: frost breaths / curse and poison clouds "do nothing" - the shared bullet converter zeroed every Bullet
spEffectId (DS3 ids are not native), and DS3 keeps those breaths' only effect there (Boreal Outrider 1310182/183:
SpEffect 24110 = frost build-up). Param-only: the installed roster specs and each model's newest staged build are patched
in place (each variant block: base 1100000000 + variant x 100000000). Rebuild the regulation afterwards.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
import build_ds3_enemy as builder  # noqa: E402
import ds3_params  # noqa: E402
from ds3_common import ROOT  # noqa: E402

SPECS = ROOT / "extracted/sekiro/roster_specs"


def patch(path):
    data = json.loads(path.read_text())
    before = json.dumps(data, sort_keys=True)
    bases = sorted({r["id"] // 100000000 * 100000000 for r in data["rows"]
                    if r["param"] == "Bullet" and 1100000000 <= r["id"] < 2100000000})
    applied = {}
    with ds3_params.source():
        for base in bases:
            applied.update(builder.apply_bullet_statuses(data["rows"], base))
    if json.dumps(data, sort_keys=True) == before:
        return None
    path.write_text(json.dumps(data, indent=1) + "\n")
    return applied


def main(dsts):
    changed = []
    for spec in sorted(SPECS.glob("c63[0-9][0-9].json")):
        dst = spec.stem
        if dsts and dst not in dsts:
            continue
        targets = [spec]
        builds = sorted((ROOT / "extracted/ds3/build").glob(f"{dst}-*/spec.json"))
        if builds:
            targets.append(builds[-1])
        for t in targets:
            applied = patch(t)
            if applied:
                changed.append((str(t.relative_to(ROOT)), applied))
    print(f"{len(changed)} spec(s) changed")
    for path, applied in changed:
        print(" ", path, {k: (v["ds3"], v["native"]) for k, v in applied.items()})


if __name__ == "__main__":
    main(set(sys.argv[1:]))
