"""Make an HKLib-written Havok 2018 tagfile loadable by the game: put every object's hkRelArray data directly after
the object in DATA, the way Havok's own writer does.

    python hk_fix_relarrays.py <in.hkx> <out.hkx> [reference game .hkx]

Why: hkRelArray members (hknp convex shapes: vertices, planes, faces, indices) are stored in memory as a 16-bit offset
relative to the member, so the loader needs the array data in the same block right behind the object. HKLib writes
the arrays as separate items wherever its queue puts them -> Nightreign crashes on the first shape it touches
(nightreign.exe +0x1A11B59, verified 2026-10-04 with the Troll's own ragdoll round-tripped through HKLib).

HKLib also leaves hkRelArray fields out of the PTCH table (the list of fields the loader converts from item indices):
the game's own files list them per hkRelArray type; without them the loader keeps the raw item index as the array
count (verified: count 133 = the item index, offset 0). They are added here.

With a reference file (a game file using the same classes, e.g. the donor's own ragdoll) the TYPE section is replaced
by the game's: HKLib's type section comes from ELDEN RING's registry and lacks attribute bits (alignment flags such as
hkpConstraintAtom 0xF010) and template hashes (hkRelArray) that Nightreign's loader relies on - with HKLib's types the
Troll's own ragdoll still crashed (+0x182AC83, +0x181B9E0). Type indices in ITEM and PTCH are remapped by type identity
(name + template arguments); member layouts are identical, so DATA is unchanged.

Only the order of DATA changes: items keep their indices (pointers in DATA are item indices); ITEM offsets and the
PTCH table (DATA offsets of pointer fields) are remapped.
"""
import bisect
import struct
import sys

from soulstruct.utilities.binary import BinaryReader
from soulstruct.havok.tagfile.unpacker import TagFileUnpacker


def read_sections(b, off, end):
    out = []
    while off < end:
        head, = struct.unpack_from(">I", b, off)
        size = head & 0x3FFFFFFF
        out.append({"tag": b[off + 4:off + 8].decode(), "flags": head & 0xC0000000, "start": off + 8, "end": off + size})
        off += size
    return out


def pack_section(tag, flags, body):
    return struct.pack(">I", flags | (len(body) + 8)) + tag.encode() + body


def relarray_members(types):
    """type index -> list of (member offset, member type index) whose type is hkRelArray (own + inherited)."""
    def members(t):
        out = []
        while t is not None:
            for m in t.members:
                mt = types[m.type_index] if m.type_index < len(types) else None
                if mt is not None and mt.name == "hkRelArray":
                    out.append((m.offset, m.type_index))
            t = t.parent_type_info
        return sorted(out)
    return {i: members(t) for i, t in enumerate(types) if t is not None}


def type_keys(types):
    memo = {}
    def key(i):
        if i in memo:
            return memo[i]
        memo[i] = "<recursion>"
        t = types[i]
        args = []
        for tp in t.templates:
            v = tp.value
            args.append(f"{tp.name}={key(v) if tp.name.startswith('t') and isinstance(v, int) and 0 < v < len(types) else v}")
        memo[i] = f"{t.name}<{','.join(args)}>"
        return memo[i]
    return {i: key(i) for i in range(1, len(types)) if types[i] is not None}


