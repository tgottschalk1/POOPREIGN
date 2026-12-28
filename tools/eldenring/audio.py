"""Decode authentic ER Wwise events to the existing Boss Lab audio format.

Only source-bank parsing and offline audio decoding are performed; no audio is
played and no game/test process is launched. Stateful/dynamic-offset cues remain
explicit omissions rather than being played unconditionally.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import struct
import argparse
from concurrent.futures import ThreadPoolExecutor
from audio_variants import variants, pcm_event, pack_stats, level_pack
from audio_projectiles import bullet_sounds
from local_logging import configure
configure()

from archive import Archive
from source_data import SourceParams
from param_codec import Table, schema_for, FORMATS

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT / "extracted/eldenring/audio"
PACKAGE=ROOT / "extracted/eldenring/integration/package"
WWISER=ROOT / "tools/vgmstream/wwiser.pyz"
VGM=ROOT / "tools/vgmstream/vgmstream-cli.exe"
PREFIX="acfopsmvxbiyzegd"


def number(value):
    match=re.match(r"^-?\d+",str(value))
    return int(match[0]) if match else None


def cutoff_of(event):
    """(end, cutoff) of a TAE sound event: Playback Behavior Type 1 "Play Until Event Ends Then Cutoff" stops the
    (usually looping) sound at the event's end; type 0 plays the sound to its end."""
    behaviour=number(event["params"].get("Playback Behavior Type",0))
    return event["end"],behaviour==1


def annotate():
    """Add end / cutoff to staged packs from the source TAE, without
    re-rendering audio. Cues match by clip id, start time and event name."""
    for path in sorted(PACKAGE.glob("audio/*/audio.json")):
        pack=json.loads(path.read_text(encoding="utf-8"))
        if pack.get("game")!="Elden Ring":continue
        tae=ROOT / "extracted/eldenring/source/tae" / (pack["source_model"]+".json")
        if not tae.exists():continue
        rules={}
        for animation in json.loads(tae.read_text(encoding="utf-8-sig")):
            for event in animation["events"]:
                fields=event.get("params") or {}
                kind,sound=number(fields.get("Sound Type")),number(fields.get("Sound ID"))
                if "sound" not in (event.get("name")or"").lower() or kind is None or sound is None or not 0<=kind<len(PREFIX):continue
                rules[(str(animation["id"]),round(event["start"],4),f"Play_{PREFIX[kind]}{sound:09d}")]=cutoff_of(event)
        marked=0
        for clip,cues in pack["clips"].items():
            for cue in cues:
                end,cutoff=rules.get((clip,round(cue["t"],4),cue.get("event")),(None,False))
                cue.pop("end",None);cue.pop("cutoff",None)
                if cutoff:cue.update(end=end,cutoff=True);marked+=1
        path.write_text(json.dumps(pack,indent=2)+"\n",encoding="utf-8")
        print(f"{path.relative_to(ROOT)}: {marked} cutoff cues",flush=True)


def write_index():
    """A filtered rebuild must not erase other staged model summaries."""
    summaries=[]
    for path in sorted(PACKAGE.glob('audio/*/audio.json')):
        pack=json.loads(path.read_text())
        if pack.get('game')!='Elden Ring':continue
        events={cue['event'] for cues in pack['clips'].values() for cue in cues}|set(pack.get('events',{}))
        summaries.append(dict(source=pack['source_model'],target=pack['model'],events=len(events),
                              animations=len(pack['clips']),unresolved=len(pack['unresolved']),
                              stateful=len(pack.get('stateful_events_not_imported',[]))))
    (WORK / 'import.json').write_text(json.dumps(dict(models=summaries),indent=2)+'\n')


