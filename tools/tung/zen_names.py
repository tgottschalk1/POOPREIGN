"""Name map and imported package names of a UE5 zen package (no property mappings needed).

    tools/.venv/Scripts/python.exe tools/tung/zen_names.py <package.uasset>...
"""
import struct
import sys


def name_batch(b, o):
    n = struct.unpack_from("<I", b, o)[0]
    o += 4
    if n == 0:
        return [], o
    nbytes, _hv = struct.unpack_from("<IQ", b, o)
    o += 12 + 8 * n
    heads = [struct.unpack_from(">H", b, o + 2 * i)[0] for i in range(n)]
    o += 2 * n
    out = []
    for h in heads:
        wide, ln = bool(h & 0x8000), h & 0x7FFF
        if wide:
            o += o & 1
            out.append(b[o:o + 2 * ln].decode("utf-16-le", "replace"))
            o += 2 * ln
        else:
            out.append(b[o:o + ln].decode("latin-1"))
            o += ln
    return out, o


def summary(b):
    has_ver, header_size, _ni, _nn, flags, cooked = struct.unpack_from("<6I", b, 0)
    offs = struct.unpack_from("<9i", b, 24)  # 5.5+: + cell import / export maps
    o = 60
    if has_ver:
        raise ValueError("versioned zen package")
    names, _ = name_batch(b, o)
    pkgs, _ = name_batch(b, offs[6]) if offs[6] < header_size else ([], 0)
    return {"flags": flags, "header": header_size, "names": names, "imports": pkgs}


if __name__ == "__main__":
    for p in sys.argv[1:]:
        s = summary(open(p, "rb").read())
        print(f"== {p} ({len(s['names'])} names)")
        print("  imports:", ", ".join(s["imports"]))
        print("  names:", " | ".join(s["names"]))
