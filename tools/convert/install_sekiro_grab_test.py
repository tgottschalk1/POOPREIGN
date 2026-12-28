"""Install a staged Ogre grab test with backups and rollback on installation failure.

This is experimental, not a finished import. --restore uses the exact manifest.
Never changes native game files or any other character definition.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "bosses/Sekiro/ChainedOgre"


def restore(backup):
    backup = backup.resolve()
    if not backup.is_relative_to(ROOT / "backups/sekiro_grabs"):
        raise ValueError("Backup must belong to this project's Ogre grab staging")
    for item in json.loads((backup/'manifest.json').read_text()):
        destination = (ROOT/item['destination']).resolve()
        if not destination.is_relative_to(ROOT/'mod'):
            raise ValueError('Manifest destination outside mod workspace')
        if item['existed']:
            shutil.copy2(backup/item['backup'],destination)
        elif destination.exists():
            destination.unlink()
    for name in ('boss.json','animations.json','ai_prototype.json'):
        shutil.copy2(backup/name,FOLDER/name)
    (FOLDER/'ai_grab_test.json').unlink(missing_ok=True)
    print('Restored previous Ogre combat and player archives')


def install(work, full_combat=False):
    work = work.resolve()
    if not work.is_relative_to(ROOT/'extracted/sekiro/build'):
        raise ValueError('Stage must belong to this project')
    report=json.loads((work/'build_report.json').read_text())
    if report['status']!='STAGED_NOT_INSTALLED':
        raise ValueError('Only a successful uninstalled stage may be installed')
    if hashlib.sha256((ROOT/'mod/regulation.bin').read_bytes()).hexdigest()!=report['base_sha256']:
        raise ValueError('Installed base changed; restage before installing')
    if json.loads((work/'owner_tae.json').read_text())['counts'].get('converted type 304 -> 304')!=2:
        raise ValueError('Original paired damage events missing')
    backup=ROOT/'backups/sekiro_grabs'/datetime.now().strftime('%Y%m%d-%H%M%S');backup.mkdir(parents=True)
    for name in ('boss.json','animations.json','ai_prototype.json'):shutil.copy2(FOLDER/name,backup/name)
    files={'regulation.bin':'mod/regulation.bin','player/c0000_a00_hi.anibnd.dcx':'mod/chr/c0000_a00_hi.anibnd.dcx',
           'player/c0000.anibnd.dcx':'mod/chr/c0000.anibnd.dcx','player/c0000.behbnd.dcx':'mod/chr/c0000.behbnd.dcx',
           'package/chr/c5020.anibnd.dcx':'mod/chr/c5020.anibnd.dcx','package/chr/c5020.behbnd.dcx':'mod/chr/c5020.behbnd.dcx'}
    manifest=[]
    for source,relative in files.items():
        destination=ROOT/relative;previous=backup/relative;previous.parent.mkdir(parents=True,exist_ok=True)
        if destination.exists():shutil.copy2(destination,previous)
        manifest.append({'destination':relative,'existed':destination.exists(),'backup':relative})
    (backup/'manifest.json').write_text(json.dumps(manifest,indent=2))
    try:
        for source,relative in files.items():
            shutil.copy2(work/source,ROOT/relative)
            if hashlib.sha256((work/source).read_bytes()).digest()!=hashlib.sha256((ROOT/relative).read_bytes()).digest():
                raise ValueError(f'Installed hash mismatch {relative}')
        requests=json.loads((work/'anim_requests.json').read_text())
        animations=json.loads((FOLDER/'animations.json').read_text())
        for animation in animations['animations']:animation['request']=requests.get(str(animation['id']),-1)
        families=tuple(base+offset for base in (4100,4110) for offset in range(4))
        for family in families:
            base=4100 if family<4110 else 4110
            source_id=100000000+base+(1 if family-base in (1,2) else 0)
            source=next(a for a in animations['animations'] if a['id']==source_id)
            animations['animations'].append({**source,'id':family,'request':-1,'label':f'Native paired state {family} (original group100)'})
        if '8700' in json.loads((work/'eventmap.json').read_text()).get('aliases',{}):
            source=next(a for a in animations['animations'] if a['id']==100008300)
            animations['animations'].append({**source,'id':8700,'request':-1,'label':'Native posture break (original source8300)'})
        (FOLDER/'animations.json').write_text(json.dumps(animations,indent=2)+'\n')
        ai=json.loads((FOLDER/'ai_prototype.json').read_text())
        ai['critical_reactions']=list(families)+[100004100,100004101,100004110,100004111]
        ai['attacks']['3005']={'animation':100003005,'min':0,'max':3.5}
        ai['bands']=[{'min_dist':0,'weights':{'3005':100}}]
        ai['comment']='TEMPORARY deterministic source grab test; restore full selection after verification'
        if full_combat:
            ranges={3000:4,3001:4,3002:3.8,3003:5.9,3004:9.6,3005:1.3,
                    3006:2,3007:8.5,3008:5.4,3011:4.2,3013:5.4,3014:9.4,
                    3015:4,3016:2,3017:2}
            ai['attacks']={str(key):{'animation':100000000+key,'min':0,'max':distance}
                           for key,distance in ranges.items()}
            ai['attacks']['3000'].update(combo=3015,combo_chance=50)
            ai['bands']=[
                {'min_dist':7,'weights':{'3004':200,'3007':50,'3014':100}},
                {'min_dist':5,'weights':{'3003':100,'3007':100,'3014':100}},
                {'min_dist':3,'weights':{'3000':100,'3001':100,'3002':100,'3003':100,'3008':100,'3011':100,'3013':100}},
                {'min_dist':1.3,'weights':{'3000':100,'3001':100,'3006':100,'3007':100,'3011':100,'3013':100,'3016':40,'3017':40}},
                {'min_dist':0,'weights':{'3005':200,'3006':200,'3011':100,'3008':50,'3016':40,'3017':40}}]
            ai['reactions']=[8700,100008200,100008300,100008301,100008900]
            ai['stagger']={'threshold':400,'reset_time':3,'clips':[100008300]}
            ai['comment']='All original released melee clips and both native paired grabs. Source range bands adapted to center distances; counter kicks provisionally weighted, HP-damage posture threshold adaptation. Full-fight certification pending.'
        (FOLDER/'ai_grab_test.json').write_text(json.dumps(ai,indent=2)+'\n')
        definition=json.loads((FOLDER/'boss.json').read_text())
        definition['controller']['config']='ai_grab_test.json';definition['status']='FULL_COMBAT_PENDING_TEST' if full_combat else 'GRAB_PROTOTYPE_PENDING_TEST'
        definition['notes']='Temporary original paired-grab test. Full combat/lifecycle completion gate NOT passed.'
        (FOLDER/'boss.json').write_text(json.dumps(definition,indent=2)+'\n')
        report.update(status='INSTALLED_FULL_COMBAT_PENDING_TEST' if full_combat else 'INSTALLED_GRAB_TEST_ONLY',backup=str(backup.relative_to(ROOT)))
        (work/'build_report.json').write_text(json.dumps(report,indent=2))
    except Exception:
        restore(backup)
        raise
    print('Installed Ogre-only paired prototype; rollback:',backup)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('path',type=Path);parser.add_argument('--restore',action='store_true')
    parser.add_argument('--full-combat',action='store_true')
    args=parser.parse_args();restore(args.path) if args.restore else install(args.path,args.full_combat)
