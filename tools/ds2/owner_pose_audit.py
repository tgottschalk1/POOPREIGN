"""Render DS2's decoded NSA pose on installed geometry without starting a game.

Uses NrTool for binder access, avoiding Soulstruct's global log side effect.
The reference-bind gate cannot detect incorrectly animated extra FLVER bones.
"""
import argparse
import re

import numpy as np
from PIL import Image, ImageDraw

import nsa
from ds2_common import OUT, ROOT, SRC, nrtool, read_json, write_json


def trs(t, q, s=(1, 1, 1)):
    x, y, z, w = q
    m = np.eye(4)
    m[:3, :3] = [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                 [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                 [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]
    m[:3, 3] = t
    m[:3, :3] = m[:3, :3] @ np.diag(s)
    return m


def render(chr_id, dst, anim=0, frame=0, inherit_helpers=False, staged=False):
    out = OUT / "owner_test_20261208" / chr_id
    out.mkdir(parents=True, exist_ok=True)
    src = SRC / chr_id
    clip = next(c for c in read_json(src / "export/clips/manifest.json")["clips"] if c.get("anim_id") == anim and c["status"] == "ok")
    bank = next(p for p in (src / "files").glob("*.anibnd.dcx"))
    index = nrtool("inspect", bank).stdout
    items = re.findall(r"^\s+(\d+)\s+Flag\d+\s+\d+\s+(.+?)\s+->", index, re.M)
    for name, target in [(clip["source_entry"], out / f"{anim}.nsa"), (".nmb", out / "rig.nmb")]:
        entry = next(int(i) for i, path in items if path.endswith(name))
        nrtool("binder-get", bank, entry, target)
    rig = nsa.rig((out / "rig.nmb").read_bytes())
    decoded = nsa.decode((out / f"{anim}.nsa").read_bytes())
    frame = min(frame, decoded["frames"]-1)
    pose = {}
    world = [np.eye(4)]
    for i, (name, parent) in enumerate(rig[1:], 1):
        local = trs(nsa.to_flver_pos(decoded["pos"][frame][i-1]), nsa.to_flver_quat(decoded["quat"][frame][i-1]))
        world.append(world[parent] @ local)
        pose[name] = world[-1]
    dump = out / ("staged_mesh.json" if staged else "installed_mesh.json")
    model = (OUT / "owner_test_20261208/models" / dst / "package/chr" if staged else ROOT / "mod/chr") / f"{dst}.chrbnd.dcx"
    nrtool("flver-mesh-dump", model, dump)
    mesh = read_json(dump)
    if inherit_helpers or staged:
        if staged:
            bones = read_json(OUT / "owner_test_20261208/models" / dst / "skeleton.json")["bones"]
            bind_local = {b["name"]: {**b, "t": b["t"][:3], "s": b["s"][:3],
                                     "parent": bones[b["parent"]]["name"] if b["parent"] >= 0 else None} for b in bones}
        else:
            bind_local = read_json(src / "flver_bind.json")
        def inherit(name):
            if name in pose:
                return pose[name]
            b = bind_local.get(name)
            if b is None:
                return np.eye(4)
            local = trs(b["t"], b["r"], b["s"])
            pose[name] = inherit(b["parent"]) @ local if b["parent"] else local
            return pose[name]
        for name in mesh["nodes"]:
            inherit(name)
    pos = np.asarray(mesh["positions"])
    idx, wts = np.asarray(mesh["bones"]), np.asarray(mesh["weights"])
    binds = [np.asarray(b).reshape(4,4).T for b in mesh["bind"]]
    skin = np.asarray([pose[n] @ np.linalg.inv(b) if n in pose else np.eye(4) for n, b in zip(mesh["nodes"], binds)])
    hom = np.c_[pos, np.ones(len(pos))]
    posed = sum(wts[:, k, None] * np.einsum("nij,nj->ni", skin[idx[:, k]], hom)[:, :3] for k in range(4))
    extra = {n: int(np.sum(np.any((idx == i) & (wts > 0), axis=1))) for i, n in enumerate(mesh["nodes"]) if n not in pose and np.any((idx == i) & (wts > 0))}
    faces = np.asarray(mesh["faces"])
    image = Image.new("RGB", (1200, 620), (25, 27, 32))
    draw = ImageDraw.Draw(image)
    for panel, vertices in enumerate((pos, posed)):
        lo, hi = vertices.min(0), vertices.max(0)
        scale = 550 / max(hi[0]-lo[0], hi[1]-lo[1])
        tri = vertices[faces]
        normals = np.cross(tri[:,1]-tri[:,0], tri[:,2]-tri[:,0])
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)+1e-9
        for i in np.argsort(tri[:,:,2].mean(1)):
            pts = [(panel*600+25+(p[0]-lo[0])*scale, 580-(p[1]-lo[1])*scale) for p in tri[i]]
            g = int(50+180*abs(normals[i,2]))
            draw.polygon(pts, fill=(g,g,g))
        draw.text((panel*600+10, 10), f"{chr_id} {dst}: {'bind' if panel == 0 else f'NSA {anim} frame {frame}'}", fill="white")
    suffix = "_staged" if staged else "_inherit" if inherit_helpers else ""
    image.save(out / f"pose_{anim}_{frame}{suffix}.png")
    report = dict(source=chr_id, model=dst, mesh=str(model.relative_to(ROOT)), animation=anim, frame=frame, unanimated_weighted_nodes=extra,
                  bind_extent=np.ptp(pos, axis=0).tolist(), posed_extent=np.ptp(posed, axis=0).tolist())
    write_json(out / f"pose_{anim}_{frame}{suffix}.json", report)
    print(report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("chr")
    p.add_argument("dst")
    p.add_argument("--animation", type=int, default=0)
    p.add_argument("--frame", type=int, default=0)
    p.add_argument("--inherit-helpers", action="store_true")
    p.add_argument("--staged", action="store_true", help="pose the repaired model with its appended reference-local helper bones")
    a = p.parse_args()
    render(a.chr, a.dst, a.animation, a.frame, a.inherit_helpers, a.staged)
