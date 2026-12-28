"""Read source collision geometry from self-describing Havok metadata.

No source-to-native binary copying and no installed library/type changes.
This audit exports exact primitive shapes/body placement for reviewed conversion.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from soulstruct.havok.tagfile.unpacker import TagFileUnpacker
from soulstruct.utilities.binary import BinaryReader

class MetadataReader:
    def __init__(self, path, max_depth=14, include_identity=False):
        self.max_depth = max_depth
        self.include_identity = include_identity
        self.data = Path(path).read_bytes()
        self.types = TagFileUnpacker()
        self.types.unpack(BinaryReader(self.data), types_only=True)
        top = self.sections(8, len(self.data))
        self.start, self.end = top['DATA']
        index_start, index_end = top['INDX']
        item_start, item_end = self.sections(index_start, index_end)['ITEM']
        self.items = []
        for at in range(item_start, item_end, 12):
            flags, offset, count = struct.unpack_from('<III', self.data, at)
            self.items.append(None if flags == 0 else (self.types.hk_type_infos[flags & 0xffffff], self.start + offset, count))

    def sections(self, start, end):
        result = {}
        while start < end:
            size = struct.unpack_from('>I', self.data, start)[0] & 0x3fffffff
            if size < 8 or start + size > end:
                raise ValueError('Invalid section bounds')
            name = self.data[start+4:start+8].decode('ascii')
            result[name] = (start+8, start+size)
            start += size
        return result

    def item(self, index):
        if index == 0:
            return None
        if not 0 < index < len(self.items) or self.items[index] is None:
            raise ValueError('Invalid item reference')
        return self.items[index]

    def decode(self, kind, at, depth=0):
        if depth > self.max_depth:
            return {'omitted': kind.name}
        size = kind.get_parent_value('byte_size')
        if at < self.start or at + size > self.end:
            raise ValueError('Invalid data bounds')
        flags = kind.get_parent_value('tag_type_flags')
        tag = flags & 0xff
        if tag == 2:
            return bool(self.data[at])
        if tag == 4:
            return int.from_bytes(self.data[at:at+size], 'little', signed=bool(flags & 0x200))
        if tag == 5:
            if size not in (2, 4, 8):
                raise ValueError('Unsupported float size')
            return struct.unpack_from({2:'<e', 4:'<f', 8:'<d'}[size], self.data, at)[0]
        if tag in (3, 131, 6, 8):
            index = struct.unpack_from('<I', self.data, at)[0]
            item = self.item(index)
            if item is None:
                return [] if tag == 8 else None
            concrete, target, count = item
            if tag in (3, 131):
                raw = self.data[target:target+count]
                if not raw.endswith(b'\0'):
                    raise ValueError('Unterminated source name')
                return raw[:-1].decode('utf-8')
            if tag == 8:
                stride = concrete.get_parent_value('byte_size')
                return [self.decode(concrete, target+i*stride, depth+1) for i in range(count)]
            return self.decode(concrete, target, depth+1)
        if tag == 40:
            count = flags >> 8
            schema = kind
            while schema.pointer_type_info is None and schema.parent_type_info is not None:
                schema = schema.parent_type_info
            element = schema.pointer_type_info
            stride = element.get_parent_value('byte_size')
            return [self.decode(element, at+i*stride, depth+1) for i in range(count)]
        if tag == 7:
            lineage = []
            parent = kind
            while parent is not None:
                lineage.append(parent)
                parent = parent.parent_type_info
            result = {'__type':kind.name}
            if self.include_identity:
                result['__source_address'] = at
            for schema in reversed(lineage):
                for member in schema.members:
                    if member.flags & 1:  # Havok NotSerializable
                        continue
                    result[member.name] = self.decode(member.type_info, at+member.offset, depth+1)
            return result
        if tag == 0:
            return None
        raise ValueError(f'Unsupported source type {kind.name}: {flags}')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    reader = MetadataReader(args.source)
    ragdolls = [reader.decode(kind, at) for item in reader.items if item is not None
                for kind, at, count in [item] if kind.name == 'hknpRagdollData']
    if len(ragdolls) != 1:
        raise ValueError('Expected one source ragdoll')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({'status':'SOURCE_AUDIT_NOT_NATIVE_PHYSICS',
        'source_sha256':hashlib.sha256(reader.data).hexdigest(), 'ragdoll':ragdolls[0]}, indent=2))
    print('Original source collision/body metadata exported:', args.output)

if __name__ == '__main__':
    main()
