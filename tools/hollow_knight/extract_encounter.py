"""Extract local Hollow Knight refight sprite atlases and clip data for 2D bosses.

The output is generated from the owner's installed game and stays in extracted/ or
mod/. It deliberately records source FSM data for later attack mapping; it does not
claim that an animation atlas alone reproduces PlayMaker AI.
"""
import argparse
import json
import shutil
import struct
from pathlib import Path

import UnityPy
from extract_arena import DEFAULT, ROOT, SCENES
from source import Source
from combat_source import compile_fsm
from combat_source import actions, objects as combat_objects

ACTORS={
    "nightmare_king_grimm":("GG_Grimm_Nightmare.unity","Nightmare Grimm Boss"),
    "absolute_radiance":("GG_Radiance.unity","Absolute Radiance"),
    "hornet_sentinel":("GG_Hornet_2.unity","Hornet Boss 2"),
    "sisters_of_battle":("GG_Mantis_Lords_V.unity","Mantis Lord S1"),
    "watcher_knights":("GG_Watcher_Knights.unity","Black Knight 1"),
}
MUSIC={
    "nightmare_king_grimm":("sharedassets393.assets","S87-168 Nightmare Grimm"),
    "absolute_radiance":("sharedassets407.assets","S72-140 FINAL FINAL BOSS"),
    "hornet_sentinel":("sharedassets133.assets","GG8 Hornet-155"),
    "sisters_of_battle":("sharedassets452.assets","GG7 Mantis Lords-51"),
}

