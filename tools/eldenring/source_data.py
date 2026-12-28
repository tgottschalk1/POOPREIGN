"""Read original ER encounter data without executing AI, events, or the mod.

MSB inspection intentionally reads only named model/character records and their
documented offsets. It does not pretend Soulstruct's complete v73 map reader
supports v74, rewrite headers, or emit game map files. Layout reference:
Smithbox cbd477a8fd6d436b3e011c8548e1de8fd8876918, MSBE/PartsParam.cs.
"""
from pathlib import Path
from functools import lru_cache
import re
import struct
import xml.etree.ElementTree as ET

from soulstruct.containers import Binder
from soulstruct.base.params.param import Param, TypedParam
from soulstruct.eldenring.params import paramdef
from soulstruct.dcx import decompress


def character_records(raw):
    data = decompress(raw)[0] if raw.startswith(b"DCX\0") else raw
    if data[:16] != struct.pack("<4sII??BB", b"MSB ", 1, 16, False, False, 1, 255):
        raise ValueError("Unsupported source MSB header")

    def unpack(fmt, position):
        if not 0 <= position <= len(data) - struct.calcsize("<" + fmt):
            raise ValueError("MSB pointer outside the original file")
        return struct.unpack_from("<" + fmt, data, position)

    def text(position):
        end = position
        while end + 2 <= len(data) and data[end:end + 2] != b"\0\0":
            end += 2
        if position < 0 or end + 2 > len(data):
            raise ValueError("Unterminated source MSB string")
        return data[position:end].decode("utf-16-le")

    sections, offset, seen = {}, 16, set()
    while offset:
        if offset in seen:
            raise ValueError("Cyclic MSB section offsets")
        seen.add(offset)
        version, count, name_at = unpack("iiq", offset)
        # MSBE section Version is stored data, not a file-format discriminator:
        # SoulsFormats reads it without an assertion. The pointer/header layout
        # above also occurs in retained older source-map sections.
        if not 1 <= version <= 74 or not 1 <= count < 1000000:
            raise ValueError(f"Unsupported MSB section version/count: {version}/{count}")
        offsets = unpack(f"{count}q", offset + 16)
        name = text(name_at)
        if name in sections:
            raise ValueError(f"Repeated MSB section {name}")
        sections[name] = offsets[:-1]
        offset = offsets[-1]
    models = [text(p + unpack("q", p)[0]) for p in sections["MODEL_PARAM_ST"]]
    records = []
    for p in sections["PARTS_PARAM_ST"]:
        subtype, = unpack("i", p + 12)
        if subtype not in (2, 10):  # Enemy, DummyEnemy
            continue
        model_index, = unpack("i", p + 20)
        entity_offset, type_offset = unpack("qq", p + 0x60)
        if not 0 <= model_index < len(models) or entity_offset <= 0 or type_offset <= 0:
            raise ValueError("Invalid source character offsets/model reference")
        model = models[model_index]
        # Retail maps also use DummyEnemy records for cutscene AEG props. Keep
        # their original MSB intact, but do not misidentify them as characters.
        if subtype == 10 and model.startswith("AEG"):
            continue
        if not re.fullmatch(r"c\d{4}", model):
            raise ValueError(f"Unexpected character model {model}")
        ai, npc, talk = unpack("iii", p + type_offset + 8)
        records.append({
            "name": text(p + unpack("q", p)[0]), "model": model,
            "dummy": subtype == 10,
            "entity_id": unpack("I", p + entity_offset)[0],
            "entity_groups": list(unpack("8I", p + entity_offset + 0x1c)),
            "npc_param": npc, "think_param": ai, "talk_id": talk,
            "position": list(unpack("3f", p + 0x20)),
            "rotation": list(unpack("3f", p + 0x2c)),
            "scale": list(unpack("3f", p + 0x38)),
            "special_effect_set_ids": list(unpack("4i", p + type_offset + 0x40)),
        })
    return records


def row_fields(row):
    values = row.get_binary_field_values()
    # Keep the names used by PARAMDEF/SoulsFormats, including bracketed arrays.
    return {internal.split(":")[0]: values[nickname]
            for internal, nickname in zip(row.get_internal_names(), row.get_binary_field_names())}


class SourceParams:
    def __init__(self, raw, workspace):
        binder = Binder.from_bytes(raw)
        self.regulation_version = int(binder.signature)
        self.entries = {e.stem: e for e in binder.entries}
        self.tables = {}
        self.workspace = Path(workspace)

    def table(self, name):
        if name not in self.tables:
            raw = self.entries[name].data
            row_type = getattr(paramdef, Param.detect_param_type(raw))
            self.tables[name] = TypedParam(row_type).from_bytes(raw)
        return self.tables[name]

    @lru_cache(maxsize=None)
    def fields(self, name, row_id):
        return row_fields(self.table(name)[row_id])

    @lru_cache(maxsize=None)
    def metadata(self, name):
        # Metadata uses the PARAMDEF type's filename, e.g. BulletParam rather
        # than the regulation binder's Bullet member.
        defs = self.workspace / "tools/smithbox/Assets/PARAM/ER/Defs"
        aliases = {"Bullet": "BulletParam", "SpEffectParam": "SpEffect",
                   "SpEffectVfxParam": "SpEffectVfx"}
        path = defs / f"{aliases.get(name, name)}.xml"
        if not path.exists():
            path = defs / f"{name.split('_')[0]}.xml"
        if not path.exists():
            return None
        kind = ET.parse(path).getroot().findtext("ParamType")
        meta_dir = defs.parent / "Param Meta"
        candidates = [meta_dir / (aliases.get(name, path.stem) + ".xml")]
        if not candidates[0].exists():
            candidates = [p for p in defs.glob("*.xml")
                          if ET.parse(p).getroot().findtext("ParamType") == kind]
            candidates = [meta_dir / p.name for p in candidates]
        return next((ET.parse(p).getroot().find("Field") for p in candidates if p.exists()), None)


def json_value(value):
    if isinstance(value, bytes):
        return {"encoding": "hex", "bytes": value.hex()}
    if isinstance(value, (tuple, list)):
        return [json_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): json_value(v) for k, v in value.items()}
    return value
