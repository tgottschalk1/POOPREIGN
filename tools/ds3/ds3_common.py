"""Shared paths and helpers for the DARK SOULS III import (tools/ds3, DS3_IMPORT_PROGRESS.md).

The source is the owner's Steam install (read-only). DS3 keeps almost everything in encrypted BDT archives; NrTool
`game-extract DS3` reads them (Andre VFS) and `ds3-gameparam` decrypts the regulation (Data0.bdt). Sound banks
(fdp_*.fsb) are loose in Game/sound. Everything copied goes to ignored extracted/ds3/:

    extracted/ds3/game/       loose mirror in the DS3 layout (map/, script/, msg/, param/gameparam/, mtd/, sfx/, chr/)
    extracted/ds3/params/     source-param-export JSON (DS3 paramdefs)
    extracted/ds3/src/<chr>/  per character: files/, export/ (skeleton + clips), tae.json, ai/, nr_animations/
    extracted/ds3/build/      staged packages

The Bloodborne tools (tools/bloodborne) were built and fixture-tested on these same DS3 formats: FLVER2 0x2001x,
hk_2014 packfiles (PC layout), TAE3, Lua 5.0 AI, FMOD Ex RIFF banks. This package points them at the real DS3 data.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
TOOL = Path(os.environ.get("NRTOOL_PATH", str(ROOT / "tools/NrTool/bin/out/NrTool.exe")))
DS3 = Path(os.environ.get("DS3_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS III/Game"))
OUT = ROOT / "extracted/ds3"
MIRROR = OUT / "game"
PARAMS = OUT / "params"
SRC = OUT / "src"
ROSTER = ROOT / "data/ds3_roster.json"
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1", "PYTHONIOENCODING": "utf-8"}
DST_BLOCK = (6300, 6399)
# Attack / bullet rows: DS3_ATK_BASE + source id (Sekiro / RoR2 600000000, Bloodborne 720000000, HK 684217000).
# DS3 AtkParam_Npc / Bullet ids stay below 1e8, so 1100000000..1199999999 is DS3's alone (param-check verifies).
DS3_ATK_BASE = 1100000000


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data, indent=1):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=indent, ensure_ascii=False) + "\n", encoding="utf-8")


def roster():
    return read_json(ROSTER)


def model(key):
    for m in roster()["models"]:
        if m["key"] == key:
            return m
    raise KeyError(f"{key} is not in data/ds3_roster.json")


def nrtool(*args, log=None, check=True, cwd=ROOT):
    if not TOOL.exists():
        raise FileNotFoundError(f"{TOOL} missing: dotnet build -c Release -o bin/out in tools/NrTool")
    result = subprocess.run([str(TOOL), *map(str, args)], cwd=cwd, env=ENV, capture_output=True, encoding="utf-8", errors="replace")
    if log:
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        Path(log).write_text(f"$ NrTool {' '.join(map(str, args))}\n{result.stdout}\n{result.stderr}", encoding="utf-8")
    if check and result.returncode != 0:
        tail = (result.stderr or result.stdout).strip().splitlines()[-4:]
        raise RuntimeError(f"NrTool {args[0]} failed: {' | '.join(tail)}")
    return result.stdout


def listing(pattern):
    """Archive paths matching a regex."""
    out = nrtool("game-list", "DS3", DS3, pattern)
    return [line.split()[0] for line in out.splitlines() if line.startswith("/")]


def fetch(vfs, force=False):
    """Copy one archive file into the mirror (same relative path); returns the local path."""
    target = MIRROR / vfs.lstrip("/")
    if target.exists() and not force:
        return target
    loose = DS3 / vfs.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    if loose.is_file():  # DS3 ships its sound banks loose
        target.write_bytes(loose.read_bytes())
    else:
        nrtool("game-extract", "DS3", DS3, vfs, target.parent)
    return target


def game_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq nightreign.exe"], check=True,
                         capture_output=True, encoding="utf-8", errors="replace").stdout
    return re.search(r"^nightreign\.exe", out, re.I | re.M) is not None
