"""MONSTER HUNTER: WORLD monster AI (.thk think tables, .thklst context list) reader + readable dump. Own
implementation; layout and control-byte meanings learned from Leviathon (AsteriskAmpersand), read as documentation.
Its function-name table (common/default.fexty) and action-name dumps (common/ActionDumps) are read as plain data.

.thk:  "THK\\0", i16 version 40, i16 node count, u32 hash, i32 palico, i64 monster id, i64 header size 32; then
       per node u64 segment offset, u32 segment count, u32 id; segments are 0x80 bytes:
       u8 endRandom (1 node end, 0x40 random start, 0xC0 / 0x80 next / last random branch), u8 flowControl
       (4 repeat, 8 return, 0x80 reset), u8 branchingControl (2 if, 4 elif / else, 8 endif, 0x10 end-all, 1 end
       random), u8, i32, i32 functionType, i32 parameter1, i32 x5, i32 parameter2, i32 nodeEndingData,
       i32 extRefThkID (-1 local), i32 extRefNodeID, i64 localRefNodeID, i32 x5, i32 actionID, i32 x3 action
       parameters, i32, i32 x2, i32 x3, pad.
.thklst: u64 signature, i32 count, then per entry u32 hash, u32 hash, [path if second hash], then u32 data[count].
"""
from dataclasses import dataclass
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parents[2]
LEV = ROOT / "extracted/mhw/thirdparty/Leviathon/common"


@dataclass
class Segment:
    end_random: int
    flow: int
    branch: int
    function: int
    p1: int
    p2: int
    raw: tuple            # every i32 field, for anything not named here
    ext_thk: int
    ext_node: int
    local_node: int
    action: int
    action_params: tuple


def read_thk(path):
    data = Path(path).read_bytes()
    if data[:4] != b"THK\0":
        raise ValueError(f"{path}: not a THK")
    version, count = struct.unpack_from("<hh", data, 4)
    monster = struct.unpack_from("<q", data, 16)[0]
    nodes = []
    for i in range(count):
        off, n, nid = struct.unpack_from("<QII", data, 32 + 16 * i)
        segs = []
        for k in range(n):
            p = off + 0x80 * k
            er, fc, bc, _ = struct.unpack_from("<4B", data, p)
            ints = struct.unpack_from("<11i", data, p + 4)
            local = struct.unpack_from("<q", data, p + 48)[0]
            rest = struct.unpack_from("<15i", data, p + 56)
            segs.append(Segment(er, fc, bc, ints[1], ints[2], ints[7], ints + rest, ints[9], ints[10], local,
                                rest[5], rest[6:9]))
        nodes.append((nid, segs))
    return monster, nodes


def read_thklst(path):
    data = Path(path).read_bytes()
    count = struct.unpack_from("<i", data, 8)[0]
    pos, entries = 12, []
    for _ in range(count):
        h1, h2 = struct.unpack_from("<II", data, pos)
        pos += 8
        name = ""
        if h2:
            end = data.index(b"\0", pos)
            name = data[pos:end].decode()
            pos = end + 1
        entries.append(name)
    return entries


def function_names():
    """functionType -> readable template from Leviathon's default.fexty (data file)."""
    names = {}
    path = LEV / "default.fexty"
    if not path.exists():
        return names
    for line in path.read_text(errors="replace").splitlines():
        m = re.match(r"^([0-9A-Fa-f]+)\s*:\s*(.+)$", line.strip())
        if m:
            names[int(m.group(1), 16)] = m.group(2).strip()
        m = re.match(r"^([0-9A-Fa-f]+)\s*\{", line.strip())
        if m:
            names[int(m.group(1), 16)] = "{block}"
    return names


def action_names(monster_file="em001"):
    names = {}
    path = LEV / "ActionDumps" / f"{monster_file}.txt"
    if path.exists():
        for line in path.read_text().splitlines():
            m = re.search(r"ID:(\d+),Name:ACTION::(\w+)", line)
            if m:
                names[int(m.group(1))] = m.group(2)
    return names


def dump(nodes, fnames, anames, thk_files=None):
    out = []
    for nid, segs in nodes:
        out.append(f"node {nid}:")
        indent = 1
        for s in segs:
            if s.end_random == 1:
                out.append("  end")
                continue
            if s.branch in (4, 8, 1, 0x10) or s.end_random in (0xC0, 0x80):
                indent = max(1, indent - 1)
            head = {2: "if", 4: "elif" if s.function > 2 else "else", 8: "endif", 0x10: "endall", 1: "endchance"}.get(s.branch, "")
            if s.end_random == 0x40:
                head = f"chance {s.p1}"
            elif s.end_random in (0xC0, 0x80):
                head = f"orchance {s.p1}"
            cond = ""
            if s.function > 2 and s.end_random not in (0x40, 0xC0, 0x80):
                tmpl = fnames.get(s.function, f"function_{s.function:X}")
                cond = f"[{s.function:X}] {tmpl} p1={s.p1} p2={s.p2}"
            act = f" -> {anames.get(s.action, f'ACTION#{s.action}')}{list(s.action_params)}" if s.action > 0 else ""
            call = ""
            if s.ext_thk >= 0 and s.ext_node >= 0:
                call = f" => thk{s.ext_thk:02d}.node{s.ext_node}" if s.ext_thk != 0x55 else f" => global.node{s.ext_node}"
            elif s.local_node >= 0:
                call = f" => node{s.local_node}"
            flow = {4: " ;repeat", 8: " ;return", 0x80: " ;reset"}.get(s.flow, "")
            out.append("  " * indent + " ".join(x for x in (head, cond) if x) + act + call + flow)
            if s.branch in (2, 4) or s.end_random in (0x40, 0xC0, 0x80):
                indent += 1
    return "\n".join(out)


if __name__ == "__main__":
    import sys
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "extracted/mhw/files/em/em002/00/data"
    out = ROOT / "extracted/mhw/thk_dump" / base.parent.parent.name
    out.mkdir(parents=True, exist_ok=True)
    fn, an = function_names(), action_names()
    contexts = read_thklst(next(base.glob("*.thklst")))
    (out / "thklst.txt").write_text("\n".join(f"{i:02d} {p}" for i, p in enumerate(contexts)))
    from collections import Counter
    used_fn, used_act = Counter(), Counter()
    for f in sorted(base.glob("*.thk")):
        mon, nodes = read_thk(f)
        (out / (f.stem + ".txt")).write_text(dump(nodes, fn, an))
        for _, segs in nodes:
            for s in segs:
                if s.function > 2 and s.end_random not in (0x40, 0xC0, 0x80):
                    used_fn[s.function] += 1
                if s.action > 0:
                    used_act[s.action] += 1
    (out / "_functions.txt").write_text("\n".join(f"{k:X}\t{v}\t{fn.get(k, '?')}" for k, v in sorted(used_fn.items())))
    (out / "_actions.txt").write_text("\n".join(f"{k}\t{v}\t{an.get(k, '?')}" for k, v in sorted(used_act.items())))
    print(f"{len(list(base.glob('*.thk')))} thk -> {out}; {len(used_fn)} condition functions, {len(used_act)} actions")
