"""Read-only: translate struct field offsets known for ELDEN RING (fromsoftware-rs / EldenTD) to NIGHTREIGN.

For an ER displacement D (e.g. 0x538 = ChrIns debug flags):
  1. byte-search ER's code for the disp32 D, keep instructions that really use [reg + D] (capstone)
  2. take the containing function (.pdata), build a masked prologue pattern (rip / rel32 / larger
     displacements wildcarded) and look it up in nightreign.exe; keep functions with exactly one match
  3. disassemble both functions in lockstep; the NR instruction at the same position gives the NR displacement
Votes over many functions -> the NR offset (or "unknown" when they disagree).

    python translate_offsets.py 0x538 0x190 0x1e508 ...
"""
import collections
import struct
import sys

import capstone

from pe_rtti import Exe, func_start

ER = r"C:\Program Files (x86)\Steam\steamapps\common\ELDEN RING\Game\eldenring.exe"
NR = r"C:\Program Files (x86)\Steam\steamapps\common\ELDEN RING NIGHTREIGN\Game\nightreign.exe"


def masked(exe, start, n_ins=24):
    """Pattern over the first n_ins instructions: wildcard rip-relative disp, rel32 branch targets and any
    memory displacement >= 0x80 (struct offsets may have moved), keep everything else."""
    pat = []
    for ins in exe.dis(start, n_ins, stop_at_ret=False):
        b = list(ins.bytes)
        keep = [True] * len(b)
        if ins.group(capstone.CS_GRP_JUMP) or ins.group(capstone.CS_GRP_CALL):
            if ins.imm_size and ins.imm_size >= 4:
                for t in range(ins.imm_offset, ins.imm_offset + ins.imm_size):
                    keep[t] = False
        for op in ins.operands:
            if op.type == capstone.x86.X86_OP_MEM and ins.disp_size and (op.mem.base == capstone.x86.X86_REG_RIP or abs(op.mem.disp) >= 0x80):
                for t in range(ins.disp_offset, ins.disp_offset + ins.disp_size):
                    keep[t] = False
                if ins.disp_size == 1:  # disp8 vs disp32 encodings differ in length: give up exactness
                    pass
        pat += [v if k else None for v, k in zip(b, keep)]
    return pat


def uses_disp(ins, d):
    return any(op.type == capstone.x86.X86_OP_MEM and op.mem.base not in (0, capstone.x86.X86_REG_RIP) and op.mem.disp == d
               for op in ins.operands)


def translate(er, nr, d, max_funcs=40):
    code_va, code_sz = er.secs[".text"]
    needle = struct.pack("<i", d)
    votes = collections.Counter()
    tried = set()
    pos = code_va
    examples = []
    while len(tried) < max_funcs:
        j = er.data.find(needle, pos, code_va + code_sz)
        if j < 0:
            break
        pos = j + 1
        f = func_start(er, j)
        if not f or f in tried:
            continue
        tried.add(f)
        ins_er = er.dis(f, 2000, stop_at_ret=False)
        idx = [i for i, ins in enumerate(ins_er) if uses_disp(ins, d) and ins.address - er.base <= j < ins.address - er.base + ins.size]
        if not idx:
            continue
        pat = masked(er, f)
        if sum(v is not None for v in pat) < 24:
            continue
        hits = nr.find_pattern(pat, ".text", 3)
        if len(hits) != 1:
            continue
        ins_nr = nr.dis(hits[0], idx[0] + 1, stop_at_ret=False)
        if len(ins_nr) <= idx[0]:
            continue
        a, b = ins_er[idx[0]], ins_nr[idx[0]]
        if a.mnemonic != b.mnemonic:
            continue
        nd = [op.mem.disp for op in b.operands if op.type == capstone.x86.X86_OP_MEM and op.mem.base not in (0, capstone.x86.X86_REG_RIP)]
        if nd:
            votes[nd[0]] += 1
            if len(examples) < 3:
                examples.append(f"ER {f:#x}+{a.address - er.base - f:#x} {a.mnemonic} {a.op_str} -> NR {hits[0]:#x} {b.mnemonic} {b.op_str}")
    return votes, examples


if __name__ == "__main__":
    er, nr = Exe(ER), Exe(NR)
    for arg in sys.argv[1:]:
        d = int(arg, 16)
        votes, ex = translate(er, nr, d)
        top = votes.most_common(3)
        print(f"ER {d:#x} -> NR votes {[(hex(k), v) for k, v in top]}")
        for e in ex:
            print("    " + e)
