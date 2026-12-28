"""Stage original Ogre collision geometry using the established native builder."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from sekiro_physics_audit import MetadataReader

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'extracted/sekiro/c5020'
DONOR=ROOT/'extracted/sekiro/build/c5020-20261005-224019/donor/c4600.chrbnd.dcx.unpacked/c4600.hkx'
TOOL=ROOT/'tools/NrTool/bin/out/NrTool.exe'

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install',action='store_true')
    args=parser.parse_args()
    work=ROOT/'extracted/sekiro/build'/datetime.now().strftime('physics-c5020-%Y%m%d-%H%M%S')
    work.mkdir(parents=True)
    commands=[
        [sys.executable,ROOT/'tools/convert/sekiro_ragdoll_export.py',SOURCE/'model/c5020.chrbnd.dcx.unpacked/c5020.HKX',work/'source.json'],
        [TOOL,'nr-ragdoll',DONOR,work/'source.json',SOURCE/'skeleton.hkx',work/'physics.hkx'],
        [sys.executable,ROOT/'tools/convert/hk_fix_relarrays.py',work/'physics.hkx',work/'physics_fixed.hkx',DONOR]]
    for index,command in enumerate(commands):
        result=subprocess.run(list(map(str,command)),cwd=ROOT,capture_output=True,text=True)
        (work/f'{index:02}.log').write_text(result.stdout+result.stderr)
        if result.returncode:raise RuntimeError(f'Physics stage failed: {work}/{index:02}.log')
        print('Passed:',command[1],flush=True)
    source=json.loads((work/'source.json').read_text())
    native=MetadataReader(work/'physics_fixed.hkx')
    ragdolls=[native.decode(kind,at) for item in native.items if item
        for kind,at,count in [item] if kind.name=='hknpRagdollData']
    if len(ragdolls)!=1:raise ValueError('Native ragdoll identity changed')
    for expected,actual in zip(source['bodies'],ragdolls[0]['bodyCinfos'],strict=True):
        fields={'name':actual['name'],'a':actual['shape']['a'][:3],
            'b':actual['shape']['b'][:3],'radius':actual['shape']['a'][3],
            'position':actual['position'][:3],'orientation':actual['orientation'],'mass':actual['mass']}
        if any(expected[key]!=value for key,value in fields.items()):
            raise ValueError(f'Original body geometry/placement/mass changed: {expected["name"]}')
    original=ROOT/'mod/chr/c5020.chrbnd.dcx'
    staged=work/'c5020.chrbnd.dcx'
    shutil.copy2(original,staged)
    subprocess.run([str(TOOL),'binder-replace',str(staged),'300',str(work/'physics_fixed.hkx'),'500',str(work/'physics.hkxpwv')],cwd=ROOT,check=True)
    subprocess.run([str(TOOL),'binder-get',str(original),'200',str(work/'original.flver')],cwd=ROOT,check=True)
    subprocess.run([str(TOOL),'binder-get',str(staged),'200',str(work/'staged.flver')],cwd=ROOT,check=True)
    if digest(work/'original.flver')!=digest(work/'staged.flver'):raise ValueError('Ogre model changed')
    report={'status':'STAGED_NOT_INSTALLED','base_sha256':digest(original),'source_capsules':20,
        'source_skeleton_mappers':2,'native_joints':19,'source_geometry':str(work/'source.json'),
        'model_preserved':True,'exact_source_geometry_readback':True,'limitations':['Native collision layers, motion properties and joint limits adapted',
            'Source cloth pending','Requires in-game damage/grab/death testing']}
    if args.install:
        if 'nightreign.exe' in subprocess.check_output(['tasklist','/FI','IMAGENAME eq nightreign.exe','/FO','CSV'],text=True).lower():
            raise ValueError('Stop Nightreign before installing physics')
        backup=ROOT/'backups/sekiro_physics'/datetime.now().strftime('%Y%m%d-%H%M%S')
        backup.mkdir(parents=True)
        shutil.copy2(original,backup/'c5020.chrbnd.dcx')
        report['backup']=str(backup)
        (backup/'manifest.json').write_text(json.dumps({'destination':'mod/chr/c5020.chrbnd.dcx',
            'previous_sha256':digest(original),'installed_sha256':digest(staged)},indent=2))
        try:
            shutil.copy2(staged,original)
            if digest(staged)!=digest(original):raise ValueError('Installation hash mismatch')
        except Exception:
            shutil.copy2(backup/'c5020.chrbnd.dcx',original)
            raise
        report['status']='INSTALLED_PENDING_GAMEPLAY'
    (work/'build_report.json').write_text(json.dumps(report,indent=2))
    print(work,report['status'])

if __name__=='__main__':main()
