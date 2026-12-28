"""Shells of the MHW hunter weapons (Gunlance shelling, Charge Blade phials ...): which motion fires which shell at which
frame, and each hit volume's size and motion value (hm/wp/wpNN/shell/collision/object.col).

    tools/.venv/Scripts/python.exe tools/weapons/mhw_shells.py wp07
"""
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/weapons"), str(ROOT / "tools/mhw")]
import mhw_col  # noqa: E402
import mhw_hunter_col  # noqa: E402
import mhw_timl_events  # noqa: E402
from mhw_melee_hits import timelines  # noqa: E402

MAGIC = mhw_col.MAGIC


def volumes(wp):
    """[{name, id, radius_m, mv}] of the weapon's shells."""
    d = (mhw_hunter_col.FILES / wp / "shell/collision/object.col").read_bytes()
    count, clnd, o, out = struct.unpack_from("<I", d, 8)[0], d.find(MAGIC + b"CLND"), 24, []
    radii = []
    for m in re.finditer(re.escape(MAGIC + b"CLGM"), d):
        n = struct.unpack_from("<I", d, m.start() + 12)[0]
        radii.append([round(struct.unpack_from("<f", d, m.start() + 18 + 72 * i)[0] / 100, 2) for i in range(n)])
    a = d.find(MAGIC + b"ATK\0")
    mvs = []
    if a >= 0:
        for k in range(struct.unpack_from("<I", d, a + 12)[0]):
            off = a + 28 + k * mhw_hunter_col.ATK_SIZE
            mvs.append(round(struct.unpack_from("<f", d, off)[0], 2) if off + 4 <= len(d) else None)
    for _ in range(count):
        if o >= clnd - 4:
            break
        e = d.index(b"\0", o)
        name = d[o:e].decode("utf8", "replace")
        block, attack, _ = struct.unpack_from("<Iii", d, e + 1)
        gid = struct.unpack_from("<I", d, e + 16)[0]
        o = e + 20
        out.append({"id": gid, "name": name, "radius_m": radii[block] if block < len(radii) else [],
                    "mv": mvs[attack] if 0 <= attack < len(mvs) else None})
    return out


def shots(wp):
    """{motion: [(frame, shell index)]}"""
    data, motions = timelines(wp)
    items = motions.items() if isinstance(motions, dict) else enumerate(motions)
    out = {}
    for i, mo in items:
        if mo is None or not mo.timl_offset:
            continue
        ev = mhw_timl_events.events(data, mo).get(mhw_col.SHELL_TYPE)
        s = sorted({(float(f), v) for f, k, v in (ev or {}).get("fired", []) if k is not None})
        if s:
            out[i] = s
    return out


if __name__ == "__main__":
    for wp in sys.argv[1:]:
        print("==", wp)
        for v in volumes(wp):
            print("  ", v)
        for m, s in shots(wp).items():
            print("   motion", m, s)
        lst = next((mhw_hunter_col.FILES / wp / "shell").glob("*.shll")).read_bytes()
        print("   list", [x.decode() for x in re.findall(rb"[\w\\/]{8,}", lst)])
