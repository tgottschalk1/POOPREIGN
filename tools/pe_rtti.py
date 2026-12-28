"""Read-only static analysis helpers for FromSoftware x64 executables (eldenring.exe / nightreign.exe).

* MSVC RTTI: class name -> TypeDescriptor -> CompleteObjectLocator -> vtable RVA (+ its function RVAs)
* capstone disassembly of a function (until ret / int3 padding)
* masked byte patterns (rel32 / rip-relative displacements wildcarded) to find the same function in another build

    python pe_rtti.py <exe> vtable CSDebugChrCreator@CS          # vtable + first N slots
    python pe_rtti.py <exe> dis <rva> [count]                    # disassemble
"""
import struct
import sys
from functools import cached_property

import capstone
import pefile


class Exe:
    def __init__(self, path):
        self.path = path
        self.pe = pefile.PE(path, fast_load=True)
        self.base = self.pe.OPTIONAL_HEADER.ImageBase
        self.data = self.pe.get_memory_mapped_image()  # RVA-addressable image
        self.secs = {}
        for s in self.pe.sections:  # first section of each name (Arxan adds a second ".text")
            self.secs.setdefault(s.Name.rstrip(b"\0").decode(errors="replace"), (s.VirtualAddress, s.Misc_VirtualSize))
        self.code = [(s.VirtualAddress, s.Misc_VirtualSize) for s in self.pe.sections if s.Characteristics & 0x20000000]
        self.md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        self.md.detail = True

    def u32(self, rva): return struct.unpack_from("<I", self.data, rva)[0]
    def i32(self, rva): return struct.unpack_from("<i", self.data, rva)[0]
    def u64(self, rva): return struct.unpack_from("<Q", self.data, rva)[0]

    def in_sec(self, rva, name):
        va, sz = self.secs.get(name, (0, 0))
        return va <= rva < va + sz

    def type_descriptor(self, cls):
        """RVA of the TypeDescriptor whose decorated name is .?AV<cls>@@ (cls like 'CSDebugChrCreator@CS')."""
        needle = f".?AV{cls}@@".encode() + b"\0"
        i = self.data.find(needle)
        if i < 0:
            needle = f".?AU{cls}@@".encode() + b"\0"
            i = self.data.find(needle)
        return i - 0x10 if i >= 0 else None

    def vtables(self, cls):
        """All vtables (RVA of slot 0) whose COL references this class at offset 0 (primary vtable first)."""
        td = self.type_descriptor(cls)
        if td is None:
            return []
        out = []
        rdata_va, rdata_sz = self.secs[".rdata"]
        td_bytes = struct.pack("<I", td)
        pos = rdata_va
        end = rdata_va + rdata_sz
        while True:
            j = self.data.find(td_bytes, pos, end)
            if j < 0:
                break
            pos = j + 1
            col = j - 0xC  # COL: u32 signature, u32 offset, u32 cdOffset, u32 pTypeDescriptor, u32 pClassDescriptor, u32 pSelf
            if col < 0 or self.u32(col) != 1 or self.u32(col + 0x14) != col:
                continue
            off = self.u32(col + 4)
            col_va = struct.pack("<Q", self.base + col)
            k = rdata_va
            while True:
                m = self.data.find(col_va, k, end)
                if m < 0:
                    break
                k = m + 8
                out.append((off, m + 8))
        out.sort()
        return out

    def slots(self, vt, n=40):
        res = []
        for i in range(n):
            p = self.u64(vt + 8 * i) - self.base
            if not any(va <= p < va + sz for va, sz in self.code):
                break
            res.append(p)
        return res

    def dis(self, rva, max_insn=400, stop_at_ret=True):
        code = bytes(self.data[rva:rva + max_insn * 15])
        out = []
        for ins in self.md.disasm(code, self.base + rva):
            out.append(ins)
            if len(out) >= max_insn or (stop_at_ret and ins.mnemonic in ("ret", "int3")):
                break
        return out

    def pattern(self, rva, length=48):
        """Masked byte pattern of a function prologue: rel32 / rip-displacement bytes become wildcards."""
        pat = []
        for ins in self.dis(rva, 64, stop_at_ret=False):
            b = list(ins.bytes)
            mask = [True] * len(b)
            for op in ins.operands:
                if (op.type == capstone.x86.X86_OP_MEM and op.mem.base == capstone.x86.X86_REG_RIP) or \
                        (op.type == capstone.x86.X86_OP_IMM and ins.group(capstone.CS_GRP_JUMP) | ins.group(capstone.CS_GRP_CALL)):
                    if ins.disp_size or ins.imm_size:
                        sz = ins.disp_size if op.type == capstone.x86.X86_OP_MEM else ins.imm_size
                        offs = ins.disp_offset if op.type == capstone.x86.X86_OP_MEM else ins.imm_offset
                        for t in range(offs, offs + sz):
                            mask[t] = False
            pat += [(v if m else None) for v, m in zip(b, mask)]
            if len(pat) >= length:
                break
        return pat[:length]

    def find_pattern(self, pat, section=".text", limit=5):
        va, sz = self.secs[section]
        first = next(i for i, v in enumerate(pat) if v is not None)
        anchor = bytes(v for v in pat[first:first + 4] if v is not None) if all(v is not None for v in pat[first:first + 4]) else bytes([pat[first]])
        hits, pos, end = [], va, va + sz
        while len(hits) < limit:
            j = self.data.find(anchor, pos, end)
            if j < 0:
                break
            pos = j + 1
            start = j - first
            if all(v is None or self.data[start + i] == v for i, v in enumerate(pat)):
                hits.append(start)
        return hits


