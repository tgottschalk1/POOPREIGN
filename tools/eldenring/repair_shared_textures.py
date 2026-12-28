"""Give ER models that borrow another model's textures their own texture bundles.

ELDEN RING ships some actors without a texbnd (Rennala's combat phase c2031 uses c2030's textures);
the original arena always has the owner loaded too. A Nightreign spawn of the borrowing model alone
loads nothing, so its materials render without textures. The owner is proven from the borrower's
FLVER material/texture names; the bundle is copied byte-for-byte except the binder entry names, which
take the borrower's model id. Run only while Nightreign is closed.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from binder_layout import aligned_bytes, require_alignment
from install_bosslab import closed
from repair_binder_layout import atomic
from repair_params import ROOT, OUT, WORK, read, write
from soulstruct.containers import Binder


def owner(flver, source_models):
    names = Counter(re.findall(r"c(\d{4})", flver.decode("utf-16-le", errors="ignore")))
    candidates = [("c" + n, k) for n, k in names.most_common() if "c" + n in source_models]
    if not candidates or candidates[0][1] < 5:
        raise ValueError("Texture owner is not evident from the FLVER")
    return candidates[0][0]


def plan():
    models = read(OUT / "model_map.json")
    planned = {}
    for source, model in models.items():
        if (ROOT / f"mod/chr/{model}_h.texbnd.dcx").exists():
            continue
        if (ROOT / f"extracted/eldenring/source/files/chr/{source}_h.texbnd.dcx").exists():
            raise ValueError(f"{source} has its own source textures; reinstall them instead")
        binder = Binder.from_path(ROOT / f"mod/chr/{model}.chrbnd.dcx")
        flver = next(e for e in binder.entries if e.path.lower().endswith(".flver")).get_uncompressed_data()
        source_owner = owner(flver, models)
        if source_owner == source:
            print(f"{source} names only its own textures and ships none; not a borrower (left unchanged)")
            continue
        for suffix in ("_h", "_l"):
            donor = ROOT / f"mod/chr/{models[source_owner]}{suffix}.texbnd.dcx"
            if not donor.exists():
                continue
            texbnd = Binder.from_path(donor)
            for entry in texbnd.entries:
                entry.path = entry.path.replace(models[source_owner], model)
            data = aligned_bytes(texbnd)
            require_alignment(data)
            planned[f"mod/chr/{model}{suffix}.texbnd.dcx"] = dict(data=data, borrower=source, owner=source_owner,
                                                                  donor=donor.relative_to(ROOT).as_posix())
    return planned


def main(install=False):
    closed()
    planned = plan()
    for relative, item in planned.items():
        print(f"{relative}: textures of {item['owner']} for {item['borrower']} ({len(item['data'])} bytes)")
    if not install:
        return
    receipt = dict(files={}, runtime_visual_verification=False)
    partial = read(OUT / "installed_partial.json")
    for relative, item in planned.items():
        closed()
        target = ROOT / relative
        if target.exists():
            raise RuntimeError("Unexpected existing texture bundle: " + relative)
        atomic(target, item["data"])
        digest = hashlib.sha256(item["data"]).hexdigest()
        partial["files"][relative] = digest
        receipt["files"][relative] = dict(sha256=digest, **{k: v for k, v in item.items() if k != "data"})
    write(OUT / "installed_partial.json", partial)
    write(WORK / "shared_texture_repair.json", receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    main(parser.parse_args().install)
