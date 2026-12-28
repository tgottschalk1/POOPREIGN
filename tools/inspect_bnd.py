"""Read-only: list the entries of FromSoftware binders (.chrbnd/.anibnd/... .dcx) and sniff each file's format."""
import sys
from soulstruct.containers import Binder

def sniff(data: bytes) -> str:
    head = data[:16]
    if head[:4] == b"FLVE": return "FLVER " + head[6:8].hex()
    if head[:4] == b"TAE ": return "TAE"
    if head[:4] == b"TPF\0": return "TPF"
    if head[:4] in (b"BND3", b"BND4"): return head[:4].decode()
    if b"hk_20" in data[:0x200] or head[:8] == bytes.fromhex("57e0e05710c0c010"):
        i = data.find(b"hk_20")
        return "HKX " + (data[i:i + 16].split(b"\0")[0].decode(errors="replace") if i >= 0 else "?")
    if head[:4] == b"\x1bLua" or head[:4] == b"\x1bLJ": return "Lua bytecode " + head[:6].hex()
    if head[:4] == b"fSSL": return "ESD"
    return head[:8].hex()

for path in sys.argv[1:]:
    b = Binder.from_path(path)
    print(f"== {path}  ({type(b).__name__}, {len(b.entries)} entries)")
    for e in b.entries:
        print(f"  {e.entry_id:>8}  {len(e.data):>9}  {sniff(e.data):<24}  {e.name}")
