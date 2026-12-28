"""Extract one Sekiro character's source assets from the user's install (read-only) and export its clips.

    python sekiro_extract.py c1010 [--textures c1010,c1011] [--force]

Writes only to ignored extracted/sekiro/<chr>/: model/, animations/, behavior/, textures/, sound/,
export/ (skeleton.json + clips/ from sekiro_anim_export.py) and nr_animations/ (native Havok 2018 via nr-anims,
read back field by field). Every step is skipped when its output already exists (use --force to redo).
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1", "PYTHONIOENCODING": "utf-8"}


def run(*args):
    result = subprocess.run([str(a) for a in args], cwd=ROOT, env=ENV, capture_output=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(f"{' '.join(map(str, args[:3]))} failed:\n{(result.stdout + result.stderr)[-2000:]}")
    return result.stdout


def available(vfs_path):
    return vfs_path in run(TOOL, "sekiro-list", "^" + vfs_path.replace(".", r"\.") + "$")


def extract(chr_id, textures=None, force=False, dst=None, bone_budget=None):
    out = ROOT / "extracted/sekiro" / chr_id
    dst = dst or chr_id
    textures = textures or [chr_id]
    wanted = {"model": [f"/chr/{chr_id}.chrbnd.dcx"], "animations": [f"/chr/{chr_id}.anibnd.dcx"],
              "behavior": [f"/chr/{chr_id}.behbnd.dcx"], "textures": [f"/chr/{t}.texbnd.dcx" for t in textures],
              "sound": [f"/sound/{chr_id}.fev", f"/sound/{chr_id}.fsb"]}
    for folder, paths in wanted.items():
        for path in paths:
            target = out / folder / Path(path).name
            if target.exists() and not force:
                continue
            if folder in ("sound",) and not available(path):
                print(f"{chr_id}: no {path} (shared bank only)")
                continue
            run(TOOL, "sekiro-extract", path, out / folder)
            print("extracted", path, flush=True)
    export = out / "export"
    if force and export.exists():
        shutil.rmtree(export)
    if not (export / "clips/manifest.json").exists():
        print(run(sys.executable, ROOT / "tools/convert/sekiro_anim_export.py",
                  out / "animations" / f"{chr_id}.anibnd.dcx.unpacked", export).splitlines()[-1], flush=True)
    if bone_budget:
        apply_bone_budget(out, chr_id, bone_budget)
    native = out / ("nr_animations" if dst == chr_id else f"nr_animations_{dst}")
    if force and native.exists():
        shutil.rmtree(native)
    if not native.exists() or not any(native.glob("a*.hkx")):
        print(run(TOOL, "nr-anims", export / "clips", dst, native).splitlines()[-1], flush=True)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chr")
    parser.add_argument("--textures", help="comma-separated texture binder characters (default: the character itself)")
    parser.add_argument("--dst", help="destination character id for native animation names")
    parser.add_argument("--force", action="store_true")
    a = parser.parse_args()
    extract(a.chr, a.textures.split(",") if a.textures else None, a.force, a.dst)


def apply_bone_budget(out, chr_id, budget=256):
    """Fit a >256-bone skinned rig (Gyoubu + horse) into Nightreign's 8-bit bone-index vertex stream.

    Keeps the most influential skinned bones (closed under ancestors) as the first `budget` skeleton bones, in original
    relative (topological) order; least-influential skinned leaves are folded into their nearest kept ancestor
    (written to export/bone_reassign.json for sekiro-model). Every bone is still animated: clip bindings are remapped.
    Idempotent (export/bone_budget.json marks a reordered export).
    """
    import json
    export = out / "export"
    marker = export / "bone_budget.json"
    if marker.exists():
        return json.loads(marker.read_text())
    skeleton = json.loads((export / "skeleton.json").read_text())
    bones = skeleton["bones"]
    names = [b["name"] for b in bones]
    weights_path = out / "skinned_weights.json"
    run(TOOL, "flver-skinned", out / f"model/{chr_id}.chrbnd.dcx", weights_path)
    weights = {k: v for k, v in json.loads(weights_path.read_text()).items() if k in names}
    parent = {i: b["parent"] for i, b in enumerate(bones)}

    def closure(keep):
        result = set()
        for i in keep:
            while i >= 0 and i not in result:
                result.add(i)
                i = parent[i]
        return result

    keep = {names.index(n) for n in weights}
    while len(closure(keep)) > budget:
        kept = closure(keep)
        leaves = [i for i in keep if not any(parent[j] == i for j in kept if j != i)]
        keep.remove(min(leaves, key=lambda i: weights[names[i]]))
    front = sorted(closure(keep))
    order = front + [i for i in range(len(bones)) if i not in set(front)]
    new_index = {old: new for new, old in enumerate(order)}
    reassign = {}
    for name in weights:
        i = names.index(name)
        if i in keep:
            continue
        j = parent[i]
        while j not in keep:
            j = parent[j]
        reassign[name] = names[j]
    skeleton["bones"] = [{**bones[i], "parent": new_index[bones[i]["parent"]] if bones[i]["parent"] >= 0 else -1} for i in order]
    (export / "skeleton.json").write_text(json.dumps(skeleton, indent=2))
    for clip in (export / "clips").glob("*.json"):
        if clip.name == "manifest.json":
            continue
        data = json.loads(clip.read_text())
        binding = data["binding"]
        binding["transformTrackToBoneIndices"] = [new_index[i] if i >= 0 else i for i in binding["transformTrackToBoneIndices"]]
        clip.write_text(json.dumps(data))
    (export / "bone_reassign.json").write_text(json.dumps(reassign, indent=2))
    report = {"budget": budget, "skinned": len(weights), "kept": len(keep), "front": len(front), "reassigned": reassign}
    marker.write_text(json.dumps(report, indent=2))
    native = out / "nr_animations"
    if native.exists():
        shutil.rmtree(native)  # clips must be re-encoded against the reordered bindings
    print(f"{chr_id}: bone budget {budget}: kept {len(keep)} skinned bones, folded {len(reassign)}", flush=True)
    return report
