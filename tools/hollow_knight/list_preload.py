"""Write mod/hollow_knight/<boss>/world/preload.txt: the texture files a fight really draws.

    list_preload.py [boss ...]        (needs build_hk/RelWithDebInfo/HkSim.exe)

A world holds 40-185 atlases and a fight draws 5-25 of them. The game reads the listed ones while the arena opens; anything
missing here is still loaded on first use, only a moment late. Several simulated fights per boss, hits and seeds varied.
"""
import json, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
SIM = Path(__import__("os").environ.get("HKSIM", ROOT / "build_hk/RelWithDebInfo/HkSim.exe"))

def fights(key):
    arena = json.loads((ROOT / f"data/arenas/hollow_knight_{key}.json").read_text(encoding="utf-8"))
    base = []
    for k, v in arena.get("player_data", {}).items(): base += ["--pd", f"{k}={'true' if v is True else 'false' if v is False else v}"]
    if arena.get("source_entry"): base += ["--hero", *map(str, arena["source_entry"][:2])]
    elif key != "winged_nosk":
        half = arena["half_width"] / arena.get("source_world_scale", .45)
        base += ["--entry", str(arena["source_center_x"]), str(arena["source_floor_y"]), str(half)]
    for seed, damage in ((1, 0), (2, 13), (3, 40), (4, 90)):
        yield base + ["--seed", str(seed)] + (["--hit-every", ".7", "--hit-all", "--damage", str(damage)] if damage else [])

def run(job):
    key, args = job
    world = ROOT / "mod/hollow_knight" / key / "world"
    out = subprocess.run([str(SIM), str(world / "world.json"), "--seconds", "70", "--bench", *args], capture_output=True, text=True,
                         errors="replace", creationflags=0x4000)  # below normal priority
    m = re.search(r"^BENCHTEX(.*)$", out.stdout, re.M)
    names = set()
    for item in (m.group(1).split() if m else []):
        file, _, kind = item.partition("|")
        stem = Path(file).stem
        normal, special = stem + ".etdi", stem + kind + ".etdi"
        names.add(special if kind and (world / "textures" / special).exists() else normal)
    return key, names, out.returncode if m else f"no result: {(out.stderr or out.stdout)[-160:]}"

def main():
    keys = sys.argv[1:] or sorted(p.name for p in (ROOT / "mod/hollow_knight").iterdir() if (p / "world/world.json").exists())
    found = {k: set() for k in keys}
    with ThreadPoolExecutor(8) as pool:
        for key, names, code in pool.map(run, [(k, a) for k in keys for a in fights(k)]):
            found[key] |= names
            if code: print("  ", key, code)
    for key, names in found.items():
        world = ROOT / "mod/hollow_knight" / key / "world"
        names = sorted(n for n in names if (world / "textures" / n).exists())
        if not names: print(f"{key}: nothing drawn, list left alone"); continue
        (world / "preload.txt").write_text("\n".join(names) + "\n", encoding="utf-8")
        size = sum((world / "textures" / n).stat().st_size for n in names) / 1e6
        print(f"{key:28s} {len(names):3d} files {size:5.0f} MB of {len(list((world / 'textures').iterdir()))}")
if __name__ == "__main__": main()
