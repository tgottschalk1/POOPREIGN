"""Export a Hollow Knight boss scene as a self-contained runtime world.

The Nightreign DLL runs the original PlayMaker FSMs against this data, so the
export keeps the source game's own objects, transforms, components, FSM action
parameters, tk2d sprite collections/animation libraries, Unity sprites,
materials, particle systems, textures and audio. Everything is read from the
owner's installed Hollow Knight and written under ignored extracted/ (and later
mod/); nothing here is committed or redistributed.

  tools/.venv/Scripts/python.exe tools/hollow_knight/export_world.py pure_vessel
"""
import argparse
import json
import math
import struct
import sys
import time
from collections import deque
from pathlib import Path

import UnityPy
from UnityPy.classes.PPtr import PPtr

from extract_arena import DEFAULT, ROOT
from source import Source

ENCOUNTERS = {
    "pure_vessel": "GG_Hollow_Knight.unity",
    "nightmare_king_grimm": "GG_Grimm_Nightmare.unity",
    "absolute_radiance": "GG_Radiance.unity",
    "hornet_sentinel": "GG_Hornet_2.unity",
    "sisters_of_battle": "GG_Mantis_Lords_V.unity",
    "watcher_knights": "GG_Watcher_Knights.unity",
    "failed_champion": "GG_Failed_Champion.unity",
    "soul_tyrant": "GG_Soul_Tyrant.unity",
    "lost_kin": "GG_Lost_Kin.unity",
    "white_defender": "GG_White_Defender.unity",
    "grey_prince_zote": "GG_Grey_Prince_Zote.unity",
    "winged_nosk": "GG_Nosk_Hornet.unity",
    "great_nailsage_sly": "GG_Sly.unity",
    "paintmaster_sheo": "GG_Painter.unity",
    "god_tamer": "GG_God_Tamer.unity",
}

# MonoBehaviour classes that are assets referenced by components, not scene behaviour.
ASSET_BEHAVIOURS = {"tk2dSpriteCollectionData", "tk2dSpriteAnimation", "FsmTemplate", "tk2dFontData", "MusicCue",
                    "TMP_FontAsset", "TMP_SpriteAsset", "AudioEventRandom", "TextAsset"}
# MonoBehaviours whose raw fields are not needed (editor/UI helpers) but whose presence is recorded.
# Data-only ScriptableObject assets (Silksong) exported into world["assets"]
# with their references resolved; the runtime reads them by asset id.
DATA_ASSETS = {"RandomAudioClipTable", "CameraShakeProfile", "EnemyHitEffectsProfile", "EnemyDeathEffectsProfile",
               "JitterSelfProfile", "PooledEffectProfile", "AmbientSwayProfile", "DamageTag", "TimerGroup",
               "CorpseRegularEffectsProfile", "LagHitOptionsProfile", "BlackThreadAttack"}
SKIP_FIELDS = {"TextMeshPro", "TextContainer", "SetTextMeshProGameText", "ChangeFontByLanguage", "tk2dSpriteAnimatorDebug"}


def playmaker_globals(data_dir, cache_path=None, environment=None):
    """PlayMakerGlobals variable table (resources.assets). FSM parameters that
    name a variable the FSM does not declare resolve to these globals, e.g. the
    "Hero" GameObject that Grimm and other bosses target."""
    cache = cache_path or ROOT / "extracted/hollow_knight/playmaker_globals.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    env = environment or UnityPy.load(str(data_dir / "resources.assets"))
    if environment is not None: env.find_file("resources.assets",is_dependency=False)
    reader = Source(env, data_dir)
    kinds = {"floatVariables": "float", "intVariables": "int", "boolVariables": "bool", "stringVariables": "string",
             "vector2Variables": "vector2", "vector3Variables": "vector3", "colorVariables": "color",
             "gameObjectVariables": "gameObject", "objectVariables": "object"}
    out = {}
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        try:
            if obj.parse_monobehaviour_head().m_Script.read().m_ClassName != "PlayMakerGlobals":
                continue
        except Exception:
            continue
        variables = reader.read(obj)["variables"]
        for field, kind in kinds.items():
            rows = []
            for row in variables.get(field) or []:
                value = row.get("value")
                # Scene references cannot be stored in a global asset; runtime binds them.
                rows.append({"name": row["name"], "v": None if kind in ("gameObject", "object") else value})
            if rows:
                out[kind] = rows
        break
    cache.parent.mkdir(parents=True,exist_ok=True)
    cache.write_text(json.dumps(out), encoding="utf-8")
    return out


