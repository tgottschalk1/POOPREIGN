"""Build real native weapon receivers, separate from movement capsules.

Each distinct measured source size gets a private c8440..c8499 physics model.
The ragdoll body is mapped to Master and centered at the proxy root: the shared
Pure Vessel pelvis offset must never displace another boss's weapon receiver.
Stage by default; --install backs up and copies the complete checked package.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from build_arena import ROOT, TOOL, stopped

IDENT = dict(t=[0, 0, 0, 0], r=[0, 0, 0, 1], s=[1, 1, 1, 0])


def run(install=False):
    stopped()
    work = ROOT / "extracted/hollow_knight/build" / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-query")
    work.mkdir(parents=True)
    def nr(*args):
        p = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, capture_output=True, text=True)
        with (work/"build.log").open("a", encoding="utf-8") as log: log.write(p.stdout+p.stderr)
        if p.returncode: raise RuntimeError((p.stdout+p.stderr)[-3000:])
    profiles_path = ROOT/"data/hollow_knight_hurt_profiles.json"
    profiles = json.loads(profiles_path.read_text())
    sizes = sorted({(p["radius"],p["height"]) for f in profiles.values() for p in f.values()})
    assigned = {(p["radius"],p["height"]):p["model"] for f in profiles.values() for p in f.values() if "model" in p}
    for radius,height in sizes:
        if (radius,height) not in assigned:
            used = set(assigned.values())
            # c8470..c8479 are the Silksong arena scenery hosts (tools/silksong/arena_configs.py).
            model = next((f"c{i}" for i in range(8440,8500) if f"c{i}" not in used and not 8470 <= i <= 8479
                          and not (ROOT/f"mod/chr/c{i}.chrbnd.dcx").exists()),None)
            if model is None: raise ValueError("Hollow Knight receiver model range exhausted")
            assigned[radius,height] = model
    source = work/"source"
    source.mkdir()
    for p in (ROOT/"mod/chr").glob("c8421*.dcx"): shutil.copy2(p,source/p.name)
    combat=json.loads((ROOT/"mod/hollow_knight/pure_vessel/combat.json").read_text())
    nr("hk-query-idle",source/"c8421.anibnd.dcx",combat["projectile_idle"]["animation"])
    nr("binder-get",source/"c8421.chrbnd.dcx",300,work/"reference.hkx")
    nr("binder-get",source/"c8421.chrbnd.dcx",500,work/"reference.hkxpwv")
    nr("binder-get",source/"c8421.anibnd.dcx",4000000,work/"skeleton.hkx")
    nr("skeleton-export",work/"skeleton.hkx",work/"skeleton.json")
    bones=len(json.loads((work/"skeleton.json").read_text())["bones"])
    package=work/"package/chr"
    package.mkdir(parents=True)
    for (radius,height),model in sorted(assigned.items()):
        nr("relocate-owned-chr",source,"c8421",model,package)
        # A horizontal capsule is necessary when width exceeds height. Its
        # local Z axis is turned onto screen X by the bridge's fixed yaw.
        width=radius*2
        r=min(radius,height/2)
        extent=max(width,height)/2-r
        axis=[0,0,extent] if width>height else [0,extent,0]
        rag=dict(ragdoll_skeleton=dict(name="Ragdoll_Pelvis",bones=[dict(name="Ragdoll_Pelvis",parent=-1,**IDENT)]),
            bodies=[dict(name="Ragdoll_Pelvis",position=[0,0,0],orientation=[0,0,0,1],a=[-v for v in axis],b=axis,radius=r,mass=80)],
            mappers=[dict(skeletonA="c8421",skeletonB="Ragdoll_Pelvis",simple=[dict(a=0,b=0,**IDENT)],chain=[],unmapped=[],extracted=IDENT),
                     dict(skeletonA="Ragdoll_Pelvis",skeletonB="c8421",simple=[dict(a=0,b=0,**IDENT)],chain=[],unmapped=list(range(1,bones)),extracted=IDENT)])
        spec=work/f"{model}.json"
        spec.write_text(json.dumps(rag))
        raw=work/f"{model}.hkx"
        fixed=work/f"{model}_fixed.hkx"
        nr("nr-ragdoll",work/"reference.hkx",spec,work/"skeleton.hkx",raw)
        p=subprocess.run([sys.executable,str(ROOT/"tools/convert/hk_fix_relarrays.py"),str(raw),str(fixed),str(work/"reference.hkx")],capture_output=True,text=True)
        if p.returncode: raise RuntimeError(p.stdout+p.stderr)
        nr("binder-set",package/f"{model}.chrbnd.dcx",300,f"{model}.hkx",fixed)
        nr("binder-set",package/f"{model}.chrbnd.dcx",500,f"{model}.hkxpwv",work/f"{model}.hkxpwv")
        print(f"{model}: native damage capsule {width:.4f} x {height:.4f} m, mapped to Master",flush=True)
    for f in profiles.values():
        for p in f.values(): p["model"]=assigned[p["radius"],p["height"]]
    (work/"profiles.json").write_text(json.dumps(profiles,indent=2)+"\n")
    nr("hk-query-audit",work/"profiles.json",package)
    receipts=[]
    if install:
        stopped()
        for src in [*package.glob("*.dcx"),source/"c8421.anibnd.dcx"]:
            dest=ROOT/"mod/chr"/src.name
            before=None
            if dest.exists():
                before=hashlib.sha256(dest.read_bytes()).hexdigest()
                backup=work/"previous/chr"/dest.name
                backup.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(dest,backup)
            shutil.copy2(src,dest)
            receipts.append(dict(path=str(dest.relative_to(ROOT)),before=before,after=hashlib.sha256(dest.read_bytes()).hexdigest()))
        shutil.copy2(profiles_path,work/"previous_profiles.json")
        shutil.copy2(work/"profiles.json",profiles_path)
        (work/"installed_assets.json").write_text(json.dumps(receipts,indent=2)+"\n")
    print(work)
    return work


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install",action="store_true")
    run(parser.parse_args().install)
