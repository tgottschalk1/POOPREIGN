"""Shared helpers of the `weapons` stream (docs/DAYBREAK_ADDON_CONTRACT.md)."""
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/weapons"), str(ROOT / "tools/mhw"), str(ROOT / "tools/eldenring"), str(ROOT / "tools")]
from soulstruct.containers import Binder  # noqa: E402

DB = Path("C:/GameMashups/Daybreak/Daybreak 2.1.9 Hotfix-1/mod")
MOD = ROOT / "mod"
OUT = ROOT / "extracted/daybreak/weapons"
WORK = OUT / "work"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"


def fix(raw):
    """Daybreak packs with KRAK level 9, which our Oodle wrapper refuses: patch the header byte."""
    raw = bytearray(raw)
    i = raw.find(b"KRAK", 0, 0x60)
    if i > 0:
        raw[i + 8] = 6
    return bytes(raw)


def original(name):
    """A file of the untouched game (chr/<name>, action/<name> ...), extracted once."""
    import er_weapons
    return er_weapons.Sources().get("NR", "/" + name)


def binder(path):
    return Binder.from_bytes(fix(Path(path).read_bytes()))


def leaf(name):
    return name.replace("\\", "/").rsplit("/", 1)[-1]


def entries(path):
    """{(id, leaf name): bytes}"""
    return {(e.entry_id, leaf(e.name)): bytes(e.data) for e in binder(path).entries}


def tool(*args, exe=TOOL):
    env = {**os.environ, "NR_SMITHBOX_DIR": str(ROOT / "tools/smithbox")}
    r = subprocess.run([str(exe), *map(str, args)], cwd=ROOT, capture_output=True, text=True, env=env)
    if r.returncode:
        raise RuntimeError(f"NrTool {args[0]} failed:\n{(r.stdout + r.stderr)[-3000:]}")
    return r.stdout + r.stderr
