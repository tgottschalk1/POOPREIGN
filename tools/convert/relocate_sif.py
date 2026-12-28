"""Move the owned DS1 Sif overrides out of native Dancing Lion's c5210 slot.

No regulation changes. Stages first, hash-verifies ownership, then backs up all
old overrides before removing them. Native game files and MHW are untouched.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools/poopreign'))
from universal_pools import definitions,read


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def closed():
    result=subprocess.run(['tasklist','/FI','IMAGENAME eq nightreign.exe','/FO','CSV'],capture_output=True,text=True,check=True)
    if 'nightreign.exe' in result.stdout.lower():raise RuntimeError('Close Nightreign before relocating installed model overrides')


def main(install=False):
    source,destination='c5210','c9521'
    defs=definitions()
    if defs['ds1.sif']['spawn']['model']==destination:
        if list((ROOT/'mod/chr').glob(source+'*')):raise RuntimeError('Sif already private but old overrides remain; review ownership')
        print('Sif is already private; native Dancing Lion is unshadowed.');return
    owners=[i for i,d in defs.items() if not d.get('native_assets') and d.get('spawn',{}).get('model')==source]
    if owners!=['ds1.sif']:raise RuntimeError('Unexpected c5210 owners: '+str(owners))
    if any(d.get('spawn',{}).get('model')==destination for d in defs.values()):raise RuntimeError('Private slot already registered')
    if list((ROOT/'mod/chr').glob(destination+'*')):raise RuntimeError('Private output slot already has files')
    work=ROOT/'extracted/convert/sif_relocation'/datetime.now().strftime('%Y%m%d-%H%M%S')
    work.mkdir(parents=True)
    originals=list((ROOT/'mod/chr').glob(source+'*.dcx'))
    hashes={p.name:sha(p) for p in originals}
    subprocess.run([str(ROOT/'tools/NrTool/bin/out/NrTool.exe'),'relocate-owned-chr',str(ROOT/'mod/chr'),source,destination,str(work/'chr')],check=True)
    audio=ROOT/'mod/audio'/source
    if audio.exists():
        shutil.copytree(audio,work/'audio'/destination)
        config=work/'audio'/destination/'audio.json'
        d=read(config);d['model']=destination;config.write_text(json.dumps(d,indent=1)+'\n',encoding='utf8')
    receipt=dict(installed=False,original_hashes=hashes,source=source,destination=destination)
    if install:
        closed()
        if any(sha(ROOT/'mod/chr'/name)!=digest for name,digest in hashes.items()):raise RuntimeError('Owned character files changed during staging')
        backup=ROOT/'backups/sif_private_slot'/work.name
        backup.mkdir(parents=True)
        metadata=[ROOT/'data/enemies.json',ROOT/'bosses/DarkSouls1/Sif/boss.json']
        for path in metadata:
            target=backup/path.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)
        for path in originals:
            target=backup/'chr'/path.name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)
        if audio.exists():shutil.copytree(audio,backup/'audio'/source)
        for path in (work/'chr').glob(destination+'*.dcx'):shutil.copy2(path,ROOT/'mod/chr'/path.name)
        if (work/'audio'/destination).exists():shutil.copytree(work/'audio'/destination,ROOT/'mod/audio'/destination)
        if audio.exists():
            audio.resolve().relative_to((ROOT/'mod/audio').resolve())
            retired=backup/'removed_audio'/source
            retired.resolve().relative_to((ROOT/'backups/sif_private_slot').resolve())
            retired.parent.mkdir(parents=True,exist_ok=True)
            shutil.move(str(audio),str(retired))
        # All removal targets are explicit files inside this owned override
        # directory, with recoverable copies and hashes already recorded.
        for path in originals:
            path.resolve().relative_to((ROOT/'mod/chr').resolve());path.unlink()
        for path in metadata:
            d=read(path)
            if 'entries' in d:
                for e in d['entries']:
                    if e['id']=='ds1.sif' and 'spawn' in e:e['spawn']['model']=destination
            else:d['spawn']['model']=destination
            path.write_text(json.dumps(d,indent=2)+'\n',encoding='utf8')
        receipt.update(installed=True,backup=str(backup))
    (work/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(work=str(work),**receipt),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--install',action='store_true');main(p.parse_args().install)
