"""Create per-boss encounter manifests from local HK atlases and the verified NR combat host.

Attack timing, hit windows and damage remain driven by the native, dodge/parry-aware
Nightreign TAE path. The source sprites and per-boss move sequences are separate data.
"""
import argparse, copy, json, shutil
import math
from pathlib import Path
from build_arena import ROOT, stopped

SOURCE_SCALE=.45

def rotate_z(q,x,y):
    z,w=q[2],q[3]
    return ((1-2*z*z)*x-2*z*w*y,2*z*w*x+(1-2*z*z)*y)

def capsule_from_points(points):
    """Conservative capsule for a 2D source collider; output NR-local coordinates."""
    if len(points)<3:return None
    xy=[(float(p[0]),float(p[1])) for p in points]
    mx=sum(p[0] for p in xy)/len(xy);my=sum(p[1] for p in xy)/len(xy)
    xx=sum((p[0]-mx)**2 for p in xy)/len(xy)
    yy=sum((p[1]-my)**2 for p in xy)/len(xy)
    xy_cov=sum((p[0]-mx)*(p[1]-my) for p in xy)/len(xy)
    angle=.5*math.atan2(2*xy_cov,xx-yy)
    ux,uy=math.cos(angle),math.sin(angle);vx,vy=-uy,ux
    along=[(p[0]-mx)*ux+(p[1]-my)*uy for p in xy]
    across=[abs((p[0]-mx)*vx+(p[1]-my)*vy) for p in xy]
    radius=max(across)
    lo,hi=min(along),max(along)
    # Source side-view X maps to the Nightreign plane's negative local Z.
    def nr(s):
        x=mx+ux*s;y=my+uy*s
        return [0.0,y*SOURCE_SCALE,-x*SOURCE_SCALE]
    return {"a":nr(lo),"b":nr(hi),"radius":radius*SOURCE_SCALE}

def native_capsules(shape):
    result=[]
    kind=shape["type"]
    if kind=="CircleCollider2D":
        x,y,z=shape["center"]
        return [{"a":[0.0,y*SOURCE_SCALE,-x*SOURCE_SCALE],
                 "b":[0.0,y*SOURCE_SCALE,-x*SOURCE_SCALE],
                 "radius":shape["radius"]*SOURCE_SCALE}]
    paths=[]
    if kind=="PolygonCollider2D":
        paths=shape.get("paths",[])
    elif kind=="BoxCollider2D":
        cx,cy,_=shape["center"];sx,sy=shape["size"]
        q=shape["rotation"]
        corners=[]
        for dx in (-sx/2,sx/2):
            for dy in (-sy/2,sy/2):
                rx,ry=rotate_z(q,dx,dy);corners.append([cx+rx,cy+ry,0.0])
        paths=[corners]
    for path in paths:
        capsule=capsule_from_points(path)
        if capsule:result.append(capsule)
    return result

