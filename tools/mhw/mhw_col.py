"""MONSTER HUNTER: WORLD attack collision: the monster's own hit volumes (.col) and the frames its motions switch them
on (LMT-embedded timeline, TIML type 0x38FF82EA). Own reader, layout worked out on Anjanath (em100) 2026-11-06.

.col (em/<em>/00/collision/<em>.col):
    header  : u32 magic 0x18091001, "COL\\0", u32 version 0x6F, u32 0, u32 group count + 5, u32 first group id
    group   : name (utf-8, NUL) | u32 geometry block | i32 attack index | i32 | u8 x3 | u32 id of the NEXT group
              (the first id is in the header). Names are Japanese design notes: 連続噛みつき２連１発目 = "chain bite,
              2-chain, 1st hit", 風圧 = wind pressure, ヒット = hit, 尻尾先 = tail tip, 地震 = tremor.
    CLND    : u32 magic, "CLND", u32 version, u32 block count, ...
    CLGM    : u32 magic, "CLGM", u32 version, u32 shape count, shapes (70 bytes), trailer
    shape   : (72 bytes) u8 kind, u8, f32 radius (cm), f32 x3, u16 bone A, u16 bone B (bone FUNCTION ids, as LMT
              tracks; 0xFFFF = the monster's root), f32 x3 offset A, f32 x3 offset B (cm, bone-local), u16, u32, u16,
              f32 x4 angle limits, u16

Timeline: type 0x38FF82EA holds constant slot tracks (the group ids a motion uses) and a trigger track whose keys
are BIT MASKS over those slots (bit i = slot i) at a frame: BITE_2REN 2:26 sets 0b101 (37 + 76) at frame 33 and 0
at 43, its second clip 2:27 0b110 (36 + 76) at 43-54 - exactly the first and second bite of the string.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_col.py em100 [bank motion]
"""
from functools import lru_cache
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_lmt  # noqa: E402

FILES = ROOT / "extracted/mhw/files/em"
ATTACK_TYPE = 0x38FF82EA
MAGIC = bytes.fromhex("01100918")

# Groups that never hurt a hunter: hurt boxes (damage_*), carving, ecology / mount / trap / event / scar / sound volumes,
# small-monster reactions and gestures, terrain breaking, tutorial grabs.
PASSIVE = re.compile(r"^damage_|^sound|剥ぎ取り|生態|罠|乗り|しぐさ|小型リアクション|地形|EVENT|キズ|チュートリアル|未使用|誘導|組み技|"
                     r"捕食.*ザコ|^$")
# Reaction-only volumes: MHW's wind pressure / tremor / roar stagger the hunter without damage.
WIND = re.compile(r"風圧")
TREMOR = re.compile(r"地震|振動")
ROAR = re.compile(r"咆哮|バインド")


@lru_cache(None)
def read(em, name=None):
    """{"groups": {id: {...}}, "blocks": [[shape, ...], ...]} of em/<em>/00/collision/<name or em>.col."""
    return read_file(FILES / em / "00" / "collision" / f"{name or em}.col")


ATK_SIZE = 171  # monster / shell .col "ATK\0" record (hunter weapons: 218). Block: magic, tag, version, count, 8 lead bytes


