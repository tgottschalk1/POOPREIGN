"""Export Hornet's own PlayMaker FSMs (Hero_Hornet prefab) for reference.

Boss scenes hand some outcomes to the hero's FSMs (multi-hit wounds, roar
stuns, bind). This writes their states/actions to
extracted/silksong/hero/hero_fsms.json so the runtime's hero stand-in can be
checked against the source. Read-only; nothing from the hero is installed.
"""
import json
import sys

from sources import DEFAULT, ROOT, Environment

sys.path.insert(0, str(ROOT / "tools/hollow_knight"))
from export_world import Exporter


def main():
    env = Environment()
    bundle = env.load_file(str(env.directory / "heroloading_assets_all.bundle"), is_dependency=False)
    files = {n for n, f in bundle.files.items() if hasattr(f, "objects")}
    exporter = Exporter(DEFAULT, "Hero_Hornet", environment=env, scene_files=files,
                        globals_cache=ROOT / "extracted/silksong/playmaker_globals.json")
    exporter.out = ROOT / "extracted/silksong/hero"
    exporter.out.mkdir(parents=True, exist_ok=True)
    hero = next(o for o in env.objects if o.type.name == "GameObject" and o.assets_file.name in files and o.read().m_Name == "Hero_Hornet")
    out = {}
    def walk(go, path):
        tree = go.read()
        for c in tree.m_Components:
            comp = (c.component if hasattr(c, "component") else c).deref()
            if comp.type.name != "MonoBehaviour": continue
            if comp.parse_monobehaviour_head().m_Script.read().m_ClassName != "PlayMakerFSM": continue
            data = exporter.component(comp)
            if data and data.get("fsm"): out[f"{path}/{data['fsm']['name']}"] = data["fsm"]
        transform = tree.m_Transform.deref().read()
        for child in transform.m_Children:
            g = child.deref().read().m_GameObject.deref()
            walk(g, path + "/" + g.read().m_Name)
    walk(hero, "Hero_Hornet")
    path = exporter.out / "hero_fsms.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{len(out)} hero FSMs -> {path}")


if __name__ == "__main__":
    main()
