"""Extract Pure Vessel sprites, animation timing, collider/stat data and music read-only.

All copyrighted output stays under extracted/ and mod/. No source game is needed at runtime.
"""
import argparse
import json
import re
import shutil
import struct
from pathlib import Path

import UnityPy
from PIL import Image
from extract_arena import ROOT, DEFAULT
from source import Source
from combat_source import actions, compile_fsm, objects as combat_objects


def extract(source=DEFAULT, install=False):
    env = UnityPy.load(str(source / "level447"))
    reader = Source(env, source)
    objects = list(env.objects)
    owner = next(o for o in objects if o.type.name == "GameObject" and o.read().m_Name == "HK Prime")
    components = [c.component.deref() for c in owner.read().m_Component]
    scripts = {o.parse_monobehaviour_head().m_Script.read().m_ClassName: o
               for o in components if o.type.name == "MonoBehaviour"}
    animator = scripts["tk2dSpriteAnimator"]
    library = reader.ref(animator, reader.read(animator)["library"])
    clips = reader.read(library)["clips"]
    sprite = scripts["tk2dSprite"]
    collection = reader.ref(sprite, reader.read(sprite)["collection"])
    data = reader.read(collection)
    out = ROOT / "extracted/hollow_knight/pure_vessel_boss"
    out.mkdir(parents=True, exist_ok=True)
    textures = []
    for i, pointer in enumerate(data["textures"]):
        image = reader.ref(collection, pointer).read().image.convert("RGBA")
        # Retain source UVs, limiting one atlas to 64 MiB on the overlay.
        if max(image.size) > 4096:
            image.thumbnail((4096, 4096), Image.Resampling.LANCZOS)
        path = f"atlas_{i}.etdi"
        (out/path).write_bytes(b"ETDI"+struct.pack("<II",*image.size)+image.tobytes())
        textures.append(path)
    definitions = []
    for d in data["spriteDefinitions"]:
        definitions.append({"name": d["name"], "texture": int(d["materialId"]),
            "positions": [[p["x"], p["y"]] for p in d["positions"]],
            "uvs": [[p["x"], 1-p["y"]] for p in d["uvs"]], "indices": d["indices"]})
    animations = {}
    for clip in clips:
        if not clip["name"] or not clip["frames"]:
            continue
        animations[clip["name"]] = {"fps": clip["fps"], "wrap_mode": clip["wrapMode"],
            "loop_start": clip["loopStart"], "frames": [f["spriteId"] for f in clip["frames"]]}
    health = reader.read(scripts["HealthManager"])
    collider = next(o.read_typetree() for o in components if o.type.name == "BoxCollider2D")
    transform = next(o.read_typetree() for o in components if o.type.name == "Transform")
    # Preserve the original FSM byte streams and string index for the next combat
    # port. Do not substitute guessed attack timings for unparsed PlayMaker data.
    fsms = []
    for o in components:
        if o.type.name != "MonoBehaviour" or o.parse_monobehaviour_head().m_Script.read().m_ClassName != "PlayMakerFSM":
            continue
        raw = o.get_raw_data()
        (out/f"fsm_{o.path_id}.bin").write_bytes(raw)
        strings = [s.decode("ascii") for s in re.findall(rb"[\x20-\x7e]{4,}", raw)]
        decoded = reader.read(o)["fsm"]
        fsms.append({"path_id": o.path_id, "name": decoded["name"], "data": decoded, "strings": strings})
    # Resolve PlayMaker's original AudioClip references through UnityPy's
    # dependency map and export only the clips used by this boss FSM.
    sounds_dir=out/"audio";sounds_dir.mkdir(exist_ok=True)
    audio_events={};audio_files={};component_by_path={o.path_id:o for o in components}
    for fsm in fsms:
        if fsm["name"]!="Control":continue
        owner_component=component_by_path[fsm["path_id"]]
        for state in fsm["data"]["states"]:
            for action in actions(state):
                if action["type"]!="AudioPlayerOneShotSingle":continue
                params=action["params"];pointer=params.get("audioClip",{}).get("value",{})
                if not pointer or not pointer.get("m_PathID"):continue
                try:
                    clip=reader.ref(owner_component,pointer);clip_data=clip.read()
                    samples=clip_data.samples
                    if len(samples)!=1:raise RuntimeError("unexpected AudioClip sample layout")
                    filename,data=next(iter(samples.items()))
                    if not filename.lower().endswith(".wav") or data[:4]!=b"RIFF":raise RuntimeError("AudioClip did not decode to WAV")
                    (sounds_dir/filename).write_bytes(data)
                    audio_files[filename]=clip_data.m_Name
                    delay=params.get("delay",{}).get("value",0.0)
                    volume=params.get("volume",{}).get("value",1.0)
                    audio_events.setdefault(state["name"],[]).append({"file":filename,"t":float(delay),"volume":float(volume),
                        "pitch_min":float(params.get("pitchMin",{}).get("value",1.0)),
                        "pitch_max":float(params.get("pitchMax",{}).get("value",1.0))})
                except Exception as exc:
                    print(f"WARN source sound {state['name']} {pointer}: {exc}")
    music_env = UnityPy.load(str(source / "sharedassets447.assets"))
    music = next(o.read() for o in music_env.objects if o.type.name == "AudioClip" and o.read().m_Name == "GG10-53 Vessel")
    samples = music.samples
    if len(samples) != 1:
        raise RuntimeError("Unexpected Pure Vessel music sample layout")
    name, audio = next(iter(samples.items()))
    if audio[:4] != b"RIFF":
        raise RuntimeError(f"Pure Vessel music decoder did not produce WAV: {name}")
    (out/"music.wav").write_bytes(audio)
    manifest = {"source_scene": "GG_Hollow_Knight", "source_object": "HK Prime", "textures": textures,
        "animations": animations, "sprites": definitions, "source_hp": health["hp"],
        "source_collider": collider, "source_transform": transform, "fsms": fsms,
        "music": "music.wav", "music_source_name": music.m_Name, "music_length": music.m_Length,
        "status": "SOURCE_ASSETS_EXTRACTED; selected source AI states are mapped to native combat; remaining source reactions are in the control FSM"}
    manifest['source_rigidbody'] = next((c.read_typetree() for c in components if c.type.name=='Rigidbody2D'),{})
    manifest['control'] = compile_fsm(next(f['data'] for f in fsms if f['name'] == 'Control'))
    manifest['combat_objects'] = combat_objects(reader, next(o for o in components if o.type.name == 'Transform'))
    manifest['audio_events']=audio_events
    manifest['audio_files']=audio_files
    from projectile_source import export
    export(reader,components,out,manifest)
    (out/"boss.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    if install:
        from build_arena import stopped
        stopped()
        target = ROOT/"mod/hollow_knight/pure_vessel"
        target.mkdir(parents=True,exist_ok=True)
        for path in [out/"boss.json",out/"music.wav",*[out/p for p in textures]]:
            shutil.copy2(path,target/path.name)
    print(f"Pure Vessel: {len(animations)} source clips, {len(definitions)} sprite definitions, music {music.m_Length:.2f}s -> {out}")
    return out


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,default=DEFAULT)
    parser.add_argument("--install",action="store_true")
    args=parser.parse_args()
    extract(args.source,args.install)
