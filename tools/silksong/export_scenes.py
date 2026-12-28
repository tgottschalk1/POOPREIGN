"""Export requested Silksong bosses through the shared source-world schema."""
import argparse
import json
import sys

from sources import DEFAULT,ROOT,Environment,bundle_index

sys.path.insert(0,str(ROOT/"tools/hollow_knight"))
from export_world import Exporter

# Hornet's own FSMs that boss scenes hand outcomes to (multi-hit wounds, roar
# stuns, grabs). They run on the runtime's hero stand-in.
HERO_FSMS=("Roar and Wound States",)


def roster():return json.loads((ROOT/"data/silksong_roster.json").read_text())["bosses"]


def hero_fsms(exporter,env):
    bundle=env.load_file(str(env.directory/"heroloading_assets_all.bundle"),is_dependency=False)
    files={n for n,f in bundle.files.items() if hasattr(f,"objects")}
    hero=next(o for o in env.objects if o.type.name=="GameObject" and o.assets_file and o.assets_file.name in files and o.read().m_Name=="Hero_Hornet")
    out=[]
    for c in hero.read().m_Components:
        comp=(c.component if hasattr(c,"component") else c).deref()
        if comp.type.name!="MonoBehaviour" or comp.parse_monobehaviour_head().m_Script.read().m_ClassName!="PlayMakerFSM":continue
        data=exporter.component(comp)
        if data and data.get("fsm",{}).get("name") in HERO_FSMS:out.append(data)
    # Hornet's own body is the Nightreign player here: keep only effect prefabs
    # her FSM spawns from other bundles, not her prefab hierarchy.
    from collections import deque
    exporter.queue=deque(g for g in exporter.queue if not (g.assets_file and g.assets_file.name in files))
    return out


def export(boss,index=None):
    if not boss["scene"]:raise ValueError(f"Source scene not yet identified for {boss['name']}")
    env=Environment(index=index)
    files=env.load_scene(boss["scene"])
    for additive in boss.get("additive_scenes",[]): files.update(env.load_scene(additive))
    scene=next((key.rsplit("/",1)[-1] for key in env.container if key.endswith(".unity")),boss["scene"]+".unity")
    exporter=Exporter(DEFAULT,scene,environment=env,scene_files=files,globals_cache=ROOT/"extracted/silksong/playmaker_globals.json")
    path=ROOT/"extracted/silksong"/boss["key"]/"world"
    exporter.out=path
    path.mkdir(parents=True,exist_ok=True)
    hero=hero_fsms(exporter,env)  # queued prefabs/assets are exported by run()
    world=exporter.run(path)
    world["hero_components"]=hero
    world["source_game"]="silksong"
    world["actor_names"]=[n.lower() for n in boss.get("fight",{}).get("actors",[])]
    world["start_events"]=boss.get("fight",{}).get("start_events",[])
    world["source_version"]=env.source_version
    world["source_scene_bundle"]=boss["scene"]
    world["additive_scenes"]=boss.get("additive_scenes",[])
    (path/"world.json").write_text(json.dumps(world,separators=(",",":")),encoding="utf-8")
    print(f"{boss['key']}: {len(world['objects'])} objects, {len(world['textures'])} textures, {len(hero)} hero FSMs, {len(world['failures'])} export failures",flush=True)
    if world["failures"]:
        print("\n".join(world["failures"][:30]),flush=True)
    return world


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keys",nargs="+",choices=[b["key"] for b in roster()]+["all"])
    args=parser.parse_args()
    index=bundle_index()
    for boss in roster():
        if boss["key"] in args.keys or "all" in args.keys:export(boss,index)
