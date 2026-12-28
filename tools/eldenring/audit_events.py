"""Compare every extracted boss event graph with native instruction metadata.

This does not execute, install or certify events. Matching opcodes/argument
widths are only one prerequisite; entities, flags, regions, parts, cinematics,
helper lifetime and custom encounter completion still require explicit binding.
"""
from collections import Counter
import struct

from repair_params import ROOT, WORK, read, write

TYPES={0:'B',1:'H',2:'I',3:'b',4:'h',5:'i',6:'f',8:'I'}


def main():
    definitions={(group['index'],ins['index']):ins
        for group in read(ROOT / 'extracted/research/encounters/nr-common.emedf.json')['main_classes']
        for ins in group['instrs']}
    report=dict(state='metadata_audit_only',encounters={},event_execution_implemented=False)
    for recipe in read(ROOT / 'content/eldenring/encounters.json')['encounters']:
        key=recipe['id'].split('.')[1]
        source=read(ROOT / 'extracted/eldenring/source/encounters' / key / 'events.json')
        maps=set(recipe.get('maps',[]))
        missing,layout,counts=Counter(),Counter(),Counter()
        event_count=0
        for map_id,graph in source.items():
            if maps and map_id not in maps:
                continue
            event_count+=len(graph['events'])
            for event in graph['events'].values():
                for ins in event['instructions']:
                    pair=(ins['bank'],ins['index'])
                    label=f'{pair[0]}[{pair[1]}]'
                    counts[label]+=1
                    native=definitions.get(pair)
                    if native is None:
                        missing[label]+=1
                        continue
                    if pair[0]==2000 and pair[1] in (0,6):
                        continue # event initialization has a variable argument tail
                    target=''.join(TYPES[arg['type']] for arg in native['args'])
                    original=ins['format']
                    old_widths=[struct.calcsize('<'+c) for c in original if c!='|']
                    new_widths=[struct.calcsize('<'+c) for c in target]
                    if old_widths!=new_widths:
                        layout[f'{label} {original} -> {target} ({native["name"]})']+=1
        report['encounters'][recipe['id']]=dict(events=event_count,instructions=sum(counts.values()),
            missing_native_opcodes=dict(missing),argument_width_differences=dict(layout),opcode_counts=dict(counts),
            blockers=['Manual debug actors have event entity ID 0; original entity/group references do not resolve.',
                'Source event flags/regions/assets and network ownership have not been rebound.',
                'Original progression/rewards must be replaced with the owning custom encounter completion signal.'])
        print(f"{recipe['id']}: {event_count} extracted events, {sum(missing.values())} instructions with absent opcode metadata, {sum(layout.values())} argument-width differences",flush=True)
    write(WORK / 'event_compatibility.json',report)


if __name__=='__main__':
    main()
