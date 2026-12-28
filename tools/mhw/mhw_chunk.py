"""Selective reader for MONSTER HUNTER: WORLD (Iceborne) chunkG*.bin archives. Read-only.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_chunk.py index              # path list -> extracted/mhw/index.json
    tools/.venv/Scripts/python.exe tools/mhw/mhw_chunk.py extract <regex>... # matching files -> extracted/mhw/files/

Format (WorldChunkTool by MHVuze, read for reference in extracted/mhw/thirdparty; not run):
  chunk file: u32 magic, i32 block count, then per block 8 bytes = 3-byte packed compressed size (0 = stored
  0x40000 raw) + 5-byte file offset. Every block decompresses (Oodle) to 0x40000 bytes of one virtual PKG stream;
  Iceborne XORs each decompressed block with one of 16 keys, chosen per block index i by keyseq[i + 8].
  PKG stream: 0x0C i32 parent count, 0x10 i32 child count, entries from 0x100: parent (0x3C name, i64 size,
  i64 offset, i32 type, i32 children) then children (0xA0 name, i64 size, i64 offset, i32 type, i32 unknown;
  type 2 = remapped, name only 0x50 long). Types 0 and 2 are files, 1 directories. Later chunks override earlier.
Only the blocks a requested file spans are decompressed. Oodle comes from the owner's Nightreign install
(oo2core_9 decodes MHW's older Kraken streams). Source files stay in ignored extracted/.
"""
import ctypes
import json
import os
from pathlib import Path
import re
import struct
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MHW = Path(os.environ.get("MHW_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/Monster Hunter World"))
NR = Path(os.environ.get("NR_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING NIGHTREIGN/Game"))
OUT = ROOT / "extracted/mhw"
KEYSEQ = OUT / "thirdparty/WorldChunkTool/WorldChunkTool/Resources/keyseq.key"
BLOCK = 0x40000
KEYS = [bytes.fromhex(k) for k in (
    "ac76cb97ec7500133a81038e7a82c80a", "6bb5c956e44d00bc305233cfbfaafa25", "8f021dccb0f2787206fbdee2390bbb5c",
    "da5c1e531d8359157875bd63bfaafa25", "1f6d31c883dd716d7e8f598ce23f1929", "4bb0de04e4e0856980ccb2942f9ce9f9",
    "8bce54dc4c11139a7875bd63bfaafa25", "ec13345966ce7312440089a2ceddcee9", "e4662c709c753a039a2c0f5ae23f1929",
    "a492fc9033949c15a033ac223735cca7", "25099c1f911a26e5ce9172f07a82c80a", "d1d29d7446d4fdf1a033ac223735cca7",
    "7eb268373b5d361ed6d313e2933c4dcb", "a1c7d2ea661895ac7875bd63bfaafa25", "82a43b2108797c6a440089a2ceddcee9",
    "41d055b3dd6015167e8f598ce23f1929")]


class Oodle:
    def __init__(self):
        dll = next(iter(sorted(NR.glob("oo2core_*_win64.dll"))), None)
        if not dll:
            raise FileNotFoundError(f"No oo2core DLL in {NR}")
        self.lib = ctypes.WinDLL(str(dll))
        f = self.lib.OodleLZ_Decompress
        f.restype = ctypes.c_int64
        f.argtypes = [ctypes.c_char_p, ctypes.c_int64, ctypes.c_char_p, ctypes.c_int64] + [ctypes.c_int] * 10

    def decompress(self, data, size):
        out = ctypes.create_string_buffer(size)
        n = self.lib.OodleLZ_Decompress(data, len(data), out, size, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3)
        if n != size:
            raise ValueError(f"Oodle returned {n}, expected {size}")
        return out.raw


