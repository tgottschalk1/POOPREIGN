"""Generic melee TIML windows. Keep wp00 and the shared monster readers untouched."""
from functools import lru_cache
import struct
from types import SimpleNamespace

import mhw_hunter_col as col


@lru_cache(None)
def timelines(wp):
    """LMT motion headers only. The HKX builder decodes the full bone tracks."""
    stem = f"w{wp[2:]}_00"
    data = (col.FILES / wp / "mot" / stem / f"{stem}.lmt").read_bytes()
    count = struct.unpack_from("<H", data, 6)[0]
    bank = {}
    for index, offset in enumerate(struct.unpack_from(f"<{count}Q", data, 16)):
        if offset:
            frames, loop = struct.unpack_from("<Ii", data, offset+12)
            timl = struct.unpack_from("<Q", data, offset+88)[0]
            bank[index] = SimpleNamespace(frames=frames, loop_frame=loop, timl_offset=timl)
    return data, bank


@lru_cache(None)
def groups(wp):
    # +8 is the file version (111), +20 is the count (163 on Dual Blades).
    d = (col.FILES / wp / "collision" / f"{wp}.col").read_bytes()
    mv = col.read(wp)["mv"]
    offset, result = 24, {}
    for _ in range(struct.unpack_from("<I", d, 20)[0]):
        end = d.index(b"\0", offset)
        attack, gid = struct.unpack_from("<i7xI", d, end + 5)
        if attack >= 0 and mv[attack] > 1:
            result[gid] = (d[offset:end].decode("utf8"), mv[attack])
        offset = end + 20
    if not d.startswith(col.MAGIC + b"CLND", offset):
        raise ValueError(f"{wp}: bad collision group count")
    return result


def tracks(data, offset, count):
    for i in range(count):
        pos, size, tag = struct.unpack_from("<QQI", data, offset + i * 24)
        yield pos, size, tag


@lru_cache(None)
def hits(wp, index):
    data, bank = timelines(wp)
    motion = bank[index]  # sparse ids, e.g. LS 170 in a bank with only 164 motions
    if not motion.timl_offset:
        return []
    intervals = {}
    for pos, size, tag in tracks(data, *struct.unpack_from("<QQ", data, motion.timl_offset)):
        if tag != col.ATTACK_TYPE:
            continue
        # DB 101 fires bit 0 (L group 43), then bit 2 (R group 44). DB 123 only has R.
        slots, triggers = {}, []
        for p, n, h in tracks(data, pos, size):
            keys = [struct.unpack_from("<I8xfH", data, p + 20 * k) for k in range(n)]
            if keys and keys[0][2] in (5, 6):
                triggers.append(keys)
            elif h in (col.GROUP_TRACK, 2158012644) and keys:
                slots[1 if h == col.GROUP_TRACK else 4] = keys
        for keys in triggers:
            for i, (mask, a, _) in enumerate(keys):
                b = keys[i + 1][1] if i + 1 < len(keys) else motion.frames
                for bit, track in slots.items():
                    if mask & bit and b > a:
                        gid = next((g for g, f, _ in reversed(track) if f <= a + .5), track[0][0])
                        if gid not in groups(wp):
                            continue
                        spans = intervals.setdefault(gid, [])
                        if spans and a == spans[-1][1]:
                            spans[-1][1] = b
                        else:
                            spans.append([a, b])
    # One native Attack Behavior at a time. Combine simultaneous impacts, preserving total MV.
    result = []
    for a, b, gid in sorted((a, b, gid) for gid, spans in intervals.items() for a, b in spans):
        if result and result[-1]["start"] == a:
            result[-1]["end"] = max(result[-1]["end"], b)
        else:
            if result:
                result[-1]["end"] = min(result[-1]["end"], a)
            result.append(dict(start=a, end=b, groups=[], mv=0))
        result[-1]["groups"].append(gid)
        result[-1]["mv"] += groups(wp)[gid][1]
    return result
