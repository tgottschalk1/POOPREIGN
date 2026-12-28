"""Relocate the engine's UTF-16 Lua entry-point tables alongside bytecode.

LUAI stores explicit goal IDs and logic/interrupt name pointers. LUAGNL stores
an array of pointers to exported global names. Renaming only the Lua constants
leaves the engine calling the old names and prevents the AI from starting.
"""
import re
import struct
from pathlib import Path

from binder_layout import aligned_bytes
from lua50 import relocate_goals, inspect_chunk
from soulstruct.containers import Binder
from goal_constants import add, after_map


def metadata(raw, kind):
    """Return goal ID field positions and (offset, text) entries."""
    if not raw:
        return [], []
    if kind == ".luainfo":
        if raw[:8] != b"LUAI\x01\x00\x00\x00" or len(raw) < 16:
            raise ValueError("Unsupported LUAI layout")
        count = struct.unpack_from("<I", raw, 8)[0]
        if 16 + count * 24 > len(raw):
            raise ValueError("Truncated LUAI goal table")
        goals = [16 + i * 24 for i in range(count)]
        pointers = [struct.unpack_from("<Q", raw, at + field)[0] for at in goals for field in (8, 16)]
    elif kind == ".luagnl":
        if len(raw) < 8:
            raise ValueError("Truncated LUAGNL pointer table")
        end = struct.unpack_from("<Q", raw)[0]
        if end % 8 or not 8 <= end <= len(raw):
            raise ValueError("Invalid LUAGNL string-pool offset")
        goals = []
        pointers = list(struct.unpack_from("<" + "Q" * (end // 8), raw))
    else:
        raise ValueError("Expected a Lua engine name table")
    names = []
    for start in sorted(set(pointers)):
        if start == 0:
            continue
        if start % 2 or not 0 <= start < len(raw):
            raise ValueError("Lua entry-point pointer outside file")
        end = start
        while end + 2 <= len(raw) and raw[end:end + 2] != b"\0\0":
            end += 2
        if end + 2 > len(raw):
            raise ValueError("Unterminated Lua entry-point name")
        names.append((start, raw[start:end].decode("utf-16-le")))
    return goals, names


def relocate_metadata(raw, kind, mapping):
    ids, names = metadata(raw, kind)
    output, changes = bytearray(raw), []
    for at in ids:
        old = struct.unpack_from("<I", raw, at)[0]
        if old in mapping:
            struct.pack_into("<I", output, at, mapping[old])
            changes.append(dict(goal_offset=at, before=old, after=mapping[old]))
    for at, name in names:
        changed = re.sub(r"(?<!\d)\d+(?!\d)",
                         lambda m: str(mapping[int(m[0])]) if int(m[0]) in mapping else m[0], name)
        if changed == name:
            continue
        before, after = name.encode("utf-16-le"), changed.encode("utf-16-le")
        if len(before) != len(after):
            raise ValueError("Lua entry-point relocation must preserve string width")
        output[at:at + len(before)] = after
        changes.append(dict(string_offset=at, before=name, after=changed))
    return bytes(output), changes


def build_bundle(source_path, old, new, kind, battle_map, logic_map):
    """Rebuild from the original source, keeping instructions and code ordering."""
    binder = Binder.from_path(source_path)
    names = dict(battle_map)
    after = after_map()
    names.update(after)
    names.update({k: v for k, v in logic_map.items() if kind == "logic" or k not in names})
    changes = []
    for entry in binder.entries:
        raw = entry.get_uncompressed_data()
        extension = Path(entry.path).suffix.lower()
        if raw[:5] == b"\x1bLua\x50":
            converted, edits = relocate_goals(raw, names, numeric_goals={**battle_map, **after})
            if inspect_chunk(raw)["instructions"] != inspect_chunk(converted)["instructions"]:
                raise ValueError("AI instruction stream changed during goal relocation")
            converted, prelude = add(converted, raw, names, {**battle_map, **after})
            edits.append(dict(goal_constant_prelude=prelude))
        elif extension in (".luainfo", ".luagnl"):
            converted, edits = relocate_metadata(raw, extension, names)
        else:
            raise ValueError("Uninvestigated AI bundle member: " + entry.path)
        entry.set_uncompressed_data(converted)
        entry.path = entry.path.replace(f"{old:06d}_{kind}", f"{new:06d}_{kind}")
        changes.append(dict(entry=entry.entry_id, kind=extension, relocations=edits))
    return aligned_bytes(binder), changes
