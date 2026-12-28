"""List the items of a Havok 2018 tagfile (INDX/ITEM) with type names; for hknp convex shapes also the items their
hkRelArray members point at. Used to compare game-written and HKLib-written files.

    python hk_items.py <file.hkx> [first item] [count]
"""
import struct
import sys

from soulstruct.utilities.binary import BinaryReader
from soulstruct.havok.tagfile.unpacker import TagFileUnpacker


def sections(b, off, end):
    while off < end:
        size_flags, = struct.unpack_from(">I", b, off)
        size = size_flags & 0x3FFFFFFF
        yield b[off + 4:off + 8].decode(), off + 8, off + size
        off += size


def main(path, first=0, count=60):
    b = open(path, "rb").read()
    u = TagFileUnpacker(); u.unpack(BinaryReader(b), types_only=True)
    names = [t.name if t else None for t in u.hk_type_infos]
    root = next(sections(b, 0, len(b)))
    data_start = None
    items = []
    for tag, s, e in sections(b, root[1], root[2]):
        if tag == "DATA":
            data_start = s
        if tag == "INDX":
            for t2, s2, e2 in sections(b, s, e):
                if t2 == "ITEM":
                    for o in range(s2, e2, 12):
                        info, rel, n = struct.unpack_from("<III", b, o)
                        items.append((info & 0xFFFFFF, info >> 24, rel, n))
    first, count = int(first), int(count)
    for i, (t, fl, rel, n) in enumerate(items[first:first + count], first):
        extra = ""
        nm = names[t] if t < len(names) else t
        if nm in ("hknpCapsuleShape", "hknpConvexPolytopeShape"):
            o = data_start + rel
            refs = [struct.unpack_from("<I", b, o + k)[0] for k in (58, 64, 68, 72)]
            extra = f" relArrays vertices/planes/faces/indices -> items {refs}"
        print(f"{i:5} {nm!s:40} flags {fl:#04x} data+{rel:#07x} n {n}{extra}")
    print(f"{len(items)} items")


if __name__ == "__main__":
    main(*sys.argv[1:4])
