"""Schema-based PARAM data translation; no game or build tool invocation.

The row index layout follows Soulstruct's Param reader. Fields follow the
installed ER/NR PARAMDEFs, including packed bitfields. Existing row bodies can
be preserved byte-for-byte when appending new rows.
"""
from dataclasses import dataclass
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET

FORMATS = {"s8": "b", "u8": "B", "s16": "h", "u16": "H", "s32": "i", "u32": "I",
           "s64": "q", "u64": "Q", "f32": "f", "f64": "d", "b32": "I", "angle32": "f"}


@dataclass
class Field:
    name: str
    kind: str
    offset: int
    length: int = 1
    bit: int = 0
    width: int = 0
    default: object = 0


class Schema:
    def __init__(self, path, regulation_version=None):
        xml = ET.parse(path).getroot()
        self.param_type = xml.findtext("ParamType")
        self.fields = {}
        offset, unit_kind, used_bits, unit_offset = 0, None, 0, 0
        for node in xml.find("Fields"):
            if "FirstVersion" in node.attrib or "RemovedVersion" in node.attrib:
                if regulation_version is None:
                    raise ValueError(f"Version-gated PARAMDEF requires explicit version selection: {path}")
                if (int(node.attrib.get("FirstVersion", "0")) > regulation_version or
                        int(node.attrib.get("RemovedVersion", str(2**63))) <= regulation_version):
                    continue
            definition, *default = node.attrib["Def"].split("=", 1)
            match = re.fullmatch(r"\s*(\w+)\s+(\w+)(?:\[(\d+)\])?(?::(\d+))?\s*", definition)
            if not match:
                raise ValueError(f"Unsupported field definition {definition}")
            kind, name, count, bits = match.groups()
            count = int(count or 1)
            value = default[0].strip() if default else node.findtext("Default", "0")
            if kind in ("fixstr", "fixstrW", "dummy8"):
                value = b"" if kind == "dummy8" else ""
            else:
                value = float(value) if FORMATS.get(kind) in ("f", "d") else int(value, 0)
            if bits:
                if kind == "dummy8":
                    value = 0
                # Padding bits occupy the surrounding unsigned integer unit.
                bit_kind = "u8" if kind == "dummy8" else kind
                fmt = FORMATS[bit_kind]
                size = struct.calcsize("<" + fmt)
                width = int(bits)
                if unit_kind != fmt.lower() or used_bits + width > size * 8 or used_bits == 0:
                    unit_offset, unit_kind, used_bits = offset, fmt.lower(), 0
                    offset += size
                field = Field(name, bit_kind, unit_offset, 1, used_bits, width, value)
                used_bits += width
                if used_bits == size * 8:
                    unit_kind, used_bits = None, 0
            else:
                unit_kind, used_bits = None, 0
                field = Field(name, kind, offset, count, default=value)
                size = (2 if kind == "fixstrW" else 1) if kind in ("fixstr", "fixstrW", "dummy8") else struct.calcsize("<" + FORMATS[kind])
                offset += size * count
            if name in self.fields:
                raise ValueError(f"Duplicate schema field {name}")
            self.fields[name] = field
        self.size = offset

    def decode(self, raw):
        if len(raw) != self.size:
            raise ValueError(f"{self.param_type}: schema size {self.size}, row size {len(raw)}")
        result = {}
        for name, field in self.fields.items():
            if field.width:
                fmt = FORMATS[field.kind].upper()
                value = struct.unpack_from("<" + fmt, raw, field.offset)[0]
                result[name] = value >> field.bit & ((1 << field.width) - 1)
            elif field.kind == "dummy8":
                result[name] = raw[field.offset:field.offset + field.length]
            elif field.kind in ("fixstr", "fixstrW"):
                size = field.length * (2 if field.kind == "fixstrW" else 1)
                encoding = "utf-16-le" if field.kind == "fixstrW" else "shift_jis"
                result[name] = raw[field.offset:field.offset+size].decode(encoding).rstrip("\0")
            else:
                values = struct.unpack_from("<" + str(field.length) + FORMATS[field.kind], raw, field.offset)
                result[name] = values[0] if field.length == 1 else list(values)
        return result

    def encode(self, values, original=None):
        raw = bytearray(original if original is not None else bytes(self.size))
        if len(raw) != self.size:
            raise ValueError("Row body length differs from destination schema")
        for name, field in self.fields.items():
            if original is not None and name not in values:
                continue
            value = values.get(name, field.default)
            if field.width:
                value = int(value)
                if not 0 <= value < 1 << field.width:
                    raise ValueError(f"{name}: {value} does not fit {field.width} bits")
                fmt = FORMATS[field.kind].upper()
                current = struct.unpack_from("<" + fmt, raw, field.offset)[0]
                mask = ((1 << field.width) - 1) << field.bit
                struct.pack_into("<" + fmt, raw, field.offset, (current & ~mask) | value << field.bit)
            elif field.kind == "dummy8":
                if isinstance(value, dict):
                    value = bytes.fromhex(value["bytes"])
                if not isinstance(value, bytes):
                    value = bytes(field.length)
                raw[field.offset:field.offset+field.length] = value[:field.length].ljust(field.length, b"\0")
            elif field.kind in ("fixstr", "fixstrW"):
                size = field.length * (2 if field.kind == "fixstrW" else 1)
                encoding = "utf-16-le" if field.kind == "fixstrW" else "shift_jis"
                encoded = str(value).encode(encoding)
                if len(encoded) > size:
                    raise ValueError(f"String exceeds {name} field")
                raw[field.offset:field.offset+size] = encoded.ljust(size, b"\0")
            else:
                seq = value if isinstance(value, (list, tuple)) else [value] * field.length
                struct.pack_into("<" + str(field.length) + FORMATS[field.kind], raw, field.offset, *seq)
        return bytes(raw)


class Table:
    def __init__(self, data, schema):
        self.schema, self.header = schema, bytes(data[:0x40])
        if data[0x2c] != 0 or not data[0x2d] & 4:
            raise ValueError("Only little-endian 64-bit ER/NR PARAM row indices are supported")
        count = struct.unpack_from("<H", data, 10)[0]
        self.rows, self.names, self.unknown = {}, {}, {}
        for index in range(count):
            key, unknown, body, name = struct.unpack_from("<iiqq", data, 0x40 + index * 24)
            if body < 0x40 + count * 24 or body + schema.size > len(data):
                raise ValueError(f"Invalid PARAM body offset for {key}")
            if key in self.rows:
                raise ValueError(f"Duplicate PARAM row {key}; append cannot silently discard it")
            self.rows[key] = data[body:body+schema.size]
            self.unknown[key] = unknown
            if name:
                end = name
                while end + 2 <= len(data) and data[end:end+2] != b"\0\0":
                    end += 2
                if end + 2 > len(data):
                    raise ValueError("Unterminated PARAM row name")
                self.names[key] = data[name:end+2]
            else:
                self.names[key] = b""

def schema_for(root, game, table, regulation_version=None):
    folder = Path(root) / f"tools/smithbox/Assets/PARAM/{game}/Defs"
    aliases = {"Bullet": "BulletParam", "SpEffectParam": "SpEffect", "SpEffectVfxParam": "SpEffectVfx"} if game == "ER" else {}
    candidates = [aliases.get(table, table), table.split("_")[0], table + "Param",
                  table[:-5] if table.endswith("Param") else table]
    for candidate in candidates:
        if (path := folder / (candidate + ".xml")).exists():
            return Schema(path, regulation_version)
    raise FileNotFoundError(f"Missing {game} PARAMDEF for {table}")
