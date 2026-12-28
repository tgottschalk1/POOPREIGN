"""Merge material entries into the live shared material bundle (mod/material/allmaterial.matbinbnd.dcx) instead of
overwriting it.

Several importers ship private materials in this one shared file (ELDEN RING imports: c[c87xx] / c[c88xx] / c[c89xx];
Hollow Knight / Silksong arenas: c[hk_c84xx]). An installer that copied its own package bundle over the live one
dropped everyone else's entries: on 2026-11-13 the Silksong arena install replaced it with a bundle built from vanilla
Nightreign + the HK arena materials, and the 538 ELDEN RING materials disappeared (owner 2026-11-20: "the elden ring
models are gone" - meshes whose material is missing draw nothing).

merge(): every live entry is kept byte for byte; entries of the source bundle that the live one lacks are appended
(their entry id kept unless taken, then the next free id); with `replace` (name predicate) an existing entry is updated
from the source (an importer refreshing its own materials). Writes atomically after a backup copy.

    tools/.venv/Scripts/python.exe tools/merge_materials.py <source bundle> [--replace-prefix c[hk_] ...] [--dry-run]
"""
import argparse
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/eldenring"))
from soulstruct.containers import Binder  # noqa: E402

LIVE = ROOT / "mod/material/allmaterial.matbinbnd.dcx"


def leaf(path):
    return path.replace("\\", "/").rsplit("/", 1)[-1].lower()


def merge(source, live=LIVE, replace=lambda name: False, dry_run=False, backup_dir=None):
    live_b = Binder.from_path(live)
    src_b = Binder.from_path(source)
    have = {leaf(e.path): e for e in live_b.entries}
    used = {e.entry_id for e in live_b.entries}
    added, replaced = [], []
    for e in src_b.entries:
        name = leaf(e.path)
        if name in have:
            cur = have[name]
            if replace(name) and cur.get_uncompressed_data() != e.get_uncompressed_data():
                cur.set_uncompressed_data(e.get_uncompressed_data())
                replaced.append(name)
            continue
        new = e.copy() if hasattr(e, "copy") else e
        eid = e.entry_id
        if eid in used:
            eid = max(used) + 1
        new.entry_id = eid
        used.add(eid)
        live_b.add_entry(new)
        have[name] = new
        added.append(name)
    if not dry_run and (added or replaced):
        stamp = time.strftime("%Y%m%d_%H%M%S")
        bdir = Path(backup_dir) if backup_dir else ROOT / "backups" / f"material_merge_{stamp}"
        bdir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(live, bdir / live.name)
        tmp = live.with_name(live.name.removesuffix(".dcx") + ".merge.tmp.dcx")  # soulstruct appends .dcx otherwise
        live_b.write(tmp)
        Binder.from_path(tmp)  # must read back
        tmp.replace(live)
    return added, replaced


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("--replace-prefix", action="append", default=[], help="update existing entries whose name starts with this")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    prefixes = [p.lower() for p in a.replace_prefix]
    added, replaced = merge(Path(a.source), replace=lambda n: any(n.startswith(p) for p in prefixes), dry_run=a.dry_run)
    print(f"{'would add' if a.dry_run else 'added'} {len(added)}, replaced {len(replaced)} -> {LIVE}")
    for n in added[:10]:
        print("  +", n)


if __name__ == "__main__":
    main()
