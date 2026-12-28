"""Convert the textures the recorded fights use, from the owner's Terraria install, to extracted/terraria/textures."""
import json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; HERE = Path(__file__).parent
IMAGES = Path(r"C:/Program Files (x86)/Steam/steamapps/common/Terraria/Content/Images")
OUT = ROOT / "extracted/terraria/textures"
names = set()
for f in (ROOT / "extracted/terraria/worker").glob("fight_*.jsonl"):
    for line in f.open():
        d = json.loads(line)
        names |= {f"NPC_{n['type']}" for n in d["npcs"]} | {f"Projectile_{p['type']}" for p in d["projs"]}
missing = sorted(n for n in names if not (IMAGES / f"{n}.xnb").exists()); names -= set(missing)
subprocess.run(["dotnet", "build", str(HERE / "TextureConvert"), "-c", "Release", "-v", "q", "--nologo"], check=True, stdout=subprocess.DEVNULL)
r = subprocess.run(["dotnet", str(HERE / "TextureConvert/bin/Release/net8.0/TextureConvert.dll"), str(IMAGES), str(OUT), *sorted(names)])
print("no file:", missing); sys.exit(r.returncode)
