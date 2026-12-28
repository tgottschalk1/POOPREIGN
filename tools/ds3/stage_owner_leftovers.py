"""Incremental DS owner-note assets/data. Staging only; never launches or installs.

Run after any full rebuild of the affected characters. Uses installed binders
read-only to retain death mist, effects and unrelated combat/visual fixes.
"""
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'extracted/ds_leftovers_20261213'
NR = ROOT / 'tools/NrTool/bin/out/NrTool.exe'
TOOL = OUT / 'tool/OwnerLeftovers.exe'
sys.path.insert(0, str(ROOT / 'tools/ds3'))
import local_logging
local_logging.configure()
sys.path.insert(0, str(ROOT / 'tools/convert'))
from soulstruct.containers import Binder
from sekiro_physics_audit import MetadataReader


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(*args):
    result = subprocess.run(list(map(str, args)), cwd=ROOT, capture_output=True, encoding='utf-8', errors='replace')
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    write(OUT / 'receipt.json', {'status': 'STAGING_IN_PROGRESS'})
    run('dotnet', 'build', ROOT / 'tools/ds3/OwnerLeftovers/OwnerLeftovers.csproj', '-c', 'Release',
        '-o', TOOL.parent, '-p:BaseIntermediateOutputPath=' + str(OUT / 'obj') + '/', '--no-restore')
    receipt = {'status': 'STAGED_GAMEPLAY_PENDING', 'files': {}, 'guards': {}, 'findings': {}}

    def watched(path):
        receipt['guards'][path.relative_to(ROOT).as_posix()] = sha(path)
        return path

    def deliver(staged, target):
        if target.exists():
            watched(target)
        else:
            receipt['guards'][target.relative_to(ROOT).as_posix()] = None
        receipt['files'][target.relative_to(ROOT).as_posix()] = {
            'staged': staged.relative_to(ROOT).as_posix(), 'sha256': sha(staged)}

    package = OUT / 'package/chr'
    package.mkdir(parents=True, exist_ok=True)
    # Cloth fallback. Preserve geometry/materials and bind only the named
    # secondary cape chains to their existing animated attachment ancestor.
    for dst, source, pattern, skeleton_path in [
        ('c2560', 'c2560', r'^Cloth_[abcde]', ROOT / 'extracted/build/c2560-20261005-082659-309898/skeleton_ds1.json'),
        ('c6344', 'c2030', r'(?i)_(cape|sode)', ROOT / 'extracted/ds3/src/c2030/export/skeleton.json'),
        ('c6310', 'c6200', r'(?i)_mant', ROOT / 'extracted/ds3/src/c6200/export/skeleton.json'),
    ]:
        bones = read(skeleton_path)['bones']
        names = [b['name'] for b in bones]
        selected = {i for i, b in enumerate(bones) if re.search(pattern, b['name'])}
        mapping = {}
        for i in sorted(selected):
            parent = bones[i]['parent']
            while parent in selected:
                parent = bones[parent]['parent']
            if parent < 0:
                raise ValueError('Cloth has no attachment ancestor')
            mapping[names[i]] = names[parent]
        config = OUT / f'{dst}_cloth_map.json'
        write(config, mapping)
        live = watched(ROOT / f'mod/chr/{dst}.chrbnd.dcx')
        staged = package / live.name
        run(TOOL, 'cloth', live, config, staged, OUT / f'{dst}_cloth_report.json')
        deliver(staged, live)
        receipt['findings'][dst] = {'source': source, 'bound_chains': mapping,
            'limitation': 'Rigid attachment fallback; original cloth simulation is absent. Gael loses local cape flex, including authored mant motion.'}

    # Assassin: source is the old c2520 import, not a c95xx expansion model.
    work = ROOT / 'extracted/build/c2520-20261005-085132-310999'
    clips_dir = OUT / 'assassin_clips'
    clips_dir.mkdir(exist_ok=True)
    evidence = {}
    for cid in (2500, 2501):
        clip = read(work / f'anims/{cid}.json')
        before = copy.deepcopy(clip['root_motion'])
        clip['root_motion']['samples'] = [[0, 0, 0, 0] for _ in before['samples']]
        write(clips_dir / f'{cid}.json', clip)
        evidence[cid] = {'duration': clip['duration'], 'old_end': before['samples'][-1],
                         'new_max_root_sample': 0, 'spline_payload_unchanged': True}
    native = OUT / 'assassin_native'
    run(NR, 'nr-anims', clips_dir, 'c2520', native)
    # Replace the exact old division payloads only; do not rebuild its TAE/graph.
    clips = {f'a000_{cid:06d}.hkx': (native / f'a000_{cid:06d}.hkx').read_bytes() for cid in (2500, 2501)}
    found = set()
    for live in sorted((ROOT / 'mod/chr').glob('c2520*anibnd.dcx')):
        binder = Binder.from_path(live)
        modified = False
        for entry in binder.entries:
            name = entry.name.replace('\\', '/').split('/')[-1]
            if name not in clips:
                continue
            original = work / 'nr_anims' / name
            if entry.data != original.read_bytes():
                raise ValueError(f'{live.name}/{name}: source clip changed; review before restaging')
            entry.data = clips[name]
            found.add(name)
            modified = True
        if modified:
            staged = package / live.name
            watched(live)
            binder.write(staged)
            back = Binder.from_path(staged)
            original = Binder.from_path(live)
            assert all(e.data == next(x.data for x in original.entries if x.entry_id == e.entry_id)
                       for e in back.entries if e.name.replace('\\', '/').split('/')[-1] not in clips)
            deliver(staged, live)
    if found != set(clips):
        raise ValueError(f'Missing native backstab receiver payloads: {set(clips) - found}')
    write(OUT / 'assassin_anchor.json', {'id': 990, 'parent': 'Model_Dmy'})
    live = ROOT / 'mod/chr/c2520.chrbnd.dcx'
    staged = package / live.name
    watched(live)
    run(TOOL, 'anchor', live, OUT / 'assassin_anchor.json', staged, OUT / 'assassin_anchor_report.json')
    deliver(staged, live)
    tuning_path = ROOT / 'bosses/DarkSouls1/Assassin/params.json'
    tuning = read(watched(tuning_path))
    row = next(r for r in tuning['critical']['receiver_rows'] if r['kind'] == 'backstab')
    row['set']['defSorbDmyId'] = 990
    path = OUT / 'data/bosses/DarkSouls1/Assassin/params.json'
    write(path, tuning)
    deliver(path, tuning_path)
    # The original DS1 ThrowParam lives in the frozen pre-roster regulation.
    # Updating params.json alone would not change it in a combined rebuild.
    path = OUT / 'data/data/poopreign/ds_leftovers_amendments.json'
    write(path, {'comment': 'DS1 Assassin stationary backstab anchor; matching model/receiver clips must be installed together.',
                 'rows': [{'param': 'ThrowParam', 'id': row['id'], 'amend_existing': True,
                           'set': {'defSorbDmyId': 990}}]})
    deliver(path, ROOT / 'data/poopreign/ds_leftovers_amendments.json')
    receipt['findings']['assassin'] = evidence

    # Gundyr: source collision-mask0 is a RagdollParam.partsHitMaskNo gate,
    # NOT PWV.NPCPartGroupIndex (which selects damage groups). NR has no
    # RagdollParam table. Use the existing HP-carrying successor adapter with
    # separate body packages, rather than guessing at native bitfield semantics.
    live = watched(ROOT / 'mod/chr/c6300.chrbnd.dcx')
    binder = Binder.from_path(live)
    physics = OUT / 'gundyr_live.hkx'
    physics.write_bytes(next(e.data for e in binder.entries if e.entry_id == 300))
    reader = MetadataReader(physics)
    ragdolls = [reader.decode(kind, at) for item in reader.items if item
                for kind, at, count in [item] if kind.name == 'hknpRagdollData']
    assert len(ragdolls) == 1
    bodies = ragdolls[0]['bodyCinfos']
    names = [b['name'] for b in bodies]
    write(OUT / 'gundyr_body_names.json', names)
    if any((ROOT / 'mod/chr').glob('c6398*')) or (ROOT / 'extracted/sekiro/roster_specs/c6398.json').exists():
        raise ValueError('Private phase model c6398 is already occupied')
    # Clone exactly as NrTool.CloneChr: rename binder paths and behavior/BLF
    # character references; model/texture/animation payloads retain their names.
    for original in sorted((ROOT / 'mod/chr').glob('c6300*')):
        if not original.name.endswith('.dcx'):
            continue
        watched(original)
        clone = Binder.from_path(original)
        for entry in clone.entries:
            entry.path = entry.path.replace('c6300', 'c6398')
            ext = Path(entry.name).suffix.lower()
            if ext in ('.blf', '.txt') or ('.behbnd.' in original.name and ext == '.hkx'):
                entry.data = entry.data.replace(b'c6300', b'c6398')
        staged = package / original.name.replace('c6300', 'c6398')
        clone.write(staged)
        target = ROOT / 'mod/chr' / staged.name
        receipt['guards'][target.relative_to(ROOT).as_posix()] = None
        receipt['files'][target.relative_to(ROOT).as_posix()] = {'staged': staged.relative_to(ROOT).as_posix(), 'sha256': sha(staged)}
    # A copied audio/effect bundle keeps all original IDs and payload bytes.
    extras = [(p, ROOT / 'mod/audio/c6398' / p.name) for p in (ROOT / 'mod/audio/c6300').glob('*') if p.is_file()]
    effect = ROOT / 'mod/sfx/sfxbnd_c6300.ffxbnd.dcx'
    if effect.exists():
        extras.append((effect, ROOT / 'mod/sfx/sfxbnd_c6398.ffxbnd.dcx'))
    for original, target in extras:
        watched(original)
        staged = OUT / 'package' / target.relative_to(ROOT / 'mod')
        staged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, staged)
        receipt['guards'][target.relative_to(ROOT).as_posix()] = None
        receipt['files'][target.relative_to(ROOT).as_posix()] = {'staged': staged.relative_to(ROOT).as_posix(), 'sha256': sha(staged)}
    builds = sorted((ROOT / 'extracted/ds3/build').glob('c6300*/ragdoll_skin.json'), reverse=True)
    build = next(p.parent for p in builds if [b['name'] for b in read(p)['bodies']] == names)
    rag = read(build / 'ragdoll_skin.json')
    keep = [i for i, name in enumerate(names) if not name.startswith('Soul_')]
    assert keep == list(range(len(keep)))  # fail on changed body ordering
    removed_anim_bones = [s['b'] for s in rag['mappers'][1]['simple'] if s['a'] not in keep]
    rag['bodies'] = [b for i, b in enumerate(rag['bodies']) if i in keep]
    rag['ragdoll_skeleton']['bones'] = [b for i, b in enumerate(rag['ragdoll_skeleton']['bones']) if i in keep]
    rag['mappers'][0]['simple'] = [s for s in rag['mappers'][0]['simple'] if s['b'] in keep]
    rag['mappers'][1]['simple'] = [s for s in rag['mappers'][1]['simple'] if s['a'] in keep]
    rag['mappers'][1]['unmapped'] = sorted(set(rag['mappers'][1]['unmapped']) | set(removed_anim_bones))
    write(OUT / 'gundyr_human_ragdoll.json', rag)
    donor = build / 'donor/c4600.chrbnd.dcx.unpacked/c4600.hkx'
    physics = OUT / 'gundyr_human.hkx'
    run(NR, 'nr-ragdoll', donor, OUT / 'gundyr_human_ragdoll.json', build / 'skeleton.hkx', physics)
    fixed = OUT / 'gundyr_human_fixed.hkx'
    run(sys.executable, ROOT / 'tools/ds3/local_logging.py', ROOT / 'tools/convert/hk_fix_relarrays.py', physics, fixed, donor)
    staged = package / live.name
    shutil.copy2(live, staged)
    run(NR, 'binder-replace', staged, 300, fixed, 500, physics.with_suffix('.hkxpwv'))
    deliver(staged, live)
    boss_path = watched(ROOT / 'bosses/DarkSouls3/IudexGundyr/boss.json')
    ai_path = watched(boss_path.with_name('ai.json'))
    phase_ai = watched(boss_path.with_name('ai_phase2.json'))
    boss, ai = read(boss_path), read(ai_path)
    threshold = ai['phases'][0]['below_hp']
    phase = copy.deepcopy(boss)
    phase.update(id='ds3.iudex_gundyr_phase2', lab_hidden=True, encounter_role='phase')
    # Keep the same NPC/think rows: both bodies share one HP/damage budget,
    # including future scaling changes, and use the same behavior variation.
    phase['spawn']['model'] = 'c6398'
    phase['source']['anim_group'] = 1
    phase['controller']['config'] = 'ai.json'
    phase['intro'] = [1500]  # controller owns the complete transformation before attacking
    phase['notes'] = 'Original Iudex transformed phase; HP carried from phase1 through the existing successor adapter. Full serpent hurtboxes live only in c6398.'
    ai.pop('phases')
    boss['successor'] = {'id': phase['id'], 'at_hp_ratio': threshold, 'carry_hp': True,
                         'delay_s': 0, 'skip_death': True}
    for name, value in [('boss.json', boss), ('ai.json', ai)]:
        path = OUT / 'data/bosses/DarkSouls3/IudexGundyr' / name
        write(path, value)
        deliver(path, boss_path.with_name(name))
    for name, value in [('boss.json', phase), ('ai.json', read(phase_ai)),
                        ('animations.json', read(watched(boss_path.with_name('animations.json'))))]:
        target = ROOT / 'bosses/DarkSouls3/IudexGundyrPhase2' / name
        path = OUT / 'data' / target.relative_to(ROOT)
        write(path, value)
        receipt['guards'][target.relative_to(ROOT).as_posix()] = None
        receipt['files'][target.relative_to(ROOT).as_posix()] = {'staged': path.relative_to(ROOT).as_posix(), 'sha256': sha(path)}
    # Production loads the catalog instead of scanning boss folders. Register
    # the hidden dependency without rewriting any existing catalog entry.
    catalog_path = watched(ROOT / 'data/enemies.json')
    catalog = read(catalog_path)
    if any(e['id'] == phase['id'] for e in catalog['entries']):
        raise ValueError('Gundyr transformed phase is already registered')
    catalog['entries'].append({'id': phase['id'], 'display_name': phase['display_name'],
        'source_game': phase['source_game'], 'model': 'c6398', 'kind': phase['kind'],
        'origin': 'import', 'status': phase['status'], 'spawnable': True,
        'definition': 'bosses/DarkSouls3/IudexGundyrPhase2/boss.json'})
    path = OUT / 'data/data/enemies.json'
    write(path, catalog)
    deliver(path, catalog_path)
    receipt['files']['data/enemies.json']['operation'] = 'append_gundyr_phase'
    # Every imported catalog identity needs a scaling anchor, including hidden
    # dependencies. Share the parent's anchor and existing carried-pool budget.
    matches_path = watched(ROOT / 'data/scaling_matches.txt')
    matches = matches_path.read_text(encoding='utf-8-sig')
    lines = matches.splitlines(keepends=True)
    hits = 0
    for i, line in enumerate(lines):
        if not line.startswith('#') and len(line.split('|')) == 3 and 'ds3.iudex_gundyr' in line.split('|')[2].split():
            lines[i] = line.rstrip('\r\n') + ' ds3.iudex_gundyr_phase2\n'
            hits += 1
    assert hits == 1
    path = OUT / 'data/data/scaling_matches.txt'
    path.write_text(''.join(lines), encoding='utf-8')
    deliver(path, matches_path)
    receipt['findings']['gundyr'] = {'serpent_names': [n for n in names if n.startswith('Soul_')],
        'native_mechanism': 'c6300 human-only ragdoll; at55%HP successor c6398 keeps remaining HP, full original ragdoll, transition1500 and group1 AI',
        'source_phase_gate': 'm40 Event14005812: TAE10 -> SetCollisionMask bit0 On; initially Off in14005810',
        'limitation': 'Existing successor replacement adapter changes actor identity at55%HP instead of toggling source collision-mask0; transition/combat retest required.'}

    # Castle Pus of Man is the wyvern-foot parasite (mask23 only), not the
    # walking High Wall variant (masks12/16/20/23). Preserve that source model.
    # Group1 also needs judge700's spit, absent from the old native spec/TAE.
    # Keep the old FLVER, preserve its installed opacity/native mist events
    # in the rebuilt TAE, and pair the new graph with both variants'
    # animation request maps. Preserve the walking variant's owner-tuned AI.
    pus_build = ROOT / 'extracted/ds3/build/c6322-20261213-223155'
    payload = read(watched(pus_build / 'install_payload.json'))
    _, rebuilt_boss, rebuilt_ai, _ = payload['definitions']['ds3.pus_of_man_castle']
    folder = ROOT / 'bosses/DarkSouls3/PusOfManCastle'
    boss = read(watched(folder / 'boss.json'))
    watched(folder / 'ai.json')
    animations = read(watched(folder / 'animations.json'))['animations']
    available = {a['id'] for a in animations if a.get('request', 0) > 0}
    required = {rebuilt_ai[k] for k in ('idle', 'walk', 'run', 'death')}
    required.update(rebuilt_ai.get('turn', {}).values())
    required.update(a['animation'] for a in rebuilt_ai['attacks'].values())
    if not required <= available:
        raise ValueError(f'Castle group1 clips lack live request slots: {required - available}')
    for suffix in ('.behbnd.dcx', '.anibnd.dcx', '_div00.anibnd.dcx', '.chrbnd.dcx'):
        live = watched(ROOT / 'mod/chr' / ('c6322' + suffix))
        if suffix in ('.behbnd.dcx', '.anibnd.dcx'):
            original = watched(pus_build / 'package/chr' / live.name)
            staged = package / live.name
            shutil.copy2(original, staged)
            if suffix == '.anibnd.dcx':
                cfg = OUT / 'pus_deaths.json'
                write(cfg, {'base': str(live), 'ids': [10000, 1010000]})
                run(TOOL, 'preserve-deaths', staged, cfg, staged, OUT / 'pus_deaths_report.json')
            deliver(staged, live)
    live = ROOT / 'mod/sfx/sfxbnd_c6322.ffxbnd.dcx'
    original = watched(pus_build / 'package/sfx' / live.name)
    staged = OUT / 'package/sfx' / live.name
    staged.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(original, staged)
    deliver(staged, live)
    spec_path = ROOT / 'extracted/sekiro/roster_specs/c6322.json'
    spec = read(watched(spec_path))
    built_spec = read(watched(pus_build / 'spec.json'))
    old_keys = {(r['param'], r['id']) for r in spec['rows']}
    # Existing HP, melee damage, aim and status rows stay authored as before.
    added = [r for r in built_spec['rows'] if (r['param'], r['id']) not in old_keys]
    spec['rows'].extend(added)
    path = OUT / 'data/c6322.json'
    write(path, spec)
    deliver(path, spec_path)
    for variant_folder in ('PusOfMan', 'PusOfManCastle'):
        path = OUT / 'data/bosses/DarkSouls3' / variant_folder / 'animations.json'
        write(path, {'animations': payload['animations']})
        deliver(path, ROOT / 'bosses/DarkSouls3' / variant_folder / 'animations.json')
    boss['source']['anim_group'] = rebuilt_boss['source']['anim_group']
    assert boss['source']['anim_group'] == rebuilt_ai['source_group'] == 1
    boss['notes'] += ' Source 109110 is the legless wyvern-foot parasite (mask23 only); resident SpEffect5404 selects group1.'
    for name, value in [('boss.json', boss), ('ai.json', rebuilt_ai)]:
        path = OUT / 'data/bosses/DarkSouls3/PusOfManCastle' / name
        write(path, value)
        deliver(path, folder / name)
    receipt['findings']['pus_castle'] = {
        'source_npc': 109110, 'source_masks': [23], 'high_wall_masks': [12, 16, 20, 23],
        'effect': 5404, 'animIdOffset': 1000000, 'required_clips': sorted(required),
        'new_rows': [[r['param'], r['id']] for r in added],
        'source_attachment': 'm30_01 Event13015558/559 moves3010835/836 to wyvern3010830/831 dummy40/41',
        'limitation': 'Source-faithful standalone parasite has no humanoid legs; source wyvern is not part of this import.'}

    # Vomit: preserve damage/effects, restore authored non-homing scatter and
    # remove donor damping at distance0. The source has no pull/grab on this clip.
    sys.path.insert(0, str(ROOT / 'tools/ds2'))
    from ds2_common import params
    source = params('EnemyBulletParam')[150001210]
    spec_path = watched(ROOT / 'extracted/sekiro/roster_specs/c6404.json')
    spec = read(spec_path)
    behavior = next(r for r in spec['rows'] if r['param'] == 'BehaviorParam' and r['set'].get('behaviorJudgeId') == 97)
    bullet = next(r for r in spec['rows'] if r['param'] == 'Bullet' and r['id'] == behavior['set']['refId'])
    bullet['set'].update(homingAngle=0, isEnableAutoHoming=0, dist=60,
        shootAngleXMaxRandom=round(math.degrees(source['upDownAccuracy']), 1),
        shootAngleYMaxRandom=round(math.degrees(source['rightLeftAccuracy']), 1),
        damageDamp=0, spelDamageDamp=0, fireDamageDamp=0, thunderDamageDamp=0, darkDamageDamp=0)
    path = OUT / 'data/c6404.json'
    write(path, spec)
    deliver(path, spec_path)
    ai_path = watched(ROOT / 'bosses/DarkSouls2/CovetousDemon/ai.json')
    ai = read(ai_path)
    ai['attacks']['90012']['max'] = min(ai['attacks']['90012']['max'], 15.5)
    ai.setdefault('owner_fixes', []).append('2026-12-13 ds-leftovers: 65201010 is the three-volley vomit (9 globs), 403 source physical damage; non-homing 30-degree scatter restored in c6404 spec, range capped at15.5m for 5.5m/s x3s flight. No suction/pull in its source rows.')
    path = OUT / 'data/bosses/DarkSouls2/CovetousDemon/ai.json'
    write(path, ai)
    deliver(path, ai_path)
    receipt['findings']['covetous'] = {'clip': 65201010, 'source_bullet': 150001210,
        'source_damage': params('EnemyDamageParam')[150001210], 'source_shot': source,
        'native_bullet': bullet['id'], 'release_times_s': [3.6666667, 4.6666665, 5.633333]}
    for path, digest in receipt['guards'].items():
        if path == 'data/enemies.json':
            # Other roster workers update this catalog concurrently. The
            # installer merges only our new entry into their latest file.
            continue
        if (sha(ROOT / path) if (ROOT / path).exists() else None) != digest:
            raise RuntimeError(f'Input changed during staging: {path}')
    write(OUT / 'receipt.json', receipt)
    print(f'Staged {len(receipt["files"])} incremental files: {OUT}')


if __name__ == '__main__':
    main()