PROFILES={
"nightmare_king_grimm":{"title":"NIGHTMARE KING GRIMM","death":["Death Stun","Reform End"],"plans":{
"slash":["Slash Antic","Slash 1","Slash Recover","Slash 2","Slash Recover","Slash 3","Slash Recover"],
"dash":["Air Dash Antic","Air Dash","Air Dash","Air Dash"],
"smallshot":["Cast Antic","Firebat","Firebat","Cast Return"],
"dstab":["Pillar Antic","Pillar Burst","Pillar Burst","Pillar End","Pillar Antic","Pillar Burst","Pillar Burst","Pillar End"],
"counter":["Explode Antic","Explode","Explode","Explode","Explode"],
"focus":["Cast Antic","Cast","Cast","Cast Return","Cast Return"],
"tendril":["Spike Ready","Spike Antic","Spike Up","Spike Down","Spike Cancel"]}},
"absolute_radiance":{"title":"ABSOLUTE RADIANCE","death":["Death","Death"],"plans":{
"slash":["Nail Antic","Nail Fly","Nail End","Nail Antic","Nail Fly","Nail End","Recover"],
"dash":["Beam Antic","Beam","Beam End","Beam End"],
"smallshot":["Orb Appear","Knight Ball","Knight Ball","Orb End"],
"dstab":["Spike Floor Antic","Spike Floor Idle","Spike Up","Spike Down","Spike Floor Idle","Spike Up","Spike Down","Spike Floor End"],
"counter":["Stun","Stun Rise","Stun Rise","Recover","Recover"],
"focus":["Sun Antic","Cast","Cast","Beam End","Recover"],
"tendril":["Tendril1 Up","Tendril1 Down","Tendril2 Up","Tendril2 Down","Tendril3 Down"]}},
"hornet_sentinel":{"title":"HORNET SENTINEL","death":["Death Air","Death Air"],"plans":{
"slash":["Jump Antic","G Dash","G Dash Recover1","Jump Antic","G Dash","G Dash Recover2","Idle"],
"dash":["G Dash Antic","G Dash","G Dash Recover1","G Dash Recover2"],
"smallshot":["Throw Antic","Throw","Needle","Throw Recover"],
"dstab":["Jump Antic","Jump","Hard Land","Land","Jump","Hard Land","Land","Idle"],
"counter":["Counter Antic","Counter Stance","Counter End","Counter Attack 1","Counter Attack Recover","Counter Attack 2","Counter Attack Recover"],
"focus":["Sphere Antic G","Sphere Attack","Sphere Ball","Sphere Recover G","Idle"],
"tendril":["Barb Spike Antic","Barb Spike","Barb Thread","Barb Loose","Barb Break"]}},
"sisters_of_battle":{"title":"SISTERS OF BATTLE","death":["Death Air","Death Land"],"plans":{
"slash":["Dash Antic","Dash Attack","Dash Recover","Dash Antic","Dash Attack","Dash Recover","Wall Ready"],
"dash":["Dash Antic","Dash Attack","Dash Recover","Dash Leave"],
"smallshot":["Throw Antic","Throw","Mantis Air Projectile","Projectile Break"],
"dstab":["Dstab Arrive","Dstab Attack","Dstab Land","Dstab Attack","Dstab Land","Wall Leave 1","Wall Leave 2","Dash Leave"],
"counter":["Wall Ready","Wall Leave 1","Wall Leave 2","Dash Arrive","Dash Recover"],
"focus":["Throw Antic","Throw","Lance","Projectile Break","Dash Recover"],
"tendril":["Dash Arrive","Dash Antic","Dash Attack","Dash Recover","Dash Leave"]}},
"watcher_knights":{"title":"WATCHER KNIGHTS","death":["Death Air","Death Land"],"plans":{
"slash":["Slash Antic","Slash1","Slash1 Recover","Slash2","Slash2 Recover","Slash1","Slash1 Recover"],
"dash":["Roll Start","Roll","Roll Bounce","Roll End"],
"smallshot":["Roar","Roar Start","RoarToIdle","Idle"],
"dstab":["Roll Start","Roll","Roll Bounce","Roll","Roll Bounce","Roll End","Turn","Idle"],
"counter":["Turn","Slash Antic","Slash1","Slash1 Recover","Turn"],
"focus":["Roar Start","Roar","RoarToIdle","Idle","Idle"],
"tendril":["Roll Start","Roll","Roll Bounce","Roll End","Idle"]}}
}

# PlayMaker damage objects are named independently from their animation states.
# These aliases preserve the source-specific collider geometry in each attack.
HITBOX_ALIASES={
"nightmare_king_grimm":{"G Dash":"Dash Spike","G Dash Antic":"Dash Spike",
                         "AD Fire":"Dash Spike", "Air Dash":"Dash Spike","Air Dash Antic":"Dash Spike"},
"absolute_radiance":{"Beam":"Radiant Beam","Beam Antic":"Radiant Beam"},
"hornet_sentinel":{"G Dash":"Hit GDash","G Dash Antic":"Hit GDash","A Dash":"Hit ADash",
                    "Throw":"Needle","CA 1":"Hit Counter 1","CA 2":"Hit Counter 2", "Sphere":"Sphere Ball"},
"sisters_of_battle":{"Dash Attack":"Dash Hit"},
"watcher_knights":{"Slash1":"Slash1 Hit","Slash2":"Slash2 Hit"},
}

# These are short source-atlas impact/trail clips layered over the native
# Nightreign attack proxy. They are presentation only; native TAE judges still
# determine damage and roll/Deflect behavior.
VISUAL_EFFECTS={
    "nightmare_king_grimm": {"G Dash":"G Dash Effect", "Air Dash":"G Dash Effect"},
    "hornet_sentinel": {"G Dash":"G Dash Effect", "A Dash":"Air Dash Effect", "Throw":"Throw Effect"},
    "watcher_knights": {"Slash1":"Slash Effect", "Slash2":"Slash Effect"},
}

