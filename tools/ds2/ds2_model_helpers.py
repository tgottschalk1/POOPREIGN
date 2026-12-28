"""Keep weighted DS2 FLVER helpers in the exported Havok skeleton.

Morpheme's authored channels omit procedural twist bones. They still need a
valid pose entry in Nightreign: a FLVER-only node is not an animation bone.
Append their original bind transforms and ancestry without changing any NSA
channel index. Havok supplies reference-local transforms for untracked bones.
This restores parent inheritance, not DS2's procedural twist/cloth solvers.
"""
from copy import deepcopy


def require_weighted_coverage(skeleton, mesh):
    """Native skin indices must address the animation rig, in the same order.

    The shared reference-pose check treats absent bones as identity transforms,
    so it cannot catch a weighted FLVER helper missing from that rig.
    """
    names = [b["name"] for b in skeleton["bones"]]
    if mesh["nodes"][:len(names)] != names:
        raise ValueError("DS2 model node prefix differs from the animation skeleton")
    missing = sorted({mesh["nodes"][i] for row, weights in zip(mesh["bones"], mesh["weights"])
                      for i, w in zip(row, weights) if w > 0 and i >= len(names)})
    if missing:
        raise ValueError(f"DS2 weighted nodes outside animation rig: {missing}")


def include_weighted_helpers(skeleton, bind, mesh):
    result = deepcopy(skeleton)
    bones = result["bones"]
    indices = {b["name"]: i for i, b in enumerate(bones)}
    weighted = {mesh["nodes"][i] for row, weights in zip(mesh["bones"], mesh["weights"])
                for i, w in zip(row, weights) if w > 0}
    added = []
    visiting = set()

    def append(name):
        if name in indices:
            return indices[name]
        if name in visiting:
            raise ValueError(f"DS2 helper ancestry cycle at {name}")
        if name not in bind:
            raise ValueError(f"Weighted DS2 helper {name} has no source bind")
        visiting.add(name)
        source = bind[name]
        parent = append(source["parent"]) if source["parent"] else -1
        index = len(bones)
        bones.append(dict(name=name, parent=parent, lock_translation=False,
                          t=[*source["t"], 1.0], r=list(source["r"]), s=[*source["s"], 1.0]))
        indices[name] = index
        added.append(name)
        visiting.remove(name)
        return index

    for name in mesh["nodes"]:
        if name in weighted:
            append(name)
    return result, added