def main(selected=None, cached_txtp=False):
    models=json.loads((ROOT / "extracted/eldenring/integration/model_map.json").read_text())
    if selected:
        unknown=set(selected)-set(models)-set(models.values())
        if unknown:raise ValueError(f"Unknown ER source/target models: {sorted(unknown)}")
        models={s:t for s,t in models.items() if s in selected or t in selected}
    source=SourceParams((ROOT / "extracted/eldenring/inspection/regulation.parambnd.dcx").read_bytes(),ROOT)
    schema=schema_for(ROOT,"ER","SpEffectParam",source.regulation_version)
    field=schema.fields["stateInfo"]
    table=Table(source.entries["SpEffectParam"].get_uncompressed_data(),schema)
    state_effects={}
    for id_,raw in table.rows.items():
        state=struct.unpack_from("<"+FORMATS[field.kind],raw,field.offset)[0]
        if state:state_effects.setdefault(state,[]).append(id_)
    archive=None if cached_txtp else Archive("C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING/Game/sd","../eldenring.exe",
                    ROOT / "extracted/eldenring/sound_headers")
    banks=WORK / "banks"
    banks.mkdir(parents=True,exist_ok=True)
    if archive and archive.has("/Init.bnk"):archive.extract("/Init.bnk",banks)
    summaries=[]
    for source,target in models.items():
        tae=ROOT / "extracted/eldenring/source/tae" / (source+".json")
        if not tae.exists():continue
        animations=json.loads(tae.read_text(encoding="utf-8-sig"))
        events,unsupported=[],[]
        for animation in animations:
            for event in animation["events"]:
                if "sound" not in (event.get("name")or"").lower():continue
                fields=event["params"]
                kind,sound=number(fields.get("Sound Type")),number(fields.get("Sound ID"))
                if kind is None or sound is None or sound<0 or not 0<=kind<len(PREFIX):continue
                # The engine formats sound IDs to nine digits. Unpadded SFX
                # (653070 vs 000653070) never resolve, including Rellana's magic.
                name=f"Play_{PREFIX[kind]}{sound:09d}"
                state=number(fields.get("State Info",0))
                if number(fields.get("Sound ID Offset Type",-1))!=-1 or (state and state not in state_effects):
                    unsupported.append({"animation":animation["id"],"event":name,"reason":"Requires source state/offset routing"})
                    continue
                events.append((animation["id"],event["start"],name,state or 0,*cutoff_of(event)))
        if not events:continue
        projectile_events=bullet_sounds(source)
        candidates={source,"c0000",*(f"c{int(re.search(r'(\d+)$',n)[1])//100000:04d}" for n in
                                    [*(n for _,_,n,*_ in events),*projectile_events])}
        bank_paths=[]
        for model in sorted(candidates):
            for prefix in ("","enus/"):
                path=prefix+f"cs_{model}.bnk"
                if archive and archive.has(path):
                    archive.extract(path,banks)
                    bank_paths.append(path)
        for name in ("cs_main.bnk","enus/cs_main.bnk","cs_smain.bnk"):
            if archive and archive.has(name):
                archive.extract(name,banks);bank_paths.append(name)
        if not bank_paths and not cached_txtp:
            summaries.append({"model":source,"unresolved":"No original bank found"})
            continue
        names=sorted({name for _,_,name,*_ in events}|set(projectile_events))
        names_file=banks / (source+"_names.txt")
        names_file.write_text("\n".join(names)+"\n",encoding="utf-8")
        out=WORK / "txtp" / source
        out.mkdir(parents=True,exist_ok=True)
        if not cached_txtp:
            # A change of wwiser settings can change filenames. Do not mix
            # stale graphs (or old non-default RTPC graphs) into new packs.
            for previous in out.glob('Play*.txtp'):
                previous.unlink()
        command=[sys.executable,str(WWISER),"-d","none","-g","-go",str(out),"-nl",str(names_file),
                 "Init.bnk",*bank_paths,"-gg","*=-","-gf",*names]
        result=None if cached_txtp else subprocess.run(command,cwd=banks,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        if result:(out / "source_parse.log").write_bytes(result.stdout)
        if result and result.returncode:
            summaries.append({"model":source,"unresolved":"Original bank parser failed","log":str(out / "source_parse.log")})
            continue
        index={}
        conditional={}
        for txtp in sorted(out.glob("*.txtp")):
            if txtp.name.startswith("__variant_"):continue
            name=next((n for n in names if txtp.name.startswith(n+" ") or txtp.name.startswith(n+".") or txtp.name.startswith(n+"[")),None)
            text=txtp.read_text(encoding="utf-8",errors="replace")
            # A Wwise switch/state alternative is not a random variation.
            # The current audio player cannot evaluate its original game-sync
            # conditions, so retain it as an omission rather than choosing an
            # arbitrary phase, weapon or environment state.
            if "# * gamesyncs:" in text:
                if name:conditional.setdefault(name,[]).append(txtp.name)
                continue
            if name:index.setdefault(name,[]).append(txtp)
            if cached_txtp:continue
            # wwiser derives bank paths relative to its input root, even when
            # an absolute output directory is supplied. Resolve those source
            # references to the banks actually extracted here before decoding.
            lines=[]
            for line in text.splitlines():
                if not line.lstrip().startswith("#"):
                    match=re.match(r"(\s*)([^#]*?\.bnk)(\s+.*|$)",line)
                    if match:
                        filename=Path(match[2].replace("\\","/")).name
                        choices=[banks / p for p in bank_paths if Path(p).name==filename]
                        if len(choices)==1:
                            line=match[1]+os.path.relpath(choices[0],txtp.parent).replace("\\","/")+match[3]
                lines.append(line)
            text="\n".join(lines)+"\n"
            txtp.write_text(text,encoding="utf-8")
            # Original streamed WEMs are separate entries in sd.bdt. Place each
            # at its TXTP-referenced location, contained within this audio tree.
            for line in text.splitlines():
                match=re.match(r"\s*([^#\n]*?(\d+)\.wem)\b",line)
                if not match:continue
                dest=(txtp.parent / match[1].strip()).resolve()
                if not dest.is_relative_to(WORK.resolve()) or dest.exists():continue
                media=match[2]+".wem"
                # Retail streamed media is sharded by its first two decimal
                # digits. Flat paths miss the actual archive members.
                shard=media[:2]
                original=next((p for p in ("wem/"+shard+"/"+media,"enus/wem/"+shard+"/"+media,
                                          media,"wem/"+media,"enus/"+media,"enus/wem/"+media)
                               if archive.has(p)),None)
                if original:
                    dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(archive.read(original))
        destination=PACKAGE / "audio" / target
        destination.mkdir(parents=True,exist_ok=True)
        before_path=destination / "audio.json"
        old_pack=json.loads(before_path.read_text()) if before_path.exists() else None
        audit_dir=WORK / "owner_20261213"
        audit_path=audit_dir / (target+".json")
        before=(json.loads(audit_path.read_text())['before'] if old_pack and old_pack.get('audio_pipeline_version')==2 and audit_path.exists()
                else pack_stats(old_pack,destination) if old_pack else None)
        rendered,unresolved,expansion={},[],{}
        jobs=[]
        for name in names:
            for i,txtp in enumerate(sorted(index.get(name,[]))):
                try:
                    choices,source_db,notes=variants(txtp.read_text(encoding="utf-8"))
                except ValueError as error:
                    unresolved.append(dict(event=name,reason=str(error)));continue
                expansion.setdefault(name,[]).append(dict(txtp=txtp.name,variants=len(choices),source_db=source_db,notes=notes))
                for j,(text,selectors) in enumerate(choices):
                    variant=txtp.parent / f"__variant_{name}_{i:03d}_{j:04d}.txtp"
                    variant.write_text(text,encoding="utf-8")
                    jobs.append((name,i,j,variant,source_db))
        def render(job):
            name,i,j,txtp,source_db=job
            wav=destination / f"{name}_v2_{i:03d}_{j:04d}.wav"
            result=subprocess.run([str(VGM),"-W","4","-o",str(wav),str(txtp)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            return name,dict(path=wav,source_db=source_db) if result.returncode==0 and wav.is_file() else None,result.stdout
        with ThreadPoolExecutor(max_workers=4) as pool:
            for name,wav,log in pool.map(render,jobs):
                if wav:rendered.setdefault(name,[]).append(wav)
                else:unresolved.append({"event":name,"reason":log.decode(errors="replace")[-600:]})
        for name in names:
            if not index.get(name):unresolved.append({"event":name,"reason":
                "Requires original Wwise game-sync routing" if name in conditional else "Source event not resolved from loaded banks"})
        clips={}
        gains={name:pcm_event(rows) for name,rows in rendered.items()}
        for animation,time,name,state,end,cutoff in events:
            if name in rendered:
                cue={"t":time,"files":[r['path'].name for r in rendered[name]],"volume":gains[name],"event":name,
                     "source_volume_db":[row['source_db'] for row in expansion[name]]}
                if cutoff:cue.update(end=end,cutoff=True)
                if state:
                    cue.update(source_state_info=state,when_effect_any=state_effects[state])
                clips.setdefault(str(animation),[]).append(cue)
        report={"game":"Elden Ring","source_model":source,"model":target,"clips":clips,
                "events":{name:dict(files=[r['path'].name for r in rendered[name]],volume=gains[name])
                          for name in projectile_events if name in rendered},
                "projectile_sound_routes":projectile_events,
                "audio_pipeline_version":2,"variant_expansion":expansion,
                "unresolved":unresolved,"stateful_events_not_imported":unsupported,
                "conditional_wwise_events_not_imported":conditional,
                "routing":"Original Wwise graphs; random variants expanded; automatic normalization reversed in cue gain; relative node volumes decoded once"}
        levels=level_pack(report,destination)
        audit=dict(source=source,target=target,before=before,**levels,expansion=expansion,unresolved=unresolved)
        audit_dir.mkdir(parents=True,exist_ok=True)
        audit_path.write_text(json.dumps(audit,indent=2)+"\n",encoding="utf-8")
        report['level_policy']={k:v for k,v in levels.items() if k not in ('source_levels','after')}
        (destination / "audio.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        summaries.append({"source":source,"target":target,"events":len(rendered),"animations":len(clips),
                          "unresolved":len(unresolved),"stateful":len(unsupported)})
        print(f"{source}/{target}: files {before['distinct_files'] if before else 0} -> {levels['after']['distinct_files']}; "
              f"max slots/file {before['max_slots_per_file'] if before else 0} -> {levels['after']['max_slots_per_file']}; "
              f"{len(levels['outliers'])} level outliers; {len(unresolved)} unresolved",flush=True)
    write_index()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models',nargs='+',help='Source or target model IDs; default all ER models')
    parser.add_argument('--cached-txtp',action='store_true',help='Reuse previously extracted/resolved source TXTP files')
    parser.add_argument('--annotate',action='store_true')
    args=parser.parse_args()
    if args.annotate:annotate()
    else:main(args.models,args.cached_txtp)
