"""MONSTER HUNTER: WORLD XFS reader (own implementation; format: .fsm action graphs and other MT Framework XFS files).

Layout (as documented by the MHW modding community, e.g. Strackeror's MHW-Fsm notes; no code taken):
  0x00 "XFS\\0", u16 version, u16 type, u64 object count
  0x10 u32 class count, u32 definition block size; the block (from 0x18) starts with one u64 offset per class
       (relative to the block) -> {u64 hash, u64 member count, members of 0x50 bytes: u64 name offset (relative to the
       block), u8 type, u8 attr, u8 size, 69 bytes}
  then the root object. An object = u16 class id (index * 2 | flag), u16 serial; if the class index is valid: u64 size
  (including itself) and, per member in definition order, u32 count + count values of the member's type.
Value types: 1 / 2 object, 3 bool, 4 u8, 5 u16, 6 u32, 7 u64, 8-11 s8..s64, 12 f32, 13 f64, 14 utf8 string, 15 rgba,
16 u64 pointer, 20 / 21 / 22 four floats (vector3 padded, vector4, quaternion).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_xfs.py <file.fsm> [out.json]
"""
import json
from pathlib import Path
import struct
import sys

SCALAR = {3: "<B", 4: "<B", 5: "<H", 6: "<I", 7: "<Q", 8: "<b", 9: "<h", 10: "<i", 11: "<q", 12: "<f", 13: "<d", 16: "<Q"}


class Reader:
    def __init__(self, data):
        self.d = data
        self.o = 0

    def u(self, fmt):
        v = struct.unpack_from(fmt, self.d, self.o)
        self.o += struct.calcsize(fmt)
        return v[0] if len(v) == 1 else v

    def cstr(self, at=None):
        start = self.o if at is None else at
        end = self.d.index(b"\0", start)
        if at is None:
            self.o = end + 1
        return self.d[start:end].decode("utf8", "ignore")


def read(path):
    r = Reader(Path(path).read_bytes())
    sig, version, kind, count = r.u("<4sHHQ")
    if sig != b"XFS\0":
        raise ValueError(f"{path}: not XFS")
    ncls, size = r.u("<II")
    block = r.o
    classes = []
    for k in range(ncls):
        off = struct.unpack_from("<Q", r.d, block + 8 * k)[0]
        p = block + off
        h, nm = struct.unpack_from("<QQ", r.d, p)
        members = []
        for m in range(nm):
            q = p + 16 + 0x50 * m
            name_off, typ, attr, sz = struct.unpack_from("<QBBB", r.d, q)
            members.append((r.cstr(block + name_off), typ, attr, sz))
        classes.append({"hash": h, "members": members})
    r.o = block + size

    def obj():
        cid, serial = r.u("<HH")
        idx = cid // 2
        if idx >= len(classes):
            return None
        start = r.o
        osize = r.u("<Q")
        out = {"_class": idx}
        for name, typ, attr, sz in classes[idx]["members"]:
            n = r.u("<I")
            vals = []
            for _ in range(n):
                if typ in (1, 2):
                    vals.append(obj())
                elif typ in SCALAR:
                    vals.append(r.u(SCALAR[typ]))
                elif typ == 14:
                    vals.append(r.cstr())
                elif typ == 15:
                    vals.append(list(r.u("<4B")))
                elif typ in (20, 21, 22):
                    vals.append(list(r.u("<4f")))
                elif typ == 0:
                    pass
                else:
                    raise ValueError(f"type {typ} at {r.o:#x} ({name})")
            out[name] = vals[0] if n == 1 else vals
        r.o = start + osize - 0  # size counts from the size field
        return out

    root = obj()
    return {"version": version, "type": kind, "objects": count, "classes": classes, "root": root}


if __name__ == "__main__":
    doc = read(sys.argv[1])
    out = sys.argv[2] if len(sys.argv) > 2 else sys.argv[1] + ".json"
    Path(out).write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    print(len(doc["classes"]), "classes ->", out)
