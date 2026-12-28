"""Convert ER Havok type metadata and relocate indexed resource strings.

Nightreign's CMSG adds isBasePoseAnim in one byte of ER padding. The instance
size is unchanged (280 bytes). Keep every graph node, edge, binding, clip,
timing, physics object, and original index. Resource names change at fixed width;
the separate CMSG conversion rewrites only the TYPE section.
"""
from dataclasses import replace
from functools import lru_cache
import json
from pathlib import Path
import re
import struct
from types import SimpleNamespace

from soulstruct.havok.tagfile.unpacker import TagFileUnpacker
from soulstruct.havok.tagfile.packer import TagFilePacker
from soulstruct.havok.enums import TagFormatFlags
from soulstruct.utilities.binary import BinaryReader, BinaryWriter

ER_CMSG_HASH = 3571293576
NR_CMSG_HASH = 624531992


@lru_cache(maxsize=1)
def action_script_map():
    return json.loads((Path(__file__).resolve().parents[2] / 'content/eldenring/action_scripts.json').read_text())['scripts']


def resource_compendia(entries):
    """Index each binder's original external animation type tables by ID."""
    result = {}
    for entry in entries:
        if not (entry.path or "").lower().endswith(".compendium"):
            continue
        raw = entry.get_uncompressed_data()
        if raw[4:8] != b"TCM0":
            raise ValueError("Unsupported animation compendium format")
        types = TagFileUnpacker()
        types.unpack(BinaryReader(raw), types_only=True)
        compendium = SimpleNamespace(compendium_ids=types.compendium_ids, unpacker=types)
        for identity in types.compendium_ids:
            if identity in result:
                raise ValueError("Duplicate animation compendium ID")
            result[identity] = compendium
    return result


def relocate_resource_strings(raw, mapping, compendia=None):
    """Relocate only indexed Havok char strings, preserving every file offset.

    Renaming binder entry paths alone leaves the project/character graph, rig
    and HKS references pointing at the source resource family. Fixed-width
    substitutions inside INDX-declared char arrays keep graph topology, numeric
    fields, clips, timings, type definitions and patch tables intact.
    """
    scripts=action_script_map()
    if raw[4:8] != b"TAG0" or not any(old.encode() in raw for old in (*mapping,*scripts)):
        return raw, []
    parts = sections(raw)
    reference = next((section for magic, section in parts if magic == b"TCRF"), None)
    compendium = None
    if reference is not None:
        identity = reference[8:16]
        if compendia is None or identity not in compendia:
            raise ValueError("Resource names in a TCRF animation require its original compendium")
        compendium = compendia[identity]
    types = TagFileUnpacker()
    types.unpack(BinaryReader(raw), types_only=True, compendium=compendium)
    char_types = {i for i, info in enumerate(types.hk_type_infos)
                  if info is not None and info.name == "char" and info.byte_size == 1}
    data_offset, data_size, index = None, None, None
    position = 8
    for magic, section in parts:
        if magic == b"DATA":
            data_offset, data_size = position + 8, len(section) - 8
        elif magic == b"INDX":
            index = section
        position += len(section)
    if data_offset is None or index is None:
        raise ValueError("Havok resource strings require DATA and INDX")
    item_data, position = None, 8
    while position < len(index):
        size = struct.unpack_from(">I", index, position)[0] & 0x3fffffff
        if size < 8 or position + size > len(index):
            raise ValueError("Invalid Havok index section")
        if index[position + 4:position + 8] == b"ITEM":
            item_data = index[position + 8:position + size]
        position += size
    if item_data is None or len(item_data) % 12:
        raise ValueError("Invalid Havok item table")
    output, changes = bytearray(raw), []
    for at in range(0, len(item_data), 12):
        flags, offset, count = struct.unpack_from("<III", item_data, at)
        if flags & 0xffffff not in char_types:
            continue
        if offset + count > data_size:
            raise ValueError("Havok char array extends outside DATA")
        before = raw[data_offset + offset:data_offset + offset + count]
        # A char array can also contain arbitrary bytes. Edit only complete,
        # null-terminated strings, never numeric fields or raw byte arrays.
        if not before.endswith(b"\0") or b"\0" in before[:-1]:
            continue
        text = before[:-1]
        # Cloth simulation names, mesh-part names and bone labels are semantic
        # identifiers shared with the unmodified FLVER/CLM2. They are not paths.
        # Relocate only standalone character identities and resource filenames.
        resource = (re.fullmatch(rb"c\d{4}", text) is not None
                    or re.search(rb"\.(?:hkp|hkt|hkx|hkb|hks|sib|sm|compendium)$", text, re.I) is not None)
        if not resource:
            continue
        after = re.sub(rb"(?<![A-Za-z0-9])c\d{4}(?!\d)",
                       lambda m: mapping.get(m[0].decode("ascii"), m[0].decode("ascii")).encode("ascii"), before)
        # Only the final .hks filename is private. In particular, c9997's
        # common graph identity and animation paths must remain c9997.
        for source, target in scripts.items():
            if text==source.encode() or text.endswith(('\\'+source).encode()) or text.endswith(('/'+source).encode()):
                after=after[:-len(source)-1]+target.encode()+b'\0'
                break
        if after == before:
            continue
        if len(after) != len(before):
            raise ValueError("Havok resource relocation must preserve string width")
        output[data_offset + offset:data_offset + offset + count] = after
        changes.append(dict(data_offset=offset, before=before[:-1].decode("utf-8"),
                            after=after[:-1].decode("utf-8")))
    return bytes(output), changes


