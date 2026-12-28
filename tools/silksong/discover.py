"""Index source scene object names and candidate boss scenes without launching Silksong."""
import argparse
import json
import re

from sources import DEFAULT,ROOT,Environment,bundle_index

PATTERN=re.compile(r"grand.?mother|last.?judge|seth|trobbio|moorwing|widow|beast.?fly|cog.?danc|clover.?danc|carmel|karmel|lost.?lace|lace.?boss|silk.?boss",re.I)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenes",nargs="*")
    args=parser.parse_args()
    index=bundle_index()
    scenes=args.scenes or [p.stem for p in sorted((DEFAULT/"StreamingAssets/aa/StandaloneWindows64/scenes_scenes_scenes").glob("*.bundle"))]
    path=ROOT/"extracted/silksong/scene_inventory.json"
    result=json.loads(path.read_text()) if path.exists() else {}
    for i,name in enumerate(scenes):
        if name in result:continue
        env=Environment(index=index)
        files=env.load_scene(name)
        names=sorted({o.read().m_Name for o in env.objects if o.type.name=="GameObject" and o.assets_file.name in files})
        matches=[n for n in names if PATTERN.search(n)]
        result[name]=dict(scene_files=sorted(files),objects=names,matches=matches)
        path.write_text(json.dumps(result,indent=2))
        if matches:print(name,':',', '.join(matches),flush=True)
        elif i%25==0:print(f"scanned {i+1}/{len(scenes)}: {name}",flush=True)
    print(f"Indexed {len(result)} scenes: {path}",flush=True)


if __name__=="__main__":main()
