"""Shared paths and helpers for the DARK SOULS II (Scholar of the First Sin) import (tools/ds2, IMPORT_PROGRESS.md).

The source is the owner's Steam install (read-only). DS2 keeps its files in encrypted BDT archives (GameDataEbl etc.);
NrTool `game-extract DS2S` reads them (Andre VFS). Params come from Game/enc_regulation.bnd.dcx (`NrTool ds2-regulation`
then `ds2-param-json`). Everything copied goes to ignored extracted/ds2/:

    extracted/ds2/identify/all_files.txt   archive listing (NrTool game-list DS2S <game> .)
    extracted/ds2/game/                    loose mirror in the archive layout (model/, morpheme4/, timeact/, ezstate/, sound/)
    extracted/ds2/params_raw/, params/     decrypted .param files, JSON rows (DS2S paramdefs)
    extracted/ds2/src/<chr>/               per character: files/, textures/, export/ (skeleton + clips), tae.json
"""
import json
from functools import lru_cache
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
TOOL = Path(os.environ.get("NRTOOL_PATH", str(ROOT / "tools/NrTool/bin/out/NrTool.exe")))
DS2 = Path(os.environ.get("DS2_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/Dark Souls II Scholar of the First Sin/Game"))
OUT = ROOT / "extracted/ds2"
MIRROR = OUT / "game"
PARAMS = OUT / "params"
SRC = OUT / "src"
LISTING = OUT / "identify/all_files.txt"
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1", "PYTHONIOENCODING": "utf-8"}
DST_BLOCK = (6400, 6499)
# The SHARED player archives that carry the DS2 paired-grab victim families. Every wired grab's ThrowParam row names
# a c0000 clip family (defAnimId 78000-78399) plus the receiver graph states, so a model with grabs is only playable
# once tools/ds2/build_ds2_grabs.py has installed these three - the per-model gates never see them.
GRAB_RECEIVER_ARCHIVES = ("c0000.anibnd.dcx", "c0000.behbnd.dcx", "c0000_a00_hi.anibnd.dcx")
# DS2-owned caches for the shared player prerequisites (they used to be read from a Sekiro-Ogre workspace path that
# no fresh checkout has). Both stay under the ignored extracted/ tree; no source asset is ever committed.
NATIVE_PLAYER = OUT / "native_player"          # skeleton.json: the native player rig (NrTool skeleton-export)
PLAYER_BASE = OUT / "player_base"              # vanilla c0000 archives, extracted from the owner's own NR install


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data, indent=1):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=indent, ensure_ascii=False) + "\n", encoding="utf-8")


def nrtool(*args, log=None, check=True, cwd=ROOT):
    if not TOOL.exists():
        raise FileNotFoundError(f"{TOOL} missing: dotnet build -c Release -o bin/out in tools/NrTool")
    result = subprocess.run([str(TOOL), *map(str, args)], cwd=cwd, env=ENV, capture_output=True, encoding="utf-8", errors="replace")
    if log:
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        Path(log).write_text(result.stdout + result.stderr, encoding="utf-8")
    if check and result.returncode:
        raise RuntimeError(f"NrTool {args[0]} failed:\n{(result.stdout + result.stderr)[-2000:]}")
    return result


def listing(pattern):
    """Archive paths matching a regex (from the cached game listing)."""
    if not LISTING.exists():
        LISTING.parent.mkdir(parents=True, exist_ok=True)
        LISTING.write_text(nrtool("game-list", "DS2S", DS2, ".").stdout, encoding="utf-8")
    rx = re.compile(pattern, re.I)
    return [line.split()[0] for line in LISTING.read_text(encoding="utf-8").splitlines()
            if line.startswith("/") and rx.search(line.split()[0])]


def fetch(vfs):
    """One archive file into the mirror (cached)."""
    target = MIRROR / vfs.lstrip("/")
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        nrtool("game-extract", "DS2S", DS2, vfs, target.parent)
    return target


@lru_cache(maxsize=None)
def params(name):
    """{row id: fields} of one exported DS2 param (extracted/ds2/params/<name>.json)."""
    path = PARAMS / f"{name}.json"
    if not path.exists():
        raw = OUT / "params_raw"
        if not raw.exists():
            nrtool("ds2-regulation", DS2 / "enc_regulation.bnd.dcx", raw)
        nrtool("ds2-param-json", raw, PARAMS, cwd=ROOT / "tools/smithbox")
    return {r["id"]: r["fields"] for r in read_json(path)["rows"]}
