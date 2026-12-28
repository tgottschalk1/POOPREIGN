"""Unity Addressables catalog (Risk of Rain 2 StreamingAssets/aa/catalog.json) -> {key: [internal ids]}.

    from ror2_catalog import lookup
    lookup("15138dc2ee08b944f91fea784ce702c5")  -> ["RoR2/Base/Lemurian/matLemurian.mat", ...]
    bundle_of("RoR2/Base/Lemurian/matLemurian.mat") -> bundle file names the asset depends on

Binary layouts (Addressables 1.x ContentCatalogData): KeyData = int32 count, then per key a type byte
(0 ASCII, 1 UTF-16, 4 int32, ...) and its payload; BucketData = int32 count, per bucket int32 dataOffset,
int32 n, n int32 entry indices; EntryData = int32 count, per entry 7 int32 (internalId, provider, dependencyKey,
depHash, dataIndex, primaryKey, resourceType). Cached in extracted/ror2/catalog_index.json.
"""
import base64
import json
from pathlib import Path
import struct

import ror2_unity as u

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "extracted/ror2/catalog_index.json"
STAMP = CACHE.with_suffix(".stamp")  # catalog.json size + mtime the cache was built from (a game update renames bundles)


def _stamp():
    st = (u.AA.parent / "catalog.json").stat()
    return f"{st.st_size}:{int(st.st_mtime)}"
_index = None


def _keys(raw):
    count = struct.unpack_from("<i", raw, 0)[0]
    return count


def _read_key(raw, offset):
    kind = raw[offset]
    o = offset + 1
    if kind in (0, 1):  # ASCII / UTF-16 string
        n = struct.unpack_from("<i", raw, o)[0]
        o += 4
        s = raw[o:o + n].decode("ascii" if kind == 0 else "utf-16-le", errors="replace")
        return s
    if kind == 4:
        return struct.unpack_from("<i", raw, o)[0]
    if kind == 2:  # utf8? (rare) / hash
        n = struct.unpack_from("<i", raw, o)[0]
        return raw[o + 4:o + 4 + n].decode("utf-8", errors="replace")
    return None


def build():
    d = json.loads((u.AA.parent / "catalog.json").read_text())
    keys_raw = base64.b64decode(d["m_KeyDataString"])
    buckets_raw = base64.b64decode(d["m_BucketDataString"])
    entries_raw = base64.b64decode(d["m_EntryDataString"])
    ids = d["m_InternalIds"]
    n_entries = struct.unpack_from("<i", entries_raw, 0)[0]
    entries = [struct.unpack_from("<7i", entries_raw, 4 + 28 * i) for i in range(n_entries)]
    n_buckets = struct.unpack_from("<i", buckets_raw, 0)[0]
    o = 4
    index, deps = {}, {}
    bucket_list = []
    for _ in range(n_buckets):
        data_offset, n = struct.unpack_from("<ii", buckets_raw, o)
        o += 8
        ents = list(struct.unpack_from(f"<{n}i", buckets_raw, o))
        o += 4 * n
        bucket_list.append((data_offset, ents))
    key_values = [_read_key(keys_raw, off) for off, _ in bucket_list]
    for (off, ents), key in zip(bucket_list, key_values):
        if key is None:
            continue
        index[str(key)] = [ids[entries[e][0]].replace("{UnityEngine.AddressableAssets.Addressables.RuntimePath}\\StandaloneWindows64\\", "")
                           for e in ents]
    # dependencies of asset paths: dependency key -> bundle list
    for e in entries:
        internal, _, dep_key = e[0], e[1], e[2]
        if dep_key >= 0 and dep_key < len(key_values):
            deps[ids[internal]] = index.get(str(key_values[dep_key]), [])
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps({"keys": index, "deps": deps}))
    STAMP.write_text(_stamp())
    return {"keys": index, "deps": deps}


def _load():
    global _index
    if _index is None:
        fresh = CACHE.exists() and STAMP.exists() and STAMP.read_text() == _stamp()
        _index = json.loads(CACHE.read_text()) if fresh else build()
    return _index


def lookup(key):
    return _load()["keys"].get(str(key), [])


def bundle_of(path):
    return _load()["deps"].get(path, [])


def asset_name(guid):
    """Asset file stem for an Addressables GUID (e.g. 'matLemurian'), or None."""
    for p in lookup(guid):
        if "/" in p and "." in p.rsplit("/", 1)[-1]:
            return p.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return None


if __name__ == "__main__":
    import sys
    build()
    for k in sys.argv[1:]:
        print(k, lookup(k), bundle_of(lookup(k)[0]) if lookup(k) else None)
