"""Stage original Ogre FXR/texture/event data; do not install or claim completion."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'extracted/sekiro/c5020'
FX=ROOT/'extracted/sekiro/sfx/common/sfxbnd_commoneffects.ffxbnd.dcx.unpacked'
NATIVE=ROOT/'extracted/build/c5370-20261005-121429-200198/native_vfx'

def main():
    work=ROOT/'extracted/sekiro/build'/datetime.now().strftime('vfx-c5020-%Y%m%d-%H%M%S')
    work.mkdir(parents=True)
    rows=json.loads((SOURCE/'source_vfx_events.json').read_text())
    ids=sorted({int(e['params']['FFX ID']) for e in rows if e['type']==96 and e['animation']>=100000000})
    audits={i:json.loads((SOURCE/f'vfx/stage/{i}.json').read_text()) for i in ids}
    if any(ref not in ids for audit in audits.values() for ref in audit['references']['sfx']):
        raise ValueError('Unresolved nested effect dependency')
    resources=sorted({(int(t['resource']),t['type']) for audit in audits.values() for t in audit['resources']['textures']})
    unique_ids=sorted({i for i,_ in resources})
    mapping={'effects':{str(i):850200000+i for i in ids},
             'textures':{f'{i}:{kind}':98000+unique_ids.index(i) for i,kind in resources}}  # 5-digit: see sekiro_vfx.texture_id
    mapping_path=work/'mapping.json';mapping_path.write_text(json.dumps(mapping,indent=2))
    textures=[]
    for i,kind in resources:
        preferred=FX/f's{i:05}_{kind}.tpf'
        source=preferred if preferred.exists() else FX/f's{i:05}.tpf'
        if not source.exists():raise FileNotFoundError(f'Original texture {i}:{kind}')
        textures.append({'input':str(source),'name':f's{mapping["textures"][f"{i}:{kind}"]:05}_{kind}',
                         'source_id':i,'source_kind':kind,'source_unsuffixed':source!=preferred})
    effects=[];sounds=[]
    for i,audit in audits.items():
        out=work/f'f{mapping["effects"][str(i)]:09}.fxr'
        subprocess.run(['node',str(ROOT/'tools/convert/sekiro_fx_stage.mjs'),str(FX/f'f{i:09}.fxr'),str(out),str(work/f'{i}.json'),str(mapping_path)],cwd=ROOT,check=True)
        effects.append({'input':str(out),'id':mapping['effects'][str(i)],
                        'textures':[f's{mapping["textures"][f"{int(t["resource"])}:{t["type"]}"]:05}_{t["type"]}' for t in audit['resources']['textures']]})
        sounds.extend(audit['resources']['sounds'])
        if audit['resources']['models'] or audit['resources']['anibnds']:
            raise ValueError('Model/animation FX resources require separate conversion')
    config={'textures':textures,'effects':effects,'collision_binders':[
        str(NATIVE/'source_binder/sfxbnd_commoneffects.ffxbnd.dcx'),
        *[str(p) for p in (ROOT/'mod/sfx').glob('*.ffxbnd.dcx')]]}
    config_path=work/'pack.json';config_path.write_text(json.dumps(config,indent=2))
    tool=ROOT/'tools/NrTool/bin/out/NrTool.exe'
    subprocess.run([str(tool),'fx-pack',str(NATIVE/'template_binder/sfxbnd_c7500.ffxbnd.dcx'),str(config_path),str(work/'sfxbnd_c5020.ffxbnd.dcx'),str(work/'pack_report.json')],cwd=ROOT,check=True)
    original=ROOT/'mod/chr/c5020.anibnd.dcx';staged=work/'c5020.anibnd.dcx';shutil.copy2(original,staged)
    subprocess.run([str(tool),'fx-events',str(SOURCE/'animations/c5020.anibnd.dcx'),str(SOURCE/'native_grab/c4630.anibnd.dcx'),str(mapping_path),str(staged),str(work/'events_report.json')],cwd=ROOT,check=True)
    (work/'build_report.json').write_text(json.dumps({'status':'STAGED_NOT_INSTALLED','base_animation_sha256':hashlib.sha256(original.read_bytes()).hexdigest(),
        'original_effects':ids,'source_fx_sound_references':sorted(set(sounds)),
        'limitations':['FX sound refs not routed to original FMOD yet','Native appearance/attachments pending gameplay','Floor-determined events112 not converted']},indent=2))
    print(work,'STAGED_NOT_INSTALLED')

if __name__=='__main__':main()