SOURCE_CHOICES={
    "nightmare_king_grimm": {
        "1":("Move Choice", {"FIREBATS":"smallshot", "SLASH":"slash", "AIR DASH":"dash", "SPIKES":"tendril", "PILLARS":"dstab"}),
        "2":("Move Choice", {"FIREBATS":"smallshot", "SLASH":"slash", "AIR DASH":"dash", "SPIKES":"tendril", "PILLARS":"dstab"}),
        "3":("Move Choice", {"FIREBATS":"smallshot", "SLASH":"slash", "AIR DASH":"dash", "SPIKES":"tendril", "PILLARS":"dstab"}),
    },
    "absolute_radiance": {
        "1":("A1 Choice", {"NAIL R SWEEP":"slash", "NAIL L SWEEP":"slash", "NAIL TOP SWEEP":"slash", "EYE BEAMS":"dash", "BEAM SWEEP L":"dash", "BEAM SWEEP R":"dash", "NAIL FAN":"slash", "ORBS":"smallshot"}),
        "2":("A2 Choice", {"NAIL LR SWEEP":"slash", "NAIL FAN":"slash", "ORBS":"smallshot", "EYE BEAMS":"dash", "BEAM SWEEP L":"dash", "BEAM SWEEP R":"dash"}),
        "3":("A2 Choice", {"NAIL LR SWEEP":"slash", "NAIL FAN":"slash", "ORBS":"smallshot", "EYE BEAMS":"dash", "BEAM SWEEP L":"dash", "BEAM SWEEP R":"dash"}),
    },
    "hornet_sentinel": {
        "1":("Move Choice A", {"AIRDASH":"dstab", "SPHERE A":"focus", "G DASH":"dash", "THROW":"smallshot"}),
        "2":("Move Choice A", {"AIRDASH":"dstab", "SPHERE A":"focus", "G DASH":"dash", "THROW":"smallshot"}),
        "3":("Move Choice A", {"AIRDASH":"dstab", "SPHERE A":"focus", "G DASH":"dash", "THROW":"smallshot"}),
    },
    "sisters_of_battle": {
        "1":("Attack Choice", {"DASH":"dash", "DSTAB":"dstab", "THROW":"smallshot"}),
        "2":("Attack Choice", {"DASH":"dash", "DSTAB":"dstab", "THROW":"smallshot"}),
        "3":("Attack Choice", {"DASH":"dash", "DSTAB":"dstab", "THROW":"smallshot"}),
    },
    "watcher_knights": {
        "1":("Move Choice", {"CHARGE ROLL":"dash", "JUMP ROLL":"dstab", "SLASH":"slash"}),
        "2":("Move Choice", {"CHARGE ROLL":"dash", "JUMP ROLL":"dstab", "SLASH":"slash"}),
        "3":("Move Choice", {"CHARGE ROLL":"dash", "JUMP ROLL":"dstab", "SLASH":"slash"}),
    },
}

# Alternate source-state tables remain separate so their range gates and event
# weights can be selected by runtime context instead of merging them.
SOURCE_ALTERNATES={
    "hornet_sentinel": {
        "B":("Move Choice B", {"AIRDASH":"dstab", "SPHERE A":"focus", "G DASH":"dash", "COUNTER":"counter"}),
    },
    "watcher_knights": {
        "B":("In Range Double", {"CHARGE ROLL":"dash", "JUMP ROLL":"dstab", "SLASH":"slash", "BACK ROLL":"backroll"}),
    },
}

def decode_source_choice(source, wanted, mapping):
    for control in source.get("controls",[]):
        state=control.get("states",{}).get(wanted)
        if not state:continue
        action=next((a for a in state.get("actions",[]) if a.get("type") in ("SendRandomEventV2","SendRandomEventV3")),None)
        if not action:continue
        params=action.get("params",{});events=params.get("events",[]);weights=params.get("weights",[]);limits=params.get("eventMax",[])
        policy={};events_out=[]
        for i,event in enumerate(events):
            family=mapping.get(str(event).strip().upper())
            if not family or i>=len(weights):continue
            weight=weights[i]
            weight=float(weight.get("value",0)) if isinstance(weight,dict) else float(weight)
            maximum=limits[i] if i<len(limits) else 2
            maximum=int(maximum.get("value",2)) if isinstance(maximum,dict) else int(maximum)
            if weight>0:
                if family in policy:
                    policy[family]["weight"]+=weight
                    policy[family]["max_consecutive"]=max(policy[family]["max_consecutive"],maximum)
                else:policy[family]={"weight":weight,"max_consecutive":maximum}
                events_out.append({"event":event,"family":family,"weight":weight,"max_consecutive":maximum})
        if policy:return {"source_state":wanted,"action":action["type"],"events":events_out,"moves":policy}
    raise ValueError(f"decoded source FSM is missing choice state {wanted}")

