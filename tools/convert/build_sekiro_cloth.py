"""Stage original Ogre cloth with native streams, shader and solver adaptation."""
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
SOURCE=ROOT/'extracted/sekiro/c5020/model/c5020.chrbnd.dcx.unpacked'
TOOL=ROOT/'tools/NrTool/bin/out/NrTool.exe'

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install',action='store_true')
    args=parser.parse_args()
    work=ROOT/'extracted/sekiro/build'/datetime.now().strftime('cloth-c5020-%Y%m%d-%H%M%S')
    work.mkdir(parents=True)
    original=ROOT/'mod/chr/c5020.chrbnd.dcx'
    fingerprint=hashlib.sha256(original.read_bytes()).hexdigest()
    reader=MetadataReader(SOURCE/'c5020_c.hkx',max_depth=64,include_identity=True)
    roots=[reader.decode(k,a) for item in reader.items if item for k,a,c in [item] if k.name=='hkRootLevelContainer']
    if len(roots)!=1:raise ValueError('Source cloth identity changed')
    (work/'source.json').write_text(json.dumps(roots[0]))
    def run(*command):
        result=subprocess.run(list(map(str,command)),cwd=ROOT,capture_output=True,text=True)
        (work/f'{len(list(work.glob("*.log"))):02}.log').write_text(result.stdout+result.stderr)
        if result.returncode:raise RuntimeError(result.stdout+result.stderr)
        print('Passed:',command[1],flush=True)
    run(TOOL,'nr-metadata-cloth',work/'source.json',work/'cloth.hkx',work/'solver_report.json')
    run(sys.executable,ROOT/'tools/convert/hk_fix_relarrays.py',work/'cloth.hkx',work/'cloth_fixed.hkx')
    run(TOOL,'binder-get',original,200,work/'original.flver')
    run(TOOL,'nr-cloth-model',work/'original.flver',SOURCE/'c5020.flver',work/'cloth.flver',work/'model_report.json')
    staged=work/'c5020.chrbnd.dcx'
    shutil.copy2(original,staged)
    run(TOOL,'binder-replace',staged,200,work/'cloth.flver')
    run(TOOL,'binder-set',staged,700,'c5020_c.hkx',work/'cloth_fixed.hkx')
    run(TOOL,'binder-set',staged,1200,'c5020_c.clm2',SOURCE/'c5020_c.clm2')
    # Source CLM2 mesh/vertex duplicate mapping retains original mesh and vertex
    # ordering. It has the same version as the local native c3010 mapping.
    report={'status':'STAGED_PENDING_GAMEPLAY','base_sha256':fingerprint,
            'cloth_systems':['hair','kimono','chain','rope'],'source_sha256':hashlib.sha256(reader.data).hexdigest(),
            'solver_report':str((work/'solver_report.json').relative_to(ROOT)),
            'adaptations':['Native sequential constraint IDs','Native split render streams',
                           'Native cloth shader and secondary position/bitangent streams'],
            'limitations':['Generated native HKLib TYPE metadata; source deprecated operators require runtime test',
                           'Solver movement, collisions and visual fidelity require gameplay']}
    if args.install:
        if 'nightreign.exe' in subprocess.check_output(['tasklist','/FI','IMAGENAME eq nightreign.exe','/FO','CSV'],text=True).lower():
            raise ValueError('Stop Nightreign before installing cloth')
        if fingerprint!=hashlib.sha256(original.read_bytes()).hexdigest():raise ValueError('Base changed while staging')
        backup=ROOT/'backups/sekiro_cloth'/datetime.now().strftime('%Y%m%d-%H%M%S')
        backup.mkdir(parents=True)
        shutil.copy2(original,backup/original.name)
        report['backup']=str(backup.relative_to(ROOT))
        (backup/'manifest.json').write_text(json.dumps(report,indent=2))
        try:
            shutil.copy2(staged,original)
            if original.read_bytes()!=staged.read_bytes():raise ValueError('Cloth installation bytes differ')
        except Exception:
            shutil.copy2(backup/original.name,original)
            raise
        report['status']='INSTALLED_PENDING_GAMEPLAY'
    (work/'build_report.json').write_text(json.dumps(report,indent=2))
    print(work,report['status'])

if __name__=='__main__':main()
