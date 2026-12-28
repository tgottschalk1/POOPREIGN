"""HELLDIVERS 2 data archives (Stingray, "prod_slim" install) -> files by (name hash, type hash).

    tools/.venv/Scripts/python.exe tools/hd2/hd2_archive.py index            # build extracted/hd2/index.json
    tools/.venv/Scripts/python.exe tools/hd2/hd2_archive.py find <regex>     # known names (hashes.txt) present
    tools/.venv/Scripts/python.exe tools/hd2/hd2_archive.py extract <name> <type> [--out DIR]

Our own reader, written from the format as documented by filediver's source (xypwn/filediver, BSD-3-Clause,
stingray/slim_edition.go + archive.go + hash.go; read only, nothing of it is run or linked):

- Names and types are murmur64a hashes of the path / type name ("content/fac_cyborgs/cha_soldier/cha_soldier",
  "unit"); the known names come from filediver's hashes.txt (extracted/hd2/thirdparty).
- A Stingray archive ("main" file, magic 11 00 00 F0): 72-byte header, 32-byte type records, 80-byte file records
  (name, type, offsets / sizes for main, stream and GPU data). Its stream / GPU data sit in "<id>.stream" /
  "<id>.gpu_resources".
- prod_slim packs those archives into DSAR bundles (*.nxa; LZ4 block chunks of 32-byte records). bundles.nxa holds a
  DSAA table: for each archive file (main / .stream / .gpu_resources) its entries (archive offset -> bundle index +
  uncompressed bundle offset). A few archives (localized audio) are single-archive DSAR files named after the archive.
The game folder is only read; nothing is written there.
"""
import argparse
import bisect
import json
import os
from pathlib import Path
import re
import struct
import sys

import lz4.block

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/hd2"
THIRD = OUT / "thirdparty/filediver-src"
GAME = Path(os.environ.get("HD2_DIR", r"C:\Program Files (x86)\Steam\steamapps\common\Helldivers 2"))
DATA = GAME / "data"
MAIN, STREAM, GPU = 0, 1, 2
EXT = {MAIN: "", STREAM: ".stream", GPU: ".gpu_resources"}


def murmur64a(data, seed=0):
    if isinstance(data, str):
        data = data.encode()
    m, r, mask = 0xC6A4A7935BD1E995, 47, (1 << 64) - 1
    h = (seed ^ (len(data) * m)) & mask
    n = len(data) // 8
    for k, in struct.iter_unpack("<Q", data[:n * 8]):
        k = (k * m) & mask
        k ^= k >> r
        k = (k * m) & mask
        h ^= k
        h = (h * m) & mask
    tail = data[n * 8:]
    if tail:
        for i in range(len(tail) - 1, -1, -1):
            h ^= tail[i] << (8 * i)
        h = (h * m) & mask
    h ^= h >> r
    h = (h * m) & mask
    h ^= h >> r
    return h


def thin(h):
    return h >> 32


TYPE_NAMES = ["animation", "bik", "bones", "cloth", "config", "entity", "font", "geleta", "geometry_group", "hash_lookup",
              "havok_ai_properties", "havok_physics_properties", "level", "lua", "material", "mouse_cursor", "network_config",
              "package", "particles", "physics", "prefab", "ragdoll_profile", "render_config", "renderable", "shader_library",
              "shading_environment", "shading_environment_mapping", "speedtree", "state_machine", "strings", "texture",
              "texture_atlas", "unit", "vector_field", "wwise_bank", "wwise_dep", "wwise_metadata", "wwise_properties",
              "wwise_stream", "xaml", "timpani_bank", "timpani_master", "camera_shake", "shading_environment_mapping"]
TYPES = {murmur64a(t): t for t in TYPE_NAMES}
TYPE = {t: h for h, t in TYPES.items()}


def known_names():
    """murmur64a(name) -> name for filediver's list of known file names."""
    out = {}
    for f in ("hashes.txt", "cracked.txt"):
        p = THIRD / "hashes" / f
        if p.exists():
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    out[murmur64a(line)] = line
    return out


