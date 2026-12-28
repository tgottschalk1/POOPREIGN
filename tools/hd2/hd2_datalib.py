"""HELLDIVERS 2 gameplay data ("datalibrary" instances: entity component settings, projectile / damage / explosion
settings) -> plain JSON for the importer.

    tools/.venv/Scripts/python.exe tools/hd2/hd2_datalib.py components <entity path>   # which component tables have it
    tools/.venv/Scripts/python.exe tools/hd2/hd2_datalib.py health <entity path>       # damage zones (JSON)

Source: the game's gameplay tables are compiled into the (packed) executable, not the data archives; filediver
(xypwn/filediver, BSD-3-Clause) ships them dumped as datalibrary binaries (datalibrary/generated_*.dl_bin.gz, read here
as reference data like the wiki's tables, not run). Instance: 28-byte header (u32, "LDLD", version, type hash, size,
is64), then the data. A component table "<X>ComponentData" is [N] ComponentIndexData (resource hash u64, index u32,
pad) followed by [N] <X>Component structs. Struct offsets follow filediver's Go layouts (health_component.go,
projectile_settings.go, damage_settings.go, explosion_settings.go); every size is checked against the table.
DL type hashes: djb2 without the seed (datalib.Sum).
"""
import argparse
import gzip
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hd2_archive as ar  # noqa: E402

LIB = ar.THIRD / "datalibrary"
_cache = {}


def dl_hash(text):
    h = 5381
    for ch in text:
        h = (h * 33 + ord(ch)) & 0xFFFFFFFF
    return (h - 5381) & 0xFFFFFFFF


def blob(name):
    if name not in _cache:
        _cache[name] = gzip.open(LIB / f"generated_{name}.dl_bin.gz").read()
    return _cache[name]


def instances(data):
    """Every instance in a dl_bin: (type hash, data offset, size)."""
    out, p = [], 0
    while True:
        i = data.find(b"LDLD", p)
        if i < 4:
            if i == -1:
                break
            p = i + 4
            continue
        _, _, version, typ, size = struct.unpack_from("<I4sIII", data, i - 4)
        out.append((typ, i - 4 + 28, size))
        p = i + 4
    return out


def instance(data, type_name):
    h = dl_hash(type_name)
    for typ, off, size in instances(data):
        if typ == h:
            return off, size
    raise KeyError(type_name)


def component_table(type_name, data=None):
    """'HealthComponentData' -> (index {resource hash: i}, struct size, data, base offset of the structs); lengths and
    sizes from the type library (inline arrays: the hash map, then the components)."""
    data = data or blob("entities")
    off, size = instance(data, type_name)
    n_hm, n_c, csz, arr = table_layout(type_name)
    index = {}
    for k in range(n_hm):
        r, ix = struct.unpack_from("<QI", data, off + 16 * k)
        if r:
            index[r] = ix
    return index, csz, data, off + arr


def component(type_name, resource):
    index, sz, data, base = component_table(type_name)
    h = ar.murmur64a(resource) if isinstance(resource, str) else resource
    if h not in index:
        return None
    return data[base + sz * index[h]: base + sz * (index[h] + 1)]


# ---------------------------------------------------------------- health (health_component.go)
EFFECT = 48           # EffectSetting
ZONE_INFO = 440       # DamageableZoneInfo
ZONE = ZONE_INFO + 96  # + 24 actor name hashes
HEALTH_SIZE = 21472


def zone_info(b, o, thin):
    u32 = lambda k: struct.unpack_from("<I", b, o + k)[0]
    i32 = lambda k: struct.unpack_from("<i", b, o + k)[0]
    f32 = lambda k: struct.unpack_from("<f", b, o + k)[0]
    name = lambda k: thin.get(u32(k), f"{u32(k):08x}") if u32(k) else ""
    return {"zone": name(96), "on_dead_animation_event": name(104), "on_dead_locomotion_set": name(152),
            "damage_multiplier": u32(192), "damage_multiplier_dps": u32(196),
            "projectile_durable_resistance": round(f32(200), 4), "armor": u32(212), "armor_angle_check": bool(b[o + 216]),
            "max_armor": u32(220), "health": i32(228), "constitution": i32(232), "immortal": bool(b[o + 236]),
            "downed_on_downed": bool(b[o + 237]), "death_on_downed": bool(b[o + 238]), "downed_on_death": bool(b[o + 239]),
            "death_on_death": bool(b[o + 240]), "affects_main_health": round(f32(244), 4),
            "children": [name(248 + 4 * k) for k in range(16) if u32(248 + 4 * k)],
            "kill_children_on_death": bool(b[o + 312]), "regeneration": bool(b[o + 313]), "bleedout": bool(b[o + 314]),
            "affected_by_explosions": bool(b[o + 315]), "explosive_damage_percentage": round(f32(316), 4),
            "main_health_capped_by_zone": bool(b[o + 332])}


