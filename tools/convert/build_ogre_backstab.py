"""Stage original Ogre deathblow poses on the tested native backstab protocol."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import os
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[2]
TOOL=ROOT/'tools/NrTool/bin/out/NrTool.exe'
FOLDER=ROOT/'bosses/Sekiro/ChainedOgre'
# The donor is Nightreign's own c4350 TAE. It used to be read from a timestamped work directory of the 2026-10-05
# build, which no longer exists on a clean checkout (docs/DS2_CLEAN_CHECKOUT_RECOVERY.md). Resolution order now:
# --donor, then the historical path if it is still there (unchanged behaviour for an old workspace), then a cached
# re-extraction from the installed game. Nothing is invented: all three are the same source file.
LEGACY_DONOR=ROOT/'extracted/build/c2520-20261005-085132-310999/behavior_donor/c4350.anibnd.dcx.unpacked/c4350.tae'
DONOR_CACHE=ROOT/'extracted/sekiro/native_backstab_donor'

def resolve_donor(explicit=None):
    if explicit:
        p=Path(explicit)
        if not p.is_file():raise SystemExit(f'--donor {p} does not exist')
        return p
    if LEGACY_DONOR.is_file():return LEGACY_DONOR
    cached=DONOR_CACHE/'c4350.anibnd.dcx.unpacked/c4350.tae'
    if cached.is_file():return cached
    if not TOOL.is_file():
        raise SystemExit(f'{TOOL} is missing: build NrTool first (see docs/DS2_CLEAN_CHECKOUT_RECOVERY.md)')
    DONOR_CACHE.mkdir(parents=True,exist_ok=True)
    result=subprocess.run([str(TOOL),'extract','/chr/c4350.anibnd.dcx',str(DONOR_CACHE)],cwd=ROOT,
                          env={**os.environ,'MSYS_NO_PATHCONV':'1'},capture_output=True,text=True)
    if result.returncode or not cached.is_file():
        raise SystemExit('could not extract the native backstab donor /chr/c4350.anibnd.dcx from the installed '
                         f'Nightreign (set NR_GAME_DIR, or pass --donor):\n{(result.stdout+result.stderr)[-800:]}')
    return cached

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install',action='store_true')
    parser.add_argument('--donor', help='explicit native c4350.tae donor (default: the historical work dir, else re-extract from the installed game)')
    parser.add_argument('--params-only', action='store_true', help='append only ThrowParam 11502000 (the frozen-base row); skip the receiver asset work, which needs an installed mod/chr/c5020')
    parser.add_argument('--repair-observed-aliases', action='store_true', help='Repair already-installed receiver runtime TAE aliases without retiming source events twice')
    args=parser.parse_args()
    work=ROOT/'extracted/sekiro/build'/datetime.now().strftime('backstab-c5020-%Y%m%d-%H%M%S')
    work.mkdir(parents=True)
    states=[{'from':11050,'state':11050,'observed_animation':11050,'clip':100012000,'protocol':11000,'speed':7.666666507720947/6},
            {'from':11051,'state':11051,'observed_animation':11051,'clip':100012001,'protocol':11001,'speed':1}]
    if args.repair_observed_aliases:
        for state in states:
            state['from'] = state['protocol']
    (work/'states.json').write_text(json.dumps({'states':states, 'repair_observed_aliases':args.repair_observed_aliases},indent=2))
    originals=([ROOT/'mod/regulation.bin'] if args.params_only else
               [ROOT/'mod/chr/c5020.behbnd.dcx',ROOT/'mod/chr/c5020.anibnd.dcx',
                ROOT/'mod/regulation.bin',FOLDER/'animations.json',FOLDER/'ai_grab_test.json'])
    missing=[p for p in originals if not p.is_file()]
    if missing:raise SystemExit('missing required input(s): '+', '.join(str(p.relative_to(ROOT)) for p in missing)+
        ('' if args.params_only else ' -- the receiver work needs the Ogre installed in mod/chr; '
         'use --params-only for the frozen-base regulation row alone'))
    hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in originals}
    for p in originals:shutil.copy2(p,work/p.name)
    def run(*command):
        result=subprocess.run([str(TOOL),*map(str,command)],cwd=ROOT,capture_output=True,text=True)
        (work/f'{command[0]}.log').write_text(result.stdout+result.stderr)
        if result.returncode:raise RuntimeError(result.stdout+result.stderr)
        print(command[0], 'passed',flush=True)
    if not args.params_only:
        run('nr-critical-receiver',work/'c5020.behbnd.dcx',work/'c5020.anibnd.dcx',resolve_donor(args.donor),
            work/'states.json',work/'receiver_report.json')
    # Source receiver 15020001 demonstrates rear deathblow support. Preserve
    # normal unarmed attack parry flags; source all twenty flags are disabled.
    params={'rows':[{'param':'ThrowParam','id':11502000,'copy_from':11435000,
        'name':'Ogre rear critical original deathblow receiver',
        'set':{'DefChrId':5020,'defAnimId':11050,'Dist':2.0,'Dist_start':1.7,
               'upperYRange':.8,'lowerYRange':.8}}]}
    (work/'params.json').write_text(json.dumps(params,indent=2))
    if not args.repair_observed_aliases:
        run('param-append',work/'params.json',ROOT/'mod/regulation.bin',work/'regulation.bin',work/'param_preservation.json')
    else:
        (work/'param_preservation.json').write_text(json.dumps({'status':'BYTE_IDENTICAL', 'note':'Existing working receiver lookup retained; repair changes only observed TAE aliases and graph receiver identity'}))
    if args.params_only:
        report={'status':'PARAMS_ONLY','base_hashes':hashes,'states':states,
                'limitations':['ThrowParam 11502000 only: the receiver graph/TAE work needs mod/chr/c5020']}
        if args.install:
            if 'nightreign.exe' in subprocess.check_output(['tasklist','/FI','IMAGENAME eq nightreign.exe','/FO','CSV'],text=True).lower():
                raise ValueError('Stop Nightreign before installing')
            shutil.copy2(work/'regulation.bin',ROOT/'mod/regulation.bin')
            report['status']='PARAMS_ONLY_INSTALLED'
        (work/'build_report.json').write_text(json.dumps(report,indent=2))
        print(work,report['status']);return
    animations=json.loads((work/'animations.json').read_text())
    for state in states:
        original=next(a for a in animations['animations'] if a['id']==state['clip'])
        animations['animations']=[a for a in animations['animations'] if a['id']!=state['observed_animation']]
        animations['animations'].append({**original,'id':state['observed_animation'],'request':-1,
            'duration':original['duration']/state['speed'],'name':'native backstab receiver using original Ogre deathblow'})
    (work/'animations.json').write_text(json.dumps(animations,indent=2)+'\n')
    ai=json.loads((work/'ai_grab_test.json').read_text())
    ai['critical_reactions']=sorted(set(ai.get('critical_reactions',[]))|{11050,11051})
    (work/'ai_grab_test.json').write_text(json.dumps(ai,indent=2)+'\n')
    report={'status':'STAGED_PENDING_GAMEPLAY','base_hashes':hashes,'states':states,
            'limitations':['Rear critical alignment/damage/recovery and lethal state require gameplay',
                           'Ordinary giant unarmed attacks retain source nonparryable flags']}
    if args.install:
        if 'nightreign.exe' in subprocess.check_output(['tasklist','/FI','IMAGENAME eq nightreign.exe','/FO','CSV'],text=True).lower():
            raise ValueError('Stop Nightreign before installing')
        if any(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()!=h for p,h in hashes.items()):
            raise ValueError('Installed base changed during staging')
        backup=ROOT/'backups/sekiro_backstab'/datetime.now().strftime('%Y%m%d-%H%M%S')
        backup.mkdir(parents=True)
        for p in originals:shutil.copy2(p,backup/p.name)
        try:
            for p in originals:
                shutil.copy2(work/p.name,p)
                if p.read_bytes()!=(work/p.name).read_bytes():raise ValueError('Installed bytes differ')
        except Exception:
            for p in originals:shutil.copy2(backup/p.name,p)
            raise
        report.update(status='INSTALLED_PENDING_GAMEPLAY',backup=str(backup.relative_to(ROOT)))
        (backup/'manifest.json').write_text(json.dumps(report,indent=2))
    (work/'build_report.json').write_text(json.dumps(report,indent=2))
    print(work,report['status'])

if __name__=='__main__':main()
