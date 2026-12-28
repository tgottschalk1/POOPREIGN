"""Stage and install all six Hollow Knight 2D arenas and encounter packages.

Run from PowerShell with Nightreign closed:
  tools/.venv/Scripts/python.exe tools/hollow_knight/install_roster.py

Source assets are read from the local Hollow Knight install and remain under
ignored extracted/. Only generated assets are copied into ignored mod/.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from build_arena import ARENAS, ROOT, stopped
from extract_arena import DEFAULT
from build_arena import main as build_arena


def copy_with_backup(source, target, backup_root, copied):
    target = Path(target)
    if target.exists():
        backup = backup_root / target.relative_to(ROOT)
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup)
    else:
        backup = None
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    copied.append((target, backup))


def rollback(copied):
    for target, backup in reversed(copied):
        if backup and backup.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup, target)
        elif target.exists():
            target.unlink()


def stage_arenas(source):
    staged = {}
    for key in ARENAS:
        print(f"Staging {key} scenery from {source}", flush=True)
        staged[key] = build_arena(False, source, key)

    # Absolute Radiance's authored vertical arena needs the extra Havok
    # platforms, so its patch is the superset used by the shared sky map.
    # Each builder starts from the same clean Nightreign map; never layer the
    # six generated map outputs on top of each other.
    reference_work = staged["absolute_radiance"]
    reference = {p.relative_to(reference_work / "package/map"): p
                 for p in (reference_work / "package/map").rglob("*") if p.is_file()}
    if not reference:
        raise RuntimeError("Absolute Radiance generated map package is empty")
    for key, work in staged.items():
        files = {p.relative_to(work / "package/map")
                 for p in (work / "package/map").rglob("*") if p.is_file()}
        if files != reference.keys():
            raise RuntimeError(f"{key}: generated sky map file set differs from Absolute Radiance")
        for suffix in (".chrbnd.dcx", ".anibnd.dcx", ".behbnd.dcx", "_h.texbnd.dcx", "_l.texbnd.dcx"):
            if not any((work / "package/chr").glob(arena_model(key) + suffix)):
                raise RuntimeError(f"{key}: generated scenery package is missing {suffix}")
        if not (work / "spec.json").is_file():
            raise RuntimeError(f"{key}: generated scenery regulation rows are missing")
        if not (work / "package/material/allmaterial.matbinbnd.dcx").is_file():
            raise RuntimeError(f"{key}: generated arena material package is missing")
    return staged, reference


def arena_model(key):
    import json
    config = ROOT / "data/arenas" / (ARENAS[key] + ".json")
    return json.loads(config.read_text(encoding="utf-8"))["scenery_model"]


def install(source):
    staged, reference = stage_arenas(source)

    # No mod/, regulation, or DLL writes happen until every scenery package is
    # built and the game-closed guard passes.
    stopped()
    backup_root = next(iter(staged.values())) / "roster_install_backup"
    copied = []
    try:
        for key, work in staged.items():
            arena_id = arena_model(key)
            for asset in (work / "package/chr").glob(arena_id + "*"):
                copy_with_backup(asset, ROOT / "mod/chr" / asset.name, backup_root, copied)
            copy_with_backup(work / "spec.json", ROOT / "extracted/sekiro/roster_specs" / (arena_id + ".json"), backup_root, copied)

        for relative, asset in reference.items():
            copy_with_backup(asset, ROOT / "mod/map" / relative, backup_root, copied)
        # The material bundle is shared by every importer (ELDEN RING c[c87xx]..., HK / Silksong c[hk_...]): merge the
        # arena materials into it. Copying the package bundle over it dropped the 538 ELDEN RING materials on
        # 2026-11-11 (the ER bosses drew nothing); tools/merge_materials.py keeps every live entry.
        sys.path.insert(0, str(ROOT / "tools"))
        from merge_materials import merge as merge_materials
        for asset in (staged["pure_vessel"] / "package/material").iterdir():
            if asset.name == "allmaterial.matbinbnd.dcx":
                merge_materials(asset, ROOT / "mod/material" / asset.name, replace=lambda n: n.startswith("c[hk_"),
                                backup_dir=backup_root / "material")
            else:
                copy_with_backup(asset, ROOT / "mod/material" / asset.name, backup_root, copied)

        # The combat builder installs Pure Vessel plus the five additional
        # bosses, their audio, unique NPC variations, and the merged regulation.
        stopped()
        subprocess.run([sys.executable, str(ROOT / "tools/hollow_knight/build_boss.py"), "--install"],
                       cwd=ROOT, check=True)
    except Exception:
        rollback(copied)
        raise
    print("Installed all Hollow Knight arenas and encounter packages.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT,
                        help="Hollow Knight hollow_knight_Data directory")
    parser.add_argument("--stage-only", action="store_true",
                        help="build and validate all arena packages without touching mod/ or regulation")
    args = parser.parse_args()
    source = args.source.resolve()
    if not (source / "globalgamemanagers").is_file():
        raise SystemExit(f"Hollow Knight source data was not found: {source}")
    if args.stage_only:
        stage_arenas(source)
        print("All scenery packages staged and validated; no mod files changed.", flush=True)
    else:
        install(source)


if __name__ == "__main__":
    main()
