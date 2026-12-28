"""Read-only: for one RTTI class, list the [this+disp] memory offsets every vtable function touches, in two exes
side by side (ER known layout vs Nightreign), following direct calls/jumps one level deep."""
import sys
import capstone
from pe_rtti import Exe

def displacements(exe, rva, depth=1, seen=None):
    seen = seen if seen is not None else set()
    if rva in seen:
        return set()
    seen.add(rva)
    out = set()
    for ins in exe.dis(rva, 600):
        for op in ins.operands:
            if op.type == capstone.x86.X86_OP_MEM and op.mem.base not in (0, capstone.x86.X86_REG_RIP, capstone.x86.X86_REG_RSP) and 0x20 <= op.mem.disp < 0x400:
                out.add(op.mem.disp)
        if depth and ins.mnemonic in ("call", "jmp") and ins.operands and ins.operands[0].type == capstone.x86.X86_OP_IMM:
            t = ins.operands[0].imm - exe.base
            if any(va <= t < va + sz for va, sz in exe.code):
                out |= displacements(exe, t, depth - 1, seen)
    return out

cls = sys.argv[1]
n = int(sys.argv[2]) if len(sys.argv) > 2 else 12
a, b = Exe(sys.argv[3]), Exe(sys.argv[4])
va, vb = a.vtables(cls)[0][1], b.vtables(cls)[0][1]
for i, (fa, fb) in enumerate(zip(a.slots(va, n), b.slots(vb, n))):
    da, db = sorted(displacements(a, fa)), sorted(displacements(b, fb))
    print(f"slot {i:2}  ER {fa:#x}: {' '.join(hex(x) for x in da[:30])}")
    print(f"         NR {fb:#x}: {' '.join(hex(x) for x in db[:30])}")
