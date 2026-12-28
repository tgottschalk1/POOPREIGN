"""Which clip group a DS3 weapon variant plays: DS3 shows a variant's weapon by animating the other weapons' bones to
scale 0 in each group (Ghru: group 0 keeps the spear bone R_weapon001 at 1, group 1 the curved sword R_weapon002,
group 2 the dagger / talisman); its compiled HKS picks the group. Built on group 0, the curved-sword / dagger Ghru,
the Storyteller's staff and the Cathedral Knights' swords were invisible (owner test 2026-10-26).

    variant_group(chr_id, npc_id, default) -> (group, evidence)

Scores every group's idle pose (or its first clip): the variant's own draw-mask meshes (#NN# materials whose mask the
NpcParam enables) at full scale count for the group, other variants' mask meshes at full scale count against it.
"""
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import ds3_params  # noqa: E402
import render_pose  # noqa: E402
from ds3_common import SRC, read_json  # noqa: E402


def _mask_bones(mesh):
    """{mask index: main bone name} of every '#NN#' material's vertices."""
    faces, fm = np.array(mesh["faces"]), np.array(mesh["face_mesh"])
    bones, weights, nodes = np.array(mesh["bones"]), np.array(mesh["weights"]), mesh["nodes"]
    out = {}
    for i, name in enumerate(mesh["materials"]):
        m = re.match(r"#(\d+)#", name)
        if not m:
            continue
        verts = np.unique(faces[fm == i])
        if not len(verts):
            continue
        counts = {}
        for v in verts[:3000]:
            k = int(np.argmax(weights[v]))
            counts[nodes[bones[v][k]]] = counts.get(nodes[bones[v][k]], 0) + 1
        out.setdefault(int(m[1]), set()).add(max(counts, key=counts.get))
    return out


def coverage(chr_id, goal, prefer_map=None):
    """{group: how many of the goal's attack clips (3000-3999) the group has}: the group a variant's AI was made for."""
    import ds3_ai
    ids = {c["anim_id"] for c in read_json(SRC / chr_id / "export/clips/manifest.json")["clips"] if c["status"] == "ok"}
    text = "".join(ds3_ai.disassemble(path) for _, path, _ in ds3_ai.resolve(goal, prefer_map))
    acts = {int(float(x)) for x in re.findall(r"LOADK r\d+ (3\d\d\d)\.0", text)}
    return {g: sum(1 for a in acts if g * 1000000 + a in ids) for g in sorted({i // 1000000 for i in ids})}


def variant_group(chr_id, npc_id, default=0, goal=None, prefer_map=None):
    """(group, evidence): the NpcParam's own resident SpEffect animIdOffset when it has one (what the DS3 engine
    applies: Man-Grub sorcerer 218010 carries SpEffect 5405, animIdOffset 2000000, so its goal's 3000 plays the spell
    2003000 - the coverage / weapon guess kept group 0 and the sorcerer only clubbed, owner 2026-12-13 'no magic');
    else the most of the variant's own goal clips, then its own weapon bones at full scale."""
    npc = ds3_params.table("NpcParam").get(npc_id, {})
    effects = ds3_params.table("SpEffectParam")
    for i in range(32):
        sp = npc.get(f"spEffectID{i}", 0) or 0
        offset = effects.get(sp, {}).get("animIdOffset", 0) if sp > 0 else 0
        if offset and offset % 1000000 == 0:
            return offset // 1000000, {"reason": f"NpcParam {npc_id} spEffectID{i} {sp} animIdOffset {offset}"}
    src = SRC / chr_id
    cover = coverage(chr_id, goal, prefer_map) if goal else {}
    weapon, why = _weapon_scores(chr_id, npc_id, default)
    groups = sorted(set(cover) | set(weapon.get("scores", {})) | {default})
    key = lambda g: (cover.get(g, 0), weapon.get("scores", {}).get(g, 0.0), g == default)
    best = max(groups, key=key)
    if key(best)[:2] <= key(default)[:2]:
        best = default
    return best, {"coverage": cover, **weapon, **({"reason": why} if why else {})}


def _weapon_scores(chr_id, npc_id, default):
    src = SRC / chr_id
    mesh = read_json(src / "mesh_dump.json")
    masks = _mask_bones(mesh)
    npc = ds3_params.table("NpcParam")[npc_id]
    on = {i for i in masks if npc.get(f"modelDispMask{i}", 0)}
    if not on or len(on) == len(masks):
        return {}, "no variant-specific draw masks"
    skeleton = read_json(src / "export/skeleton.json")
    ids = sorted(c["anim_id"] for c in read_json(src / "export/clips/manifest.json")["clips"] if c["status"] == "ok")
    shown_by_group = {}
    for group in sorted({i // 1000000 for i in ids}):
        clip_id = next((i for i in ids if i == group * 1000000 + 20), next(i for i in ids if i // 1000000 == group))
        posed = render_pose.pose(skeleton, read_json(src / "export/clips" / f"{clip_id}.json"), 0)
        shown_by_group[group] = {b for bs in masks.values() for b in bs if b in posed and np.linalg.norm(posed[b][:3, 0]) > 0.5}
    # only bones some group hides tell groups apart (heads / bodies stay at scale 1 everywhere)
    every = set.union(*shown_by_group.values()) if shown_by_group else set()
    common = set.intersection(*shown_by_group.values()) if shown_by_group else set()
    toggled = every - common
    own = {b for i in on for b in masks[i]} & toggled
    other = {b for i in set(masks) - on for b in masks[i]} & toggled - own
    if not own:
        return {"toggled_bones": sorted(toggled)}, "the variant's mask meshes are never hidden by a group"
    scores = {g: round(len(own & shown) / len(own) - 0.5 * len(other & shown) / max(len(other), 1), 3)
              for g, shown in shown_by_group.items()}
    return {"scores": scores, "own_bones": sorted(own)}, None


if __name__ == "__main__":
    print(variant_group(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else None,
                        sys.argv[5] if len(sys.argv) > 5 else None))