def health(resource, thin=None):
    thin = thin or {}
    b = component("HealthComponentData", resource)
    if b is None:
        return None
    if len(b) != HEALTH_SIZE:
        print(f"WARNING health component is {len(b)} bytes, layout expects {HEALTH_SIZE}", file=sys.stderr)
    u32 = lambda k: struct.unpack_from("<I", b, k)[0]
    i32 = lambda k: struct.unpack_from("<i", b, k)[0]
    f32 = lambda k: struct.unpack_from("<f", b, k)[0]
    out = {"health": i32(0), "regen_rate": f32(4), "regen_disabled": bool(b[8]), "regen_cooldown": f32(12),
           "constitution": i32(24), "constitution_rate": f32(28), "zone_bleedout_rate": f32(36), "size": u32(40),
           "mass": f32(44), "kill_score": u32(48), "wounded": {"sway": f32(52), "move_speed": f32(56)},
           "default_zone": zone_info(b, 64, thin), "zones": []}
    for k in range(38):
        o = 64 + ZONE_INFO + ZONE * k
        info = zone_info(b, o, thin)
        actors = [struct.unpack_from("<I", b, o + ZONE_INFO + 4 * a)[0] for a in range(24)]
        actors = [thin.get(a, f"{a:08x}") for a in actors if a]
        if not info["zone"] and not actors and info["health"] == 0:
            continue
        info["actors"] = actors
        out["zones"].append(info)
    return out


# ---------------------------------------------------------------- projectile weapons, projectiles, damage
def projectile_weapon(resource):
    b = component("ProjectileWeaponComponentData", resource)
    if b is None:
        return None
    typ, = struct.unpack_from("<I", b, 0)
    rpm = struct.unpack_from("<3f", b, 4)
    return {"projectile_type": typ, "rpm": [round(x, 2) for x in rpm], "infinite_ammo": bool(b[36])}


def settings_infos(name, type_name, record):
    """A settings blob (projectile / damage / explosion): the instance's array of fixed-size records."""
    data = blob(name)
    off, size = instance(data, type_name)
    return data, off, size


def projectile_info(ptype):
    """ProjectileSettings: rawProjectileInfo records (type first); the record size is found from the type field."""
    data = blob("projectile_settings")
    off, size = instance(data, "ProjectileSettings")
    # the instance holds a DLArray (offset, count) pointing at the records
    arr_off, count = struct.unpack_from("<QQ", data, off)
    base = off + arr_off
    rec = (size - arr_off) // count if count else 0
    for k in range(count):
        o = base + rec * k
        t, = struct.unpack_from("<I", data, o)
        if t == ptype:
            f = lambda x: struct.unpack_from("<f", data, o + x)[0]
            u = lambda x: struct.unpack_from("<I", data, o + x)[0]
            return {"type": t, "calibre": f(24), "num_projectiles": u(28), "speed": f(32), "mass": f(36), "drag": f(40),
                    "gravity_multiplier": f(44), "lifetime": f(56), "damage_info_type": u(60), "record_size": rec}
    return None


def damage_info(dtype):
    data = blob("damage_settings")
    for typ, off, size in instances(data):
        if typ != dl_hash("DamageSettings"):
            continue
        arr_off, count = struct.unpack_from("<QQ", data, off)
        base = off + arr_off
        rec = 4 * 3 + 16 + 12 + 4 + 32
        for k in range(count):
            o = base + rec * k
            t, dmg, durable = struct.unpack_from("<Iii", data, o)
            if t == dtype:
                ap = struct.unpack_from("<4I", data, o + 12)
                demo, force, impulse, elem = struct.unpack_from("<4I", data, o + 28)
                return {"type": t, "damage": dmg, "durable_damage": durable, "armor_penetration": list(ap),
                        "demolition": demo, "stagger": force, "push": impulse, "element": elem}
    return None


def table_names():
    names = {}
    p = ar.THIRD / "hashes" / "dl_type_names.txt"
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("//"):
                names[dl_hash(line)] = line
    return names


def components_of(resource):
    h = ar.murmur64a(resource) if isinstance(resource, str) else resource
    names = table_names()
    data = blob("entities")
    found = []
    for typ, off, size in instances(data):
        n = names.get(typ, f"{typ:08x}")
        if not n.endswith("ComponentData"):
            continue
        try:
            index, sz, _, _ = component_table(n, data)
        except Exception:
            continue
        if h in index:
            found.append((n, sz))
    return found


def thin_names():
    thin = {}
    for f in ("thinhashes.txt", "hashes.txt"):
        p = ar.THIRD / "hashes" / f
        if p.exists():
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line:
                    thin[ar.murmur64a(line) >> 32] = line
    return thin


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["components", "health", "weapon"])
    ap.add_argument("entity")
    a = ap.parse_args()
    if a.cmd == "components":
        for n, sz in components_of(a.entity):
            print(n, sz)
    elif a.cmd == "health":
        print(json.dumps(health(a.entity, thin_names()), indent=1))
    else:
        print(json.dumps(projectile_weapon(a.entity), indent=1))


