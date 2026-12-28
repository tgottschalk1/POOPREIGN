"""Decode verified original music to ignored staging; --install requires a closed game.

The catalog records source identities, not imported status. Every successful
entry records an actual decoded, non-silent PCM file and its hash. Missing or
ambiguous source routing is explicit. No source game is launched or changed.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import wave

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"tools/audio"))
sys.path.insert(0,str(ROOT/"tools/valheim"))
import ds1_fev
import ds1_fsb4
from native_encounters import closed

STEAM=Path("C:/Program Files (x86)/Steam/steamapps/common")
OUT=ROOT/"extracted/poopreign/music"
VGM=ROOT/"tools/vgmstream/vgmstream-cli.exe"


def pcm(path):
    with wave.open(str(path),"rb") as w:
        info=dict(rate=w.getframerate(),channels=w.getnchannels(),frames=w.getnframes(),seconds=w.getnframes()/w.getframerate())
        if info["seconds"]<5 or not any(w.readframes(w.getnframes())):
            raise ValueError("Decoded music is silent or too short")
    info["sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
    return info


def fsb(spec, target):
    sound=spec["sound"]
    banknum=str(sound)[:2]
    if spec["source"]=="ds1":
        source=STEAM/"DARK SOULS REMASTERED/sound"
        fev=next((p for p in source.glob("*sm"+banknum+".fev") if "m"+str(sound) in ds1_fev.parse(p)["events"]),None)
        if fev is None:raise ValueError("No source FEV event m"+str(sound))
        routes=ds1_fev.parse(fev)["events"]["m"+str(sound)]
        if len(routes)!=1:raise ValueError("Ambiguous source music event routing: "+str(routes))
        bank,filename=routes[0].split("/")
        path=source/(bank+".fsb")
        names=[s["name"] for s in ds1_fsb4.samples(path)]
        index=names.index(filename)+1
        identity=dict(bank=path.name,event="m"+str(sound),sample=filename)
    elif spec["source"]=="ds3":
        # DARK SOULS III: the BGM sound region's id is an FMOD event m<id> of fdp_sm<area>.fev (Designer 4.44),
        # resolved through its sound definition to one stream of the loose fdp_sm<area>.fsb (FSB5), matched by name.
        sys.path.insert(0,str(ROOT/"tools/ds3"))
        import fev44
        from ds3_common import MIRROR,fetch
        game=STEAM/"DARK SOULS III/Game/sound"
        fev=fetch("/sound/fdp_sm"+banknum+".fev")
        waves=fev44.parse(fev)["events"].get("m"+str(sound),[])
        if len(waves)!=1:raise ValueError("Source music event m"+str(sound)+" resolves to "+str(waves))
        path=game/("fdp_sm"+banknum+".fsb")
        metadata=ROOT/"extracted/poopreign/music_research"/("ds3_sm"+banknum+"_streams.json")
        if not metadata.exists():
            first=subprocess.run([str(VGM),"-m",str(path)],capture_output=True,text=True,check=True).stdout
            n=int(re.search(r"stream count: (\d+)",first).group(1))
            rows=[]
            for i in range(1,n+1):
                text=first if i==1 else subprocess.run([str(VGM),"-m","-s",str(i),str(path)],capture_output=True,text=True,check=True).stdout
                rows.append(dict(index=i,name=re.search(r"stream name: (.+)",text).group(1).strip()))
            metadata.parent.mkdir(parents=True,exist_ok=True);metadata.write_text(json.dumps(rows))
        stem=Path(waves[0]).stem.lower()  # music FSBs name streams by stem, character FSBs by 'bank/<bank>/<wave>.wav'
        sample=next((x for x in json.loads(metadata.read_text()) if Path(x["name"]).stem.lower()==stem),None)
        if sample is None:raise ValueError("No stream "+waves[0]+" in "+path.name)
        index=sample["index"]
        identity=dict(bank=path.name,event="m"+str(sound),sample=waves[0])
    elif spec["source"]=="ds2":
        # DARK SOULS II: the boss-arena BGM sound region (MSB2 type 1, extracted/ds2/identify/sound_regions.json) names
        # stream m<id> of the map's music bank /sound/frpg2_sm<area>.fsb (FSB5, archive file), area = the id's first
        # four digits (101000002 -> sm1010).
        sys.path.insert(0,str(ROOT/"tools/ds2"))
        from ds2_common import fetch
        path=fetch("/sound/frpg2_sm"+str(sound)[:4]+".fsb")
        metadata=ROOT/"extracted/poopreign/music_research"/("ds2_sm"+str(sound)[:4]+"_streams.json")
        if not metadata.exists():
            first=subprocess.run([str(VGM),"-m",str(path)],capture_output=True,text=True,check=True).stdout
            n=int(re.search(r"stream count: (\d+)",first).group(1))
            rows=[]
            for i in range(1,n+1):
                text=first if i==1 else subprocess.run([str(VGM),"-m","-s",str(i),str(path)],capture_output=True,text=True,check=True).stdout
                rows.append(dict(index=i,name=re.search(r"stream name: (.+)",text).group(1).strip()))
            metadata.parent.mkdir(parents=True,exist_ok=True);metadata.write_text(json.dumps(rows))
        # the FMOD event m<id> names the stream (the DLC banks use designer names: Ivory King m503700001 ->
        # ARSHUNA-NEW2); without an event the stream carries the event's own name
        import ds2_audio
        routes=ds2_audio.fev_events().get("m"+str(sound),[])
        # the FEV index folds the area's voice lines (v<area>...) into the music event: the music stream is the
        # event's own m<id> wave when present, else the one non-voice wave
        if len(routes)>1:
            own=[r for r in routes if r[1]=="m"+str(sound)] or [r for r in routes if not r[1].startswith("v")]
            if len(own)!=1:raise ValueError("Ambiguous source music event routing: "+str(routes[:5]))
            routes=own
        stream=routes[0][1] if routes else "m"+str(sound)
        sample=next((x for x in json.loads(metadata.read_text()) if x["name"]==stream),None)
        if sample is None:raise ValueError("No stream "+stream+" in "+path.name)
        index=sample["index"]
        identity=dict(bank=path.name,event="m"+str(sound),sample=sample["name"],region=spec.get("region"))
    else:
        path=STEAM/"Sekiro/sound"/("sm"+banknum+".fsb")
        # FSB5 names are checked against the original MSB sound ID, not guessed
        # from a filename index. Cache metadata only, never the source bank.
        metadata=ROOT/"extracted/poopreign/music_research"/("sm"+banknum+"_streams.json")
        if not metadata.exists():
            first=subprocess.run([str(VGM),"-m",str(path)],capture_output=True,text=True,check=True).stdout
            n=int(re.search(r"stream count: (\d+)",first).group(1))
            rows=[]
            for i in range(1,n+1):
                text=first if i==1 else subprocess.run([str(VGM),"-m","-s",str(i),str(path)],capture_output=True,text=True,check=True).stdout
                rows.append(dict(index=i,name=re.search(r"stream name: (.+)",text).group(1),metadata=text))
            metadata.parent.mkdir(parents=True,exist_ok=True);metadata.write_text(json.dumps(rows))
        sample=next(x for x in json.loads(metadata.read_text()) if x["name"]=="m"+str(sound))
        index=sample["index"]
        identity=dict(bank=path.name,sample=sample["name"])
    if not target.exists():
        subprocess.run([str(VGM),"-i","-s",str(index),"-o",str(target),str(path)],capture_output=True,check=True)
    text=subprocess.run([str(VGM),"-m","-s",str(index),str(path)],capture_output=True,text=True,check=True).stdout
    for field in ("start","end"):
        match=re.search(r"loop "+field+r": (\d+)",text)
        if match:identity["loop_"+field]=int(match.group(1))
    return identity


def ror2(spec,target):
    sys.path.insert(0,str(ROOT/"tools/ror2"))
    import ror2_audio as audio
    audio.txtp_index(["Music"])
    # final bosses switch by bossPhase, stage (teleporter) boss tracks by bossStatus
    state="bossStatus" if "boss_status" in spec else "bossPhase";value=spec.get("boss_status",spec.get("phase"))
    txtp=audio.WORK/"banks/txtp_Music"/f"Play_Music_System (Music_system=Bossfight) (gameplaySongChoice={spec['song']}) ({state}={value}).txtp"
    if not txtp.exists():raise FileNotFoundError(txtp)
    for name in set(re.findall(r"wem/(\d+\.wem)",txtp.read_text())):
        source=audio.BANKS/"Media"/name
        if not source.is_file():raise FileNotFoundError(source)
        destination=txtp.parent/"wem"/name;destination.parent.mkdir(exist_ok=True)
        if not destination.exists():shutil.copy2(source,destination)
    if not target.exists():subprocess.run([str(VGM),"-i","-o",str(target),str(txtp)],capture_output=True,check=True)
    return dict(scene=spec["scene"],track=spec["track"],states=["Music_system=Bossfight","gameplaySongChoice="+spec["song"],state+"="+value],
                source_bank_sha256=hashlib.sha256((audio.BANKS/"Music.bnk").read_bytes()).hexdigest())


def build(install=False,only=None):
    if install:closed()
    OUT.mkdir(parents=True,exist_ok=True)
    catalog=json.loads((ROOT/"data/poopreign/music_catalog.json").read_text())
    records={};valheim=None
    status_path=ROOT/"data/poopreign/music_status.json"
    if only:records=json.loads(status_path.read_text())["tracks"]  # every other binding stays as installed
    for id_,spec in catalog["tracks"].items():
        if only and id_ not in only:continue
        key=(spec["wwise"]+"_"+spec["state"]) if spec["source"]=="lotf" else str(spec["music_node"]) if spec["source"]=="eldenring" else (spec["group"]+"_"+str(spec["state"])) if spec["source"]=="mhw" else ("m"+str(spec["sound"])) if "sound" in spec else Path(spec["asset"]).stem if "asset" in spec else spec.get("song",spec.get("event",""))+"_"+spec.get("phase",spec.get("boss_status",""))
        name=re.sub(r"[^a-zA-Z0-9_.-]","_",key)+".wav"
        target=OUT/spec["source"]/name;target.parent.mkdir(parents=True,exist_ok=True)
        result=dict(spec,file="music/"+spec["source"]+"/"+name,installed=False)
        try:
            if spec["source"] in ("ds1","sekiro","ds3","ds2"):
                result["identity"]=fsb(spec,target)
            elif spec["source"]=="ror2":
                result["identity"]=ror2(spec,target)
            elif spec["source"]=="minecraft":
                sys.path.insert(0,str(ROOT/"tools/minecraft"))
                import mc_audio
                sounds=mc_audio.resolve(mc_audio.sound_table(),spec["event"])
                if len(sounds)!=1:raise ValueError("Source music event is missing or has multiple unmapped variants")
                src=mc_audio.ENV.asset("minecraft/sounds/"+sounds[0][0].split(":")[-1]+".ogg")
                if not target.exists():subprocess.run([str(VGM),"-i","-o",str(target),str(src)],capture_output=True,check=True)
                result["identity"]=dict(event=spec["event"],asset=sounds[0][0])
            elif spec["source"]=="valheim":
                import vh_unity as vu
                if valheim is None:
                    valheim=vu.load_for(*[s["asset"] for s in catalog["tracks"].values() if s["source"]=="valheim"])
                if not target.exists():
                    clips=[o.read() for o in valheim.objects if o.type.name=="AudioClip"]
                    clip=next(c for c in clips if c.m_Name==Path(spec["asset"]).stem)
                    target.write_bytes(next(iter(clip.samples.values())))
            elif spec["source"]=="lotf":
                # Lords of the Fallen: the Wwise music event named by the boss's own SoundData asset, one fight state (tools/lotf/lotf_music.py)
                sys.path.insert(0,str(ROOT/"tools/lotf"))
                import lotf_music
                result["identity"]=lotf_music.render(spec["wwise"],target,spec["state"])
            elif spec["source"]=="mhw":
                # MONSTER HUNTER: WORLD: Wwise music states (tools/mhw/mhw_music.py): the monster's own battle theme
                # (bgm_em_GrA..E / bgm_emXXX) or its home area's large-monster theme (bgm_st_boss)
                sys.path.insert(0,str(ROOT/"tools/mhw"))
                import mhw_music
                if not target.exists():result["identity"]=mhw_music.render(spec["group"],int(spec["state"]),target,txtp=spec.get("txtp"))
                else:result["identity"]=dict(state_group=spec["group"],state=spec["state"])
            elif spec["source"]=="eldenring":
                # Source EMEVD/PARAM/Wwise routing and decode are performed by
                # tools/eldenring/music.py. Keep that proven identity here so
                # later full music builds preserve ER alongside other games.
                src=ROOT/"extracted/eldenring/full_repair/music/pcm"/(str(spec["music_node"])+".wav")
                if not src.is_file() or hashlib.sha256(src.read_bytes()).hexdigest()!=spec["source_pcm_sha256"]:
                    raise ValueError("Original ER music cache absent/changed; run tools/eldenring/music.py")
                shutil.copy2(src,target)
                result["identity"]=spec["identity"]
            result.update(pcm(target),status="DECODED")
            if install:
                closed()
                destination=ROOT/"mod"/result["file"];destination.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(target,destination)
                result["installed"]=True
            print(id_,result["status"],round(result["seconds"],1),flush=True)
        except Exception as e:
            result.update(status="MISSING_OR_UNRESOLVED",reason=str(e))
            print(id_,result["status"],str(e),flush=True)
        records[id_]=result
    report=dict(schema=1,tracks=records)
    (OUT/"status.json").write_text(json.dumps(report,indent=1)+"\n")
    if install:
        closed()
        (ROOT/"data/poopreign/music_status.json").write_text(json.dumps(report,indent=1)+"\n")
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--install",action="store_true");p.add_argument("--only",nargs="+",help="catalog ids to build; all others keep their status")
    a=p.parse_args();build(a.install,a.only)
