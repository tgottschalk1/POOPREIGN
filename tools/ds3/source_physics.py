"""Read DS3 PC physics using its embedded class offsets, without patching Soulstruct.

The shipped hk2014 classes assume a different compiler ABI for several shapes.
Only offsets/sizes declared by this file's own reflection metadata are adapted;
member types remain the installed reader's types. All adaptations are restored.
"""
from contextlib import contextmanager


@contextmanager
def read_physics(raw):
    from soulstruct.havok.packfile.unpacker import PackFileUnpacker
    from soulstruct.havok.types.base import Member
    from soulstruct.havok.enums import HavokModule
    from soulstruct.utilities.binary import BinaryReader

    metadata = PackFileUnpacker()
    metadata.unpack(BinaryReader(raw), types_only=True)
    if not metadata.hk_version.startswith('hk_2014') or not metadata.hk_type_infos:
        raise ValueError('Expected self-describing DS3 hk2014 PC physics')
    saved = {}
    try:
        for info in metadata.hk_type_infos:
            if info is None:
                continue
            try:
                cls = HavokModule.hk2014.get_type(info.name)
            except Exception:
                continue
            lookup = {m.name: m for m in cls.members}
            # C++ identifiers starting with a digit get a Python prefix.
            aliases = {'2dAng': 'ang2d'}
            fields = [(m, aliases.get(m.name, m.name)) for m in info.members]
            if not all(name in lookup for _, name in fields):
                continue
            saved[cls] = cls.local_members, cls.members, cls.byte_size
            cls.local_members = tuple(Member(m.offset, name, lookup[name].type,
                                             lookup[name].extra_flags) for m, name in fields)
            cls.byte_size = info.byte_size
        for cls in sorted(saved, key=lambda c: len(c.__mro__)):
            cls.members = tuple(m for parent in reversed(cls.__mro__)
                                for m in parent.__dict__.get('local_members', ()))
        reader = PackFileUnpacker()
        reader.unpack(BinaryReader(raw))
        yield reader.root
    finally:
        for cls, (local, members, size) in saved.items():
            cls.local_members, cls.members, cls.byte_size = local, members, size
