"""Read actual Sekiro animation tagfiles with structurally checked type adapters.

No installed library files are changed. Stock soulstruct hk2016 definitions predate
the propertyBag layout used by these actual 20160200 files. Each candidate class
must pass the source compendium's size/alignment/inheritance/member checks.
This is a source reader, not permission to reuse a Sekiro behavior/physics graph.
"""
from dataclasses import dataclass
from contextlib import contextmanager
from soulstruct.havok.core import HKX
from soulstruct.havok.types import hk2016, hk2018
from soulstruct.havok.enums import TagDataType, MemberFlags
from soulstruct.havok.types.base import Member


def member_type_matches(defined, stored):
    # Generic wrappers expose their parameter through get_data_type(); named
    # pointer aliases (e.g. hkPropertyBag) omit it from Python __name__.
    name = defined.__name__.split("[")[0]
    if name == "hkStruct" and stored.py_name == "_T[N]":
        return (defined.length * defined.get_data_type().get_byte_size(True) == stored.get_parent_value("byte_size")
                and member_type_matches(defined.get_data_type(), stored.pointer_type_info))
    if name != stored.py_name:
        return False
    if stored.pointer_type_info is not None:
        if not hasattr(defined, "get_data_type"):
            return False
        return member_type_matches(defined.get_data_type(), stored.pointer_type_info)
    return True


@dataclass(slots=True, eq=False, repr=False, kw_only=True)
class hkDefaultPropertyBag(hk2018.hk):
    # Source compendium: two32-byte maps. 2018 adds an extra lock field (72B).
    alignment = 8
    byte_size = 64
    tag_type_flags = TagDataType.Class
    __tag_format_flags = 45
    __version = 1
    local_members = (
        Member(0, "propertyMap", hk2018.hkHashMap, MemberFlags.Protected),
        Member(32, "transientPropertyMap", hk2018.hkHashMap, MemberFlags.NotSerializable | MemberFlags.Protected),
    )
    members = local_members
    propertyMap: object
    transientPropertyMap: object = None


@contextmanager
def source_types(compendium):
    selected = {}
    audit = []
    for info in compendium.unpacker.hk_type_infos[1:]:
        if info.name in info.GENERIC_TYPE_NAMES:
            continue
        candidates = [hkDefaultPropertyBag] if info.py_name == "hkDefaultPropertyBag" else [
            getattr(hk2018, info.py_name, None), getattr(hk2016, info.py_name, None)]
        errors = []
        for candidate in candidates:
            if candidate is None:
                continue
            try:
                changes = info.check_py_class_match(candidate)
                # soulstruct's structural check currently omits member types.
                # Compare the expanded array/pointer/enum signatures ourselves.
                for defined, stored in zip(candidate.local_members, info.members):
                    if not member_type_matches(defined.type, stored.type_info):
                        raise ValueError(f"Member type differs: {info.name}.{defined.name}: "
                                         f"{defined.type.__name__} / {stored.type_info.get_full_py_name()}")
            except Exception as ex:
                errors.append(str(ex))
                continue
            selected[info.py_name] = candidate
            audit.append({"name": info.name, "reader": candidate.__module__, "size": info.byte_size,
                          "source_hash": info.hsh, "hash_override": changes.get("hsh")})
            break
        else:
            raise ValueError(f"Unreviewed Sekiro type {info.py_name}: {errors}")
    old = {name: getattr(hk2016, name, None) for name in selected}
    try:
        for name, candidate in selected.items():
            setattr(hk2016, name, candidate)
        yield audit
    finally:
        for name, candidate in old.items():
            if candidate is None:
                delattr(hk2016, name)
            else:
                setattr(hk2016, name, candidate)


def read_animation(path, compendium):
    return HKX.from_path(path, compendium=compendium)