class Chunk:
    """One chunkG*.bin as a lazily decompressed virtual PKG stream."""

    def __init__(self, path, oodle, keyseq):
        self.path, self.oodle, self.keyseq = Path(path), oodle, keyseq
        self.f = open(self.path, "rb")
        self.f.seek(4)
        count = struct.unpack("<i", self.f.read(4))[0]
        table = self.f.read(8 * count)
        self.blocks = []
        for i in range(count):
            raw = bytearray(table[8 * i:8 * i + 3])
            raw[0] >>= 4
            packed = int.from_bytes(bytes(raw) + b"\0" * 5, "little")
            size = (packed >> 4) + (packed & 0xF)
            offset = int.from_bytes(table[8 * i + 3:8 * i + 8], "little")
            self.blocks.append((offset, size))
        self.cache = {}

    def block(self, i):
        if i not in self.cache:
            if len(self.cache) > 64:
                self.cache.clear()
            offset, size = self.blocks[i]
            self.f.seek(offset)
            data = self.oodle.decompress(self.f.read(size), BLOCK) if size else self.f.read(BLOCK)
            key = KEYS[self.keyseq[i + 8]]
            self.cache[i] = (np.frombuffer(data, np.uint8) ^ np.frombuffer(key * (BLOCK // 16), np.uint8)).tobytes()                 if self.keyseq else data
        return self.cache[i]

    def read(self, offset, size):
        out = bytearray()
        while size > 0:
            b, o = divmod(offset, BLOCK)
            piece = self.block(b)[o:o + size]
            out += piece
            offset += len(piece)
            size -= len(piece)
        return bytes(out)

    def entries(self):
        head = self.read(0, 0x100)
        parents = struct.unpack_from("<i", head, 0x0C)[0]
        pos = 0x100
        for _ in range(parents):
            rec = self.read(pos, 0x3C + 24)
            children = struct.unpack_from("<i", rec, 0x3C + 20)[0]
            pos += 0x3C + 24
            for _ in range(children):
                rec = self.read(pos, 0xA0 + 24)
                size, offset, kind, _unk = struct.unpack_from("<qqii", rec, 0xA0)
                name = rec[:0x50 if kind == 2 else 0xA0].split(b"\0")[0].decode("utf8", "replace")
                pos += 0xA0 + 24
                if kind in (0, 2):
                    yield name.replace("\\", "/").lstrip("/"), offset, size


def chunks():
    """Base chunks in numeric order, then the High Resolution Texture Pack (chunkHiPC), which overrides textures."""
    order = lambda p: int(re.sub(r"\D", "", p.stem) or 0)
    files = sorted(MHW.glob("chunk/chunkG*.bin"), key=order) + sorted(MHW.glob("chunkHiPC/chunkG*.bin"), key=order)
    if not files:
        raise FileNotFoundError(f"No chunkG*.bin under {MHW / 'chunk'} - is Monster Hunter: World installed?")
    return files


def index():
    oodle, keyseq = Oodle(), KEYSEQ.read_bytes()
    result = {}
    for path in chunks():
        chunk = Chunk(path, oodle, keyseq)
        n = 0
        for name, offset, size in chunk.entries():
            result[name] = [path.relative_to(MHW).as_posix(), offset, size]  # later chunks override earlier ones
            n += 1
        print(f"{path.relative_to(MHW).as_posix()}: {len(chunk.blocks)} blocks, {n} files", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.json").write_text(json.dumps(result, indent=0, sort_keys=True))
    print(f"{len(result)} files indexed -> {OUT / 'index.json'}")
    return result


def extract(patterns, dest=OUT / "files"):
    idx = json.loads((OUT / "index.json").read_text()) if (OUT / "index.json").exists() else index()
    oodle, keyseq = Oodle(), KEYSEQ.read_bytes()
    opened, done = {}, []
    rx = [re.compile(p, re.I) for p in patterns]
    for name, (chunk, offset, size) in sorted(idx.items()):
        if not any(r.search(name) for r in rx):
            continue
        if chunk not in opened:
            opened[chunk] = Chunk(MHW / chunk, oodle, keyseq)
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(opened[chunk].read(offset, size))
        done.append(name)
    print(f"{len(done)} files -> {dest}")
    return done


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "index":
        index()
    elif len(sys.argv) >= 3 and sys.argv[1] == "extract":
        extract(sys.argv[2:])
    else:
        print(__doc__)
