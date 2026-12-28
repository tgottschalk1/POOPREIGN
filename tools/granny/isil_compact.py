"""Compact a Cpp2IL ISIL dump (Granny, IL2CPP) into readable per-method listings.

    tools/.venv/Scripts/python.exe tools/granny/isil_compact.py <IsilDump/.../Class.txt> <outdir> [method-substring...]

Drops Nop / register shuffles, keeps calls, field reads and writes, compares, jumps and constants, and strips the
SSA bookkeeping (`v123 @ rax_v4 (Type)` -> `v123`). One file per method in <outdir>, named after the method.
"""
import re
import sys
from pathlib import Path

SSA = re.compile(r"(v\d+) @ [A-Za-z0-9_]+(?: \([^()]*(?:\([^()]*\))?[^()]*\))?")
TYPED = re.compile(r" \((System\.[A-Za-z0-9_.]+|UnityEngine\.[A-Za-z0-9_.]+|[A-Za-z0-9_.]+)\)")
SKIP = ("Nop", "Interrupt")


def compact(lines):
    out = []
    for line in lines:
        s = line.strip()
        if not s or s.split(" ", 2)[1:2] and s.split(" ", 2)[1] in SKIP:
            continue
        parts = s.split(" ", 1)
        body = parts[1] if len(parts) > 1 else s
        if body.split(" ")[0] in SKIP:
            continue
        body = SSA.sub(r"\1", body)
        body = TYPED.sub("", body)
        if body.startswith("Move ") and re.fullmatch(r"Move v\d+, v\d+", body):
            continue
        out.append(f"{parts[0]:>6} {body}")
    return out


def main(path, outdir, wanted):
    text = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    name, block = None, []
    methods = []

    def flush():
        if name is not None and (not wanted or any(w.lower() in name.lower() for w in wanted)):
            safe = re.sub(r"[^A-Za-z0-9_]+", "_", name)[:80]
            lines = compact(block)
            (out / f"{safe}.txt").write_text(f"{name}\n" + "\n".join(lines) + "\n", encoding="utf-8")
            methods.append((name, len(lines)))
    for line in text:
        if line.startswith("Method: "):
            flush()
            name, block = line[len("Method: "):], []
        elif line.strip().startswith("ISIL:"):
            block = []  # the raw disassembly before it is not needed
        else:
            block.append(line)
    flush()
    for n, k in methods:
        print(f"{k:6} {n}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
