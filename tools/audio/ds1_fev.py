"""Minimal FMOD Designer FEV1 reader for DARK SOULS (REMASTERED) character sound banks.

Maps sound events (e.g. c537004001, the ID a DS1 TAE sound event plays) to the wave files of
the sound definition each event instance references. Reverse-engineered layout (validated on
character banks): events are listed by name in order; sound definitions follow, each as
'/<bank>/<name>' followed by its 'bank/<bank>/<wave>.wav' entries; inside an event record every
sound instance ends with  ff ff 00 00 01 00 <u16 kind> <u16 sounddef index>.
"""
import re
import struct
import sys
import json
from pathlib import Path

EVENT = re.compile(rb'[a-z]\d{9}')


def parse(path):
    data = Path(path).read_bytes()
    if data[:4] != b'FEV1':
        raise ValueError(f'{path}: not FEV1')
    bank = Path(path).stem
    # Definition ordinals include references owned by OTHER banks. Filtering the
    # definition table to this bank shifts every later ordinal (e.g. Firesage's
    # first definition belongs to frpg_c2230), turning grunts into weapon swings.
    # The preceding serialized string length distinguishes names from wave paths.
    defs = []
    for m in re.finditer(rb'(?<!bank)(/[\w\-]+/[\w .\-]+)\x00', data):
        if m.start() < 4 or struct.unpack_from('<I', data, m.start() - 4)[0] != len(m.group(1)) + 1:
            continue
        defs.append({'name': m.group(1).decode(), 'pos': m.start(), 'waves': []})
    weights, ranges = {}, {}
    for i, d in enumerate(defs):
        end = defs[i + 1]['pos'] if i + 1 < len(defs) else len(data)
        # Waves are 'bank/<wave bank>/<file>.wav'; the wave bank may differ from this event bank.
        d['waves'] = [f"{b.decode()}/{w.decode()}" for b, w in re.findall(rb'bank/([\w]+)/([\w.\-]+\.[Ww][Aa][Vv])', data[d['pos']:end])]
        entries = list(re.finditer(rb'bank/[\w]+/[\w.\-]+\.[Ww][Aa][Vv]\x00', data[d['pos']:end]))
        d['weights'] = []
        ranges[d['name']] = []
        for m in entries:
            pos = d['pos'] + m.start()
            kind, weight, size = struct.unpack_from('<III', data, pos - 12)
            if kind != 0 or size != len(m.group()):
                raise ValueError(f'{path}: unsupported wave entry in {d["name"]}')
            d['weights'].append(weight)
            ranges[d['name']].append([pos - 12, pos + len(m.group()) + 12])
        weights[d['name']] = d['weights']
    first_def = defs[0]['pos'] if defs else len(data)
    names = [(m.start(), m.group().decode()) for m in EVENT.finditer(data[:first_def])
             if data[m.start() - 4:m.start()] == struct.pack('<I', 11) or data[m.start() - 1:m.start()] in (b'\x0b', b'\x00')]
    events, event_defs = {}, {}
    for i, (pos, name) in enumerate(names):
        end = names[i + 1][0] if i + 1 < len(names) else first_def
        record = data[pos + len(name):end]
        idx = [struct.unpack_from('<HH', record, m.end())[1] for m in re.finditer(rb'\xff\xff\x00\x00\x01\x00', record)
               if m.end() + 4 <= len(record)]
        idx = [k for k in idx if k < len(defs)]
        events[name] = sorted({w for k in idx for w in defs[k]['waves']})
        event_defs[name] = list(dict.fromkeys(defs[k]['name'] for k in idx))
    return {'bank': bank, 'definitions': {d['name']: d['waves'] for d in defs}, 'events': events,
            'event_definitions': event_defs, 'definition_weights': weights, 'definition_ranges': ranges}


if __name__ == '__main__':
    print(json.dumps(parse(sys.argv[1]), indent=1))
