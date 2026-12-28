import sys,json,collections; sys.path[:0]=['tools/daybreak']
from pathlib import Path
import encounters_stream as s
D=Path(__import__('os').environ.get('POOPREIGN_DST','C:/GameMashups/PoopreignDaybreak')); print('checking',D); R=s.Regulation(D/'mod'); G=s.Regulation(s.GAME)
sb=R.table('SmallBaseMapVariationParam'); lp=R.table('LotResultPlayAreaParam'); lots=R.table('LotResultSmallBaseAndSpot')
have=lambda n:any((q/f'map/mapstudio/m{n//100}_{n%100:02d}_00_00.msb.dcx').exists() for q in (D/'mod',s.DB,s.ROOT/'extracted/nightreign/native_encounters'))
b=collections.Counter(r[f'bossId{n}'] for r in lp.values() for n in(1,2))
print('night arenas used',len(b),'without row',[x for x in b if x not in sb],'without map',[x for x in b if not have(x)])
hk=json.load(open('data/daybreak/hk_arenas.json',encoding='utf8')); print('hk night layouts',{a['boss']:b[a['map']] for a in hk['night']})
gl=collections.Counter((r['smallBaseMapId'],r['variationId']) for r in lots.values()); print('hk evergaol variation lots',{k:v for k,v in gl.items() if k[0] in(4660,4670,4680)})
van={p.name for p in (s.ROOT/'extracted/nightreign/native_encounters/map/mapstudio').glob('*.msb.dcx')}; mine={p.name for p in (D/'mod/map/mapstudio').glob('*.msb.dcx')}
print('our maps',len(mine),'new numbers',len(mine-van),'m47-49 base-game maps replaced:',sorted(x for x in mine&van if x[:3] in('m47','m48','m49')))
w=R.table('EquipParamWeapon'); v=json.load(open('data/weapons/variants.json',encoding='utf8'))['weapons']; ids={x['id']:x for x in v}
print('fatalis rarity',{w[i]['rarity'] for i,x in ids.items() if x['mhw']['rarity']==12},'other variants',{(x['mhw']['rarity'],w[i]['rarity']) for i,x in ids.items() if x['mhw']['rarity']<12},'starters',{w[i]['rarity'] for i in w if 91020000<=i<92200000 and i not in ids and i not in G.table('EquipParamWeapon')})
c=json.load(open('data/daybreak/content.json',encoding='utf8')); dm=set(c['drop_models'])
print('dropped models packaged:',sorted({p.name[:5] for p in (D/'mod/chr').glob('c*.chrbnd.dcx')}&dm))
m=json.load(open(D/'data/poopreign/native_manifest.json',encoding='utf8')); reg={x['registry'] for e in m['encounters'] for x in e['members']}
print('dropped enemies placed:',sorted(reg&{r['id'] for r in c['drop']}),'| distinct imports placed',len(reg))
N=R.table('NpcParam'); f=[(N[x['npc']]['hp'],x['registry']) for e in m['encounters'] for x in e['members'] if x['registry'] in('mhw.fatalis','ds3.midir','mhw.great_jagras')]; print('final hp rows',sorted(set(f)))
