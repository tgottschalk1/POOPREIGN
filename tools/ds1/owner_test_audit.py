"""Offline DS1 owner-test evidence. Writes source data only below extracted/.

No conversion, installation, process control, or donor selection. The report
distinguishes source magic from the old Nightreign visual/aim substitutions.
"""
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
# Soulstruct initializes a log at import time. Give this offline audit a
# private profile so it never writes the owner's AppData configuration/log.
PROFILE = ROOT / 'extracted/ds1_owner_test_20261208/reader_profile'
(PROFILE / 'AppData/Roaming/soulstruct').mkdir(parents=True, exist_ok=True)
os.environ['USERPROFILE'] = str(PROFILE)
sys.path.insert(0, str(ROOT / 'tools/convert'))
from ds1_combat_export import main as export_combat
from soulstruct.containers import Binder
from soulstruct.flver import FLVER

DSR = Path(os.environ.get('DS1_GAME_DIR', 'C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED'))
OUT = ROOT / 'extracted/ds1_owner_test_20261208'
FOLDERS = ('Seath', 'DemonFiresage', 'Manus', 'Gwyndolin', 'SanctuaryGuardian',
           'SerpentMage', 'Gwyn', 'Quelaag', 'Pinwheel', 'GravelordNito',
           'HumanityPhantom', 'BellGargoyles', 'BalderKnightSword', 'IronGolem',
           'Hydra', 'BonewheelSkeleton', 'Sentinel', 'ArmoredTusk', 'Ornstein', 'Smough')


def read(path):
    return json.loads(re.sub(r'^\s*//.*$', '', path.read_text(encoding='utf-8-sig'), flags=re.M))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')


def model_summary(path):
    bnd = Binder.from_path(path)
    entry = next(e for e in bnd.entries if e.name.lower().endswith('.flver'))
    flver = FLVER.from_bytes(entry.data)
    meshes = []
    for mesh in flver.meshes:
        mat = mesh.material
        arrays = mesh.vertex_arrays
        meshes.append({'material': mat.name, 'shader': mat.mat_def_path,
                       'dynamic': mesh.is_dynamic, 'default_bone': mesh.default_bone_index,
                       'palette_size': len(mesh.bone_indices) if mesh.bone_indices is not None else 0,
                       'vertices': mesh.vertex_count,
                       'layout_fields': [list(a.array.dtype.names) for a in arrays],
                       'textures': {t.texture_type: PureWindowsPath(t.path).name for t in mat.textures}})
    return {'meshes': meshes, 'bones': len(flver.bones), 'vertices': sum(m['vertices'] for m in meshes)}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    reports, wanted = {}, set()
    for name in FOLDERS:
        folder = ROOT / 'bosses/DarkSouls1' / name
        boss = read(folder / 'boss.json')
        src = boss['source']['chr']
        work = OUT / name
        work.mkdir(exist_ok=True)
        combat_path = work / 'combat.json'
        if not combat_path.exists():
            export_combat(boss['source']['npc_param'], boss['source']['behavior_variation'], combat_path)
        tae_path = work / 'tae.json'
        if not tae_path.exists():
            subprocess.run([str(ROOT / 'tools/NrTool/bin/out/NrTool.exe'), 'tae-dump',
                            str(DSR / 'chr' / f'{src}.anibnd.dcx'), 'DS1', '--json', str(tae_path)],
                           cwd=ROOT / 'tools/smithbox', capture_output=True, check=True)
        combat, tae = read(combat_path), read(tae_path)
        effects = [{'animation': a['id'], **e} for a in tae for e in a['events']
                   if e['type'] in (96, 100, 108, 109, 118)]
        ids = {int(e['params']['FFX ID']) for e in effects if int(e['params'].get('FFX ID', -1)) > 0}
        bullets = combat['projectile_dependencies']['bullets']
        ids.update(int(b[k]) for b in bullets.values() for k in ('sfxId_Bullet', 'sfxId_Hit', 'sfxId_Flick') if b.get(k, -1) > 0)
        wanted.update(ids)
        params = read(folder / 'params.json')
        report = {'registry': boss['id'], 'source': src, 'direct_effect_ids': sorted(ids),
                  'source_effect_events': effects, 'projectile_adaptations': params.get('projectiles', {}),
                  'source_model': model_summary(DSR / 'chr' / f'{src}.chrbnd.dcx')}
        build = boss.get('pipeline', {}).get('build')
        if build and (ROOT / build / 'package/chr' / f"{boss['spawn']['model']}.chrbnd.dcx").exists():
            # Soulstruct does not support NR's >3 vertex streams. Keep that
            # diagnostic explicit rather than treating a reader failure as an invisible model.
            try:
                report['staged_model'] = model_summary(ROOT / build / 'package/chr' / f"{boss['spawn']['model']}.chrbnd.dcx")
            except Exception as error:
                report['staged_model_reader_limit'] = str(error)
        write(work / 'audit.json', report)
        reports[name] = report
        print(f"{name}: {len(bullets)} bullets; {len(ids)} direct effects; {len(report['source_model']['meshes'])} meshes", flush=True)
    resources = {}
    for path in sorted((DSR / 'sfx').glob('*.ffxbnd.dcx')):
        for entry in Binder.from_path(path).entries:
            name = PureWindowsPath(entry.name).name
            match = re.fullmatch(r'f(\d+)\.ffx', name, re.I)
            if not match or int(match[1]) not in wanted:
                continue
            effect = int(match[1])
            target = OUT / 'source_ffx' / path.name / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(entry.data)
            resources.setdefault(str(effect), []).append({'archive': path.name, 'entry': name,
                'sha256': hashlib.sha256(entry.data).hexdigest(), 'bytes': len(entry.data),
                'version': struct.unpack_from('<H', entry.data, 6)[0],
                'staged': str(target.relative_to(ROOT))})
    write(OUT / 'effect_resources.json', {'status': 'SOURCE_ONLY_NOT_CONVERTED', 'resources': resources,
        'missing': sorted(i for i in wanted if str(i) not in resources),
        'limitation': 'Direct FFX references only. FXR v1 graph, nested assets, shaders and runtime binding still need a source adapter.'})
    print(f'{len(resources)}/{len(wanted)} direct effects extracted with hashes; NOT runtime effects')


if __name__ == '__main__':
    main()
