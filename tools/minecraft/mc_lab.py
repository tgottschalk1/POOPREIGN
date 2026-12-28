"""Compile and run the Minecraft reference lab (tools/minecraft/lab/src) against the owner's 26.3 jar.

    tools/.venv/Scripts/python.exe tools/minecraft/mc_lab.py layers
    tools/.venv/Scripts/python.exe tools/minecraft/mc_lab.py model minecraft:zombie#main extracted/minecraft/zombie/model_src.json

Classes compile to extracted/minecraft/lab_classes (recompiled when a source is newer). The game's code runs in a
separate JVM with the game's own libraries; nothing is written to the Minecraft install.
"""
import subprocess
import sys
from pathlib import Path

from mc_env import ENV, OUT, ROOT

SRC = ROOT / "tools/minecraft/lab/src"
CLASSES = OUT / "lab_classes"
WORK = OUT / "lab_work"   # the game's working directory (logs, caches) - never .minecraft


def compile_lab():
    sources = sorted(SRC.glob("*.java"))
    stamp = CLASSES / ".stamp"
    if stamp.exists() and all(s.stat().st_mtime <= stamp.stat().st_mtime for s in sources):
        return
    CLASSES.mkdir(parents=True, exist_ok=True)
    subprocess.run([ENV.java("javac"), "-nowarn", "-encoding", "UTF-8", "-cp", ENV.classpath(), "-d", str(CLASSES),
                    *map(str, sources)], check=True)
    stamp.touch()


def _arg(a):
    """Output/input paths are relative to the caller, not to the game's working directory."""
    a = str(a)
    return str(Path(a).resolve()) if a.lower().endswith((".json", ".jsonl", ".png", ".txt")) else a


def run(*args, capture=False, timeout=600):
    compile_lab()
    WORK.mkdir(parents=True, exist_ok=True)
    cmd = [ENV.java(), "-Xmx3g", "--enable-native-access=ALL-UNNAMED", "-Djava.awt.headless=true",
           "-cp", ENV.classpath([CLASSES]), "McLab", *map(_arg, args)]
    return subprocess.run(cmd, cwd=WORK, check=True, text=True, capture_output=capture, timeout=timeout)


REFLAB = OUT / "reflab"          # isolated server folder (world, logs) - never the owner's saves
REFERENCE = OUT / "reference"    # raw recordings (jsonl)


def reflab(*scenarios, timeout=1800):
    """Run the game's own dedicated server in-process (McRefLab) and record scenarios mob:script:seconds[:fields]."""
    compile_lab()
    REFLAB.mkdir(parents=True, exist_ok=True)
    cmd = [ENV.java(), "-Xmx4g", "--enable-native-access=ALL-UNNAMED", "--add-opens", "java.base/java.lang=ALL-UNNAMED",
           "-Djava.awt.headless=true", "-cp", ENV.classpath([CLASSES]), "McRefLab", str(REFLAB), str(REFERENCE), *scenarios]
    return subprocess.run(cmd, cwd=REFLAB, stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=timeout)


if __name__ == "__main__":
    if sys.argv[1] == "reflab":
        r = reflab(*sys.argv[2:])
        lines = (r.stdout + r.stderr).splitlines()
        print(chr(10).join(l for l in lines if "reflab" in l or "Exception" in l or "Error" in l)[-4000:])
    else:
        run(*sys.argv[1:])
