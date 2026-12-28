"""real hits: damage that falls inside the attack's own hit windows (tae_events + spawn times); steady storm ticks dropped"""
import re,sys,json,glob,collections
R='C:/GameMashups/PoopreignSolo_src/'; U=json.load(open(R+'data/lotf_roster.json',encoding='utf8'))['units']; T=lambda s:sum(float(x)*m for x,m in zip(s.split(':'),(3600,60,1))); allm=[]
for k in [x for x in sys.argv[1:] if x!="-s"] or U:
    try: L=open(f'C:/GameMashups/PoopreignSoloTest/logs/hit_{k}.log',encoding='utf8',errors='replace').readlines()
    except FileNotFoundError: continue
    ev=json.load(open(sorted(glob.glob(R+f"extracted/lotf/build/{U[k]['dst']}-*"))[-1]+'/tae_events.json'))['animations']; W={}
    for a in U[k]['attacks']: W[a['clip']]=[(e['start'],e['end'],e['type']) for e in ev[str(U[k]['clips'][a['clip']]['id'])]['events'] if e['type'] in(1,2)]
    A=[];H=[]
    for l in L:
        if m:=re.match(r'\S+ (\S+) .*ai: lotf\.%s attacks: (\S+) at (\S+) m'%k,l): A.append((T(m[1]),m[2],float(m[3])))
        elif m:=re.match(r'\S+ (\S+) .*lab: player took (\d+)',l): H.append((T(m[1]),int(m[2])))
    storm=[v for v,n in collections.Counter(v for _,v in H).items() if n>=12 and "-s" in sys.argv]; res=collections.defaultdict(list)
    for t,a,d in A:
        w=W.get(a,[]); mel=[x for x in w if x[2]==1]; kind='' if mel else '*'
        got=[v for x,v in H if v not in storm and any(t+s-.05<=x<=t+e+(.2 if q==1 else 2.5) for s,e,q in (mel or w))]; res[a+kind].append((d,got[:4]))
    n=sum(len(v) for a,v in res.items() if W.get(a.strip('*'))); h=sum(bool(g) for a,v in res.items() if W.get(a.strip('*')) for _,g in v)
    print(f"{k:15}{h}/{n} storm {storm} | "+'  '.join(f"{a} "+','.join(f"{d}:{'+'.join(map(str,g)) or 'MISS'}" for d,g in v) for a,v in res.items() if W.get(a.strip('*'))))
