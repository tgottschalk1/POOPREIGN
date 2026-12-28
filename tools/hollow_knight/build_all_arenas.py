"""Build the six scene-baked Hollow Knight arenas, then install them together."""
import json, shutil, subprocess, sys
from pathlib import Path
from build_arena import ARENAS, DEFAULT, ROOT, main, stopped

def run(install=False):
    if install:stopped()
    works=[main(False,DEFAULT,key) for key in ARENAS]
    if not install:return works
    stopped();backup=ROOT/"extracted/hollow_knight/arena_install_backup";backup.mkdir(parents=True,exist_ok=True)
    chr_target=ROOT/"mod/chr";map_target=ROOT/"mod/map";chr_target.mkdir(parents=True,exist_ok=True)
    for index,(key,work) in enumerate(zip(ARENAS,works)):
        for source in (work/"package/chr").iterdir():
            target=chr_target/source.name
            if target.exists():shutil.copy2(target,backup/source.name)
            shutil.copy2(source,target)
        if index==0:
            for source in (work/"package/event").glob("*"):
                target=ROOT/"mod/event"/source.name;target.parent.mkdir(parents=True,exist_ok=True)
                if target.exists():
                    saved=backup/"event"/source.name;saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,saved)
                shutil.copy2(source,target)
            for source in (work/"package/material").iterdir():
                target=ROOT/"mod/material"/source.name;target.parent.mkdir(parents=True,exist_ok=True)
                if target.exists():
                    saved=backup/"material"/source.name;saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,saved)
                if source.name=="allmaterial.matbinbnd.dcx" and target.exists():  # shared bundle: merge, never overwrite
                    sys.path.insert(0,str(ROOT/"tools")); from merge_materials import merge as merge_materials
                    merge_materials(source,target,replace=lambda n:n.startswith("c[hk_"),backup_dir=backup/"material_merge")
                else: shutil.copy2(source,target)
            for source in (work/"package/map").rglob("*"):
                if source.is_file():
                    target=map_target/source.relative_to(work/"package/map");target.parent.mkdir(parents=True,exist_ok=True)
                    if target.exists():
                        saved=backup/"map"/source.relative_to(work/"package/map");saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,saved)
                    shutil.copy2(source,target)
        config=json.loads((ROOT/"data/arenas"/(ARENAS[key]+".json")).read_text())
        shutil.copy2(work/"spec.json",ROOT/"extracted/sekiro/roster_specs"/(config["scenery_model"]+".json"))
    subprocess.run([sys.executable,str(ROOT/"tools/convert/build_sekiro_regulation.py"),"--install"],cwd=ROOT,check=True)
    return works

if __name__=="__main__":
    run("--install" in sys.argv)
