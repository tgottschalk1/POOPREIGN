# Animation-id overlap between Daybreak's characters and our kept imports (all pairs, low threshold)
import sys,re,json,pickle
from pathlib import Path
R=Path('C:/GameMashups/NightreignBossMashup'); DB=Path('C:/GameMashups/Daybreak/Daybreak 2.1.9 Hotfix-1/mod/chr')
sys.path[:0]=[str(R/'tools/daybreak'),str(R/'tools/weapons'),str(R/'tools')]
from soulstruct.containers import Binder
def ids(d,m):
    s=set()
    for p in d.glob(f'{m}*.anibnd.dcx'):
        raw=bytearray(p.read_bytes()); k=raw.find(b'KRAK',0,0x60)
        if k>=0: raw[k+8]=6
        try: b=Binder.from_bytes(bytes(raw))
        except Exception as e: print('ERR',p.name,str(e)[:80]); continue
        for e in b.entries:
            n=e.name.replace('\\','/').split('/')[-1].lower()
            if n.endswith('.hkx') and re.match(r'a\d',n): s.add((n, len(e.data)))
    return s
keep=json.load(open(R/'data/daybreak/content.json',encoding='utf8'))['keep']
mine={}
for r in keep:
    m=r['model']
    if m and m not in mine and not r['game'].startswith(('Risk','Mine','Valh','HELL','Monster','TUNG','Granny')): mine[m]=(ids(R/'mod/chr',m),r['id'])
theirs={}
for p in sorted(DB.glob('c*.anibnd.dcx')):
    m=p.name[:5]
    if m!='c0000' and m not in theirs: theirs[m]=ids(DB,m)
print(len(mine),len(theirs))
for m,(a,i) in sorted(mine.items(),key=lambda x:x[1][1]):
    if not a: print('noanim',m,i); continue
    na={x[0] for x in a}; best=[]
    for t,b in theirs.items():
        nb={x[0] for x in b}
        if not nb: continue
        best.append((round(len(na&nb)/len(na|nb),2),round(len(na&nb)/min(len(na),len(nb)),2),len(na),len(nb),t))
    best.sort(reverse=True)
    if best and best[0][0]>=0.45: print(i,m,best[:3])
