"""Build Bazelgeuse's actual scale mesh for the flying and stationary Bullet stages."""
import json
from pathlib import Path
import os
import subprocess

import numpy as np
from PIL import Image
import mhw_extract
import mhw_mod3
import mhw_tex

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STAGE = ROOT/"extracted/mhw/fidelity22"
WORK = STAGE/"scale"
NATIVE = ROOT/"extracted/build/c5370-20261005-121429-200198/native_vfx"
NAME = "s96714"
FALL, FUSE = 96714001, 96714002


def build():
    WORK.mkdir(parents=True, exist_ok=True)
    base = ROOT/"extracted/mhw/files/em/em118/00/mod"
    bones, _, _, meshes = mhw_mod3.read(base/"em118_00_bomb.mod3")
    assert not bones and len(meshes) == 1
    mesh = meshes[0]
    flip = np.array([1, 1, -1])
    points = mesh.positions*flip*.01
    verts = np.c_[points, mesh.normals*flip, mesh.tangents[:,:3]*flip,
                  -np.sign(mesh.tangents[:,3]), mesh.uvs[0]]
    (WORK/"mesh.json").write_text(json.dumps(dict(name=NAME, vertices=verts.tolist(),
                                                   indices=mesh.triangles[:,[0,2,1]].flatten().tolist())))
    # Native S[A] only has one albedo. Source BM alpha is a material mask.
    albedo = np.asarray(mhw_tex.read(base/"em118_00_bomb_BM.tex"))[:,:,:3]
    emission = np.asarray(mhw_tex.read(base/"em118_00_bomb_EM.tex"))[:,:,:3]
    opaque = Image.fromarray(np.maximum(albedo, emission)).convert("RGBA")
    mhw_extract.write_bc7_srgb(opaque, WORK/"scale.dds")
    effects = []
    for eid, height in ((FALL, 0), (FUSE, -float(points[:,1].min()))):
        path = WORK/f"{eid}.fxr"
        subprocess.run(["node", HERE/"scale_effect.mjs", path, str(eid), NAME[1:], str(height)], check=True)
        effects.append(dict(id=eid, input=str(path), textures=[NAME+"_a"], models=[NAME]))
    native = NATIVE/"source_binder"
    check = [native/"sfxbnd_commoneffects.ffxbnd.dcx", *(ROOT/"mod/sfx").glob("*.ffxbnd.dcx")]
    pack = dict(models=[dict(name=NAME,input="scale.flver")], effects=effects,
                textures=[dict(name=NAME+"_a",input="scale.tpf")], collision_binders=list(map(str,check)))
    (WORK/"pack.json").write_text(json.dumps(pack,indent=1))
    env = dict(os.environ, DOTNET_CLI_HOME=str(WORK), DOTNET_CLI_TELEMETRY_OPTOUT="1",
               DOTNET_GENERATE_ASPNET_CERTIFICATE="false", DOTNET_ADD_GLOBAL_TOOLS_TO_PATH="false")
    subprocess.run(["dotnet","build",HERE/"ScaleEffect","-c","Release","--artifacts-path",WORK/"artifacts",
                    "-o",WORK/"bin"],env=env,check=True)
    out = STAGE/"package/sfx/sfxbnd_c6714.ffxbnd.dcx"
    out.parent.mkdir(parents=True,exist_ok=True)
    import shutil
    for dll in (WORK/"bin").glob("oo2core*.dll"):
        shutil.copy2(dll, WORK/dll.name)
    subprocess.run([WORK/"bin/ScaleEffect.exe",WORK,next(native.rglob("s80201.flver")),
                    NATIVE/"template_binder/sfxbnd_c7500.ffxbnd.dcx",ROOT/"mod/sfx"/out.name,out],check=True)
    spec = json.loads((ROOT/"extracted/sekiro/roster_specs/c6714.json").read_text())
    changed = []
    for row in spec["rows"]:
        if row["param"] != "Bullet" or row["set"].get("sfxId_Bullet") != 646612:
            continue
        assert "scale" in row["name"] and row["set"]["atkId_Bullet"] == -1
        row["set"]["sfxId_Bullet"] = FUSE if row["name"] == "MHW scale fuse" else FALL
        changed.append(row["set"]["sfxId_Bullet"])
    assert changed.count(FUSE) == changed.count(FALL) == 3
    path = STAGE/"roster_specs/c6714.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(spec,indent=1))
    subprocess.run([ROOT/"tools/NrTool/bin/out/NrTool.exe","param-check",path],check=True)


if __name__ == "__main__":
    build()
