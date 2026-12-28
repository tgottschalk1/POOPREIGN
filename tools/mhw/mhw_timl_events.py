"""Decoded TIML events per motion: for every timeline type, its constant slot values and the frames its trigger
tracks fire them (the sound route of mhw_audio, generalised to every event type).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_timl_events.py em100 2 27
"""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_lmt  # noqa: E402


def events(lmt_data, motion):
    """{type_hash: {"slots": [(track_hash, value)], "fired": [(frame, slot index, value)], "curves": {track: keys}}}"""
    off = motion.timl_offset
    out = {}
    if not off:
        return out
    types_off, type_count = struct.unpack_from("<QQ", lmt_data, off)
    for t in range(type_count):
        tracks_off, track_count, type_hash = struct.unpack_from("<QQI", lmt_data, types_off + 24 * t)
        slots, triggers, curves = [], [], {}
        for k in range(track_count):
            keys_off, key_count, track_hash, kind = struct.unpack_from("<QQII", lmt_data, tracks_off + 24 * k)
            keys = [struct.unpack_from("<IIIfHH", lmt_data, keys_off + 20 * i) for i in range(key_count)]
            if not keys:
                continue
            if kind == 1 and keys[0][4] in (5, 6):
                triggers.append((keys[0][4], keys))
            elif kind == 1 and len(keys) == 1:
                slots.append((track_hash, keys[0][0]))
            else:
                curves[track_hash] = [(round(f, 1), v, struct.unpack("<f", struct.pack("<I", v))[0], i) for v, _, _, f, i, _ in keys]
        nonzero = [i for i, (_, s) in enumerate(slots) if s]
        fired = []
        for interp, keys in triggers:
            for value, _, _, frame, _, _ in keys:
                if not value:
                    fired.append((round(frame, 1), None, 0))
                elif interp == 5:
                    if 1 <= value <= len(nonzero):
                        fired.append((round(frame, 1), nonzero[value - 1], slots[nonzero[value - 1]][1]))
                else:
                    fired += [(round(frame, 1), i, s) for i, (_, s) in enumerate(slots) if value >> i & 1]
        out[type_hash] = {"slots": slots, "fired": sorted(fired, key=lambda x: x[0]), "curves": curves}
    return out


def motion_events(em, bank, motion):
    path = ROOT / f"extracted/mhw/files/em/{em}/00/mot/{em}_{bank:02d}/{em}_{bank:02d}.lmt"
    data = path.read_bytes()
    return events(data, mhw_lmt.read(path)[1][motion])


if __name__ == "__main__":
    em, bank, motion = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for th, e in motion_events(em, bank, motion).items():
        print(f"type {th:08x} slots {[v for _, v in e['slots']]}")
        if e["fired"]:
            print("   fired", e["fired"])
        for tr, keys in e["curves"].items():
            print(f"   curve {tr:08x}", keys[:8])
