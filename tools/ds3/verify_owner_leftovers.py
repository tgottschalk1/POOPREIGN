"""Offline checks of serialized staged assets and the overlaid boss registry."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

from install_owner_leftovers import ROOT, OUT, checked_files, merged_catalog
import local_logging
local_logging.configure()
sys.path.insert(0, str(ROOT / 'tools/convert'))
from soulstruct.containers import Binder
from sekiro_physics_audit import MetadataReader

NR = ROOT / 'tools/NrTool/bin/out/NrTool.exe'
WORK = OUT / 'validation'


def read(path):
    return json.loads(path.read_text())


def run(*args):
    result = subprocess.run(list(map(str, args)), cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout.strip()


def metadata(data, name, filename):
    path = WORK / filename
    path.write_bytes(data)
    reader = MetadataReader(path)
    entries = [reader.decode(k, at) for item in reader.items if item
               for k, at, count in [item] if k.name == name]
    assert len(entries) == 1, (name, len(entries))
    return entries[0]


def entries(path):
    return {e.entry_id: e for e in Binder.from_path(path).entries}


def main():
    files = checked_files()
    WORK.mkdir(parents=True, exist_ok=True)
    staged = dict(files)
    results = {}
    # Read the final native HKX, not just the intermediate JSON.
    live = ROOT / 'mod/chr/c2520_div00.anibnd.dcx'
    before, after = entries(live), entries(staged[live])
    count = 0
    for id_, entry in after.items():
        if entry.name.endswith(('a000_002500.hkx', 'a000_002501.hkx')):
            old = metadata(before[id_].data, 'hkaSplineCompressedAnimation', 'assassin_old.hkx')
            new = metadata(entry.data, 'hkaSplineCompressedAnimation', 'assassin_new.hkx')
            motion = new.pop('extractedMotion')
            old.pop('extractedMotion')
            assert old == new, 'Assassin spline/binding payload changed'
            assert all(v == 0 for sample in motion['referenceFrameSamples'] for v in sample)
            count += 1
        else:
            assert entry.data == before[id_].data
    assert count == 2
    results['assassin'] = '2 native receiver clips have zero extracted travel/yaw; spline payloads and unrelated entries preserved'
    amendment = read(staged[ROOT / 'data/poopreign/ds_leftovers_amendments.json'])
    assert amendment['rows'] == [{'param': 'ThrowParam', 'id': 11252000,
                                 'amend_existing': True, 'set': {'defSorbDmyId': 990}}]
    run(NR, 'param-check', staged[ROOT / 'data/poopreign/ds_leftovers_amendments.json'])
    # Both physics and PWV must have the same shortened body order.
    model = ROOT / 'mod/chr/c6300.chrbnd.dcx'
    original, human = entries(model), entries(staged[model])
    transformed = entries(staged[ROOT / 'mod/chr/c6398.chrbnd.dcx'])
    assert original[300].data == transformed[300].data
    assert original[500].data == transformed[500].data
    old = metadata(original[300].data, 'hknpRagdollData', 'gundyr_old.hkx')
    new = metadata(human[300].data, 'hknpRagdollData', 'gundyr_human.hkx')
    names = [b['name'] for b in new['bodyCinfos']]
    assert names == [b['name'] for b in old['bodyCinfos'] if not b['name'].startswith('Soul_')]
    assert len(names) == 9 and len(old['bodyCinfos']) == 20
    pwv = json.loads(run(OUT / 'tool/OwnerLeftovers.exe', 'pwv', staged[model]))
    assert len(pwv) == len(names)
    for id_, e in original.items():
        if id_ not in {300, 500}:
            assert human[id_].data == e.data
    results['gundyr'] = '9 human bodies/PWV entries; all 11 serpent bodies absent in phase1 and original physics retained in phase2'
    results['cloth'] = {}
    for model in ('c2560', 'c6344', 'c6310'):
        live = ROOT / f'mod/chr/{model}.chrbnd.dcx'
        old_path, new_path = WORK / f'{model}_old.json', WORK / f'{model}_new.json'
        run(NR, 'flver-mesh-dump', live, old_path)
        run(NR, 'flver-mesh-dump', staged[live], new_path)
        old, new = read(old_path), read(new_path)
        for key in old.keys() - {'bones'}:
            assert old[key] == new[key], (model, key)
        mapping = read(OUT / f'{model}_cloth_map.json')
        indices = {old['nodes'].index(a): old['nodes'].index(b) for a, b in mapping.items()}
        changed = 0
        for a, b, weights in zip(old['bones'], new['bones'], old['weights']):
            for i in range(4):
                expected = indices.get(a[i], a[i]) if weights[i] > 0 else a[i]
                assert b[i] == expected
                changed += b[i] != a[i]
        assert changed > 0
        before, after = entries(live), entries(staged[live])
        assert all(e.data == after[k].data for k, e in before.items() if k != 200)
        results['cloth'][model] = changed
    # Source rows and preserved native deaths are also read back by the builder.
    for model in ('c6322', 'c6404'):
        run(NR, 'param-check', staged[ROOT / f'extracted/sekiro/roster_specs/{model}.json'])
    results['pus_deaths'] = read(OUT / 'pus_deaths_report.json')
    pus = read(staged[ROOT / 'extracted/sekiro/roster_specs/c6322.json'])
    old = read(ROOT / 'extracted/sekiro/roster_specs/c6322.json')
    lookup = {(r['param'], r['id']): r for r in pus['rows']}
    assert all(lookup[(r['param'], r['id'])] == r for r in old['rows'])
    results['pus_added_rows'] = len(pus['rows']) - len(old['rows'])
    # Test the real C++ loader with staged definitions overlaid, never live files.
    fixture = WORK / 'bosses'
    for path in (ROOT / 'bosses').rglob('*.json'):
        target = fixture / path.relative_to(ROOT / 'bosses')
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    for target, source in files:
        if target.is_relative_to(ROOT / 'bosses'):
            dest = fixture / target.relative_to(ROOT / 'bosses')
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
    for relative in ('data/enemies.json', 'data/poopreign/native_roster.json'):
        target = ROOT / relative
        dest = WORK / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        if relative == 'data/enemies.json':
            dest.write_text(merged_catalog(staged[target]))
            current = read(target)['entries']
            assert read(dest)['entries'][:-1] == current
        else:
            shutil.copy2(staged.get(target, target), dest)
    results['registry'] = run(ROOT / 'build/RelWithDebInfo/BossControllerTests.exe', '--registry', fixture)
    sys.path.insert(0, str(ROOT / 'tools'))
    from scaling import matches
    from scaling.build import table
    from scaling import build as scaling_build
    definitions = scaling_build.universal_pools.definitions(WORK)
    names = {entry['ID']: entry['Name'] for entry in read(ROOT / 'tools/smithbox/Assets/Aliases/NR/Characters.json')}
    anchors = matches.load_matches(staged[ROOT / 'data/scaling_matches.txt'], definitions, names)
    phases = matches.phase_targets(read(ROOT / 'data/scaling_fights.json'), anchors, definitions,
        table(ROOT / 'extracted/nightreign/params/NpcParam.json'),
        table(ROOT / 'extracted/nightreign/params/SpEffectParam.json'))
    first, second = phases['ds3.iudex_gundyr'], phases['ds3.iudex_gundyr_phase2']
    assert first['hp'] == second['hp'] and abs(first['fraction'] + second['fraction'] - 1) < 1e-6
    assert definitions['ds3.iudex_gundyr']['spawn']['npc_param'] == definitions['ds3.iudex_gundyr_phase2']['spawn']['npc_param']
    results['gundyr_scaling'] = {'shared_max_hp': first['hp'], 'fought_fractions': [first['fraction'], second['fraction']]}
    # Confirm all watched live files still match after validation.
    checked_files()
    (WORK / 'report.json').write_text(json.dumps(results, indent=2) + '\n')
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