# ---------------------------------------------------------------- type library (datalib.go ParseTypeLib)
_typelib = None


def typelib():
    """dl_library.dl_typelib -> {type hash: {size, align, members [(offset, size, atom, storage, array_len, type_id)]}}."""
    global _typelib
    if _typelib is not None:
        return _typelib
    t = gzip.open(LIB / "dl_library.dl_typelib.gz").read()
    _, version, n_type, n_enum, n_mem, n_ev, n_ea, def_size, str_size = struct.unpack_from("<4sI7I", t, 0)
    p = 36
    type_hashes = struct.unpack_from(f"<{n_type}I", t, p); p += 4 * n_type
    enum_hashes = struct.unpack_from(f"<{n_enum}I", t, p); p += 4 * n_enum
    tdesc = [struct.unpack_from("<II2I2IIII", t, p + 36 * k) for k in range(n_type)]; p += 36 * n_type
    p += 32 * n_enum
    mdesc = [struct.unpack_from("<IIIBBHI2I2I2IIII16x", t, p + 72 * k) for k in range(n_mem)]
    types = {}
    for h, d in zip(type_hashes, tdesc):
        name_off, flags, s32, s64, a32, a64, mcount, mstart, _ = d
        members = []
        for m in mdesc[mstart:mstart + mcount]:
            _, _, _, atom, storage, alen, tid, sz32, sz64, al32, al64, of32, of64, _, _, mflags = m
            members.append({"offset": of64, "size": sz64, "atom": atom, "storage": storage, "array_len": alen, "type": tid})
        types[h] = {"size": s64, "align": a64, "members": members}
    _typelib = types
    return types


def table_layout(type_name):
    """<X>ComponentData: (hash map length, component count, component size, offset of the component array)."""
    tl = typelib()
    d = tl[dl_hash(type_name)]
    hm, arr = d["members"][0], d["members"][1]
    comp = tl[arr["type"]]
    return hm["array_len"], arr["array_len"], comp["size"], arr["offset"]


# ---------------------------------------------------------------- generic decoder (type library driven)
STORAGE = {0: "<b", 1: "<h", 2: "<i", 3: "<q", 4: "<B", 5: "<H", 6: "<I", 7: "<Q", 8: "<f", 9: "<d",
           10: "<b", 11: "<h", 12: "<i", 13: "<q", 14: "<B", 15: "<H", 16: "<I", 17: "<Q"}
STRUCT_STORAGE = (18, 19)  # struct / ptr-ish storages (atom POD with a type id in the library)


def decode(type_hash, b, o=0, depth=0, names=None, thin=None):
    """Decode a struct from bytes with the type library: {"<offset>:<type name|storage>": value}; nested structs
    recurse; inline arrays become lists; thin hashes (u32) are shown by name when known."""
    names = names if names is not None else table_names()
    tl = typelib()
    t = tl.get(type_hash)
    if t is None or depth > 8:
        return b[o:o + 16].hex()
    out = {}
    for m in t["members"]:
        mo = o + m["offset"]
        sub = tl.get(m["type"])
        key = f"{m['offset']}:{names.get(m['type'], '') or m['storage']}"
        def one(p, size):
            if sub is not None:
                return decode(m["type"], b, p, depth + 1, names, thin)
            fmt = STORAGE.get(m["storage"])
            if fmt is None or struct.calcsize(fmt) > size:
                return b[p:p + size].hex()
            v = struct.unpack_from(fmt, b, p)[0]
            if fmt == "<f":
                return round(v, 4)
            if thin and fmt == "<I" and v in thin:
                return f"#{thin[v]}"
            return v
        if m["atom"] == 2 and m["array_len"]:
            n = m["array_len"]
            es = m["size"] // n
            vals = [one(mo + es * k, es) for k in range(n)]
            while vals and vals[-1] in (0, 0.0, "") or (vals and isinstance(vals[-1], dict) and not any(_nonzero(v) for v in vals[-1].values())):
                vals.pop()
            out[key] = vals
        elif m["atom"] == 1:  # ARRAY (offset, count) in the instance: kept as raw
            out[key] = b[mo:mo + m["size"]].hex()
        else:
            out[key] = one(mo, m["size"])
    return out


def _nonzero(v):
    if isinstance(v, dict):
        return any(_nonzero(x) for x in v.values())
    if isinstance(v, list):
        return any(_nonzero(x) for x in v)
    return v not in (0, 0.0, "", "00" * 8)


def component_json(table, resource, thin=None):
    """A component of `resource` from table '<X>ComponentData', decoded."""
    data = blob("entities")
    off, size = instance(data, table)
    n_hm, n_c, csz, arr = table_layout(table)
    h = ar.murmur64a(resource) if isinstance(resource, str) else resource
    for k in range(n_hm):
        r, ix = struct.unpack_from("<QI", data, off + 16 * k)
        if r == h:
            tl = typelib()
            comp_type = tl[dl_hash(table)]["members"][1]["type"]
            return decode(comp_type, data, off + arr + csz * ix, thin=thin)
    return None
