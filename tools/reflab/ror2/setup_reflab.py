"""Set up the Risk of Rain 2 reference lab: an isolated, modded copy of the user's RoR2 install.

    python tools/reflab/ror2/setup_reflab.py [--lab C:/GameMashups/RoR2RefLab] [--no-inspectors] [--refresh-game]

Safety model (see docs/REFERENCE_LAB.md):
- the Steam install is only *read* (copied); BepInEx, doorstop and plugins live in the copy, so launching RoR2 from
  Steam stays completely vanilla;
- the lab plugin (RefLab.dll) redirects the save system to <lab>/profile (the user's Steam Cloud profile is never
  loaded or written), disables achievement triggers and blocks every online lobby / connect / listen-server path;
- Thunderstore packages are pinned to exact versions and extracted into a fresh cache directory.

Layout of the copy follows r2modman's rules: BepInExPack/ goes to the game root, a package's patchers/ to
BepInEx/patchers/<pkg>, config/ to BepInEx/config, everything else to BepInEx/plugins/<pkg>.
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

STEAM_GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Risk of Rain 2")
APP_ID = "632360"
REPO = Path(__file__).resolve().parents[3]

# Exact versions (Thunderstore full names). BepInExPack's own dependency list minus the BepInEx_GUI log window.
CORE = [
    "bbepis-BepInExPack-5.4.2122",
    "RiskofThunder-RoR2BepInExPack-1.9.0",
    "RiskofThunder-FixPluginTypesSerialization-1.0.3",
    "pseudopulse-SeekersPatcher-1.3.7",
    "score-MiscFixes-1.3.8",
]
# Manual inspection tools for the user (hierarchy / component browser, spawn console commands). The automated
# recorder does not depend on them.
INSPECTORS = [
    "sinai-dev-UnityExplorer-4.8.2",
    "HDeDeDe-UnityExplorerFix-1.0.0",
    "IHarbHD-DebugToolkit-3.23.0",
]
SKIP = {"RiskofThunder-BepInEx_GUI"}
# BepInEx 5.4.21 for RoR2 (BepInEx.dll) references Newtonsoft.Json 12, which current RoR2 builds ship in Managed/ but
# the user's install (build 21587608) does not; without it every plugin fails to load. Official NuGet package.
NEWTONSOFT = "https://www.nuget.org/api/v2/package/Newtonsoft.Json/12.0.3"


def split(full):
    owner, rest = full.split("-", 1)
    name, version = rest.rsplit("-", 1)
    return owner, name, version


def fetch(full, cache):
    owner, name, version = split(full)
    target = cache / full
    if (target / "manifest.json").exists():
        return target
    url = f"https://thunderstore.io/package/download/{owner}/{name}/{version}/"
    print(f"  download {full}")
    request = urllib.request.Request(url, headers={"User-Agent": "NightreignBossMashup-reflab/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read()
    tmp = cache / (full + ".partial")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for member in archive.infolist():
            path = (tmp / member.filename.replace("\\", "/")).resolve()
            if not str(path).startswith(str(tmp.resolve())):
                raise RuntimeError(f"{full}: unsafe path {member.filename}")
            if member.is_dir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(archive.read(member))
    tmp.rename(target)
    return target


def resolve(roots, cache):
    """Dependency closure; the newest requested version of a package wins."""
    chosen, order, queue = {}, [], list(roots)
    while queue:
        full = queue.pop(0)
        owner, name, version = split(full)
        key = f"{owner}-{name}"
        if key in SKIP:
            continue
        if key in chosen:
            if tuple(map(int, version.split("."))) <= tuple(map(int, chosen[key].split("."))):
                continue
        chosen[key] = version
        if key not in order:
            order.append(key)
        manifest = json.loads((fetch(full, cache) / "manifest.json").read_text(encoding="utf-8-sig"))
        queue.extend(manifest.get("dependencies", []))
    return [f"{key}-{chosen[key]}" for key in order]


def install_package(full, src, game):
    owner, name, _ = split(full)
    key = f"{owner}-{name}"
    if key == "bbepis-BepInExPack":
        shutil.copytree(src / "BepInExPack", game, dirs_exist_ok=True)
        return
    for entry in src.iterdir():
        if entry.name in ("manifest.json", "README.md", "CHANGELOG.md", "icon.png", "LICENSE", "LICENSE.md"):
            continue
        if entry.is_dir() and entry.name.lower() == "patchers":
            shutil.copytree(entry, game / "BepInEx" / "patchers" / key, dirs_exist_ok=True)
        elif entry.is_dir() and entry.name.lower() == "config":
            shutil.copytree(entry, game / "BepInEx" / "config", dirs_exist_ok=True)
        elif entry.is_dir() and entry.name.lower() == "plugins":
            shutil.copytree(entry, game / "BepInEx" / "plugins" / key, dirs_exist_ok=True)
        elif entry.is_dir() and entry.name.lower() == "bepinex":
            for sub in entry.iterdir():
                dest = {"plugins": "plugins", "patchers": "patchers", "config": "config", "core": "core"}.get(sub.name.lower())
                if dest is None:
                    continue
                target = game / "BepInEx" / dest
                if dest in ("plugins", "patchers"):
                    target = target / key
                shutil.copytree(sub, target, dirs_exist_ok=True)
        elif entry.is_dir():
            shutil.copytree(entry, game / "BepInEx" / "plugins" / key / entry.name, dirs_exist_ok=True)
        else:
            dest = game / "BepInEx" / "plugins" / key
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copy2(entry, dest / entry.name)


def copy_game(game, refresh):
    if (game / "Risk of Rain 2.exe").exists() and not refresh:
        return
    print(f"copy {STEAM_GAME} -> {game}")
    game.mkdir(parents=True, exist_ok=True)
    # /E all subdirectories, never /MIR into the source; the Steam folder is only read.
    subprocess.run(["robocopy", str(STEAM_GAME), str(game), "/E", "/NFL", "/NDL", "/NJH", "/NP",
                    "/XD", "RunReports"], check=False)
    if not (game / "Risk of Rain 2.exe").exists():
        raise SystemExit("copy failed")


def install_newtonsoft(game, cache):
    target = game / "BepInEx" / "core" / "Newtonsoft.Json.dll"
    if (game / "Risk of Rain 2_Data" / "Managed" / "Newtonsoft.Json.dll").exists():
        target.unlink(missing_ok=True)
        return
    nupkg = cache / "Newtonsoft.Json.12.0.3.nupkg"
    if not nupkg.exists():
        request = urllib.request.Request(NEWTONSOFT, headers={"User-Agent": "NightreignBossMashup-reflab/1.0"})
        with urllib.request.urlopen(request, timeout=120) as response:
            nupkg.write_bytes(response.read())
    with zipfile.ZipFile(nupkg) as archive:
        target.write_bytes(archive.read("lib/net45/Newtonsoft.Json.dll"))
    print(f"Newtonsoft.Json 12.0.3 -> {target}")


def build_plugin(game):
    out = REPO / "extracted" / "build" / "reflab_ror2"
    managed = game / "Risk of Rain 2_Data" / "Managed"
    for name, kind, folder in (("RefLabGuard", "patchers", "NightreignMashup-RefLabGuard"),
                               ("RefLab", "plugins", "NightreignMashup-RefLab")):
        project = REPO / "tools" / "reflab" / "ror2" / name / f"{name}.csproj"
        subprocess.run(["dotnet", "build", str(project), "-c", "Release", "-o", str(out / name),
                        f"-p:GameManaged={managed}", f"-p:BepInExCore={game / 'BepInEx' / 'core'}"], check=True)
        dest = game / "BepInEx" / kind / folder
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out / name / f"{name}.dll", dest / f"{name}.dll")
        print(f"{name} -> {dest}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lab", default=r"C:\GameMashups\RoR2RefLab")
    parser.add_argument("--no-inspectors", action="store_true")
    parser.add_argument("--refresh-game", action="store_true", help="re-copy the Steam install (after a game update)")
    parser.add_argument("--plugin-only", action="store_true")
    args = parser.parse_args()
    lab = Path(args.lab)
    game = lab / "game"
    if args.plugin_only:
        build_plugin(game)
        return
    if not STEAM_GAME.exists():
        raise SystemExit(f"RoR2 not found at {STEAM_GAME}")
    copy_game(game, args.refresh_game)
    (game / "steam_appid.txt").write_text(APP_ID)
    cache = lab / "packages"
    cache.mkdir(parents=True, exist_ok=True)
    roots = CORE + ([] if args.no_inspectors else INSPECTORS)
    packages = resolve(roots, cache)
    print("packages:", ", ".join(packages))
    for full in packages:
        install_package(full, cache / full, game)
    install_newtonsoft(game, cache)
    (lab / "profile").mkdir(exist_ok=True)
    (lab / "recordings").mkdir(exist_ok=True)
    (lab / "installed.json").write_text(json.dumps({"packages": packages, "source": str(STEAM_GAME)}, indent=1))
    build_plugin(game)


if __name__ == "__main__":
    sys.exit(main())
