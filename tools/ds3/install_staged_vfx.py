"""Install only the original-effect part of a newer staged DS3 build (no AI / definition / balance changes).

    tools/.venv/Scripts/python.exe tools/ds3/install_staged_vfx.py <dst> [...]   (game closed)

For each model, from its newest extracted/ds3/build/<dst>-*/ with a successful vfx step:
  * mod/chr/<dst>.anibnd.dcx  <- package/chr/<dst>.anibnd.dcx (the TAE 96 events carry the new effect ids)
  * mod/sfx/sfxbnd_<dst>.ffxbnd.dcx <- package/sfx/... (the converted effects)
  * extracted/sekiro/roster_specs/<dst>.json: only effect references are copied from the staged spec - Bullet
    sfxId_Bullet / sfxId_Hit / sfxId_Flick and any field holding an id of the DS3 effect block (880000000-889999999);
    every other installed value (aim, statuses, damage, HP) is kept.
Previous files go to backups/ds3vfx_<dst>_<stamp>. Rebuild the regulation afterwards (tools/ror2/reinstall_regulation.sh).
Used 2026-12-12 after fixing effect conversion faults (Old Demon King's whole effect step failed; Node round-trip
failures dropped Crystal Sage / Midir / Lorian / Soul of Cinder / Pontiff Knight effects).
"""
from datetime import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SFX_FIELDS = ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick")
BLOCK = (880000000, 889999999)


def main(dsts):
    if "nightreign.exe" in subprocess.run(["tasklist"], capture_output=True, text=True).stdout.lower():
        raise SystemExit("nightreign.exe is running: install with the game closed")
    for dst in dsts:
        builds = [d for d in sorted((ROOT / "extracted/ds3/build").glob(f"{dst}-*"))
                  if (d / "build_report.json").exists() and (d / "spec.json").exists()]
        work = None
        for d in reversed(builds):
            v = json.loads((d / "build_report.json").read_text()).get("vfx") or {}
            if v.get("converted") and v.get("status") != "failed":
                work = d
                break
        if work is None:
            raise SystemExit(f"{dst}: no staged build with converted effects")
        backup = ROOT / "backups" / f"ds3vfx_{dst}_{datetime.now():%Y%m%d_%H%M%S}"
        backup.mkdir(parents=True)
        for src, target in ((work / "package/chr" / f"{dst}.anibnd.dcx", ROOT / "mod/chr" / f"{dst}.anibnd.dcx"),
                            (work / "package/sfx" / f"sfxbnd_{dst}.ffxbnd.dcx", ROOT / "mod/sfx" / f"sfxbnd_{dst}.ffxbnd.dcx")):
            if not src.exists():
                raise SystemExit(f"{dst}: {src} missing")
            if target.exists():
                shutil.copy2(target, backup / target.name)
            shutil.copy2(src, target)
        spec_path = ROOT / "extracted/sekiro/roster_specs" / f"{dst}.json"
        shutil.copy2(spec_path, backup / spec_path.name)
        spec = json.loads(spec_path.read_text())
        staged = {(r["param"], r["id"]): r for r in json.loads((work / "spec.json").read_text())["rows"]}
        changed = 0
        for r in spec["rows"]:
            s = staged.get((r["param"], r["id"]))
            if s is None:
                continue
            for f, v in s.get("set", {}).items():
                fx = f in SFX_FIELDS or (isinstance(v, int) and BLOCK[0] <= v <= BLOCK[1]) or \
                     (isinstance(r["set"].get(f), int) and BLOCK[0] <= r["set"][f] <= BLOCK[1])
                if fx and r["set"].get(f) != v:
                    r["set"][f] = v
                    changed += 1
        spec_path.write_text(json.dumps(spec, indent=1) + "\n")
        print(f"{dst}: installed anibnd + effects from {work.name}; {changed} effect field(s) updated in the roster spec")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