def sections(raw):
    if raw[4:8] != b"TAG0":
        raise ValueError("Expected a complete TAG0 Havok file")
    end = struct.unpack_from(">I", raw)[0] & 0x3fffffff
    if end > len(raw):
        raise ValueError("Truncated Havok file")
    result, position = [], 8
    while position < end:
        size = struct.unpack_from(">I", raw, position)[0] & 0x3fffffff
        if size < 8 or position + size > end:
            raise ValueError("Invalid Havok section")
        result.append((raw[position+4:position+8], raw[position:position+size]))
        position += size
    return result


def to_nightreign(raw):
    if raw[4:8] != b"TAG0":
        return raw, []
    parts = sections(raw)
    # Animation tagfiles reference their binder's original type compendium.
    # They contain no CMSG graph instances; retain both data and reference.
    if any(magic == b"TCRF" for magic,_ in parts):
        return raw, []
    unpacker = TagFileUnpacker()
    unpacker.unpack(BinaryReader(raw), types_only=True)
    changes = []
    for info in unpacker.hk_type_infos[1:]:
        if info.name != "CustomManualSelectorGenerator":
            continue
        if info.hsh == NR_CMSG_HASH:
            continue
        if info.hsh != ER_CMSG_HASH or info.byte_size != 280:
            raise ValueError("Uninvestigated CustomManualSelectorGenerator layout")
        if any(m.name == "isBasePoseAnim" for m in info.members):
            raise ValueError("ER CMSG unexpectedly already has the native member")
        source_bool = next(m for m in info.members if m.name == "enableTae")
        position = next(i for i,m in enumerate(info.members) if m.name == "rideSync") + 1
        info.members.insert(position, replace(source_bool, name="isBasePoseAnim", offset=198))
        info.hsh = NR_CMSG_HASH
        changes.append({"type": info.name, "old_hash": ER_CMSG_HASH, "new_hash": NR_CMSG_HASH,
                        "added_member": "isBasePoseAnim", "offset": 198})
    if not changes:
        return raw, []
    def section(magic, data, flag=True):
        data += bytes((-len(data)) % 4)
        return struct.pack(">I4s", len(data)+8 | (0x40000000 if flag else 0), magic) + data
    original_type = next(data for magic,data in parts if magic == b"TYPE")
    # TYPE has the same section framing as TAG0. Retain the original TNA1 and
    # all original indices, including opaque types without a TBOD record.
    children, at = [], 8
    while at < len(original_type):
        size = struct.unpack_from(">I",original_type,at)[0] & 0x3fffffff
        if size < 8 or at + size > len(original_type):
            raise ValueError("Invalid Havok TYPE child")
        children.append((original_type[at+4:at+8],original_type[at:at+size]))
        at += size
    fstr = next(data[8:] for magic,data in children if magic == b"FSTR")
    names = fstr.decode("utf-8").split("\0")
    new_member_index = len(names)-1
    names[new_member_index] = "isBasePoseAnim"
    new_fstr = section(b"FSTR",fstr+b"isBasePoseAnim\0")
    writer = BinaryWriter(long_varints=True)
    type_indices = {id(info):i for i,info in enumerate(unpacker.hk_type_infos) if info is not None}
    def vi(value):
        if value is None:
            raise ValueError("Incomplete original Havok type definition")
        TagFilePacker.pack_var_int(writer,value)
    for index,info in enumerate(unpacker.hk_type_infos[1:],1):
        flags = info.tag_format_flags
        if flags is None:
            continue
        vi(index); vi(type_indices[id(info.parent_type_info)] if info.parent_type_info is not None else 0); vi(flags)
        for flag, values in ((TagFormatFlags.SubType,[info.tag_type_flags]),
                             (TagFormatFlags.Pointer,[info.pointer_type_index]),
                             (TagFormatFlags.Version,[info.version]),
                             (TagFormatFlags.ByteSize,[info.byte_size,info.alignment]),
                             (TagFormatFlags.AbstractValue,[info.abstract_value])):
            if flags & flag:
                if flag == TagFormatFlags.Pointer and info.pointer_type_index is None:
                    continue
                for value in values: vi(value)
        if flags & TagFormatFlags.Members:
            vi(len(info.members))
            for member in info.members:
                vi(new_member_index if member.name == "isBasePoseAnim" else names.index(member.name))
                vi(member.flags);vi(member.offset);vi(member.type_index)
        if flags & TagFormatFlags.Interfaces:
            vi(len(info.interfaces))
            for interface in info.interfaces:
                vi(interface.type_index);vi(interface.flags)
    new_body = section(b"TBDY",bytes(writer))
    type_body = []
    for magic,data in children:
        if magic == b"FSTR": data = new_fstr
        elif magic in (b"TBDY",b"TBOD"): data = new_body
        elif magic == b"THSH":
            hashes = bytearray(data)
            reader = BinaryReader(data[8:])
            for _ in range(TagFileUnpacker.unpack_var_int(reader)):
                index = TagFileUnpacker.unpack_var_int(reader)
                offset = reader.position + 8
                reader.read(4)
                if unpacker.hk_type_infos[index].name == "CustomManualSelectorGenerator":
                    struct.pack_into("<I",hashes,offset,NR_CMSG_HASH)
            data = bytes(hashes)
        type_body.append(data)
    converted_type = section(b"TYPE",b"".join(type_body),flag=False)
    if sum(magic == b"TYPE" for magic,_ in parts) != 1:
        raise ValueError("External Havok compendia require separate conversion")
    body = b"".join(converted_type if magic == b"TYPE" else data for magic,data in parts)
    return struct.pack(">I4s", len(body)+8, b"TAG0") + body, changes
