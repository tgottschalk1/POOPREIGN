"""Disassemble DARK SOULS (Lua 5.0) AI bytecode into a readable listing: functions, constants, and instructions with
constants and globals substituted. Reference for re-implementing a boss's battle AI (not a decompiler).

    python lua50_dis.py <file.lua (compiled)> [out.txt]
"""
import struct
import sys

OPS = ["MOVE", "LOADK", "LOADBOOL", "LOADNIL", "GETUPVAL", "GETGLOBAL", "GETTABLE", "SETGLOBAL", "SETUPVAL", "SETTABLE",
       "NEWTABLE", "SELF", "ADD", "SUB", "MUL", "DIV", "POW", "UNM", "NOT", "CONCAT", "JMP", "EQ", "LT", "LE", "TEST",
       "CALL", "TAILCALL", "RETURN", "FORLOOP", "TFORLOOP", "TFORPREP", "SETLIST", "SETLISTO", "CLOSE", "CLOSURE"]
MAXSTACK = 250


class R:
    def __init__(self, b):
        self.b, self.o = b, 0

    def u8(self):
        v = self.b[self.o]; self.o += 1; return v

    def i32(self):
        v, = struct.unpack_from("<i", self.b, self.o); self.o += 4; return v

    def st(self):
        v, = struct.unpack_from("<I" if self.sz == 4 else "<Q", self.b, self.o); self.o += self.sz; return v

    def num(self):
        # lua_Number is 8 bytes (double) in DS1 / Sekiro / ER; honour the header for builds that use 4-byte floats.
        v, = struct.unpack_from("<d" if getattr(self, "snum", 8) == 8 else "<f", self.b, self.o); self.o += getattr(self, "snum", 8); return v

    def string(self):
        n = self.st()
        s = self.b[self.o:self.o + n]; self.o += n
        return s[:-1].decode("latin1") if n else None


def func(r, depth, out, name="main"):
    src = r.string(); line = r.i32(); nups, nparams, vararg, maxstack = r.u8(), r.u8(), r.u8(), r.u8()
    lines = [r.i32() for _ in range(r.i32())]
    locs = []
    for _ in range(r.i32()):
        locs.append((r.string(), r.i32(), r.i32()))
    ups = [r.string() for _ in range(r.i32())]
    consts = []
    for _ in range(r.i32()):
        t = r.u8()
        consts.append(None if t == 0 else r.num() if t == 3 else r.string() if t == 4 else f"<type {t}>")
    protos_start = r.o
    nprotos = r.i32()
    protos = []
    for _ in range(nprotos):
        sub = []
        func(r, depth + 1, sub)
        protos.append(sub)
    code = [struct.unpack_from("<I", r.b, r.o + 4 * k)[0] for k in range(r.i32())]
    r.o += 4 * len(code)

    def k(x):
        if x >= MAXSTACK:
            c = consts[x - MAXSTACK]
            return repr(c)
        return f"r{x}"
    # function name: the SETGLOBAL that stores this proto is in the parent; show line + params instead
    out.append(f"\n{'  ' * depth}== function line {line} params {nparams} locals {[l[0] for l in locs]} upvalues {ups}")
    out.append(f"{'  ' * depth}   constants: {consts}")
    for pc, ins in enumerate(code):
        op = ins & 0x3F; c = (ins >> 6) & 0x1FF; b_ = (ins >> 15) & 0x1FF; a = (ins >> 24) & 0xFF
        bx = (ins >> 6) & 0x3FFFF; sbx = bx - 131071
        n = OPS[op] if op < len(OPS) else f"OP{op}"
        if n in ("LOADK", "GETGLOBAL", "SETGLOBAL"):
            txt = f"{n} r{a} {consts[bx]!r}"
        elif n in ("GETTABLE", "SELF"):
            txt = f"{n} r{a} = r{b_}[{k(c)}]"
        elif n == "SETTABLE":
            txt = f"{n} r{a}[{k(b_)}] = {k(c)}"
        elif n in ("ADD", "SUB", "MUL", "DIV", "POW"):
            txt = f"{n} r{a} = {k(b_)} , {k(c)}"
        elif n in ("EQ", "LT", "LE"):
            txt = f"{n} {'not ' if a == 0 else ''}{k(b_)} vs {k(c)}"
        elif n in ("JMP", "FORLOOP", "TFORPREP"):
            txt = f"{n} -> {pc + 1 + sbx}"
        elif n == "CALL":
            txt = f"CALL r{a}({b_ - 1 if b_ else 'var'} args) -> {c - 1 if c else 'var'} results"
        elif n == "CLOSURE":
            txt = f"CLOSURE r{a} = proto {bx}"
        else:
            txt = f"{n} a{a} b{b_} c{c}"
        out.append(f"{'  ' * depth}   {pc:4} [{lines[pc] if pc < len(lines) else '?'}] {txt}")
    for sub in protos:
        out.extend(sub)


def main(path, outp=None):
    b = open(path, "rb").read()
    assert b[:4] == b"\x1bLua" and b[4] == 0x50, "not Lua 5.0 bytecode"
    r = R(b)
    r.o = 5
    endian, sint, ssize, sinstr, sop, sa, sb, sc, snum = struct.unpack_from("<9B", b, r.o); r.o += 9
    r.sz, r.snum = ssize, snum
    r.o += snum  # test number
    out = [f"Lua 5.0 bytecode, size_t {ssize}, number {snum} bytes"]
    func(r, 0, out)
    text = "\n".join(out)
    if outp:
        open(outp, "w", encoding="utf-8").write(text)
    else:
        print(text)


if __name__ == "__main__":
    main(*sys.argv[1:3])
