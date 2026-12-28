"""Install the staged MHW fidelity package (extracted/mhw/fidelity22), backing up every file it replaces.

usage: install_fidelity.py [--dry]   then run: bash tools/ror2/reinstall_regulation.sh
Restore: copy the printed backup folder over the repo root."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/"extracted/mhw/fidelity22"
BACKUP = ROOT/"backups/mhw/fidelity22-20261222"


def main(dry):
    if "nightreign.exe" in subprocess.check_output(["tasklist"], text=True, errors="replace").lower():
        raise SystemExit("Close Nightreign before installing assets")
    pairs = []
    for sub, target in (("package/chr", "mod/chr"), ("package/sfx", "mod/sfx"), ("package/audio", "mod/audio"),
                        ("roster_specs", "extracted/sekiro/roster_specs"), ("bosses/MHW", "bosses/MHW")):
        base = OUT/sub
        pairs += [(p, ROOT/target/p.relative_to(base)) for p in sorted(base.rglob("*")) if p.is_file()]
    new = changed = 0
    for src, dst in pairs:
        if dst.exists():
            if dst.read_bytes() == src.read_bytes():
                continue
            changed += 1
            keep = BACKUP/dst.relative_to(ROOT)
            if not dry and not keep.exists():  # the first backup is the original; a rerun must not replace it
                keep.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, keep)
        else:
            new += 1
        if not dry:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    print(f"{'would install' if dry else 'installed'}: {changed} replaced, {new} new of {len(pairs)}; backup {BACKUP}")


main("--dry" in sys.argv)
