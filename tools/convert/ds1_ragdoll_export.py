"""Export a DARK SOULS REMASTERED ragdoll (cXXXX.hkx in the chrbnd, Havok 2015 hkp physics) as JSON for
`NrTool nr-ragdoll`: ragdoll skeleton, one capsule body per ragdoll bone (model-space transform, segment, radius,
mass) and both skeleton mappers (ragdoll <-> animation skeleton, DS1 bone indices = the converted skeleton's).

    python ds1_ragdoll_export.py <dsr cXXXX.chrbnd.dcx> <out.json>
"""
import json
import sys

import numpy as np
from soulstruct.containers import Binder
from soulstruct.havok.fromsoft.darksouls1r import RagdollHKX


def quat_from_columns(m):
    # m: 4x4 column-major hkTransform -> rotation matrix R (columns = images of the axes) -> quaternion (x, y, z, w)
    r = np.array([[m[0], m[4], m[8]], [m[1], m[5], m[9]], [m[2], m[6], m[10]]], dtype=float)
    t = np.trace(r)
    if t > 0:
        s = np.sqrt(t + 1.0) * 2
        w, x, y, z = 0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = np.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2
        w, x, y, z = (r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s
    elif r[1, 1] > r[2, 2]:
        s = np.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2
        w, x, y, z = (r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s
    else:
        s = np.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2
        w, x, y, z = (r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s
    q = np.array([x, y, z, w]); q /= np.linalg.norm(q)
    return [float(v) for v in q]


def qs(tr):
    return {"t": [float(v) for v in tr.translation], "r": [float(v) for v in tr.rotation], "s": [float(v) for v in tr.scale]}


def capsule_geometry(shape):
    """Flatten translated capsules/spheres into body-local capsule geometry.

    Spheres use a 0.1 mm segment to avoid a degenerate capsule axis in Havok.
    Unsupported geometry fails explicitly rather than borrowing donor hurtboxes.
    """
    name = type(shape).__name__
    if name == "hkpConvexTranslateShape":
        a, b, radius = capsule_geometry(shape.childShape.childShape)
        offset = np.array(list(shape.translation)[:3], dtype=float)
        return a + offset, b + offset, radius
    if name == "hkpCapsuleShape":
        return np.array(list(shape.vertexA)[:3]), np.array(list(shape.vertexB)[:3]), float(shape.radius)
    if name == "hkpSphereShape":
        return np.array([0, -0.00005, 0]), np.array([0, 0.00005, 0]), float(shape.radius)
    if name == "hkpBoxShape":
        # Conservative capsule enclosing the source box. Record this approximation
        # in the export: the current hknp writer uses capsule geometry throughout.
        half = np.array(list(shape.halfExtents)[:3], dtype=float)
        axis = int(np.argmax(half))
        endpoint = np.zeros(3); endpoint[axis] = half[axis]
        radial = np.delete(half, axis)
        return -endpoint, endpoint, float(np.linalg.norm(radial)) + float(shape.radius)
    if name == "hkpMoppBvTreeShape":  # Kalameet's head: a MOPP over a triangle mesh -> its mesh's bounding box
        return capsule_geometry(shape.child.childShape)
    if hasattr(shape, "aabbHalfExtents") and hasattr(shape, "aabbCenter"):
        # Mesh / convex-vertex shapes: conservative capsule enclosing their source AABB (centred on it), like boxes.
        half = np.array(list(shape.aabbHalfExtents)[:3], dtype=float)
        centre = np.array(list(shape.aabbCenter)[:3], dtype=float)
        axis = int(np.argmax(half))
        endpoint = np.zeros(3); endpoint[axis] = half[axis]
        radial = np.delete(half, axis)
        return centre - endpoint, centre + endpoint, float(np.linalg.norm(radial)) + float(getattr(shape, "radius", 0.0) or 0.0)
    raise ValueError(f"Unsupported ragdoll shape {name}")


def main(chrbnd, out):
    b = Binder.from_path(chrbnd)
    e = next(x for x in b.entries if x.name.lower().endswith(".hkx") and "_c" not in x.name.lower().split("\\")[-1])
    r = RagdollHKX.from_bytes(e.data)
    variants = {v.className: v.variant for v in r.root.namedVariants}
    inst = variants["hkaRagdollInstance"]
    rskel = inst.skeleton
    bodies = []
    body_of_bone = list(inst.boneToRigidBodyMap)
    for bi, body_index in enumerate(body_of_bone):
        rb = inst.rigidBodies[body_index]
        sh = rb.collidable.shape
        try:
            a, segment_b, radius = capsule_geometry(sh)
        except ValueError as error:
            raise ValueError(f"{rb.name}: {error}") from error
        m = list(rb.motion.motionState.transform)
        inv_mass = float(rb.motion.inertiaAndMassInv[3])
        leaf = sh
        while hasattr(leaf, "childShape"): leaf = leaf.childShape.childShape
        approximation = ("box enclosed by capsule" if type(leaf).__name__ == "hkpBoxShape" else
                         "sphere as 0.1 mm capsule" if type(leaf).__name__ == "hkpSphereShape" else
                         "mesh AABB enclosed by capsule" if type(sh).__name__ == "hkpMoppBvTreeShape" or hasattr(sh, "aabbHalfExtents") else None)
        if approximation: print(f"{rb.name}: {approximation}")
        bodies.append({"name": rb.name, "bone": bi, "position": [m[12], m[13], m[14]], "orientation": quat_from_columns(m),
                       "a": a.tolist(), "b": segment_b.tolist(), "source_shape": type(sh).__name__,
                       "geometry_approximation": approximation,
                       "radius": radius, "mass": (1.0 / inv_mass) if inv_mass > 0 else 0.0})
    mappers = []
    for v in r.root.namedVariants:
        if v.className != "hkaSkeletonMapper":
            continue
        md = v.variant.mapping
        mappers.append({"skeletonA": md.skeletonA.name, "skeletonB": md.skeletonB.name, "mappingType": int(md.mappingType),
                        "keepUnmappedLocal": bool(md.keepUnmappedLocal), "unmapped": [int(x) for x in md.unmappedBones],
                        "simple": [{"a": int(s.boneA), "b": int(s.boneB), **qs(s.aFromBTransform)} for s in md.simpleMappings],
                        "chain": [{"startA": int(c.startBoneA), "endA": int(c.endBoneA), "startB": int(c.startBoneB), "endB": int(c.endBoneB),
                                   "startAFromB": qs(c.startAFromBTransform), "endAFromB": qs(c.endAFromBTransform)} for c in md.chainMappings],
                        "extracted": qs(md.extractedMotionMapping)})
    data = {"ragdoll_skeleton": {"name": rskel.name, "bones": [
                {"name": bn.name, "parent": int(p), **qs(t)} for bn, p, t in zip(rskel.bones, rskel.parentIndices, rskel.referencePose)]},
            "bodies": bodies, "mappers": mappers}
    json.dump(data, open(out, "w"), indent=1)
    print(f"{len(bodies)} bodies, {len(rskel.bones)} ragdoll bones, {len(mappers)} mappers -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