def source_choice_policy(key, source):
    specs=SOURCE_CHOICES.get(key)
    if not specs:return None
    states={};phase_moves={}
    for phase,(wanted,mapping) in specs.items():
        decoded=decode_source_choice(source,wanted,mapping)
        states[phase]={k:decoded[k] for k in ("source_state","action","events")}
        phase_moves[phase]=decoded["moves"]
    alternates={}
    for branch,(wanted,mapping) in SOURCE_ALTERNATES.get(key,{}).items():
        branch_phases={};branch_states={}
        for phase in specs:
            decoded=decode_source_choice(source,wanted,mapping)
            branch_states[phase]={k:decoded[k] for k in ("source_state","action","events")}
            branch_phases[phase]=decoded["moves"]
        alternates[branch]={"states":branch_states,"phase_moves":branch_phases}
    return {"states":states,"phase_moves":phase_moves,"alternates":alternates}

def source_choice_conditions(key, source):
    if key=="hornet_sentinel":
        state=source["controls"][0]["states"]["Can Throw?"]
        thresholds={}
        for action in state.get("actions",[]):
            params=action.get("params",{})
            if action.get("type")!="FloatTestToBool":continue
            target=params.get("float2",{}).get("variable")
            if target in ("Throw X R","Throw X L"):
                thresholds[target]=float(params["float2"]["value"])
        if set(thresholds)!={"Throw X R","Throw X L"}:
            raise ValueError("Hornet Can Throw? source range conditions are incomplete")
        scene=json.loads((ROOT/"extracted/hollow_knight"/key/"scene.json").read_text(encoding="utf-8"))
        return {"source_state":"Can Throw?","source_center_x":float(scene["center_x"]),
                "source_scale":SOURCE_SCALE,"right_threshold":thresholds["Throw X R"],
                "left_threshold":thresholds["Throw X L"],"alternate_branch":"B","mode":"x_thresholds"}
    if key=="watcher_knights":
        state=source["controls"][0]["states"]["Set Time"]
        gate=next((a["params"] for a in state.get("actions",[]) if a.get("type")=="IntCompare" and
                   a.get("params",{}).get("integer1",{}).get("variable")=="Other Knights"),None)
        if not gate or gate.get("integer2",{}).get("value")!=1:
            raise ValueError("Watcher Knights source Double-count gate is missing")
        return {"source_state":"Set Time","count_variable":"Other Knights",
                "greater_than":int(gate["integer2"]["value"]),"alternate_branch":"B","mode":"living_actors"}
    return None

def phase_schedule(key, source):
    exact=source_choice_policy(key,source)
    return copy.deepcopy(exact["phase_moves"])

def source_hitbox_catalog(source):
    catalog={}
    for obj in source.get("combat_objects",[]):
        damage=next((c for c in obj.get("components",[]) if c.get("type")=="DamageHero"),None)
        colliders=[c.get("source_shape") for c in obj.get("components",[])
                   if "Collider2D" in c.get("type","") and c.get("source_shape")]
        if not colliders:continue
        catalog[obj["name"]]={"source_object":obj["name"],"hierarchy":obj.get("hierarchy",[]),
            "has_damage_component":damage is not None,
            "damage":damage.get("damage",damage.get("data",{}).get("damageDealt",0)) if damage else 0,
            "damage_enabled":damage.get("enabled",False) if damage else False,"colliders":colliders,
            "native_capsules":[capsule for shape in colliders for capsule in native_capsules(shape)]}
    return catalog

def attach_source_hitboxes(key, result, source):
    catalog=source_hitbox_catalog(source)
    aliases=HITBOX_ALIASES.get(key,{})
    normalized=lambda value:"".join(c.lower() for c in value if c.isalnum())
    for steps in result["plans"].values():
        for step in steps:
            wanted=aliases.get(step["source_state"],step["source_state"])
            step["source_hitboxes"]=[entry for name,entry in catalog.items()
                if entry["has_damage_component"] and normalized(name)==normalized(wanted)]
    result["source_hitbox_catalog"]=catalog

def nearest(available,candidates):
    for name in candidates:
        if name in available:return name
    raise RuntimeError(f"none of the source animation aliases exist: {candidates}")

