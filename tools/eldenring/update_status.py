"""Refresh only owned ER roster notes; preserve all spawn and encounter data."""
from datetime import datetime
import copy
import shutil

from install_bosslab import closed
from repair_params import ROOT, OUT, WORK, read, write, digest


def main():
    closed()
    receipt_path=OUT / 'bosslab_install.json'
    receipt=read(receipt_path)
    catalog_path=ROOT / 'data/enemies.json'
    catalog=read(catalog_path)
    original=copy.deepcopy(catalog)
    backup=WORK / ('status-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
    backup.mkdir()
    shutil.copy2(receipt_path,backup / receipt_path.name)
    shutil.copy2(catalog_path,backup / 'enemies.json')
    limitations=[
        'Manual original actor; full encounter is unfinished. Lab-only until original phase/helper and encounter ownership work is complete.',
        'Original native AI scripts and original source music are installed. See docs/ELDEN_RING_REPAIR_AUDIT.md for per-actor observed combat and open checks.',
        'Automatic source phases/helpers, conflicting shared effects, player grab dependencies and complete source audio remain under repair.',
        'Full visual fidelity, every attack, POI/field/Nightlord completion and multiplayer remain unverified.'
    ]
    changes=[]
    for entry in catalog['entries']:
        if not entry['id'].startswith('er.'):
            continue
        relative=entry['definition']
        path=ROOT / relative
        if relative not in receipt['files'] or digest(path)!=receipt['files'][relative]['installed']:
            raise RuntimeError('ER definition changed outside its owner: '+relative)
        before=read(path)
        after=copy.deepcopy(before)
        after.update(limitations=limitations,notes=' '.join(limitations))
        # Metadata updates must not quietly alter a character or its encounter.
        if {k:v for k,v in before.items() if k not in ('notes','limitations')}!={k:v for k,v in after.items() if k not in ('notes','limitations')}:
            raise RuntimeError('Non-note definition edit')
        changes.append((relative,after))
        entry['notes']=after['notes']
    if [{k:v for k,v in e.items() if k!='notes' or not e['id'].startswith('er.')} for e in catalog['entries']]!=[
        {k:v for k,v in e.items() if k!='notes' or not e['id'].startswith('er.')} for e in original['entries']]:
        raise RuntimeError('Non-note catalog edit')
    for relative,after in changes:
        path=ROOT / relative
        saved=backup / relative
        saved.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(path,saved)
        write(path,after)
        receipt['files'][relative]['installed']=digest(path)
    write(catalog_path,catalog)
    receipt['files']['data/enemies.json']['installed']=digest(catalog_path)
    write(receipt_path,receipt)
    print(f'Updated {len(changes)} owned ER notes; spawn identities, selection data and other rosters preserved')


if __name__=='__main__':
    main()
