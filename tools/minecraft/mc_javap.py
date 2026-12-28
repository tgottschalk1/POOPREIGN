"""Disassemble Minecraft 26.3 classes (unobfuscated) for reading the original AI / entity code.

    tools/.venv/Scripts/python.exe tools/minecraft/mc_javap.py <class or simple name> [method substring]

Full disassembly is cached in extracted/minecraft/javap/<class>.txt; with a method substring only that method's
code is printed. Simple names are looked up in the jar (first match).
"""
import subprocess
import sys
import zipfile

from mc_env import ENV, OUT

CACHE = OUT / "javap"


def resolve(name):
    if "." in name:
        return name
    with zipfile.ZipFile(ENV.jar) as z:
        for n in z.namelist():
            if n.endswith("/" + name + ".class"):
                return n[:-6].replace("/", ".")
    raise SystemExit(f"class {name} not found")


def disassemble(name):
    cls = resolve(name)
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{cls}.txt"
    if not path.exists():
        out = subprocess.run([ENV.java("javap"), "-c", "-p", "-constants", "-cp", str(ENV.jar), cls],
                             capture_output=True, text=True, check=True).stdout
        path.write_text(out, encoding="utf-8")
    return path.read_text(encoding="utf-8")


def method(text, sub):
    """Blocks of the disassembly whose signature line contains sub."""
    lines, out, keep = text.splitlines(), [], False
    for line in lines:
        if line.startswith("  ") and not line.startswith("   ") and line.rstrip().endswith((";", "{")) or line.startswith("  static {}"):
            keep = sub in line
        if keep:
            out.append(line)
    return "\n".join(out)


if __name__ == "__main__":
    text = disassemble(sys.argv[1])
    print(method(text, sys.argv[2]) if len(sys.argv) > 2 else text)
