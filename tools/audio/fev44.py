"""FMOD Designer 4.44 RIFF event banks ('RIFF....FEV ' + FMT / LIST PROJ / LGCY / STRR), as DARK SOULS III ships them
(fdp_<chr>.fev): which waves each sound event can play.

Reverse-engineered on DS3 banks and validated per file (every check below must pass or the bank is rejected):
  STRR  u32 count, count u32 offsets, zero-terminated strings (event names, '/bank/def' sound definition names, ...)
  LGCY  the legacy FEV body. Sound definitions are stored in order as
          u32 name string index, u32 ?, u32 wave count, then per wave
          u32 type, u32 weight, u32 name length, 'bank/<bank>/<wave>.wav\\0', u32 bank index, u32 index in bank, u32 ms
        Events appear before the definitions as u32 8, u32 name string index ([a-z]\\d{9}), 16-byte GUID, ...; each
        sound instance in an event ends with  ff ff 00 00 01 00 <u16 kind> <u16 definition ordinal>.
Unlike DS1's FEV1 (tools/audio/ds1_fev.py) names are string-table indices and waves often carry designer names
(Bigdamage1.wav), so events cannot be resolved by name matching.
"""
import json
from pathlib import Path
import re
import struct
import sys

EVENT_NAME = re.compile(r"[a-z]\d{9}")


def chunks(data):
    out, pos = {}, 12
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
        if cid == b"LIST":
            pos += 12
            continue
        out.setdefault(cid.decode("latin1"), data[pos + 8:pos + 8 + size])
        pos += 8 + size + (size & 1)
    return out


def parse(path):
    data = Path(path).read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"FEV ":
        raise ValueError(f"{path}: not an FMOD 4.44 RIFF event bank")
    c = chunks(data)
    if "LGCY" not in c or "STRR" not in c:
        raise ValueError(f"{path}: no LGCY / STRR chunk")
    lg, st = c["LGCY"], c["STRR"]
    lg_offset = data.index(lg)
    n = struct.unpack_from("<I", st, 0)[0]
    offsets = struct.unpack_from(f"<{n}I", st, 4)
    base = 4 + 4 * n
    strings = [st[base + o:st.index(b"\0", base + o)].decode("latin1") for o in offsets]
    waves = []
    # Some shipped DS3 definitions retain absolute designer paths, including
    # E:/alienbrainWork/.../BANK/fdp_c6020/*.wav (Friede). Matching only a bank/
    # suffix fails the serialized-length check and shifts later ordinals.
    # Accept the complete printable, length-prefixed waveform string instead.
    for m in re.finditer(rb"[\x20-\x7e]+?\.wav\x00", lg, re.I):
        start = m.start()
        if struct.unpack_from("<I", lg, start - 4)[0] != m.end() - start:
            continue
        bank, index, ms = struct.unpack_from("<III", lg, m.end())
        kind, weight = struct.unpack_from('<II', lg, start - 12)
        original = m.group()[:-1].decode('latin1').replace('\\', '/')
        parts = original.split('/')
        owner = next((i for i, part in enumerate(parts) if part.lower() in ('bank', 'bank_dlc')), None)
        if owner is None:
            raise ValueError(f'{path}: waveform path has no bank owner: {original}')
        logical = 'bank/' + '/'.join(parts[owner + 1:])
        waves.append({"start": start - 12, "end": m.end() + 12, "file": logical, "bank": bank, "index": index, "ms": ms, "weight": weight})
    if not waves:
        raise ValueError(f"{path}: no wave entries")
    defs = []
    for w in waves:
        if defs and defs[-1]["end"] == w["start"]:
            defs[-1]["waves"].append(w)
            defs[-1]["end"] = w["end"]
        else:
            name_idx, _, count = struct.unpack_from("<III", lg, w["start"] - 12)
            defs.append({"name": strings[name_idx] if name_idx < n else f"#{name_idx}", "count": count, "waves": [w], "end": w["end"]})
    bad = [d["name"] for d in defs if d["count"] != len(d["waves"])]
    if bad:
        raise ValueError(f"{path}: sound definition wave counts do not match ({bad[:5]})")
    head = lg[:waves[0]["start"]]
    events = []
    for m in re.finditer(rb"\x08\x00\x00\x00(.{4}).{16}", head, re.S):
        idx = struct.unpack("<I", m.group(1))[0]
        if idx < n and EVENT_NAME.fullmatch(strings[idx]) and not any(e[0] <= m.start() < e[0] + 24 for e in events[-1:]):
            events.append((m.start(), strings[idx]))
    out, event_defs, unresolved = {}, {}, []
    for i, (pos, name) in enumerate(events):
        end = events[i + 1][0] if i + 1 < len(events) else len(head)
        ordinals = [struct.unpack_from("<HH", lg, pos + mm.end())[1] for mm in re.finditer(rb"\xff\xff\x00\x00\x01\x00", head[pos:end])]
        bad = [o for o in ordinals if o >= len(defs)]
        if bad:  # a marker-like byte run inside the event's own data (Friede's s000660266): not a definition reference
            unresolved.append({"event": name, "ordinals": bad, "definitions": len(defs)})
            ordinals = [o for o in ordinals if o < len(defs)]
        out.setdefault(name, [])
        event_defs[name] = list(dict.fromkeys(defs[o]['name'] for o in ordinals))
        for o in ordinals:
            for w in defs[o]["waves"]:
                if w["file"] not in out[name]:
                    out[name].append(w["file"])
    return {"bank": Path(path).stem, "definitions": {d["name"]: [w["file"] for w in d["waves"]] for d in defs}, "events": out,
            "event_definitions": event_defs, "unresolved": unresolved,
            "definition_weights": {d['name']: [w['weight'] for w in d['waves']] for d in defs},
            "definition_indices": {d['name']: [w['index'] + 1 for w in d['waves']] for d in defs},
            "definition_ranges": {d['name']: [[lg_offset + w['start'], lg_offset + w['end']] for w in d['waves']] for d in defs}}


if __name__ == "__main__":
    print(json.dumps(parse(sys.argv[1]), indent=1))
