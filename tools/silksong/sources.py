"""Read-only Silksong Addressables access using the owner's local install.

Index UnityFS directory metadata without decompressing texture/audio payloads,
then resolve CAB external references lazily in one UnityPy environment.
"""
import json
from pathlib import Path
import struct
import warnings

import lz4.block
import UnityPy
from UnityPy.helpers.CompressionHelper import decompress_lzma

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = Path(r"C:/Program Files (x86)/Steam/steamapps/common/Hollow Knight Silksong/Hollow Knight Silksong_Data")


def cstring(stream):
    out = bytearray()
    while True:
        c = stream.read(1)
        if not c: raise EOFError("Truncated UnityFS string")
        if c == b"\0": return out.decode("utf-8")
        out.extend(c)


def bundle_members(path):
    with path.open("rb") as f:
        if cstring(f) != "UnityFS": raise ValueError(f"Unsupported bundle: {path}")
        version, = struct.unpack(">I",f.read(4))
        cstring(f); cstring(f)
        length, compressed, uncompressed, flags = struct.unpack(">qIII",f.read(20))
        if version >= 7: f.seek((f.tell()+15)//16*16)
        if flags & 0x80: f.seek(length-compressed)
        data = f.read(compressed)
        compression = flags & 0x3f
        if compression in (2,3): data = lz4.block.decompress(data,uncompressed_size=uncompressed)
        elif compression == 1: data = decompress_lzma(data)
        elif compression != 0: raise ValueError(f"Unsupported UnityFS compression {compression}")
    from io import BytesIO
    f = BytesIO(data)
    f.seek(16)
    blocks, = struct.unpack(">i",f.read(4))
    f.seek(blocks*10,1)
    count, = struct.unpack(">i",f.read(4))
    names=[]
    for _ in range(count):
        f.read(20)
        names.append(cstring(f))
    return names


def bundle_index(data_dir=DEFAULT):
    directory=data_dir/"StreamingAssets/aa/StandaloneWindows64"
    cache=ROOT/"extracted/silksong/bundle_index.json"
    bundles=sorted(directory.rglob("*.bundle"))
    fingerprint={str(p.relative_to(directory)):[p.stat().st_size,p.stat().st_mtime_ns] for p in bundles}
    if cache.exists():
        old=json.loads(cache.read_text())
        if old.get("fingerprint")==fingerprint and old.get("source")==str(data_dir.resolve()): return old["members"]
    members={}
    for p in bundles:
        for name in bundle_members(p):
            if name in members: raise ValueError(f"Ambiguous CAB {name}")
            members[name.lower()]=str(p.relative_to(directory))
    cache.parent.mkdir(parents=True,exist_ok=True)
    cache.write_text(json.dumps(dict(source=str(data_dir.resolve()),fingerprint=fingerprint,members=members),indent=2))
    return members


class Environment(UnityPy.Environment):
    def __init__(self,data_dir=DEFAULT,index=None):
        super().__init__()
        self.data_dir=Path(data_dir)
        self.directory=self.data_dir/"StreamingAssets/aa/StandaloneWindows64"
        self.bundle_members=index if index is not None else bundle_index(self.data_dir)
        self.loaded=set()
        self.load_file(str(self.data_dir/"globalgamemanagers"))
        self.source_version=next(iter(self.files.values())).unity_version
        # Bundles strip their version to 0.0.0; use the same install's settings.
        UnityPy.config.FALLBACK_UNITY_VERSION=self.source_version
        warnings.filterwarnings("ignore",category=UnityPy.exceptions.UnityVersionFallbackWarning)

    def find_file(self,name,is_dependency=True):
        key=name.replace("\\","/").rsplit("/",1)[-1].lower()
        found=self.get_cab(key)
        if found is not None: return found
        bundle=self.bundle_members.get(key)
        if bundle is not None:
            if bundle not in self.loaded:
                self.loaded.add(bundle)
                self.load_file(str(self.directory/bundle),is_dependency=is_dependency)
            return self.get_cab(key)
        for p in (self.data_dir/name,self.data_dir/"Resources"/name):
            if p.is_file(): return self.load_file(str(p),is_dependency=is_dependency)
        return super().find_file(name,is_dependency=is_dependency)

    def load_scene(self,name):
        path=self.directory/"scenes_scenes_scenes"/(name.removesuffix(".bundle")+".bundle")
        if not path.is_file():raise FileNotFoundError(path)
        bundle=self.load_file(str(path),is_dependency=False)
        return {n for n,f in bundle.files.items() if hasattr(f,"objects")}
