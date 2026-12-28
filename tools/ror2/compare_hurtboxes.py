"""Source hurt boxes against the newest fitted capsules (extracted/ror2/build), matched by bone. Run from the project folder."""
import json,sys,math
from pathlib import Path
sys.path.insert(0,'tools/ror2')
import audit_hurtboxes as a
ros=json.loads(Path('data/ror2_roster.json').read_text(encoding='utf8'))['models']
latest={}
for x in sorted(Path('extracted/ror2/build').glob('*/ragdoll_source.json')): latest[x.parent.name.split('-')[0]]=x
def find(o):
    if isinstance(o,dict):
        if 'radius' in o: yield o
        for v in o.values(): yield from find(v)
    elif isinstance(o,list):
        for v in o: yield from find(v)
for k in (sys.argv[1:] or ros):
    try: src=a.boxes(k,ros[k])
    except Exception as e: print(k,'ERR',type(e).__name__,e); continue
    f=latest.get(ros[k]['dst'])
    caps={}
    if f:
        for c in find(json.loads(f.read_text(encoding='utf8'))):
            caps[str(c.get('name')).removeprefix('Ragdoll_').lower()]=c
    [b.update(bone=b['bone'].lower()) for b in src]; bones={b['bone'] for b in src}
    miss=sorted(b for b in bones if b not in caps); extra=len([b for b in caps if b not in bones])
    big=[]
    for b in src:
        c=caps.get(b['bone'])
        if c:
            w=sorted(b['size'])[1]/2
            if w>0 and not .6<c['radius']/w<1.6: big.append(f"{b['bone']} src r {w:.2f} ours {c['radius']:.2f}")
    print(f"{k:16} src {len(src):3} caps {len(caps):3} weak {[b['bone'] for b in src if b['weak']]} no capsule on {miss[:7]} ({len(miss)}) extra {extra} | off {len(big)}: {big[:4]}")