def main(src, dst, reference=None):
    b = open(src, "rb").read()
    u = TagFileUnpacker()
    u.unpack(BinaryReader(b), types_only=True)
    types = u.hk_type_infos
    rel_members = relarray_members(types)

    root = read_sections(b, 0, len(b))[0]
    subs = read_sections(b, root["start"], root["end"])
    data = next(s for s in subs if s["tag"] == "DATA")
    indx = next(s for s in subs if s["tag"] == "INDX")
    isubs = read_sections(b, indx["start"], indx["end"])
    item_sec = next(s for s in isubs if s["tag"] == "ITEM")
    ptch_sec = next(s for s in isubs if s["tag"] == "PTCH")
    dbytes = b[data["start"]:data["end"]]

    items = []
    for o in range(item_sec["start"], item_sec["end"], 12):
        items.append(list(struct.unpack_from("<III", b, o)))  # info, offset, count
    # byte range of each item = up to the next item's start (items are packed in offset order)
    real = [i for i, it in enumerate(items) if it[0] != 0]
    order = sorted(real, key=lambda i: items[i][1])
    starts = [items[i][1] for i in order]
    end_of = {}
    for k, i in enumerate(order):
        end_of[i] = starts[k + 1] if k + 1 < len(order) else len(dbytes)

    # owners -> their relArray items (read the item index stored in each relArray member)
    follows = {}
    moved = set()
    rel_fields = []  # (owner item, offset inside the item, hkRelArray type index) -> PTCH entries
    for i in real:
        offs = rel_members.get(items[i][0] & 0xFFFFFF, [])
        if not offs:
            continue
        stride = types[items[i][0] & 0xFFFFFF].byte_size
        kids = []
        for e in range(items[i][2]):
            base = items[i][1] + e * stride
            for mo, mtype in offs:
                ref, = struct.unpack_from("<I", dbytes, base + mo)
                if ref:
                    rel_fields.append((i, e * stride + mo, mtype))
                if ref and ref not in moved:
                    kids.append(ref)
                    moved.add(ref)
        follows[i] = kids

    new = bytearray()
    new_start = {}

    def emit(i, align=None):
        old = items[i][1]
        if align is None:
            align = 16 if old % 16 == 0 else (8 if old % 8 == 0 else (4 if old % 4 == 0 else 1))
        while len(new) % align:
            new.append(0)
        new_start[i] = len(new)
        new.extend(dbytes[old:end_of[i]])

    # anything before the first item (header padding) stays
    new.extend(dbytes[:starts[0]] if starts else b"")
    for i in order:
        if i in moved:
            continue
        emit(i)
        for k in follows.get(i, []):
            emit(k, 16)  # Havok's own files 16-align every array behind the object

    def remap(old_off):
        k = bisect.bisect_right(starts, old_off) - 1
        i = order[k]
        return new_start[i] + (old_off - items[i][1])

    item_body = bytearray()
    for idx, it in enumerate(items):
        info, off, n = it
        item_body += struct.pack("<III", info, new_start[idx] if info != 0 else off, n)
    patches = {}
    p = ptch_sec["start"]
    while p < ptch_sec["end"]:
        t, n = struct.unpack_from("<II", b, p)
        offs = struct.unpack_from(f"<{n}I", b, p + 8)
        patches.setdefault(t, set()).update(remap(o) for o in offs)
        p += 8 + 4 * n
    added = 0
    for owner, off, mtype in rel_fields:
        added += (new_start[owner] + off) not in patches.setdefault(mtype, set())
        patches[mtype].add(new_start[owner] + off)
    ptch_body = bytearray()
    for t in sorted(patches):
        offs = sorted(patches[t])
        ptch_body += struct.pack("<II", t, len(offs)) + struct.pack(f"<{len(offs)}I", *offs)

    ref_type = None
    if reference:
        rb = open(reference, "rb").read()
        ru = TagFileUnpacker()
        ru.unpack(BinaryReader(rb), types_only=True)
        rkeys = {k: i for i, k in type_keys(ru.hk_type_infos).items()}
        mine = type_keys(types)
        tmap = {}
        missing = []
        for i, k in mine.items():
            if k in rkeys:
                tmap[i] = rkeys[k]
            else:
                missing.append(k)
        used = {it[0] & 0xFFFFFF for it in items if it[0]} | set(patches)
        missing_used = [mine[i] for i in used if i not in tmap]
        if missing_used:
            raise SystemExit(f"reference file lacks types used here: {missing_used[:8]}")
        rroot = read_sections(rb, 0, len(rb))[0]
        ref_type = next(x for x in read_sections(rb, rroot["start"], rroot["end"]) if x["tag"] == "TYPE")
        ref_type = (ref_type["flags"], rb[ref_type["start"]:ref_type["end"]])
        item_body = bytearray()
        for idx, it in enumerate(items):
            info, off, n = it
            if info:
                info = (info & 0xFF000000) | tmap[info & 0xFFFFFF]
            item_body += struct.pack("<III", info, new_start[idx] if it[0] != 0 else off, n)
        ptch_body = bytearray()
        for t in sorted(patches, key=lambda t: tmap[t]):
            offs = sorted(patches[t])
            ptch_body += struct.pack("<II", tmap[t], len(offs)) + struct.pack(f"<{len(offs)}I", *offs)
        print(f"type section taken from {reference} ({len(tmap)} types mapped)")

    out_subs = bytearray()
    for s in subs:
        if s["tag"] == "DATA":
            out_subs += pack_section("DATA", s["flags"], bytes(new))
        elif s["tag"] == "INDX":
            ib = bytearray()
            for s2 in isubs:
                body = item_body if s2["tag"] == "ITEM" else ptch_body if s2["tag"] == "PTCH" else b[s2["start"]:s2["end"]]
                ib += pack_section(s2["tag"], s2["flags"], bytes(body))
            out_subs += pack_section("INDX", s["flags"], bytes(ib))
        elif s["tag"] == "TYPE" and ref_type:
            out_subs += pack_section("TYPE", ref_type[0], ref_type[1])
        else:
            out_subs += pack_section(s["tag"], s["flags"], b[s["start"]:s["end"]])
    open(dst, "wb").write(pack_section(b[4:8].decode(), root["flags"], bytes(out_subs)))
    print(f"{src} -> {dst}: {len(follows)} objects with relative arrays, {len(moved)} array items moved behind their owner, "
          f"{added} hkRelArray patch entries added")


if __name__ == "__main__":
    main(*sys.argv[1:4])
