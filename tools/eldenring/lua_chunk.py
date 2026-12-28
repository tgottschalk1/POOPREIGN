"""Inspect Lua 5.0 globals and add isolated constants before original code.

Original constant indices, prototypes and instruction streams are retained.
Relative branches stay intact because the complete old stream shifts together.
"""
import hashlib
import struct


def parse(raw):
    if raw[:10] != b"\x1bLua\x50\x01\x04\x08\x04\x06" or raw[13] != 8:
        raise ValueError("Unsupported Lua 5.0 chunk")
    pos = 22

    def read(fmt):
        nonlocal pos
        value = struct.unpack_from("<" + fmt, raw, pos)[0]
        pos += struct.calcsize("<" + fmt)
        return value

    def count():
        value = read("i")
        if not 0 <= value < 10000000:
            raise ValueError("Invalid Lua array count")
        return value

    def string():
        nonlocal pos
        size = read("Q")
        data = raw[pos:pos + size]
        pos += size
        if size and (len(data) != size or data[-1] != 0):
            raise ValueError("Invalid Lua string")
        return data[:-1].decode("utf-8", errors="replace") if size else None

    def function():
        nonlocal pos
        node = dict(source=string(), line=read("i"))
        pos += 4
        node["lines_at"] = pos
        n = count()
        node["lines"] = [read("i") for _ in range(n)]
        for _ in range(count()):
            string(); read("i"); read("i")
        for _ in range(count()):
            string()
        node["constants_at"] = pos
        values = []
        for _ in range(count()):
            kind = read("B")
            if kind in (4, 20):
                values.append(string())
            elif kind == 3:
                values.append(read("d"))
            elif kind == 1:
                values.append(bool(read("B")))
            elif kind == 0:
                values.append(None)
            else:
                raise ValueError("Unsupported Lua constant type: " + str(kind))
        node["constants_end"], node["constants"] = pos, values
        node["functions"] = [function() for _ in range(count())]
        node["code_at"] = pos
        node["code"] = [read("I") for _ in range(count())]
        node["code_end"] = pos
        return node

    result = function()
    if pos != len(raw):
        raise ValueError("Unparsed Lua chunk tail")
    return result


def functions(node):
    yield node
    for child in node["functions"]:
        yield from functions(child)


def globals_used(node):
    reads, writes, constants, members = set(), set(), {}, set()
    for func in functions(node):
        registers = {}
        for ins in func["code"]:
            op, a, b, c, bx = ins & 63, ins >> 24, (ins >> 15) & 511, (ins >> 6) & 511, (ins >> 6) & 262143
            if op == 1:  # LOADK
                registers[a] = func["constants"][bx]
            elif op == 5:
                reads.add(func["constants"][bx])
                registers.pop(a, None)
            elif op == 7:
                name = func["constants"][bx]
                writes.add(name)
                if a in registers:
                    constants[name] = registers[a]
            elif op in (6, 11):
                if c >= 250:
                    members.add(func["constants"][c - 250])
                registers.pop(a, None)
            else:
                registers.clear()  # conservative; never infer through a call
    return dict(reads=reads, writes=writes, constants=constants, members=members)


def inject_constants(raw, values):
    node = parse(raw)
    additions, code = bytearray(), []
    index = len(node["constants"])
    for name, value in sorted(values.items()):
        if not isinstance(value, (int, float)):
            raise ValueError("Goal constants must be numeric")
        additions += b"\x03" + struct.pack("<d", value)
        text = name.encode() + b"\0"
        additions += b"\x04" + struct.pack("<Q", len(text)) + text
        code += [1 | (index << 6), 7 | ((index + 1) << 6)]  # LOADK r0; SETGLOBAL r0
        index += 2
    if index >= 262144:
        raise ValueError("Lua constant index overflows Bx")
    edits = [(node["constants_at"], node["constants_at"] + 4, struct.pack("<i", index)),
             (node["constants_end"], node["constants_end"], additions),
             (node["code_at"], node["code_at"] + 4,
              struct.pack("<i", len(node["code"]) + len(code)) + struct.pack("<" + "I" * len(code), *code))]
    if node["lines"]:
        edits.append((node["lines_at"], node["lines_at"] + 4,
                      struct.pack("<i", len(node["lines"]) + len(code)) + bytes(4 * len(code))))
    output = bytearray(raw)
    for start, end, data in sorted(edits, reverse=True):
        output[start:end] = data
    rebuilt = parse(output)
    if rebuilt["code"][len(code):] != node["code"]:
        raise ValueError("Original top-level instructions changed")
    before, after = list(functions(node)), list(functions(rebuilt))
    if len(before) != len(after) or any(a["code"] != b["code"] for a, b in zip(before[1:], after[1:])):
        raise ValueError("Original combat instructions changed")
    return bytes(output), dict(prefix_instructions=len(code), constants=values,
        original_top_instructions_sha256=hashlib.sha256(struct.pack("<" + "I" * len(node["code"]), *node["code"])).hexdigest())