@lru_cache(None)
def read_file(path):
    """read() of any .col, plus "atk": the attack records its groups index: u32 +4 index, u32 +8 reaction (REACTIONS),
    u32 +16 guard level, f32 +20 attack power, f32 +32 push (Rathalos bite 40, talon finisher 75, breath 30)."""
    if not path.exists():
        return {"groups": {}, "blocks": [], "atk": []}
    d = path.read_bytes()
    atk, a = [], d.find(MAGIC + b"ATK\0")
    if a >= 0:
        for k in range(struct.unpack_from("<I", d, a + 12)[0]):
            r = a + 16 + ATK_SIZE * k
            if r + 36 > len(d) or struct.unpack_from("<I", d, r + 4)[0] != k:
                raise ValueError(f"{path}: attack record {k} out of step")
            atk.append({"reaction": struct.unpack_from("<I", d, r + 8)[0], "guard": struct.unpack_from("<I", d, r + 16)[0],
                        "power": round(struct.unpack_from("<f", d, r + 20)[0], 2), "push": round(struct.unpack_from("<f", d, r + 32)[0], 2)})
    count = struct.unpack_from("<I", d, 8)[0]
    o = 24
    groups = {}
    clnd = d.find(MAGIC + b"CLND")
    for _ in range(count + 8):
        if o >= clnd - 4:
            break
        e = d.index(b"\0", o)
        label = d[o:e].decode("utf8", "replace")
        o = e + 1
        block, attack, extra = struct.unpack_from("<Iii", d, o)
        flags = d[o + 12:o + 15]
        gid = struct.unpack_from("<I", d, o + 15)[0]
        o += 19
        groups[gid] = {"id": gid, "name": label, "block": block if block != 0xFFFFFFFF else -1, "attack": attack,
                       "extra": extra, "flags": flags.hex()}
        if o + 4 > clnd:
            break
    blocks = []
    starts = [m.start() for m in re.finditer(re.escape(MAGIC + b"CLGM"), d)]
    for k, p in enumerate(starts):
        n = struct.unpack_from("<I", d, p + 12)[0]
        shapes = []
        for i in range(n):
            s = p + 16 + 72 * i
            kind, sub = d[s], d[s + 1]
            radius, = struct.unpack_from("<f", d, s + 2)
            ext = struct.unpack_from("<3f", d, s + 6)
            bone_a, bone_b = struct.unpack_from("<HH", d, s + 18)
            off_a = struct.unpack_from("<3f", d, s + 22)
            off_b = struct.unpack_from("<3f", d, s + 34)
            shapes.append({"kind": kind, "sub": sub, "radius": radius, "ext": ext, "bones": (bone_a, bone_b),
                           "offsets": (off_a, off_b)})
        blocks.append(shapes)
    return {"groups": groups, "blocks": blocks, "atk": atk}


# reaction types seen in the records' own group names: 3 tremor, 5 roar, 6 wind pressure; 16 flinch, 17 thrown back,
# 18 knocked down, 19 thrown up, 20 / 21 slammed down, 2 pin; 7 / 12 / 13 / 14 / 39 / 50 / 52 never hurt a hunter (gestures,
# prey, mount checks, terrain, drain)
REACTION_CATEGORY = {3: "tremor", 5: "roar", 6: "wind", **dict.fromkeys((7, 12, 13, 14, 39, 50, 52), "passive")}


def attack(em, gid):
    """The attack record of a collision group (None: a volume without one)."""
    col = read(em)
    k = col["groups"].get(gid, {}).get("attack", -1)
    return col["atk"][k] if 0 <= k < len(col["atk"]) else None


def shell_hits(em, index):
    """[{"name", "radius_m", reaction, guard, power, push}] of a shell's own volumes (shell/<em>_NN/collision/object.col)."""
    col = read_file(FILES / em / "00" / "shell" / f"{em}_{index:02d}" / "collision" / "object.col")
    out = []
    for g in col["groups"].values():
        if 0 <= g["attack"] < len(col["atk"]) and 0 <= g["block"] < len(col["blocks"]):
            r = max((x["radius"] for x in col["blocks"][g["block"]]), default=0)
            out.append({"name": g["name"], "radius_m": round(r / 100, 2), **col["atk"][g["attack"]]})
    return out


def category(name):
    if PASSIVE.search(name):
        return "passive"
    if ROAR.search(name):
        return "roar"
    if WIND.search(name):
        return "wind"
    if TREMOR.search(name):
        return "tremor"
    return "hit"


@lru_cache(None)
def _lmt(em, bank):
    path = FILES / em / "00" / "mot" / f"{em}_{bank:02d}" / f"{em}_{bank:02d}.lmt"
    return path.read_bytes(), mhw_lmt.read(path)[1]


def windows(em, bank, motion):
    """[(first frame, last frame, group id)] at 60 fps: when the motion's timeline has each collision group on."""
    try:
        data, motions = _lmt(em, bank)
        mot = motions[motion]
    except (FileNotFoundError, KeyError, IndexError):
        return []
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
            keys_off, key_count, _, _ = struct.unpack_from("<QQII", data, tracks_off + 24 * k)
            keys = [struct.unpack_from("<IIIfHH", data, keys_off + 20 * i) for i in range(key_count)]
            if not keys:
                continue
            if keys[0][4] in (5, 6):
                triggers.append(keys)
            else:
                slots.append(keys[0][0])
        end = float(mot.frames)
        for keys in triggers:
            keys = sorted(keys, key=lambda k: k[3])
            for i, (mask, _, _, frame, _, _) in enumerate(keys):
                stop = keys[i + 1][3] if i + 1 < len(keys) else end
                for bit, gid in enumerate(slots):
                    if mask >> bit & 1 and stop > frame:
                        out.append((float(frame), float(stop), gid))
    # merge a group's touching runs
    merged = []
    for a, b, g in sorted(out, key=lambda w: (w[2], w[0])):
        if merged and merged[-1][2] == g and a <= merged[-1][1] + 0.5:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b), g)
        else:
            merged.append((a, b, g))
    return sorted(merged)


