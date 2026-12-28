"""Read-only: Havok tagfile (TAG0) SDK version + top-level class names of each .hkx in a binder."""
import re, sys
from soulstruct.containers import Binder

for path in sys.argv[1:]:
    b = Binder.from_path(path)
    for e in b.entries:
        if not e.name.lower().endswith(".hkx"):
            continue
        d = e.data
        i = d.find(b"SDKV")
        ver = d[i + 4:i + 12].decode(errors="replace") if i >= 0 else "?"
        names = sorted(set(m.decode() for m in re.findall(rb"hk[A-Za-z]{6,40}", d)))
        cls = [n for n in names if any(k in n for k in ("Skeleton", "Animation", "Ragdoll", "Physics", "Rig", "Binding", "Spline", "Interleaved", "Shape", "Mesh"))]
        print(f"{e.name:<16} SDKV {ver}  {', '.join(cls[:8])}")
