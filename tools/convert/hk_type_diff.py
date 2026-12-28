"""Compare the Havok type definitions stored in Nightreign tagfiles with an HKLib type registry XML.

    python hk_type_diff.py <HavokTypeRegistry20180100.xml> <file.hkx>...

Prints every type whose hash differs and the member differences. Nightreign uses Havok 2018.1 like ELDEN RING but some
FromSoftware types changed; HKLib's registry is ELDEN RING's.
"""
import re
import sys
import xml.etree.ElementTree as ET
from soulstruct.utilities.binary import BinaryReader
from soulstruct.havok.tagfile.unpacker import TagFileUnpacker

reg = {t.get("Name"): t for t in ET.parse(sys.argv[1]).getroot().iter("HavokType")}
seen = set()
for path in sys.argv[2:]:
    u = TagFileUnpacker()
    u.unpack(BinaryReader(open(path, "rb").read()), types_only=True)
    for t in u.hk_type_infos[1:]:
        if t.name in seen or t.hsh is None:
            continue
        seen.add(t.name)
        r = reg.get(t.name)
        if r is None:
            print(f"MISSING {t.name} (size {t.byte_size}, hash {t.hsh})")
            continue
        if int(r.get("Hash") or 0) == t.hsh:
            continue
        rm = {m.get("Name"): (int(m.get("Offset")), int(m.get("Flags"))) for m in r.iter("Member")}
        nm = {m.name: (m.offset, m.flags) for m in t.members}
        print(f"HASH {t.name}: registry {r.get('Hash')} size {r.get('Size')} -> file {t.hsh} size {t.byte_size}")
        for k in nm.keys() - rm.keys():
            print(f"    + {k} @{nm[k][0]} flags {nm[k][1]}")
        for k in rm.keys() - nm.keys():
            print(f"    - {k} @{rm[k][0]}")
        for k in nm.keys() & rm.keys():
            if nm[k] != rm[k]:
                print(f"    ~ {k} {rm[k]} -> {nm[k]}")