def build(key,install=False):
    if install:stopped()
    profile=PROFILES[key];source_dir=ROOT/"mod/hollow_knight"/key
    extracted_dir=ROOT/"extracted/hollow_knight"/key/"boss"
    source_manifest=extracted_dir/"boss.json" if (extracted_dir/"boss.json").exists() else source_dir/"boss.json"
    source=json.loads(source_manifest.read_text(encoding="utf-8"));available=set(source["animations"])
    base=json.loads((ROOT/"mod/hollow_knight/pure_vessel/combat.json").read_text(encoding="utf-8"))
    result=copy.deepcopy(base);result["intro"]=[];result["title"]=profile["title"]
    if key=="watcher_knights":
        result["plans"]["backroll"]=copy.deepcopy(result["plans"]["dash"])
        for step in result["plans"]["backroll"]:
            step["speed"]=-abs(float(step.get("speed",0)))
        profile["plans"]["backroll"]=["Roll Start","Roll","Roll Bounce","Roll End"]
    result["phase_thresholds"]=[2/3,1/3] if key=="absolute_radiance" else [0.0,0.0]
    result["phase_weights"]=phase_schedule(key,source)
    result["source_choice_policy"]=source_choice_policy(key,source)
    result["alternate_phase_weights"]={name:spec["phase_moves"] for name,spec in result["source_choice_policy"]["alternates"].items()}
    conditions=source_choice_conditions(key,source)
    if conditions:result["source_choice_conditions"]=conditions
    result["source_fsm"]=source.get("controls",[]);result["source_actor"]=source["source_object"]
    result["source_combat_objects"]=source.get("combat_objects",[])
    result["source_hp"]=source.get("source_hp",base["source_hp"])
    result["native_hp"]=max(1000,int(result["source_hp"])*10)
    result["status"]="Source atlas + mapped attack-state sequence on native dodge/parry-aware Nightreign hit windows. Actor rosters use independent native bodies; source-specific hazards remain incomplete."
    result["idle"]["sprite"]=nearest(available,["Idle","Throne Idle"])
    result["death"]["sprite"]=nearest(available,profile["death"])
    result["idle"]["effect"]="";result["idle"]["projectile"]=""
    result["death"]["effect"]="";result["death"]["projectile"]=""
    from fidelity_source import configure
    configure(key,source,result)
    attach_source_hitboxes(key,result,source)
    native_audio={}
    def add_audio(step):
        if "animation" not in step:return
        cues=source.get("audio_events",{}).get(step["source_state"],[])
        if cues:native_audio.setdefault(str(step["animation"]),[]).extend({"t":cue["t"],"volume":cue["volume"],
            "pitch_min":cue.get("pitch_min",1),"pitch_max":cue.get("pitch_max",1),"files":[cue["file"]]} for cue in cues)
    add_audio(result["idle"]);add_audio(result["death"])
    for steps in result["plans"].values():
        for step in steps:add_audio(step)
    out=ROOT/"extracted/hollow_knight/build"/("encounter_"+key);out.mkdir(parents=True,exist_ok=True)
    path=out/"combat.json";path.write_text(json.dumps(result,indent=2),encoding="utf-8")
    (out/"audio.json").write_text(json.dumps({"clips":native_audio},indent=2),encoding="utf-8")
    staged_audio=out/"audio";staged_audio.mkdir(exist_ok=True)
    for sound in (extracted_dir/"audio").glob("*.wav"):
        shutil.copy2(sound,staged_audio/sound.name)
    if install:
        raise RuntimeError("Source timelines require rebuilding native clips: run build_boss.py --install")
        stopped();shutil.copy2(path,source_dir/"combat.json")
        shutil.copy2(source_manifest,source_dir/"boss.json")
        for texture in source.get("textures",[]):
            file=extracted_dir/texture
            if file.exists():shutil.copy2(file,source_dir/texture)
        music=extracted_dir/"music.wav"
        if music.exists():shutil.copy2(music,source_dir/"music.wav")
        audio_root=ROOT/"mod/audio"/("hollow_knight_"+key);audio_root.mkdir(parents=True,exist_ok=True)
        shutil.copy2(out/"audio.json",audio_root/"audio.json")
        for sound in staged_audio.glob("*.wav"):
            shutil.copy2(sound,audio_root/sound.name)
    roster = {"sisters_of_battle": 3, "watcher_knights": 6}.get(key, 1)
    print(f"{key}: {len(result['plans'])} mapped attack families / {len(source['animations'])} source clips; {roster} actor(s)")
    return path

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("key",choices=PROFILES);p.add_argument("--install",action="store_true")
    a=p.parse_args();build(a.key,a.install)
