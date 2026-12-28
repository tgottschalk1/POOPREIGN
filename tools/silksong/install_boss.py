"""Install baked Silksong bosses into the 2D arena pipeline (Nightreign closed).

    tools/.venv/Scripts/python.exe tools/silksong/install_boss.py lost_lace [widow ...]

Per boss (after export_scenes.py and arena.py): writes the arena config,
measures hurt profiles, rebuilds/installs the native weapon receivers, stages
the scenery package and installs its chr + shared material binder (the shared
map/event files must stay byte-identical to the installed ones), installs the
runtime world, and adds the scaling matchup rows. The regulation is NOT
rebuilt here: afterwards run tools/convert/build_sekiro_regulation.py (staged)
and tools/scaling/reinstall_current.py <build> to keep the native plan.
"""
import argparse
import filecmp
import json
import shutil
import subprocess
import sys
from pathlib import Path

from sources import ROOT

PY = sys.executable
HK = ROOT / "tools/hollow_knight"


def run(*args, cwd=ROOT):
    print("+", " ".join(map(str, args)), flush=True)
    out = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(f"{args[1] if len(args) > 1 else args[0]} failed:\n{out.stdout[-3000:]}\n{out.stderr[-3000:]}")
    return out.stdout


def scaling(key, boss):
    fight = boss["fight"]
    matchup = fight.get("scaling")
    if not matchup:
        raise ValueError(f"{key}: data/silksong_roster.json fight.scaling needs reference/profile/phases/source_hp")
    registry = "hk.silksong_" + key
    matches = ROOT / "data/scaling_matches.txt"
    raw = matches.read_bytes()
    lines = raw.split(b"\n")
    if not any(registry.encode() in l.split(b"|")[-1].split() for l in lines if l.count(b"|") == 2):
        index = next(i for i, l in enumerate(lines) if l.startswith(matchup["reference"].encode() + b" |") and b"hk." in l)
        lines[index] = lines[index].rstrip(b"\r") + b" " + registry.encode() + (b"\r" if lines[index].endswith(b"\r") else b"")
        matches.write_bytes(b"\n".join(lines))
    fights_path = ROOT / "data/scaling_fights.json"
    fights = json.loads(fights_path.read_text(encoding="utf-8"))
    fights["fights"][registry] = {"profile": matchup["profile"], "phases": matchup["phases"]}
    fights["hollow_knight_source_hp"][registry] = matchup["source_hp"]
    fights["hollow_knight_source_hp"] = dict(sorted(fights["hollow_knight_source_hp"].items()))
    fights_path.write_text(json.dumps(fights, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def install(boss):
    key = boss["key"]
    arena = "silksong_" + key
    run(PY, ROOT / "tools/silksong/arena_configs.py", key)
    run(PY, HK / "hurt_proxies.py", "--profiles", cwd=HK)
    run(PY, HK / "build_query_models.py", "--install", cwd=HK)
    out = run(PY, HK / "build_arena.py", "--arena", arena, cwd=HK)
    work = Path(out.strip().splitlines()[-1].split("staged: ")[-1])
    package = work / "package"
    for f in (package / "map").rglob("*"):
        if f.is_file() and not filecmp.cmp(f, ROOT / "mod" / f.relative_to(package), shallow=False):
            raise RuntimeError(f"shared map file would change: {f.relative_to(package)}")
    for f in (package / "event").glob("*"):
        if not filecmp.cmp(f, ROOT / "mod/event" / f.name, shallow=False):
            raise RuntimeError(f"shared event file would change: {f.name}")
    previous = work / "previous"
    (previous / "material").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "mod/material/allmaterial.matbinbnd.dcx", previous / "material")
    model = json.loads((ROOT / "data/arenas" / f"hollow_knight_{arena}.json").read_text())["scenery_model"]
    for f in (package / "chr").glob(model + "*"):
        shutil.copy2(f, ROOT / "mod/chr" / f.name)
    # merge into the shared bundle (copying over it dropped the ELDEN RING materials; tools/merge_materials.py)
    sys.path.insert(0, str(ROOT / "tools"))
    from merge_materials import merge as merge_materials
    merge_materials(package / "material/allmaterial.matbinbnd.dcx", ROOT / "mod/material/allmaterial.matbinbnd.dcx",
                    replace=lambda n: n.startswith("c[hk_"), backup_dir=previous / "material_merge")
    shutil.copy2(work / "spec.json", ROOT / "extracted/sekiro/roster_specs" / (model + ".json"))
    run(PY, HK / "install_world.py", arena, cwd=HK)
    scaling(key, boss)
    print(f"{key}: installed {model} scenery, receivers and world (arena build {work}); regulation pending", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("keys", nargs="+")
    args = parser.parse_args()
    if '"nightreign.exe"' in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Close Nightreign first")
    roster = {b["key"]: b for b in json.loads((ROOT / "data/silksong_roster.json").read_text(encoding="utf-8"))["bosses"]}
    for key in args.keys:
        install(roster[key])


if __name__ == "__main__":
    main()
