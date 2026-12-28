"""Locate the owner's Minecraft Java install (read only) for the Minecraft import tools.

Reference version: 26.3 (unobfuscated release; MINECRAFT_IMPORT_PROGRESS.md). Everything read from the install
(client jar classes, textures, sounds) is used at build time only; outputs go to extracted/minecraft/ (gitignored).

    from mc_env import ENV
    ENV.jar, ENV.classpath(), ENV.java("java"), ENV.asset("minecraft/sounds/mob/zombie/say1.ogg")
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION = os.environ.get("MC_VERSION", "26.3")
MC = Path(os.path.expandvars(r"%APPDATA%\.minecraft"))
RUNTIMES = Path(os.path.expandvars(r"%LOCALAPPDATA%\Packages\Microsoft.4297127D64EC6_8wekyb3d8bbwe\LocalCache\Local\runtime"))
OUT = ROOT / "extracted/minecraft"


def _allowed(lib):
    """Mojang library rules for this machine (Windows x64)."""
    ok = not lib.get("rules")
    for rule in lib.get("rules", []):
        osr = rule.get("os")
        if osr and osr.get("name") not in (None, "windows"):
            continue
        if osr and osr.get("arch") not in (None, "x86_64", "x64"):
            continue
        ok = rule["action"] == "allow"
    return ok


class Env:
    def __init__(self, version=VERSION):
        self.version = version
        self.meta = json.loads((MC / "versions" / version / f"{version}.json").read_text())
        self.jar = MC / "versions" / version / f"{version}.jar"
        component = self.meta["javaVersion"]["component"]
        self.jdk = RUNTIMES / component / "windows-x64" / component
        self.assets_index = json.loads((MC / "assets/indexes" / f"{self.meta['assetIndex']['id']}.json").read_text())["objects"]

    def java(self, tool="java"):
        return str(self.jdk / "bin" / f"{tool}.exe")

    def libraries(self):
        out = []
        for lib in self.meta["libraries"]:
            if not _allowed(lib):
                continue
            art = lib.get("downloads", {}).get("artifact")
            if art:
                path = MC / "libraries" / art["path"]
                if path.exists():
                    out.append(path)
        return out

    def classpath(self, extra=()):
        return os.pathsep.join(str(p) for p in [*extra, *self.libraries(), self.jar])

    def asset(self, name):
        """Path of a launcher asset (sounds, lang) by its logical name, e.g. minecraft/sounds/mob/zombie/say1.ogg."""
        h = self.assets_index[name]["hash"]
        return MC / "assets/objects" / h[:2] / h


ENV = Env()

if __name__ == "__main__":
    print("version", ENV.version, "jar", ENV.jar.exists(), "jdk", Path(ENV.java()).exists())
    libs = ENV.libraries()
    print(len(libs), "libraries;", sum(1 for _ in ENV.assets_index), "assets")
    print(ENV.asset("minecraft/sounds/mob/zombie/say1.ogg").exists())