# ---------------------------------------------------------------- DSAR / DSAA (prod_slim bundles)
class Dsar:
    """A DSAR bundle: 32-byte header, then 32-byte chunks (uncompressed offset, compressed offset, sizes, compression)."""

    def __init__(self, path):
        self.path = Path(path)
        with open(self.path, "rb") as f:
            head = f.read(32)
            if head[:4] != b"DSAR":
                raise ValueError(f"{self.path.name}: not a DSAR bundle")
            count, = struct.unpack_from("<I", head, 8)
            raw = f.read(32 * count)
        self.chunks = [struct.unpack_from("<QQIIBB", raw, 32 * i) for i in range(count)]
        self.starts = [c[0] for c in self.chunks]

    def chunk_data(self, f, i):
        uoff, coff, usize, csize, comp, _ = self.chunks[i]
        f.seek(coff)
        data = f.read(csize)
        if comp == 0:
            return data
        if comp == 3:
            return lz4.block.decompress(data, uncompressed_size=usize)
        raise ValueError(f"{self.path.name} chunk {i}: compression {comp}")

    def chunk_at(self, uoff):
        i = bisect.bisect_left(self.starts, uoff)
        if i >= len(self.starts) or self.starts[i] != uoff:
            raise ValueError(f"{self.path.name}: no chunk at {uoff}")
        return i

    def read(self, first_chunk, nbytes, f=None):
        own = f is None
        f = f or open(self.path, "rb")
        try:
            out, i = bytearray(), first_chunk
            while len(out) < nbytes:
                out += self.chunk_data(f, i)
                i += 1
            return bytes(out)
        finally:
            if own:
                f.close()


def read_dsaa(data_dir):
    """bundles.nxa -> (archives [(filename, size, [(archive offset, bundle offset, bundle index)])], nxa filenames)."""
    d = Dsar(data_dir / "bundles.nxa")
    with open(d.path, "rb") as f:
        raw = b"".join(d.chunk_data(f, i) for i in range(len(d.chunks)))
    if raw[:4] != b"DSAA":
        raise ValueError("bundles.nxa: no DSAA table")
    _, _, n_nxa, n_arch = struct.unpack_from("<IIII", raw, 4)
    cstr = lambda o: raw[o:raw.index(b"\0", o)].decode()
    archives = []
    for i in range(n_arch):
        size, name_off, n_ent, ent_off = struct.unpack_from("<QIIQ", raw, 24 + 24 * i)
        ents = [struct.unpack_from("<I4xI3xB", raw, ent_off + 16 * k) for k in range(n_ent)]
        archives.append((cstr(name_off), size, ents))
    noffs = struct.unpack_from(f"<{n_nxa}I", raw, 24 + 24 * n_arch)
    return archives, [cstr(o) for o in noffs]


# ---------------------------------------------------------------- Stingray archive records
def parse_archive(data):
    """Main archive header -> [(name hash, type hash, (main, stream, gpu) offsets, (main, stream, gpu) sizes)]."""
    if data[:4] != b"\x11\x00\x00\xf0":
        raise ValueError("bad archive magic")
    n_types, n_files = struct.unpack_from("<II", data, 4)
    base = 72 + 32 * n_types
    files = []
    for i in range(n_files):
        name, typ, o0, o1, o2, _, _, s0, s1, s2 = struct.unpack_from("<QQQQQQQIII", data, base + 80 * i)
        files.append((name, typ, (o0, o1, o2), (s0, s1, s2)))
    return files


def archive_header_size(data):
    n_types, n_files = struct.unpack_from("<II", data, 4)
    return 72 + 32 * n_types + 80 * n_files


