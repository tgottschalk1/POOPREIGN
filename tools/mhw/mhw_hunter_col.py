"""MHW hunter weapon attacks: hit windows per motion and MHW's own motion values (docs/MHW_WEAPONS.md).

hm/wp/wpNN/collision/wpNN.col has the same group list as a monster's .col (tools/mhw/mhw_col.py: name, geometry block,
ATTACK INDEX, next group id) plus an "ATK\\0" block (u32 version 0x6F, u32 count, then 218-byte entries) whose float at
+12 of each entry is the attack's motion value: wp00 entry 0 = 48 (縦斬り Overhead Slash), 1 = 26 (なぎ払い Wide
Slash), 5 = 77 / 6 = 110 (溜め斬り Lv2 / Lv3) - MHW's own MV table, read instead of community tables.
A motion's timeline (type 0x38FF82EA) switches the groups on: slot tracks name the group ids, trigger keys are bit
masks over the slots (as for monsters).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_hunter_col.py wp03 [motion ...]
"""
from functools import lru_cache
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_lmt  # noqa: E402

FILES = ROOT / "extracted/mhw/files/hm/wp"
ATTACK_TYPE = 0x38FF82EA
MAGIC = bytes.fromhex("01100918")
ATK_SIZE = 218
GROUP_TRACK = 2996226662  # timeline 0x38FF82EA track holding the collision group id


@lru_cache(None)
def read(wp):
    """{"groups": {gid: {name, attack}}, "mv": [motion value per attack index]}"""
    path = FILES / wp / "collision" / f"{wp}.col"
    d = path.read_bytes()
    count = struct.unpack_from("<I", d, 8)[0]
    clnd = d.find(MAGIC + b"CLND")
    o, groups = 24, {}
    for _ in range(count + 8):
        if o >= clnd - 4:
            break
        e = d.index(b"\0", o)
        label = d[o:e].decode("utf8", "replace")
        o = e + 1
        block, attack, _ = struct.unpack_from("<Iii", d, o)
        gid = struct.unpack_from("<I", d, o + 15)[0]
        o += 19
        groups[gid] = {"id": gid, "name": label, "attack": attack, "block": block if block != 0xFFFFFFFF else -1}
        if o + 4 > clnd:
            break
    mv = []
    a = d.find(MAGIC + b"ATK\0")
    if a >= 0:
        n = struct.unpack_from("<I", d, a + 12)[0]
        base = a + 16
        # entry 0 starts 2 bytes before the 218-byte stride the others follow (its MV sits at base + 12)
        for k in range(n):
            off = base + 12 + k * ATK_SIZE
            if off + 4 > len(d):
                break
            mv.append(round(struct.unpack_from("<f", d, off)[0], 2))
    return {"groups": groups, "mv": mv}


@lru_cache(None)
def _lmt(wp):
    path = FILES / wp / "mot" / f"w{wp[2:]}_00" / f"w{wp[2:]}_00.lmt"
    return path.read_bytes(), mhw_lmt.read(path)[1]


def windows(wp, motion):
    """[(first frame, end frame, group id)] (60 fps) when the motion's timeline has each attack group on"""
    data, motions = _lmt(wp)
    mot = motions[motion] if 0 <= motion < len(motions) else None
    if mot is None or not mot.timl_offset:
        return []
    types_off, type_count = struct.unpack_from("<QQ", data, mot.timl_offset)
    out = []
    for t in range(type_count):
        tracks_off, track_count, type_hash = struct.unpack_from("<QQI", data, types_off + 24 * t)
        if type_hash != ATTACK_TYPE:
            continue
        slots, triggers = [], []
        for k in range(track_count):
            keys_off, key_count, hsh, _ = struct.unpack_from("<QQII", data, tracks_off + 24 * k)
            keys = [struct.unpack_from("<IIIfHH", data, keys_off + 20 * i) for i in range(key_count)]
            if not keys:
                continue
            if keys[0][4] in (5, 6):
                triggers.append(keys)
            elif hsh == GROUP_TRACK:
                # the group id track; its value can change during the motion (GS True Charged Slash: 18, then 21 at
                # frame 95 for the finisher). Other constant tracks (LS: hash 3213885619 = 0) are not groups.
                slots.append(sorted((k[3], k[0]) for k in keys))
        end = float(mot.frames)
        for keys in triggers:
            keys = sorted(keys, key=lambda k: k[3])
            for i, (mask, _, _, frame, _, _) in enumerate(keys):
                stop = keys[i + 1][3] if i + 1 < len(keys) else end
                for bit, track in enumerate(slots):
                    gid = next((g for f, g in reversed(track) if f <= frame + 0.5), track[0][1])
                    if mask >> bit & 1 and stop > frame:
                        out.append((float(frame), float(stop), gid))
    merged = []
    for a, b, g in sorted(out, key=lambda w: (w[2], w[0])):
        if merged and merged[-1][2] == g and a <= merged[-1][1] + 0.5:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b), g)
        else:
            merged.append((a, b, g))
    return sorted(merged)


def attacks(wp, motion):
    """[{start, end, group, name, mv}] of the motion's damaging windows (groups with a motion value > 1)"""
    col = read(wp)
    out = []
    for a, b, gid in windows(wp, motion):
        g = col["groups"].get(gid)
        if not g or g["attack"] < 0 or g["attack"] >= len(col["mv"]):
            continue
        mv = col["mv"][g["attack"]]
        if mv <= 1.0:
            continue
        out.append({"start": a, "end": b, "group": gid, "name": g["name"], "mv": mv})
    return out


def main():
    wp = sys.argv[1]
    col = read(wp)
    print(f"{wp}: {len(col['groups'])} groups, {len(col['mv'])} attacks")
    for gid, g in sorted(col["groups"].items()):
        mv = col["mv"][g["attack"]] if 0 <= g["attack"] < len(col["mv"]) else None
        print(f"  group {gid:3d} attack {g['attack']:3d} mv {mv!s:6s} {g['name']}")
    for m in map(int, sys.argv[2:]):
        print(m, attacks(wp, m))


if __name__ == "__main__":
    main()
