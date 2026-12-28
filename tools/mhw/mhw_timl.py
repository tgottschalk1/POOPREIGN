"""MONSTER HUNTER: WORLD LMT-embedded timelines (TIML): per-motion keyframed events (sound / effect / shell requests).
Own reader, layout worked out on Rathalos (em002_04 motion 1, the roar):

    timeline  : u64 types_off, u64 type_count, then header floats (frames - 1, ...)
    type rec  : u64 tracks_off, u64 track_count, u32 type_hash, u32 pad            (24 bytes)
    track rec : u64 keys_off,   u64 key_count,   u32 track_hash, u32 value_kind      (24 bytes)
    key       : 32 bytes; f32 frame at +0 (value / interpolation fields follow)

    tools/.venv/Scripts/python.exe tools/mhw/mhw_timl.py <lmt> <motion>   # dump one motion's timeline
"""
import struct
import sys

KEY_SIZE = 32


def read(data, offset):
    """[(type_hash, [(track_hash, value_kind, [key bytes, ...]), ...]), ...]"""
    if not offset:
        return []
    types_off, type_count = struct.unpack_from("<QQ", data, offset)
    out = []
    for t in range(type_count):
        tracks_off, track_count, type_hash = struct.unpack_from("<QQI", data, types_off + 24 * t)
        tracks = []
        for k in range(track_count):
            keys_off, key_count, track_hash, kind = struct.unpack_from("<QQII", data, tracks_off + 24 * k)
            keys = [data[keys_off + KEY_SIZE * i: keys_off + KEY_SIZE * (i + 1)] for i in range(key_count)]
            tracks.append((track_hash, kind, keys))
        out.append((type_hash, tracks))
    return out


if __name__ == "__main__":
    sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
    import mhw_lmt
    path, motion = sys.argv[1], int(sys.argv[2])
    data = open(path, "rb").read()
    m = mhw_lmt.read(path)[1][motion]
    for type_hash, tracks in read(data, m.timl_offset):
        print(f"type {type_hash:08x}")
        for track_hash, kind, keys in tracks:
            print(f"  track {track_hash:08x} kind {kind} keys {len(keys)}")
            for k in keys[:12]:
                f = struct.unpack_from("<f", k, 0)[0]
                print(f"    {k.hex(' ')}  frame {f:.1f}  ints {struct.unpack_from('<8I', k)}")