def attack_windows(em, bank, motion):
    """windows() of the groups that act on the hunter, with their group record and category."""
    col = read(em)
    out = []
    for a, b, gid in windows(em, bank, motion):
        g = col["groups"].get(gid)
        if not g:
            continue
        rec = attack(em, gid)
        cat = category(g["name"])
        if rec and rec["reaction"] in REACTION_CATEGORY:  # the record decides; names are the fallback
            cat = REACTION_CATEGORY[rec["reaction"]]
        elif rec and not g["name"] and rec["power"] > 1 and rec["reaction"] >= 16:
            cat = "hit"  # an unnamed group a motion really switches on, with a real attack record
        if cat == "passive":
            continue
        out.append({"start": a, "end": b, "group": gid, "name": g["name"], "category": cat, "block": g["block"]})
    return out


def shapes(em, gid):
    col = read(em)
    g = col["groups"].get(gid)
    if not g or g["block"] < 0 or g["block"] >= len(col["blocks"]):
        return []
    return col["blocks"][g["block"]]


if __name__ == "__main__":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf8")
    em = sys.argv[1]
    if len(sys.argv) >= 4:
        for w in windows(em, int(sys.argv[2]), int(sys.argv[3])):
            g = read(em)["groups"].get(w[2], {})
            print(w, g.get("name"), category(g.get("name", "")), [(round(s["radius"]), s["bones"]) for s in shapes(em, w[2])])
    else:
        col = read(em)
        for gid, g in col["groups"].items():
            print(gid, g["name"], category(g["name"]), g["block"], g["attack"],
                  [(round(s["radius"]), s["bones"]) for s in shapes(em, gid)])


# --- shells (breaths, beams, thrown rocks): MHW spawns them from the timeline too -----------------------------------
SHELL_TYPE = 0x7E9DBB98  # slots = shell indices (shell/<em>_NN/), keys fire them (Xeno'jiiva BREATH_3WAY 8:8: shell 3 at
                         # frames 78 / 122 / 174 = its three shots; LASER_STRAIGHT 8:14: shells 4 / 8 / 12 at 147, when
                         # its ビームマズル "beam muzzle" collision group goes live). The .shlp itself is encrypted; each
                         # shell's own collision/object.col (plain) names its volume: ビーム直線 = straight beam, r 150 cm
BEAM = re.compile(r"ビーム|レーザー|光線|放射|照射")


def shell_spawns(em, bank, motion):
    """[(frame, shell index)] the motion's timeline fires (decoded as mhw_timl_events: kind-1 constant slots, trigger
    keys as the N-th non-zero slot or a bit mask)."""
    import mhw_timl_events
    try:
        data, motions = _lmt(em, bank)
        mot = motions[motion]
    except (FileNotFoundError, KeyError, IndexError):
        return []
    if mot is None or not mot.timl_offset:
        return []
    e = mhw_timl_events.events(data, mot).get(SHELL_TYPE)
    return sorted({(float(f), v) for f, i, v in (e or {}).get("fired", []) if i is not None and v}) if e else []


@lru_cache(None)
def shell_info(em, index):
    """{"name", "radius_m", "beam"} from shell/<em>_NN/collision/object.col (None when the shell has no volume)."""
    path = FILES / em / "00" / "shell" / f"{em}_{index:02d}" / "collision" / "object.col"
    if not path.exists():
        return None
    d = path.read_bytes()
    names = [m.group().decode("utf8", "replace") for m in re.finditer(rb"(?:[\xe0-\xef][\x80-\xbf]{2}|[\x20-\x7e]){2,}", d[16:path.stat().st_size])
             if not m.group().startswith((b"COL", b"CLND", b"CLGM"))]
    radii = []
    for m in re.finditer(re.escape(MAGIC + b"CLGM"), d):
        n = struct.unpack_from("<I", d, m.start() + 12)[0]
        for i in range(n):
            radii.append(struct.unpack_from("<f", d, m.start() + 16 + 72 * i + 2)[0])
    name = " ".join(names)
    return {"name": name, "radius_m": round(max(radii) / 100.0, 2) if radii else 1.0, "beam": bool(BEAM.search(name))}
