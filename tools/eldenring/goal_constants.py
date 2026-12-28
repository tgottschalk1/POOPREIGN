"""Provide private original goal constants without replacing shared NR AI."""
from functools import lru_cache
import json
from pathlib import Path
import re

from archive import Archive
from lua_chunk import parse, globals_used, inject_constants
from soulstruct.containers import Binder

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def source_constants():
    folder = ROOT / "extracted/eldenring/source/files"
    values = {}
    archive = None
    for name in ("aicommon", "aicommon_dlc01", "aicommon_dlc02"):
        relative = "script/" + name + ".luabnd.dcx"
        path = folder / relative
        if not path.exists():
            if archive is None:
                archive = Archive("C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING/Game",
                                  "eldenring.exe", ROOT / "extracted/eldenring/archives")
            archive.extract("/" + relative, folder)
        for entry in Binder.from_path(path).entries:
            if entry.name.endswith(".lua"):
                values.update(globals_used(parse(entry.get_uncompressed_data()))["constants"])
    # Original Hoarah Loux registers its after-attack goal under 472100's
    # constant but later refers to 472101's spelling. Both denote that same
    # original 472101 goal; supply the missing alias in the private bundle.
    values["GOAL_GodFrey472101_AfterAttackAct"] = values["GOAL_GodFrey472100_AfterAttackAct"]
    return values


def add(raw, original, names, numbers):
    source = source_constants()
    referenced = globals_used(parse(original))["reads"]
    values = {}
    for name in referenced:
        if not name.startswith("GOAL_") or name.startswith("GOAL_COMMON_"):
            continue
        relocated = re.sub(r"(?<!\d)\d+(?!\d)", lambda m: str(names.get(int(m[0]), m[0])), name)
        if relocated == name and name in source:
            continue
        if name not in source:
            raise ValueError("Original custom goal has no definition: " + name)
        values[relocated] = numbers.get(int(source[name]), source[name])
    return inject_constants(raw, values)


def after_map():
    return {int(k): v for k, v in json.loads((ROOT / "content/eldenring/runtime_ids.json").read_text())["after_attack_goals"].items()}
