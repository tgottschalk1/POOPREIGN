"""Create a reviewed DS1 import definition without copying character-specific AI.

Source ranges are extracted from Lua listings; attack weights remain provisional.
This scaffolds IMPORTING entries, never certifies PLAYABLE or COMPLETE.
"""
import argparse
import ast
import json
import os
from pathlib import Path
import re
from ds1_texture_deps import discover
from mission_scope import check_new_import

ROOT = Path(__file__).resolve().parents[2]

def read(path):
    return json.loads(re.sub(r'^\s*//.*$', '', Path(path).read_text(), flags=re.M))

def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')

def source_ranges(listing):
    main = Path(listing).read_text().split('\n  == function')[0]
    match = re.search(r'locals (\[.*?\]) upvalues', main)
    if not match:
        raise ValueError('No source locals in Lua listing')
    names = ast.literal_eval(match[1])
    values = {}
    # Only accept the conventional initial numeric register assignments before
    # registering subgoals. Do not pretend to decompile arbitrary Lua behavior.
    for register, number in re.findall(r'LOADK r(\d+) (-?\d+(?:\.\d+)?)\s*$', main, re.M):
        index = int(register)
        if index < len(names) and names[index].startswith('Att') and names[index] not in values:
            values[names[index]] = float(number)
    attacks = {}
    for name, value in values.items():
        m = re.fullmatch(r'Att(\d+)_Dist_(min|max)', name)
        if m:
            attacks.setdefault(m[1], {})[m[2]] = value
    if not attacks or any(set(v) != {'min','max'} for v in attacks.values()):
        raise ValueError('Source attack ranges need manual review')
    return attacks

