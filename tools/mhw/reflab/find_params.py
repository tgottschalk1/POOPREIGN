"""Read-only search of the lab process for a float pattern: find_params.py <n floats before> <n after> v1 v2 ...
Weapon parameter blocks (wpNN_param, encrypted on disk) are found by costs measured with hmem.py."""
import ctypes as C, struct, sys
from ctypes import wintypes as W
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhwlab
k = C.WinDLL("kernel32", use_last_error=True)
class MBI(C.Structure):
    _fields_ = [("base", C.c_ulonglong), ("ab", C.c_ulonglong), ("ap", W.DWORD), ("_a", W.DWORD), ("size", C.c_ulonglong),
                ("state", W.DWORD), ("prot", W.DWORD), ("type", W.DWORD), ("_b", W.DWORD)]
k.OpenProcess.restype = W.HANDLE
k.VirtualQueryEx.argtypes = [W.HANDLE, C.c_ulonglong, C.POINTER(MBI), C.c_size_t]
k.ReadProcessMemory.argtypes = [W.HANDLE, C.c_ulonglong, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)]
h = k.OpenProcess(0x410, False, mhwlab.running()[0])
def regions():
    a, m = 0x10000, MBI()
    while a < 0x7FFFFFFF0000 and k.VirtualQueryEx(h, a, C.byref(m), C.sizeof(m)):
        if m.state == 0x1000 and m.prot in (4, 0x40) and m.type == 0x20000 and m.size < 1 << 30:
            yield m.base, m.size
        a = m.base + m.size
def read(a, n):
    b, g = (C.c_char * n)(), C.c_size_t()
    k.ReadProcessMemory(h, a, b, n, C.byref(g))
    return b.raw[:g.value]
def show(raw):
    out = []
    for o in range(0, len(raw) - 3, 4):
        i, f = struct.unpack_from("<i", raw, o)[0], struct.unpack_from("<f", raw, o)[0]
        out.append(str(i) if abs(i) < 100000 else f"{f:.4g}" if 1e-6 < abs(f) < 1e7 else hex(i & 0xFFFFFFFF))
    return out
if __name__ == "__main__":
    before, after, vals = int(sys.argv[1]), int(sys.argv[2]), [float(v) for v in sys.argv[3:]]
    pat = struct.pack(f"<{len(vals)}f", *vals); hits = []
    for base, size in regions():
        for o in range(0, size, 1 << 26):
            d = read(base + o, min(size - o, (1 << 26) + 64)); p = d.find(pat)
            while p >= 0:
                hits.append(base + o + p); p = d.find(pat, p + 4)
    print(len(hits), "hits", [hex(x) for x in hits[:8]])
    for x in hits[:3]:
        s = show(read(x - 4 * before, 4 * (before + len(vals) + after)))
        for r in range(0, len(s), 16):
            print(f"{(r - before) * 4:+5d}", " ".join(s[r:r + 16]))
