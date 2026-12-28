"""Merge staged arena-deck output with the active offline encounter plan."""
from pathlib import Path
import argparse
import shutil
import subprocess
import sys
from datetime import datetime

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
import native_encounters as native


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staged", type=Path, nargs="+")
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    native.closed()
    active = native.read(native.MANIFEST)
    journal = native.read(native.OWNED)
    source = Path(next(r["backup"] for r in journal["files"] if r["path"] == "mod/regulation.bin")).parents[2]
    plan = native.read(source / "plan.json")
    if plan["encounters"] != active["encounters"] or plan["night"] != active["night"]:
        raise RuntimeError("Stale source plan")
    dst = source.parent / datetime.now().strftime("sky-%Y%m%d-%H%M%S")
    dst.mkdir()
    shutil.copytree(source/"mod", dst/"mod")
    shutil.copy2(source/"rows.json", dst/"rows.json")
    for path, expected in active["package_files"].items():
        if native.digest(ROOT/path) != expected or native.digest(dst/path) != expected:
            raise RuntimeError("Modified input " + path)
    paths = set(plan.get("arena_decks", []))
    count = 0
    for directory in args.staged:
        for layout in sorted((directory/"map/mapstudio").glob("m*.msb.dcx")):
            key = layout.name.split(".")[0]
            folder = directory/"map"/key[:3]/key
            files = list(folder.glob("*.hkxb*"))
            if not all((folder/("h"+key[1:]+".hkx"+ext)).is_file() for ext in ("bhd","bdt")):
                raise RuntimeError("Missing collision pair " + key)
            for f in [layout, *files]:
                path = "mod/" + f.relative_to(directory).as_posix()
                if path not in active["package_files"] and (ROOT/path).exists() and native.digest(ROOT/path) != native.digest(f):
                    raise RuntimeError("Existing override " + path)
                (dst/path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dst/path)
                paths.add(path)
            count += 1
    if not count:
        raise RuntimeError("No map layouts")
    plan["arena_decks"] = sorted(paths)
    native.write(dst/"plan.json", plan)
    print(f"Staged {count} floors, {len(paths)} files at {dst}", flush=True)
    if not args.install:
        return
    native.uninstall()
    try:
        native.install(dst, plan)
        subprocess.run([sys.executable, str(ROOT/"tools/poopreign/validate_native_package.py")], cwd=ROOT, check=True)
        result = native.read(native.MANIFEST)
        if result["encounters"] != active["encounters"] or result["night"] != active["night"]:
            raise RuntimeError("Encounter choices changed")
    except Exception:
        if native.OWNED.exists():
            native.uninstall()
        restore = dst/"restore"
        shutil.copytree(source/"mod", restore/"mod")
        for item in ("plan.json","rows.json"):
            shutil.copy2(source/item, restore/item)
        native.install(restore, native.read(restore/"plan.json"))
        raise
    print(f"Verified {len(result['encounters'])} encounters, seed {result['seed']}")


if __name__ == "__main__":
    main()
