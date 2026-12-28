import json
import re
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALIASES = ROOT / 'tools/smithbox/Assets/Aliases'

def read(path):
    return json.loads(re.sub(r'^\s*//.*$', '', Path(path).read_text(), flags=re.M))

def main():
    raw = (ROOT/'extracted/nr/character_inventory.txt').read_bytes()
    inventory = raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8-sig')
    available = set(re.findall(r'/chr/(c\d{4})\.chrbnd',inventory))
    nr = {x['ID']:x for x in read(ALIASES/'NR/Characters.json')}
    er = {x['ID']:x['Name'] for x in read(ALIASES/'ER/Characters.json')}
    source = Path(os.environ.get('DS1_GAME_DIR','C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED'))/'chr'
    reviewed = {'Gaping Dragon':'c7700','Centipede Demon':'c7710','Artorias':'c7720','Knight Artorias':'c7720'}
    entries = []
    for chr_id in sorted(available):
        name = nr.get(chr_id,{}).get('Name',chr_id)
        game = 'Elden Ring' if er.get(chr_id) == name else 'Nightreign'
        if chr_id in reviewed.values(): game = 'Dark Souls 1'
        entries.append(dict(id='nr.'+chr_id,display_name=name,source_game=game,model=chr_id,
            kind='boss' if chr_id in reviewed.values() else 'unknown',origin='existing',status='DISCOVERED',spawnable=False,
            evidence=['Nightreign archive contains /chr/'+chr_id+'.chrbnd.dcx','Smithbox NR character alias'],
            notes='Asset exists; spawn params and runtime behavior not yet verified. Source classification from matching aliases where available.'))
    for a in read(ALIASES/'DS1R/Characters.json'):
        chr_id,name = a['ID'],a['Name']
        if not (source/(chr_id+'.chrbnd.dcx')).exists(): continue
        mapped = reviewed.get(name)
        entry = dict(id='ds1.'+chr_id,display_name=name,source_game='Dark Souls 1',source_chr=chr_id,
            kind='unknown',origin='import',status='DISCOVERED',spawnable=False,
            identity_review='uncertain',evidence=['Installed DSR character binder','Smithbox DSR character alias'])
        if mapped and mapped in available:
            entry.update(origin='existing',status='DUPLICATE',equivalent_to='nr.'+mapped,identity_review='confirmed_name_and_asset',
                notes='Use the shipped Nightreign version; no new import. Spawn row verification pending.')
        else:
            candidates=[x['ID'] for x in nr.values() if x['ID'] in available and x['Name'].lower()==name.lower()]
            entry['equivalence_candidates']=['nr.'+x for x in candidates]
            entry['notes']='Identity review required before import; shared generic names do not prove equivalent assets.'
        entries.append(entry)
    # Existing validated definitions override discovery records, not a separate menu list.
    for definition in (ROOT/'bosses').glob('*/*/boss.json'):
        b=read(definition)
        chr_id=b.get('source',{}).get('chr',b['spawn']['model'])
        remove='ds1.'+chr_id if 'source' in b else 'nr.'+chr_id
        entries=[e for e in entries if e['id']!=remove]
        entries.append(dict(id=b['id'],definition=definition.relative_to(ROOT).as_posix(),display_name=b['display_name'],
            source_game='Dark Souls 1' if 'source' in b else 'Elden Ring',kind='boss' if 'source' in b else 'enemy',
            origin='import' if 'source' in b else 'existing',status=b['status'].upper() if 'source' in b else 'EXISTING',spawnable=b.get('spawnable', b['status'].lower() in ('playable','complete')),
            source_chr=chr_id if 'source' in b else None,
            identity_review='reviewed',evidence=['Project import definition; runtime evidence tracked separately']))
    output=ROOT/'data/enemies.json'
    if output.exists():
        # Discovery must preserve curated identity reviews, runtime evidence and statuses.
        previous = {e['id']:e for e in read(output)['entries']}
        imported_sources = {e.get('source_chr') for e in previous.values() if e.get('definition')}
        entries = [e for e in entries if not (e['id'].startswith('ds1.c') and e.get('source_chr') in imported_sources)]
        for entry in entries:
            if entry['id'] in previous: entry.update(previous.pop(entry['id']))
        entries.extend(previous.values())
    output.write_text(json.dumps({'schema_version':1,'entries':entries},indent=2)+'\n')
    print(f'{len(entries)} entries -> {output}')

if __name__=='__main__': main()
