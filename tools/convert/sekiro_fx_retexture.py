"""Renumber the textures of installed imported Sekiro effect binders to 5-digit ids.

    tools/.venv/Scripts/python.exe tools/convert/sekiro_fx_retexture.py [--install]

Nightreign resolves effect textures only in the native 5-digit id space (every native texture id is <= 89877);
the first Sekiro imports used 6-digit ids (850000.. Chained Ogre, 870000 + 2000*ordinal roster), which rendered as
black particles. Ids are remapped exactly as the builders now allocate them (sekiro_vfx.texture_id): roster
90000 + 400*ordinal + index, Chained Ogre 98000 + index. Effects are verified against the game-aware FXR library.
Without --install only stages; installing refuses while Nightreign runs; previous binders are backed up.
"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1"}


def new_id(old):
    if 850000 <= old < 852000:
        return 98000 + old - 850000
    ordinal, index = divmod(old - 870000, 2000)
    if old < 870000 or index >= 400 or ordinal >= 25:
        raise ValueError(f"unexpected imported texture id {old}")
    return 90000 + 400 * ordinal + index


def main(install):
    if install and "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Close Nightreign before patching effect binders")
    work = ROOT / "extracted/sekiro/build" / f"fx-retexture-{datetime.now():%Y%m%d-%H%M%S}"
    backup = ROOT / "backups/sekiro_fx_retexture" / work.name
    for binder in sorted((ROOT / "mod/sfx").glob("sfxbnd_c*.ffxbnd.dcx")):
        listing = subprocess.run([str(TOOL), "inspect", str(binder)], cwd=ROOT, env=ENV, capture_output=True, text=True, check=True).stdout
        old = sorted({int(i) for i in re.findall(r"sfx.tex.s(\d{6})_", listing)})
        if not old:
            continue
        dump = work / binder.name.split(".")[0]
        dump.mkdir(parents=True)
        mapping = {str(i): new_id(i) for i in old}
        (dump / "map.json").write_text(json.dumps(mapping, indent=2))
        out = dump / binder.name
        for args in ([str(TOOL), "fx-retexture", binder, dump / "map.json", out, dump],
                     ["node", ROOT / "tools/convert/sekiro_fx_retexture_check.mjs", dump, dump / "map.json"]):
            result = subprocess.run([str(a) for a in args], cwd=ROOT, env=ENV, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(f"{binder.name}: {(result.stdout + result.stderr)[-1500:]}")
            print(binder.name, result.stdout.strip().splitlines()[-1], flush=True)
        if install:
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(binder, backup / binder.name)
            shutil.copy2(out, binder)
    print(f"installed; backup {backup}" if install else f"staged {work}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install", action="store_true")
    main(p.parse_args().install)
