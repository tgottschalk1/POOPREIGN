"""Inventory of 5-digit effect texture ids already used by Nightreign (every native /sfx binder) and by installed
imports (mod/sfx), so new imports allocate ids that collide with nothing.

    tools/.venv/Scripts/python.exe tools/ds3/fx_texture_ids.py [--refresh]

Writes extracted/ds3/fx_texture_ids.json {"native": [...], "mod": [...], "free_ranges": [[lo, hi], ...]}. Nightreign
resolves effect textures only by 5-digit ids (s#####_x.tpf); 6-digit ids render black (sekiro_vfx.py).
"""
import argparse
from pathlib import Path
import re
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).parent))
from ds3_common import OUT, ROOT, nrtool, read_json, write_json  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

CACHE = OUT / "fx_texture_ids.json"
NAME = re.compile(r"s(\d{5})(?:_\w+)?\.tpf$", re.I)


def ids_in(path):
    found = set()
    for e in Binder.from_path(path).entries:
        m = NAME.search(re.split(r"[\\/]", e.name)[-1])
        if m:
            found.add(int(m[1]))
    return found


def scan():
    native = set()
    listing = nrtool("list", r"^/sfx/.*\.ffxbnd\.dcx$")
    tmp = Path(tempfile.mkdtemp(prefix="nrsfx_"))
    try:
        for line in listing.splitlines():
            if not line.startswith("/"):
                continue
            vfs = line.split()[0]
            nrtool("extract", vfs, tmp)
            local = tmp / Path(vfs).name
            native |= ids_in(local)
            local.unlink(missing_ok=True)
            shutil.rmtree(tmp / (Path(vfs).name + ".unpacked"), ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    mod = set()
    for p in sorted((ROOT / "mod/sfx").glob("*.ffxbnd.dcx")):
        mod |= ids_in(p)
    used = native | mod
    free, start = [], None
    for i in range(10000, 100000):
        if i not in used and start is None:
            start = i
        if (i in used or i == 99999) and start is not None:
            end = i - 1 if i in used else i
            if end - start >= 49:
                free.append([start, end])
            start = None
    data = {"native": sorted(native), "mod": sorted(mod), "free_ranges": free}
    write_json(CACHE, data, indent=None)
    return data


def load(refresh=False):
    return scan() if refresh or not CACHE.exists() else read_json(CACHE)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--refresh", action="store_true")
    d = load(p.parse_args().refresh)
    print(f"native {len(d['native'])} ids (max {max(d['native'])}), mod {len(d['mod'])}; free ranges (>=50): "
          f"{[(a, b, b - a + 1) for a, b in d['free_ranges']][:40]}")
