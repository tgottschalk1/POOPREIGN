"""Offline posed render of a converted model (no game launch): the staged / installed FLVER posed with one exported clip
frame, skinned with the model's own bind, drawn front and side to a PNG.

    tools/.venv/Scripts/python.exe tools/ds3/render_pose.py <model .flver | chrbnd> <skeleton.json> <clip json> <out.png> [--frame N]

Pipeline: NrTool flver-mesh-dump (positions, faces, global bone indices / weights, node bind worlds) -> clip tracks
decoded with soulstruct's spline decoder (tools/convert/soulstruct_fixes for ThreeComp48) -> skeleton world pose (bones
without a track keep the reference pose) -> skinning = inverse(bind world) x posed world -> flat-shaded triangles.
A broken rig shows here exactly as in game (stretched spikes), so a model is checked before it is installed.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import soulstruct_fixes  # noqa: E402,F401
from soulstruct.havok.spline_compression import SplineCompressedAnimationData  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"


def trs(t, r, s):
    x, y, z, w = r[:4]
    m = np.eye(4)
    m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) @ np.diag(s[:3])
    m[:3, 3] = t[:3]
    return m


def pose(skeleton, clip, frame):
    """World matrices (column vectors) of every skeleton bone at a clip frame."""
    bones = skeleton["bones"]
    local = [trs(b["t"], b["r"], b["s"]) for b in bones]
    data = clip.get("_decoded")  # decoding the spline is most of the cost: once per clip (attack_reach samples many frames)
    if data is None:
        data = clip["_decoded"] = SplineCompressedAnimationData(list(base64.b64decode(clip["data_b64"])),
                                                                clip["numberOfTransformTracks"], clip["spline"]["numBlocks"])
    per_block = clip["spline"]["maxFramesPerBlock"]
    block, f = min(int(frame // per_block), len(data.blocks) - 1), frame % per_block
    for track, bone in enumerate(clip["binding"]["transformTrackToBoneIndices"]):
        if 0 <= bone < len(bones):
            q = data.blocks[block][track].get_trs_transform_at_frame(float(f))
            local[bone] = trs(list(map(float, q.translation.data)), list(map(float, q.rotation.data)), list(map(float, q.scale.data)))
    world = []
    for i, b in enumerate(bones):
        world.append(world[b["parent"]] @ local[i] if b["parent"] >= 0 else local[i])
    return {b["name"]: world[i] for i, b in enumerate(bones)}


def render(mesh, posed, out, title, size=520, masks=None):
    from PIL import Image, ImageDraw
    pos = np.array(mesh["positions"], dtype=float)
    idx = np.array(mesh["bones"], dtype=int)
    wts = np.array(mesh["weights"], dtype=float)
    binds = [np.array(m, dtype=float).reshape(4, 4).T for m in mesh["bind"]]  # row-vector -> column-vector
    skin = np.array([posed[n] @ np.linalg.inv(b) if n in posed else np.eye(4) for n, b in zip(mesh["nodes"], binds)])
    hom = np.c_[pos, np.ones(len(pos))]
    out_pos = np.zeros((len(pos), 3))
    for k in range(4):
        out_pos += wts[:, k, None] * np.einsum("nij,nj->ni", skin[idx[:, k]], hom)[:, :3]
    faces = np.array(mesh["faces"], dtype=int)
    if masks is not None:  # '#NN#' materials are drawn only with NpcParam modelDispMaskNN on (as in game)
        import re
        shown = []
        for name in mesh["materials"]:
            m = re.match(r"#(\d+)#", name)
            shown.append(not m or masks.get(int(m[1]), 0) == 1)
        faces = faces[[shown[i] for i in mesh["face_mesh"]]]
    tri = out_pos[faces]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-9
    image = Image.new("RGB", (size * 2, size + 30), (24, 24, 30))
    draw = ImageDraw.Draw(image)
    lo, hi = out_pos.min(0), out_pos.max(0)
    for panel, (u, d, label) in enumerate(((0, 2, "front (X / Y)"), (2, 0, "side (Z / Y)"))):
        span = max(hi[u] - lo[u], hi[1] - lo[1]) + 0.4
        scale = (size - 20) / span
        ox = panel * size + 10 + ((size - 20) - (hi[u] - lo[u]) * scale) / 2
        order = np.argsort(tri[:, :, d].mean(1))
        for i in order:
            t = tri[i]
            pts = [(ox + (x[u] - lo[u]) * scale, 25 + (hi[1] - x[1]) * scale) for x in t]
            g = int(50 + 190 * abs(normal[i, d]))
            draw.polygon(pts, fill=(g, g, int(g * 0.95)))
        draw.text((panel * size + 10, 5), label, fill=(220, 220, 220))
    draw.text((10, size + 12), title, fill=(220, 220, 220))
    image.save(out)
    extent = hi - lo
    print(f"{out}: {len(pos)} vertices, posed extent {np.round(extent, 2)} m")
    return extent


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model")
    p.add_argument("skeleton")
    p.add_argument("clip")
    p.add_argument("out")
    p.add_argument("--frame", type=float, default=0)
    p.add_argument("--masks", help="NpcParam row id in a roster spec json (spec.json:row) whose modelDispMask0..31 apply")
    a = p.parse_args()
    dump = Path(tempfile.gettempdir()) / f"mesh_{os.getpid()}.json"
    subprocess.run([str(TOOL), "flver-mesh-dump", str(Path(a.model).resolve()), str(dump)], check=True,
                   env={**os.environ, "MSYS_NO_PATHCONV": "1"}, capture_output=True)
    mesh = json.loads(dump.read_text())
    clip = json.loads(Path(a.clip).read_text())
    masks = None
    if a.masks:
        spec, row = a.masks.rsplit(":", 1)
        fields = next(r["set"] for r in json.loads(Path(spec).read_text())["rows"] if r["param"] == "NpcParam" and r["id"] == int(row))
        masks = {i: fields.get(f"modelDispMask{i}", 0) for i in range(32)}
    render(mesh, pose(json.loads(Path(a.skeleton).read_text()), clip, a.frame), a.out,
           f"{Path(a.model).name} posed by {clip.get('nr_name', Path(a.clip).stem)} frame {a.frame:g}", masks=masks)
    dump.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
