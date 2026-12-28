"""Weapon parameter objects (hm/wp/wpNN/wpNN_param, encrypted on disk) read from the running lab, in Astera:
dump_params.py <wp...> -> extracted/mhw/hunter/wpNN_param.bin (0x1000 bytes from the resource object)."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explore_all as X, mhwlab as M, find_params as F
def find(wp):
    pat = f"hm\\wp\\{wp}\\{wp}_param\0".encode()
    head = F.struct.pack("<4f", 20, 20, 1.6, 1.6)   # in every weapon's block: tells it from other objects with this path
    for b, n in F.regions():
        for o in range(0, n, 1 << 26):
            d = F.read(b + o, min(n - o, (1 << 26) + 64)); p = d.find(pat)
            while p >= 0:
                if d[p - 1:p] != b"\\" and head in F.read(b + o + p, 0x1000):
                    return b + o + p
                p = d.find(pat, p + 1)
if __name__ == "__main__":
    for wp in [a for a in sys.argv[1:] if a.startswith("wp")]:
        if "--no-swap" not in sys.argv:
            M.cmd(["hunterweapon", str(int(wp[2:])), "1"])
        for _ in range(4):
            time.sleep(2.5); a = find(wp)
            if a: break
        raw = F.read(a - 0x17, 0x1000) if a else b""
        if raw: (X.HUNTER / f"{wp}_param.bin").write_bytes(raw)
        print(wp, hex(a or 0), len(raw), flush=True)
