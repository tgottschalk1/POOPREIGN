"""Effect binder (sfxbnd_*.ffxbnd.dcx) entry ids: Nightreign reads each file type from its own id range.

Native layout (NR sfxbnd_commoneffects, 2026-11-28): fxr 0-99999, tpf 100000+, flver 200000+, anibnd 300000+,
ffxreslist 400000+ (fxr i <-> reslist 400000 + i). Entries appended with "max id + 1" (the ER boss import did that to
the common bank: 6,148 entries at 405138-411285) land in the ffxreslist range and are never read as effects - the
cause of "ER-only common effects never reach the screen" (tools/eldenring/build_effect_banks.py docstring).

normalize(binder) moves every entry outside its type's range into it (keeping in-range ids); append() adds entries
correctly. Write with tools/eldenring/binder_layout.aligned_bytes (16-byte payload alignment).
"""
from pathlib import PureWindowsPath
import re

BASE = {"fxr": 0, "tpf": 100000, "flver": 200000, "anibnd": 300000, "ffxreslist": 400000}
SPAN = 100000


def kind(name):
    return PureWindowsPath(name).suffix.lower().lstrip(".")


def fxr_number(name):
    m = re.match(r"f0*(\d+)\.(fxr|ffxreslist)$", PureWindowsPath(name).name.lower())
    return int(m[1]) if m else None


def in_range(entry):
    k = kind(entry.name)
    return k not in BASE or BASE[k] <= entry.entry_id < BASE[k] + SPAN


def _assign(binder, entries):
    moving = {id(e) for e in entries}
    used = {e.entry_id for e in binder.entries if id(e) not in moving}
    next_free = {k: max([i for i in used if b <= i < b + SPAN], default=b - 1) + 1 for k, b in BASE.items()}
    fxr_ids = {fxr_number(x.name): x.entry_id for x in binder.entries if id(x) not in moving and kind(x.name) == "fxr"}
    for e in sorted(entries, key=lambda e: kind(e.name) != "fxr"):  # fxr first: reslists pair with them
        k = kind(e.name)
        if k not in BASE:
            continue
        if k == "ffxreslist":
            pair = fxr_ids.get(fxr_number(e.name))
            want = BASE[k] + pair if pair is not None and BASE[k] + pair not in used else None
            if want is not None:
                e.entry_id = want
                used.add(want)
                continue
        while next_free[k] in used:
            next_free[k] += 1
        if next_free[k] >= BASE[k] + SPAN:
            raise ValueError(f"effect binder {k} id range is full")
        e.entry_id = next_free[k]
        used.add(e.entry_id)
        if k == "fxr":
            fxr_ids[fxr_number(e.name)] = e.entry_id


def normalize(binder):
    """Move misplaced entries into their type's id range, then put every reslist at 400000 + its fxr's id (the
    native pairing); returns how many entries changed id."""
    before = {id(e): e.entry_id for e in binder.entries}
    _assign(binder, [e for e in binder.entries if not in_range(e)])
    fxr = {fxr_number(e.name): e.entry_id for e in binder.entries if kind(e.name) == "fxr"}
    unpaired = [e for e in binder.entries if kind(e.name) == "ffxreslist"
                and fxr_number(e.name) in fxr and e.entry_id != BASE["ffxreslist"] + fxr[fxr_number(e.name)]]
    for e in unpaired:
        e.entry_id = -1 - id(e) % 1000000  # free their ids first, then pair
    _assign(binder, unpaired)
    binder.entries.sort(key=lambda e: e.entry_id)
    return sum(1 for e in binder.entries if before[id(e)] != e.entry_id)


def append(binder, entries):
    binder.entries.extend(entries)
    _assign(binder, entries)
    binder.entries.sort(key=lambda e: e.entry_id)