def extract(key, source=DEFAULT, install=False):
    scene,actor_name=ACTORS[key]
    settings=UnityPy.load(str(source/"globalgamemanagers"))
    scenes=next(o.read_typetree()["scenes"] for o in settings.objects if o.type.name=="BuildSettings")
    index=next(i for i,s in enumerate(scenes) if s.endswith("/"+scene))
    env=UnityPy.load(str(source/f"level{index}"));reader=Source(env,source)
    owner=next(o for o in env.objects if o.type.name=="GameObject" and o.read().m_Name==actor_name)
    components=[p.component.deref() for p in owner.read().m_Component]
    # Sprite/health components are on the boss root, while attack and effect
    # one-shots commonly live on child PlayMakerFSMs (slash boxes, pillars,
    # teleports). Walk that subtree so importing the root atlas does not lose
    # the encounter's own attached sound events.
    actor_components=[];seen_objects=set()
    def collect(game_object):
        if game_object.path_id in seen_objects:return
        seen_objects.add(game_object.path_id)
        own=[pair.component.deref() for pair in game_object.read().m_Component]
        actor_components.extend(own)
        transform=next((c for c in own if c.type.name=="Transform"),None)
        if transform:
            for pointer in transform.read_typetree().get("m_Children",[]):
                child_transform=reader.ref(transform,pointer)
                child=reader.ref(child_transform,child_transform.read_typetree()["m_GameObject"])
                collect(child)
    collect(owner)
    scripts={c.parse_monobehaviour_head().m_Script.read().m_ClassName:c for c in components if c.type.name=="MonoBehaviour"}
    animator=scripts["tk2dSpriteAnimator"]
    lib=reader.ref(animator,reader.read(animator)["library"])
    clips=reader.read(lib)["clips"]
    sprite=scripts["tk2dSprite"];collection=reader.ref(sprite,reader.read(sprite)["collection"]);data=reader.read(collection)
    out=ROOT/"extracted/hollow_knight"/key/"boss";out.mkdir(parents=True,exist_ok=True)
    textures=[]
    for i,pointer in enumerate(data["textures"]):
        image=reader.ref(collection,pointer).read().image.convert("RGBA")
        if max(image.size)>4096:image.thumbnail((4096,4096))
        name=f"atlas_{i}.etdi";(out/name).write_bytes(b"ETDI"+struct.pack("<II",*image.size)+image.tobytes());textures.append(name)
    sprites=[{"name":d["name"],"texture":int(d["materialId"]),
              "positions":[[p["x"],p["y"]] for p in d["positions"]],
              "uvs":[[p["x"],1-p["y"]] for p in d["uvs"]],"indices":d["indices"]}
             for d in data["spriteDefinitions"]]
    animations={c["name"]:{"fps":c["fps"],"wrap_mode":c["wrapMode"],"loop_start":c["loopStart"],
                           "frames":[f["spriteId"] for f in c["frames"]]}
                for c in clips if c["name"] and c["frames"]}
    fsms=[];audio_events={};audio_files={};audio_dir=out/"audio";audio_dir.mkdir(exist_ok=True)
    for component in actor_components:
        if component.type.name!="MonoBehaviour" or component.parse_monobehaviour_head().m_Script.read().m_ClassName!="PlayMakerFSM":continue
        try:
            fsm=reader.read(component);fsms.append(fsm)
            for state in fsm.get("fsm",{}).get("states",[]):
                for action in actions(state):
                    if action["type"] not in {"AudioPlayerOneShotSingle","AudioPlayerOneShot"}:continue
                    params=action["params"]
                    pointers=[]
                    if action["type"]=="AudioPlayerOneShotSingle":
                        pointer=params.get("audioClip",{}).get("value",{})
                        if pointer:pointers.append(pointer)
                    else:
                        pointers.extend(params.get("audioClips",[]))
                    for pointer in pointers:
                        if not isinstance(pointer,dict) or not pointer.get("m_PathID"):continue
                        try:
                            clip=reader.ref(component,pointer).read();samples=clip.samples
                            if len(samples)!=1:continue
                            filename,wav=next(iter(samples.items()))
                            if not filename.lower().endswith(".wav") or wav[:4]!=b"RIFF":continue
                            (audio_dir/filename).write_bytes(wav);audio_files[filename]=clip.m_Name
                            audio_events.setdefault(state["name"],[]).append({"file":filename,
                                "t":float(params.get("delay",{}).get("value",0)),"volume":float(params.get("volume",{}).get("value",1)),
                                "pitch_min":float(params.get("pitchMin",{}).get("value",1)),
                                "pitch_max":float(params.get("pitchMax",{}).get("value",1))})
                        except Exception as audio_error:print(f"WARN source SFX {state['name']}: {audio_error}")
        except Exception as exc:print(f"WARN FSM decode for {actor_name}: {exc}")
    controls=[]
    for item in fsms:
        if not item.get("fsm",{}).get("states"):continue
        try:controls.append(compile_fsm(item["fsm"]))
        except Exception as exc:print(f"WARN partial FSM action decode {item['fsm'].get('name','?')}: {exc}")
    health=reader.read(scripts["HealthManager"])
    root_transform=next(c for c in components if c.type.name in ("Transform","RectTransform"))
    source_combat_objects=combat_objects(reader,root_transform)
    manifest={"source_scene":scene,"source_object":actor_name,"textures":textures,"sprites":sprites,
              "animations":animations,"source_fsm":fsms,"controls":controls,"source_hp":health.get("hp",0),
              "combat_objects":source_combat_objects,
              "source_rigidbody":next((c.read_typetree() for c in components if c.type.name=="Rigidbody2D"),{}),
              "source_transform":root_transform.read_typetree(),
              "audio_events":audio_events,"audio_files":audio_files,
              "status":"SOURCE_ATLAS_EXTRACTED; FSM action data retained for attack mapping"}
    if key in MUSIC:
        file_name,clip_name=MUSIC[key];music_env=UnityPy.load(str(source/file_name))
        clip=next(o.read() for o in music_env.objects if o.type.name=="AudioClip" and o.read().m_Name==clip_name)
        samples=clip.samples
        if len(samples)==1:
            filename,wav=next(iter(samples.items()))
            if wav[:4]==b"RIFF":(out/"music.wav").write_bytes(wav);manifest["music"]={"file":"music.wav","source":clip_name,"length":clip.m_Length}
    from projectile_source import export
    export(reader,actor_components,out,manifest)
    (out/"boss.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    if install:
        from build_arena import stopped
        stopped();target=ROOT/"mod/hollow_knight"/key;target.mkdir(parents=True,exist_ok=True)
        for file in out.iterdir():
            if file.is_file():shutil.copy2(file,target/file.name)
    print(f"{key}: {len(animations)} source clips / {len(sprites)} sprites -> {out}")
    return out

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("key",choices=ACTORS)
    parser.add_argument("--source",type=Path,default=DEFAULT);parser.add_argument("--install",action="store_true")
    args=parser.parse_args();extract(args.key,args.source,args.install)