class Exporter:
    def __init__(self, data_dir, scene, *, environment=None, scene_files=None, globals_cache=None):
        self.data_dir = data_dir
        settings = UnityPy.load(str(data_dir / "globalgamemanagers"))
        scenes = next(o.read_typetree()["scenes"] for o in settings.objects if o.type.name == "BuildSettings")
        self.globals = {}
        for o in settings.objects:
            if o.type.name == "Physics2DSettings":
                t = o.read_typetree()
                self.globals["gravity"] = [t["m_Gravity"]["x"], t["m_Gravity"]["y"]]
                self.globals["layer_collision_matrix"] = [x & 0xFFFFFFFF for x in t["m_LayerCollisionMatrix"]]
                self.globals["queries_hit_triggers"] = bool(t.get("m_QueriesHitTriggers", 1))
                self.globals["queries_start_in_colliders"] = bool(t.get("m_QueriesStartInColliders", 1))
            elif o.type.name == "TagManager":
                t = o.read_typetree()
                self.globals["layers"] = t["layers"]
                self.globals["tags"] = t["tags"]
                self.globals["sorting_layers"] = [{"name": l.get("name"), "id": l.get("uniqueID", 0) & 0xFFFFFFFF}
                                                  for l in t.get("m_SortingLayers", [])]
            elif o.type.name == "TimeManager":
                t = o.read_typetree()
                step = t["Fixed Timestep"]
                if isinstance(step, (int, float)):  # older Unity (RoR2): plain seconds
                    self.globals["fixed_timestep"] = float(step)
                else:
                    rate = step["m_Rate"]
                    self.globals["fixed_timestep"] = step["m_Count"] * rate["m_Denominator"] / rate["m_Numerator"]
                self.globals["max_timestep"] = t["Maximum Allowed Timestep"]
        self.globals["playmaker_variables"] = playmaker_globals(data_dir,globals_cache,environment)
        self.scene_index = next((i for i, s in enumerate(scenes) if s.endswith("/" + scene)),-1)
        if environment is None and self.scene_index<0: raise ValueError(f"Source scene not found: {scene}")
        self.scene = scene
        self.env = environment or UnityPy.load(str(data_dir / f"level{self.scene_index}"))
        self.scene_files = scene_files or {f"level{self.scene_index}"}
        self.reader = Source(self.env, data_dir)
        self.objects = {}      # id -> exported GameObject
        self.assets = {}       # id -> exported data asset (DATA_ASSETS)
        self.textures = {}     # id -> {file,width,height}
        self.sprites = {}      # Unity Sprite id -> quad data
        self.materials = {}
        self.collections = {}  # tk2d sprite collections
        self.libraries = {}    # tk2d animation libraries
        self.templates = {}
        self.audio = {}
        self.music_cues = {}
        self.meshes = {}
        self.queue = deque()
        self.failures = []
        self.cache = {}

    # ----- identity / references -------------------------------------------------
    @staticmethod
    def oid(obj):
        return f"{obj.assets_file.name}:{obj.path_id}"

    def deref(self, owner, pointer):
        if not isinstance(pointer, dict) or not pointer.get("m_PathID"):
            return None
        try:
            return PPtr(**pointer, assetsfile=owner.assets_file).deref()
        except Exception as exc:  # missing external file / stripped asset
            self.failures.append(f"deref {pointer}: {exc}")
            return None

    def ref(self, owner, pointer):
        """Resolve a PPtr to an exported id, scheduling whatever it points at."""
        target = self.deref(owner, pointer)
        if target is None:
            return None
        key = self.oid(target)
        kind = target.type.name
        try:
            if kind == "GameObject":
                self.queue.append(target)
            elif kind in ("Transform", "RectTransform"):
                go = self.deref(target, target.read_typetree()["m_GameObject"])
                if go is not None:
                    self.queue.append(go)
                    return {"go": self.oid(go), "component": "Transform"}
            elif kind == "MonoBehaviour":
                head = target.parse_monobehaviour_head()
                cls = head.m_Script.read().m_ClassName
                if cls == "tk2dSpriteCollectionData":
                    self.collection(target)
                elif cls == "tk2dSpriteAnimation":
                    self.library(target)
                elif cls == "FsmTemplate":
                    self.template(target)
                elif cls == "MusicCue":
                    self.music_cue(target)
                elif cls in DATA_ASSETS:
                    if key not in self.assets:
                        self.assets[key] = None  # cycle guard
                        raw = self.reader.read(target)
                        self.assets[key] = {"class": cls, "name": raw.get("m_Name", ""), "data": self.convert(target, raw)}
                elif cls in ("DamageReference", "IntReference"):
                    data=self.reader.read(target)
                    return {"asset":key,"class":cls,"value":data["value"]}
                elif cls not in ASSET_BEHAVIOURS:
                    pointer = head.m_GameObject
                    go = self.deref(target, {"m_FileID": pointer.m_FileID, "m_PathID": pointer.m_PathID})
                    if go is not None:
                        self.queue.append(go)
                        return {"go": self.oid(go), "component": cls}
                return {"asset": key, "class": cls}
            elif kind == "Texture2D":
                self.texture(target)
            elif kind == "Sprite":
                self.sprite(target)
            elif kind == "Material":
                self.material(target)
            elif kind == "AudioClip":
                self.audio_clip(target)
            elif kind in ("BoxCollider2D", "CircleCollider2D", "PolygonCollider2D", "EdgeCollider2D", "Rigidbody2D",
                          "SpriteRenderer", "MeshRenderer", "ParticleSystem", "AudioSource", "Animator", "LineRenderer",
                          "ParticleSystemRenderer", "MeshFilter", "TrailRenderer"):
                go = self.deref(target, target.read_typetree()["m_GameObject"])
                if go is not None:
                    self.queue.append(go)
                    return {"go": self.oid(go), "component": kind}
            elif kind == "Mesh":
                from UnityPy.helpers.MeshHelper import MeshHandler
                mesh = target.read()
                h = MeshHandler(mesh)
                h.process()
                self.meshes[key] = dict(name=mesh.m_Name,vertices=[list(p[:3]) for p in h.m_Vertices],
                    normals=[list(p[:3]) for p in (h.m_Normals or [])],triangles=[list(t) for group in h.get_triangles() for t in group],
                    uvs=[list(q[:2]) for q in (h.m_UV0 or [])])
        except Exception as exc:
            self.failures.append(f"ref {kind} {key}: {exc}")
        return {"asset": key, "type": kind}

    def convert(self, owner, value):
        """Copy a typetree value, replacing PPtrs by exported references."""
        if isinstance(value, dict):
            if set(value) == {"m_FileID", "m_PathID"}:
                return self.ref(owner, value)
            return {k: self.convert(owner, v) for k, v in value.items()}
        if isinstance(value, list):
            if len(value) > 4096 and all(isinstance(v, (int, float)) for v in value[:16]):
                return {"omitted_numeric_array": len(value)}
            return [self.convert(owner, v) for v in value]
        if isinstance(value, (bytes, bytearray)):
            return {"omitted_bytes": len(value)}
        return value

    # ----- assets ---------------------------------------------------------------
    def texture(self, obj):
        key = self.oid(obj)
        if key in self.textures:
            return key
        tex = obj.read()
        name = f"tex_{len(self.textures):04d}.png"
        try:
            image = tex.image
            (self.out / "textures").mkdir(parents=True, exist_ok=True)
            image.save(self.out / "textures" / name)
            self.textures[key] = {"file": "textures/" + name, "name": tex.m_Name,
                                  "width": image.width, "height": image.height}
        except Exception as exc:
            self.failures.append(f"texture {tex.m_Name}: {exc}")
            self.textures[key] = {"file": None, "name": tex.m_Name, "width": tex.m_Width, "height": tex.m_Height}
        return key

    def sprite(self, obj):
        key = self.oid(obj)
        if key in self.sprites:
            return key
        self.sprites[key] = {}
        tree = obj.read_typetree()
        rd = tree["m_RD"]
        tex = self.ref(obj, rd["texture"])
        rect = tree["m_Rect"]
        trect = rd.get("textureRect", rect)
        self.sprites[key] = {
            "name": tree["m_Name"], "texture": tex["asset"] if tex else None,
            "rect": [rect["x"], rect["y"], rect["width"], rect["height"]],
            "texture_rect": [trect["x"], trect["y"], trect["width"], trect["height"]],
            "texture_rect_offset": [rd.get("textureRectOffset", {}).get("x", 0), rd.get("textureRectOffset", {}).get("y", 0)],
            "pivot": [tree["m_Pivot"]["x"], tree["m_Pivot"]["y"]],
            "ppu": tree["m_PixelsToUnits"], "offset": [tree["m_Offset"]["x"], tree["m_Offset"]["y"]],
            "settings": rd.get("settingsRaw", 0), "border": tree.get("m_Border")}
        return key

    def material(self, obj):
        key = self.oid(obj)
        if key in self.materials:
            return key
        self.materials[key] = {}
        tree = obj.read_typetree()
        shader = self.deref(obj, tree["m_Shader"])
        shader_name = None
        if shader is not None:
            try:
                sh = shader.read()
                shader_name = sh.m_ParsedForm.m_Name if hasattr(sh, "m_ParsedForm") else getattr(sh, "m_Name", None)
            except Exception:
                shader_name = None
        props = tree.get("m_SavedProperties", {})
        textures = {}
        for name, env in props.get("m_TexEnvs", []):
            if env["m_Texture"]["m_PathID"]:
                ref = self.ref(obj, env["m_Texture"])
                textures[name] = {"texture": ref["asset"] if ref else None,
                                  "scale": [env["m_Scale"]["x"], env["m_Scale"]["y"]],
                                  "offset": [env["m_Offset"]["x"], env["m_Offset"]["y"]]}
        # Unity's unbounded camera-fade shader parameters contain +infinity.
        # Use float's finite maximum for JSON while retaining the source fact.
        unbounded=[]
        def material_float(value):
            if math.isinf(value):
                unbounded.append("+Infinity" if value>0 else "-Infinity")
                return math.copysign(3.4028234663852886e38,value)
            if math.isnan(value): raise ValueError(f"NaN material value in {key}")
            return value
        self.materials[key] = {"name": tree["m_Name"], "shader": shader_name, "textures": textures,
                               "floats": {k: material_float(v) for k, v in props.get("m_Floats", [])},
                               "colors": {k: [material_float(c[a]) for a in ("r","g","b","a")] for k, c in props.get("m_Colors", [])},
                               "keywords": tree.get("m_ValidKeywords") or tree.get("m_ShaderKeywords")}
        if unbounded:self.materials[key]["source_unbounded_values"]=unbounded
        return key

    def music_cue(self, obj):
        """MusicCue: the layered channel clips GameManager's AudioManager plays
        in sync (Main, Action, Sub, Tension, Extra, Bass)."""
        key = self.oid(obj)
        if key in self.music_cues:
            return key
        self.music_cues[key] = {}
        tree = self.reader.read(obj)
        channels = []
        for index, info in enumerate(tree.get("channelInfos") or []):
            clip = self.ref(obj, info.get("clip"))
            channels.append({"channel": index, "clip": clip["asset"] if clip else None, "sync": info.get("sync", 0)})
        self.music_cues[key] = {"name": tree.get("m_Name") or "", "channels": channels,
                                "original_event": tree.get("originalMusicEventName"),
                                "original_track": tree.get("originalMusicTrackNumber")}
        return key

    def audio_clip(self, obj):
        key = self.oid(obj)
        if key in self.audio:
            return key
        clip = obj.read()
        entry = {"name": clip.m_Name, "length": getattr(clip, "m_Length", 0), "file": None}
        self.audio[key] = entry
        try:
            # UnityPy resolves a scene's .resource stream against the wrong
            # file when a level is loaded on its own (FMOD then reports
            # FORMAT). Read the FSB5 bytes from the install directly.
            resource = getattr(clip, "m_Resource", None)
            samples = None
            if resource is not None and resource.m_Source and resource.m_Size:
                path = self.data_dir / Path(resource.m_Source).name
                if path.is_file():
                    with open(path, "rb") as stream:
                        stream.seek(resource.m_Offset)
                        data = stream.read(resource.m_Size)
                else:
                    # Addressables audio streams live inside their CAB bundle.
                    stream = self.env.find_file(Path(resource.m_Source).name)
                    if stream is None: raise FileNotFoundError(resource.m_Source)
                    previous = stream.Position
                    stream.Position = resource.m_Offset
                    try: data = stream.read_bytes(resource.m_Size)
                    finally: stream.Position = previous
                if data[:4] == b"FSB5":
                    import fmod_toolkit
                    samples = fmod_toolkit.raw_to_wav(data, clip.m_Name, clip.m_Channels or 2, clip.m_Frequency or 44100)
            if samples is None:
                samples = clip.samples
            if samples:
                filename, wav = next(iter(samples.items()))
                if wav[:4] == b"RIFF":
                    (self.out / "audio").mkdir(parents=True, exist_ok=True)
                    name = f"snd_{len(self.audio):04d}.wav"
                    (self.out / "audio" / name).write_bytes(wav)
                    entry["file"] = "audio/" + name
        except Exception as exc:
            entry["error"] = str(exc)
            self.failures.append(f"audio {clip.m_Name}: {exc}")
        return key

    def collection(self, obj):
        key = self.oid(obj)
        if key in self.collections:
            return key
        self.collections[key] = {}
        data = self.reader.read(obj)
        textures = []
        for pointer in data["textures"]:
            ref = self.ref(obj, pointer)
            textures.append(ref["asset"] if ref else None)
        materials = []
        for pointer in data.get("materials", []):
            ref = self.ref(obj, pointer)
            materials.append(ref["asset"] if ref else None)
        sprites = []
        for d in data["spriteDefinitions"]:
            sprites.append({"name": d["name"], "material": int(d["materialId"]),
                            "positions": [[p["x"], p["y"]] for p in d["positions"]],
                            "uvs": [[p["x"], p["y"]] for p in d["uvs"]],
                            "indices": d["indices"],
                            "bounds": [d["boundsData"][0]["x"], d["boundsData"][0]["y"],
                                       d["boundsData"][1]["x"], d["boundsData"][1]["y"]] if d.get("boundsData") else None,
                            "flipped": d.get("flipped", 0),
                            "collider": d.get("colliderType", 0),
                            **({"physics2d": int(d.get("physicsEngine", 0)) == 1,
                                "collider_vertices": [[p["x"], p["y"]] for p in d.get("colliderVertices") or []],
                                "polygon_colliders": [[[p["x"], p["y"]] for p in c["points"]] for c in d.get("polygonCollider2D") or []],
                                "edge_colliders": [[[p["x"], p["y"]] for p in c["points"]] for c in d.get("edgeCollider2D") or []]}
                               if d.get("colliderType", 0) >= 2 else {})})
        self.collections[key] = {"name": data.get("spriteCollectionName") or data.get("m_Name"),
                                 "textures": textures, "materials": materials, "sprites": sprites,
                                 "inv_ortho_size": data.get("invOrthoSize", 1.0),
                                 "half_target_height": data.get("halfTargetHeight", 1.0)}
        return key

    def library(self, obj):
        key = self.oid(obj)
        if key in self.libraries:
            return key
        self.libraries[key] = {}
        data = self.reader.read(obj)
        clips = []
        for c in data["clips"]:
            frames = []
            for f in c["frames"]:
                coll = self.ref(obj, f["spriteCollection"])
                frames.append({"collection": coll["asset"] if coll else None, "sprite": f["spriteId"],
                               "trigger": bool(f.get("triggerEvent", 0)), "info": f.get("eventInfo", ""),
                               "int": f.get("eventInt", 0), "float": f.get("eventFloat", 0.0)})
            clips.append({"name": c["name"], "fps": c["fps"], "loop_start": c["loopStart"],
                          "wrap": c["wrapMode"], "frames": frames})
        self.libraries[key] = {"name": data.get("m_Name"), "clips": clips}
        return key

    def template(self, obj):
        key = self.oid(obj)
        if key in self.templates:
            return key
        self.templates[key] = {}
        data = self.reader.read(obj)
        self.templates[key] = self.fsm(obj, data["fsm"])
        return key

    # ----- PlayMaker ------------------------------------------------------------
    def named(self, owner, var, kind):
        """FsmFloat/FsmInt/... -> {"var": name} | {"none": True} | {"v": value}."""
        if not isinstance(var, dict):
            return {"v": var}
        name = var.get("name", "")
        if name:
            return {"var": name}
        if var.get("useVariable"):
            return {"none": True}
        if kind == "GameObject":
            return {"v": self.ref(owner, var.get("value"))}
        if kind == "Object":
            return {"v": self.ref(owner, var.get("value")), "type": var.get("typeName")}
        value = var.get("value")
        return {"v": self.convert(owner, value)}

    def action_params(self, owner, state, version):
        ad = state["actionData"]
        raw = bytes(ad["byteData"])
        kinds, positions, sizes, names = ad["paramDataType"], ad["paramDataPos"], ad["paramByteDataSize"], ad["paramName"]
        strings = ad.get("stringParams") or []

        def text(pos, size):
            if version > 1 and strings:
                return strings[pos]
            return raw[pos:pos + size].decode("utf-8")

        def legacy(pos, size, count, fmt):
            values = struct.unpack("<" + fmt * count, raw[pos:pos + 4 * count])
            flag = raw[pos + 4 * count] if size > 4 * count else 0
            name = raw[pos + 4 * count + 1:pos + size].decode("utf-8") if size > 4 * count + 1 else ""
            if name:
                return {"var": name}
            if flag:
                return {"none": True}
            return {"v": values[0] if count == 1 else list(values)}

        def pool(field, pos):
            items = ad.get(field) or []
            return items[pos] if 0 <= pos < len(items) else None

        def value(i):
            kind, pos, size = kinds[i], positions[i], sizes[i]
            if kind == 0 or kind == 6 or kind == 7:
                return {"v": struct.unpack("<i", raw[pos:pos + 4])[0]}, 1
            if kind == 1:
                return {"v": bool(raw[pos])}, 1
            if kind == 2:
                return {"v": struct.unpack("<f", raw[pos:pos + 4])[0]}, 1
            if kind == 3 or kind == 23:
                return {"v": text(pos, size)}, 1
            if kind in (4, 10, 11, 34):
                return {"v": list(struct.unpack("<4f", raw[pos:pos + 16]))}, 1
            if kind == 8:
                return {"v": list(struct.unpack("<2f", raw[pos:pos + 8]))}, 1
            if kind == 9:
                return {"v": list(struct.unpack("<3f", raw[pos:pos + 12]))}, 1
            if kind in (5, 27):
                return {"v": self.ref(owner, pool("unityObjectParams", pos))}, 1
            if kind == 12:
                count = ad["arrayParamSizes"][pos]
                items, cursor = [], i + 1
                for _ in range(count):
                    item, used = value(cursor)
                    items.append(item)
                    cursor += used
                return {"array": items, "element": ad["arrayParamTypes"][pos]}, cursor - i
            if kind == 40:
                count = ad["customTypeSizes"][pos]
                fields, cursor = {}, i + 1
                for _ in range(count):
                    item, used = value(cursor)
                    fields[names[cursor]] = item
                    cursor += used
                return {"custom": ad["customTypeNames"][pos], "fields": fields}, cursor - i
            if version <= 1:
                if kind == 15:
                    return legacy(pos, size, 1, "f"), 1
                if kind == 16:
                    return legacy(pos, size, 1, "i"), 1
                if kind == 17:
                    name = raw[pos + 2:pos + size].decode("utf-8") if size > 2 else ""
                    if name:
                        return {"var": name}, 1
                    return ({"none": True} if raw[pos + 1] else {"v": bool(raw[pos])}), 1
                if kind == 37:
                    return legacy(pos, size, 2, "f"), 1
                if kind == 28:
                    return legacy(pos, size, 3, "f"), 1
                if kind in (25, 30, 35):
                    return legacy(pos, size, 4, "f"), 1
            simple = {15: ("fsmFloatParams", "Float"), 16: ("fsmIntParams", "Int"), 17: ("fsmBoolParams", "Bool"),
                      18: ("fsmStringParams", "String"), 19: ("fsmGameObjectParams", "GameObject"),
                      24: ("fsmObjectParams", "Object"), 32: ("fsmObjectParams", "Object"),
                      33: ("fsmObjectParams", "Object"), 25: ("fsmColorParams", "Color"),
                      28: ("fsmVector3Params", "Vector3"), 37: ("fsmVector2Params", "Vector2"),
                      30: ("fsmRectParams", "Rect"), 35: ("fsmQuaternionParams", "Quaternion")}
            if kind in simple:
                field, typ = simple[kind]
                return self.named(owner, pool(field, pos), typ), 1
            if kind == 20:
                od = pool("fsmOwnerDefaultParams", pos) or {}
                return {"owner": od.get("ownerOption", 0) == 0,
                        "go": self.named(owner, od.get("gameObject"), "GameObject")}, 1
            if kind == 31:
                et = pool("fsmEventTargetParams", pos) or {}
                od = et.get("gameObject") or {}
                return {"target": et.get("target", 0),
                        "exclude_self": self.named(owner, et.get("excludeSelf"), "Bool"),
                        "owner": od.get("ownerOption", 0) == 0,
                        "go": self.named(owner, od.get("gameObject"), "GameObject"),
                        "fsm_name": self.named(owner, et.get("fsmName"), "String"),
                        "send_to_children": self.named(owner, et.get("sendToChildren"), "Bool"),
                        "fsm_component": self.ref(owner, et.get("fsmComponent"))}, 1
            if kind == 41:
                arr = pool("fsmArrayParams", pos) or {}
                if arr.get("name"):
                    return {"var": arr["name"]}, 1
                return {"array_value": self.convert(owner, arr)}, 1
            if kind == 42:
                en = pool("fsmEnumParams", pos) or {}
                if en.get("name"):
                    return {"var": en["name"]}, 1
                return {"v": en.get("intValue", 0), "enum": en.get("enumName")}, 1
            if kind == 39:
                return {"fsmvar": self.convert(owner, pool("fsmVarParams", pos))}, 1
            if kind == 36:
                return {"property": self.convert(owner, pool("fsmPropertyParams", pos))}, 1
            if kind == 21:
                return {"call": self.convert(owner, pool("functionCallParams", pos))}, 1
            if kind in (14, 22):
                return {"curve": self.convert(owner, pool("animationCurveParams", pos))}, 1
            if kind == 38:
                return {"template_control": self.convert(owner, pool("fsmTemplateControlParams", pos))}, 1
            return {"unsupported": kind, "bytes": raw[pos:pos + size].hex()}, 1

        actions = []
        starts = list(ad["actionStartIndex"]) + [len(names)]
        for number, full in enumerate(ad["actionNames"]):
            if not full and not ad["actionEnabled"][number]:
                actions.append({"type":"","full_type":"","enabled":False,"params":{},
                    "source_note":"Disabled source action with an empty type; stale parameter bytes are not executable."})
                continue
            params = {}
            index = starts[number]
            error = None
            while index < starts[number + 1]:
                try:
                    decoded, used = value(index)
                except Exception as exc:
                    error = f"{names[index]}: {exc}"
                    decoded, used = {"error": str(exc)}, 1
                params[names[index]] = decoded
                index += max(1, used)
            entry = {"type": full.rsplit(".", 1)[-1], "full_type": full,
                     "enabled": bool(ad["actionEnabled"][number]), "params": params}
            if error:
                entry["decode_error"] = error
                self.failures.append(f"action {state['name']}/{entry['type']}: {error}")
            actions.append(entry)
        return actions

    def variables(self, owner, variables):
        out = {}
        for group, items in variables.items():
            if not isinstance(items, list) or not group.endswith("Variables"):
                continue
            kind = group[:-len("Variables")]
            rows = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                row = {"name": item.get("name", ""), "inspector": bool(item.get("showInInspector", 0))}
                if kind in ("gameObject", "object", "material", "texture"):
                    row["v"] = self.ref(owner, item.get("value"))
                    if "typeName" in item:
                        row["type"] = item["typeName"]
                elif kind == "array":
                    row["v"] = self.convert(owner, item)
                elif kind == "enum":
                    row["v"] = item.get("intValue", 0)
                    row["enum"] = item.get("enumName")
                else:
                    row["v"] = self.convert(owner, item.get("value"))
                rows.append(row)
            out[kind] = rows
        return out

    def fsm(self, owner, fsm):
        version = fsm.get("dataVersion", 1)
        states = []
        for s in fsm["states"]:
            states.append({"name": s["name"], "sequence": bool(s.get("isSequence", 0)),
                           "transitions": [{"event": t["fsmEvent"]["name"], "to": t["toState"]} for t in s["transitions"]],
                           "actions": self.action_params(owner, s, version)})
        return {"name": fsm["name"], "start": fsm["startState"], "data_version": version, "states": states,
                "events": [{"name": e["name"], "global": bool(e.get("isGlobal", 0)), "system": bool(e.get("isSystemEvent", 0))}
                           for e in fsm["events"]],
                "global_transitions": [{"event": t["fsmEvent"]["name"], "to": t["toState"]} for t in fsm["globalTransitions"]],
                "variables": self.variables(owner, fsm["variables"]),
                "max_loop": fsm.get("maxLoopCount", 0),
                "restart_on_enable": bool(fsm.get("RestartOnEnable", 1)),
                "keep_delayed_events": bool(fsm.get("keepDelayedEventsOnStateExit", 0)),
                "manual_update": bool(fsm.get("manualUpdate", 0)),
                "handles": {k[len("handle"):]: bool(v) for k, v in fsm.items()
                            if k.startswith("handle") and isinstance(v, int) and v}}

    # ----- scene objects -------------------------------------------------------
    def component(self, comp):
        kind = comp.type.name
        if kind in ("Transform", "RectTransform"):
            return None
        tree = None
        if kind == "MonoBehaviour":
            cls = comp.parse_monobehaviour_head().m_Script.read().m_ClassName
            entry = {"type": cls, "mono": True}
            if cls in SKIP_FIELDS:
                entry["enabled"] = True
                return entry
            try:
                data = self.reader.read(comp)
            except Exception as exc:
                self.failures.append(f"read {cls}: {exc}")
                entry["read_error"] = str(exc)
                return entry
            entry["enabled"] = bool(data.get("m_Enabled", 1))
            if cls == "PlayMakerFSM":
                template = data.get("fsmTemplate") or {}
                instance = self.fsm(comp, data["fsm"])
                if template.get("m_PathID"):
                    tobj = self.deref(comp, template)
                    tkey = self.template(tobj)
                    merged = dict(self.templates[tkey])
                    merged["template"] = tkey
                    merged["name"] = instance["name"]
                    merged["instance_variables"] = instance["variables"]
                    entry["fsm"] = merged
                else:
                    entry["fsm"] = instance
                return entry
            for k in ("m_GameObject", "m_Script", "m_Enabled", "m_Name", "m_EditorHideFlags", "m_EditorClassIdentifier"):
                data.pop(k, None)
            entry["data"] = self.convert(comp, data)
            return entry
        tree = comp.read_typetree()
        entry = {"type": kind, "enabled": bool(tree.get("m_Enabled", 1))}
        if kind in ("BoxCollider2D", "CircleCollider2D", "PolygonCollider2D", "EdgeCollider2D"):
            entry.update({"trigger": bool(tree.get("m_IsTrigger", 0)),
                          "offset": [tree["m_Offset"]["x"], tree["m_Offset"]["y"]],
                          "used_by_effector": bool(tree.get("m_UsedByEffector", 0))})
            if "m_Size" in tree:
                entry["size"] = [tree["m_Size"]["x"], tree["m_Size"]["y"]]
                entry["edge_radius"] = tree.get("m_EdgeRadius", 0)
            if "m_Radius" in tree:
                entry["radius"] = tree["m_Radius"]
            if "m_Points" in tree:
                pts = tree["m_Points"]
                paths = pts.get("m_Paths", []) if isinstance(pts, dict) else [pts]
                entry["paths"] = [[[p["x"], p["y"]] for p in path] for path in paths]
        elif kind == "Rigidbody2D":
            entry.update({"body_type": tree.get("m_BodyType", 0), "simulated": bool(tree.get("m_Simulated", 1)),
                          "mass": tree.get("m_Mass", 1), "gravity_scale": tree.get("m_GravityScale", 1),
                          "linear_drag": tree.get("m_LinearDamping", tree.get("m_LinearDrag", 0)),
                          "angular_drag": tree.get("m_AngularDamping", tree.get("m_AngularDrag", 0)),
                          "constraints": tree.get("m_Constraints", 0), "interpolate": tree.get("m_Interpolate", 0),
                          "collision_detection": tree.get("m_CollisionDetection", 0)})
        elif kind == "SpriteRenderer":
            sprite = self.ref(comp, tree["m_Sprite"])
            mats = [self.ref(comp, m) for m in tree.get("m_Materials", [])]
            c = tree.get("m_Color", {"r": 1, "g": 1, "b": 1, "a": 1})
            entry.update({"sprite": sprite["asset"] if sprite else None, "color": [c["r"], c["g"], c["b"], c["a"]],
                          "flip_x": bool(tree.get("m_FlipX", 0)), "flip_y": bool(tree.get("m_FlipY", 0)),
                          "materials": [m["asset"] if m else None for m in mats],
                          "sorting_layer": tree.get("m_SortingLayerID", 0), "sorting_order": tree.get("m_SortingOrder", 0),
                          "draw_mode": tree.get("m_DrawMode", 0)})
        elif kind == "MeshRenderer":
            mats = [self.ref(comp, m) for m in tree.get("m_Materials", [])]
            entry.update({"materials": [m["asset"] if m else None for m in mats],
                          "sorting_layer": tree.get("m_SortingLayerID", 0), "sorting_order": tree.get("m_SortingOrder", 0)})
        elif kind == "LineRenderer":  # RoR2 lasers / tracer beams
            mats = [self.ref(comp, m) for m in tree.get("m_Materials", [])]
            prm = tree.get("m_Parameters", {})
            grad = prm.get("colorGradient", {})
            nc, na = int(grad.get("m_NumColorKeys", 2)), int(grad.get("m_NumAlphaKeys", 2))
            colors = [[grad.get(f"ctime{i}", 0) / 65535.0, grad[f"key{i}"]["r"], grad[f"key{i}"]["g"], grad[f"key{i}"]["b"]] for i in range(nc) if f"key{i}" in grad]
            alphas = [[grad.get(f"atime{i}", 0) / 65535.0, grad[f"key{i}"]["a"]] for i in range(na) if f"key{i}" in grad]
            entry.update({"materials": [m["asset"] if m else None for m in mats],
                          "positions": [[q["x"], q["y"], q["z"]] for q in tree.get("m_Positions", [])],
                          "world_space": bool(tree.get("m_UseWorldSpace", 1)), "loop": bool(tree.get("m_Loop", 0)),
                          "width": float(prm.get("widthMultiplier", 1.0)),
                          "width_curve": [[k["time"], k["value"]] for k in prm.get("widthCurve", {}).get("m_Curve", [])],
                          "color_keys": colors, "alpha_keys": alphas, "texture_mode": int(prm.get("textureMode", 0)),
                          "alignment": int(prm.get("alignment", 0)),
                          "sorting_layer": tree.get("m_SortingLayerID", 0), "sorting_order": tree.get("m_SortingOrder", 0)})
        elif kind == "MeshFilter":
            mesh = self.deref(comp, tree["m_Mesh"])
            entry["mesh"] = mesh.read().m_Name if mesh is not None else None
            if getattr(self, "export_meshes", False):  # RoR2 effects: the geometry too (projectile ghost models)
                ref = self.ref(comp, tree["m_Mesh"])
                if ref:
                    entry["mesh_asset"] = ref["asset"]
        elif kind == "Light":  # RoR2 effect point lights (drawn as ground glow + halo by lab/ror2_fx)
            c = tree.get("m_Color", {"r": 1, "g": 1, "b": 1, "a": 1})
            entry.update({"light_type": int(tree.get("m_Type", 2)), "color": [c["r"], c["g"], c["b"], c["a"]],
                          "intensity": float(tree.get("m_Intensity", 1.0)), "range": float(tree.get("m_Range", 10.0))})
        elif kind == "TrailRenderer":  # RoR2 projectile trails
            mats = [self.ref(comp, m) for m in tree.get("m_Materials", [])]
            prm = tree.get("m_Parameters", {})
            grad = prm.get("colorGradient", {})
            nc, na = int(grad.get("m_NumColorKeys", 2)), int(grad.get("m_NumAlphaKeys", 2))
            colors = [[grad.get(f"ctime{i}", 0) / 65535.0, grad[f"key{i}"]["r"], grad[f"key{i}"]["g"], grad[f"key{i}"]["b"]] for i in range(nc) if f"key{i}" in grad]
            alphas = [[grad.get(f"atime{i}", 0) / 65535.0, grad[f"key{i}"]["a"]] for i in range(na) if f"key{i}" in grad]
            entry.update({"materials": [m["asset"] if m else None for m in mats], "time": float(tree.get("m_Time", 1.0)),
                          "min_vertex_distance": float(tree.get("m_MinVertexDistance", 0.1)), "emitting": bool(tree.get("m_Emitting", 1)),
                          "width": float(prm.get("widthMultiplier", 1.0)),
                          "width_curve": [[k["time"], k["value"]] for k in prm.get("widthCurve", {}).get("m_Curve", [])],
                          "color_keys": colors, "alpha_keys": alphas, "texture_mode": int(prm.get("textureMode", 0)),
                          "sorting_layer": tree.get("m_SortingLayerID", 0), "sorting_order": tree.get("m_SortingOrder", 0)})
        elif kind == "AudioSource":
            clip = self.ref(comp, tree.get("m_audioClip") or tree.get("m_AudioClip") or {})
            entry.update({"clip": clip["asset"] if clip else None, "volume": tree.get("m_Volume", 1),
                          "pitch": tree.get("m_Pitch", 1), "loop": bool(tree.get("Loop", tree.get("m_Loop", 0))),
                          "play_on_awake": bool(tree.get("m_PlayOnAwake", 0)), "mute": bool(tree.get("Mute", 0))})
        elif kind == "ParticleSystem":
            entry["data"] = self.convert(comp, {k: v for k, v in tree.items() if k not in ("m_GameObject",)})
        elif kind == "ParticleSystemRenderer":
            mats = [self.ref(comp, m) for m in tree.get("m_Materials", [])]
            if tree.get("m_RenderMode", 0) == 4 and tree.get("m_Mesh"):  # mesh particles (RoR2 swing trails, smoke rings)
                mesh_ref = self.ref(comp, tree["m_Mesh"])
                if mesh_ref:
                    entry["mesh"] = mesh_ref["asset"]
            entry.update({"materials": [m["asset"] if m else None for m in mats],
                          "render_mode": tree.get("m_RenderMode", 0), "sorting_order": tree.get("m_SortingOrder", 0),
                          "sorting_layer": tree.get("m_SortingLayerID", 0),
                          "min_particle_size": tree.get("m_MinParticleSize", 0), "max_particle_size": tree.get("m_MaxParticleSize", .5),
                          "length_scale": tree.get("m_LengthScale", 2), "velocity_scale": tree.get("m_VelocityScale", 0),
                          "sort_mode": tree.get("m_SortMode", 0),
                          # RoR2 starbursts: wide quads offset radially by the pivot (in particle sizes) and rotated
                          "pivot": [float((tree.get("m_Pivot") or {}).get(a, 0.0)) for a in ("x", "y", "z")],
                          "alignment": tree.get("m_RenderAlignment", 0)})
        elif kind == "Animator":
            ctrl = self.deref(comp, tree.get("m_Controller") or {})
            entry["controller"] = ctrl.read().m_Name if ctrl is not None else None
            if ctrl is not None:
                states, default = self.animator_states(ctrl)
                if states:
                    entry["states"] = states
                    entry["default_state"] = default
        else:
            entry["data_keys"] = list(tree)[:12]
        return entry

    def animator_states(self, ctrl):
        """Layer-0 states of an AnimatorController with their single clip's length,
        speed, loop flag and AnimationEvents (time, function, string/float/int args).
        Blend trees with several clips keep the first clip's timing."""
        cache = getattr(self, "_animator_cache", None)
        if cache is None:
            cache = self._animator_cache = {}
        key = (ctrl.assets_file.name, ctrl.path_id)
        if key in cache:
            return cache[key]
        result = ({}, None)
        try:
            tree = ctrl.read_typetree()
            if "m_Controller" not in tree:  # AnimatorOverrideController and others: not modelled
                cache[key] = result
                return result
            tos = {int(k): v for k, v in tree.get("m_TOS", [])}
            clips = []
            for ptr in tree.get("m_AnimationClips", []):
                reader = self.deref(ctrl, ptr)
                if reader is None:
                    clips.append(None)
                    continue
                ct = reader.read_typetree()
                muscle = ct.get("m_MuscleClip", {})
                clips.append({
                    "name": ct.get("m_Name", ""),
                    "length": float(muscle.get("m_StopTime", 0.0)) - float(muscle.get("m_StartTime", 0.0)),
                    "loop": bool(muscle.get("m_LoopTime", False)),
                    "events": [[float(e.get("time", 0)), e.get("functionName", ""), e.get("data", ""),
                                float(e.get("floatParameter", 0)), int(e.get("intParameter", 0))]
                               for e in ct.get("m_Events", [])],
                })
            machines = tree["m_Controller"].get("m_StateMachineArray", [])
            states, default = {}, None
            if machines:
                sm = machines[0]["data"]
                arr = sm.get("m_StateConstantArray", [])
                for index, st in enumerate(arr):
                    d = st["data"]
                    name = tos.get(d["m_NameID"], str(d["m_NameID"]))
                    full = tos.get(d.get("m_FullPathID", 0), name)
                    clip = None
                    for bt in d.get("m_BlendTreeConstantArray", []):
                        for node in bt["data"].get("m_NodeArray", []):
                            cid = node["data"].get("m_ClipID", -1)
                            if 0 <= cid < len(clips) and clips[cid] is not None:
                                clip = clips[cid]
                                break
                        if clip:
                            break
                    info = {"speed": float(d.get("m_Speed", 1.0)), "full_path": full}
                    if clip:
                        info.update({"clip": clip["name"], "length": clip["length"], "loop": clip["loop"], "events": clip["events"]})
                    states[name] = info
                    if index == sm.get("m_DefaultState", 0):
                        default = name
            result = (states, default)
        except Exception as exc:  # unusual controller layout: keep the plain controller name
            self.failures.append(f"animator {getattr(ctrl, 'path_id', '?')}: {exc}")
        cache[key] = result
        return result

    def root_of(self, go):
        tree = go.read_typetree()
        transform = None
        for pair in tree["m_Component"]:
            comp = self.deref(go, pair["component"])
            if comp is not None and comp.type.name in ("Transform", "RectTransform"):
                transform = comp
                break
        while transform is not None:
            father = transform.read_typetree()["m_Father"]
            if not father.get("m_PathID"):
                break
            transform = self.deref(transform, father)
        if transform is None:
            return go
        return self.deref(transform, transform.read_typetree()["m_GameObject"])

    def export_hierarchy(self, go, scene_object):
        root = self.root_of(go)
        stack = [(root, None)]
        while stack:
            current, parent = stack.pop()
            key = self.oid(current)
            if key in self.objects:
                continue
            tree = current.read_typetree()
            entry = {"name": tree["m_Name"], "parent": parent, "active": bool(tree["m_IsActive"]),
                     "layer": tree.get("m_Layer", 0), "tag": tree.get("m_TagString", tree.get("m_Tag", "")),
                     "prefab": not scene_object, "components": [], "children": []}
            self.objects[key] = entry
            transform_obj = None
            for pair in tree["m_Component"]:
                comp = self.deref(current, pair["component"])
                if comp is None:
                    continue
                if comp.type.name in ("Transform", "RectTransform"):
                    transform_obj = comp
                    continue
                try:
                    exported = self.component(comp)
                except Exception as exc:
                    self.failures.append(f"component {comp.type.name} on {tree['m_Name']}: {exc}")
                    exported = {"type": comp.type.name, "error": str(exc)}
                if exported is not None:
                    entry["components"].append(exported)
            if transform_obj is not None:
                t = transform_obj.read_typetree()
                p, r, s = t["m_LocalPosition"], t["m_LocalRotation"], t["m_LocalScale"]
                entry["position"] = [p["x"], p["y"], p["z"]]
                entry["rotation"] = [r["x"], r["y"], r["z"], r["w"]]
                entry["scale"] = [s["x"], s["y"], s["z"]]
                for child in t["m_Children"]:
                    child_t = self.deref(transform_obj, child)
                    if child_t is None:
                        continue
                    child_go = self.deref(child_t, child_t.read_typetree()["m_GameObject"])
                    if child_go is not None:
                        entry["children"].append(self.oid(child_go))
                        stack.append((child_go, key))
            else:
                entry["position"], entry["rotation"], entry["scale"] = [0, 0, 0], [0, 0, 0, 1], [1, 1, 1]

    def run(self, out):
        self.out = out
        out.mkdir(parents=True, exist_ok=True)
        scene_roots = []
        for obj in list(self.env.objects):
            if obj.type.name != "GameObject":
                continue
            if obj.assets_file is not None and obj.assets_file.name not in self.scene_files:
                continue
            root = self.root_of(obj)
            if self.oid(root) not in scene_roots:
                scene_roots.append(self.oid(root))
            self.export_hierarchy(obj, True)
        while self.queue:
            go = self.queue.popleft()
            if self.oid(go) in self.objects:
                continue
            self.export_hierarchy(go, False)
        world = {"scene": self.scene, "scene_index": self.scene_index, "roots": scene_roots, "globals": self.globals,
                 "objects": self.objects, "collections": self.collections, "libraries": self.libraries,
                 "textures": self.textures, "sprites": self.sprites, "materials": self.materials,
                 "audio": self.audio, "music_cues": self.music_cues, "templates": self.templates, "meshes": self.meshes,
                 "assets": self.assets, "failures": self.failures}
        (out / "world.json").write_text(json.dumps(world, separators=(",", ":")), encoding="utf-8")
        return world


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("key", choices=sorted(ENCOUNTERS) + ["all"])
    parser.add_argument("--source", type=Path, default=DEFAULT)
    args = parser.parse_args()
    keys = sorted(ENCOUNTERS) if args.key == "all" else [args.key]
    for key in keys:
        started = time.time()
        exporter = Exporter(args.source, ENCOUNTERS[key])
        world = exporter.run(ROOT / "extracted/hollow_knight" / key / "world")
        fsms = sum(1 for o in world["objects"].values() for c in o["components"] if c.get("type") == "PlayMakerFSM")
        print(f"{key}: {len(world['objects'])} objects, {fsms} FSMs, {len(world['collections'])} sprite collections, "
              f"{len(world['libraries'])} animation libraries, {len(world['textures'])} textures, "
              f"{len(world['audio'])} audio clips, {len(world['failures'])} failures ({time.time() - started:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
