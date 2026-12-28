"""Find MHW quests that contain a monster (for the reference lab: `mhwlab.py boot <quest>`).

    tools/.venv/Scripts/python.exe tools/mhw/reflab/find_quests.py 20 [--solo]

The monster TYPE id is SharpPluginLoader's MonsterType enum, not the em number (Rathalos em002 = 1, Diablos = 12,
Deviljho em043 = 20, Savage Deviljho = 64). Quest files: `mhw_chunk.py extract '^quest/questData_\\d+\\.mib$'`;
they are Blowfish-ECB encrypted with the community key on byte-swapped 32-bit words. Layout: quest id u32 @10,
stage u32 @27 (201 Special Arena, 202 Arena: flat, monster active), 7 large monsters x 65 bytes from 176 (type i32,
variant i32 @+4, -1 = empty slot).
"""
import argparse
import glob
from pathlib import Path
import struct

from Crypto.Cipher import Blowfish

ROOT = Path(__file__).resolve().parents[3]
KEY = b"TZNgJfzyD2WKiuV4SglmI6oN5jP2hhRJcBwzUooyfIUTM4ptDYGjuRTP"


def _swap(b):
    return b"".join(struct.pack("<I", *struct.unpack(">I", b[i:i + 4])) for i in range(0, len(b) // 4 * 4, 4))


def decrypt(path):
    raw = Path(path).read_bytes()
    return _swap(Blowfish.new(KEY, Blowfish.MODE_ECB).decrypt(_swap(raw[:len(raw) // 8 * 8])))


def quests():
    for p in sorted(glob.glob(str(ROOT / "extracted/mhw/files/quest/questData_*.mib"))):
        d = decrypt(p)
        mons = [struct.unpack_from("<ii", d, 176 + 65 * i) for i in range(7)]
        yield struct.unpack_from("<I", d, 10)[0], struct.unpack_from("<I", d, 27)[0], [m for m in mons if m[0] != -1]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("type", type=int)
    ap.add_argument("--solo", action="store_true", help="only quests with this monster alone")
    a = ap.parse_args()
    for qid, stage, mons in quests():
        if any(t == a.type for t, _ in mons) and (not a.solo or len(mons) == 1):
            print(qid, "stage", stage, "monsters", mons, "(arena)" if stage in (201, 202) else "")
