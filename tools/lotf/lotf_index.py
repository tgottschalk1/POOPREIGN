"""Lists every file of Lords of the Fallen (2023, UE5 IoStore, not encrypted) -> extracted/lotf/index.tsv
(path, container, entry). Read-only on the game folder."""
import struct, sys
from pathlib import Path
PAKS = Path(r"C:/Program Files (x86)/Steam/steamapps/common/Lords of the Fallen/LOTF2/Content/Paks")
OUT = Path(__file__).resolve().parents[2] / "extracted/lotf/index.tsv"

def directory(utoc: Path):
    b = utoc.read_bytes()
    hs, n, blocks, bs, nm, ml, bsize, dirsize, parts = struct.unpack_from("<9I", b, 20)
    seeds, = struct.unpack_from("<I", b, 84)
    split, = struct.unpack_from("<Q", b, 88)
    noperf, = struct.unpack_from("<I", b, 96)
    o = hs + n * 12 + n * 10 + seeds * 4 + noperf * 4 + blocks * bs + nm * ml
    if b[80] & 4:                                  # signed container
        k, = struct.unpack_from("<I", b, o); o += 4 + k * 2 + blocks * 20
    d = b[o:o + dirsize]; p = 0
    def s():
        nonlocal p
        k, = struct.unpack_from("<i", d, p); p += 4
        if k < 0: r = d[p:p - k * 2 - 2].decode("utf-16le"); p += -k * 2
        else: r = d[p:p + k - 1].decode("latin1") if k else ""; p += k
        return r
    mount = s()
    k, = struct.unpack_from("<I", d, p); p += 4
    dirs = [struct.unpack_from("<4I", d, p + i * 16) for i in range(k)]; p += k * 16
    k, = struct.unpack_from("<I", d, p); p += 4
    files = [struct.unpack_from("<3I", d, p + i * 12) for i in range(k)]; p += k * 12
    k, = struct.unpack_from("<I", d, p); p += 4
    names = [s() for _ in range(k)]
    N = 0xFFFFFFFF; out = []; stack = [(0, mount)]
    while stack:
        i, path = stack.pop()
        while i != N:
            nm_, child, sib, f = dirs[i]
            here = path + (names[nm_] + "/" if nm_ != N else "")
            while f != N:
                fn, nxt, ud = files[f]; out.append((here + names[fn], ud)); f = nxt
            if child != N: stack.append((child, here))
            i = sib
    return out

if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf8") as fh:
        for u in sorted(PAKS.glob("pakchunk*.utoc")):
            r = directory(u); print(u.name, len(r))
            for path, i in sorted(r): fh.write(f"{path}\t{u.stem}\t{i}\n")
