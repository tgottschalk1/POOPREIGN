"""Set up the Valheim reference lab: an isolated, modded copy of the owner's Valheim install.

    tools/.venv/Scripts/python.exe tools/reflab/valheim/setup_vhlab.py [--lab C:/GameMashups/ValheimRefLab] [--plugin-only]

Safety model (docs/REFERENCE_LAB.md): the Steam install is only read (copied); BepInEx, doorstop and the lab plugin live
in the copy, so Valheim launched from Steam stays vanilla. The plugin works at the main menu only (no world or character
is loaded), blocks profile / world saves, and quits when its job is done. Thunderstore packages are pinned.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ror2"))
import setup_reflab as ror2_setup  # noqa: E402  (pinned Thunderstore fetch / install helpers)

STEAM_GAME = Path(os.environ.get("VALHEIM_DIR", r"C:\Program Files (x86)\Steam\steamapps\common\Valheim"))
APP_ID = "892970"
CORE = ["denikson-BepInExPack_Valheim-5.4.2351"]
HERE = Path(__file__).resolve().parent


def install_bepinex(game, cache):
    src = ror2_setup.fetch(CORE[0], cache)
    pack = src / "BepInExPack_Valheim"
    shutil.copytree(pack, game, dirs_exist_ok=True)


def build_plugin(game):
    proj = HERE / "VhRefLab"
    managed = game / "valheim_Data/Managed"
    env = {**os.environ, "VALHEIM_MANAGED": str(managed), "BEPINEX_CORE": str(game / "BepInEx/core")}
    subprocess.run(["dotnet", "build", "-c", "Release", "-o", str(proj / "bin/out")], cwd=proj, env=env, check=True)
    dst = game / "BepInEx/plugins/VhRefLab"
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(proj / "bin/out/VhRefLab.dll", dst / "VhRefLab.dll")


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--lab", default=r"C:\GameMashups\ValheimRefLab")
    a.add_argument("--plugin-only", action="store_true")
    args = a.parse_args()
    lab = Path(args.lab)
    game = lab / "game"
    if not args.plugin_only:
        if not game.exists():
            print(f"copying {STEAM_GAME} -> {game} (read only on the Steam side)")
            shutil.copytree(STEAM_GAME, game)
        (game / "steam_appid.txt").write_text(APP_ID)
        install_bepinex(game, lab / "packages")
        for d in ("jobs", "recordings"):
            (lab / d).mkdir(parents=True, exist_ok=True)
    build_plugin(game)
    print(f"lab ready: {lab}")


if __name__ == "__main__":
    main()