def main(a):
    catalog_path = ROOT / 'data/enemies.json'
    catalog = read(catalog_path)
    record = next(e for e in catalog['entries'] if e['id'] == a.registry_id)
    if record.get('equivalent_to') or record.get('equivalence_candidates'):
        raise ValueError('Resolve existing-asset identity candidates before scaffolding')
    if not a.reviewed_absent:
        raise ValueError('Explicit --reviewed-absent required after checking installed assets')
    src = record['source_chr']
    dst = a.destination or src
    if not re.fullmatch(r'c\d{4}', dst):
        raise ValueError('Destination must be cNNNN')
    check_new_import(ROOT, src)
    if any(e.get('model', e.get('spawn', {}).get('model')) == dst for e in catalog['entries'] if e is not record):
        raise ValueError('Destination model already registered')
    folder = (ROOT / 'bosses/DarkSouls1' / a.folder).resolve()
    if not folder.is_relative_to(ROOT / 'bosses/DarkSouls1'):
        raise ValueError('Invalid output folder')
    if folder.exists():
        raise ValueError('Refusing to overwrite an existing definition')
    template = ROOT / 'bosses/DarkSouls1/TaurusDemon'
    ids = {r['anim_id'] for r in read(a.inventory)}
    attacks = source_ranges(a.ai_listing)
    raw_attacks = attacks
    excluded = {str(i) for i in a.exclude_attack}
    if excluded - attacks.keys():
        raise ValueError('Excluded attack is not present in source ranges')
    # Signed rear-only ranges cannot be represented by the current front-facing
    # controller. Preserve source evidence but exclude those provisional actions.
    attacks = {i:v for i,v in attacks.items() if i not in excluded and v['min'] >= 0 and v['max'] > 0}
    if not attacks: raise ValueError('No supported forward attack ranges')
    if any(int(i) not in ids for i in attacks):
        raise ValueError('Source AI refers to unavailable attack clips')
    b = read(template / 'boss.json')
    new_id = 'ds1.' + re.sub(r'[^a-z0-9]+', '_', record['display_name'].lower()).strip('_')
    number = int(dst[1:]); param = number * 10000
    b.update(id=new_id, display_name=record['display_name'], status='importing', spawnable=False,
             health_bar_name=record['display_name'], notes='Source conversion pending; source ranges with provisional equal attack weights. No runtime certification.')
    b['source'] = dict(chr=src, npc_param=a.npc, think_param=a.think if a.think is not None else a.goal, battle_goal=a.goal, behavior_variation=a.variation)
    b['spawn'].update(model=dst, npc_param=param, think_param=param)
    b['pipeline'] = {'status':'IMPORTING'}
    b['test_arena']['spawn_distance_m'] = a.spawn_distance if a.spawn_distance is not None else (4 if a.kind == 'enemy' else 16)
    if a.texture_source: b['import']['texture_sources'] = a.texture_source
    params = read(template / 'params.json')
    params.update(comment='Independent imported rows. HP/poise tuning provisional.', name=b['display_name'], npc_id=param, think_id=param,
                  behavior_variation=(number*10 if dst != src else a.variation), atk_base=number*1000, hp=a.hp, poise=a.poise)
    b['import']['required_animations'] = 'controller'
    graph = read(template / 'graph_map.json')
    graph['roles'] = {k:v for k,v in graph['roles'].items() if v['to'] in ids}
    graph['comment'] = 'Shared DS1 locomotion conventions; only source-present roles retained. All other clips use spare forced request slots.'
    ai = read(template / 'ai.json')
    ai.pop('leap', None)
    if excluded:
        ai['source_excluded_attacks'] = sorted(map(int, excluded))
    ai.update(comment='Ranges extracted from original DS1 Lua initialization. Equal attack weights and generic reposition are PROVISIONAL; review source Activate/combo logic before PLAYABLE.',
              source_attack_ranges=raw_attacks, attacks=attacks, bands=[{'min_dist':0,'weights':{i:1 for i in attacks}}],
              reposition_odds={i:30 for i in attacks}, reactions=sorted(i for i in ids if 1500 <= i < 2200))
    if ai['reposition']['step_back'] not in ids:
        if 201 not in ids:
            raise ValueError('Source lacks step-back and backward-walk clips; configure locomotion manually')
        ai['reposition']['step_back'] = 201
        ai['comment'] += ' Source has no conventional step-back clip701; backward walk201 is a provisional substitute.'
    needed = {0, ai['death'], ai['walk'], ai['run'], *ai['turn'].values()}
    needed.update(ai['reposition'][k] for k in ('step_back','strafe_left','strafe_right','leave'))
    if missing := needed - ids:
        raise ValueError(f'Source lacks required controller clips: {sorted(missing)}; configure locomotion manually')
    installation = Path(os.environ.get('DS1_GAME_DIR', 'C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED'))
    dependencies = discover(installation, src)
    if dependencies['unresolved'] and not a.texture_source:
        raise ValueError(f"Unresolved source textures: {dependencies['unresolved']}; provide reviewed texture sources")
    sources = list(a.texture_source or [])
    sources.extend(s for s in dependencies['texture_sources'] if s not in sources)
    if sources: b['import']['texture_sources'] = sources
    folder.mkdir(parents=True)
    for name, value in [('boss.json', b),('params.json',params),('graph_map.json',graph),('ai.json',ai),
                        ('rig_map.json',read(template/'rig_map.json')),
                        ('anim_purposes.json',{'animations':{},'category_by_range':[{'from':3000,'to':3999,'category':'attack'}]})]:
        write(folder/name,value)
    record.update(id=new_id, definition=folder.relative_to(ROOT).as_posix()+'/boss.json', kind=a.kind,
                  status='IMPORTING', spawnable=False, identity_review='reviewed_absent', notes=b['notes'])
    record.setdefault('evidence', []).append('Scaffold verified source material texture dependencies; unresolved: ' + str(dependencies['unresolved']))
    write(catalog_path,catalog)
    print(folder)

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('registry_id'); p.add_argument('folder'); p.add_argument('inventory'); p.add_argument('ai_listing')
    p.add_argument('--npc',type=int,required=True); p.add_argument('--goal',type=int,required=True)
    p.add_argument('--think',type=int,help='Source think row when it differs from battle goal ID')
    p.add_argument('--variation',type=int,required=True); p.add_argument('--hp',type=int,required=True)
    p.add_argument('--poise',type=float,default=0,help='Explicit provisional poise; defaults to zero, never inherits Taurus tuning')
    p.add_argument('--spawn-distance',type=float,help='Lab distance in metres; defaults to 4 for enemies, 16 for bosses')
    p.add_argument('--kind',choices=['boss','enemy'],required=True)
    p.add_argument('--texture-source',action='append'); p.add_argument('--reviewed-absent',action='store_true')
    p.add_argument('--destination', help='Reviewed unused target cNNNN when source identity collides')
    p.add_argument('--exclude-attack', type=int, action='append', default=[],
                   help='Exclude an explicitly reviewed unused/unsupported source range; retains original evidence')
    main(p.parse_args())
