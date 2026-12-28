"""Install one staged DS1 import (build_boss.py --stage-only) into the live roster, the way Nito went in.

    tools/.venv/Scripts/python.exe tools/ds1/install_staged.py <build workspace> <staged input folder> <FolderName>

  <build workspace>     extracted/build/c95xx-... from `build_boss.py <input> --stage-only --catalog <input>/catalog.json`
                        (its build_report.json must say "staged")
  <staged input folder> extracted/ds1_expansion/owner_<key>_input (reviewed boss.json / ai.json / params.json ...)
  <FolderName>          bosses/DarkSouls1/<FolderName> (created or replaced; previous copy backed up)

Steps (game must be closed):
  1. copy the workspace's package/chr/<dst>* binders into mod/chr (previous files backed up);
  2. copy the definition files + the build's animations.json into bosses/DarkSouls1/<FolderName>; status PARTIAL,
     spawnable, pipeline status / build receipt recorded;
  3. register the definition in data/enemies.json (the source discovery record stays as evidence);
  4. (step 1b) copy the build's params_spec.json to extracted/sekiro/roster_specs/<dst>.json;
  5. add the id to the vanilla matchup line already holding ds1.<source chr> in data/scaling_matches.txt.
It does NOT rebuild the regulation: afterwards run tools/ror2/reinstall_regulation.sh (combined regulation + the
native encounter package with seed 201030), then tools/audio/build_boss_audio.py bosses/DarkSouls1/<FolderName>.
"""
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def game_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq nightreign.exe"], capture_output=True, text=True).stdout
    return "nightreign.exe" in out.lower()


def main(work, staged, folder_name):
    work, staged = Path(work).resolve(), Path(staged).resolve()
    if game_running():
        raise SystemExit("nightreign.exe is running: install with the game closed")
    report = json.loads((work / "build_report.json").read_text(encoding="utf-8"))
    if report.get("status") != "staged":
        raise SystemExit(f"{work} is not a successful staged build (status {report.get('status')})")
    definition = json.loads((staged / "boss.json").read_text(encoding="utf-8"))
    dst = definition["spawn"]["model"]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = ROOT / "backups" / f"ds1_install_{folder_name}_{stamp}"

    chr_files = sorted((work / "package" / "chr").glob(f"{dst}*"))
    if not chr_files:
        raise SystemExit(f"no staged {dst} binders under {work / 'package' / 'chr'}")
    for path in chr_files:
        target = ROOT / "mod" / "chr" / path.name
        if target.exists():
            (backup / "chr").mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / "chr" / path.name)
        shutil.copy2(path, target)
    print(f"installed {len(chr_files)} binders: {', '.join(p.name for p in chr_files)}")
    # The combined regulation rebuilds from the frozen pre-roster base + roster specs: the import's own rows must be
    # a roster spec too (as Nito's c9522.json), or every later full rebuild drops them (spawned with a stray 39 HP row).
    spec_dir = ROOT / "extracted" / "sekiro" / "roster_specs"
    spec_target = spec_dir / f"{dst}.json"
    if spec_target.exists():
        (backup / "roster_specs").mkdir(parents=True, exist_ok=True)
        shutil.copy2(spec_target, backup / "roster_specs" / spec_target.name)
    shutil.copy2(work / "params_spec.json", spec_target)
    print(f"roster spec -> {spec_target.relative_to(ROOT)}")

    out = ROOT / "bosses" / "DarkSouls1" / folder_name
    if out.exists():
        shutil.copytree(out, backup / "definition")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for f in staged.glob("*.json"):
        if f.name != "catalog.json":
            shutil.copy2(f, out / f.name)
    shutil.copy2(work / "animations.json", out / "animations.json")
    definition["status"] = "PARTIAL"
    definition["spawnable"] = True
    definition.setdefault("pipeline", {})
    definition["pipeline"].update({"status": "PARTIAL_STAGED_INSTALLED", "build": str(work.relative_to(ROOT)).replace("\\", "/")})
    (out / "boss.json").write_text(json.dumps(definition, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"definition -> {out.relative_to(ROOT)}")

    catalog_path = ROOT / "data" / "enemies.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    entry = {"id": definition["id"], "definition": f"bosses/DarkSouls1/{folder_name}/boss.json",
             "display_name": definition["display_name"], "kind": definition.get("kind", "boss"), "origin": "import",
             "status": "PARTIAL", "spawnable": True, "identity_review": "reviewed_absent",
             "source_chr": definition["source"]["chr"]}
    entries = catalog["entries"]
    for i, e in enumerate(entries):
        if e.get("id") == entry["id"]:
            entries[i] = {**e, **entry}
            break
    else:
        entries.append(entry)
    shutil.copy2(catalog_path, backup / "enemies.json") if backup.exists() else None
    catalog_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"catalog: {entry['id']} PARTIAL spawnable")

    matches = ROOT / "data" / "scaling_matches.txt"
    lines = matches.read_text(encoding="utf-8-sig").splitlines()
    source_id = f"ds1.{definition['source']['chr']}"
    done = any(entry["id"] in line.split() for line in lines)
    if not done:
        for i, line in enumerate(lines):
            if not line.startswith("#") and source_id in line.split():
                lines[i] = line.rstrip() + f" {entry['id']}"
                done = True
                print(f"scaling matchup: {line.split('|')[0].strip()} += {entry['id']}")
                break
    if not done:
        print(f"WARNING: no scaling matchup line holds {source_id}; add {entry['id']} to data/scaling_matches.txt by hand")
    matches.write_text("﻿" + "\n".join(lines) + "\n", encoding="utf-8")
    print("next: bash tools/ror2/reinstall_regulation.sh; tools/audio/build_boss_audio.py bosses/DarkSouls1/" + folder_name)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:4])
