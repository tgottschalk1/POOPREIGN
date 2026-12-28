"""Prepare the base build capsule corrections from matching RoR2 hurt bones. Run from repo root.
--stage also fixes Havok arrays and publishes checked archives (requires Soulstruct).
"""
import argparse
import json
import math
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from audit_hurtboxes import boxes, ROOT

DB = ROOT / "extracted/streams"
OUT = DB / "ror2"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
KEYS = ("vagrant", "beetlequeen", "clayboss", "titan", "voidjailer", "parent", "claybruiser")


def load(path):
    return json.loads(path.read_bytes())


def correct(data, source):
    groups = defaultdict(list)
    for box in source:
        groups[box["bone"].lower()].append(sorted(box["size"])[1] / 2)
    changes = {}
    before = after = 0
    for body in data["bodies"]:
        name = body["name"].removeprefix("Ragdoll_").lower()
        radii = groups.get(name)
        if not radii:
            continue
        old = body["radius"]
        def misses(radius):
            return sum(not .6 < radius / r < 1.6 for r in radii)
        before += misses(old)
        # A shared capsule (Queen head) minimizes worst multiplicative error.
        new = math.sqrt(min(radii) * max(radii))
        if misses(new) < misses(old):
            changes[name] = [old, new]
            body["radius"] = new
        after += misses(body["radius"])
    return before, after, changes


def nr(*args):
    subprocess.run([TOOL, *args], check=True, stdout=subprocess.DEVNULL)


def prepare(key, cfg, remap):
    dst = cfg["dst"]
    model = remap.get(dst, dst)
    name = model + ".chrbnd.dcx"
    base = DB / "chr/files" if model != dst else ROOT / "mod"
    original = base / "chr" / name
    work = OUT / "work/hurtboxes" / key
    work.mkdir(parents=True, exist_ok=True)
    src = sorted((ROOT / "extracted/ror2/build").glob(dst + "-*/ragdoll_source.json"))[-1]
    donor = src.parent / "donor/c4600.chrbnd.dcx.unpacked/c4600.hkx"
    nr("binder-get", original, "300", work / "original.hkx")
    if (work / "original.hkx").read_bytes() != (src.parent / "physics_fixed.hkx").read_bytes():
        raise ValueError(f"{key} archive differs from fitted physics")
    data = load(src)
    source = boxes(key, cfg)
    before, after, changes = correct(data, source)
    print(key, model, before, "->", after, changes, flush=True)
    out = work / "ragdoll_source.json"
    out.write_text(json.dumps(data, indent=1), encoding="utf8")
    if correct(load(out), source) != (after, after, {}):
        raise ValueError("radius correction is not stable")
    nr("nr-ragdoll", donor, out, src.parent / "skeleton.hkx", work / "physics.hkx")
    # A remapped archive already has a stream owner. Never emit duplicate paths.
    target = (DB / "chr" if model != dst else OUT) / "files/chr" / name
    return original, target, work, donor


def pack(original, target, work, donor):
    sys.path.insert(0, str(ROOT / "tools/streams"))
    from chr_common import open_binder
    from binder_layout import aligned_bytes, require_alignment
    from soulstruct.dcx import DCXType
    fixed = work / "physics_fixed.hkx"
    subprocess.run([sys.executable, ROOT / "tools/convert/hk_fix_relarrays.py",
                    work / "physics.hkx", fixed, donor], check=True)
    binder = open_binder(original)
    if binder.dcx_type == DCXType.Null:
        binder.dcx_type = DCXType.DCX_DFLT_11000_44_9
    expected = {e.entry_id: bytes(e) for e in binder.entries}
    if expected[300] != (work / "original.hkx").read_bytes():
        raise ValueError("archive changed during build")
    expected[300] = fixed.read_bytes()
    expected[500] = (work / "physics.hkxpwv").read_bytes()
    for entry in binder.entries:
        if entry.entry_id in (300, 500):
            entry.set_uncompressed_data(expected[entry.entry_id])
    raw = aligned_bytes(binder)
    require_alignment(raw)
    candidate = work / target.name
    candidate.write_bytes(raw)
    if {e.entry_id: bytes(e) for e in open_binder(candidate).entries} != expected:
        raise ValueError("binder round trip mismatch")
    return candidate, target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", action="store_true")
    args = parser.parse_args()
    roster = load(ROOT / "data/ror2_roster.json")["models"]
    models = load(DB / "chr/remap.json")["models"]
    jobs = [prepare(key, roster[key], models) for key in KEYS]
    if args.stage:
        outputs = [pack(*job) for job in jobs]
        for candidate, target in outputs:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                backup = candidate.parent / ("backup-" + target.name)
                if backup.exists():
                    raise FileExistsError(backup)
                shutil.copy2(target, backup)
        for candidate, target in outputs:
            temp = candidate.parent / ("ready-" + target.name)
            shutil.copy2(candidate, temp)
            temp.replace(target)
