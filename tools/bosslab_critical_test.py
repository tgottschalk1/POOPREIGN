"""Observe real native criticals while supplying normal keyboard/mouse input.

Requires the selected character spawned, Buckler/dagger equipped, and Lab AI OFF.
Backstab mode requires the player already behind and within critical range.
Never writes character memory, HP, animations, or critical state.
"""
import argparse
import ctypes
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('folder', type=Path)
parser.add_argument('--mode', choices=['parry', 'backstab'], default='parry')
parser.add_argument('--label', required=True, help='Unique evidence filename, without extension')
args = parser.parse_args()
if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.label):
    parser.error('Evidence label must contain only letters, numbers, underscores or hyphens')
folder = args.folder.resolve()
boss_definition = json.loads((folder / 'boss.json').read_text())
policy = json.loads((folder / 'params.json').read_text())['critical']
mode = policy['mode']
if not policy['enabled'] or args.mode == 'backstab' and mode not in ('both', 'backstabbable'):
    parser.error('Character does not permit requested critical mechanic')
if args.mode == 'parry' and mode not in ('both', 'parryable'):
    parser.error('Character does not permit parrying')
source = json.loads((folder / 'critical.json').read_text())
thresholds = {clip['animation']: max(.02, clip['windows'][0][0] - .17)
              for clip in source['source_parry_windows']
              if set(clip['associated_judges']) & set(policy['parry_judges'])}
plugin = Path(os.environ.get('UM_PLUGIN', str(Path.home() / '.claude/plugins/cache/universal-modder/universal-modder/0.2.0')))
sys.path.insert(0, str(plugin))
from um.win import Drive, shot
log = (ROOT / 'logs/bosslab.log').read_text()
log = log[log.rfind('==== Nightreign Boss Lab'):]
pid = int(re.search(r' pid (\d+) \|', log)[1])
boss = int(re.findall(r'spawn #\d+: character (0x[0-9A-F]+)', log)[-1], 16)
spawns = re.findall(r'lab: (.+) spawned: NpcParam (\d+)', log)
if not spawns or int(spawns[-1][1]) != boss_definition['spawn']['npc_param']:
    parser.error('Live character differs from requested character')
states = re.findall(r'lab: boss controller (ON|OFF)', log)
if not states or states[-1] != 'OFF':
    parser.error('Start with Lab AI OFF')
k = ctypes.WinDLL('kernel32', use_last_error=True)
k.OpenProcess.restype = ctypes.c_void_p
k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_uint32]
k.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.CloseHandle.argtypes = [ctypes.c_void_p]
handle = k.OpenProcess(0x410, False, pid)
if not handle:
    raise ctypes.WinError(ctypes.get_last_error())


def read(address, fmt):
    data = ctypes.create_string_buffer(struct.calcsize(fmt))
    count = ctypes.c_size_t()
    if not k.ReadProcessMemory(handle, address, data, len(data), ctypes.byref(count)) or count.value != len(data):
        raise ctypes.WinError(ctypes.get_last_error())
    return struct.unpack(fmt, data.raw)


modules = read(boss + 0x1B8, '<Q')[0]
time_act = read(modules + 0x18, '<Q')[0]
data_module = read(modules, '<Q')[0]
physics = read(modules + 0x68, '<Q')[0]


def animation():
    index = read(time_act + 0xE8, '<I')[0]
    if index >= 10:
        return -1, 0
    for back in range(1, 11):
        entry = read(time_act + 0x20 + ((index + 10 - back) % 10) * 0x14, '<ifffI')
        if entry[4] == 1:
            return entry[0], entry[2]
    return -1, 0


drive = Drive('nightreign')
samples = []
started = time.monotonic()
reaction_started = None
last_clip = None
last_sample = None
sequence = 0
fired = set()
parry = paired = recovered = False
ai_enabled = False
try:
    drive.cmd('focus')
    drive.cmd('scanmode on')
    if args.mode == 'parry':
        drive.cmd('hold 0x78 100')
        ai_enabled = True
    else:
        drive.cmd('mdown 960 540')
        time.sleep(.12)
        drive.cmd('mup')
    while time.monotonic() - started < 40 or reaction_started is not None and time.monotonic() - reaction_started < 9:
        clip, current = animation()
        if clip < 0:
            time.sleep(.005)
            continue
        hp = read(data_module + 0x140, '<ii')
        key = clip, hp[0]
        if key != last_sample:
            sample = {'elapsed': round(time.monotonic() - started, 3), 'animation': clip,
                      'animation_time': round(current, 3), 'hp': hp[0], 'max_hp': hp[1],
                      'position': read(physics + 0x70, '<3f')}
            samples.append(sample)
            print(json.dumps(sample), flush=True)
            last_sample = key
        if clip != last_clip:
            sequence += 1
            last_clip = clip
        if args.mode == 'parry' and reaction_started is None and clip in thresholds and current >= thresholds[clip] and sequence not in fired:
            drive.cmd('hold 0x51 70')
            fired.add(sequence)
            print(f'PARRY INPUT: {clip} at {current:.3f}', flush=True)
        if args.mode == 'parry' and clip in (1500, 1510, 1520) and reaction_started is None:
            parry = True
            reaction_started = time.monotonic()
            time.sleep(.5)
            drive.cmd('mdown 960 540')
            time.sleep(.12)
            drive.cmd('mup')
        receivers = (2510, 2511) if args.mode == 'parry' else (2500, 2501)
        if clip in receivers:
            paired = True
            if reaction_started is None:
                reaction_started = time.monotonic()
        if paired and clip == 0 and hp[0] > 0:
            recovered = True
        if reaction_started is not None and time.monotonic() - reaction_started >= 9:
            break
        time.sleep(.005)
finally:
    if ai_enabled:
        drive.cmd('hold 0x78 100')
    drive.p.stdin.close()
    drive.p.wait(timeout=10)
    k.CloseHandle(handle)
    output = ROOT / 'logs' / args.label
    output.with_suffix('.json').write_text(json.dumps({'character': boss_definition['id'], 'mode': args.mode,
        'native_parry_observed': parry, 'paired_receiver_observed': paired,
        'nonlethal_idle_recovery_observed': recovered, 'samples': samples}, indent=2))
    shot(str(output.with_suffix('.png')), exe='nightreign.exe')
