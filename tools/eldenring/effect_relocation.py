"""Typed, fixed-width relocation of reviewed original effect dependencies.

TAE layout follows the locally inspected SoulsFormats SDT reader. Walk the
animation and event pointer tables; never search/replace unrelated integers.
"""
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[2]


def rules():
    data = json.loads((ROOT / 'content/eldenring/effect_ids.json').read_text())
    if data['schema'] != 1:
        raise ValueError('Unsupported original effect relocation schema')
    return data


def events(raw):
    if len(raw) < 0x80 or raw[:4] != b'TAE ' or raw[4:8] != b'\0\0\0\xff' or struct.unpack_from('<I', raw, 8)[0] != 0x1000d:
        raise ValueError('Expected inspected little-endian 64-bit SDT TAE')

    def unpack(fmt, at):
        size = struct.calcsize('<' + fmt)
        if at < 0 or at + size > len(raw):
            raise ValueError('TAE pointer outside file')
        return struct.unpack_from('<' + fmt, raw, at)

    count, offset = unpack('iQ', 0x54)
    if not 0 <= count <= (len(raw) - offset) // 16:
        raise ValueError('Invalid TAE animation table')
    for index in range(count):
        animation, body = unpack('qQ', offset + index * 16)
        headers, groups, times, mini, n, ng, nt, zero = unpack('QQQQiiii', body)
        if zero or not 0 <= n <= (len(raw) - headers) // 24:
            raise ValueError('Invalid TAE event table')
        for event_index in range(n):
            start, end, data = unpack('QQQ', headers + event_index * 24)
            start_time, = unpack('f', start)
            end_time, = unpack('f', end)
            event_type, unknown, params = unpack('iiQ', data)
            if params not in (0, data + 16):
                raise ValueError('Unexpected TAE event parameter pointer')
            yield dict(animation=animation, index=event_index, type=event_type,
                       start=start_time, end=end_time, offset=data + 16)


def relocate_tae(raw, source_model, reverse=False):
    config = rules()
    selected = [r for r in config['tae'] if r['model'] == source_model]
    if not selected:
        return raw, []
    parsed = list(events(raw))
    output, changes = bytearray(raw), []
    for rule in selected:
        old, new = rule['effect'], config['effects'][str(rule['effect'])]
        if reverse:
            old, new = new, old
        found = []
        for event in parsed:
            # Only type 66 (ApplySpEffect) has been reviewed here. Its first
            # s32 is an effect ID; the next s32 and all timing remain untouched.
            if event['type'] != rule['event_type'] or rule['event_type'] != 66:
                continue
            if event['offset'] + 8 > len(raw):
                raise ValueError('Truncated ApplySpEffect parameters')
            effect, extra = struct.unpack_from('<ii', raw, event['offset'])
            if effect not in (old, new):
                continue
            if event['animation'] != rule['animation'] or extra != 0:
                raise ValueError('Effect caller closure differs from reviewed source animation')
            found.append(event)
            if effect == old:
                struct.pack_into('<i', output, event['offset'], new)
                changes.append(dict(**event, source=old, target=new))
        if len(found) != rule['count']:
            raise ValueError('Expected original effect caller was not found exactly once')
    return bytes(output), changes


def project_effect(source, table, name, old, config=None):
    config = rules() if config is None else config
    original = {k.split('[')[0]: v for k, v in source.fields(name, old).items()}
    donor = table.schema.decode(table.rows[old])
    values = {}
    neutral = {'physicsDiffence', 'magicDiffence', 'fireDiffence', 'thunderDiffence'}
    for field, value in original.items():
        if field not in table.schema.fields or field.startswith(('unknown', 'unk_', 'pad', 'reserve')) or table.schema.fields[field].kind == 'dummy8':
            continue
        if name == 'SpEffectParam' and (field in neutral or field == 'vitalSpotChangeRate'):
            expected = -1 if field == 'vitalSpotChangeRate' else 0
            if value != expected or donor[field] != 1:
                raise ValueError('Non-neutral source defense needs a separate adaptation')
            continue
        values[field] = value
    if name == 'SpEffectParam':
        values['vfxId'] = config['vfx'][str(values['vfxId'])]
    return values
