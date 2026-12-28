"""Re-apply sekiro_params.aim_settings to the installed Sekiro roster specs (param-only; models are not rebuilt).

    tools/.venv/Scripts/python.exe tools/convert/refresh_sekiro_bullet_aim.py [--dry-run] [c1360 ...]

Patches only the aim fields of rows named "Sekiro bullet <source id>" in extracted/sekiro/roster_specs/c*.json:
isEnableAutoHoming / nolockTargetDist on every searching bullet, and the straight-shot homing rate / release only where
the row still holds the old converter output (homingAngle 360, release max(source, 2.0)), so hand-tuned rows keep
theirs. Idempotent. Rebuild the regulation afterwards (build_sekiro_regulation.py; the lead installs).
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
import sekiro_params as sp  # noqa: E402

SPECS = sp.ROOT / "extracted/sekiro/roster_specs"
HOMING = ("homingAngle", "hormingStopRange")


def patch(path, dry):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    changed = 0
    for r in data.get("rows", []):
        name = r.get("name", "")
        if r.get("param") != "Bullet" or not name.startswith("Sekiro bullet ") or r["set"].get("autoSearchNPCThinkID") != sp.SEARCH_THINK:
            continue
        source = sp.table("Bullet").get(int(name.split()[-1]))
        if source is None:
            continue
        want = sp.aim_settings(source)
        b = r["set"]
        old_output = b.get("homingAngle") == 360 and b.get("hormingStopRange") == max(source.get("hormingStopRange", 0), 2.0)
        new = {k: v for k, v in want.items() if k not in HOMING or old_output}
        if any(b.get(k) != v for k, v in new.items()):
            b.update(new)
            changed += 1
    if changed and not dry:
        path.write_text(json.dumps(data, indent=1) + "\n")
    return changed


def main(args):
    dry = "--dry-run" in args
    only = {a for a in args if not a.startswith("--")}
    total = 0
    for spec in sorted(SPECS.glob("c[0-9]*.json")):
        if only and spec.stem not in only:
            continue
        n = patch(spec, dry)
        if n:
            print(spec.stem, n, "bullets", "(dry run)" if dry else "patched")
        total += n
    print("total", total)


if __name__ == "__main__":
    main(sys.argv[1:])
