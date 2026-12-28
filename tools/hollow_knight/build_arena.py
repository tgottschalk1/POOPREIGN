"""Build empty Pure Vessel arena scenery using the owner's HK and Nightreign installs.

    tools/.venv/Scripts/python.exe tools/hollow_knight/build_arena.py --install

No boss model, animation, AI, attacks or effects are imported. A noncombat
native scenery host carries a flat emissive backdrop and floor skirt. A sky
platform supplies collision; the DLL supplies plane/end constraints.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys

from PIL import Image

from extract_arena import extract, DEFAULT

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ror2"))
from ror2_extract import write_dds

TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
ARENAS = {"pure_vessel":"hollow_knight_pure_vessel", "nightmare_king_grimm":"hollow_knight_nightmare_king_grimm",
          "absolute_radiance":"hollow_knight_absolute_radiance", "hornet_sentinel":"hollow_knight_hornet_sentinel",
          "sisters_of_battle":"hollow_knight_sisters_of_battle", "watcher_knights":"hollow_knight_watcher_knights", "failed_champion":"hollow_knight_failed_champion", "soul_tyrant":"hollow_knight_soul_tyrant", "lost_kin":"hollow_knight_lost_kin", "white_defender":"hollow_knight_white_defender", "grey_prince_zote":"hollow_knight_grey_prince_zote", "winged_nosk":"hollow_knight_winged_nosk", "great_nailsage_sly":"hollow_knight_great_nailsage_sly", "paintmaster_sheo":"hollow_knight_paintmaster_sheo", "god_tamer":"hollow_knight_god_tamer"}


def stopped():
    if '"nightreign.exe"' in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Close Nightreign before building/installing arena assets")


def main(install, source, arena):
    if install:stopped()
    if arena.startswith("silksong_"):
        # Baked by tools/silksong/arena.py from the Silksong install.
        src = ROOT/"extracted/silksong"/arena.removeprefix("silksong_")
        if not (src/"scene.json").exists(): raise RuntimeError(f"Run tools/silksong/arena.py {arena.removeprefix('silksong_')} first")
    else:
        src = extract(source,arena)
    work = ROOT / "extracted/hollow_knight/build" / datetime.now().strftime("%Y%m%d-%H%M%S")
    work.mkdir(parents=True)

    def nr(*args):
        result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, capture_output=True, text=True)
        (work / f"{args[0]}.log").write_text(result.stdout+result.stderr)
        if result.returncode:
            raise RuntimeError((result.stdout+result.stderr)[-2500:])

    # Existing native donor pipeline; every source read is through NrTool/VFS.
    donor = work / "donor"
    nr("extract", "/chr/c4600.chrbnd.dcx", donor)
    nr("extract", "/chr/c4600.anibnd.dcx", donor)
    nr("skeleton-export", donor / "c4600.anibnd.dcx.unpacked/skeleton.hkx", work / "skeleton.json")
    skeleton = json.loads((work / "skeleton.json").read_text())
    nodes = [{"name": b["name"], "parent": b["parent"], "t": b["t"][:3], "q": b["r"], "s": b["s"][:3]} for b in skeleton["bones"]]
    if nodes[0]["name"].lower() != "master":
        raise RuntimeError("Scenery donor root changed; recheck skin binding")
    textures = work / "textures"
    textures.mkdir()
    info = {}
    # Power-of-two dimensions keep every BC mip block-aligned.
    config = json.loads((ROOT / "data/arenas"/(ARENAS.get(arena,"hollow_knight_"+arena)+".json")).read_text())
    DST=config["scenery_model"]
    npc=config["scenery_npc_param"]
    arena_image=Image.open(src/"arena.png").convert("RGBA")
    if arena!="absolute_radiance":
        arena_image=arena_image.resize((4096,2048),Image.Resampling.LANCZOS)
    if arena_image.width>16384 or arena_image.height>16384:
        raise RuntimeError(f"Arena texture exceeds the D3D12 16K limit: {arena_image.size}")
    for name, image, kind in [(DST+"_arena", arena_image, "a"),
                              ("c8420_black", Image.new("RGBA", (8,8),(0,0,0,255)), "a"),
                              ("c8420_normal", Image.new("RGBA", (8,8),(128,128,128,255)), "n")]:
        info[name] = write_dds(image,textures/(name+".dds"),kind)
    camera = config["camera"]
    measurements = json.loads((src/"scene.json").read_text())
    lo, bottom, hi, top = measurements["bounds"]
    scale = config["source_world_scale"]
    # Host is six metres behind the play plane, out of weapon/character collision.
    host_depth = 6.0
    backdrop_depth = .5
    ratio = (camera["distance"]+backdrop_depth)/camera["distance"]
    center_y = camera["height"]
    xlo, xhi = (lo-measurements["center_x"])*scale*ratio, (hi-measurements["center_x"])*scale*ratio
    ylo = center_y+((bottom-measurements["floor_y"])*scale-center_y)*ratio
    yhi = center_y+((top-measurements["floor_y"])*scale-center_y)*ratio

    def quad(points, material, uv=None):
        return {"material": material, "positions": points, "normals": [[0,0,1]]*4,
                "tangents": [[1,0,0,1]]*4, "uvs": uv or [[0,1],[1,1],[1,0],[0,0]],
                "bone_indices": [[0,0,0,0]]*4, "bone_weights": [[1,0,0,0]]*4,
                "triangles": [[0,1,2],[0,2,3]]}

    # Native sky collision is invisible; do not cover the source floor artwork
    # with a foreground plane.
    meshes = [quad([[xlo,ylo,backdrop_depth-host_depth],[xhi,ylo,backdrop_depth-host_depth],
                    [xhi,yhi,backdrop_depth-host_depth],[xlo,yhi,backdrop_depth-host_depth]],0)]
    model = {"nodes": nodes, "meshes": meshes, "materials": [
        {"name":"HK arena emissive scenery", "albedo":"c8420_black", "normal":"c8420_normal", "emissive":DST+"_arena", "cull":0}],
        "textures":info,"dummies":[]}
    (work/"model.json").write_text(json.dumps(model))
    package = work/"package"
    nr("clone-chr","c4600",DST,package)
    nr("clone-beh","c4600",DST,package)
    nr("unity-model",work/"model.json",textures,donor/"c4600.chrbnd.dcx",work,DST)
    nr("arena-rigid",work/(DST+".flver"))
    nr("arena-material",package/"material/allmaterial.matbinbnd.dcx",ROOT/"data/arenas")
    nr("binder-replace",package/"chr"/(DST+".chrbnd.dcx"),200,work/(DST+".flver"))
    # No cloth or native donor effects are part of this scenery.
    nr("binder-remove",package/"chr"/(DST+".chrbnd.dcx"),700,1200)
    for lod in ("h","l"):
        shutil.copy2(work/f"{DST}_{lod}.texbnd.dcx",package/"chr")
    settings = {"behaviorVariationId":int(DST[1:])*10,"hp":999999,"getSoul":0,"isNoDamageMotion":1,
                "hitRadius":.01,"hitHeight":.01,"chrHitRadius":.01,"chrHitHeight":.01,
                "lockDist":0,"disableLockOnAng":180,"itemLotId_enemy":-1,"itemLotId_map":-1}
    settings.update({f"lockGazePoint{i}":-1 for i in range(8)})
    settings.update({f"modelDispMask{i}":1 for i in range(32)})
    rows = [{"param":"NpcParam","id":npc,"copy_from":46000000,"name":config["name"]+" scenery (noncombat)","set":settings},
            {"param":"NpcThinkParam","id":npc,"copy_from":46000000,"name":"HK scenery - no AI", "set":{
                "logicId":0,"battleGoalID":0,"eye_dist":0,"ear_dist":0,"nose_dist":0,"searchEye_dist":0,
                "goalAction_ToCaution":0,"goalAction_ToCautionImportant":0,"goalAction_ToSearchLv1":0,
                "goalAction_ToSearchLv2":0,"goalAction_ToDisappear":0}}]
    (work/"spec.json").write_text(json.dumps({"rows":rows},indent=2))
    nr("param-check",work/"spec.json")
    # Real native collision at Y=509.31, with no Roundtable visual geometry.
    arena_map = work/"map_source"
    for path in ["/map/mapstudio/m10_00_00_00.msb.dcx", *[
        f"/map/m10/m10_00_00_00/{lod}10_00_00_00.hkx{ext}"
        for lod in ("h", "l") for ext in ("bhd", "bdt")]]:
        nr("extract",path,arena_map)
    nr("arena-map",arena_map,ROOT/"data/arenas")
    shutil.copytree(arena_map/"package/map",package/"map")
    events = ROOT / "extracted/nightreign/native_encounters/event/m10_00_00_00.emevd.dcx"
    nr("arena-events", events, ROOT/"data/arenas", package/"event/m10_00_00_00.emevd.dcx")
    (work/"build_report.json").write_text(json.dumps({"source":measurements,"host_depth":host_depth,
        "backdrop_depth":backdrop_depth,"world_scale":scale,"package":str(package),"no_boss":True},indent=2))
    if install:
        stopped()
        target = ROOT/"mod/chr"
        target.mkdir(parents=True,exist_ok=True)
        for f in (package/"chr").glob(DST+"*"):
            if (target/f.name).exists():
                backup = work/"previous"; backup.mkdir(exist_ok=True); shutil.copy2(target/f.name,backup/f.name)
            shutil.copy2(f,target/f.name)
        for f in [*(package/"map").rglob("*"), *(package/"event").glob("*")]:
            if f.is_file():
                relative = f.relative_to(package)
                dest = ROOT/"mod"/relative
                if dest.exists():
                    backup = work/"previous"/relative
                    backup.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(dest,backup)
                dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(f,dest)
        for f in (package/"material").iterdir():
            dest=ROOT/"mod/material"/f.name
            if dest.exists():
                backup=work/"previous/material"/f.name;backup.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,backup)
            dest.parent.mkdir(parents=True,exist_ok=True)
            if f.name=="allmaterial.matbinbnd.dcx" and dest.exists():  # shared bundle: merge, never overwrite (ER materials)
                sys.path.insert(0,str(ROOT/"tools")); from merge_materials import merge as merge_materials
                merge_materials(f,dest,replace=lambda n:n.startswith("c[hk_"),backup_dir=work/"previous/material_merge")
            else: shutil.copy2(f,dest)
        shutil.copy2(work/"spec.json",ROOT/"extracted/sekiro/roster_specs"/(DST+".json"))
        subprocess.run([sys.executable,str(ROOT/"tools/convert/build_sekiro_regulation.py"),"--install"],cwd=ROOT,check=True)
    print(f"Arena {'installed' if install else 'staged'}: {work}")
    return work


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install",action="store_true")
    p.add_argument("--source",type=Path,default=DEFAULT)
    p.add_argument("--arena",default="pure_vessel",help="Hollow Knight key or silksong_<key>")
    args=p.parse_args()
    main(args.install,args.source,args.arena)
