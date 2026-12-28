"""Inspect DS event gains with the owner's FMOD Ex libraries, without a game.

Standard property indices follow FMOD's public fmod_event.h:
https://github.com/thibaudcolas/icopter/blob/master/Classes/engine/sound/FMOD%20Libraries/Headers/fmod_event.h
Never estimate event gain by normalizing extracted PCM.
"""
import ctypes as c
import json
from functools import lru_cache
from pathlib import Path
import sys

from render_fmod_events import Renderer, P, I, S

ROOT = Path(__file__).resolve().parents[2]
DSR = Path('C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED')
PROPERTIES = {1: ('volume', c.c_float), 2: ('volume_randomization', c.c_float),
              5: ('pitch_semitones', c.c_float), 9: ('pitch_randomization_semitones', c.c_float),
              12: ('max_playbacks', I), 35: ('oneshot', I), 45: ('event_type', I), 48: ('will_terminate', I)}


class WaveBankInfo(c.Structure):
    _fields_ = [('name', c.c_char * 256), *[(n, I) for n in
                ('stream_refs', 'sample_refs', 'streams', 'max_streams', 'streams_in_use', 'stream_memory', 'sample_memory', 'type')]]


class EventInfo(c.Structure):
    _fields_ = [*[(n, I) for n in ('memory', 'position', 'length', 'channels', 'instances_active', 'max_banks')],
                ('banks', c.POINTER(WaveBankInfo)), ('project_id', c.c_uint), ('system_id', c.c_uint),
                ('audibility', c.c_float), ('num_instances', I), ('instances', P), ('guid', P)]


@lru_cache(maxsize=256)
def inspect(bank):
    renderer = Renderer(DSR)
    renderer.event.FMOD_EventProject_GetGroup.argtypes = [P, S, I, c.POINTER(P)]
    renderer.event.FMOD_Event_GetPropertyByIndex.argtypes = [P, I, P, I]
    renderer.event.FMOD_Event_GetNumParameters.argtypes = [P, c.POINTER(I)]
    renderer.event.FMOD_Event_GetParameterByIndex.argtypes = [P, I, c.POINTER(P)]
    renderer.event.FMOD_EventParameter_GetInfo.argtypes = [P, c.POINTER(I), c.POINTER(S)]
    renderer.event.FMOD_EventParameter_GetRange.argtypes = [P, c.POINTER(c.c_float), c.POINTER(c.c_float)]
    system, project, _ = renderer.open(Path(bank))
    try:
        rows = {}
        for name, path in renderer.groups(project).items():
            group, event = P(), P()
            code = renderer.event.FMOD_EventProject_GetGroup(project, '/'.join(path).encode(), 0, c.byref(group))
            if code:
                raise RuntimeError(f'Group {path}: FMOD {code}')
            renderer.call('EventGroup_GetEvent', group, name.encode(), 4, c.byref(event))
            props = {}
            for index, (key, datatype) in PROPERTIES.items():
                value = datatype()
                code = renderer.event.FMOD_Event_GetPropertyByIndex(event, index, c.byref(value), 1)
                if code:
                    raise RuntimeError(f'{name}/{key}: FMOD {code}')
                props[key] = value.value
            wave_banks = (WaveBankInfo * 128)()
            info = EventInfo(max_banks=128, banks=wave_banks)
            renderer.call('Event_GetInfo', event, None, None, c.byref(info))
            if not 0 <= info.max_banks <= 128:
                raise ValueError('FMOD returned invalid wave bank count')
            props['wave_banks'] = [wave_banks[k].name.decode() for k in range(info.max_banks)]
            count = I()
            code = renderer.event.FMOD_Event_GetNumParameters(event, c.byref(count))
            if code:
                raise RuntimeError(f'{name}/parameters: FMOD {code}')
            props['parameters'] = []
            for j in range(count.value):
                param, pi, pn, lo, hi = P(), I(), S(), c.c_float(), c.c_float()
                assert not renderer.event.FMOD_Event_GetParameterByIndex(event, j, c.byref(param))
                assert not renderer.event.FMOD_EventParameter_GetInfo(param, c.byref(pi), c.byref(pn))
                assert not renderer.event.FMOD_EventParameter_GetRange(param, c.byref(lo), c.byref(hi))
                props['parameters'].append(dict(name=pn.value.decode(), minimum=lo.value, maximum=hi.value))
            rows[name] = props
        return rows
    finally:
        renderer.call('EventSystem_Release', system)


if __name__ == '__main__':
    print(json.dumps(inspect(sys.argv[1]), indent=2))
