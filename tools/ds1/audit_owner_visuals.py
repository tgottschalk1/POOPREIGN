"""Read-only seven-enemy DS1 visual audit. Evidence stays under extracted/.

Checks installed textures against original DDS bytes and material shaders against
Nightreign's actual shader list. Extracts secondary physics for diagnosis only.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import struct
import sys

from stage_visual_repairs import ROOT, OUT, sha

PROFILE = ROOT / 'extracted/ds1_owner_test_20261208/reader_profile'
os.environ['USERPROFILE'] = str(PROFILE)
sys.path.insert(0, str(ROOT / 'tools/convert'))
from soulstruct.containers import Binder
from sekiro_physics_audit import MetadataReader
from ds1_model_repair import TOOL

NAMES = ('GravelordNito', 'HumanityPhantom', 'Quelaag', 'Gwyndolin', 'BellGargoyles', 'BalderKnightSword', 'Gwyn')


def run(*args, env=None):
    result = subprocess.run(list(map(str, args)), cwd=ROOT, capture_output=True, encoding='utf-8', env=env)
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout


def main():
    dsr = Path(os.environ.get('DS1_GAME_DIR', 'C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED'))
    nr = ROOT / 'tools/NrTool/bin/out/NrTool.exe'
    OUT.mkdir(parents=True, exist_ok=True)
    run('dotnet', 'build', ROOT / 'tools/ds1/ModelRepair/ModelRepair.csproj', '-c', 'Release', '-o', TOOL.parent, '--no-restore')
    material_dump = run(nr, 'matbin', 'C[AMSN].matbin', 'C[AMSN]_e.matbin',
                        env={**os.environ, 'NR_MATBIN_ARCHIVE': str(ROOT / 'mod/material/allmaterial.matbinbnd.dcx')})
    (OUT / 'installed_native_materials.txt').write_text(material_dump)
    shader_names = {Path(n).stem.lower() for n in (ROOT / 'extracted/nightreign/shader/names.txt').read_text().split()}
    shaders = re.findall(r'\| shader (.*?) \| source', material_dump)
    assert len(shaders) == 2 and all(Path(s.replace('\\', '/')).stem.lower() in shader_names for s in shaders)
    result = {'status': 'OFFLINE_AUDITED_GAMEPLAY_PENDING', 'native_shaders_verified': shaders, 'models': {}}
    # Type100 is persistent FFX too. The previous audit omitted it and missed
    # Gwyn's actual sword fire (15371) and Quelaag's model fire (15280/16001).
    tae_cache = {name: json.loads((ROOT / 'extracted/ds1_owner_test_20261208' / name / 'tae.json').read_text()) for name in NAMES}
    wanted = {int(e['params']['FFX ID']) for tae in tae_cache.values() for a in tae for e in a['events']
              if e['type'] in (96, 100, 108, 109, 118) and int(e['params'].get('FFX ID', -1)) > 0}
    effects = {}
    for archive in sorted((dsr / 'sfx').glob('*.ffxbnd.dcx')):
        for entry in Binder.from_path(archive).entries:
            filename = Path(entry.name.replace('\\', '/')).name
            match = re.fullmatch(r'f(\d+)\.ffx', filename, re.I)
            if not match or int(match[1]) not in wanted:
                continue
            staged = OUT / 'source_ffx' / archive.name / filename
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(entry.data)
            effects.setdefault(str(int(match[1])), []).append({'archive': archive.name, 'entry': filename,
                'bytes': len(entry.data), 'version': struct.unpack_from('<H', entry.data, 6)[0],
                'sha256': sha(staged), 'staged': str(staged.relative_to(ROOT))})
    (OUT / 'source_effect_resources.json').write_text(json.dumps(effects, indent=2) + '\n')
    event_map = json.loads((ROOT / 'tools/convert/tae_event_map_ds1_nr.json').read_text())['events']
    for name in NAMES:
        boss = json.loads((ROOT / 'bosses/DarkSouls1' / name / 'boss.json').read_text())
        source = dsr / 'chr' / (boss['source']['chr'] + '.chrbnd.dcx')
        current = ROOT / 'mod/chr' / (boss['spawn']['model'] + '.chrbnd.dcx')
        work = OUT / name
        work.mkdir(exist_ok=True)
        audit = work / 'installed_audit.json'
        run(TOOL, '--visuals', source, current, current.with_name(boss['spawn']['model'] + '_h.texbnd.dcx'),
            dsr / 'mtd/Mtd.mtdbnd.dcx', audit)
        visual = json.loads(audit.read_text())
        used = [t for m in visual['materials'] for t in m['textures'] if t['slot'] in ('g_Diffuse', 'g_Bumpmap') and t['path']]
        assert all(t['installed'] and t['source_dds_equal'] for t in used), name
        assert visual['meshes'] == visual['installed_meshes'], name
        src_physics = []
        for entry in Binder.from_path(source).entries:
            if not entry.name.endswith('_c.hkx'):
                continue
            path = work / Path(entry.name.replace('\\', '/')).name
            path.write_bytes(entry.data)
            reader = MetadataReader(path, max_depth=64, include_identity=True)
            roots = [reader.decode(k, a) for item in reader.items if item for k, a, count in [item] if k.name == 'hkRootLevelContainer']
            assert len(roots) == 1
            (work / 'secondary_physics_source.json').write_text(json.dumps(roots[0]))
            for variant in roots[0]['namedVariants']:
                value = variant['variant']
                if value['__type'] != 'hkpPhysicsData':
                    continue
                for system in value['systems']:
                    src_physics.append({'class': value['__type'], 'bodies': len(system['rigidBodies']),
                        'constraints': len(system['constraints']), 'body_names': [b['name'] for b in system['rigidBodies']]})
        source_tae = tae_cache[name]
        event_ids = sorted({int(e['params']['FFX ID']) for a in source_tae for e in a['events']
                           if e['type'] in (96, 100, 108, 109, 118) and int(e['params'].get('FFX ID', -1)) > 0})
        result['models'][name] = {'source_model': boss['source']['chr'], 'installed_model': boss['spawn']['model'],
            'source_meshes': visual['meshes'], 'source_vertices': visual['vertices'],
            'installed_sha256': sha(current), 'diffuse_normal_bindings_equal_source_dds': len(used),
            'source_blended_materials_made_opaque': [m['index'] for m in visual['materials']
                if m['parameters']['g_BlendMode'] == 1 and m['current_mtd'] == 'C[AMSN].mtd'],
            'source_secondary_physics': src_physics,
            'source_effect_events': [{'animation': a['id'], **e} for a in source_tae for e in a['events'] if e['type'] in (96, 100, 108, 109, 118)],
            'direct_effect_resources': {str(i): effects.get(str(i), []) for i in event_ids},
            'effect_conversion': {str(i): event_map.get(str(i), {}) for i in (96, 100, 108, 109, 118)}}
        print(name, visual['meshes'], 'meshes;', len(used), 'source DDS bindings verified;', len(src_physics), 'secondary physics systems')
    (OUT / 'audit_summary.json').write_text(json.dumps(result, indent=2) + '\n')


if __name__ == '__main__':
    main()
