"""Restore permanent source placement effects on isolated manual NPC rows.

MSB SpEffectSet references are absent from DebugChrCreator requests. Unused
resident slots reproduce these permanent, never-removed source placement effects.
This is separate from source phases, helpers and encounter event orchestration.
"""
import argparse
from pathlib import Path

from repair_params import ROOT, OUT, WORK, read, write, digest, tables, main as install_rows
from source_data import SourceParams


def plan():
    source = SourceParams((ROOT / 'extracted/eldenring/inspection/regulation.parambnd.dcx').read_bytes(),ROOT)
    installed = tables(ROOT / 'mod',('NpcParam','SpEffectParam'))
    mapping = read(OUT / 'native_package.json')['npc_map']
    entries = {e['id']:e for e in read(ROOT / 'data/enemies.json')['entries']}
    rows, expected, evidence = [],[],[]
    for id_, rule in read(ROOT / 'content/eldenring/map_effects.json')['actors'].items():
        definition = read(ROOT / entries[id_]['definition'])
        actor = definition['source_actor']
        key = definition['source_recipe'].split('#er.')[1]
        original = next(a for a in read(ROOT / 'extracted/eldenring/source/encounters' / key / 'manifest.json')['actors']
                        if a['entity_id']==rule['source_entity'])
        if actor['entity_id']!=rule['source_entity'] or actor['npc_param']!=rule['source_npc'] or original['npc_param']!=rule['source_npc']:
            raise ValueError('Source actor identity changed: '+id_)
        if rule['set'] not in original['special_effect_set_ids'] or rule['effect'] not in source.fields('SpEffectSetParam',rule['set']).values():
            raise ValueError('Placement effect is not in the actual source MSB set: '+id_)
        source_effect = source.fields('SpEffectParam',rule['effect'])
        if source_effect['effectEndurance']!=-1:
            raise ValueError('A timed effect cannot become a resident effect')
        native_effect = installed['SpEffectParam'].schema.decode(installed['SpEffectParam'].rows[rule['effect']])
        for name,value in source_effect.items():
            if name not in native_effect or name.startswith(('unknown','unk_','pad','reserve')) or installed['SpEffectParam'].schema.fields[name].kind=='dummy8':
                continue
            if name in ('physicsDiffence','magicDiffence','fireDiffence','thunderDiffence') and value==0 and native_effect[name]==1:
                continue
            if name=='vitalSpotChangeRate' and value==-1 and native_effect[name]==1:
                continue
            if value!=native_effect[name]:
                raise ValueError(f'Placement effect {rule["effect"]} has incompatible native field {name}')
        # Original map event code is retained as reference. Refuse resident
        # application when this actor's event graph explicitly removes it.
        evs=ROOT / 'extracted/eldenring/full_repair/source_events' / (key+'.evs.py')
        if not evs.exists() or f'RemoveSpecialEffect({rule["source_entity"]}, {rule["effect"]})' in evs.read_text():
            raise ValueError('Permanent placement effect needs event-aware application: '+id_)
        old = source.fields('NpcParam',rule['source_npc'])[rule['field']]
        npc = mapping[str(rule['source_npc'])]
        current = installed['NpcParam'].schema.decode(installed['NpcParam'].rows[npc])[rule['field']]
        if old!=-1 or current not in (-1,rule['effect']):
            raise ValueError('Declared resident slot is occupied: '+id_)
        if current!=rule['effect']:
            rows.append(dict(param='NpcParam',id=npc,amend_existing=True,set={rule['field']:rule['effect']}))
            expected.append(dict(param='NpcParam',id=npc,set={rule['field']:current}))
        evidence.append(dict(registry=id_,**rule,native_npc=npc,original_slot=old,permanent_effect=True))
    report=dict(rows=rows,expected=expected,evidence=evidence,input_regulation_sha256=digest(ROOT / 'mod/regulation.bin'))
    write(WORK / 'map_effect_rows.json',report)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install',action='store_true')
    args=parser.parse_args()
    report=plan()
    if report['rows']:
        install_rows(args.install,WORK / 'map_effect_rows.json')
    print(f"{len(report['evidence'])} original placement effects verified; {len(report['rows'])} private NPC amendments")