class DataDir:
    """The game's data folder: every file -> (archive id, offsets, sizes); read any part of any file."""

    def __init__(self, data_dir=DATA):
        self.dir = Path(data_dir)
        self.archives, self.nxa_names = read_dsaa(self.dir)
        self.bundles = [Dsar(self.dir / n) for n in self.nxa_names]
        self.items = {}   # (archive id, part) -> DSAA archive item index
        for i, (fname, _, _) in enumerate(self.archives):
            stem, ext = os.path.splitext(fname)
            part = {"": MAIN, ".stream": STREAM, ".gpu_resources": GPU}.get(ext)
            if part is not None:
                self.items[(int(stem, 16), part)] = i
        self.single = {}  # archive id -> {part: Dsar} (single-archive bundles)
        self.files = {}   # (name, type) -> [(archive id, offsets, sizes)]
        for i, (fname, size, ents) in enumerate(self.archives):
            if os.path.splitext(fname)[1] or not ents:
                continue
            head = self._read_item(i, 0, 72)
            head = self._read_item(i, 0, archive_header_size(head))
            self._add(int(fname, 16), head)
        for p in self.dir.iterdir():
            if p.is_file() and not p.suffix and re.fullmatch(r"[0-9a-f]{16}", p.name):
                d = Dsar(p)
                head = d.read(0, 72)
                head = d.read(0, archive_header_size(head))
                aid = int(p.name, 16)
                self._add(aid, head)
                self.single[aid] = {MAIN: d}
                for part in (STREAM, GPU):
                    q = p.with_name(p.name + EXT[part])
                    if q.exists():
                        self.single[aid][part] = Dsar(q)

    def _add(self, aid, head):
        for name, typ, offs, sizes in parse_archive(head):
            self.files.setdefault((name, typ), []).append((aid, offs, sizes))

    def _read_item(self, item, offset, nbytes):
        """Bytes [offset, offset + nbytes) of DSAA archive item `item` (entries: archive offset -> bundle chunk)."""
        fname, size, ents = self.archives[item]
        starts = [e[0] for e in ents]
        k = bisect.bisect_right(starts, offset) - 1
        if k < 0:
            raise ValueError(f"{fname}: offset {offset} before the first entry")
        out = bytearray()
        skip = offset - ents[k][0]
        while len(out) < skip + nbytes and k < len(ents):
            aoff, boff, bidx = ents[k]
            end = ents[k + 1][0] if k + 1 < len(ents) else size
            want = min(end - aoff, skip + nbytes - len(out))
            bundle = self.bundles[bidx]
            out += bundle.read(bundle.chunk_at(boff), want)[:want]
            k += 1
        return bytes(out[skip:skip + nbytes])

    def read(self, name, typ, part=MAIN):
        """The file's main / stream / GPU data (None when it has none)."""
        if isinstance(name, str):
            name = murmur64a(name)
        if isinstance(typ, str):
            typ = TYPE[typ]
        locs = self.files.get((name, typ))
        if not locs:
            raise KeyError(f"{name:016x}.{TYPES.get(typ, hex(typ))} not in the data folder")
        for aid, offs, sizes in locs:
            if not sizes[part]:
                continue
            if aid in self.single and part in self.single[aid]:
                d = self.single[aid][part]
                skip = offs[part]
                i = bisect.bisect_right(d.starts, skip) - 1
                data = d.read(i, skip - d.starts[i] + sizes[part])
                return data[skip - d.starts[i]:skip - d.starts[i] + sizes[part]]
            item = self.items.get((aid, part))
            if item is None:
                continue
            return self._read_item(item, offs[part], sizes[part])
        return None


def build_index(dd=None):
    dd = dd or DataDir()
    names = known_names()
    OUT.mkdir(parents=True, exist_ok=True)
    index = {}
    for (name, typ), locs in dd.files.items():
        key = f"{names.get(name, f'{name:016x}')}.{TYPES.get(typ, f'{typ:016x}')}"
        index[key] = [[f"{aid:016x}", list(sizes)] for aid, _, sizes in locs]
    (OUT / "index.json").write_text(json.dumps(index, indent=0, sort_keys=True))
    print(f"{len(index)} files in {len(dd.archives)} archive parts, {len(dd.bundles)} bundles -> {OUT / 'index.json'}")
    return index


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("index")
    fp = sub.add_parser("find")
    fp.add_argument("regex")
    ep = sub.add_parser("extract")
    ep.add_argument("name")
    ep.add_argument("type")
    ep.add_argument("--out", type=Path, default=OUT / "files")
    a = ap.parse_args()
    if a.cmd == "index":
        build_index()
    elif a.cmd == "find":
        idx = json.loads((OUT / "index.json").read_text()) if (OUT / "index.json").exists() else build_index()
        for k in sorted(k for k in idx if re.search(a.regex, k)):
            print(k, idx[k])
    else:
        dd = DataDir()
        name = int(a.name, 16) if re.fullmatch(r"(0x)?[0-9a-f]{16}", a.name) else a.name
        for part in (MAIN, STREAM, GPU):
            data = dd.read(name, a.type, part)
            if data is None:
                continue
            p = a.out / f"{a.name}.{a.type}{EXT[part] if part else ''}"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            print(p, len(data))


if __name__ == "__main__":
    main()