def fmt(ins):
    return f"{ins.address:#x}: {ins.mnemonic:<6} {ins.op_str}"


if __name__ == "__main__":
    exe = Exe(sys.argv[1])
    cmd = sys.argv[2]
    if cmd == "vtable":
        for off, vt in exe.vtables(sys.argv[3]):
            sl = exe.slots(vt, int(sys.argv[4]) if len(sys.argv) > 4 else 12)
            print(f"vtable @ {vt:#x} (offset {off}): " + " ".join(f"{s:#x}" for s in sl))
    elif cmd == "dis":
        for ins in exe.dis(int(sys.argv[3], 16), int(sys.argv[4]) if len(sys.argv) > 4 else 80):
            print(fmt(ins))


def rip_xrefs(exe, target, sections=None):
    """RVAs of instructions in executable sections that reference `target` via a rip-relative disp32
    (lea/mov/cmp ... [rip+disp]); covers REX 48/4C 8D/8B/89/39/3B and plain 8D/8B forms."""
    import numpy as np
    out = []
    for va, sz in (sections or exe.code):
        arr = np.frombuffer(bytes(exe.data[va:va + sz]), dtype=np.uint8)
        if len(arr) < 8:
            continue
        # modrm with mod=00 rm=101 (rip-relative) at position i+2 (REX + opcode) or i+1 (no REX)
        for start in (2, 1):
            modrm = arr[start:len(arr) - 4 + start - 2] if False else arr[start:]
            n = len(arr) - start - 4
            m = (arr[start:start + n] & 0xC7) == 0x05
            idx = np.nonzero(m)[0]
            if not len(idx):
                continue
            d = (arr[idx + start + 1].astype(np.int64) | (arr[idx + start + 2].astype(np.int64) << 8) |
                 (arr[idx + start + 3].astype(np.int64) << 16) | (arr[idx + start + 4].astype(np.int64) << 24))
            d = np.where(d >= 1 << 31, d - (1 << 32), d)
            # instruction end = idx + start + 5 (+ immediate for some opcodes; we accept plain forms only)
            tgt = va + idx + start + 5 + d
            hits = idx[tgt == target]
            for h in hits:
                rva = va + int(h)
                if start == 2 and exe.data[rva] in (0x48, 0x4C, 0x49, 0x4D) or start == 1:
                    out.append(rva)
    return sorted(set(out))


def func_start(exe, rva):
    """Function containing `rva`, from the .pdata runtime-function table."""
    import bisect
    if not hasattr(exe, "_pdata"):
        va, sz = exe.secs[".pdata"]
        ents = [struct.unpack_from("<III", exe.data, va + i) for i in range(0, sz - 11, 12)]
        exe._pdata = sorted((b, e) for b, e, _ in ents if b)
        exe._pdata_starts = [b for b, _ in exe._pdata]
    i = bisect.bisect_right(exe._pdata_starts, rva) - 1
    return exe._pdata[i][0] if i >= 0 and exe._pdata[i][0] <= rva < exe._pdata[i][1] else None
